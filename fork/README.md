# This fork: Hex with Phonon's correction model inside

Branch `phonon-refiner` of `anomalyco/hex` (remote `upstream`). It adds one
rewrite engine: Phonon's refiner model (`Infatoshi/phonon-refiner-1.7b`, a
fine-tuned LFM3-1.7B), run on this Mac by a `llama-server` that Hex starts,
keeps loaded, and stops when Hex ends.

## What changed

1. `src/dictation/refiner.rs` (new): the local rewrite engine. It builds
   Phonon's prompt, picks the writing mode per app, matches on-screen terms
   to the dictation by sound, guards against runaway answers, and runs the
   server's state machine.
2. `src/screen_text.swift` (new): the front window's text from a screenshot
   (ScreenCaptureKit and Vision), for Labs › Screen vocabulary.
3. `src/dictation/processor.rs`: a mode whose rewrite model is
   `local/phonon-refiner` goes to the refiner instead of OpenCode.
4. `src/personal_commands.rs`: two built-in transformations,
   `lowercase-sentence-starts` and `no-final-period`.
5. `src/dictation.rs`: a release after 300 ms of quiet keeps a 40 ms tail
   instead of 200 ms.
6. `src/recognition/context_watch.rs`: screen terms go to the refiner only,
   so the speech model keeps its live stream.

## Why it is fast

Measured on real dictations (`fork/bench-refiner.py`), same text out:

1. Phonon's draft model through llama-server's `draft-dflash` mode: the small
   model proposes tokens, the refiner checks them. About 2x on long text.
2. The fixed prompt part (instruction, mode, vocabulary) is read once per
   writing mode into its own server slot. With `--swa-full` the server can
   return to the end of that part, so each dictation reads only its own
   words (about 20 tokens instead of 180).
3. A wake-up request at key release. A server idle for a few seconds answers
   two to five times slower; the wake-up overlaps the transcription.
4. The server runs in macOS's interactive scheduling tier.

## Rounds

`src/dictation/rounds.rs`: when the speaker pauses, a round transcribes the
whole recording so far and runs the mode's processing on it, which leaves the
refiner's answer in its cache. A release that only silence follows reuses
both, so nothing is left to do at key-up. Speech after a round makes it stale
and the release runs as before. The method is Phonon's "quiet reuse"
(`sidecar/stream_asr.py`). On while the file `fork-rounds` exists in
`~/Library/Application Support/hex/`; remove the file to turn it off.
`fork/try-rounds.py` tests it through the real microphone (it speaks aloud).

## Updates

`fork/update.sh` merges upstream's newest release tag into this branch,
builds, signs and installs it, tests the installed app with
`fork/e2e-refiner.py`, and restores the previous app when the test fails. The
launchd job `com.saeni.hex-fork-update` runs it daily at 04:30; its log is
`~/Library/Logs/hex-fork-update.log`. A merge conflict or a failed build
changes nothing and posts a notification. Hex's own updater is off in this
build (`HEX_LOCAL_BUILD=1`).

`fork/install.sh` builds, signs with the keychain certificate "Hex Local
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
2. The model file `phonon-refiner-1.7b-Q4_K_S-e4.gguf`: in
   `~/Library/Application Support/hex/models/phonon-refiner/`, else the copy
   Phonon downloaded into `~/.cache/huggingface/hub`.

## Test it

`fork/e2e-refiner.py` speaks sample sentences, sends them to a running Hex's
local API, and prints heard text beside pasted text. It needs Labs › Process
API transcripts on. For a build that sits beside the installed Hex:

```sh
HEX_TEST_BUILD=1 cargo build --locked --release
./target/release/hex app --hidden      # data in ~/Library/Application Support/hex-test
python3 fork/e2e-refiner.py
./target/release/hex quit
```

## Licences

Hex is MIT. The refiner code here is written for this fork from Phonon's
published prompt format; Phonon itself is GPL-3 and none of its source is
copied in. The model weights carry their own licence (see the model's page).
