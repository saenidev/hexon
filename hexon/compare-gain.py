#!/usr/bin/env python3
"""Is a quiet microphone costing accuracy?

Reports how loud the owner's stored recordings are, then transcribes each one
again after raising it to a normal level, and scores both against the referee
cached by compare-phonon.py (run that first).

Usage: compare-gain.py
"""
import array, glob, json, math, os, re, statistics, subprocess, tempfile, wave

HEX = "/Applications/Hexon.app/Contents/MacOS/hex"
CORPUS = os.path.expanduser("~/Library/Application Support/Phonon/Corpus")
CACHE = os.path.expanduser("~/Library/Application Support/hex-fork/compare-phonon.json")
FILLERS = {"um", "uh", "uhm", "umm", "er", "hmm", "mm"}


def words(text):
    out = [re.sub(r"[^a-z0-9']", "", w) for w in text.lower().replace("-", " ").split()]
    return [w for w in out if w and w not in FILLERS]


def errors(reference, heard):
    row = list(range(len(heard) + 1))
    for i, a in enumerate(reference, 1):
        diagonal, row[0] = row[0], i
        for j, b in enumerate(heard, 1):
            above = row[j]
            row[j] = diagonal if a == b else 1 + min(diagonal, above, row[j - 1])
            diagonal = above
    return row[-1]


cache = json.load(open(CACHE))
peaks, total, wrong, count = [], 0, {"as recorded": 0, "raised to a normal level": 0}, 0
by_level = {"quiet half": [0, 0], "loud half": [0, 0]}
rows = []
with tempfile.TemporaryDirectory() as tmp:
    for meta in sorted(glob.glob(CORPUS + "/*/metadata.json")):
        clip = os.path.basename(os.path.dirname(meta))
        entry = cache.get(clip)
        if not entry or not entry.get("hex") or not words(entry["referee"]):
            continue
        with wave.open(os.path.join(os.path.dirname(meta), "audio.wav")) as handle:
            samples = array.array("h", handle.readframes(handle.getnframes()))
        peak = max(1, max(abs(x) for x in samples))
        gain = min(0.7 * 32768 / peak, 40)
        louder = array.array("h", (max(-32768, min(32767, int(x * gain))) for x in samples))
        path = os.path.join(tmp, clip + ".wav")
        with wave.open(path, "wb") as out:
            out.setnchannels(1); out.setsampwidth(2); out.setframerate(16000); out.writeframes(louder.tobytes())
        text = subprocess.run([HEX, "transcribe", path], capture_output=True, text=True).stdout
        reference = words(entry["referee"])
        level = 20 * math.log10(peak / 32768)
        rows.append((level, len(reference), errors(reference, words(entry["hex"])), errors(reference, words(text))))

levels = sorted(r[0] for r in rows)
middle = levels[len(levels) // 2]
print(f"{len(rows)} recordings. Peak level: median {middle:.1f} dBFS, quietest tenth below {levels[len(levels) // 10]:.1f} dBFS (0 is full scale)")
total = sum(r[1] for r in rows)
print(f"  as recorded:              {sum(r[2] for r in rows)} wrong of {total} ({100 * sum(r[2] for r in rows) / total:.1f}%)")
print(f"  raised to a normal level: {sum(r[3] for r in rows)} wrong of {total} ({100 * sum(r[3] for r in rows) / total:.1f}%)")
for name, part in (("quiet half", [r for r in rows if r[0] < middle]), ("loud half", [r for r in rows if r[0] >= middle])):
    n = sum(r[1] for r in part)
    print(f"  {name}: as recorded {100 * sum(r[2] for r in part) / n:.1f}%, raised {100 * sum(r[3] for r in part) / n:.1f}%")
