#!/usr/bin/env python3
"""Acoustic end-to-end check of rounds: real microphone, real recording loop.

Starts a dictation in the running Hex, plays a sentence through the speakers
with `say`, waits a chosen pause, then stops with `--print` (nothing is
pasted) and times the stop. Runs each case with rounds off and on by creating
and removing the `fork-rounds` switch, and restores the switch and the
audio-while-dictating setting afterwards.

Usage: try-rounds.py            (the room must be quiet; it speaks aloud)
"""
import json, os, subprocess, sys, time

HEX = "/Applications/Hexon.app/Contents/MacOS/hex"
SWITCH = os.path.expanduser("~/Library/Application Support/hex/fork-rounds")
SENTENCES = [
    "Um, so I think we should, uh, rerun the tests tonight.",
    "Can you check why the deploy failed, and then restart the server once the build has finished and the logs look clean.",
]
PAUSES = [0.0, 0.4, 1.2]


def hex(*args):
    return subprocess.run([HEX, *args], capture_output=True, text=True)


def idle():
    state = json.loads(hex("status", "--json").stdout)
    return state["capture"]["state"] == "idle" and state["meeting"]["state"] == "idle"


def one(sentence, pause):
    if not idle():
        return None
    hex("dictation", "start")
    time.sleep(0.5)
    subprocess.run(["say", sentence], check=True)
    time.sleep(pause)
    started = time.time()
    out = hex("dictation", "stop", "--print")
    return (time.time() - started) * 1000, out.stdout.strip() or f"(exit {out.returncode}) {out.stderr.strip()[:80]}"


was_on = os.path.exists(SWITCH)
behaviour = hex("settings", "get", "recording_audio_behavior").stdout.strip().split()[-1]
hex("settings", "set", "recording_audio_behavior", "do_nothing")
try:
    for rounds in (False, True):
        if rounds:
            open(SWITCH, "w").close()
        elif os.path.exists(SWITCH):
            os.remove(SWITCH)
        time.sleep(2.5)  # the switch is re-read every two seconds
        print(f"\n== rounds {'on' if rounds else 'off'}")
        for sentence in SENTENCES:
            for pause in PAUSES:
                result = one(sentence, pause)
                if result is None:
                    print("Hex is busy; stopping"); sys.exit(1)
                print(f"pause {pause:.1f}s  stop took {result[0]:5.0f} ms  -> {result[1][:90]}")
                time.sleep(1.0)
finally:
    hex("settings", "set", "recording_audio_behavior", behaviour)
    if was_on:
        open(SWITCH, "w").close()
    elif os.path.exists(SWITCH):
        os.remove(SWITCH)
