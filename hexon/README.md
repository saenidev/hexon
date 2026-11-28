# Hexon: how it works and how it was measured

The overview is in [`.github/README.md`](../.github/README.md). This file is the
engineering record: what Hexon changes in Hex, why it is fast, and every
benchmark behind the claims.

Hexon is branch `main` of `saenidev/hexon` (remote `origin`), on top of
`anomalyco/hex` (remote `upstream`). It adds one rewrite engine: Phonon's refiner model (`Infatoshi/phonon-refiner-1.7b`, a
fine-tuned LFM3-1.7B), run on this Mac by a `llama-server` that Hex starts,
keeps loaded, and stops when Hex ends. Since 2026-11-27 it runs refiner
revision `2a2f6ef` (Phonon 1.1, `en_v6_avg`), with that revision's prompt.

## What changed

1. `src/dictation/refiner.rs` (new): the local rewrite engine. It picks the
   writing mode per app, matches on-screen terms to the dictation by sound,
   guards against runaway answers, runs the server's state machine, and reads
   each capture's context into the server while the speaker talks.
2. `src/dictation/refiner/prompt.rs`: the prompt refiner 1.1 was trained on,
   written from its model card: instruction, mode line, vocabulary, the
   screen's first 350 words (`On screen:`), the last 40 words before the
   cursor (`Before cursor:`), and the transcript through the join rule.
   `hexon/bench/check_prompt.py` checks it byte for byte against the 28
   prompts Phonon publishes for this revision.
3. `src/dictation/refiner/after/`: Hexon's own passes over the model's
   answer, each from a failure measured on the benchmarks below:
   - `kept.rs`: up to three spoken words the model only deleted come back,
     unless they were fillers ("um", a filler "like"), a repeat, part of a
     self-correction, spoken layout, or absorbed into a number;
   - `repeats.rs`: a restart (the same three or more words twice in a row)
     loses its first copy;
   - `openers.rs`: a leading "Okay,", "Yeah,", "Well,", "And", … the model
     dropped comes back (not "so", which the owner deletes; not in formal
     writing);
   - `lines.rs`: spoken "new paragraph" / "new line" standing alone become
     breaks, bullets lose the words "bullet point", dictated steps ("One, …
     Two, …", "Step one, …", "1. … 2. …") become a numbered list, and a formal
     email's greeting and sign-off go on their own lines;
   - `numbers.rs`: spoken phone numbers and amounts of money left in words
     become digits (`555-123-4567`, `$93.76`, `$1.5 million`).
   The length guard counts a run of number words once, so `555-123-4567` for
   ten spoken digits is not taken for a dropped dictation.
4. `src/screen_text.swift` (new): the front window's text from a screenshot
   (ScreenCaptureKit and Vision) in reading order, for the `On screen:` line
   and Labs › Screen vocabulary.
5. `src/dictation/caret_text.rs`, `src/recognition/context_watch.rs`: the text
   before the cursor is read for the refiner whenever a mode selects it; it
   reaches an OpenCode prompt only with Labs › Rewrite reads nearby text on.
   Screen terms go to the refiner only, so the speech model keeps its stream.
6. `src/dictation/processor.rs`: a mode whose rewrite model is
   `local/phonon-refiner` goes to the refiner instead of OpenCode.
7. `src/personal_commands.rs`: two built-in transformations,
   `lowercase-sentence-starts` and `no-final-period`.
8. `src/dictation/rounds.rs`: rounds (below), and the short release tail they
   use.
9. `src/dictation/refiner/bench.rs`: `hex dev refine`, the refiner as a JSONL
   filter, for the benchmarks.
10. `src/hexon_brand.rs` (new): the name and the colours. English UI text
    passing through `tr()` and `menu_label()` says Hexon where Hex's says Hex
    (as a word only, so "Hexagon" and the `hex` command stay), and
    `Paint::new` gets the OpenCode kit with a pink accent and info role.
    Tests see Hex's own strings and colours. `app/AppIcon.icon` is Hexon's
    icon, drawn by `hexon/icon/synth.py`.

## Why it is fast

1. Phonon's draft model through llama-server's `draft-dflash` mode: the small
   model proposes tokens, the refiner checks them. About 2x on long text.
2. Each writing mode has its own server slot holding its fixed prompt part
   (instruction, mode, vocabulary), so a dictation reads only what is new.
3. Read-ahead: when the capture's screen read and cursor read arrive (they
   start with the capture), the server reads the `On screen:` and
   `Before cursor:` lines into the mode's slot while the speaker is still
   talking. With a full 350-word screen a release reads about 21 tokens
   instead of 378 and answers in 83 ms instead of 277 ms (median).
4. A wake-up request at key release. A server idle for a few seconds answers
   two to five times slower; the wake-up overlaps the transcription.
