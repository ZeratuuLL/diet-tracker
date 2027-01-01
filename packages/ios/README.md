# Diet Tracker iPhone app

A native SwiftUI client for the [Diet Tracker server](../agent/README.md): saved chats, streaming
replies with their tool calls and thinking, model and effort choices, and a dashboard of the saved
records. It uses the same HTTP interface and rules as the [browser app](../app/README.md). iOS 17.4
or later, iPhone and iPad.

## Build

```bash
packages/ios/build.sh [version]
```

It writes an unsigned `packages/ios/dist/DietTracker.ipa` (ignored by Git) and prints its version
and build number, which Settings in the app also shows. It needs Xcode's iOS SDK only. There is no
Xcode project: the script compiles `Sources/` directly, so a new source file needs no registration.
The app declares no entitlements, so a free Apple account can sign it. The tool that installs it
adds the signature.

`packages/ios/test.sh` checks event parsing, a live turn's state, decoding, addresses, model search,
Markdown, a draft, the icons and the dashboard's answers on the Mac. It does not run the app.

`packages/ios/build-sim.sh [--test]` builds the same sources for the iPhone Simulator, with debug
information, as `dist/sim/DietTracker.app` or, with `--test`, `dist/sim/DietTrackerTest.app`. Install
one with `xcrun simctl install <device> <app>`.

## Two apps

| | Released app | Test app |
| --- | --- | --- |
| Name | Diet Tracker | Diet Tracker Test |
| Bundle ID | `app.diettracker.ios` | `app.diettracker.ios.test` |
| Icon | green | purple, marked TEST |
| Built by | `build.sh` | `build-test.sh` |
| Published as | release `ios-v<version>` | pre-release `ios-test-<build>` |

They install beside each other, never replace each other, and keep separate settings, including the
server address. Use the test app to try a change on a phone before it is merged:

```bash
packages/ios/build-test.sh
```

It writes `dist/DietTrackerTest.ipa` and prints the commit it was built from. Give the test app a
server of its own, from the same checkout, with its own port and storage. Otherwise it reads and
changes your real chats and records:

```bash
DIET_TRACKER_HOME=/path/to/test-storage bin/diet serve --port <test port> --allow-host my-mac.example.ts.net
```

## Publish a test build for Sidelight

```bash
packages/ios/publish-test.sh --dry-run
packages/ios/publish-test.sh
```

Both need `jq`. The dry run builds the test app, prints the release command and the source list, and
publishes nothing. The real run also needs a clean checkout whose HEAD is the pushed head of a branch, and a
signed-in `gh`. It creates a pre-release in the repository of the checkout's `origin` remote, then
puts the build first in `packages/ios/test-source.json` on the `test` branch. That branch starts from
the first published commit, and afterwards only this file changes on it.

If the run stops after creating the pre-release, for example because the push failed, check what is
on GitHub: `gh release view ios-test-<build> --json assets,targetCommitish`, and whether the list on
the `test` branch has that build. If it does not, finish listing it: add the build first in
`versions`, with the size and SHA-256 of the release's file, and push that to `test`. If there is no
`test` branch yet, start it from the release's commit, with the whole list as the dry run prints it.
Running the script again does not finish that build; it makes and publishes another one.

Add this address in Sidelight as the source. Sidelight must be able to read it without signing in,
so the repository has to be public:

```text
https://raw.githubusercontent.com/<owner>/<repo>/test/packages/ios/test-source.json
```

## Publish a release

A version is chosen when it is released, not in the change that adds a feature. On `main`, build
with a version above the latest release and publish the file under the tag `ios-v<version>`, not as a
draft or pre-release:

```bash
packages/ios/build.sh <version>
gh release create ios-v<version> packages/ios/dist/DietTracker.ipa --title "Diet Tracker <version>" --notes "What changed"
```

Tag and version always go up together. The build number comes from the UTC date and time, so every
build is newer than the one before.

