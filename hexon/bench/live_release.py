#!/usr/bin/env python3
"""The whole dictation, live and silent: real recordings played in real time
into the BlackHole 2ch loopback device, which a running Hex Test.app records
as its microphone (its settings name it). Each clip is a dictation driven
through Hex's own shortcut state machine (`hex dictation start`, then
`hex dictation stop --print` the moment the audio ends, as a key release
would), so the release tail, rounds, the speech model and the refiner all
run as they do for a real dictation; nothing is pasted.

Measures the time from the release to the processed text (minus the CLI's
own start-up, measured once), and the text, scored against Whisper's hearing
and the owner's edits. With --rounds both settings run, off then on, and the
clips where rounds change the words are listed.

Run with a Python that has sounddevice and numpy, e.g.
  ~/.local/share/uv/tools/mlx-audio/bin/python hexon/bench/live_release.py --rounds
Needs Hex Test.app running (hexon/bench/README or hexon/README "Test it").
"""
import argparse, glob, json, os, statistics, subprocess, sys, time, wave

import numpy as np
import sounddevice as sd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from score import words, edits  # noqa: E402

APP = os.environ.get("HEX_TEST_APP", os.path.join(HERE, "../../target/app/Hex Test.app/Contents/MacOS/hex"))
SUPPORT = os.path.expanduser("~/Library/Application Support/hex-test")
SWITCH = os.path.join(SUPPORT, "fork-rounds")
CORPUS = os.path.expanduser("~/Library/Application Support/Phonon/Corpus")
REFEREE = os.path.expanduser("~/Library/Application Support/hex-fork/compare-phonon.json")
DEVICE = "BlackHole 2ch"
FILLERS = {"um", "uh", "uhm", "umm", "er", "erm", "hmm", "mm", "ah", "like"}


def clean(text):
    return [w for w in words(text) if w not in FILLERS]


def hex_cli(*args, timeout=90):
    started = time.time()
    out = subprocess.run([APP, *args], capture_output=True, text=True, timeout=timeout)
    return out, (time.time() - started) * 1000


def state():
    out, _ = hex_cli("status", "--json")
    return json.loads(out.stdout)["capture"]["state"]


