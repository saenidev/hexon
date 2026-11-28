#!/usr/bin/env python3
"""Text benchmark: each system rewrites the same transcripts, with the same
writing mode, vocabulary, screen text and text before the cursor, and every
answer is scored against the intended texts (score.py).

Systems:
  raw          the transcript as heard, no rewrite
  old-fork     this fork before Phonon 1.1: refiner 1.0.1, no context lines,
               on-screen terms in the vocabulary, no passes after the model
  new-fork     this fork now (`hex dev refine` defaults, refiner 1.1)
  new-fork:<o> the same with options changed, e.g. new-fork:screen_terms=1,after=0
  phonon       Phonon 1.1's own engine (Phonon.app), number pass off as it ships
  phonon+num   the same with its number pass on

Usage: run_text.py [--hex BINARY] [--sets fork,phonon] [--only CATEGORY,...]
                   [--out results.json] [--reuse earlier.json] SYSTEM...
With --reuse, a system written =name takes
their answers from the earlier file instead of running again.
Answers are written to the --out file (default hexon/bench/results/text-<time>.json)
and a table per category is printed.
"""
import argparse, json, os, statistics, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from score import score, LAYOUT  # noqa: E402

MODELS = os.path.expanduser("~/Library/Application Support/hex/models")
OLD_MODEL = os.environ.get("HEX_BENCH_OLD_MODEL", os.path.join(MODELS, "phonon-refiner/phonon-refiner-1.7b-Q4_K_S-e4.gguf"))
NEW_MODEL = os.environ.get("HEX_BENCH_NEW_MODEL", os.path.join(MODELS, "phonon-refiner-1.1/phonon-refiner-1.7b-Q4_K_S-e4.gguf"))
PHONON_CHECKOUT = os.environ.get("PHONON_CHECKOUT", "/tmp/hexmerge/ext")


def owner_vocabulary():
    settings = json.load(open(os.path.expanduser("~/Library/Application Support/hex/settings.json")))
    return settings.get("vocabulary", [])


def load_cases(sets):
    cases = []
    if "fork" in sets:
        cases += json.load(open(os.path.join(HERE, "cases.json")))["cases"]
    if "phonon" in sets:
        # Phonon's published correction and behaviour cases (GPL data, read in
        # place from a checkout, never copied into this fork).
        seen = set()
        for path in ("phonon/fixtures/correction_cases.json", "phonon-research/fixtures/correction_cases.json",
                     "phonon-research/fixtures/behaviour_cases.json"):
            full = os.path.join(PHONON_CHECKOUT, path)
            if not os.path.exists(full):
                continue
            for item in json.load(open(full)):
                if item["raw"] in seen:
                    continue
                seen.add(item["raw"])
                cases.append({"id": "phonon-" + item["id"], "category": "phonon-" + item.get("class", "correction"),
                              "mode": "minimal", "raw": item["raw"], "spoken": item["raw"], "vocabulary": None,
                              "screen": None, "before": None, "intended": [item["intended"]]})
    owner = owner_vocabulary()
    for case in cases:
        if case["vocabulary"] == "owner":
            case["vocabulary"] = owner
        case["vocabulary"] = case["vocabulary"] or []
    return cases


