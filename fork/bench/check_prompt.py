#!/usr/bin/env python3
"""Checks the fork's refiner prompt against the prompts Phonon publishes for
its 1.1 refiner (fixtures/refiner_prompt_cases.json in a Phonon checkout,
read in place), byte for byte, through `hex dev refine` with prompt_only.

Usage: check_prompt.py [--hex BINARY] [PHONON_CHECKOUT]
"""
import json, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
args = sys.argv[1:]
binary = os.path.join(HERE, "../../target/release/hex")
if args[:1] == ["--hex"]:
    binary, args = args[1], args[2:]
checkout = args[0] if args else os.environ.get("PHONON_CHECKOUT", "/tmp/hexmerge/ext") + "/phonon"
fixture = json.load(open(os.path.join(checkout, "fixtures/refiner_prompt_cases.json")))
proc = subprocess.Popen([binary, "dev", "refine"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
failed = 0
for case in fixture["cases"]:
    request = {"id": case["name"], "text": case["transcript"], "mode": case["mode"],
               "screen": case["screen_text"], "before": case["before_cursor"],
               "vocabulary": case["vocabulary"], "prompt_only": True}
    proc.stdin.write(json.dumps(request) + "\n")
    proc.stdin.flush()
    ours = json.loads(proc.stdout.readline())["prompt"]
    if ours != case["prompt"]:
        failed += 1
        at = next((i for i, (a, b) in enumerate(zip(ours, case["prompt"])) if a != b), min(len(ours), len(case["prompt"])))
        print(f"DIFF {case['name']} at {at}:\n  ours:   {ours[max(0, at - 60):at + 80]!r}\n  phonon: {case['prompt'][max(0, at - 60):at + 80]!r}")
proc.stdin.close()
proc.wait()
print(f"{len(fixture['cases']) - failed}/{len(fixture['cases'])} prompts identical")
sys.exit(1 if failed else 0)