## Connect

Set up private access through Tailscale on the computer that runs the server, connect Tailscale on
the phone, then enter the `https://` address, with its port, on first launch. Settings (the gear above
the chat list) changes or rechecks it. The address stays on the device. iOS refuses plain `http://`
addresses here.

Settings also has the weight unit, kg or lb, which the server keeps for every device. A choice applies
at once. Until the server has said which unit is saved, none can be chosen. When the answer to a choice is
lost, the app marks neither and says so, and reads the unit again.

## Behavior to know

- A reply keeps running on the server when the phone locks, the app closes or the connection drops.
  It ends when it finishes, when someone taps Stop or when the server stops, which the app shows as
  `Interrupted`.
- An open chat joins its running reply again by itself: at once when the app returns to the
  foreground, otherwise every 2 seconds. The app never sends a message again by itself.
- The chat list refreshes every 5 seconds while the app is in front, and marks running chats,
  whichever device started them.
- Swipe a chat left and tap Delete. There is no confirmation: the server moves its files to its
  `trash` folder. The app cannot restore it. If the server refuses or does not confirm, the chat comes
  back with the reason.
- The backend is fixed per chat. Model and effort changes apply to the next message. Switching away
  from a model that is no longer offered asks first, because there is no way back.
- Each message carries the phone's time zone, so that "today" means the day where the phone is.
- A chat opens at its end and stays there while a reply grows, and while the keyboard or a longer draft
  takes room from it. After scrolling up it stays where it is; only sending a message goes to the end.
- A tool call shows where it happened in the reply. Neighbouring calls of one tool with the same
  outcome share a bubble with their number.
- Thinking that a model shares appears in small grey cards. The light bulb above a chat hides or
  shows them, for all chats. It is not part of the answer, and Copy reply leaves it out.

## Dashboard

The Dashboard tab shows the server's [dashboard API](../diet/README.md#dashboard-api): Day, Week
(Monday to Sunday), Month (the last 30 days) and Scans. It only reads; records are changed in a chat.

- Every figure is shown as the server sends it. The app does not add, round or convert.
- Day begins with the calories and the weight side by side; they stack only at the accessibility
  text sizes. The ring shows the server's `calories`. A tap on a slice or its name below puts its
  figures in the middle, a tap elsewhere takes them away. A very small slice is drawn wide enough to see.
- Below the ring stands how much of the budget is eaten, as "59% of 2199 kcal", and what is left or
  over. The budget includes the day's exercise. Only when there was some, dots below the figure mark
  it, and a tap shows the sum, such as "1800 + 399 exercise".
- Below the weight stands how it changed since the last earlier day with one; a tap shows that day. The
  line under it is the server's `weight_trend`: the weigh-ins of the 14 days up to the day shown, which is
  at its right end. It has the color of quiet text, because the app does not judge a weight.
- Daily targets shows "50% of 130 g" with a bar for each; VoiceOver also reads what is left or over.
- The color of a target's bar, and of the dot below the ring, says how the day stands: `Tone.status`
  goes from green to red for a `limit` and from red to green for a target to `reach`. Protein, fat and
  carbs have fixed colors that are none of these. The web page uses the same values; change both.
- "Eaten and burned" draws the server's `flow`: the base burn, each food and exercise in the order of the
  day, each from where the one before it ended, and a marker where the day ended, whose figure also stands
  at the top. There is no Net without food or without a base burn. A day that does not fit scrolls sideways,
  and half a column that fades at the edge says so. Under each column stand the icon and the name of its
  type. A tap on a column brings it into view and shows the step's `detail` in a box under those, which
  covers nothing of the chart, until the chart scrolls or changes its size or anything else is tapped. The
  box always has the whole text. When it opens out of sight, the page scrolls to it once. Nothing opens for an
  empty `detail`. `FlowLayout` and `Color.flow` hold its sizes and colors. The web page has the same; change both.
