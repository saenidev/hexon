#!/usr/bin/env python3
"""Does the live stream hear worse than a whole-recording run?

For every dictation whose audio Hex kept (Labs > Keep recordings), transcribes
the saved recording whole (`hex transcribe`, Labs > Transcribe files) and
compares the words with what Hex heard at the time (History's raw text). The
log says whether that dictation came from the live stream or a whole-clip run,
so whole-clip dictations show how much two whole-clip runs differ on their own.

Usage: compare-stream.py [--show]    --show prints the differing words
"""
import datetime, difflib, json, os, re, subprocess, sys

HEX = "/Applications/Hexon.app/Contents/MacOS/hex"
SUPPORT = os.path.expanduser("~/Library/Application Support/hex")
show = "--show" in sys.argv

words = lambda text: [w for w in (re.sub(r"[^a-z0-9']", "", x.lower()) for x in text.split()) if w]
ansi = re.compile(r"\x1b\[[0-9;]*m")
sources = []
for line in open(os.path.join(SUPPORT, "logs/process.log"), errors="replace"):
    line = ansi.sub("", line)
    if "transcribed dictation" in line:
        at = datetime.datetime.fromisoformat(line[:26] + "+00:00").timestamp() * 1000
        sources.append((at, re.search(r'source="(\w+)"', line).group(1)))


def source(timestamp):
    near = [name for at, name in sources if abs(at - timestamp) < 4000]
    return near[0] if near else "unknown"


history = json.loads(subprocess.run([HEX, "history", "--raw", "--limit", "500", "--json"], capture_output=True, text=True).stdout)
totals = {}
for entry in history["entries"]:
    wav = os.path.join(SUPPORT, "history-audio", f"{entry['id']}.wav")
    if not os.path.isfile(wav):
        continue
    run = subprocess.run([HEX, "transcribe", wav], capture_output=True, text=True)
    if run.returncode != 0:
        print("could not transcribe", entry["id"], run.stderr.strip()[:120])
        continue
    then, whole = words(entry["raw_text"]), words(run.stdout)
    changed = [(op, then[a:b], whole[c:d]) for op, a, b, c, d in difflib.SequenceMatcher(a=then, b=whole, autojunk=False).get_opcodes() if op != "equal"]
    differing = sum(max(len(x), len(y)) for _, x, y in changed)
    kind = source(entry["timestamp_ms"])
    total = totals.setdefault(kind, {"dictations": 0, "words": 0, "differing": 0, "with_difference": 0})
    total["dictations"] += 1
    total["words"] += len(whole)
    total["differing"] += differing
    total["with_difference"] += 1 if changed else 0
    if show and changed:
        print(f"[{kind}] " + "; ".join(f"{' '.join(x) or '-'} => {' '.join(y) or '-'}" for _, x, y in changed))

print(f"{'heard by':<10}{'dictations':>11}{'with a difference':>19}{'words':>8}{'differing words':>17}{'rate':>8}")
for kind, total in sorted(totals.items()):
    rate = 100 * total["differing"] / max(1, total["words"])
    print(f"{kind:<10}{total['dictations']:>11}{total['with_difference']:>19}{total['words']:>8}{total['differing']:>17}{rate:>7.1f}%")
