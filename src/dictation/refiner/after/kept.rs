//! Words the refiner dropped without a reason go back. The instruction is
//! to keep the speaker's wording, and on the owner's own dictations the
//! model sometimes deletes a word or two that the owner then typed back in
//! ("like", "so", "Dragons" from "Dungeons and Dragons").
//!
//! The answer is aligned with what was said, word for word, ignoring case
//! and punctuation. A run of at most three spoken words that is simply
//! missing between two aligned words (or after the last) comes back, unless
//! deleting it was the point: hesitations, a repeat of the words beside it,
//! or a self-correction ("no", "wait", "sorry", "I mean", "actually",
//! "scratch that"). Where the model changed words rather than deleted them,
//! and at the very start (the opener rule's place), nothing is put back.

/// Hesitations and filler words: deleting them is the rewrite's job. The
/// owner deletes a filler "like" ("realism is always like a good baseline")
/// in the owner's own edits, so it counts as one.
const HESITATIONS: [&str; 19] = [
    "um", "umm", "uh", "uhh", "er", "erm", "hmm", "mm", "ah", "like", "you", "know",
    // Discourse markers on their own ("so yeah", "okay"): the owner deletes
    // them in their own edits too.
    "so", "yeah", "okay", "ok", "well", "right", "anyway",
];
const CORRECTION_CUES: [&str; 9] = [
    "no",
    "wait",
    "sorry",
    "actually",
    "mean",
    "scratch",
    "nevermind",
    "never",
    "rather",
];
/// Words of spoken layout and punctuation.
const COMMAND_WORDS: [&str; 15] = [
    "line",
    "paragraph",
    "bullet",
    "comma",
    "period",
    "colon",
    "semicolon",
    "dash",
    "hyphen",
    "quote",
    "unquote",
    "bracket",
    "parenthesis",
    "exclamation",
    "question",
];
/// The longest run that is put back: longer deletions are the model's
/// restructuring, which the other passes and the guard judge.
const LONGEST: usize = 3;

struct Word<'a> {
    text: &'a str,
    key: String,
    start: usize,
}

fn words(text: &str) -> Vec<Word<'_>> {
    let mut out = Vec::new();
    let mut offset = 0;
    for piece in text.split_whitespace() {
        let start = offset + text[offset..].find(piece).unwrap_or(0);
        offset = start + piece.len();
        let key: String = piece
            .chars()
            .filter(|c| c.is_alphanumeric())
            .flat_map(char::to_lowercase)
            .collect();
        if !key.is_empty() {
            out.push(Word {
                text: piece,
                key,
                start,
            });
        }
    }
    out
}

/// The longest common subsequence of the two word lists, as index pairs.
fn aligned(spoken: &[Word<'_>], answer: &[Word<'_>]) -> Vec<(usize, usize)> {
    let (n, m) = (spoken.len(), answer.len());
    let mut table = vec![vec![0u16; m + 1]; n + 1];
    for i in (0..n).rev() {
        for j in (0..m).rev() {
            table[i][j] = if spoken[i].key == answer[j].key {
                table[i + 1][j + 1] + 1
            } else {
                table[i + 1][j].max(table[i][j + 1])
            };
        }
    }
    let (mut i, mut j) = (0, 0);
    let mut pairs = Vec::new();
    while i < n && j < m {
        if spoken[i].key == answer[j].key {
            pairs.push((i, j));
            i += 1;
            j += 1;
        } else if table[i + 1][j] >= table[i][j + 1] {
            i += 1;
        } else {
            j += 1;
        }
    }
    pairs
}

