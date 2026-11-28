<p align="center"><img src="assets/hexon-icon.png" width="128" alt="Hexon icon: a hot pink hexagon with a dark, turned hexagon at its centre"></p>

<h1 align="center">Hexon</h1>

<p align="center">Hold a key, talk, let go: the cleaned-up text appears at your cursor. All on your Mac.</p>

---

Local dictation is a commodity now. Parakeet hears you better than most
people type, it runs on a laptop, and a dozen apps wrap it. What still
differs is what happens between the words you said and the text that lands:
the "um"s, the restarts, the "four one five, eight six seven…" that should
have been a phone number, the email that should have had a greeting on its
own line.

Hexon is two good open projects joined into one app, plus the part that
makes them fit:

- **[Hex](https://github.com/anomalyco/hex)** (MIT) is the app: the shortcut,
  the speech models, history, per-app output steps, vocabulary, the local
  API. Hexon is built on it and follows its releases.
- **[Phonon](https://github.com/Infatoshi/phonon)** (GPL-3) trained a small
  model, [`phonon-refiner-1.7b`](https://huggingface.co/Infatoshi/phonon-refiner-1.7b),
  that turns what you said into what you meant. Hexon runs that model inside
  Hex. No Phonon source code is copied in; the prompt is written from the
  model card and checked byte for byte against Phonon's published examples.

The name is Hex + Phonon. The icon is Hex's hexagon in hot pink, one shape
with a turned hexagon at its heart.

## What Hexon adds to Hex

- **The refiner, on your machine.** A `llama-server` that Hexon starts, keeps
  warm and stops, with Phonon's draft model for about twice the speed on long
  text. It picks a writing mode from the app in front: prompt-style for
  terminals, editors and AI assistants, casual for personal chat, formal for
  work chat and email.
- **Context.** The front window's text (read on-device with Vision) and the
  words before your cursor go into the refiner, so names on screen come out
  spelled right. They're read while you're still talking, so they cost
  almost nothing at release.
- **Passes after the model,** each written from a measured failure: spoken
  phone numbers and money become digits, "new paragraph" and spoken lists
  become layout, a dropped "Okay," or "Yeah," comes back, a restarted phrase
  loses its first copy, and words the model deleted for no reason are put
  back.
- **Rounds.** When you pause, Hexon transcribes and refines what you've said
  so far, so letting go of the key usually has little left to do.
- **Its own look.** The Hexon name and a hot pink accent across the app,
  applied as one thin layer (`src/hexon_brand.rs`) where Hex already routes
  its text and colours, so Hex's own code stays as upstream wrote it.
- **It keeps itself current.** A nightly job merges Hex's newest release,
  builds, installs, dictates a test sentence through the installed app, and
  rolls back if the test fails.

## How it compares

Measured on an M1 Max on 2026-11-27. Full method and every number:
[`hexon/README.md`](../hexon/README.md).

| | text exactly right | spoken clips exactly right | word errors (spoken) |
| --- | --- | --- | --- |
| Hex, no rewrite | 24% | 32% | 19.5% |
| Phonon 1.1 | 72% | 67% | 8.0% |
| **Hexon** | **82%** | **76%** | **3.0%** |

149 cases written before any system's output was seen, plus the same cases
spoken by ten voices (298 clips). On real dictations scored against Whisper
large-v3-turbo, Hexon had 10.7% word errors and what Phonon pasted had
13.7%.

Phonon is faster at the release (37 ms median against Hexon's 158 ms). It
keeps no audio after you let go. Hexon keeps a short tail so a word still
sounding at the release isn't cut off, and that's on purpose.

## Install (macOS, Apple silicon)

Hexon builds from source for now.

```sh
git clone https://github.com/saenidev/hexon && cd hexon
brew install llama.cpp
# the refiner model, revision 2a2f6ef (Phonon 1.1):
uvx --from huggingface_hub hf download Infatoshi/phonon-refiner-1.7b \
  --revision 2a2f6ef99da599e7db244905faf7da77ce3755d1 \
  phonon-refiner-1.7b-Q4_K_S-e4.gguf phonon-refiner-1.7b-dflash2-drafter.gguf
```

`hexon/install.sh` builds Hex's app under the name Hexon, signs it with a
code-signing certificate named "Hex Local Build" in your login keychain (a
self-signed one from Keychain Access works; a stable identity keeps macOS's
microphone and accessibility grants across rebuilds), and installs
`/Applications/Hexon.app`. Then turn the refiner on:

```sh
/Applications/Hexon.app/Contents/MacOS/hex settings set dictation_processing.default_mode \
  '{"name":"Global","post_processing":{"enabled":true,"model":"local/phonon-refiner","deadline_seconds":10}}'
```

Hexon keeps Hex's bundle ID, `hex` command and data folder, so it replaces
an installed Hex and keeps its settings, history and models. Don't run both.

## Repository layout

The tree is Hex's, with Hexon's changes on top. The refiner lives in
`src/dictation/refiner*`, rounds in `src/dictation/rounds.rs`, and Hexon's
own scripts, benchmarks and notes in [`hexon/`](../hexon/). Hex's own README
is [`README.md`](../README.md) at the root, kept as upstream wrote it.

## Credits and licences

- Hex: Christopher (Kit) Langton and contributors, [MIT](../LICENSE). Hexon's changes are
  MIT too.
- Phonon and its refiner model: [Infatoshi](https://github.com/Infatoshi).
  The model weights are under their own licence (LFM 1.0, from Liquid AI's
  base model). Hexon downloads nothing on your behalf and redistributes no
  weights.
- Speech models: NVIDIA's Parakeet by default, through Hex.
