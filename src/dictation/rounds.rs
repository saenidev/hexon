//! Rounds (fork addition): do a dictation's work during its pauses, so a
//! release that follows a pause has nothing left to do.
//!
//! The idea is Phonon's (`sidecar/stream_asr.py`, "quiet reuse"). When the
//! speaker pauses, a round transcribes the whole recording so far with the
//! ordinary whole-clip model and then runs the mode's processing on that
//! transcript, which leaves the local refiner's answer in its cache. If only
//! silence follows the round, the release's transcript is the round's: it
//! heard every word. Speech after a round makes it stale, and the release
//! runs as it always did.
//!
//! One capture is one state machine ([`Capture`]): `Listening` until a pause,
//! `Running` while its round is on the speech engine, then `Listening` again
//! holding that round's transcript. The recording loop sends it `tick`s and
//! one `finishing`; the engine's whole-clip closure asks `reuse`.
//!
//! On while the file `fork-rounds` exists in Hex's support folder.

use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use crate::dictation::context::ContextSnapshot;

/// Quiet a round must be followed by, in 16 kHz samples (0.1 s, as Phonon).
const QUIET_REUSE: usize = 1_600;
/// The shortest recording a round is worth (1 s): shorter, and it is mostly
/// the start tone, which the speech detector takes for speech.
const SHORTEST: usize = 16_000;
/// The least time between two rounds' starts; a longer round waits three
/// times its own length, so rounds use at most a third of the engine.
const SPACING: Duration = Duration::from_millis(500);

/// A round's result: the transcript of the recording's first `samples`.
struct Round {
    samples: usize,
    text: String,
    /// Run at the release on everything recorded up to it, rather than at a
    /// pause.
    release: bool,
}

struct Inner {
    running: bool,
    finishing: bool,
    last_started: Option<Instant>,
    last_cost: Duration,
    /// How much of the recording the last started round took.
    started_through: usize,
    round: Option<Round>,
    /// Where the last speech heard so far ends, in samples.
    speech_end: usize,
}

/// One capture's rounds.
pub(crate) struct Capture {
    id: u64,
    inner: Mutex<Inner>,
}

static CURRENT: Mutex<Option<Arc<Capture>>> = Mutex::new(None);
/// The app in front, as the recognition loop last saw it.
static CONTEXT: Mutex<Option<ContextSnapshot>> = Mutex::new(None);

/// Whether rounds are switched on. Read from disk at most every two seconds.
pub(crate) fn on() -> bool {
    static CHECKED_MS: AtomicU64 = AtomicU64::new(0);
    static ON: AtomicBool = AtomicBool::new(false);
    static START: std::sync::OnceLock<Instant> = std::sync::OnceLock::new();
    let now = START.get_or_init(Instant::now).elapsed().as_millis() as u64 + 1;
    let checked = CHECKED_MS.load(Ordering::Acquire);
    if checked == 0 || now.saturating_sub(checked) > 2_000 {
        let on = crate::app_paths::support_dir().is_ok_and(|dir| dir.join("fork-rounds").exists());
        ON.store(on, Ordering::Release);
        CHECKED_MS.store(now, Ordering::Release);
    }
    ON.load(Ordering::Acquire)
}

/// The recognition loop's current context, for a round's processing.
pub(crate) fn focus(context: &ContextSnapshot) {
    *CONTEXT.lock().unwrap_or_else(|poison| poison.into_inner()) = Some(context.clone());
}

fn capture(id: u64) -> Arc<Capture> {
    let mut current = CURRENT.lock().unwrap_or_else(|poison| poison.into_inner());
    if let Some(capture) = current.as_ref().filter(|capture| capture.id == id) {
        return capture.clone();
    }
    let capture = Arc::new(Capture {
        id,
        inner: Mutex::new(Inner {
            running: false,
            finishing: false,
            last_started: None,
            last_cost: Duration::ZERO,
            started_through: 0,
            round: None,
            speech_end: 0,
        }),
    });
    *current = Some(capture.clone());
    capture
}

/// The recording `id` has `samples` so far, its last speech ends at
/// `speech_end`, and it is `quiet` now. Starts a round when the speaker has
/// just paused after speech no round has heard.
pub(crate) fn tick(id: u64, samples: &[f32], speech_end: usize, quiet: bool) {
    if !on() {
        return;
    }
    let capture = capture(id);
    let mut inner = capture
        .inner
        .lock()
        .unwrap_or_else(|poison| poison.into_inner());
    inner.speech_end = speech_end;
    let heard_everything = speech_end + QUIET_REUSE <= inner.started_through;
    let spaced = inner
        .last_started
        .is_none_or(|at| at.elapsed() >= SPACING.max(inner.last_cost * 3));
    if inner.running
        || inner.finishing
        || !quiet
        || speech_end == 0
        || heard_everything
        || samples.len() < SHORTEST
        || speech_end + QUIET_REUSE > samples.len()
        || !spaced
    {
        return;
    }
    inner.running = true;
    inner.last_started = Some(Instant::now());
    inner.started_through = samples.len();
    drop(inner);
    run(capture, samples.to_vec(), false);
}

