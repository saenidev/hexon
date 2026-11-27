"""Scores one system's answer against a case's intended texts.

- strict: the same text, apart from curly quotes and spaces at line ends;
- loose: the same words, ignoring case, punctuation and line breaks;
- wer: word errors against the closest intended text, on loose words;
- lines: the same line and paragraph shape (layout-type cases only).
"""
import re

LAYOUT = {"layout", "email", "steps"}


def strict_form(text):
    text = (text or "").replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.strip().split("\n")]
    return "\n".join(lines)


def words(text):
    text = (text or "").lower().replace("’", "'").replace("‘", "'")
    out = []
    for token in re.sub(r"[^\w$%'+/@#.:-]", " ", text).split():
        token = token.strip(".:'-")
        if token:
            out.append(token)
    return out


def edits(a, b):
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        diagonal, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            above = row[j]
            row[j] = diagonal if x == y else 1 + min(diagonal, above, row[j - 1])
            diagonal = above
    return row[-1]


def shape(text):
    """Line structure: for each line, whether it has words; runs of blank lines count once."""
    out = []
    for line in strict_form(text).split("\n"):
        has = bool(words(line))
        if not has and out and out[-1] is False:
            continue
        out.append(has)
    while out and out[-1] is False:
        out.pop()
    return out


def score(case, answer):
    intended = case["intended"]
    s = strict_form(answer)
    w = words(answer)
    result = {
        "strict": any(s == strict_form(i) for i in intended),
        "loose": any(w == words(i) for i in intended),
        "wer": min(edits(words(i), w) / max(1, len(words(i))) for i in intended),
    }
    if case["category"] in LAYOUT:
        result["lines"] = any(shape(answer) == shape(i) for i in intended)
    return result
