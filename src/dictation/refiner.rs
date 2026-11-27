//! The local rewrite (fork addition): Phonon's refiner model, run on this
//! computer by a resident `llama-server` that Hex starts and owns.
//!
//! A mode selects it with the rewrite model `local/phonon-refiner`; the
//! model's variant may name a writing mode (`minimal`, `casual`, `formal`,
//! `prompt`), otherwise the app in front picks one. The refiner is a
//! fine-tuned 1.7B model that takes a fixed system prompt, a writing-mode
//! line, a vocabulary line, and the bare transcript, exactly as Phonon builds
//! them (`sidecar/polish_server.py`, `crates/phonon-win/src/polish.rs`), so a
//! mode's own prompt text is not used.
//!
//! The server is one state machine ([`Server`]): it loads the model once,
//! binds a free loopback port, and ends when Hex does (its stdin is a pipe
//! Hex holds; a closed pipe stops it, so a crash leaves nothing behind).

use std::io::Read as _;
use std::path::PathBuf;
use std::process::{Child, Stdio};
use std::sync::Mutex;
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::{Duration, Instant};

use color_eyre::eyre::{Result, eyre};
use serde_json::{Value, json};

use crate::dictation::context::ContextSnapshot;
use crate::dictation::processor::Model;
use crate::dictation::vocabulary::VocabularyEntry;

/// The provider half of the rewrite model key that selects this engine.
pub(crate) const PROVIDER: &str = "local";
const MODEL_FOLDER: &str = "phonon-refiner";
const MODEL_FILE: &str = "phonon-refiner-1.7b-Q4_K_S-e4.gguf";
const SYSTEM_PROMPT: &str = "Rewrite the raw dictation transcript into the exact text the speaker intended. Fix recognition errors and technical terms, keep the speaker's wording and casing style, do not add or drop content.";
const VOCABULARY_PREFIX: &str = "Vocabulary the speaker may use: ";
/// `writing_modes` from the refiner's `phonon_refiner.json`.
const MODES: [(&str, &str); 4] = [
    ("minimal", "Writing mode: minimal (notes and documents)."),
    ("casual", "Writing mode: casual (a chat message)."),
    ("formal", "Writing mode: formal (an email or document)."),
    (
        "prompt",
        "Writing mode: prompt (an instruction to an AI assistant).",
    ),
];
/// Five slots of 2048 tokens (four writing modes and the wake-up slot): the
/// model's context, as Phonon runs it, each.
const CONTEXT_TOKENS: &str = "10240";
const DRAFT_FILE: &str = "phonon-refiner-1.7b-dflash2-drafter.gguf";
/// How long a failed start waits before the next dictation tries again.
const RETRY_AFTER: Duration = Duration::from_secs(30);
/// How long the model may take to load at launch.
const PREWARM_DEADLINE: Duration = Duration::from_secs(120);

/// Whether a mode's rewrite model names the local refiner.
pub(crate) fn selected(model: Option<&Model>) -> bool {
    model.is_some_and(|model| model.provider == PROVIDER)
}

/// The resident server.
enum Server {
    Stopped,
    /// Started, model still loading.
    Loading {
        child: Child,
        port: u16,
    },
    Ready {
        child: Child,
        port: u16,
    },
    Failed {
        reason: String,
        at: Instant,
    },
}

static SERVER: Mutex<Server> = Mutex::new(Server::Stopped);

/// Most on-screen terms kept from one window read.
pub(crate) const SCREEN_CANDIDATES: usize = 600;
/// A window read older than this belongs to an earlier dictation.
const SCREEN_FRESH: Duration = Duration::from_secs(120);
/// How long one screenshot read may take.
const SCREEN_READ_MS: i32 = 2500;
/// Most on-screen terms offered to the model for one dictation.
const SCREEN_RELEVANT: usize = 12;
/// The terms the last window read found, and when.
static SCREEN: Mutex<Option<(Instant, Vec<String>)>> = Mutex::new(None);

/// Whether a window read is under way.
static SCREEN_READING: AtomicBool = AtomicBool::new(false);
/// The longest a dictation waits for a window read still under way. A read
/// starts with the capture and takes about 0.4 s, so only a very short
/// dictation ever waits.
const SCREEN_WAIT: Duration = Duration::from_millis(250);

/// A window read began: the last window's terms no longer apply.
pub(crate) fn screen_read_started() {
    *SCREEN.lock().unwrap_or_else(|poison| poison.into_inner()) = None;
    SCREEN_READING.store(true, Ordering::Release);
}

/// Records what one window read found (`screen_vocabulary`).
pub(crate) fn set_screen_candidates(terms: Vec<String>) {
    *SCREEN.lock().unwrap_or_else(|poison| poison.into_inner()) = Some((Instant::now(), terms));
    SCREEN_READING.store(false, Ordering::Release);
}

