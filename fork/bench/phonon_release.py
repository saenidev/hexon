#!/usr/bin/env python3
"""Phonon's time from key release to corrected text, measured the way the
Phonon app dictates: its engine gets the recording as a live stream (0.4 s
chunks of 16 kHz PCM16, sent in real time, with streaming refine on), and at
the release the last chunk, `stream_finish`, `transcribe` and `polish`, as
PhononBar sends them. The clock runs from the release to the polish result.
It doesn't include pasting.

Usage: phonon_release.py [--limit N] [--voices v1,v2]
"""
import argparse, base64, glob, os, statistics, sys, time, wave

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from phonon_engine import Phonon, APPS  # noqa: E402
import run_text  # noqa: E402

AUDIO = os.path.expanduser("~/Library/Application Support/hex-fork/bench-audio")
CHUNK = 6400  # 0.4 s at 16 kHz


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=60)
    parser.add_argument("--voices", default="kokoro-af_heart,say-Samantha")
    args = parser.parse_args()
    cases = {c["id"]: c for c in run_text.load_cases(["fork"])}
    clips = [p for v in args.voices.split(",") for p in sorted(glob.glob(os.path.join(AUDIO, v, "*.wav")))]
    clips = [p for p in clips if os.path.basename(p)[:-4] in cases][: args.limit]
    phonon = Phonon("/tmp/hex-bench-phonon-home", log=open("/tmp/hex-bench-phonon-release.log", "w"))
    release_to_text, release_to_asr = [], []
    try:
        for n, path in enumerate(clips):
            case = cases[os.path.basename(path)[:-4]]
            with wave.open(path) as handle:
                pcm = handle.readframes(handle.getnframes())
            rid = f"r{n}"
            phonon.send({"cmd": "prewarm"})
            phonon.send({"cmd": "stream_start", "id": rid, "app": APPS[case["mode"]]})
            started = time.time()
            frames = len(pcm) // 2
            sent = 0
            while sent + CHUNK <= frames:
                # Real time: a chunk is sent once its audio has been "spoken".
                due = started + (sent + CHUNK) / 16000
                time.sleep(max(0, due - time.time()))
                phonon.send({"cmd": "stream_chunk", "id": rid,
                             "pcm16": base64.b64encode(pcm[sent * 2:(sent + CHUNK) * 2]).decode()})
                sent += CHUNK
            time.sleep(max(0, started + frames / 16000 - time.time()))
            released = time.time()
            if sent < frames:
                phonon.send({"cmd": "stream_chunk", "id": rid, "pcm16": base64.b64encode(pcm[sent * 2:]).decode()})
            phonon.send({"cmd": "stream_finish", "id": rid})
            phonon.send({"cmd": "transcribe", "path": path, "id": rid, "source": "bar"})
            heard = phonon._result("asr", rid)
            asr_done = time.time()
            phonon.send({"cmd": "polish", "text": heard.get("text", ""), "id": rid, "context": "", "app": APPS[case["mode"]]})
            phonon._result("polish", rid)
            done = time.time()
            release_to_asr.append((asr_done - released) * 1000)
            release_to_text.append((done - released) * 1000)
            print(f"{n + 1}/{len(clips)} {case['id']:<16} speech {release_to_asr[-1]:5.0f} ms   text {release_to_text[-1]:5.0f} ms", flush=True)
    finally:
        phonon.close()
    q = lambda xs, p: sorted(xs)[int(p * (len(xs) - 1))]
    print(f"\nPhonon, release to transcript: median {statistics.median(release_to_asr):.0f} ms, p90 {q(release_to_asr, .9):.0f}")
    print(f"Phonon, release to corrected text: median {statistics.median(release_to_text):.0f} ms, p90 {q(release_to_text, .9):.0f}")


if __name__ == "__main__":
    main()
