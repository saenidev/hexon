#!/bin/sh
# Build this fork, sign it with the local certificate "Hex Local Build", and
# install it as /Applications/Hexon.app.
#
# The local certificate gives every build the same signature identity, so
# macOS keeps the microphone and accessibility permissions across rebuilds.
# (An ad-hoc signature is tied to one exact build; each rebuild loses them.)
# The certificate lives in the login keychain; `security find-identity -p
# codesigning` lists it.
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
identity="Hex Local Build"
PATH="$HOME/.rustup/toolchains/stable-aarch64-apple-darwin/bin:$PATH"
export PATH

if ! security find-identity -p codesigning | grep -q "\"$identity\""; then
  echo "The signing certificate \"$identity\" is not in the keychain." >&2
  exit 1
fi

built=$(HEX_LOCAL_BUILD=1 HEX_RELEASE_UNSIGNED=1 "$root/scripts/build-app.sh")

# Upstream's script builds Hex.app; Hexon is the same bundle under its own
# name. The bundle ID (anomaly.hex), the `hex` executable and its data folder
# stay upstream's, so settings, history, models and permissions carry over and
# upstream merges stay clean.
bundle="$(dirname "$built")/Hexon.app"
rm -rf "$bundle"
mv "$built" "$bundle"
plutil -replace CFBundleName -string Hexon "$bundle/Contents/Info.plist"
plutil -replace CFBundleDisplayName -string Hexon "$bundle/Contents/Info.plist"

# Same order and options as scripts/build-app.sh, with the local identity.
codesign --force --sign "$identity" "$bundle/Contents/Library/HexMicrophone.driver"
codesign --force --sign "$identity" --identifier anomaly.hex.scrawl-helper "$bundle/Contents/MacOS/scrawl-helper"
codesign --force --sign "$identity" --entitlements "$root/.github/release/hex.entitlements" "$bundle"
codesign --verify --deep --strict "$bundle"

installed=/Applications/Hexon.app
# Quit the running app, Hexon or a Hex it replaces: both answer `hex quit`
# through the shared data folder, and two would fight over the shortcut.
running='/Applications/Hex(on)?\.app/Contents/MacOS/hex'
if pgrep -f "$running" >/dev/null 2>&1; then
  "$bundle/Contents/MacOS/hex" quit >/dev/null 2>&1 || true
  tries=20
  while pgrep -f "$running" >/dev/null 2>&1 && [ "$tries" -gt 0 ]; do
    sleep 1
    tries=$((tries - 1))
  done
  # An app that did not answer `quit` would keep running the old build.
  if pgrep -f "$running" >/dev/null 2>&1; then
    pkill -TERM -f "$running" || true
    sleep 2
  fi
fi
/usr/bin/ditto "$bundle" "$installed.installing"
rm -rf "$installed"
mv "$installed.installing" "$installed"
# Only the installed copy should answer for the app ID.
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -u "$bundle" >/dev/null 2>&1 || true
/usr/bin/open "$installed"
echo "$installed"