def clips(limit, longest_s):
    referee = json.load(open(REFEREE))
    chosen = []
    for meta_path in sorted(glob.glob(os.path.join(CORPUS, "*/metadata.json"))):
        meta = json.load(open(meta_path))
        whisper = (referee.get(meta["id"]) or {}).get("referee", "").strip()
        duration = meta.get("audio_duration_ms", 0)
        if not whisper or len(whisper.split()) < 4 or not 2000 <= duration <= longest_s * 1000:
            continue
        edit = meta.get("user_edit") or {}
        gold = edit.get("edited_text") if edit.get("outcome") in ("correction", "style", "unchanged") else None
        chosen.append({"id": meta["id"], "wav": os.path.join(os.path.dirname(meta_path), "audio.wav"),
                       "whisper": whisper, "gold": gold})
    step = max(1, len(chosen) // limit)
    return chosen[::step][:limit]


def play(path, rate, early_ms=0):
    """Plays `path` into the loopback device; returns when the key should go
    up: when the audio ends, or `early_ms` before it (the rest keeps playing,
    as a last word still sounding at the release)."""
    with wave.open(path) as handle:
        source_rate = handle.getframerate()
        pcm = np.frombuffer(handle.readframes(handle.getnframes()), dtype="<i2").astype(np.float32) / 32768
        if handle.getnchannels() > 1:
            pcm = pcm.reshape(-1, handle.getnchannels()).mean(axis=1)
    # The device's own rate: linear resampling is plenty for speech.
    times = np.arange(int(len(pcm) * rate / source_rate)) * source_rate / rate
    audio = np.interp(times, np.arange(len(pcm)), pcm).astype(np.float32)
    started = time.time()
    sd.play(np.stack([audio, audio], axis=1), samplerate=rate, device=DEVICE, blocking=False)
    release_at = started + len(audio) / rate - early_ms / 1000
    time.sleep(max(0, release_at - time.time()))


def run(items, rounds, overhead_ms, early_ms=0):
    if rounds:
        open(SWITCH, "w").close()
    elif os.path.exists(SWITCH):
        os.remove(SWITCH)
    time.sleep(2.5)  # the app reads the switch every two seconds
    rate = int(sd.query_devices(DEVICE)["default_samplerate"])
    results = {}
    for n, clip in enumerate(items):
        while state() != "idle":
            time.sleep(0.2)
        out, _ = hex_cli("dictation", "start")
        if out.returncode != 0:
            print("start failed:", out.stdout, out.stderr); continue
        deadline = time.time() + 5
        while state() != "recording" and time.time() < deadline:
            time.sleep(0.02)
        play(clip["wav"], rate, early_ms)
        released = time.time()
        out, _ = hex_cli("dictation", "stop", "--print")
        sd.wait()
        ms = (time.time() - released) * 1000 - overhead_ms
        text = out.stdout.strip()
        results[clip["id"]] = {"text": text, "ms": ms, "code": out.returncode}
        print(f"  rounds {'on ' if rounds else 'off'} {n + 1}/{len(items)} {ms:5.0f} ms  {text[:70]!r}", flush=True)
    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=40)
    parser.add_argument("--longest", type=float, default=12)
    parser.add_argument("--rounds", action="store_true", help="run rounds off and on")
    parser.add_argument("--on", action="store_true", help="rounds on only")
    parser.add_argument("--early", type=int, default=0,
                        help="release this many ms before the audio ends (the last word still sounding)")
    parser.add_argument("--out", default="")
    args = parser.parse_args()
    items = clips(args.limit, args.longest)
    # The CLI's own cost: a stop with nothing recording answers at once.
    overheads = [hex_cli("status", "--json")[1] for _ in range(5)]
    overhead = statistics.median(overheads)
    print(f"{len(items)} clips; CLI start-up {overhead:.0f} ms (subtracted)")
    settings = [False, True] if args.rounds else [args.on]
    results = {f"rounds-{'on' if r else 'off'}": run(items, r, overhead, args.early) for r in settings}
    if os.path.exists(SWITCH):
        os.remove(SWITCH)
    out = args.out or os.path.join(HERE, "results", time.strftime("live-%Y%m%d-%H%M%S.json"))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    json.dump({"clips": items, "results": results}, open(out, "w"), indent=1, ensure_ascii=False)
    q = lambda xs, p: sorted(xs)[int(p * (len(xs) - 1))]
    for name, answers in results.items():
        ms = [a["ms"] for a in answers.values()]
        ref = sum(len(clean(c["whisper"])) for c in items)
        err = sum(edits(clean(c["whisper"]), clean(answers[c["id"]]["text"])) for c in items if c["id"] in answers)
        # The last word Whisper heard, missing from the answer's last three.
        lost = sum(1 for c in items if c["id"] in answers and clean(c["whisper"])
                   and clean(c["whisper"])[-1] not in clean(answers[c["id"]]["text"])[-3:])
        print(f"{name}: release to text median {statistics.median(ms):.0f} ms, p90 {q(ms, .9):.0f}; "
              f"word errors vs Whisper {100 * err / max(1, ref):.1f}%; last word lost {lost}/{len(answers)}")
    if len(results) == 2:
        off, on = results.values()
        for c in items:
            if c["id"] in off and c["id"] in on and clean(off[c["id"]]["text"]) != clean(on[c["id"]]["text"]):
                print(f"  differs {c['id']}\n    off: {off[c['id']]['text'][:120]!r}\n    on:  {on[c['id']]['text'][:120]!r}")
    print(f"answers: {out}")


if __name__ == "__main__":
    main()
