#!/bin/bash
# Copy the app's sources to dist/test-app with the identity of the separate test app, for
# build-test.sh and build-sim.sh --test. The checkout itself stays unchanged.
set -euo pipefail
cd "$(dirname "$0")"
copy=dist/test-app
rm -rf "$copy"
mkdir -p "$copy"
rsync -a --exclude dist ./ "$copy/"
plutil -replace CFBundleIdentifier -string app.diettracker.ios.test "$copy/Info.plist"
plutil -replace CFBundleDisplayName -string "Diet Tracker Test" "$copy/Info.plist"
plutil -replace CFBundleName -string DietTrackerTest "$copy/Info.plist"
cp test-icon.png "$copy/Assets.xcassets/AppIcon.appiconset/icon.png"