5. The server runs in macOS's interactive scheduling tier.

## Benchmarks

`hexon/bench/` (results in `hexon/bench/results/`). Every system gets the same
input; answers are scored against intended texts: strict (same text), loose
(same words, ignoring case and punctuation), and word errors.

- `run_text.py`: 149 held-out cases written before any output was seen
  (`make_cases.py`), plus Phonon's 24 published correction and behaviour
  cases (read from a Phonon checkout, `PHONON_CHECKOUT`).
- `run_audio.py`: the same cases spoken by 10 voices (`make_audio.py`: Kokoro
  and macOS, US, UK, Indian and Australian English), through each speech
  model and each refiner.
- `run_corpus.py`: the owner's own dictations Phonon stored, scored against
  the owner's own edits and against Whisper large-v3-turbo.
- `check_prompt.py`, `check_passes.py`: the prompt against Phonon's, and the
  passes against Phonon's published rule cases (false alarms first).
- `phonon_engine.py`, `phonon_release.py`: Phonon.app's own engine, run with
  a sandboxed HOME so the owner's Phonon data is never touched.

Results on 2026-11-27 (M1 Max; Phonon 1.1 from Phonon.app, which runs its
MLX fallback on this Mac):

| | text: strict / loose / word errors | spoken (298 clips) | owner's edits, word errors | correction ms (median) |
| --- | --- | --- | --- | --- |
| no rewrite | 24% / 38% / 36.1% | 32% / 55% / 19.5% | 13.6% | 0 |
| previous Hexon (refiner 1.0.1) | 69% / 75% / 10.5% | 62% / 74% / 8.9% | 10.5% | 76 |
| Phonon 1.1 (number pass on) | 72% / 82% / 6.1% | 67% / 75% / 8.0% | 12.1% | 101 |
| **Hexon (refiner 1.1)** | **82% / 90% / 2.2%** | **76% / 87% / 3.0%** | 10.8% | **76** |

On the owner's edited dictations Hexon and its 1.0.1 predecessor are
level (5 clips better, 6 worse, 63 the same). Against Whisper on 185 of the
owner's dictations Hexon has the fewest word errors of any rewrite (9.3%;
Phonon 11.9%, the previous Hexon 10.3%). Hex's speech model hears better than
Phonon's (55% against 48% of spoken clips word-perfect before any rewrite).

Release latency, live (`live_release.py`): the owner's recordings played in
real time into a silent loopback device that a test copy of Hex records, and
the dictation stopped the moment the audio ends, as a key release would.
Same 80 recordings for all three (Phonon through its own streaming protocol,
`phonon_release.py --corpus`, which waits for its final transcript):

| | release to text (median / p90) | word errors vs Whisper | vs the owner's edits |
| --- | --- | --- | --- |
| Hexon, rounds off | 442 / 512 ms | 8.0% | 8.6% |
| Hexon, rounds on | 158 / 284 ms | 7.8% | 8.3% |
| Phonon 1.1 | 37 / 115 ms | 9.9% | 13.0% |

Phonon is faster because it keeps no audio after the release and its speech
model streams incrementally; Hexon keeps a tail (40 ms after a quiet
release, else 200 ms) so a word still sounding at the release is not lost.
With rounds on, 36 of 80 releases had everything ready (5 to 13 ms after the
tail); the rest waited for the round of the pause just before the release.
In today's benchmark runs Phonon's correction helper crashed twice (a
UnicodeDecodeError in its sidecar) and took a minute to reload.

What the tail buys (`--early 250`: the key goes up 250 ms before the audio
ends, the last word still sounding; same 80 recordings):

| | release to text (median) | word errors vs Whisper | last word lost |
| --- | --- | --- | --- |
| Hexon, 200 ms tail (rounds off) | 611 ms | 7.7% | 11 / 80 |
| Phonon 1.1, no tail | 73 ms | 10.1% | 14 / 80 |

A shorter tail and earlier rounds were tried and dropped: earlier rounds kept
the speech engine busy enough that releases waited for them (340 ms median),
and the shorter tail lost one more last word than the 200 ms one.

A quiet tail was tried and dropped on 2026-11-28: instead of the 200 ms
tail, a release while talking ended at the first 60 ms of quiet after the
release (no sooner than 40 ms). Same 80 recordings, rounds on, the quiet
tail off and then on: the median release went from 376 to 356 ms (13 ms
per clip at the median), word errors 8.0% against 7.9%, and the last word
was lost in 9 clips against 8. The speech detector reads a soft last
syllable as quiet: "honestly" came out "honest", and "Call of Duty clone"
lost "clone". Most of a release's time is the transcription and the
refiner, not the tail. (That day two other projects' llama-servers shared
the GPU, so every time is about twice the 2026-11-27 figures above.)

