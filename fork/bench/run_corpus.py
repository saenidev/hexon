#!/usr/bin/env python3
"""Real-speech benchmark: the owner's own dictations that Phonon stored
(~/Library/Application Support/Phonon/Corpus), heard by each speech model and
rewritten by each system, each with the owner's own setup (the fork with the
owner's Hex vocabulary, Phonon with the owner's Phonon dictionary), in the
writing mode of the app each was dictated into.

Two references, neither perfect:
  edited   what the owner edited the pasted text into, where Phonon saw an
           edit that was a correction, a style change, or no change at all
           (~70 clips): the owner's own intended words.
  whisper  Whisper large-v3-turbo's transcript (cached by compare-phonon.py),
           for every clip with speech: a different model family's hearing,
           so a rewrite that drops, adds or mishears words shows as errors.
Both are compared on loose words (no case, punctuation or fillers).

Systems: hex+raw hex+old-fork hex+new-fork phonon+raw phonon+phonon
         phonon+new-fork phonon-then (what Phonon pasted at the time)

Usage: run_corpus.py [--out results.json] SYSTEM...
"""
import argparse, glob, json, os, shutil, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import run_text  # noqa: E402
import run_audio  # noqa: E402
from score import words, edits  # noqa: E402

CORPUS = os.path.expanduser("~/Library/Application Support/Phonon/Corpus")
REFEREE = os.path.expanduser("~/Library/Application Support/hex-fork/compare-phonon.json")
CACHE = os.path.expanduser("~/Library/Application Support/hex-fork/corpus-transcripts.json")
FILLERS = {"um", "uh", "uhm", "umm", "er", "erm", "hmm", "mm", "ah"}
MODES = {"ai_prompt": "prompt", "code": "prompt", "chat": "casual", "work_chat": "formal", "email": "formal"}


def clean(text):
    return [w for w in words(text) if w not in FILLERS]


def wer(reference, heard):
    ref = clean(reference)
    return edits(ref, clean(heard)) / max(1, len(ref)), len(ref)


def load(since_ms=0):
    referee = json.load(open(REFEREE)) if os.path.exists(REFEREE) else {}
    clips = []
    for meta_path in sorted(glob.glob(os.path.join(CORPUS, "*/metadata.json"))):
        meta = json.load(open(meta_path))
        if meta.get("created_at_unix_ms", 0) < since_ms:
            continue
        if not meta.get("raw_transcript", "").strip():
            continue
        cid = meta["id"]
        edit = meta.get("user_edit") or {}
        gold = edit.get("edited_text") if edit.get("outcome") in ("correction", "style", "unchanged") else None
        whisper = (referee.get(cid) or {}).get("referee")
        if not gold and not (whisper and whisper.strip()):
            continue
        category = (meta.get("app_context") or {}).get("category") or "other"
        clips.append({"id": cid, "wav": os.path.join(os.path.dirname(meta_path), meta.get("audio_file", "audio.wav")),
                      "mode": MODES.get(category, "minimal"), "gold": gold, "whisper": whisper,
                      "then": meta.get("final_transcript", "")})
    return clips


def phonon_dictionary():
    d = json.load(open(os.path.expanduser("~/Library/Application Support/Phonon/dictionary.json")))
    terms = []
    for entry in d.get("entries", []):
        if entry.get("replacement"):
            continue
        terms.append({"term": entry["phrase"], "sounds_like": entry.get("spoken_forms") or []})
    return terms


