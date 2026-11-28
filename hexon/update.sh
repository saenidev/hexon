#!/bin/sh
# Keep Hexon current without anyone doing anything: merge upstream Hex's
# newest release into the fork, build and sign it, install it, test the
# installed app from the outside, and go back to the previous app if the test
# fails. launchd runs this daily (hexon/com.saeni.hexon-update.plist).
#
# It follows upstream's release tags (v3.5.0, ...), not its dev branch, which
# moves about thirty commits a day.
#
# It stops, changes nothing, and posts a notification when:
#   - the checkout has uncommitted changes (someone is working in it),
#   - the merge conflicts (a person or an agent has to resolve it),
#   - the build fails.
# It waits for the next run when Hex is recording.
#
# Usage: update.sh [--force]   --force rebuilds and reinstalls even when the
#                              fork already contains the newest release.
set -u
root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
PATH="$HOME/.rustup/toolchains/stable-aarch64-apple-darwin/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
export PATH
log="$HOME/Library/Logs/hexon-update.log"
state="$HOME/Library/Application Support/hex-fork"
installed=/Applications/Hexon.app
hex="$installed/Contents/MacOS/hex"
force=${1:-}

say() { printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >>"$log"; }
notify() {
  say "NOTIFY: $1"
  /usr/bin/osascript -e "display notification \"$1\" with title \"Hex fork update\"" >/dev/null 2>&1 || true
}
stop() { notify "$1"; exit 1; }

mkdir -p "$state"
cd "$root" || exit 1
say "run started"

# One run at a time.
if ! mkdir "$state/lock" 2>/dev/null; then
  say "another run holds the lock; leaving"
  exit 0
fi
trap 'rmdir "$state/lock" 2>/dev/null' EXIT

branch=$(git rev-parse --abbrev-ref HEAD)
[ "$branch" = main ] || stop "The checkout is on $branch, not main. Nothing was changed."
[ -z "$(git status --porcelain)" ] || stop "Hexon has uncommitted changes, so no update was tried."

git fetch --quiet --tags upstream >>"$log" 2>&1 || { say "fetch failed (offline?); leaving"; exit 0; }
tag=$(git tag --sort=-v:refname | grep -E '^v[0-9]+\.[0-9]+\.[0-9]+$' | head -1)
[ -n "$tag" ] || { say "no release tag found"; exit 0; }

if git merge-base --is-ancestor "$tag" HEAD && [ "$force" != --force ]; then
  say "already contains $tag; nothing to do"
  exit 0
fi

# Never restart Hexon under a recording.
busy() {
  "$hex" status --json 2>/dev/null | python3 -I -c '
import json, sys
s = json.load(sys.stdin)
idle = s["capture"]["state"] == "idle" and not s["capture"]["pending_jobs"] and s["meeting"]["state"] == "idle"
sys.exit(1 if idle else 0)'
}
if [ -x "$hex" ] && pgrep -f "$hex" >/dev/null 2>&1 && busy; then
  say "Hexon is recording; will try again next run"
  exit 0
fi

before=$(git rev-parse HEAD)
if ! git merge-base --is-ancestor "$tag" HEAD; then
  say "merging $tag"
  if ! git merge --no-edit "$tag" >>"$log" 2>&1; then
    files=$(git diff --name-only --diff-filter=U | tr '\n' ' ')
    git merge --abort >>"$log" 2>&1
    stop "Hex $tag conflicts with Hexon in: $files. Ask Claude to merge it (say: merge upstream Hex into Hexon)."
  fi
fi

# Keep the running app, so a bad build can be undone.
rm -rf "$state/previous.app"
[ -d "$installed" ] && /usr/bin/ditto "$installed" "$state/previous.app"

say "building and installing"
if ! "$root/hexon/install.sh" >>"$log" 2>&1; then
  git reset --quiet --hard "$before"
  stop "Hex $tag did not build with Hexon's changes. The installed app is unchanged."
fi

# Test the installed app from the outside: spoken audio in, pasted text out.
sleep 8
"$hex" start >/dev/null 2>&1 || true
lab_was_on=$("$hex" settings get labs.api_processing 2>/dev/null | grep -c true)
"$hex" labs on api-processing >/dev/null 2>&1
sleep 8
if python3 -I "$root/hexon/e2e-refiner.py" "$HOME/Library/Application Support/hex" >>"$log" 2>&1; then
  [ "$lab_was_on" -gt 0 ] || "$hex" labs off api-processing >/dev/null 2>&1
  say "installed and tested $(git describe --tags --always)"
  # Publish the tested merge; a push that fails (offline) waits for the next run.
  git push --quiet origin main >>"$log" 2>&1 || say "push to origin failed"
  notify "Hexon now includes Hex $tag."
  exit 0
fi

# The new build fails its test: put the previous app and code back.
say "test failed; restoring the previous app"
"$hex" quit >/dev/null 2>&1 || true
sleep 3
pkill -TERM -f "$hex" 2>/dev/null || true
if [ -d "$state/previous.app" ]; then
  rm -rf "$installed"
  /usr/bin/ditto "$state/previous.app" "$installed"
fi
git reset --quiet --hard "$before"
/usr/bin/open "$installed"
sleep 6
[ "$lab_was_on" -gt 0 ] || "$hex" labs off api-processing >/dev/null 2>&1
stop "Hex $tag built but failed the dictation test, so the previous version was put back."