/// The shortcut of recording `id` was released with `samples` recorded and
/// the last speech ending at `speech_end`. No pause round starts any more.
/// When no round has heard all the speech (the speaker talked up to the
/// release), a release round transcribes and refines what was recorded up to
/// the release while the tail records, as Phonon does at its release. The
/// release reuses it only if the tail brought no more speech
/// ([`Capture::reuse`]); otherwise the whole clip runs as always.
pub(crate) fn release_round(id: u64, samples: &[f32], speech_end: usize) {
    let capture = capture(id);
    let mut inner = capture
        .inner
        .lock()
        .unwrap_or_else(|poison| poison.into_inner());
    inner.finishing = true;
    inner.speech_end = speech_end;
    let heard_everything = speech_end + QUIET_REUSE <= inner.started_through;
    if heard_everything || speech_end == 0 || samples.len() < SHORTEST {
        return;
    }
    inner.running = true;
    inner.last_started = Some(Instant::now());
    inner.started_through = samples.len();
    drop(inner);
    run(capture, samples.to_vec(), true);
}

/// The shortcut was released: no more rounds start for the current capture.
pub(crate) fn released() {
    let current = CURRENT
        .lock()
        .unwrap_or_else(|poison| poison.into_inner())
        .clone();
    if let Some(capture) = current {
        capture
            .inner
            .lock()
            .unwrap_or_else(|poison| poison.into_inner())
            .finishing = true;
    }
}

/// The recording `id` is ending and its last speech ends at `speech_end`
/// (the kept tail included). No more rounds start. The current capture
/// becomes this recording's and no other's: with rounds off, or for a
/// recording that never ticked, an earlier capture's round must not answer.
pub(crate) fn finishing(id: u64, speech_end: usize) {
    if !on() {
        *CURRENT.lock().unwrap_or_else(|poison| poison.into_inner()) = None;
        return;
    }
    let capture = capture(id);
    let mut inner = capture
        .inner
        .lock()
        .unwrap_or_else(|poison| poison.into_inner());
    inner.finishing = true;
    inner.speech_end = speech_end;
}

/// The capture now ending, for its whole-clip run to ask [`Capture::reuse`].
/// Taken, so one capture answers one release.
pub(crate) fn claim() -> Option<Arc<Capture>> {
    let mut current = CURRENT.lock().unwrap_or_else(|poison| poison.into_inner());
    let finishing = current.as_ref().is_some_and(|capture| {
        capture
            .inner
            .lock()
            .unwrap_or_else(|poison| poison.into_inner())
            .finishing
    });
    if finishing { current.take() } else { None }
}

impl Capture {
    /// The transcript of a clip of `clip_samples`, when a round heard all of
    /// its speech. Called on the engine thread, after any round still running.
    pub(crate) fn reuse(&self, clip_samples: usize) -> Option<String> {
        let inner = self
            .inner
            .lock()
            .unwrap_or_else(|poison| poison.into_inner());
        let round = inner.round.as_ref()?;
        // A pause round needs the quiet after its speech; a release round
        // needs no speech after the release, its tail included.
        let covers = round.samples <= clip_samples
            && if round.release {
                inner.speech_end <= round.samples
            } else {
                inner.speech_end + QUIET_REUSE <= round.samples
            };
        tracing::info!(
            covers,
            release = round.release,
            round_ms = round.samples / 16,
            clip_ms = clip_samples / 16,
            speech_end_ms = inner.speech_end / 16,
            "release checked the last round"
        );
        covers.then(|| round.text.clone())
    }
}

