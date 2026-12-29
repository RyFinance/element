#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
app="$scratch/Element.app"
mkdir -p "$app/Contents/"{MacOS,Resources} "$scratch/Element.iconset"
cp desktop/Info.plist "$app/Contents/"
swift desktop/Icon.swift "$scratch/Element.iconset"
iconutil -c icns "$scratch/Element.iconset" -o "$app/Contents/Resources/Element.icns"
swiftc -swift-version 6 -target arm64-apple-macosx14.0 -O desktop/{main,Commands,Connection,Web}.swift -o "$app/Contents/MacOS/Element"
codesign --force --sign - "$app"
# Replace only known generated bundles. Preserve unrelated apps with the same name.
replace_app() {
    local target="$1"
    if [[ -e "$target" || -L "$target" ]]; then
        if [[ -L "$target" ]]; then
            echo "Refusing to replace a symlink at $target" >&2
            exit 1
        fi
        local id
        id=$(plutil -extract CFBundleIdentifier raw "$target/Contents/Info.plist" 2>/dev/null || true)
        if [[ "$id" != org.elementlab.workstation && ! ( "$target" == Element.app && -f "$target/Contents/MacOS/applet" ) ]]; then
            echo "Another app exists at $target" >&2
            exit 1
        fi
        mv "$target" "$scratch/previous-$2.app"
    fi
    ditto "$app" "$target"
}
replace_app Element.app local
if [[ ${1:-} == --install ]]; then
    mkdir -p "$HOME/Applications"
    plutil -insert ElementRoot -string "$PWD" "$app/Contents/Info.plist"
    codesign --force --sign - "$app"
    replace_app "$HOME/Applications/Element.app" installed
fi