class HexRefiner:
    """`hex dev refine`, one process (and one server) per model."""

    def __init__(self, binary, model):
        env = dict(os.environ, HEX_REFINER_MODEL=model)
        self.proc = subprocess.Popen([binary, "dev", "refine"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     text=True, bufsize=1, env=env)

    def ask(self, request):
        self.proc.stdin.write(json.dumps(request) + "\n")
        self.proc.stdin.flush()
        return json.loads(self.proc.stdout.readline())

    def close(self):
        self.proc.stdin.close()
        self.proc.wait(timeout=30)


def parse_options(spec):
    options = {}
    for part in filter(None, spec.split(",")):
        name, _, value = part.partition("=")
        options[name] = value not in ("0", "false", "off")
    return options


def run_hex(cases, binary, model, options, warm=True):
    refiner = HexRefiner(binary, model)
    try:
        if warm:  # the server's first request pays its start-up costs
            for _ in range(2):
                refiner.ask({"text": "Warm up the model please.", "mode": "minimal"})
        answers = {}
        options = dict(options)
        read_ahead = options.pop("read_ahead", False)
        for case in cases:
            reply = refiner.ask({"id": case["id"], "text": case["raw"], "mode": case["mode"],
                                 "screen": case["screen"], "before": case["before"],
                                 "vocabulary": case["vocabulary"], "options": options,
                                 "read_ahead": read_ahead})
            answers[case["id"]] = {"text": reply.get("text", ""), "ms": reply.get("ms"),
                                   "fallback": reply.get("fallback"), "read_tokens": reply.get("read_tokens")}
        return answers
    finally:
        refiner.close()


def run_phonon(cases, number_pass):
    from phonon_engine import Phonon
    home = f"/tmp/hex-bench-phonon-home{'-num' if number_pass else ''}"
    phonon = Phonon(home, log=open(home + ".log", "w"), number_pass=number_pass)
    try:
        for _ in range(2):
            phonon.polish("Warm up the model please.")
        answers, current = {}, None
        for case in sorted(cases, key=lambda c: json.dumps(c["vocabulary"])):
            key = json.dumps(case["vocabulary"])
            if key != current:
                phonon.set_vocabulary(case["vocabulary"])
                current = key
            text, ms = phonon.polish(case["raw"], case["mode"], case["screen"], case["before"])
            answers[case["id"]] = {"text": text, "ms": ms}
        return answers
    finally:
        phonon.close()


def table(cases, results):
    systems = list(results)
    categories = []
    for case in cases:
        if case["category"] not in categories:
            categories.append(case["category"])
    head = f"{'category':<20}{'n':>4}" + "".join(f"{s[:22]:>24}" for s in systems)
    print("\nstrict / loose / WER%  (lines: layout shape kept)")
    print(head)
    for category in categories + ["ALL"]:
        subset = cases if category == "ALL" else [c for c in cases if c["category"] == category]
        row = f"{category:<20}{len(subset):>4}"
        for system in systems:
            scored = [score(c, results[system][c["id"]]["text"]) for c in subset]
            strict = 100 * sum(s["strict"] for s in scored) / len(scored)
            loose = 100 * sum(s["loose"] for s in scored) / len(scored)
            wer = 100 * statistics.mean(s["wer"] for s in scored)
            cell = f"{strict:3.0f} {loose:3.0f} {wer:4.1f}"
            if category in LAYOUT:
                cell += f" L{100 * sum(s['lines'] for s in scored) / len(scored):3.0f}"
            row += f"{cell:>24}"
        print(row)
    print("\nlatency ms (median / p90 / max)")
    for system in systems:
        ms = sorted(a["ms"] for a in results[system].values() if a.get("ms") is not None)
        if ms:
            fallbacks = sum(1 for a in results[system].values() if a.get("fallback"))
            print(f"  {system:<26}{statistics.median(ms):7.0f}{ms[int(0.9 * (len(ms) - 1))]:7.0f}{ms[-1]:7.0f}"
                  f"   fallbacks {fallbacks}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("systems", nargs="+")
    parser.add_argument("--hex", default=os.path.join(HERE, "../../target/release/hex"))
    parser.add_argument("--sets", default="fork,phonon")
    parser.add_argument("--only", default="")
    parser.add_argument("--out", default="")
    parser.add_argument("--reuse", default="", help="earlier results file whose answers stand in for systems not run again")
    args = parser.parse_args()
    cases = load_cases(args.sets.split(","))
    if args.only:
        wanted = set(args.only.split(","))
        cases = [c for c in cases if c["category"] in wanted or c["id"] in wanted]
    results = {}
    earlier = json.load(open(args.reuse))["results"] if args.reuse else {}
    for system in args.systems:
        started = time.time()
        if system.startswith("="):
            name = system.lstrip("=")
            results[name] = {c["id"]: earlier[name][c["id"]] for c in cases}
            continue
        name, _, spec = system.partition(":")
        if name == "raw":
            results[system] = {c["id"]: {"text": c["raw"]} for c in cases}
        elif name == "old-fork":
            results[system] = run_hex(cases, args.hex, OLD_MODEL,
                                      {"context_lines": False, "screen_terms": True, "after": False, **parse_options(spec)})
        elif name == "new-fork":
            results[system] = run_hex(cases, args.hex, NEW_MODEL, parse_options(spec))
        elif name in ("phonon", "phonon+num"):
            results[system] = run_phonon(cases, number_pass=name == "phonon+num")
        else:
            sys.exit(f"unknown system {system}")
        print(f"{system}: {len(cases)} cases in {time.time() - started:.0f}s", flush=True)
    out = args.out or os.path.join(HERE, "results", time.strftime("text-%Y%m%d-%H%M%S.json"))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    json.dump({"cases": cases, "results": results}, open(out, "w"), indent=1, ensure_ascii=False)
    table(cases, results)
    print(f"\nanswers: {out}")


if __name__ == "__main__":
    main()