fn screen_candidates() -> Vec<String> {
    let started = Instant::now();
    while SCREEN_READING.load(Ordering::Acquire) && started.elapsed() < SCREEN_WAIT {
        std::thread::sleep(Duration::from_millis(5));
    }
    SCREEN
        .lock()
        .unwrap_or_else(|poison| poison.into_inner())
        .as_ref()
        .filter(|(at, _)| at.elapsed() < SCREEN_FRESH)
        .map(|(_, terms)| terms.clone())
        .unwrap_or_default()
}

#[cfg(target_os = "macos")]
unsafe extern "C" {
    fn hex_screen_text_allowed() -> bool;
    fn hex_screen_text_request();
    fn hex_screen_text(pid: i32, timeout_ms: i32) -> *mut std::ffi::c_char;
    fn hex_screen_text_free(string: *mut std::ffi::c_char);
}

/// The text recognized in a screenshot of `pid`'s front window. Without
/// Screen Recording permission it asks macOS for it once and reads nothing.
#[cfg(target_os = "macos")]
pub(crate) fn seen_in_window(pid: i32) -> Option<String> {
    static ASKED: AtomicBool = AtomicBool::new(false);
    if pid == std::process::id() as i32 {
        return None;
    }
    // SAFETY: the bridge functions take plain values; the returned string is
    // owned by this call and freed below.
    unsafe {
        if !hex_screen_text_allowed() {
            if !ASKED.swap(true, Ordering::AcqRel) {
                hex_screen_text_request();
            }
            return None;
        }
        let started = Instant::now();
        let raw = hex_screen_text(pid, SCREEN_READ_MS);
        if raw.is_null() {
            tracing::info!(
                read_ms = started.elapsed().as_millis() as u64,
                "screenshot read found no text"
            );
            return None;
        }
        let text = std::ffi::CStr::from_ptr(raw).to_string_lossy().into_owned();
        hex_screen_text_free(raw);
        // Only sizes are logged, never the text.
        tracing::info!(
            read_ms = started.elapsed().as_millis() as u64,
            chars = text.len(),
            "screenshot read"
        );
        Some(text)
    }
}

#[cfg(not(target_os = "macos"))]
pub(crate) fn seen_in_window(_pid: i32) -> Option<String> {
    None
}

/// Letters and digits only, lowercased: how two spellings are compared.
fn sound_key(text: &str) -> String {
    text.chars()
        .filter(|c| c.is_alphanumeric())
        .flat_map(char::to_lowercase)
        .collect()
}

fn edit_distance(left: &[char], right: &[char]) -> usize {
    let mut row: Vec<usize> = (0..=right.len()).collect();
    for (i, a) in left.iter().enumerate() {
        let mut diagonal = row[0];
        row[0] = i + 1;
        for (j, b) in right.iter().enumerate() {
            let above = row[j + 1];
            row[j + 1] = if a == b {
                diagonal
            } else {
                1 + diagonal.min(above).min(row[j])
            };
            diagonal = above;
        }
    }
    row[right.len()]
}

/// The on-screen terms that sound like part of the dictation, closest first:
/// each is compared with every run of one to three spoken words, joined.
/// `exact` holds the multi-word runs that spell a term outright ("less
/// wrong" for LessWrong), as (spoken words, term).
fn on_screen(spoken: &str, candidates: &[String]) -> (Vec<String>, Vec<(String, String)>) {
    let words: Vec<&str> = spoken
        .split_whitespace()
        .map(|word| word.trim_matches(|c: char| !c.is_alphanumeric()))
        .filter(|word| !word.is_empty())
        .collect();
    let mut runs: Vec<(String, Vec<char>)> = Vec::new();
    for size in 1..=3 {
        for run in words.windows(size) {
            let key: Vec<char> = sound_key(&run.concat()).chars().collect();
            if key.len() >= 3 {
                runs.push((run.join(" "), key));
            }
        }
    }
    let mut close: Vec<(usize, String)> = Vec::new();
    let mut exact = Vec::new();
    for term in candidates {
        let key: Vec<char> = sound_key(term).chars().collect();
        if key.len() < 3 {
            continue;
        }
        let mut best: Option<usize> = None;
        for (said, run) in &runs {
            let longest = key.len().max(run.len());
            if key.len().abs_diff(run.len()) * 4 > longest {
                continue;
            }
            let distance = edit_distance(&key, run);
            // Within about a quarter of the letters, in thousandths.
            let score = distance * 1000 / longest;
            if score <= 280 && best.is_none_or(|kept| score < kept) {
                best = Some(score);
                if distance == 0 && said.contains(' ') {
                    exact.push((said.clone(), term.clone()));
                }
            }
        }
        if let Some(score) = best {
            close.push((score, term.clone()));
        }
    }
    close.sort_by_key(|(score, _)| *score);
    close.truncate(SCREEN_RELEVANT);
    (close.into_iter().map(|(_, term)| term).collect(), exact)
}
static PREWARMING: AtomicBool = AtomicBool::new(false);

