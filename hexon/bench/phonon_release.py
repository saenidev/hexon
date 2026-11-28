#!/usr/bin/env python3
"""Phonon's time from key release to corrected text, measured the way the
Phonon app dictates: its engine gets the recording as a live stream (0.4 s
chunks of 16 kHz PCM16, sent in real time, with streaming refine on), and at
the release the last chunk, `stream_finish`, `transcribe` and `polish`, as
PhononBar sends them. The clock runs from the release to the polish result.
It doesn't include pasting.

Usage: phonon_release.py [--limit N] [--voices v1,v2]
"""
import argparse, base64, glob, json, os, shutil, statistics, sys, time, wave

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
    parser.add_argument("--corpus", action="store_true",
                        help="the owner's recordings live_release.py uses, instead of the spoken cases")
    parser.add_argument("--longest", type=float, default=15)
    parser.add_argument("--early", type=int, default=0,
                        help="release this many ms before the audio ends; Phonon's microphone stops there")
    parser.add_argument("--out", default="")
    args = parser.parse_args()
    cases = {c["id"]: c for c in run_text.load_cases(["fork"])}
    if args.corpus:
        import live_release
        corpus = live_release.clips(args.limit, args.longest)
        clips = []
        for clip in corpus:
            # Phonon's engine takes a WAV inside a Corpus folder for its own.
            copy = os.path.join("/tmp/hex-bench-corpus-wavs", clip["id"] + ".wav")
            if not os.path.exists(copy):
                os.makedirs(os.path.dirname(copy), exist_ok=True)
                shutil.copyfile(clip["wav"], copy)
            clips.append(copy)
            cases[clip["id"]] = {"id": clip["id"], "mode": "minimal"}
    else:
        clips = [p for v in args.voices.split(",") for p in sorted(glob.glob(os.path.join(AUDIO, v, "*.wav")))]
        clips = [p for p in clips if os.path.basename(p)[:-4] in cases][: args.limit]
    texts = {}
    crashes = 0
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
            # The key goes up `early` ms before the audio ends: Phonon's
            # recording (and stream) stops there, as its app's does.
            frames = max(CHUNK, len(pcm) // 2 - args.early * 16)
            if frames * 2 < len(pcm):
                # The WAV its app writes ends at the release too.
                cut = os.path.join("/tmp/hex-bench-phonon-cut", os.path.basename(path))
                os.makedirs(os.path.dirname(cut), exist_ok=True)
                with wave.open(cut, "wb") as out:
                    out.setnchannels(1); out.setsampwidth(2); out.setframerate(16000)
                    out.writeframes(pcm[:frames * 2])
                path = cut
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
            heard = None
            try:
                heard = phonon._result("asr", rid)
                asr_done = time.time()
                phonon.send({"cmd": "polish", "text": heard.get("text", ""), "id": rid, "context": "",
                             "app": APPS[case["mode"]]})
                polished = phonon._result("polish", rid)
            except Exception as error:  # noqa: BLE001
                # Phonon's correction helper can crash (a UnicodeDecodeError
                # in its sidecar) and reloads its model: counted, and the
                # transcript stands in for the text, as the most Phonon
                # could paste.
                crashes += 1
                texts[case["id"]] = {"text": (heard or {}).get("text", ""), "ms": None,
                                     "crashed": str(error)[:120]}
                print(f"{n + 1}/{len(clips)} {case['id']:<16} CRASHED ({error!r:.80}); waiting for it to recover", flush=True)
                time.sleep(60)
                continue
            done = time.time()
            texts[case["id"]] = {"text": polished.get("text", ""), "ms": (done - released) * 1000}
            release_to_asr.append((asr_done - released) * 1000)
            release_to_text.append((done - released) * 1000)
            print(f"{n + 1}/{len(clips)} {case['id']:<16} speech {release_to_asr[-1]:5.0f} ms   text {release_to_text[-1]:5.0f} ms", flush=True)
    finally:
        phonon.close()
    if args.out:
        json.dump(texts, open(args.out, "w"), indent=1, ensure_ascii=False)
    q = lambda xs, p: sorted(xs)[int(p * (len(xs) - 1))]
    print(f"\nPhonon crashes: {crashes} of {len(clips)}")
    print(f"Phonon, release to transcript: median {statistics.median(release_to_asr):.0f} ms, p90 {q(release_to_asr, .9):.0f}")
    print(f"Phonon, release to corrected text: median {statistics.median(release_to_text):.0f} ms, p90 {q(release_to_text, .9):.0f}")


if __name__ == "__main__":
    main()