/// Whether deleting `gap` (spoken words `from..to`) was the point.
fn meant(spoken: &[Word<'_>], from: usize, to: usize) -> bool {
    let gap = &spoken[from..to];
    if gap.len() > LONGEST {
        return true;
    }
    // Spoken layout and punctuation ("new line", "bullet point", "comma"):
    // the model wrote them as what they say.
    if gap
        .iter()
        .any(|word| COMMAND_WORDS.contains(&word.key.as_str()))
    {
        return true;
    }
    // Shortly after a self-correction the model rebuilds the sentence
    // ("Friday. No wait, actually, Monday is better" -> "… on Monday.").
    if spoken[from.saturating_sub(8)..from]
        .iter()
        .any(|word| CORRECTION_CUES.contains(&word.key.as_str()))
    {
        return true;
    }
    // "you know" only as the pair; "you" alone is a word like any other.
    let keys: Vec<&str> = gap.iter().map(|word| word.key.as_str()).collect();
    if keys.iter().all(|key| HESITATIONS.contains(key))
        && (!keys.contains(&"you") && !keys.contains(&"know")
            || keys.windows(2).any(|w| w == ["you", "know"]))
    {
        return true;
    }
    if gap
        .iter()
        .any(|word| CORRECTION_CUES.contains(&word.key.as_str()))
    {
        return true;
    }
    // A correction cue right after the run ("dev, I mean main"): the run
    // was what got corrected.
    if spoken
        .get(to)
        .is_some_and(|word| CORRECTION_CUES.contains(&word.key.as_str()))
    {
        return true;
    }
    let same = |a: &[Word<'_>], b: &[Word<'_>]| a.iter().zip(b).all(|(x, y)| x.key == y.key);
    let len = gap.len();
    // "the the", "it's not gonna be a thing. it's not…": a repeat.
    (to + len <= spoken.len() && same(gap, &spoken[to..to + len]))
        || (from >= len && same(gap, &spoken[from - len..from]))
}

/// `answer` with the spoken words it dropped without a reason put back.
pub(super) fn restore(spoken: &str, answer: &str) -> String {
    let said = words(spoken);
    let wrote = words(answer);
    if said.is_empty() || wrote.is_empty() || said.len() > 400 {
        return answer.to_owned();
    }
    let pairs = aligned(&said, &wrote);
    if pairs.is_empty() {
        return answer.to_owned();
    }
    // (insert at this byte of the answer, the words to insert)
    // (insert at this byte of the answer, the words, whether the word after
    // them loses its sentence-start capital)
    let mut inserts: Vec<(usize, String, bool)> = Vec::new();
    let mut put = |at: usize, from: usize, to: usize, before_end: bool| {
        if meant(&said, from, to) {
            return;
        }
        let mut text: Vec<String> = said[from..to]
            .iter()
            .map(|word| {
                word.text
                    .trim_matches(|c: char| !c.is_alphanumeric() && c != '\'' && c != '’')
                    .to_owned()
            })
            .collect();
        // A capital that only started a spoken sentence doesn't carry over.
        if let Some(head) = text.first_mut()
            && from > 0
            && said[from - 1].text.ends_with(['.', '!', '?'])
            && head != "I"
            && !head.starts_with("I'")
            && !head.chars().skip(1).any(char::is_uppercase)
        {
            *head = head.to_lowercase();
        }
        let joined = text.join(" ");
        // Put back where a sentence starts, the words take the capital and
        // the next word gives it up, unless it was said with one.
        let sentence_start = !before_end && {
            let head = answer[..at].trim_end();
            head.is_empty() || head.ends_with(['.', '!', '?'])
        };
        let next_said_lower = said
            .get(to)
            .is_some_and(|word| word.text.starts_with(char::is_lowercase));
        inserts.push(if before_end {
            (at, format!(" {joined}"), false)
        } else if sentence_start {
            (
                at,
                format!("{} ", super::openers::capitalized(&joined)),
                next_said_lower,
            )
        } else {
            (at, format!("{joined} "), false)
        });
    };
    // A number the model wrote in digits takes the words around it in
    // ("$1.5 million" for "one point five million dollars").
    let numeric = |j: usize| {
        wrote.get(j).is_some_and(|word| {
            word.text
                .chars()
                .any(|c| c.is_ascii_digit() || matches!(c, '$' | '€' | '£' | '%'))
        })
    };
    let near_number = |j: usize| numeric(j) || (j > 0 && numeric(j - 1)) || numeric(j + 1);
    for window in pairs.windows(2) {
        let ((i1, j1), (i2, j2)) = (window[0], window[1]);
        // Only a pure deletion: the answer's words run on without a change.
        if j2 == j1 + 1 && i2 > i1 + 1 && !near_number(j1) && !near_number(j2) {
            put(wrote[j2].start, i1 + 1, i2, false);
        }
    }
    // Words dropped after the answer's last word ("… again please").
    if let Some(&(i_last, j_last)) = pairs.last()
        && j_last + 1 == wrote.len()
        && i_last + 1 < said.len()
        && !near_number(j_last)
    {
        let last = &wrote[j_last];
        let core_end = last.start
            + last
                .text
                .trim_end_matches(|c: char| !c.is_alphanumeric() && c != '\'' && c != '’')
                .len();
        put(core_end, i_last + 1, said.len(), true);
    }
    if inserts.is_empty() {
        return answer.to_owned();
    }
    let mut out = answer.to_owned();
    for (at, text, lower_next) in inserts.into_iter().rev() {
        if lower_next && let Some(first) = out[at..].chars().next() {
            let lower: String = first.to_lowercase().collect();
            out.replace_range(at..at + first.len_utf8(), &lower);
        }
        out.insert_str(at, &text);
    }
    out
}
