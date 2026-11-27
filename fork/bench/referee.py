#!/usr/bin/env python3
"""Adds Whisper large-v3-turbo's hearing (the referee) for every recording in
Phonon's Corpus that has none yet, to the cache compare-phonon.py and
run_corpus.py read (~/Library/Application Support/hex-fork/compare-phonon.json).
The model loads once, offline, through uv's mlx-whisper.

Usage: referee.py
"""
import glob, json, os, subprocess, tempfile

CORPUS = os.path.expanduser("~/Library/Application Support/Phonon/Corpus")
CACHE = os.path.expanduser("~/Library/Application Support/hex-fork/compare-phonon.json")
REFEREE = "mlx-community/whisper-large-v3-turbo"

cache = json.load(open(CACHE)) if os.path.isfile(CACHE) else {}
todo = []
for meta in sorted(glob.glob(CORPUS + "/*/metadata.json")):
    data = json.load(open(meta))
    if data.get("speech_detected") and data.get("raw_transcript", "").strip() and "referee" not in cache.get(data["id"], {}):
        todo.append((data["id"], os.path.join(os.path.dirname(meta), "audio.wav")))
print(f"{len(todo)} recordings without a referee hearing")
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
    json.dump(cache, open(CACHE, "w"))
print("done")
