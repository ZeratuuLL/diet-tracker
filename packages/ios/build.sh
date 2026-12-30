#!/bin/bash
# Build the iPhone app as an unsigned .ipa. Needs only Xcode's iOS SDK: no simulator or
# device support download, Apple account or signing identity. See README.md.
# Usage: build.sh [version]   Without one, the version in Info.plist is used.
set -euo pipefail
cd "$(dirname "$0")"
source ./bundle.sh

ipa="$PWD/dist/DietTracker.ipa"
work=dist/build
rm -rf "$work" "$ipa"
make_app iphoneos "$work/Payload" -O -whole-module-optimization
mv "$work/Payload/icons.plist" "$work/Payload/actool.log" "$work/"  # an .ipa holds only the app
xcrun --sdk iphoneos strip -Sx "$app/DietTracker"
if [ $# -gt 0 ]; then plutil -replace CFBundleShortVersionString -string "$1" "$app/Info.plist"; fi
describe "$app"
plutil -convert binary1 "$app/Info.plist"

(cd "$work" && zip -qry "$ipa" Payload)
echo "$ipa"
