#!/usr/bin/env python3
"""Speaks every benchmark case in two voices, for the audio benchmark: one
Kokoro voice (mlx-audio) and one macOS voice, rotating through American,
British, Indian and Australian English. 16 kHz mono WAVs go to
~/Library/Application Support/hex-fork/bench-audio/<voice>/<case>.wav.

Run with the Python that has mlx-audio:
  ~/.local/share/uv/tools/mlx-audio/bin/python hexon/bench/make_audio.py
"""
import json, os, subprocess, sys, tempfile, wave

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.expanduser("~/Library/Application Support/hex-fork/bench-audio")
KOKORO = ["af_heart", "am_michael", "bf_emma", "bm_george"]
SAY = ["Samantha", "Daniel", "Rishi", "Karen", "Reed (English (US))", "Flo (English (UK))"]


def to_16k(src, dst):
    subprocess.run(["afconvert", "-f", "WAVE", "-d", "LEI16@16000", "-c", "1", src, dst], check=True)


def main():
    cases = json.load(open(os.path.join(HERE, "cases.json")))["cases"]
    from mlx_audio.tts.utils import load_model
    import numpy as np
    model = load_model("mlx-community/Kokoro-82M-bf16")
    for index, case in enumerate(cases):
        text = case["spoken"]
        kokoro = KOKORO[index % len(KOKORO)]
        say = SAY[index % len(SAY)]
        for voice, make in ((f"kokoro-{kokoro}", "kokoro"), (f"say-{say.split(' ')[0]}", "say")):
            path = os.path.join(OUT, voice, case["id"] + ".wav")
            if os.path.exists(path):
                continue
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with tempfile.TemporaryDirectory() as tmp:
                raw = os.path.join(tmp, "raw.wav")
                if make == "say":
                    subprocess.run(["say", "-v", say, "-o", os.path.join(tmp, "raw.aiff"), text], check=True)
                    to_16k(os.path.join(tmp, "raw.aiff"), path)
                    continue
                audio = []
                for result in model.generate(text=text, voice=kokoro, speed=1.0,
                                             lang_code="b" if kokoro.startswith("b") else "a"):
                    audio.append(np.array(result.audio))
                samples = np.concatenate(audio)
                # Half a second of silence each side, as a dictation has.
                pad = np.zeros(int(0.5 * 24000), dtype=np.float32)
                samples = np.concatenate([pad, samples, pad])
                pcm = (np.clip(samples, -1, 1) * 32767).astype("<i2")
                with wave.open(raw, "wb") as handle:
                    handle.setnchannels(1); handle.setsampwidth(2); handle.setframerate(24000)
                    handle.writeframes(pcm.tobytes())
                to_16k(raw, path)
        print(f"{index + 1}/{len(cases)} {case['id']}", flush=True)


if __name__ == "__main__":
    main()