/// Transcribes `samples` on the speech engine, then, if the speaker is still
/// quiet (or the key is up: `release`), runs the mode's processing on the
/// transcript so its rewrite is ready.
fn run(capture: Arc<Capture>, samples: Vec<f32>, release: bool) {
    let spawned = std::thread::Builder::new()
        .name("dictation-round".into())
        .spawn(move || {
            let started = Instant::now();
            let length = samples.len();
            let on_engine = capture.clone();
            let transcript = crate::transcription::engine::TranscriptionEngine::shared()
                .and_then(|engine| {
                    engine
                        .background(move |model| {
                            let text = crate::parakeet::whole_clip(model, samples, &[]).ok()?;
                            // Stored here, on the engine thread, so a release
                            // queued behind this round finds it.
                            on_engine
                                .inner
                                .lock()
                                .unwrap_or_else(|poison| poison.into_inner())
                                .round = Some(Round {
                                samples: length,
                                text: text.clone(),
                                release,
                            });
                            Some(text)
                        })
                        .ok()
                })
                .flatten()
                .flatten();
            let still_quiet = {
                let mut inner = capture
                    .inner
                    .lock()
                    .unwrap_or_else(|poison| poison.into_inner());
                inner.running = false;
                inner.last_cost = started.elapsed();
                release || inner.speech_end + QUIET_REUSE <= length
            };
            let Some(transcript) = transcript else {
                return;
            };
            tracing::info!(
                round_ms = length / 16,
                cost_ms = started.elapsed().as_millis() as u64,
                still_quiet,
                "round transcribed"
            );
            // Nothing said yet (a tone, a breath): nothing to prepare.
            if !still_quiet || !transcript.chars().any(char::is_alphanumeric) {
                return;
            }
            let context = CONTEXT
                .lock()
                .unwrap_or_else(|poison| poison.into_inner())
                .clone()
                .unwrap_or_default();
            let (_, selection) = crate::app_settings::transcription_selection();
            crate::dictation::config::dictation_profiles().speculate(
                transcript.trim(),
                &selection.language,
                &context,
            );
        });
    if let Err(error) = spawned {
        tracing::warn!(%error, "could not start a dictation round");
    }
}

// The fork's hooks into the recording itself (`dictation.rs`), kept here so
// that upstream's file carries as little of the fork as possible.

/// Quiet 20 ms frames before a release (300 ms) that mean the speaker had
/// finished, and the short tail such a release keeps.
const QUIET_BEFORE_RELEASE_FRAMES: usize = 15;
const QUIET_RELEASE_TAIL: Duration = Duration::from_millis(40);
/// With rounds on, 100 ms of quiet is enough, as much as a round's reuse
/// needs ([`QUIET_REUSE`]): the pause already started a round, and the short
/// tail must itself be quiet too. Phonon keeps no tail at all.
const QUIET_BEFORE_RELEASE_FRAMES_ROUNDS: usize = 5;
/// A pause this long (120 ms) starts a round.
const ROUND_PAUSE_FRAMES: usize = 6;

fn quiet_before_release() -> usize {
    if on() {
        QUIET_BEFORE_RELEASE_FRAMES_ROUNDS
    } else {
        QUIET_BEFORE_RELEASE_FRAMES
    }
}

/// The short tail a release at `ended_at` keeps when the speaker was already
/// quiet for a while before letting go: no word is still sounding, so the
/// capture ends almost at once instead of waiting out the base tail. Only
/// with rounds on: the owner reported lost and wrong words, and a short tail
/// can cut a last word the speech detector missed.
pub(super) fn quiet_release(
    recording: &super::Recording,
    ended_at: crate::audio::CaptureInstant,
    through: crate::audio::CaptureInstant,
) -> Option<Duration> {
    let released = recording.frame_at(ended_at);
    let tail_end = recording.frame_at(ended_at + QUIET_RELEASE_TAIL);
    let voice = &recording.voice;
    // Quiet before the release and all through the short tail: a sound
    // starting right after the key went up keeps the full tail.
    (on()
        && through >= ended_at + QUIET_RELEASE_TAIL
        && voice.frames() >= tail_end
        && released >= voice.first + quiet_before_release()
        && (released - quiet_before_release()..tail_end).all(|frame| !voice.is_speech(frame)))
    .then_some(QUIET_RELEASE_TAIL)
}

impl super::VoiceTrack {
    /// Where the last speech heard ends, in clip samples. Speech older than
    /// the kept history counts as ending where the history begins.
    pub(super) fn last_speech_end(&self) -> usize {
        (self.first..self.frames())
            .rev()
            .find(|&frame| self.is_speech(frame))
            .map_or(self.first, |frame| frame + 1)
            * Self::FRAME
    }

    /// Whether the last `frames` frames were all quiet.
    fn quiet_for(&self, frames: usize) -> bool {
        let heard = self.frames();
        heard >= self.first + frames && (heard - frames..heard).all(|frame| !self.is_speech(frame))
    }
}

impl super::DictationCapture {
    /// Tells this recording's rounds what has been recorded, so a pause can
    /// start one.
    pub fn rounds_tick(&self) {
        if let Some(recording) = self.recording.as_ref().filter(|r| r.intentional) {
            tick(
                recording.started_at.as_nanos(),
                &recording.samples,
                recording.voice.last_speech_end(),
                recording.voice.quiet_for(ROUND_PAUSE_FRAMES),
            );
        }
    }

    /// The shortcut was released: no pause round starts any more, and a
    /// speaker who talked up to the release gets a release round on what was
    /// recorded so far, run while the tail records ([`release_round`]).
    pub fn rounds_release(&self) {
        match self.recording.as_ref().filter(|r| r.intentional) {
            Some(recording) if on() => release_round(
                recording.started_at.as_nanos(),
                &recording.samples,
                recording.voice.last_speech_end(),
            ),
            _ => released(),
        }
    }
}
