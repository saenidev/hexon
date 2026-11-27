//! A leading discourse opener ("Okay, …", "So …", "Well, …") the refiner
//! dropped goes back in front: it is the speaker's own wording, and the
//! instruction is to keep it. Not in formal writing, where an email or a
//! document rarely starts that way.

/// Words that open a dictation as speech does, lowercase, and whether a
/// comma follows each. Not "so": on the owner's own edited dictations a
/// leading "so" the model dropped stayed dropped, as Phonon's reviewers
/// chose too, while "okay" and "yeah" were kept every time.
const OPENERS: [(&str, bool); 9] = [
    ("okay", true),
    ("ok", true),
    ("alright", true),
    ("well", true),
    ("yeah", true),
    ("right", true),
    ("anyway", true),
    ("now", true),
    ("and", false),
];
/// Hesitations before an opener, which never come back.
const HESITATIONS: [&str; 7] = ["um", "umm", "uh", "uhh", "er", "erm", "hmm"];

fn bare(word: &str) -> String {
    word.trim_matches(|c: char| !c.is_alphanumeric() && c != '\'' && c != '’')
        .to_lowercase()
}

fn opener(word: &str) -> Option<(&'static str, bool)> {
    let word = bare(word);
    OPENERS
        .iter()
        .find(|(opener, _)| *opener == word)
        .map(|(opener, comma)| (if *opener == "ok" { "okay" } else { *opener }, *comma))
}

/// `answer` with the openers `spoken` starts with put back in front, when
/// the answer starts with the word that followed them.
pub(super) fn restore(spoken: &str, answer: &str, mode: &str) -> String {
    if mode == "formal" {
        return answer.to_owned();
    }
    let words: Vec<&str> = spoken.split_whitespace().collect();
    let mut first = 0;
    while words
        .get(first)
        .is_some_and(|word| HESITATIONS.contains(&bare(word).as_str()))
    {
        first += 1;
    }
    let mut after = first;
    while words.get(after).is_some_and(|word| opener(word).is_some()) {
        after += 1;
    }
    let (Some(next), true) = (words.get(after), after > first) else {
        return answer.to_owned();
    };
    let Some(answer_first) = answer.split_whitespace().next() else {
        return answer.to_owned();
    };
    // Kept already, or the answer starts elsewhere (a correction, a rewrite).
    if opener(answer_first).is_some() || bare(answer_first) != bare(next) {
        return answer.to_owned();
    }
    let openers: Vec<(&str, bool)> = words[first..after]
        .iter()
        .filter_map(|w| opener(w))
        .collect();
    let mut prefix = String::new();
    for (index, (word, comma)) in openers.iter().enumerate() {
        if index > 0 {
            prefix.push(' ');
        }
        prefix.push_str(word);
        // "Okay, so the build…", "Well, okay, the build…".
        if *comma {
            prefix.push(',');
        }
    }
    // A lowercase answer (casual writing) gets a lowercase opener.
    if !answer.trim_start().starts_with(char::is_lowercase) {
        prefix = capitalized(&prefix);
    }
    // The answer's first word is no longer the first: it takes the case it
    // was said with ("Okay, so the…" but "Okay, Sam said…").
    let rest = answer.trim_start();
    // After "Okay." a capital only starts the sentence; "I" keeps its own.
    let sentence_start = words[after - 1].ends_with(['.', '!', '?']);
    let core = bare(next);
    let spoken_capital = next.chars().next().is_some_and(char::is_uppercase)
        && (!sentence_start || core == "i" || core.starts_with("i'") || core.starts_with("i’"));
    let rest = if spoken_capital || answer_first.chars().skip(1).any(char::is_uppercase) {
        rest.to_owned()
    } else {
        let mut chars = rest.chars();
        chars
            .next()
            .map(|c| c.to_lowercase().chain(chars).collect())
            .unwrap_or_default()
    };
    format!("{prefix} {rest}")
}

pub(super) fn capitalized(text: &str) -> String {
    let mut chars = text.chars();
    chars
        .next()
        .map(|c| c.to_uppercase().chain(chars).collect())
        .unwrap_or_default()
}