/// Loads the model in the background so the first dictation finds it ready,
/// and reads each writing mode's fixed prompt part once.
pub(crate) fn prewarm() {
    if PREWARMING.swap(true, Ordering::AcqRel) {
        return;
    }
    std::thread::spawn(|| {
        let started = Instant::now();
        let vocabulary = crate::dictation::vocabulary::entries();
        let outcome = ready_port(started + PREWARM_DEADLINE).and_then(|port| {
            // One short generation pays the first-request cost now.
            let warm = format!("{}{}", fixed_part("minimal", &vocabulary), user_turn("Warm up."));
            complete(port, 0, &warm, 8, PREWARM_DEADLINE)?;
            for (slot, (mode, _)) in MODES.iter().enumerate() {
                primed(port, slot, &fixed_part(mode, &vocabulary), PREWARM_DEADLINE)?;
            }
            Ok(())
        });
        match outcome {
            Ok(()) => tracing::info!(
                latency_ms = started.elapsed().as_millis() as u64,
                "local refiner ready"
            ),
            Err(error) => tracing::warn!(%error, "local refiner did not start"),
        }
        PREWARMING.store(false, Ordering::Release);
    });
}

/// The text of a live stream that Hex's leading-speech check just refused.
static REJECTED_STREAM: Mutex<Option<String>> = Mutex::new(None);

pub(crate) fn stream_rejected(text: &str) {
    *REJECTED_STREAM
        .lock()
        .unwrap_or_else(|poison| poison.into_inner()) = Some(text.to_owned());
}

/// Logs how the whole-clip transcript compares with the stream text that was
/// refused before it: word counts and whether the words match, never the
/// words themselves.
pub(crate) fn compare_with_rejected_stream(whole_clip: &str) {
    let Some(stream) = REJECTED_STREAM
        .lock()
        .unwrap_or_else(|poison| poison.into_inner())
        .take()
    else {
        return;
    };
    let words = |text: &str| -> Vec<String> {
        text.split_whitespace()
            .map(sound_key)
            .filter(|word| !word.is_empty())
            .collect()
    };
    let (stream, whole) = (words(&stream), words(whole_clip));
    tracing::info!(
        stream_words = stream.len(),
        whole_clip_words = whole.len(),
        same_words = stream == whole,
        whole_clip_only_adds_leading_words = whole.len() > stream.len() && whole.ends_with(&stream),
        "refused stream compared with the whole-clip transcript"
    );
}

/// The server slot kept for [`wake`], after the four writing modes' slots.
const WAKE_SLOT: usize = 4;

/// Brings an idle server back to full speed, without waiting for it. Called
/// as a capture ends, so the wake-up overlaps the transcription: a server
/// that sat idle for a few seconds otherwise answers its next request two to
/// five times slower (measured: 182 ms against 86 ms, spikes past 500 ms).
/// Does nothing unless the server is already running.
pub(crate) fn wake() {
    // One wake-up per release: the release and the hand-off to the speech
    // model both ask.
    static LAST: Mutex<Option<Instant>> = Mutex::new(None);
    {
        let mut last = LAST.lock().unwrap_or_else(|poison| poison.into_inner());
        if last.is_some_and(|at| at.elapsed() < Duration::from_millis(400)) {
            return;
        }
        *last = Some(Instant::now());
    }
    let port = match SERVER.try_lock().as_deref() {
        Ok(Server::Ready { port, .. }) => *port,
        _ => return,
    };
    std::thread::spawn(move || {
        let _ = post(
            port,
            "/completion",
            &json!({
                "prompt": "<|startoftext|>ok",
                "id_slot": WAKE_SLOT,
                "n_predict": 1,
                "cache_prompt": false,
                "special": true,
            }),
            Duration::from_secs(2),
        );
    });
}

/// [`refine`] as the processor reports it: the text, or none and the
/// reason, with how long it took and which model ran.
#[allow(clippy::too_many_arguments)]
pub(crate) fn refine_observed(
    transcript: &str,
    context: &ContextSnapshot,
    vocabulary: &[VocabularyEntry],
    model: Option<&Model>,
    deadline: Duration,
    cancelled: &AtomicBool,
    profile: &str,
) -> (
    Option<String>,
    crate::dictation::processor::ProcessingObservation,
) {
    let started = Instant::now();
    let mode = model.and_then(|model| model.variant.as_deref());
    let (text, fallback) = match refine(transcript, context, vocabulary, mode, deadline, cancelled) {
        Ok(text) => (Some(text), None),
        Err(error) => (None, Some(error.to_string())),
    };
    let observation = crate::dictation::processor::ProcessingObservation {
        profile: profile.into(),
        latency_ms: started.elapsed().as_millis() as u64,
        model: model.map(|model| format!("{}/{}", model.provider, model.id)),
        fallback,
    };
    (text, observation)
}

