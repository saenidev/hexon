//! Spoken phone numbers and amounts of money the refiner left in words,
//! written in digits. Only words become digits: nothing the model already
//! wrote with digits or symbols is touched, and a run that doesn't read as a
//! phone number or an amount stays as it was.

/// `text` with its spoken phone numbers and amounts in digits.
pub(super) fn apply(text: &str) -> String {
    let tokens = tokenize(text);
    let mut out = String::with_capacity(text.len());
    let mut at = 0;
    let mut index = 0;
    while index < tokens.len() {
        let found = phone(&tokens, index).or_else(|| money(&tokens, index));
        match found {
            Some((end, digits)) => {
                out.push_str(&text[at..tokens[index].start]);
                out.push_str(&digits);
                at = tokens[end - 1].end;
                index = end;
            }
            None => index += 1,
        }
    }
    out.push_str(&text[at..]);
    out
}

/// One word of the text, with its place: letters, digits, `-` or `'`
/// inside it; what lies between words is kept as written.
struct Token<'a> {
    word: String,
    start: usize,
    end: usize,
    /// The text between this word and the next.
    gap: &'a str,
}

fn tokenize(text: &str) -> Vec<Token<'_>> {
    fn push<'a>(tokens: &mut Vec<Token<'a>>, text: &'a str, from: usize, to: usize) {
        if let Some(last) = tokens.last_mut() {
            last.gap = &text[last.end..from];
        }
        tokens.push(Token {
            word: text[from..to].to_lowercase().replace('’', "'"),
            start: from,
            end: to,
            gap: "",
        });
    }
    let mut tokens: Vec<Token<'_>> = Vec::new();
    let mut start = None;
    let inside = |c: char| c.is_alphanumeric() || c == '\'' || c == '’' || c == '-';
    for (i, c) in text.char_indices() {
        match (start, inside(c)) {
            (None, true) => start = Some(i),
            (Some(from), false) => {
                push(&mut tokens, text, from, i);
                start = None;
            }
            _ => {}
        }
    }
    if let Some(from) = start {
        push(&mut tokens, text, from, text.len());
    }
    if let Some(last) = tokens.last_mut() {
        last.gap = &text[last.end..];
    }
    tokens
}

fn digit(word: &str) -> Option<char> {
    Some(match word {
        "zero" | "oh" | "o" => '0',
        "one" => '1',
        "two" => '2',
        "three" => '3',
        "four" => '4',
        "five" => '5',
        "six" => '6',
        "seven" => '7',
        "eight" => '8',
        "nine" => '9',
        _ => return None,
    })
}

/// Whether the text between two words of a phone number may join them: a
/// space, a comma, a hyphen or a dot.
fn phone_gap(gap: &str) -> bool {
    !gap.is_empty() && gap.chars().all(|c| matches!(c, ' ' | ',' | '-' | '.'))
}

