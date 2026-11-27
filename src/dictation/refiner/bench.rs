//! `hex dev refine` (fork): the refiner as a JSONL filter for the benchmark
//! in `fork/bench`. Each input line is one dictation:
//!
//! ```json
//! {"id": "x", "text": "...", "mode": "minimal", "screen": "...", "before": "...",
//!  "vocabulary": ["Term", {"term": "Term", "sounds_like": ["..."]}],
//!  "options": {"context_lines": true, "screen_terms": false, "after": true},
//!  "show_prompt": false, "prompt_only": false, "answer": null, "read_ahead": false}
//! ```
//!
//! and each output line its answer: the text Hex would paste, the server's
//! timings, and the reason when it fell back to the transcript. The server is
//! this process's own, with `HEX_REFINER_MODEL` choosing the model file.

use std::io::{BufRead as _, Write as _};
use std::sync::atomic::AtomicBool;
use std::time::{Duration, Instant};

use color_eyre::eyre::Result;
use serde_json::{Value, json};

use crate::dictation::vocabulary::VocabularyEntry;

pub(crate) fn run() -> Result<()> {
    let stdin = std::io::stdin();
    let mut out = std::io::stdout().lock();
    for line in stdin.lock().lines() {
        let line = line?;
        if line.trim().is_empty() {
            continue;
        }
        let reply = match serde_json::from_str::<Value>(&line) {
            Ok(request) => answer(&request),
            Err(error) => json!({ "error": error.to_string() }),
        };
        writeln!(out, "{reply}")?;
        out.flush()?;
    }
    Ok(())
}

fn answer(request: &Value) -> Value {
    // As a dictation's processing does before the rewrite, with Labs ›
    // Remove filler words on (`"fillers": false` turns it off).
    let heard = request["text"].as_str().unwrap_or_default();
    let stripped;
    let text = if request["fillers"].as_bool().unwrap_or(true) {
        stripped = crate::dictation::filler_words::apply(heard);
        stripped.as_str()
    } else {
        heard
    };
    let mode = request["mode"].as_str().unwrap_or("minimal");
    let screen = request["screen"].as_str().unwrap_or_default();
    let before = request["before"].as_str();
    let vocabulary: Vec<VocabularyEntry> = request["vocabulary"]
        .as_array()
        .map(|terms| {
            terms
                .iter()
                .filter_map(|term| serde_json::from_value(term.clone()).ok())
                .collect()
        })
        .unwrap_or_default();
    let known: Vec<String> = vocabulary.iter().map(|entry| entry.term.clone()).collect();
    let candidates = if screen.is_empty() {
        Vec::new()
    } else {
        crate::dictation::screen_vocabulary::extract_up_to(screen, &known, super::SCREEN_CANDIDATES)
    };
    let defaults = super::Options::default();
    let flag = |name: &str, default: bool| request["options"][name].as_bool().unwrap_or(default);
    let options = super::Options {
        context_lines: flag("context_lines", defaults.context_lines),
        screen_terms: flag("screen_terms", defaults.screen_terms),
        after: flag("after", defaults.after),
    };
    let request_for = super::Request {
        transcript: text,
        mode,
        screen,
        candidates: &candidates,
        before,
        vocabulary: &vocabulary,
        options,
    };
    // The passes after the model alone, on a given answer
    // (fork/bench/check_passes.py).
    if let Some(given) = request["answer"].as_str() {
        return json!({ "id": request["id"], "text": super::after::apply(text, given, mode) });
    }
    // The prompt alone, without the server (fork/bench/check_prompt.py).
    if request["prompt_only"].as_bool().unwrap_or(false) {
        let composed = super::compose(&request_for);
        return json!({ "id": request["id"], "prompt": composed.prompt, "spoken": composed.spoken });
    }
    // What a capture does while the speaker talks: read the fixed part and
    // the context lines ahead, then time only the release's request.
    if request["read_ahead"].as_bool().unwrap_or(false)
        && let Ok(port) = super::server_port(Duration::from_secs(120))
    {
        let _ = super::read_context(
            port,
            mode,
            &vocabulary,
            screen,
            before,
            Duration::from_secs(30),
        );
    }
    let started = Instant::now();
    let outcome = super::refine_with(
        &request_for,
        started + Duration::from_secs(120),
        &AtomicBool::new(false),
    );
    let ms = started.elapsed().as_secs_f64() * 1000.0;
    let show_prompt = request["show_prompt"].as_bool().unwrap_or(false);
    match outcome {
        Ok(refined) => json!({
            "id": request["id"],
            "text": refined.text,
            "ms": ms,
            "server_ms": refined.server_ms,
            "read_tokens": refined.read_tokens,
            "written_tokens": refined.written_tokens,
            "cached": refined.cached,
            "prompt": show_prompt.then_some(refined.prompt),
        }),
        // Hex pastes the (processed) transcript when the rewrite fails.
        Err(error) => json!({
            "id": request["id"],
            "text": text,
            "ms": ms,
            "fallback": error.to_string(),
        }),
    }
}