/// The refined text for one transcript, or why the caller must fall back.
pub(crate) fn refine(
    transcript: &str,
    context: &ContextSnapshot,
    vocabulary: &[VocabularyEntry],
    mode: Option<&str>,
    deadline: Duration,
    cancelled: &AtomicBool,
) -> Result<String> {
    let started = Instant::now();
    let until = started + deadline;
    let mut spoken = heard_as(transcript, vocabulary);
    // What the screen shows and the speaker seems to have said goes to the
    // model; words that spell an on-screen term outright become it.
    let (seen, exact) = on_screen(&spoken, &screen_candidates());
    for (said, term) in &exact {
        spoken = replace_phrase(&spoken, said, term);
    }
    let mode = mode
        .filter(|mode| MODES.iter().any(|(name, _)| name == mode))
        .unwrap_or_else(|| mode_for(context));
    let slot = MODES
        .iter()
        .position(|(name, _)| *name == mode)
        .unwrap_or(0);
    let port = ready_port(until)?;
    if cancelled.load(Ordering::Acquire) {
        return Err(eyre!("the local rewrite was cancelled"));
    }
    let left = |until: Instant| until.saturating_duration_since(Instant::now());
    let fixed = fixed_part(mode, vocabulary);
    // The server holds this mode's fixed part ready in its own slot, so only
    // the on-screen terms and the transcript are read now.
    if let Err(error) = primed(port, slot, &fixed, left(until)) {
        tracing::warn!(%error, "local refiner could not prepare its fixed prompt part");
    }
    let prompt = format!(
        "{fixed}{}{}",
        screen_part(vocabulary, &seen),
        user_turn(&spoken)
    );
    // The same prompt answered a moment ago (a round's early run, or one
    // still on its way) gives the same text: the decoding is greedy.
    if let Some(answer) = answered(&prompt, until) {
        tracing::info!(
            mode,
            total_ms = started.elapsed().as_millis() as u64,
            "local refiner answer was ready"
        );
        return answer;
    }
    // Phonon's output budget is 1.5 x the transcript's tokens + 32; a token
    // is about four characters here, and the length guard catches the rest.
    let budget = spoken.len() * 2 / 5 + 48;
    let answer = match complete(port, slot, &prompt, budget, left(until)) {
        Ok(answer) => answer,
        Err(error) => {
            asking_ended(&prompt, None);
            // A dead server is found here; the next dictation starts a new one.
            forget(port);
            return Err(error);
        }
    };
    tracing::info!(
        mode,
        on_screen = seen.len(),
        total_ms = started.elapsed().as_millis() as u64,
        server_ms = answer.server_ms,
        read_tokens = answer.read_tokens,
        written_tokens = answer.written_tokens,
        "local refiner answered"
    );
    // A request that read far more than its own words lost the fixed part
    // (the server restarted or dropped it): read it again next time.
    if answer.read_tokens > spoken.len() / 2 + 64 {
        unprime(slot);
    }
    let refined = guarded(&spoken, &answer.text).map(|answer| spelled(&answer, vocabulary));
    asking_ended(&prompt, refined.as_ref().ok().cloned());
    refined
}

/// The last few prompts and their final text, and the prompts being asked.
struct Asked {
    answers: std::collections::VecDeque<(String, String)>,
    asking: Vec<String>,
}

static ASKED: Mutex<Asked> = Mutex::new(Asked {
    answers: std::collections::VecDeque::new(),
    asking: Vec::new(),
});
static ASKED_CHANGED: std::sync::Condvar = std::sync::Condvar::new();

/// The text `prompt` already produced, waiting until `until` for a request
/// with the same prompt that is under way. `None` makes the caller the one
/// asking; it must call [`asking_ended`] afterwards.
fn answered(prompt: &str, until: Instant) -> Option<Result<String>> {
    let mut asked = ASKED.lock().unwrap_or_else(|poison| poison.into_inner());
    loop {
        if let Some((_, text)) = asked.answers.iter().find(|(asked, _)| asked == prompt) {
            return Some(Ok(text.clone()));
        }
        if !asked.asking.iter().any(|asking| asking == prompt) {
            asked.asking.push(prompt.to_owned());
            return None;
        }
        let left = until.saturating_duration_since(Instant::now());
        if left.is_zero() {
            return Some(Err(eyre!("the local rewrite ran past its deadline")));
        }
        asked = ASKED_CHANGED
            .wait_timeout(asked, left)
            .unwrap_or_else(|poison| poison.into_inner())
            .0;
    }
}

