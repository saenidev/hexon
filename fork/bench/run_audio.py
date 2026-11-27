#!/usr/bin/env python3
"""Audio benchmark: the cases spoken aloud (make_audio.py), heard by each
speech model, then rewritten by each refiner system, scored against the
intended texts. This measures what a dictation would paste, speech model and
refiner together, and the time each part takes.

Pipelines (speech model + refiner):
  hex+raw        Hex's speech model, no rewrite
  hex+old-fork   Hex's speech model, this fork before Phonon 1.1
  hex+new-fork   Hex's speech model, this fork now
  phonon+phonon  Phonon's speech model and Phonon's own correction (Phonon as it is)
  phonon+num     the same with Phonon's number pass on
  phonon+new-fork Phonon's speech model, this fork's refiner (a cross check)

Hex's speech model runs in the installed Hex (its local API, whole clip);
Phonon's in its engine. Transcripts are cached per voice and model in
~/Library/Application Support/hex-fork/bench-transcripts.json.

Usage: run_audio.py [--voices kokoro-af_heart,...] [--only CATEGORY,...] PIPELINE...
"""
import argparse, glob, json, os, statistics, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import run_text  # noqa: E402
from score import score, LAYOUT  # noqa: E402

AUDIO = os.path.expanduser("~/Library/Application Support/hex-fork/bench-audio")
CACHE = os.path.expanduser("~/Library/Application Support/hex-fork/bench-transcripts.json")


# HEX_BENCH_SUPPORT=~/Library/Application Support/hex-test uses the Hex Test
# copy's speech model instead of the installed Hex's (the same model).
HEX_SUPPORT = os.path.expanduser(os.environ.get("HEX_BENCH_SUPPORT", "~/Library/Application Support/hex"))
HEX_MODEL = "parakeet_unified_en"


def hex_transcribe(wav):
    """The running Hex's speech model on one clip, through its local API (no
    processing): the same warm model a dictation uses."""
    import urllib.request
    api = json.load(open(os.path.join(HEX_SUPPORT, "local-api.json")))
    request = urllib.request.Request(
        f"http://127.0.0.1:{api['port']}/transcriptions?model={HEX_MODEL}&language=en",
        data=open(wav, "rb").read(), method="POST",
        headers={"Authorization": f"Bearer {api['token']}", "Content-Type": "audio/wav"})
    started = time.time()
    with urllib.request.urlopen(request, timeout=120) as reply:
        body = json.loads(reply.read())
    return (body.get("transcript") or body.get("text") or "").strip(), (time.time() - started) * 1000


def transcripts(clips, model):
    cache = json.load(open(CACHE)) if os.path.exists(CACHE) else {}
    todo = [(voice, cid, wav) for voice, cid, wav in clips if f"{model}|{voice}|{cid}" not in cache]
    if todo:
        phonon = None
        if model == "phonon":
            from phonon_engine import Phonon
            phonon = Phonon("/tmp/hex-bench-phonon-home", log=open("/tmp/hex-bench-phonon-asr.log", "w"))
        try:
            for index, (voice, cid, wav) in enumerate(todo):
                text, ms = phonon.transcribe(wav) if phonon else hex_transcribe(wav)
                cache[f"{model}|{voice}|{cid}"] = {"text": text, "ms": ms}
                if index % 25 == 0:
                    json.dump(cache, open(CACHE, "w"))
                    print(f"  {model} speech model: {index + 1}/{len(todo)}", flush=True)
        finally:
            if phonon:
                phonon.close()
        json.dump(cache, open(CACHE, "w"))
    return {(voice, cid): cache[f"{model}|{voice}|{cid}"] for voice, cid, _ in clips}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("pipelines", nargs="+")
    parser.add_argument("--voices", default="")
    parser.add_argument("--only", default="")
    parser.add_argument("--hex", default=os.path.join(HERE, "../../target/release/hex"))
    parser.add_argument("--out", default="")
    args = parser.parse_args()
    cases = {c["id"]: c for c in run_text.load_cases(["fork"])}
    if args.only:
        wanted = set(args.only.split(","))
        cases = {k: c for k, c in cases.items() if c["category"] in wanted or k in wanted}
    voices = args.voices.split(",") if args.voices else sorted(os.listdir(AUDIO))
    clips = [(voice, cid, path) for voice in voices
             for path in sorted(glob.glob(os.path.join(AUDIO, voice, "*.wav")))
             for cid in [os.path.basename(path)[:-4]] if cid in cases]
    heard = {}
    for model in sorted({p.split("+")[0] for p in args.pipelines}):
        heard[model] = transcripts(clips, model)
    results = {}
    for pipeline in args.pipelines:
        model, _, system = pipeline.partition("+")
        # Each clip is one case for the refiner: its transcript in place of `raw`.
        items = [dict(cases[cid], id=f"{voice}|{cid}", raw=heard[model][(voice, cid)]["text"]) for voice, cid, _ in clips]
        if system == "raw":
            answers = {i["id"]: {"text": i["raw"]} for i in items}
        elif system == "old-fork":
            answers = run_text.run_hex(items, args.hex, run_text.OLD_MODEL, {"context_lines": False, "screen_terms": True, "after": False})
        elif system == "new-fork":
            answers = run_text.run_hex(items, args.hex, run_text.NEW_MODEL, {})
        elif system in ("phonon", "num"):
            answers = run_text.run_phonon(items, number_pass=system == "num")
        else:
            sys.exit(f"unknown pipeline {pipeline}")
        for voice, cid, _ in clips:
            answer = answers[f"{voice}|{cid}"]
            answer["asr_ms"] = heard[model][(voice, cid)]["ms"]
        results[pipeline] = answers
    out = args.out or os.path.join(HERE, "results", time.strftime("audio-%Y%m%d-%H%M%S.json"))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    json.dump({"clips": [[v, c] for v, c, _ in clips], "results": results}, open(out, "w"), indent=1, ensure_ascii=False)

    categories = []
    for c in cases.values():
        if c["category"] not in categories:
            categories.append(c["category"])
    print(f"\n{len(clips)} clips, {len(voices)} voices. strict / loose / WER%")
    print(f"{'category':<14}{'n':>5}" + "".join(f"{p[:20]:>22}" for p in args.pipelines))
    for category in categories + ["ALL"]:
        subset = [(v, c) for v, c, _ in clips if category == "ALL" or cases[c]["category"] == category]
        if not subset:
            continue
        row = f"{category:<14}{len(subset):>5}"
        for pipeline in args.pipelines:
            scored = [score(cases[c], results[pipeline][f"{v}|{c}"]["text"]) for v, c in subset]
            cell = (f"{100 * sum(s['strict'] for s in scored) / len(scored):3.0f} "
                    f"{100 * sum(s['loose'] for s in scored) / len(scored):3.0f} "
                    f"{100 * statistics.mean(s['wer'] for s in scored):4.1f}")
            if category in LAYOUT:
                cell += f" L{100 * sum(s['lines'] for s in scored) / len(scored):3.0f}"
            row += f"{cell:>22}"
        print(row)
    print("\nspeech model ms / refiner ms (median)")
    for pipeline in args.pipelines:
        answers = results[pipeline].values()
        refine = [a["ms"] for a in answers if a.get("ms") is not None]
        print(f"  {pipeline:<18}{statistics.median(a['asr_ms'] for a in answers):7.0f}"
              f"{statistics.median(refine) if refine else 0:7.0f}")
    print(f"\nanswers: {out}")


if __name__ == "__main__":
    main()
