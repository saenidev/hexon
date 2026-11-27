//! This fork's deterministic passes over the refiner's answer. Each one
//! looks at what was said and what the model wrote, and changes the answer
//! only where its rule says so; anything else passes through unchanged.

mod kept;
mod lines;
mod numbers;
mod openers;
mod repeats;

/// The answer after every pass, for `spoken` in writing `mode`.
pub(crate) fn apply(spoken: &str, answer: &str, mode: &str) -> String {
    let text = kept::restore(spoken, answer);
    let text = repeats::drop(&text);
    let text = openers::restore(spoken, &text, mode);
    let text = lines::apply(&text, mode);
    numbers::apply(&text)
}
