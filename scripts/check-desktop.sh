#!/bin/bash
# Exercise AppKit and WebKit on a logged-in Mac without submitting a job or importing data.
set -euo pipefail
cd "$(dirname "$0")/.."
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
app="$scratch/Element Test.app"
mkdir -p "$app/Contents/MacOS"
cp desktop/Info.plist "$app/Contents/"
plutil -insert ElementRoot -string "$PWD" "$app/Contents/Info.plist"
plutil -replace CFBundleIdentifier -string org.elementlab.workstation.smoke "$app/Contents/Info.plist"
swiftc -swift-version 6 -target arm64-apple-macosx14.0 -D SMOKE desktop/{main,Commands,Connection,Web,Smoke}.swift -o "$app/Contents/MacOS/Element"
codesign --force --sign - "$app"
"$app/Contents/MacOS/Element"
