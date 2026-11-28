#!/usr/bin/env python3
"""Time the refiner under different llama-server settings on real dictations.

Takes raw transcripts from Hex's own History, runs each through a private
llama-server per configuration with the fork's exact prompt, and reports
latency by length plus whether the text matches the baseline configuration
(a speed-up must not change what gets pasted).

Usage: bench-refiner.py [--limit N] [name=server args ...]
  e.g. bench-refiner.py "ngram=--spec-type ngram-simple"
The configuration "base" (no extra args) always runs first.
"""
import glob, json, os, shlex, socket, statistics, subprocess, sys, time, urllib.request

HEX = "/Applications/Hexon.app/Contents/MacOS/hex"
SUPPORT = os.path.expanduser("~/Library/Application Support/hex")
MODEL = os.path.join(SUPPORT, "models/phonon-refiner/phonon-refiner-1.7b-Q4_K_S-e4.gguf")
DRAFT = (glob.glob(os.path.expanduser(
    "~/.cache/huggingface/hub/models--Infatoshi--phonon-refiner-1.7b/snapshots/*/phonon-refiner-1.7b-dflash2-drafter.gguf")) or [""])[0]
SYSTEM = ("Rewrite the raw dictation transcript into the exact text the speaker intended. "
          "Fix recognition errors and technical terms, keep the speaker's wording and casing style, do not add or drop content.")
MODE = "Writing mode: minimal (notes and documents)."

args = sys.argv[1:]
limit = 40
if args[:1] == ["--limit"]:
    limit = int(args[1]); args = args[2:]
configs = [("base", [])] + [(a.split("=", 1)[0], shlex.split(a.split("=", 1)[1].replace("@DRAFT", DRAFT))) for a in args]

history = json.loads(subprocess.run([HEX, "history", "--raw", "--limit", "300", "--json"], capture_output=True, text=True).stdout)
raws, seen = [], set()
for e in history["entries"]:
    raw = (e.get("raw_text") or "").strip()
    if raw and raw not in seen and len(raw.split()) >= 2:
        seen.add(raw); raws.append(raw)
raws.sort(key=lambda r: len(r.split()))
step = max(1, len(raws) // limit)
raws = raws[::step][:limit] + raws[-3:]
vocab = [v["term"] if isinstance(v, dict) else v for v in json.load(open(os.path.join(SUPPORT, "settings.json")))["vocabulary"]]


def prompt(raw):
    return (f"<|startoftext|><|im_start|>system\n{SYSTEM}\n{MODE}\nVocabulary the speaker may use: {', '.join(vocab[:30])}<|im_end|>\n"
            f"<|im_start|>user\n{raw}<|im_end|>\n<|im_start|>assistant\n<think></think>")


def run(name, extra):
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    base = f"http://127.0.0.1:{port}"
    srv = subprocess.Popen(["llama-server", "-m", MODEL, "--host", "127.0.0.1", "--port", str(port), "-c", "4096",
                            "-ngl", "99", "--parallel", "1", *extra], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    try:
        t0 = time.time()
        while True:
            if srv.poll() is not None:
                return None, "server exited: " + srv.stderr.read()[-600:]
            try:
                if json.load(urllib.request.urlopen(base + "/health", timeout=1)).get("status") == "ok":
                    break
            except Exception:  # noqa: BLE001
                time.sleep(0.2)
            if time.time() - t0 > 120:
                return None, "never became healthy"

        def complete(raw):
            body = {"prompt": prompt(raw), "n_predict": int(len(raw) / 2.5) + 48, "temperature": 0.0, "top_k": 1,
                    "repeat_penalty": 1.0, "cache_prompt": True, "special": True}
            req = urllib.request.Request(base + "/completion", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
            t = time.time()
            r = json.load(urllib.request.urlopen(req, timeout=120))
            return (time.time() - t) * 1000, r["content"].replace("<|im_end|>", "").strip(), r.get("timings", {})

        complete("Warm up the model please.")
        if name.startswith("prime"):
            # Evaluate the fixed part alone once, so the server holds a
            # checkpoint at its end and later requests read only new words.
            fixed = prompt("X").split("<|im_end|>")[0]
            body = {"prompt": fixed, "n_predict": 0, "cache_prompt": True, "special": True}
            urllib.request.urlopen(urllib.request.Request(base + "/completion", data=json.dumps(body).encode(),
                                                          headers={"Content-Type": "application/json"}), timeout=60).read()
        return [(raw, *complete(raw)) for raw in raws], None
    finally:
        srv.terminate()
        try:
            srv.wait(timeout=10)
        except subprocess.TimeoutExpired:
            srv.kill()


reference = None
print(f"{len(raws)} transcripts, {len(raws[0].split())} to {len(raws[-1].split())} words")
print(f"{'config':<14}{'<=12 words':>12}{'13-40':>10}{'41+':>10}{'longest':>10}{'total':>10}{'same text':>12}")
for name, extra in configs:
    results, error = run(name, extra)
    if error:
        print(f"{name:<14} FAILED: {error[:300]}"); continue
    if reference is None:
        reference = {raw: text for raw, _, text, _ in results}
    buckets = {"s": [], "m": [], "l": []}
    for raw, ms, _, _ in results:
        n = len(raw.split())
        buckets["s" if n <= 12 else "m" if n <= 40 else "l"].append(ms)
    same = sum(1 for raw, _, text, _ in results if reference.get(raw) == text)
    med = lambda xs: f"{statistics.median(xs):.0f}" if xs else "-"
    read = [t.get("prompt_n", 0) for _, _, _, t in results]
    print(f"   prompt tokens read per request: median {statistics.median(read):.0f}, last five {read[-5:]}")
    print(f"{name:<14}{med(buckets['s']):>12}{med(buckets['m']):>10}{med(buckets['l']):>10}{max(ms for _, ms, _, _ in results):>10.0f}"
          f"{sum(ms for _, ms, _, _ in results):>10.0f}{same:>8}/{len(results)}")
    if os.environ.get("SHOW_DIFF") and same < len(results):
        for raw, _, text, _ in results:
            if reference.get(raw) != text:
                print("   base:", reference[raw][:160]); print("   this:", text[:160]); break