fn asking_ended(prompt: &str, text: Option<String>) {
    let mut asked = ASKED.lock().unwrap_or_else(|poison| poison.into_inner());
    asked.asking.retain(|asking| asking != prompt);
    if let Some(text) = text {
        asked.answers.push_back((prompt.to_owned(), text));
        while asked.answers.len() > 8 {
            asked.answers.pop_front();
        }
    }
    ASKED_CHANGED.notify_all();
}

struct Answer {
    text: String,
    server_ms: u64,
    read_tokens: usize,
    written_tokens: usize,
}

fn complete(
    port: u16,
    slot: usize,
    prompt: &str,
    budget: usize,
    timeout: Duration,
) -> Result<Answer> {
    let reply = post(
        port,
        "/completion",
        &json!({
            "prompt": prompt,
            "id_slot": slot,
            "n_predict": budget,
            "temperature": 0.0,
            "top_k": 1,
            "repeat_penalty": 1.0,
            "cache_prompt": true,
            "special": true,
        }),
        timeout,
    )?;
    let text = reply["content"]
        .as_str()
        .ok_or_else(|| eyre!("the local refiner sent no text"))?;
    let timing = |name: &str| reply["timings"][name].as_f64().unwrap_or(0.0);
    Ok(Answer {
        text: text.replace("<|im_end|>", "").trim().to_owned(),
        server_ms: (timing("prompt_ms") + timing("predicted_ms")) as u64,
        read_tokens: timing("prompt_n") as usize,
        written_tokens: timing("predicted_n") as usize,
    })
}

/// What each server slot (one per writing mode) last read as its fixed part.
static PRIMED: Mutex<[Option<String>; 4]> = Mutex::new([None, None, None, None]);

/// Makes the server read `fixed` into `slot` unless it already has. The
/// server keeps a checkpoint at its end, and every later prompt that starts
/// with it reads only what follows.
fn primed(port: u16, slot: usize, fixed: &str, timeout: Duration) -> Result<()> {
    {
        let primed = PRIMED.lock().unwrap_or_else(|poison| poison.into_inner());
        if primed[slot].as_deref() == Some(fixed) {
            return Ok(());
        }
    }
    post(
        port,
        "/completion",
        &json!({
            "prompt": fixed,
            "id_slot": slot,
            "n_predict": 0,
            "cache_prompt": true,
            "special": true,
        }),
        timeout,
    )?;
    PRIMED.lock().unwrap_or_else(|poison| poison.into_inner())[slot] = Some(fixed.to_owned());
    Ok(())
}

fn unprime(slot: usize) {
    PRIMED.lock().unwrap_or_else(|poison| poison.into_inner())[slot] = None;
}

fn unprime_all() {
    *PRIMED.lock().unwrap_or_else(|poison| poison.into_inner()) = [None, None, None, None];
}

/// The part of the prompt that is the same for every dictation in one
/// writing mode: Phonon's system prompt, the mode line, and the saved
/// vocabulary in its saved order (up to the refiner's cap of 80 terms, less
/// room for on-screen terms).
fn fixed_part(mode: &str, vocabulary: &[VocabularyEntry]) -> String {
    let mode_line = MODES
        .iter()
        .find(|(name, _)| *name == mode)
        .map_or(MODES[0].1, |(_, line)| line);
    let terms: Vec<&str> = vocabulary
        .iter()
        .map(|entry| entry.term.trim())
        .filter(|term| !term.is_empty())
        .take(80 - SCREEN_RELEVANT)
        .collect();
    let vocabulary = if terms.is_empty() {
        String::new()
    } else {
        format!("\n{VOCABULARY_PREFIX}{}", terms.join(", "))
    };
    format!("<|startoftext|><|im_start|>system\n{SYSTEM_PROMPT}\n{mode_line}{vocabulary}")
}

/// The on-screen terms that sound like this dictation, continuing the
/// vocabulary line (or starting it when no vocabulary is saved).
fn screen_part(vocabulary: &[VocabularyEntry], seen: &[String]) -> String {
    let new: Vec<&str> = seen
        .iter()
        .map(|term| term.trim())
        .filter(|term| {
            !term.is_empty()
                && !vocabulary
                    .iter()
                    .any(|entry| entry.term.eq_ignore_ascii_case(term))
        })
        .collect();
    if new.is_empty() {
        String::new()
    } else if vocabulary.iter().any(|entry| !entry.term.trim().is_empty()) {
        format!(", {}", new.join(", "))
    } else {
        format!("\n{VOCABULARY_PREFIX}{}", new.join(", "))
    }
}

fn user_turn(spoken: &str) -> String {
    format!(
        "<|im_end|>\n<|im_start|>user\n{}<|im_end|>\n<|im_start|>assistant\n<think></think>",
        spoken.trim()
    )
}

