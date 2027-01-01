#!/bin/bash
# Publish a test build where Sidelight finds it: a GitHub pre-release with the .ipa, and its entry in
# the source list on the `test` branch. See README.md.
# Usage: publish-test.sh [--dry-run]   With --dry-run it builds, prints both and publishes nothing.
set -euo pipefail
cd "$(dirname "$0")"

dry=
case "${1-}" in
  "") ;;
  --dry-run) dry=1 ;;
  *) echo "Usage: publish-test.sh [--dry-run]" >&2; exit 2 ;;
esac
stop() { echo "Not published: $1" >&2; exit 1; }

remote=$(git remote get-url origin)
repo=$(sed -nE 's#^(git@github\.com:|ssh://git@github\.com/|https://([^@/]*@)?github\.com/)([^/]+/[^/]+)$#\3#p' <<<"${remote%.git}")
[ -n "$repo" ] || stop "the origin remote is not a GitHub repository."
head=$(git rev-parse HEAD)
heads=$(git ls-remote --heads origin)
if [ -z "$dry" ]; then
  [ -z "$(git status --porcelain)" ] || stop "the checkout has uncommitted changes."
  awk -v head="$head" '$1 == head && $2 != "refs/heads/test" { found = 1 } END { exit !found }' <<<"$heads" ||
    stop "HEAD is not the pushed head of a branch on origin. Push it first."
  gh auth status --hostname github.com >/dev/null 2>&1 || stop "gh is not signed in to GitHub."
fi

# The list continues the one on the `test` branch, which starts from HEAD the first time.
list=packages/ios/test-source.json
base=$head
earlier='[]'
if grep -q 'refs/heads/test$' <<<"$heads"; then
  git fetch --quiet origin refs/heads/test
  base=$(git rev-parse FETCH_HEAD)
  earlier=$(git show "$base:$list" | jq '.apps[0].versions')
fi

./build-test.sh
ipa="$PWD/dist/DietTrackerTest.ipa"
plist=dist/test-app/dist/build/Payload/DietTracker.app/Info.plist
field() { plutil -extract "$1" raw "$plist"; }
version=$(field CFBundleShortVersionString)
build=$(field CFBundleVersion)
tag="ios-test-$build"
source_json=$(jq -n --arg repo "$repo" --arg version "$version" --arg build "$build" --arg tag "$tag" \
  --arg name "$(field CFBundleDisplayName)" --arg bundle "$(field CFBundleIdentifier)" \
  --arg minimum "$(field MinimumOSVersion)" --arg date "$(date +%F)" --argjson size "$(stat -f %z "$ipa")" \
  --arg sha256 "$(shasum -a 256 "$ipa" | cut -d' ' -f1)" --argjson earlier "$earlier" '
  {name: $name, website: "https://github.com/\($repo)", apps: [{
    name: $name, bundleIdentifier: $bundle, developerName: "Diet Tracker",
    versions: ([{version: $version, buildVersion: $build, date: $date, minOSVersion: $minimum, size: $size, sha256: $sha256,
                 downloadURL: "https://github.com/\($repo)/releases/download/\($tag)/DietTrackerTest.ipa"}] + $earlier)}]}')
release=(gh release create "$tag" "$ipa" --repo "$repo" --prerelease --target "$head"
         --title "Diet Tracker Test $version ($build)" --notes "Test build of commit $head.")

if [ -n "$dry" ]; then
  echo
  echo "Dry run, nothing is published. Release command:"
  printf '%q ' "${release[@]}"
  echo
  echo "$list on the test branch:"
  echo "$source_json"
  exit
fi

main=$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")
tree="$main/.dev/worktrees/test-channel"
git worktree add --quiet --detach "$tree" "$base"
trap 'git worktree remove --force "$tree"' EXIT
"${release[@]}"
echo "$source_json" >"$tree/$list"
git -C "$tree" add "$list"
git -C "$tree" commit --quiet -m "Test: list build $build for Sidelight"
git -C "$tree" push --quiet origin HEAD:refs/heads/test
echo "Listed build $build in https://raw.githubusercontent.com/$repo/test/$list"