On the 91 dictations the owner made with Phonon 1.1 itself on 2026-11-27
(`run_corpus.py --since "2026-11-27 17:40"`), against Whisper: Hexon 10.7%
word errors, the previous Hexon 11.7%, Phonon's engine run again 13.1%, and what
Phonon actually pasted at the time (with its live screen context) 13.7%.

The owner chose accuracy over release latency on 2026-11-27 (paraphrased from
the choice "Keep accuracy" between keeping the tail, trying Hex's streaming
recognizer, and dropping the tail).

On the owner's edited dictations, split by what the edit was: where the owner
corrected words (24), Hexon and the previous Hexon are level at 17.4%
(Phonon 20.6%); where only style changed (32), Hexon is ahead, 4.9%
against 5.2%. Where the owner accepted Phonon's pasted text unchanged (25),
the reference is the 1.0.1 model's own wording, and the previous Hexon, which
runs that model, is closer to it: 10.0% against 11.6%, from three clips. The
owner accepted this as a tie on intent on 2026-11-27 (paraphrased from the
choice "Accept, it's done" over tuning rules to those clips).

## Rounds

`src/dictation/rounds.rs`: when the speaker pauses, a round transcribes the
whole recording so far and runs the mode's processing on it, which leaves the
refiner's answer in its cache. A release that only silence follows reuses
both, so nothing is left to do at key-up. Speech after a round makes it stale
and the release runs as before. The method is Phonon's "quiet reuse"
(`sidecar/stream_asr.py`).

A speaker who talks right up to the release gets a release round: what was
recorded up to the release is transcribed and refined while the tail records,
and the release reuses it if the tail brought no more speech. Otherwise the
whole clip runs as always, so the tail still catches a last word. A release
after 100 ms of quiet keeps a 40 ms tail instead of 200 ms, but only when the
40 ms are quiet too.

On while the file `fork-rounds` exists in `~/Library/Application
Support/hex/`; remove the file to turn it off. `hexon/bench/live_release.py
--rounds` compares off and on silently through BlackHole; `hexon/try-rounds.py`
does it through the real microphone (it speaks aloud).

## Updates

`hexon/update.sh` merges upstream's newest release tag into this branch,
builds, signs and installs it, tests the installed app with
`hexon/e2e-refiner.py`, and restores the previous app when the test fails. The
launchd job `com.saeni.hexon-update` runs it daily at 04:30; its log is
`~/Library/Logs/hexon-update.log`. A merge conflict or a failed build
changes nothing and posts a notification. Hex's own updater is off in this
build (`HEX_LOCAL_BUILD=1`).

Phonon's refiner is not followed automatically: a new revision means a new
prompt check (`check_prompt.py` against the new revision's fixtures), a new
`MODEL_REVISION` and `MODEL_FOLDER`, and the benchmarks again.

`hexon/install.sh` builds, signs with the keychain certificate "Hex Local
Build" (so macOS keeps the app's permissions across rebuilds), and installs.

## Use it

```sh
hex settings set dictation_processing.default_mode '{"name":"Global","post_processing":{"enabled":true,"model":"local/phonon-refiner","deadline_seconds":10}}'
```

`variant` may pin a writing mode: `minimal`, `casual`, `formal`, or `prompt`.
Without it the app in front picks one (AI assistants, terminals and editors
get `prompt`; personal chat `casual`; work chat and email `formal`; anything
else `minimal`).

## What it needs

1. `llama-server`: `Hex.app/Contents/Helpers/llama-server` if present, else
   Homebrew's (`brew install llama.cpp`).
2. The model `phonon-refiner-1.7b-Q4_K_S-e4.gguf` of revision `2a2f6ef`
   (SHA-256 `0455817…0e68`) and its drafter
   `phonon-refiner-1.7b-dflash2-drafter.gguf`, in
   `~/Library/Application Support/hex/models/phonon-refiner-1.1/`, else the
   copy Phonon 1.1 downloaded into `~/.cache/huggingface/hub`. The previous
   model (1.0.1) stays in `models/phonon-refiner/` for the benchmarks.

## Test it

`hexon/e2e-refiner.py` speaks sample sentences, sends them to a running Hex's
local API, and prints heard text beside pasted text. It needs Labs › Process
API transcripts on. For a build that sits beside the installed Hex:

```sh
HEX_TEST_BUILD=1 cargo build --locked --release
./target/release/hex app --hidden      # data in ~/Library/Application Support/hex-test
python3 hexon/e2e-refiner.py
./target/release/hex quit
```

## Licences

Hex is MIT. The refiner code here is written for Hexon from the model
card's published prompt format and from measured failures; Phonon itself is
GPL-3 and none of its source is copied in. The benchmarks read Phonon's
published fixtures in place from a Phonon checkout and never copy them in.
The model weights carry their own licence (see the model's page).