/// Phonon's length guard: an empty, runaway, or collapsed answer is refused,
/// so the caller pastes what was heard.
fn guarded(spoken: &str, answer: &str) -> Result<String> {
    let spoken_words = spoken.split_whitespace().count();
    let answer_words = answer.split_whitespace().count();
    if answer_words == 0 {
        return Err(eyre!("the local refiner returned empty text"));
    }
    if answer_words > 2 * spoken_words.max(1) + 4 {
        return Err(eyre!("the local refiner's answer ran away"));
    }
    if spoken_words > 8 && answer_words * 5 < spoken_words * 2 {
        return Err(eyre!("the local refiner dropped most of the dictation"));
    }
    Ok(answer.to_owned())
}

/// The transcript with each vocabulary term's "sounds like" spellings
/// replaced by the term, whole words only and ignoring case, longest spelling
/// first.
fn heard_as(transcript: &str, vocabulary: &[VocabularyEntry]) -> String {
    let mut spellings: Vec<(&str, &str)> = vocabulary
        .iter()
        .flat_map(|entry| {
            entry
                .sounds_like
                .iter()
                .map(|spelling| (spelling.trim(), entry.term.as_str()))
        })
        .filter(|(spelling, _)| !spelling.is_empty())
        .collect();
    spellings.sort_by_key(|(spelling, _)| std::cmp::Reverse(spelling.len()));
    let mut text = transcript.to_owned();
    for (spelling, term) in spellings {
        text = replace_phrase(&text, spelling, term);
    }
    spelled(&text, vocabulary)
}

/// `text` with every vocabulary term that has a capital letter written the
/// way the vocabulary spells it ("phonon" becomes "Phonon"). An all-lowercase
/// term is left to the speech model and the refiner: forcing "opus" would
/// undo a sentence's own capital.
fn spelled(text: &str, vocabulary: &[VocabularyEntry]) -> String {
    let mut text = text.to_owned();
    for entry in vocabulary {
        let term = entry.term.trim();
        if term.chars().any(char::is_uppercase) {
            text = replace_phrase(&text, term, term);
        }
    }
    text
}

fn replace_phrase(text: &str, phrase: &str, with: &str) -> String {
    let lower = text.to_lowercase();
    let phrase = phrase.to_lowercase();
    // Lowercasing can change byte lengths outside ASCII; leave such text alone.
    if lower.len() != text.len() || phrase.is_empty() {
        return text.to_owned();
    }
    let boundary = |c: Option<char>| c.is_none_or(|c| !c.is_alphanumeric());
    let mut out = String::with_capacity(text.len());
    let mut from = 0;
    while let Some(found) = lower[from..].find(&phrase) {
        let start = from + found;
        let end = start + phrase.len();
        if boundary(lower[..start].chars().next_back()) && boundary(lower[end..].chars().next()) {
            out.push_str(&text[from..start]);
            out.push_str(with);
            from = end;
        } else {
            let step = lower[start..].chars().next().map_or(1, char::len_utf8);
            out.push_str(&text[from..start + step]);
            from = start + step;
        }
    }
    out.push_str(&text[from..]);
    out
}

