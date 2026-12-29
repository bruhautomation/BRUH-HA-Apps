#!/bin/bash
# Builds the BRUH Panel APK: TECHO5's Android app and its daemon at pinned commits, the changes in
# patches/, and the room controls from bruh-cast/controls. README.md says what it needs.
#
#   KEYSTORE=... KEYSTORE_PASS_FILE=... ANDROID_SDK_ROOT=... techo5-panel/build.sh [work folder]
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
# Move these two together with the patches (README.md, "Taking a newer TECHO5").
TECHO5=af224a5a15332465a48bf3316b37ab3bd8bd9787
PANEL=98fd782d5d1c64ad4d9e46010976134077f02f95
controls=${CONTROLS:-$here/../bruh-cast/controls}
work=${1:-$here/build}

[ -f "$controls/android/addon.json" ] || { echo "no room controls at $controls (set CONTROLS)" >&2; exit 1; }
mkdir -p "$work"
work=$(cd "$work" && pwd)
controls=$(cd "$controls" && pwd)

source_at() { # name, commit
    if [ ! -d "$work/$1/.git" ]; then
        git clone -q "https://github.com/HuskerMinion/$1.git" "$work/$1"
    fi
    git -C "$work/$1" checkout -q -f "$2"
    git -C "$work/$1" clean -qfd
    git -C "$work/$1" apply --index "$here/patches/$1.patch"
}
source_at techo5 "$TECHO5"
source_at techo5-panel "$PANEL"
[ -f "$work/techo5/inputs/models/okay_nabu.tflite" ] || (cd "$work/techo5" && python3 tools/fetch-inputs.py)

# The controls' own version, which their manifest here does not follow.
rm -rf "$work/controls"
cp -r "$controls" "$work/controls"
version=$(cat "$controls/VERSION")
sed -i "s/\"version\": \"[^\"]*\"/\"version\": \"$version\"/" "$work/controls/android/addon.json"

PACKAGE=com.bruhautomation.panel LABEL="BRUH Panel" ADDONS="$work/controls:./cmd/roomcontrols" \
    PANEL_UPDATE_URL=${PANEL_UPDATE_URL:-https://github.com/bruhautomation/bruh-ha-apps/releases/download/panel} sh "$work/techo5-panel/tools/build-apk.sh" "$work/techo5"
echo "$work/techo5-panel/build/techo5-panel.apk"
