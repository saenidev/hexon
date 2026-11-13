#!/bin/sh
# Build this fork, sign it with the local certificate "Hex Local Build", and
# install it as /Applications/Hex.app.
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

bundle=$(HEX_LOCAL_BUILD=1 HEX_RELEASE_UNSIGNED=1 "$root/scripts/build-app.sh")

# Same order and options as scripts/build-app.sh, with the local identity.
codesign --force --sign "$identity" "$bundle/Contents/Library/HexMicrophone.driver"
codesign --force --sign "$identity" --identifier anomaly.hex.scrawl-helper "$bundle/Contents/MacOS/scrawl-helper"
codesign --force --sign "$identity" --entitlements "$root/.github/release/hex.entitlements" "$bundle"
codesign --verify --deep --strict "$bundle"

installed=/Applications/Hex.app
if [ -x "$installed/Contents/MacOS/hex" ]; then
  "$installed/Contents/MacOS/hex" quit >/dev/null 2>&1 || true
  tries=20
  while pgrep -f "$installed/Contents/MacOS/hex" >/dev/null 2>&1 && [ "$tries" -gt 0 ]; do
    sleep 1
    tries=$((tries - 1))
  done
  # A Hex that did not answer `quit` would keep running the old build.
  if pgrep -f "$installed/Contents/MacOS/hex" >/dev/null 2>&1; then
    pkill -TERM -f "$installed/Contents/MacOS/hex" || true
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
