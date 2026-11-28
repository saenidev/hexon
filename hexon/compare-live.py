#!/usr/bin/env python3
"""Hex's live stream against Hex's whole-clip run, on the same recordings.

Feeds each recording Phonon stored to the running Hex's live transcription
stream (local API `/streams`, the engine dictation streams on) and scores the
result beside the whole-clip transcript and the referee already cached by
compare-phonon.py (run that first).

Usage: compare-live.py [--show N]
"""
import glob, json, os, sys, urllib.request, urllib.error, wave
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

SUPPORT = os.path.expanduser("~/Library/Application Support/hex")
CORPUS = os.path.expanduser("~/Library/Application Support/Phonon/Corpus")
CACHE = os.path.expanduser("~/Library/Application Support/hex-fork/compare-phonon.json")
show = int(sys.argv[sys.argv.index("--show") + 1]) if "--show" in sys.argv else 0
api = json.load(open(os.path.join(SUPPORT, "local-api.json")))
BASE = f"http://127.0.0.1:{api['port']}"
import re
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


def call(method, path, body=None, headers=None, kind="application/json"):
    data = body if isinstance(body, (bytes, type(None))) else json.dumps(body).encode()
    h = {"Authorization": f"Bearer {api['token']}", **(headers or {})}
    if data is not None:
        h["Content-Type"] = kind
    try:
        with urllib.request.urlopen(urllib.request.Request(BASE + path, data=data, method=method, headers=h), timeout=120) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")


def live(wav):
    with wave.open(wav) as handle:
        pcm = handle.readframes(handle.getnframes())
    status, stream = call("POST", "/streams", {"sampleFormat": "s16le", "sampleRate": 16000})
    if status != 201:
        return None, f"{status} {stream}"
    own = {"X-Hex-Stream-Token": stream["ownerToken"]}
    for at in range(0, len(pcm), 5120):  # 160 ms, as dictation feeds it
        status, body = call("POST", f"/streams/{stream['id']}/audio", pcm[at:at + 5120], own, "application/octet-stream")
        if status != 204:
            return None, f"audio {status} {body}"
    status, final = call("POST", f"/streams/{stream['id']}/finish", b"", own)
    return (final["text"], None) if status == 200 else (None, f"finish {status} {final}")


cache = json.load(open(CACHE))
failed = 0
for meta in sorted(glob.glob(CORPUS + "/*/metadata.json")):
    clip = os.path.basename(os.path.dirname(meta))
    entry = cache.get(clip)
    if not entry or entry.get("hex") is None or "live" in entry:
        continue
    text, error = live(os.path.join(os.path.dirname(meta), "audio.wav"))
    if error:
        failed += 1
        if failed <= 3:
            print("stream failed:", error[:200])
        if failed > 8:
            break
        continue
    entry["live"] = text
json.dump(cache, open(CACHE, "w"))

total = {"whole": 0, "live": 0}; count = 0; exact = {"whole": 0, "live": 0}; better = {"whole": 0, "live": 0, "tie": 0}; rows = []
for entry in cache.values():
    if entry.get("hex") is None or "live" not in entry or not words(entry["referee"]):
        continue
    reference = words(entry["referee"])
    missed = {"whole": errors(reference, words(entry["hex"])), "live": errors(reference, words(entry["live"]))}
    count += len(reference)
    for name in total:
        total[name] += missed[name]; exact[name] += missed[name] == 0
    better["tie" if missed["whole"] == missed["live"] else ("whole" if missed["whole"] < missed["live"] else "live")] += 1
    rows.append((missed["live"] - missed["whole"], entry["referee"].strip(), entry["hex"], entry["live"]))
print(f"{len(rows)} recordings, {count} words by the referee's count ({failed} streams failed)")
print(f"{'':<12}{'words wrong':>12}{'error rate':>12}{'clips with no error':>21}")
for name, label in (("whole", "whole clip"), ("live", "live stream")):
    print(f"{label:<12}{total[name]:>12}{100 * total[name] / max(1, count):>11.1f}%{exact[name]:>21}")
print(f"closer to the referee: whole clip on {better['whole']} clips, live stream on {better['live']}, equal on {better['tie']}")
for delta, referee, whole, live_text in sorted(rows, key=lambda r: -abs(r[0]))[:show]:
    print(f"\n[{'whole clip' if delta > 0 else 'live'} closer by {abs(delta)}]\n  referee: {referee[:180]}\n  whole  : {whole[:180]}\n  live   : {live_text[:180]}")
