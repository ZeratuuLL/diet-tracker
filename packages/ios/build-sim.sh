#!/bin/bash
# Build the app for the iPhone Simulator, with debug information. See README.md.
# Usage: build-sim.sh [--test]   With --test, the separate test app.
set -euo pipefail
cd "$(dirname "$0")"
source ./bundle.sh

name=DietTracker
case "${1-}" in
  "") ;;
  --test) name=DietTrackerTest ;;
  *) echo "Usage: build-sim.sh [--test]" >&2; exit 2 ;;
esac
out="$PWD/dist/sim/$name.app"
work=$PWD/dist/build-sim
rm -rf "$out" "$work"
if [ $name = DietTrackerTest ]; then
  ./test-copy.sh
  cd dist/test-app
fi
make_app iphonesimulator "$work" -Onone -g
mkdir -p "$(dirname "$out")"
mv "$app" "$out"
echo "$out"
describe "$out"
