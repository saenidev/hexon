//! Line breaks the refiner doesn't write itself: spoken "new paragraph" and
//! "new line" left as words, bullets that kept the words "bullet point",
//! dictated steps as a numbered list, and an email's greeting and sign-off
//! on their own lines.

use super::openers::capitalized;

/// `text` with its spoken layout made into lines, for writing `mode`.
pub(super) fn apply(text: &str, mode: &str) -> String {
    let mut text = spoken_breaks(text);
    text = bullets(&text);
    if mode != "casual" {
        text = steps(&text, mode == "prompt");
        text = list_capitals(&text);
    }
    if mode == "formal" {
        text = email(&text);
    }
    text
}

fn is_end(c: char) -> bool {
    matches!(c, '.' | '!' | '?' | ',' | ';' | ':')
}

/// A spoken "new paragraph" or "new line" standing alone between
/// punctuation (or at either end), as a break. "A new line of credit" and
/// "add a new paragraph about pricing" are not alone and stay.
fn spoken_breaks(text: &str) -> String {
    let mut out = text.to_owned();
    for (phrase, newline) in [("new paragraph", "\n\n"), ("new line", "\n")] {
        let mut from = 0;
        loop {
            let lower = out.to_lowercase();
            if lower.len() != out.len() {
                return out;
            }
            let Some(found) = lower[from..].find(phrase).map(|at| from + at) else {
                break;
            };
            let end = found + phrase.len();
            let before = out[..found].trim_end_matches(' ');
            let opens = before.is_empty() || before.ends_with(is_end) || before.ends_with('\n');
            let after = &out[end..];
            let closes = after.is_empty() || after.starts_with(is_end) || after.starts_with('\n');
            if !(opens && closes) {
                from = end;
                continue;
            }
            // The punctuation around the command goes with it; a sentence end
            // before it stays.
            let head = before.trim_end_matches([',', ';', ':']).trim_end();
            let tail = after
                .trim_start_matches(is_end)
                .trim_start_matches([' ', '\n']);
            let tail = if head.is_empty() || head.ends_with(['.', '!', '?', ':']) || newline == "\n"
            {
                capitalized(tail)
            } else {
                tail.to_owned()
            };
            let next = head.len() + newline.len();
            out = format!("{head}{newline}{tail}");
            from = next;
        }
    }
    out
}

/// Bullet lines that start with the words "bullet point" (or "bullet") lose
/// them, and two or more spoken bullets on one line become bullet lines.
fn bullets(text: &str) -> String {
    let markers = ["bullet point ", "bullet "];
    let lines: Vec<String> = text
        .split('\n')
        .map(|line| {
            let Some(item) = line.strip_prefix("- ").or_else(|| line.strip_prefix("• ")) else {
                return line.to_owned();
            };
            let lower = item.to_lowercase();
            match markers.iter().find(|marker| lower.starts_with(*marker)) {
                Some(marker) if lower.len() == item.len() => {
                    format!("- {}", capitalized(&item[marker.len()..]))
                }
                _ => line.to_owned(),
            }
        })
        .collect();
    let text = lines.join("\n");
    // "Bullet point apples, bullet point oranges, …" on one line.
    if text.contains('\n') || text.to_lowercase().len() != text.len() {
        return text;
    }
    let lower = text.to_lowercase();
    let starts: Vec<usize> = lower
        .match_indices("bullet point ")
        .map(|(at, _)| at)
        .filter(|&at| {
            let before = text[..at].trim_end();
            before.is_empty() || before.ends_with(is_end)
        })
        .collect();
    if starts.len() < 2 || starts[0] != 0 {
        return text;
    }
    let mut items = Vec::new();
    for (index, &start) in starts.iter().enumerate() {
        let end = starts.get(index + 1).copied().unwrap_or(text.len());
        let item = text[start + "bullet point ".len()..end]
            .trim()
            .trim_end_matches(is_end)
            .trim();
        if item.is_empty() {
            return text;
        }
        items.push(format!("- {}", capitalized(item)));
    }
    items.join("\n")
}

/// The ordinal a sentence-opening marker names: "One," "Two." "Step
/// three," and (`prose_ordinals`) "First," "Second,".
fn marker(words: &str, prose_ordinals: bool) -> Option<(usize, usize)> {
    const NUMBERS: [&str; 9] = [
        "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
    ];
    const ORDINALS: [&str; 9] = [
        "first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth",
    ];
    let lower = words.to_lowercase();
    if lower.len() != words.len() {
        return None;
    }
    let (lead, rest) = match lower.strip_prefix("step ") {
        Some(rest) => (5, rest),
        None => (0, lower.as_str()),
    };
    let word_end = rest
        .find(|c: char| !c.is_alphanumeric())
        .unwrap_or(rest.len());
    let word = &rest[..word_end];
    let number = NUMBERS
        .iter()
        .position(|n| *n == word)
        .or_else(|| {
            (prose_ordinals || lead > 0)
                .then(|| ORDINALS.iter().position(|n| *n == word))
                .flatten()
        })
        .or_else(|| {
            word.parse::<usize>()
                .ok()
                .filter(|n| (1..=9).contains(n))
                .map(|n| n - 1)
        })?;
    // The marker is followed by its own punctuation: "One," "2." "Step one:".
    let after = &rest[word_end..];
    let punct = after
        .chars()
        .next()
        .filter(|c| matches!(c, ',' | '.' | ':' | ')'))?;
    Some((number + 1, lead + word_end + punct.len_utf8()))
}

