//! The refiner's prompt, as the model card of Phonon's refiner revision
//! `2a2f6ef` (Phonon 1.1, `en_v6_avg`) describes it, written for this fork
//! from that description.
//!
//! System turn: the instruction, the writing-mode line, then each of these on
//! its own line, in this order, only when it has text: the vocabulary, the
//! screen's first 350 words, the last 40 words before the cursor, all with
//! whitespace collapsed. User turn: the transcript, through the join rule
//! when there is a Before-cursor line.
//!
//! The prompt is cut in two: [`fixed_part`] is the same for every dictation
//! in one writing mode, and the server keeps it read in that mode's slot;
//! [`context_part`] is what this dictation adds before its transcript.

use crate::dictation::vocabulary::VocabularyEntry;

pub(super) const SYSTEM_PROMPT: &str = "Rewrite the raw dictation transcript into the exact text the speaker intended. Fix recognition errors and technical terms, keep the speaker's wording and casing style, do not add or drop content.";
const VOCABULARY_PREFIX: &str = "Vocabulary the speaker may use: ";
const SCREEN_PREFIX: &str = "On screen: ";
const BEFORE_PREFIX: &str = "Before cursor: ";
/// The refiner was trained on screens of at most 350 words and the last 40
/// words before the cursor.
const SCREEN_WORDS: usize = 350;
const BEFORE_WORDS: usize = 40;
/// Saved terms the vocabulary line holds, less room for on-screen terms.
const VOCABULARY_TERMS: usize = 80 - super::SCREEN_RELEVANT;

/// `writing_modes` from the refiner's `phonon_refiner.json`.
pub(super) const MODES: [(&str, &str); 4] = [
    ("minimal", "Writing mode: minimal (notes and documents)."),
    ("casual", "Writing mode: casual (a chat message)."),
    ("formal", "Writing mode: formal (an email or document)."),
    (
        "prompt",
        "Writing mode: prompt (an instruction to an AI assistant).",
    ),
];

/// What one dictation's prompt carries besides the transcript.
#[derive(Clone, Copy, Default)]
pub(super) struct Context<'a> {
    /// On-screen terms that sound like the dictation (this fork's own
    /// addition), continuing the vocabulary line.
    pub(super) terms: &'a [String],
    /// The front window's text, for the On-screen line.
    pub(super) screen: Option<&'a str>,
    /// The focused field's text before the cursor.
    pub(super) before: Option<&'a str>,
}

/// Instruction, mode line and the saved vocabulary in its saved order.
pub(super) fn fixed_part(mode: &str, vocabulary: &[VocabularyEntry]) -> String {
    let mode_line = MODES
        .iter()
        .find(|(name, _)| *name == mode)
        .map_or(MODES[0].1, |(_, line)| line);
    let terms = saved_terms(vocabulary);
    let vocabulary = if terms.is_empty() {
        String::new()
    } else {
        format!("\n{VOCABULARY_PREFIX}{}", terms.join(", "))
    };
    format!("<|startoftext|><|im_start|>system\n{SYSTEM_PROMPT}\n{mode_line}{vocabulary}")
}

fn saved_terms(vocabulary: &[VocabularyEntry]) -> Vec<&str> {
    vocabulary
        .iter()
        .map(|entry| entry.term.trim())
        .filter(|term| !term.is_empty())
        .take(VOCABULARY_TERMS)
        .collect()
}

/// The rest of the system turn: on-screen terms not already saved, then the
/// On-screen and Before-cursor lines.
pub(super) fn context_part(vocabulary: &[VocabularyEntry], context: &Context<'_>) -> String {
    let mut part = String::new();
    let new: Vec<&str> = context
        .terms
        .iter()
        .map(|term| term.trim())
        .filter(|term| {
            !term.is_empty()
                && !vocabulary
                    .iter()
                    .any(|entry| entry.term.trim().eq_ignore_ascii_case(term))
        })
        .collect();
    if !new.is_empty() {
        if saved_terms(vocabulary).is_empty() {
            part.push('\n');
            part.push_str(VOCABULARY_PREFIX);
        } else {
            part.push_str(", ");
        }
        part.push_str(&new.join(", "));
    }
    let screen = context.screen.map(screen_text).unwrap_or_default();
    if !screen.is_empty() {
        part.push('\n');
        part.push_str(SCREEN_PREFIX);
        part.push_str(&screen);
    }
    let before = context.before.map(before_text).unwrap_or_default();
    if !before.is_empty() {
        part.push('\n');
        part.push_str(BEFORE_PREFIX);
        part.push_str(&before);
    }
    part
}

/// The user turn and the assistant's opening, thinking off.
pub(super) fn user_turn(spoken: &str, before: Option<&str>) -> String {
    let spoken = spoken.trim();
    let spoken = match before {
        Some(before) if !before_text(before).is_empty() => joined(before, spoken),
        _ => spoken.to_owned(),
    };
    format!(
        "<|im_end|>\n<|im_start|>user\n{spoken}<|im_end|>\n<|im_start|>assistant\n<think></think>"
    )
}

fn screen_text(text: &str) -> String {
    text.split_whitespace()
        .take(SCREEN_WORDS)
        .collect::<Vec<_>>()
        .join(" ")
}

fn before_text(text: &str) -> String {
    let words: Vec<&str> = text.split_whitespace().collect();
    words[words.len().saturating_sub(BEFORE_WORDS)..].join(" ")
}

/// Whether text before the cursor stops mid-sentence: it ends in a word, a
/// comma or a semicolon, once trailing spaces and tabs and then closing
/// quotes and brackets are set aside. A line break at its end starts afresh.
fn continues_sentence(before: &str) -> bool {
    let before = before.trim_end_matches([' ', '\t']);
    if before.ends_with(['\n', '\r']) {
        return false;
    }
    let before = before
        .trim_end()
        .trim_end_matches(['"', '\'', ')', ']', '}', '”', '’', '»']);
    before
        .chars()
        .next_back()
        .is_some_and(|last| last.is_alphanumeric() || last == ',' || last == ';')
}

/// The join rule: after text that stops mid-sentence the transcript's first
/// letter is lower-cased, unless its first word is "I" (or I'm, I'll, …) or
/// has another capital after its first letter (API, GitHub).
fn joined(before: &str, spoken: &str) -> String {
    if !continues_sentence(before) {
        return spoken.to_owned();
    }
    let Some(first) = spoken.chars().next() else {
        return spoken.to_owned();
    };
    if !(first.is_alphabetic() && first.is_uppercase()) {
        return spoken.to_owned();
    }
    let word = spoken.split_whitespace().next().unwrap_or_default();
    let core = word
        .trim_end_matches(|c: char| !(c.is_alphanumeric() || c == '_' || c == '\'' || c == '’'));
    if core == "I" || core.starts_with("I'") || core.starts_with("I’") {
        return spoken.to_owned();
    }
    if core.chars().skip(1).any(char::is_uppercase) {
        return spoken.to_owned();
    }
    let rest = &spoken[first.len_utf8()..];
    format!("{}{rest}", first.to_lowercase())
}
