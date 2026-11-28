#!/usr/bin/env python3
"""Runs the fork's passes after the model (`hex dev refine` with an
`answer`) over the reference cases Phonon publishes for its own output rules
(crates/phonon-llm/src/linebreak_cases.json and opener_cases.json in a Phonon
checkout, read in place). Phonon's expected outputs are its rules' outputs,
not ground truth, so what matters most is the first column: cases Phonon
leaves unchanged that this fork changes (false alarms).

Usage: check_passes.py [--hex BINARY] [PHONON_CHECKOUT]
"""
import json, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
args = sys.argv[1:]
binary = os.path.join(HERE, "../../target/release/hex")
if args[:1] == ["--hex"]:
    binary, args = args[1], args[2:]
checkout = args[0] if args else os.environ.get("PHONON_CHECKOUT", "/tmp/hexmerge/ext") + "/phonon"
src = os.path.join(checkout, "crates/phonon-llm/src")
sets = {
    "linebreak": [(c["id"], c["mode"], c["input"], c["input"], c["expected"]) for c in json.load(open(os.path.join(src, "linebreak_cases.json")))],
    "opener": [(c["id"], c["mode"], c["raw"], c["refined"], c["expected"]) for c in json.load(open(os.path.join(src, "opener_cases.json")))],
}
proc = subprocess.Popen([binary, "dev", "refine"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
for name, cases in sets.items():
    same = false_alarm = missed = differ = 0
    for cid, mode, spoken, answer, expected in cases:
        proc.stdin.write(json.dumps({"id": cid, "text": spoken, "answer": answer, "mode": mode, "fillers": False}) + "\n")
        proc.stdin.flush()
        ours = json.loads(proc.stdout.readline())["text"]
        if ours == expected:
            same += 1
            continue
        if expected == answer:
            false_alarm += 1; kind = "FALSE ALARM"
        elif ours == answer:
            missed += 1; kind = "not changed"
        else:
            differ += 1; kind = "different"
        print(f"  {kind:<12}{name}/{cid} [{mode}]\n      answer:   {answer!r}\n      phonon:   {expected!r}\n      ours:     {ours!r}")
    print(f"{name}: {len(cases)} cases, {same} as Phonon's rule, {false_alarm} false alarms, {missed} left unchanged, {differ} changed differently")
proc.stdin.close()
proc.wait()
