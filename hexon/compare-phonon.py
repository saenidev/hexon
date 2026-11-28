#!/usr/bin/env python3
"""Phonon against this fork: which hears the same recordings more accurately.

The recordings are the dictations Phonon stored (its Corpus folder): real
speech, with the raw transcript Phonon's speech model produced at the time.
Each is transcribed again by the installed Hex (`hex transcribe`, whole clip)
and by a referee, Whisper large-v3-turbo, a different model family from both.
Nobody wrote down what was really said, so the referee stands in for the
truth: the error rates are "disagreement with Whisper", fair between the two
because both are Parakeet models, but not exact.

Usage: compare-phonon.py [--limit N] [--show N]
Results are cached in ~/Library/Application Support/hex-fork/compare-phonon.json.
"""
import glob, json, os, re, subprocess, sys, tempfile

HEX = "/Applications/Hexon.app/Contents/MacOS/hex"
CORPUS = os.path.expanduser("~/Library/Application Support/Phonon/Corpus")
CACHE = os.path.expanduser("~/Library/Application Support/hex-fork/compare-phonon.json")
REFEREE = "mlx-community/whisper-large-v3-turbo"
FILLERS = {"um", "uh", "uhm", "umm", "er", "hmm", "mm"}

args = sys.argv[1:]
limit = int(args[args.index("--limit") + 1]) if "--limit" in args else 10_000
show = int(args[args.index("--show") + 1]) if "--show" in args else 0


def words(text):
    text = text.lower().replace("-", " ")
    out = [re.sub(r"[^a-z0-9']", "", w) for w in text.split()]
    return [w for w in out if w and w not in FILLERS]


def errors(reference, heard):
    """Word edit distance between two word lists."""
    row = list(range(len(heard) + 1))
    for i, a in enumerate(reference, 1):
        diagonal, row[0] = row[0], i
        for j, b in enumerate(heard, 1):
            above = row[j]
            row[j] = diagonal if a == b else 1 + min(diagonal, above, row[j - 1])
            diagonal = above
    return row[-1]


cache = json.load(open(CACHE)) if os.path.isfile(CACHE) else {}
clips = []
for meta in sorted(glob.glob(CORPUS + "/*/metadata.json")):
    data = json.load(open(meta))
    if data.get("speech_detected") and data.get("raw_transcript", "").strip() and data.get("audio_duration_ms", 0) >= 1500:
        clips.append((data["id"], os.path.join(os.path.dirname(meta), "audio.wav"), data))
clips = clips[:limit]

# The referee, for clips not judged yet, in one process (the model loads once).
todo = [(i, wav) for i, wav, _ in clips if "referee" not in cache.get(i, {})]
if todo:
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
        json.dump(todo, handle)
    script = (
        "import json, sys, mlx_whisper\n"
        "out = {}\n"
        "for clip, wav in json.load(open(sys.argv[1])):\n"
        f"    out[clip] = mlx_whisper.transcribe(wav, path_or_hf_repo='{REFEREE}', language='en', condition_on_previous_text=False)['text']\n"
        "json.dump(out, open(sys.argv[1], 'w'))\n"
    )
    subprocess.run(["uv", "run", "--quiet", "--python", "3.12", "--with", "mlx-whisper", "python", "-c", script, handle.name],
                   check=True, env={**os.environ, "HF_HUB_OFFLINE": "1"})
    for clip, text in json.load(open(handle.name)).items():
        cache.setdefault(clip, {})["referee"] = text
    os.unlink(handle.name)

for clip, wav, _ in clips:
    if "hex" not in cache.setdefault(clip, {}):
        run = subprocess.run([HEX, "transcribe", wav], capture_output=True, text=True)
        cache[clip]["hex"] = run.stdout.strip() if run.returncode == 0 else None
os.makedirs(os.path.dirname(CACHE), exist_ok=True)
json.dump(cache, open(CACHE, "w"))

totals = {"phonon": 0, "hex": 0}
reference_words = 0
exact = {"phonon": 0, "hex": 0}
better = {"phonon": 0, "hex": 0, "tie": 0}
rows = []
for clip, _, data in clips:
    entry = cache[clip]
    if entry.get("hex") is None or not words(entry["referee"]):
        continue
    reference = words(entry["referee"])
    heard = {"phonon": words(data["raw_transcript"]), "hex": words(entry["hex"])}
    missed = {name: errors(reference, text) for name, text in heard.items()}
    reference_words += len(reference)
    for name in totals:
        totals[name] += missed[name]
        exact[name] += missed[name] == 0
    better["tie" if missed["phonon"] == missed["hex"] else min(missed, key=missed.get)] += 1
    rows.append((missed["phonon"] - missed["hex"], entry["referee"].strip(), data["raw_transcript"].strip(), entry["hex"]))

print(f"{len(rows)} recordings, {reference_words} words by the referee's count")
print(f"{'':<8}{'words wrong':>12}{'error rate':>12}{'clips with no error':>21}")
for name in ("phonon", "hex"):
    print(f"{name:<8}{totals[name]:>12}{100 * totals[name] / reference_words:>11.1f}%{exact[name]:>21}")
print(f"closer to the referee: Hex on {better['hex']} clips, Phonon on {better['phonon']}, equal on {better['tie']}")
for delta, referee, phonon, hex_text in sorted(rows, key=lambda r: -abs(r[0]))[:show]:
    print(f"\n[{'Hex' if delta > 0 else 'Phonon'} closer by {abs(delta)}]\n  referee: {referee[:200]}\n  phonon : {phonon[:200]}\n  hex    : {hex_text[:200]}")
