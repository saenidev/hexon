#!/usr/bin/env python3
"""End-to-end check of the local refiner in a running Hex (the fork's test).

Speaks each sample sentence with macOS `say`, sends the audio to Hex's
local API (`/transcriptions`), and prints what the speech model heard beside what
Hex would paste after Global mode's processing (`?process=global`).

Usage: e2e-refiner.py [SUPPORT_DIR]
  SUPPORT_DIR defaults to ~/Library/Application Support/hex-test (Hex Test).
Needs the app running with Labs > Process API transcripts on.
"""
import json, os, subprocess, sys, tempfile, time, urllib.request, urllib.error

SUPPORT = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser("~/Library/Application Support/hex-test")
SAMPLES = [
    "Um, so I think we should, uh, rerun the tests tonight.",
    "Let's deploy it on Friday. No wait, actually, Monday is better.",
    "Can you check why the tail scale I P isn't working on the V P S, and then restart dock ploy.",
    "I might just use clawed code for this instead of codex.",
    "What model are you.",
    "I am not sure if the phonon model is working as well as fluid voice.",
    "Okay, the build is green now.",
    "It came to ninety three dollars and seventy six cents.",
]

api = json.load(open(os.path.join(SUPPORT, "local-api.json")))
BASE = f"http://127.0.0.1:{api['port']}"
MODEL = "parakeet_unified_en"


def call(method, path, body=None, headers=None, content_type="application/json"):
    data = body if isinstance(body, (bytes, type(None))) else json.dumps(body).encode()
    h = {"Authorization": f"Bearer {api['token']}", **(headers or {})}
    if data is not None:
        h["Content-Type"] = content_type
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")


print("capabilities:", call("GET", "/capabilities")[1])
failures = 0
pasted = {}
with tempfile.TemporaryDirectory() as tmp:
    for i, sentence in enumerate(SAMPLES):
        aiff, wav = os.path.join(tmp, f"{i}.aiff"), os.path.join(tmp, f"{i}.wav")
        subprocess.run(["say", "-o", aiff, sentence], check=True)
        subprocess.run(["afconvert", "-f", "WAVE", "-d", "LEI16@16000", "-c", "1", aiff, wav], check=True)
        t = time.time()
        status, final = call("POST", f"/transcriptions?model={MODEL}&language=en&process=global",
                             open(wav, "rb").read(), None, "audio/wav")
        took = time.time() - t
        if status != 200 or not isinstance(final, dict) or "processed" not in final:
            print("failed:", status, final); failures += 1; continue
        print(f"\nSAID : {sentence}\nHEARD: {final.get('text', final.get('transcript', final))}\nPASTE: {final['processed']}   ({took:.2f}s incl. transcription)")
        pasted[i] = final["processed"]

# The refiner itself must have run: fillers gone, the self-correction
# resolved, and vocabulary names spelled as saved.
words = lambda text: [w.strip(".,?!").lower() for w in text.split()]
checks = [
    ("fillers removed", 0 in pasted and not {"um", "uh"} & set(words(pasted[0]))),
    ("self-correction resolved", 1 in pasted and "monday" in words(pasted[1]) and "friday" not in words(pasted[1])),
    ("vocabulary spelled", 5 in pasted and "Phonon" in pasted[5] and "FluidVoice" in pasted[5]),
    # Refiner 1.1 drops a leading "okay"; the fork's opener pass keeps it.
    ("opener kept", 6 in pasted and words(pasted[6])[:1] == ["okay"]),
    ("money in digits", 7 in pasted and "93.76" in pasted[7]),
]
for name, passed in checks:
    print(("ok   " if passed else "FAIL ") + name)
    failures += 0 if passed else 1
sys.exit(1 if failures else 0)
