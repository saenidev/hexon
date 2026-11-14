#!/usr/bin/env python3
"""Do rounds lose words? Replays the owner's own recordings through the
speakers into the running Hex and stops as the recording ends, the way he
released the key at the time, once with rounds off and once with them on.
Prints the heard text for both and marks clips where the two differ.

Usage: replay-rounds.py [N]     N clips (default 16); it plays aloud.
"""
import glob, json, os, re, subprocess, sys, time

HEX = "/Applications/Hex.app/Contents/MacOS/hex"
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

lost = 0
for (wav, phonon), off, on in zip(clips, heard[False], heard[True]):
    a, b = words(off), words(on)
    mark = "same " if a == b else ("SHORTER" if len(b) < len(a) else "differs")
    lost += mark == "SHORTER"
    print(f"[{mark}]\n   off: {off[:170]}\n   on : {on[:170]}")
print(f"\n{len(clips)} clips: rounds on gave fewer words on {lost}")
