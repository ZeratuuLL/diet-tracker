# The app bundle, for build.sh and build-sim.sh, which source this file in packages/ios.

# make_app <sdk> <folder> [swiftc options]: compile Sources/ into <folder>/DietTracker.app and set `app` to it.
make_app() {
  local sdk=$1 folder=$2 minimum target platform version now
  shift 2
  app="$folder/DietTracker.app"
  minimum=$(plutil -extract MinimumOSVersion raw Info.plist)
  case $sdk in
    iphoneos) target="arm64-apple-ios$minimum" platform=iPhoneOS ;;
    iphonesimulator) target="arm64-apple-ios$minimum-simulator" platform=iPhoneSimulator ;;
  esac
  mkdir -p "$app"
  xcrun --sdk "$sdk" swiftc Sources/*.swift -target "$target" \
    -swift-version 5 -parse-as-library -module-name DietTracker "$@" -o "$app/DietTracker"

  xcrun actool Assets.xcassets --compile "$app" --platform "$sdk" --minimum-deployment-target "$minimum" \
    --target-device iphone --target-device ipad --app-icon AppIcon \
    --output-partial-info-plist "$folder/icons.plist" --warnings --errors >"$folder/actool.log" || { cat "$folder/actool.log"; exit 1; }

  cp Info.plist "$app/Info.plist"
  /usr/libexec/PlistBuddy -c "Merge $folder/icons.plist" "$app/Info.plist" >/dev/null
  # What Xcode records about the SDK; iOS reads it to decide compatibility behaviour.
  version=$(xcrun --sdk "$sdk" --show-sdk-version)
  plutil -replace CFBundleSupportedPlatforms -json "[\"$platform\"]" "$app/Info.plist"
  plutil -replace DTPlatformName -string "$sdk" "$app/Info.plist"
  plutil -replace DTPlatformVersion -string "$version" "$app/Info.plist"
  plutil -replace DTSDKName -string "$sdk$version" "$app/Info.plist"
  plutil -replace DTSDKBuild -string "$(xcrun --sdk "$sdk" --show-sdk-build-version)" "$app/Info.plist"
  # UTC date and time as two numbers, so that every build is newer than the one before.
  now=$(date -u +%y%m%d.%H%M%S)
  plutil -replace CFBundleVersion -string "${now%.*}.$((10#${now#*.}))" "$app/Info.plist"
  printf 'APPL????' >"$app/PkgInfo"
}

# describe <app>: its bundle ID, version and build number.
describe() {
  echo "Bundle ID $(plutil -extract CFBundleIdentifier raw "$1/Info.plist")"
  echo "Version $(plutil -extract CFBundleShortVersionString raw "$1/Info.plist"), build $(plutil -extract CFBundleVersion raw "$1/Info.plist")"
}
