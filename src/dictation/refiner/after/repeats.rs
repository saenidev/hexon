//! A restart the refiner kept: the same three or more words said twice in a
//! row ("it's not gonna be a thing. It's not gonna be a thing, and even if
//! …"). The speaker started over, so the first copy goes. Shorter repeats
//! ("testing, testing", "no, no") can be meant and stay.

/// The fewest words a repeat needs.
const SHORTEST: usize = 3;

fn key(word: &str) -> String {
    word.chars()
        .filter(|c| c.is_alphanumeric())
        .flat_map(char::to_lowercase)
        .collect()
}

/// `text` without the first copy of each back-to-back repeat.
pub(super) fn drop(text: &str) -> String {
    let mut text = text.to_owned();
    // Each pass removes one repeat; a dictation holds only a few.
    for _ in 0..8 {
        let words: Vec<(usize, &str)> = text
            .split_whitespace()
            .scan(0, |offset, word| {
                let start = *offset + text[*offset..].find(word).unwrap_or(0);
                *offset = start + word.len();
                Some((start, word))
            })
            .collect();
        let keys: Vec<String> = words.iter().map(|(_, word)| key(word)).collect();
        let found = (0..words.len()).find_map(|i| {
            let longest = (words.len() - i) / 2;
            (SHORTEST..=longest)
                .rev()
                .find(|&n| {
                    keys[i..i + n].iter().all(|k| !k.is_empty())
                        && keys[i..i + n] == keys[i + n..i + 2 * n]
                })
                .map(|n| (i, n))
        });
        let Some((i, n)) = found else {
            break;
        };
        let (from, to) = (words[i].0, words[i + n].0);
        // The second copy takes the first one's place, with its capital when
        // the first started a sentence.
        let starts_sentence = i == 0 || words[i - 1].1.ends_with(['.', '!', '?']);
        let rest = &text[to..];
        let rest = if starts_sentence {
            super::openers::capitalized(rest)
        } else {
            // Mid-sentence it keeps the first copy's case ("thing" or "Sam").
            let mut chars = rest.chars();
            let upper = words[i].1.chars().next().is_some_and(char::is_uppercase);
            match chars.next() {
                Some(first) if !upper => first.to_lowercase().chain(chars).collect(),
                Some(first) => std::iter::once(first).chain(chars).collect(),
                None => String::new(),
            }
        };
        text = format!("{}{rest}", &text[..from]);
    }
    text
}