/// The writing mode for the app in front, following Phonon's categories:
/// AI assistants, terminals and editors take `prompt`; personal chat takes
/// `casual`; work chat and email take `formal`; everything else `minimal`.
fn mode_for(context: &ContextSnapshot) -> &'static str {
    const PROMPT_HOSTS: [&str; 24] = [
        "chatgpt.com",
        "chat.openai.com",
        "claude.ai",
        "gemini.google.com",
        "aistudio.google.com",
        "perplexity.ai",
        "chat.deepseek.com",
        "chat.mistral.ai",
        "grok.com",
        "copilot.microsoft.com",
        "poe.com",
        "t3.chat",
        "notebooklm.google.com",
        "openrouter.ai",
        "v0.dev",
        "v0.app",
        "bolt.new",
        "lovable.dev",
        "github.com",
        "gitlab.com",
        "vscode.dev",
        "replit.com",
        "codesandbox.io",
        "stackoverflow.com",
    ];
    const CASUAL_HOSTS: [&str; 8] = [
        "discord.com",
        "web.whatsapp.com",
        "web.telegram.org",
        "messenger.com",
        "instagram.com",
        "x.com",
        "twitter.com",
        "messages.google.com",
    ];
    const FORMAL_HOSTS: [&str; 11] = [
        "mail.google.com",
        "outlook.live.com",
        "outlook.office.com",
        "mail.superhuman.com",
        "app.hey.com",
        "app.fastmail.com",
        "mail.proton.me",
        "mail.yahoo.com",
        "app.slack.com",
        "teams.microsoft.com",
        "linkedin.com",
    ];
    const PROMPT_APPS: [&str; 24] = [
        "visual studio code",
        "iterm2",
        "chatgpt",
        "claude",
        "codex",
        "perplexity",
        "gemini",
        "lm studio",
        "terminal",
        "iterm",
        "warp",
        "ghostty",
        "kitty",
        "alacritty",
        "wezterm",
        "hyper",
        "code",
        "cursor",
        "windsurf",
        "zed",
        "xcode",
        "nova",
        "bbedit",
        "lapis",
    ];
    const CASUAL_APPS: [&str; 8] = [
        "discord", "signal", "telegram", "whatsapp", "messages", "messenger", "beeper", "wechat",
    ];
    const FORMAL_APPS: [&str; 11] = [
        "microsoft teams",
        "microsoft outlook",
        "slack",
        "teams",
        "mail",
        "outlook",
        "superhuman",
        "mimestream",
        "spark",
        "thunderbird",
        "front",
    ];
    if let Some(host) = context.browser_host() {
        let host = host.trim_start_matches("www.");
        let on = |hosts: &[&str]| {
            hosts
                .iter()
                .any(|known| host == *known || host.ends_with(&format!(".{known}")))
        };
        return if on(&PROMPT_HOSTS) {
            "prompt"
        } else if on(&CASUAL_HOSTS) {
            "casual"
        } else if on(&FORMAL_HOSTS) {
            "formal"
        } else {
            "minimal"
        };
    }
    let Some(application) = context.application.as_deref().map(str::to_lowercase) else {
        return "minimal";
    };
    // An app is named by its whole name or its first words: "Code" and
    // "Code - Insiders" are the editor, "T3 Code" is not.
    let named = |apps: &[&str]| {
        apps.iter().any(|app| {
            application == *app
                || application
                    .strip_prefix(app)
                    .is_some_and(|rest| rest.starts_with(|c: char| !c.is_alphanumeric()))
        })
    };
    if named(&PROMPT_APPS) {
        "prompt"
    } else if named(&CASUAL_APPS) {
        "casual"
    } else if named(&FORMAL_APPS) {
        "formal"
    } else {
        "minimal"
    }
}

/// The port of a server that answers, starting one when none runs. Waits for
/// a loading model until `until`.
fn ready_port(until: Instant) -> Result<u16> {
    let mut server = SERVER.lock().unwrap_or_else(|poison| poison.into_inner());
    loop {
        match std::mem::replace(&mut *server, Server::Stopped) {
            Server::Ready { child, port } => {
                *server = Server::Ready { child, port };
                return Ok(port);
            }
            Server::Failed { reason, at } if at.elapsed() < RETRY_AFTER => {
                *server = Server::Failed {
                    reason: reason.clone(),
                    at,
                };
                return Err(eyre!(reason));
            }
            Server::Stopped | Server::Failed { .. } => match start() {
                Ok((child, port)) => *server = Server::Loading { child, port },
                Err(error) => {
                    let reason = error.to_string();
                    *server = Server::Failed {
                        reason: reason.clone(),
                        at: Instant::now(),
                    };
                    return Err(eyre!(reason));
                }
            },
            Server::Loading { mut child, port } => {
                if let Ok(Some(status)) = child.try_wait() {
                    let reason = format!("the local refiner's server stopped ({status})");
                    *server = Server::Failed {
                        reason: reason.clone(),
                        at: Instant::now(),
                    };
                    return Err(eyre!(reason));
                }
                if healthy(port) {
                    *server = Server::Ready { child, port };
                    return Ok(port);
                }
                *server = Server::Loading { child, port };
                if Instant::now() >= until {
                    return Err(eyre!("the local refiner is still loading its model"));
                }
                std::thread::sleep(Duration::from_millis(100));
            }
        }
    }
}

/// Drops a server whose request failed, so the next call starts a new one.
fn forget(port: u16) {
    let mut server = SERVER.lock().unwrap_or_else(|poison| poison.into_inner());
    if let Server::Ready { child, port: ready } = &mut *server
        && *ready == port
        && !healthy(port)
    {
        let _ = child.kill();
        let _ = child.wait();
        *server = Server::Stopped;
    }
}

fn healthy(port: u16) -> bool {
    get(port, "/health", Duration::from_secs(1))
        .is_ok_and(|reply| reply["status"].as_str() == Some("ok"))
}

