# This fork: Hex with Phonon's correction model inside

Branch `phonon-refiner` of `anomalyco/hex` (remote `upstream`). It adds one
rewrite engine: Phonon's refiner model (`Infatoshi/phonon-refiner-1.7b`, a
fine-tuned LFM3-1.7B), run on this Mac by a `llama-server` that Hex starts,
keeps loaded, and stops when Hex ends.

## What changed

1. `src/dictation/refiner.rs` (new): the prompt, vocabulary line, writing
   mode per app, length guard, and the server's state machine.
2. `src/dictation/processor.rs`: a mode whose rewrite model is
   `local/phonon-refiner` goes to the refiner instead of OpenCode, and the
   model loads when settings load.
3. `src/dictation.rs`: registers the module.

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
