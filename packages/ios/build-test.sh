#!/bin/bash
# Build this checkout's iPhone app as a separate test app, installed beside the released one. See README.md.
set -euo pipefail
cd "$(dirname "$0")"
source ./bundle.sh

ipa="$PWD/dist/DietTrackerTest.ipa"
copy=dist/test-app
rm -f "$ipa"
./test-copy.sh
"$copy/build.sh" >"$copy/build.log" || { cat "$copy/build.log"; exit 1; }
mv "$copy/dist/DietTracker.ipa" "$ipa"
sleep 1  # a build started right after this one gets a later second, and so a higher number

echo "$ipa"
describe "$copy/dist/build/Payload/DietTracker.app"
echo "Built from $(git rev-parse HEAD)"
if [ -n "$(git status --porcelain -- . ../app/web/icons.svg)" ]; then echo "with uncommitted changes in packages/ios or the shared icons"; fi