def heard_by(clips, model):
    cache = json.load(open(CACHE)) if os.path.exists(CACHE) else {}
    todo = [c for c in clips if f"{model}|{c['id']}" not in cache]
    if todo:
        phonon = None
        if model == "phonon":
            from phonon_engine import Phonon
            phonon = Phonon("/tmp/hex-bench-phonon-corpus", vocabulary=phonon_dictionary(),
                            log=open("/tmp/hex-bench-phonon-corpus.log", "w"))
        try:
            for index, clip in enumerate(todo):
                # Phonon's engine takes a WAV inside a Corpus folder for one of
                # its own recordings, so each clip is read from a copy.
                wav = os.path.join("/tmp/hex-bench-corpus-wavs", clip["id"] + ".wav")
                if not os.path.exists(wav):
                    os.makedirs(os.path.dirname(wav), exist_ok=True)
                    shutil.copyfile(clip["wav"], wav)
                text, ms = phonon.transcribe(wav) if phonon else run_audio.hex_transcribe(wav)
                cache[f"{model}|{clip['id']}"] = {"text": text, "ms": ms}
                if index % 25 == 0:
                    json.dump(cache, open(CACHE, "w"))
                    print(f"  {model} speech model: {index + 1}/{len(todo)}", flush=True)
        finally:
            if phonon:
                phonon.close()
        json.dump(cache, open(CACHE, "w"))
    return {c["id"]: cache[f"{model}|{c['id']}"] for c in clips}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("systems", nargs="+")
    parser.add_argument("--hex", default=os.path.join(HERE, "../../target/release/hex"))
    parser.add_argument("--out", default="")
    parser.add_argument("--since", default="", help="only recordings made at or after this local time, YYYY-MM-DD HH:MM")
    args = parser.parse_args()
    since = int(time.mktime(time.strptime(args.since, "%Y-%m-%d %H:%M")) * 1000) if args.since else 0
    clips = load(since)
    owner = run_text.owner_vocabulary()
    heard = {}
    results = {}
    for system in args.systems:
        if system == "phonon-then":
            results[system] = {c["id"]: {"text": c["then"]} for c in clips}
            continue
        model, _, refiner = system.partition("+")
        if model not in heard:
            heard[model] = heard_by(clips, model)
        items = [{"id": c["id"], "category": "corpus", "mode": c["mode"], "raw": heard[model][c["id"]]["text"],
                  "screen": None, "before": None, "vocabulary": owner, "intended": [""]} for c in clips]
        if refiner == "raw":
            answers = {i["id"]: {"text": i["raw"]} for i in items}
        elif refiner == "old-fork":
            answers = run_text.run_hex(items, args.hex, run_text.OLD_MODEL, {"context_lines": False, "screen_terms": True, "after": False})
        elif refiner == "new-fork":
            answers = run_text.run_hex(items, args.hex, run_text.NEW_MODEL, {})
        elif refiner == "phonon":
            for item in items:
                item["vocabulary"] = phonon_dictionary()
            answers = run_text.run_phonon(items, number_pass=False)
        else:
            sys.exit(f"unknown system {system}")
        results[system] = answers
    out = args.out or os.path.join(HERE, "results", time.strftime("corpus-%Y%m%d-%H%M%S.json"))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    json.dump({"clips": clips, "results": results}, open(out, "w"), indent=1, ensure_ascii=False)

    gold = [c for c in clips if c["gold"]]
    whisper = [c for c in clips if c["whisper"] and c["whisper"].strip()]
    print(f"\n{len(clips)} real dictations: {len(gold)} with the owner's edit, {len(whisper)} with Whisper's hearing")
    print(f"{'system':<18}{'vs edited WER%':>16}{'exact words':>13}{'vs Whisper WER%':>17}{'worse than raw':>16}")
    for system in args.systems:
        answers = results[system]
        g = [wer(c["gold"], answers[c["id"]]["text"]) for c in gold]
        gw = sum(e * n for e, n in g) / max(1, sum(n for _, n in g))
        exact = sum(1 for c in gold if clean(c["gold"]) == clean(answers[c["id"]]["text"]))
        w = [wer(c["whisper"], answers[c["id"]]["text"]) for c in whisper]
        ww = sum(e * n for e, n in w) / max(1, sum(n for _, n in w))
        raw_key = system.split("+")[0] + "+raw" if "+" in system else "hex+raw"
        worse = ""
        if raw_key in results and raw_key != system:
            worse = sum(1 for c in whisper if wer(c["whisper"], answers[c["id"]]["text"])[0]
                        > wer(c["whisper"], results[raw_key][c["id"]]["text"])[0] + 1e-9)
        print(f"{system:<18}{100 * gw:>16.1f}{exact:>9}/{len(gold):<3}{100 * ww:>17.1f}{worse!s:>16}")
    print(f"\nanswers: {out}")


if __name__ == "__main__":
    main()