- Below the chart a row with the number of records unfolds them, with what was eaten of the nutrients
  that have no target. The app remembers on the phone whether it is open.
- Week opens on the current one, or on the week from which a day was opened. The arrows go a week back or
  forward, up to the current one. An older week without a name has its dates and a button back to this week.
- Its cards of days share one grid, a margin for the scale and seven equal columns (`Columns`), so a weekday stands
  at the same place in all. What a tap says stands beside the card's title in place of its figure, above the day it
  belongs to, and covers no bar. Where the longest has no room there, the figure is under the title from the start,
  so that a tap moves nothing. When the title is out of sight, the page scrolls to it.
- Weight is a line of its own color in Week too: no judgement. Days without a weigh-in have no point, and the line
  connects those beside them.
- Calories has two bars a day on the scale of `high`: burned, and eaten by type. A tap takes the nearest part, because
  a small one is lower than a finger. A tap on a weekday opens it in Day, one on the mark below says how much was eaten
  of the budget. An icon is left out where its part is too low or the goal's line runs through it.
- One switch sets the nutrients to amounts or percentages of the goal, and the app remembers it on the phone. In a week
  without any goal it stays on amounts, and pressing the percentages shows the server's reason until the next tap or
  scroll, under the switch, or above it where the page ends too soon. A day without a goal has a gray bar, or a dash in place of a percentage.
- The web page has the same measures and colors for all of Week; change both.
- Net has its sign, here and in Week and Month. The app does not read the server's `kcal_net`, which is
  only for older builds and means something else.
- Food and exercise are listed in the order of their times, without the times.
- Food and Exercise are two panels with the number of items and the signed total. Every item has its type's
  `title` and icon, the server's `detail` as its name, and its calories; an item without `detail` has the title
  as its name. Under a food are its nutrients, in columns that line up down the list. No item takes a tap.
  VoiceOver reads the same. The app has no list of types: `title`, `icon` and `detail` come from the server.
  `Color.ground` and the three after it hold the colors. The web page has the same; change both.
- The icons are the web page's `packages/app/web/icons.svg`: `bundle.sh` copies it with its licenses into
  the app, and `Drawing` reads it. A name that the file does not have shows no icon. `test.sh` checks that
  every drawing can be read and that every type of `packages/diet/types.json` has one.
- It is read again on opening a view, on coming back to the tab or the app, and on pulling down.
  There is no live update. If a read fails, the earlier figures stay below the reason. They go when the
  server refuses the records themselves (`records_invalid`, `records_unconverted`).
- "Today" is the day on the phone. Day goes back from there, not forward. On coming back from the chats
  it shows today again; the app returning to the front leaves the day as it was.
- A scan's missing measures are left out, and a chart has no point for them.

## Layout

- `Sources/API.swift`: requests, event stream parsing and error wording
- `Sources/Dashboard.swift`: the dashboard's answers and how figures are written
- `Sources/DashboardModel.swift`, `Sources/DashboardView.swift`: its reads and its four views
- `Sources/Week.swift`, `Sources/WeekView.swift`: the answer for a week and its view
- `Sources/Draft.swift`: the unsent text in a message box
- `Sources/Drawing.swift`: the icons of the types, read from the web page's file
- `Sources/LiveTurn.swift`: a turn shown live, across the streams that carry it
- `Sources/Markdown.swift`: a reply as blocks, from Foundation's Markdown parser
- `Sources/Model.swift`: app and chat state, sending, joining and reading back
- the other sources: screens, starting at `RootView.swift` and `Tabs.swift`
- `Info.plist`, `Assets.xcassets`: bundle settings and icon
- `bundle.sh`: the build steps that `build.sh` and `build-sim.sh` share
- `test-copy.sh`: the test app's identity, for `build-test.sh` and `build-sim.sh --test`
- `icons.swift`: draws both icons (`xcrun swift icons.swift`, then commit the results)