/// Starts `llama-server` with the refiner on a free loopback port. A small
/// shell holds it: when Hex's end of the stdin pipe closes, however Hex
/// ends, the shell stops the server.
fn start() -> Result<(Child, u16)> {
    let program = program().ok_or_else(|| {
        eyre!("llama-server isn't installed; install it with `brew install llama.cpp`")
    })?;
    let model = model().ok_or_else(|| {
        eyre!(
            "the refiner model is missing; put {MODEL_FILE} in Hex's models/{MODEL_FOLDER} folder"
        )
    })?;
    let port = std::net::TcpListener::bind(("127.0.0.1", 0))?
        .local_addr()?
        .port();
    let child = crate::desktop::background_process::command("/bin/sh")
        .arg("-c")
        .arg(r#""$@" & server=$!; cat >/dev/null; kill "$server" 2>/dev/null"#)
        .arg("hex-refiner")
        .args(interactive_tier())
        .arg(program)
        .arg("-m")
        .arg(&model)
        .args(["--host", "127.0.0.1", "--port", &port.to_string()])
        // One slot per writing mode and one for wake-ups, each with the
        // model's own context.
        .args(["-c", CONTEXT_TOKENS, "-ngl", "99", "--parallel", "5"])
        // Keep the whole attention cache, so a slot can go back to the end
        // of its fixed prompt part instead of reading it again.
        .arg("--swa-full")
        .args(draft_arguments(&model))
        .stdin(Stdio::piped())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()?;
    unprime_all();
    tracing::info!(port, "local refiner starting");
    Ok((child, port))
}

/// Arguments that start the server in macOS's interactive scheduling tier,
/// so a request after an idle spell is not left on slow cores.
fn interactive_tier() -> Vec<&'static str> {
    const TASKPOLICY: &str = "/usr/sbin/taskpolicy";
    if cfg!(target_os = "macos") && std::path::Path::new(TASKPOLICY).is_file() {
        vec![TASKPOLICY, "-t", "0", "-l", "0"]
    } else {
        Vec::new()
    }
}

/// The draft model beside the refiner, when it is there: Phonon's own small
/// drafter proposes the next tokens and the refiner checks them, which gives
/// the same text sooner.
fn draft_arguments(model: &std::path::Path) -> Vec<std::ffi::OsString> {
    let Some(draft) = model
        .parent()
        .map(|folder| folder.join(DRAFT_FILE))
        .filter(|draft| draft.is_file())
    else {
        return Vec::new();
    };
    let mut arguments: Vec<std::ffi::OsString> =
        ["--spec-type", "draft-dflash", "-ngld", "99", "--spec-draft-n-max", "12", "-md"]
            .iter()
            .map(Into::into)
            .collect();
    arguments.push(draft.into());
    arguments
}

/// `llama-server` beside the app first (a bundled copy), then Homebrew's.
fn program() -> Option<PathBuf> {
    let bundled = std::env::current_exe().ok().and_then(|exe| {
        Some(
            exe.parent()?
                .parent()?
                .join("Helpers")
                .join("llama-server"),
        )
    });
    bundled
        .into_iter()
        .chain([
            PathBuf::from("/opt/homebrew/bin/llama-server"),
            PathBuf::from("/usr/local/bin/llama-server"),
        ])
        .find(|path| path.is_file())
}

/// The refiner's GGUF: Hex's own models folder first, then the copy Phonon
/// downloaded into the Hugging Face cache.
fn model() -> Option<PathBuf> {
    let own = crate::app_paths::models_dir()
        .ok()
        .map(|models| models.join(MODEL_FOLDER).join(MODEL_FILE));
    if let Some(own) = own.filter(|path| path.is_file()) {
        return Some(own);
    }
    let snapshots = crate::app_paths::home_dir()?
        .join(".cache/huggingface/hub/models--Infatoshi--phonon-refiner-1.7b/snapshots");
    std::fs::read_dir(snapshots)
        .ok()?
        .flatten()
        .map(|entry| entry.path().join(MODEL_FILE))
        .find(|path| path.is_file())
}

fn get(port: u16, path: &str, timeout: Duration) -> Result<Value> {
    request(port, "GET", path, None, timeout)
}

fn post(port: u16, path: &str, body: &Value, timeout: Duration) -> Result<Value> {
    request(port, "POST", path, Some(body), timeout)
}

fn request(
    port: u16,
    method: &str,
    path: &str,
    body: Option<&Value>,
    timeout: Duration,
) -> Result<Value> {
    if timeout.is_zero() {
        return Err(eyre!("the local rewrite ran past its deadline"));
    }
    let agent = crate::net::loopback_agent(|config| {
        config
            .timeout_global(Some(timeout))
            .http_status_as_error(false)
    });
    let builder = ureq::http::Request::builder()
        .method(method)
        .uri(format!("http://127.0.0.1:{port}{path}"))
        .header("content-type", "application/json");
    let body = body.map(Value::to_string).unwrap_or_default().into_bytes();
    let mut response = agent
        .run(builder.body(body)?)
        .map_err(|error| eyre!("the local refiner didn't answer: {error}"))?;
    let status = response.status();
    let mut text = String::new();
    response
        .body_mut()
        .as_reader()
        .take(4 * 1024 * 1024)
        .read_to_string(&mut text)?;
    if !status.is_success() {
        return Err(eyre!("the local refiner answered {status}"));
    }
    Ok(serde_json::from_str(&text)?)
}
