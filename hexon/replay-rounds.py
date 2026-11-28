#!/usr/bin/env python3
"""Do rounds lose words? Replays the owner's own recordings through the
speakers into the running Hex and stops as the recording ends, the way he
released the key at the time, once with rounds off and once with them on.
Prints the heard text for both and marks clips where the two differ.

Usage: replay-rounds.py [N]     N clips (default 16); it plays aloud.
"""
import glob, json, os, re, subprocess, sys, time

HEX = "/Applications/Hexon.app/Contents/MacOS/hex"
SUPPORT = os.path.expanduser("~/Library/Application Support/hex")
SWITCH = os.path.join(SUPPORT, "fork-rounds")
CORPUS = os.path.expanduser("~/Library/Application Support/Phonon/Corpus")
count = int(sys.argv[1]) if len(sys.argv) > 1 else 16
words = lambda t: [w for w in (re.sub(r"[^a-z0-9']", "", x.lower()) for x in t.split()) if w]


def hex(*args):
    return subprocess.run([HEX, *args], capture_output=True, text=True)


def idle():
    state = json.loads(hex("status", "--json").stdout)
    return state["capture"]["state"] == "idle"


clips = []
for meta in sorted(glob.glob(CORPUS + "/*/metadata.json")):
    data = json.load(open(meta))
    if data.get("speech_detected") and 2500 <= data.get("audio_duration_ms", 0) <= 9000 and len(data.get("raw_transcript", "").split()) >= 5:
        clips.append((os.path.join(os.path.dirname(meta), "audio.wav"), data["raw_transcript"].strip()))
clips = clips[:: max(1, len(clips) // count)][:count]

was_on = os.path.exists(SWITCH)
behaviour = hex("settings", "get", "recording_audio_behavior").stdout.strip().split()[-1]
hex("settings", "set", "recording_audio_behavior", "do_nothing")
heard = {False: [], True: []}
try:
    for rounds in (False, True):
        if rounds:
            open(SWITCH, "w").close()
        elif os.path.exists(SWITCH):
            os.remove(SWITCH)
        time.sleep(2.5)
        for wav, _ in clips:
            if not idle():
                print("Hex is busy; stopping"); sys.exit(1)
            hex("dictation", "start")
            time.sleep(0.6)
            subprocess.run(["afplay", wav], check=True)
            out = hex("dictation", "stop", "--print")
            heard[rounds].append(out.stdout.strip())
            time.sleep(0.8)
finally:
    hex("settings", "set", "recording_audio_behavior", behaviour)
    if was_on:
        open(SWITCH, "w").close()
    elif os.path.exists(SWITCH):
        os.remove(SWITCH)

cache = json.load(open(os.path.expanduser("~/Library/Application Support/hex-fork/compare-phonon.json")))


def errors(reference, got):
    row = list(range(len(got) + 1))
    for i, a in enumerate(reference, 1):
        diagonal, row[0] = row[0], i
        for j, b in enumerate(got, 1):
            above = row[j]
            row[j] = diagonal if a == b else 1 + min(diagonal, above, row[j - 1])
            diagonal = above
    return row[-1]


lost = 0
total = {"off": 0, "on": 0, "words": 0}
for (wav, phonon), off, on in zip(clips, heard[False], heard[True]):
    a, b = words(off), words(on)
    referee = cache.get(os.path.basename(os.path.dirname(wav)), {}).get("referee", "")
    truth = [w for w in words(referee) if w not in ("um", "uh")]
    if truth:
        total["words"] += len(truth)
        total["off"] += errors(truth, [w for w in a if w not in ("um", "uh")])
        total["on"] += errors(truth, [w for w in b if w not in ("um", "uh")])
    mark = "same " if a == b else ("SHORTER" if len(b) < len(a) else "differs")
    lost += mark == "SHORTER"
    if mark != "same ":
        print(f"[{mark}]\n   said: {referee.strip()[:170]}\n   off : {off[:170]}\n   on  : {on[:170]}")
print(f"\n{len(clips)} clips: rounds on gave fewer words on {lost}")
if total["words"]:
    print(f"against the referee ({total['words']} words): off {total['off']} wrong ({100*total['off']/total['words']:.1f}%), on {total['on']} wrong ({100*total['on']/total['words']:.1f}%)")