/// A spoken phone number starting at `from`: digit words (and "double" or
/// "triple" before one), at least four of them, 7, 10 or 11 digits in all,
/// and not starting with "oh" (as in "oh, one more thing").
fn phone(tokens: &[Token<'_>], from: usize) -> Option<(usize, String)> {
    if matches!(tokens[from].word.as_str(), "oh" | "o") {
        return None;
    }
    let mut digits = String::new();
    let mut spoken = 0;
    let mut end = from;
    let mut index = from;
    while index < tokens.len() {
        let word = tokens[index].word.as_str();
        let (taken, count) = match word {
            "double" | "triple" => match tokens.get(index + 1).and_then(|next| digit(&next.word)) {
                Some(d) if phone_gap(tokens[index].gap) => {
                    let times = if word == "double" { 2 } else { 3 };
                    (std::iter::repeat_n(d, times).collect::<String>(), 2)
                }
                _ => break,
            },
            _ => match digit(word) {
                Some(d) => (d.to_string(), 1),
                None => break,
            },
        };
        digits.push_str(&taken);
        spoken += 1;
        index += count;
        end = index;
        if index >= tokens.len() || !phone_gap(tokens[index - 1].gap) {
            break;
        }
    }
    if spoken < 4 {
        return None;
    }
    let formatted = match digits.len() {
        7 => format!("{}-{}", &digits[..3], &digits[3..]),
        10 => format!("{}-{}-{}", &digits[..3], &digits[3..6], &digits[6..]),
        11 if digits.starts_with('1') => {
            format!("1-{}-{}-{}", &digits[1..4], &digits[4..7], &digits[7..])
        }
        _ => return None,
    };
    Some((end, formatted))
}

fn small(word: &str) -> Option<u64> {
    const UNITS: [&str; 20] = [
        "zero",
        "one",
        "two",
        "three",
        "four",
        "five",
        "six",
        "seven",
        "eight",
        "nine",
        "ten",
        "eleven",
        "twelve",
        "thirteen",
        "fourteen",
        "fifteen",
        "sixteen",
        "seventeen",
        "eighteen",
        "nineteen",
    ];
    const TENS: [&str; 8] = [
        "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety",
    ];
    if let Some(unit) = UNITS.iter().position(|unit| *unit == word) {
        return Some(unit as u64);
    }
    if let Some(ten) = TENS.iter().position(|ten| *ten == word) {
        return Some(20 + 10 * ten as u64);
    }
    // "forty-five"
    let (ten, unit) = word.split_once('-')?;
    let ten = TENS.iter().position(|t| *t == ten)?;
    let unit = UNITS[1..10].iter().position(|u| *u == unit)?;
    Some(20 + 10 * ten as u64 + 1 + unit as u64)
}

/// A spoken whole number from `from`: "two thousand four hundred", "forty
/// five", "twenty five hundred", "a hundred and twelve". The words must be
/// joined by plain spaces. Returns where it ends and its value.
fn cardinal(tokens: &[Token<'_>], from: usize) -> Option<(usize, u64)> {
    let mut total: u64 = 0;
    let mut current: u64 = 0;
    let mut index = from;
    let mut any = false;
    let mut end = from;
    while index < tokens.len() {
        let word = tokens[index].word.as_str();
        if index > from && tokens[index - 1].gap != " " {
            break;
        }
        if let Some(value) = small(word) {
            // "forty five": a unit may follow a ten, nothing else may
            // follow a number without a scale word between.
            if any
                && !current.is_multiple_of(100)
                && !(current.is_multiple_of(10) && current % 100 >= 20 && value < 10)
            {
                break;
            }
            current += value;
        } else if word == "a"
            && !any
            && matches!(
                tokens.get(index + 1).map(|t| t.word.as_str()),
                Some("hundred" | "thousand")
            )
        {
            current = 1;
        } else if word == "hundred" && any {
            current = current.max(1) * 100;
        } else if word == "thousand" && any {
            total += current.max(1) * 1_000;
            current = 0;
        } else if word == "million" && any {
            total += current.max(1) * 1_000_000;
            current = 0;
        } else if word == "and"
            && any
            && current.is_multiple_of(100)
            && small(tokens.get(index + 1).map_or("", |t| t.word.as_str())).is_some()
        {
            index += 1;
            continue;
        } else {
            break;
        }
        any = true;
        index += 1;
        end = index;
    }
    (end > from && any).then_some((end, total + current))
}

fn grouped(value: u64) -> String {
    // Groups of three from the right, joined left to right with commas.
    let digits = value.to_string().into_bytes();
    let groups: Vec<&str> = digits
        .rchunks(3)
        .rev()
        .map(|group| std::str::from_utf8(group).unwrap_or_default())
        .collect();
    groups.join(",")
}

fn currency(word: &str) -> Option<&'static str> {
    match word {
        "dollar" | "dollars" => Some("$"),
        "euro" | "euros" => Some("€"),
        _ => None,
    }
}

/// A spoken amount of money from `from`: "forty five dollars", "ninety
/// three dollars and seventy six cents", "one point five million dollars".
fn money(tokens: &[Token<'_>], from: usize) -> Option<(usize, String)> {
    let (after, whole) = cardinal(tokens, from)?;
    // "one point five million dollars"
    if tokens.get(after).is_some_and(|t| t.word == "point") && tokens[after - 1].gap == " " {
        let mut index = after + 1;
        let mut fraction = String::new();
        while let Some(d) = tokens.get(index).and_then(|t| digit(&t.word)) {
            if tokens[index - 1].gap != " " {
                break;
            }
            fraction.push(d);
            index += 1;
        }
        let scale = tokens.get(index).map(|t| t.word.as_str());
        if fraction.is_empty() || !matches!(scale, Some("million" | "billion" | "thousand")) {
            return None;
        }
        let symbol = tokens.get(index + 1).and_then(|t| currency(&t.word))?;
        if tokens[index].gap != " " {
            return None;
        }
        return Some((index + 2, format!("{symbol}{whole}.{fraction} {}", scale?)));
    }
    let unit = tokens.get(after)?;
    let symbol = currency(&unit.word)?;
    if tokens[after - 1].gap != " " {
        return None;
    }
    // "… dollars and seventy six cents"
    if unit.gap == " "
        && tokens.get(after + 1).is_some_and(|t| t.word == "and")
        && let Some((cents_end, cents)) = cardinal(tokens, after + 2)
        && cents < 100
        && tokens
            .get(cents_end)
            .is_some_and(|t| t.word == "cents" || t.word == "cent")
        && tokens[cents_end - 1].gap == " "
    {
        return Some((
            cents_end + 1,
            format!("{symbol}{}.{cents:02}", grouped(whole)),
        ));
    }
    Some((after + 1, format!("{symbol}{}", grouped(whole))))
}
