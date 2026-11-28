<p align="center"><img src="assets/hexon-icon.png" width="128" alt="Hexon icon: a hot pink hexagon with a dark, turned hexagon at its centre"></p>

<h1 align="center">Hexon</h1>

<p align="center">Local voice dictation for Mac. Hold a key, speak, and it pastes what you meant.</p>

Hexon is a combination of two open-source dictation apps:
[Hex](https://github.com/anomalyco/hex) and
[Phonon](https://github.com/Infatoshi/phonon). Hex is the app: the
shortcut, the speech models, history, per-app output steps, meetings. Phonon
contributes its correction model, the
[Phonon refiner](https://huggingface.co/Infatoshi/phonon-refiner-1.7b), which
turns what you said into what you meant to type. Hexon runs that model inside
Hex, on your Mac, and adds the fixes and speed-ups around it. The name is
Hex + Phonon.

## Why Hexon

- **Against Hex:** Hex has no correction model of its own (its rewrite sends
  text to an AI model through OpenCode). Hexon corrects on your Mac with a
  model trained for it, using what's on screen and before your cursor: text
  that comes out exactly right goes from 24% to 82%.
- **Against Phonon:** more accurate on every test set (82% against 72%
  exactly right, 3.0% against 8.0% word errors on spoken clips), from Hex's
  better speech model, Hexon's fixes after the model, and not cutting off the
  last word. And everything Hex has: per-app output steps, a dozen speech
  models, Meetings, Annotate, the CLI and local API.
- **What it gives up:** Phonon is faster at key-up (37 ms against 158 ms),
  installs in one command, and has stats pages. Hexon builds from source.
  The refiner is English only, in both.

## How it works

- hold the shortcut, speak, then let go
- Parakeet (through Hex) transcribes on your Mac
- Phonon's refiner rewrites the transcript: fillers and false starts gone, misheard names fixed, only the final version kept when you correct yourself
- Hexon's own fixes run after the model, and the text lands at your cursor
- nothing leaves your machine

## What it does

From Hex:

- hold or tap a shortcut to dictate, in any app
- History, Vocabulary, word replacements and output steps per app or website
- Meetings records a call and writes the transcript; Annotate records the screen while you draw and talk
- a dozen speech models to choose from, and an authenticated local API and CLI

From Phonon:

- the refiner, a 1.7B model trained on 77k transcripts rewritten into what the speaker meant
- a writing mode picked from the app you dictate into: prompt in AI assistants, terminals and editors; casual in chat; formal in email; minimal elsewhere

Hexon's own: the engine that runs Phonon's model inside Hex, and most of the
pipeline below.

## The pipeline

One dictation, start to finish. **Bold** is what Hexon added.

| | What happens | From |
| --- | --- | --- |
| 1. Key down | Hex starts recording. **Hexon reads the front window's text (ScreenCaptureKit and Vision, on device) and the words before your cursor.** | Hex, **Hexon** |
| 2. You talk | Parakeet transcribes. **The screen and cursor text go into the refiner while you're still talking (a release then reads 21 tokens instead of 378: 83 ms instead of 277 ms). At each pause, Finish while you pause transcribes and corrects everything so far, so the answer is ready before you let go.** | Hex, **Hexon** |
| 3. Key up | **Hexon wakes the refiner (an idle model answers two to five times slower) while it keeps 40–200 ms of audio after the release, so a word still sounding isn't lost; when nothing new came in, the pause's answer is used as is.** | **Hexon** |
| 4. The refiner | Phonon's 1.7B model rewrites the transcript in a writing mode picked from the app. **Hexon runs it in a `llama-server` it starts, keeps warm and stops; uses Phonon's draft model for about twice the speed; keeps each writing mode's fixed prompt loaded; writes Phonon 1.1's prompt byte for byte (checked against Phonon's 28 published prompts); and guards against runaway answers.** | Phonon, **Hexon** |
| 5. After the model | **Fixes for failures the benchmarks found: spoken phone numbers and money become digits; "new paragraph", bullets and spoken steps become layout; an email's greeting and sign-off get their own lines; a dropped "Okay," or "Yeah," comes back; a restarted phrase loses its first copy; up to three words the model deleted for no reason are put back.** | **Hexon** |
| 6. Output steps | Your word replacements and transformations, per app. **Hexon adds two built-ins: lowercase sentence starts, and no final period (keeps ? and !).** | Hex, **Hexon** |
| 7. Paste | The text lands at your cursor. | Hex |

Around the pipeline, also Hexon's:

- **benchmarks** (`hexon/bench/`): 149 cases written before any output was seen, the same cases spoken by ten voices, and real dictations scored against Whisper and against the speaker's own edits, run on Hex alone, Phonon and Hexon alike
- **a nightly update** that merges each Hex release, tests a spoken dictation through the installed app, and rolls back if it fails
- **the window**: a Phonon's refiner card in Output (model status, writing mode, Finish while you pause), Hexon's name and icon, the pink accent and plum surfaces, and every animation about 1.6 times faster

<img src="assets/hexon-refiner.png" width="600" alt="Hexon's Output pane: Phonon's refiner card with the model ready, the writing mode following the app, and Finish while you pause on">

## How it compares

Measured on an M1 Max on 2026-11-27; full method in [`hexon/README.md`](../hexon/README.md).

| | text exactly right | spoken clips, word errors | key-up to text |
| --- | --- | --- | --- |
| Hex, no rewrite | 24% | 19.5% | — |
| Phonon 1.1 | 72% | 8.0% | 37 ms |
| **Hexon** | **82%** | **3.0%** | 158 ms |

Phonon is faster at the release: it stops listening the moment you let go.
Hexon keeps listening for up to 200 ms after, so a word still sounding isn't cut off.

## Install

Apple silicon, built from source:

```sh
git clone https://github.com/saenidev/hexon && cd hexon
brew install llama.cpp
uvx --from huggingface_hub hf download Infatoshi/phonon-refiner-1.7b \
  --revision 2a2f6ef99da599e7db244905faf7da77ce3755d1 \
  phonon-refiner-1.7b-Q4_K_S-e4.gguf phonon-refiner-1.7b-dflash2-drafter.gguf
./hexon/install.sh
```

`install.sh` signs the app with a code-signing certificate named "Hex Local
Build" in your login keychain (a self-signed one from Keychain Access works) and
installs `/Applications/Hexon.app`. Then have every dictation go through the
refiner:

```sh
/Applications/Hexon.app/Contents/MacOS/hex settings set dictation_processing.default_mode \
  '{"name":"Global","post_processing":{"enabled":true,"model":"local/phonon-refiner","deadline_seconds":10}}'
```

Hexon keeps Hex's bundle ID, `hex` command and data folder, so it takes over an
installed Hex with its settings and history. Don't run both.

## Staying current

`hexon/update.sh` merges each new Hex release, builds, installs, tests a
spoken dictation through the installed app, and puts the previous version back
if the test fails. Hexon's changes live in their own files
(`src/dictation/refiner*`, `src/rune_ui/hexon/`, `src/hexon_brand.rs`) so those
merges stay clean. Hex's own README is [`README.md`](../README.md) at the root.

## Licence

Hexon's code is MIT, like Hex's ([LICENSE](../LICENSE)).

**Phonon's code (GPL-3.0) is not in Hexon.** Hexon only uses Phonon's model,
and talks to it through `llama-server`. The refiner code was written from the
model's own documentation: the model card's prompt format and join rule, and
`phonon_refiner.json`'s writing-mode lines, which ship with the model under
its licence, not with Phonon's source. A line-by-line comparison against
Phonon's source finds no shared code beyond standard API calls, imports and
the English number words. The benchmarks run Phonon.app as a separate program
and read its published test cases from a Phonon checkout; nothing of it is
copied in.

**The refiner model** (and its draft model) is under the
[LFM Open License v1.0](https://huggingface.co/Infatoshi/phonon-refiner-1.7b/blob/main/LICENSE),
because it is fine-tuned from Liquid AI's LFM3-1.7B. Hexon doesn't include the
weights: you download them from Hugging Face, so that licence applies to your
copy, not to Hexon's code. It allows any use except commercial use by an
organisation with $10M or more in annual revenue.
Anyone who ships the weights with Hexon must include that licence and its
NOTICE. Parakeet, Hex's speech model, is CC-BY-4.0.

Credits: Hex by Kit Langton and contributors; Phonon and its refiner by
[Infatoshi](https://github.com/Infatoshi), built on Liquid AI's LFM3.