/// Dictated steps as a numbered list: two or more sentence-opening markers
/// numbered 1, 2, 3… in order, each item on its own line after the text
/// that led into them.
fn steps(text: &str, prose_ordinals: bool) -> String {
    if text.contains('\n') {
        return text.to_owned();
    }
    // Places where a sentence starts, and inline digit markers ("… 2. Run").
    let mut starts = vec![0];
    let bytes = text.as_bytes();
    for (at, c) in text.char_indices() {
        let next = at + c.len_utf8();
        if matches!(c, '.' | '!' | '?' | ':') && text[next..].starts_with(' ') {
            starts.push(next + 1);
        } else if c == ' '
            && bytes.get(next).is_some_and(|b| (b'1'..=b'9').contains(b))
            && bytes
                .get(next + 1)
                .is_some_and(|b| matches!(b, b'.' | b')'))
            && bytes.get(next + 2) == Some(&b' ')
        {
            starts.push(next);
        }
    }
    starts.dedup();
    let mut items: Vec<(usize, usize)> = Vec::new(); // (marker start, item start)
    for &start in &starts {
        if let Some((number, length)) = marker(&text[start..], prose_ordinals)
            && number == items.len() + 1
        {
            items.push((start, start + length));
        }
    }
    if items.len() < 2 {
        return text.to_owned();
    }
    let lead = text[..items[0].0].trim_end();
    let mut lines = Vec::new();
    if !lead.is_empty() {
        lines.push(lead.to_owned());
    }
    for (index, &(_, item_start)) in items.iter().enumerate() {
        let end = items.get(index + 1).map_or(text.len(), |next| next.0);
        let item = text[item_start..end].trim();
        if item.is_empty() {
            return text.to_owned();
        }
        lines.push(format!("{}. {}", index + 1, capitalized(item)));
    }
    lines.join("\n")
}

const GREETINGS: [&str; 9] = [
    "hi",
    "hello",
    "hey",
    "dear",
    "good morning",
    "good afternoon",
    "good evening",
    "greetings",
    "hiya",
];
const SIGN_OFFS: [&str; 14] = [
    "best regards",
    "kind regards",
    "warm regards",
    "warmest regards",
    "all the best",
    "many thanks",
    "thank you",
    "best wishes",
    "sincerely",
    "regards",
    "cheers",
    "thanks",
    "best",
    "yours",
];

/// An email's greeting ("Hi Dana,") and sign-off ("Best, Sam") on their own
/// lines, the body between them.
/// Numbered list items start with a capital, as a list is written.
fn list_capitals(text: &str) -> String {
    text.split('\n')
        .map(|line| {
            let digits = line.chars().take_while(char::is_ascii_digit).count();
            match line[digits..].strip_prefix(". ") {
                Some(item) if digits > 0 && digits < 3 => {
                    format!("{}. {}", &line[..digits], capitalized(item))
                }
                _ => line.to_owned(),
            }
        })
        .collect::<Vec<_>>()
        .join("\n")
}

fn email(text: &str) -> String {
    if text.to_lowercase().len() != text.len() {
        return text.to_owned();
    }
    // The model sometimes breaks the sign-off itself but runs the greeting
    // into the body: only the first line's greeting is left to place.
    if let Some((first, rest)) = text.split_once('\n') {
        let first = email_line(first, false);
        return format!("{first}\n{rest}");
    }
    email_line(text, true)
}

fn email_line(text: &str, sign_offs: bool) -> String {
    let lower = text.to_lowercase();
    let mut body_start = 0;
    let mut greeting = None;
    if let Some(word) = GREETINGS
        .iter()
        .find(|word| lower.starts_with(*word) && lower[word.len()..].starts_with([' ', ',']))
        && let Some(comma) = text.find(',')
        && comma <= word.len() + 40
        && !text[..comma].contains(['!', '?'])
    {
        greeting = Some(text[..=comma].to_owned());
        body_start = comma + 1;
    }
    let mut body_end = text.len();
    let mut sign_off = None;
    for phrase in SIGN_OFFS.iter().filter(|_| sign_offs) {
        // A sign-off is its own sentence near the end: "… today. Best, Sam."
        let Some(at) = lower.rfind(&format!(" {phrase}")) else {
            continue;
        };
        let at = at + 1;
        let before = text[..at].trim_end();
        if at <= body_start || !before.ends_with(['.', '!', '?']) {
            continue;
        }
        let rest = text[at + phrase.len()..]
            .trim_start_matches([',', '.'])
            .trim();
        let name = rest.trim_end_matches(['.', '!']);
        let words: Vec<&str> = name.split_whitespace().collect();
        if words.len() > 3
            || !words
                .iter()
                .all(|w| w.chars().next().is_some_and(char::is_uppercase))
        {
            continue;
        }
        let phrase_text = &text[at..at + phrase.len()];
        sign_off = Some(if name.is_empty() {
            phrase_text.to_owned()
        } else {
            format!("{phrase_text},\n{name}")
        });
        body_end = at;
        break;
    }
    if greeting.is_none() && sign_off.is_none() {
        return text.to_owned();
    }
    let body = text[body_start..body_end].trim();
    let mut parts = Vec::new();
    if let Some(greeting) = greeting {
        parts.push(greeting);
    }
    if !body.is_empty() {
        parts.push(capitalized(body));
    }
    if let Some(sign_off) = sign_off {
        parts.push(sign_off);
    }
    parts.join("\n\n")
}
