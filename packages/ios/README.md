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

The app opens on the Dashboard tab, on today; only the first launch asks for the server first. The button at the top
right starts a new chat, as in the chat list.

The tab shows the server's [dashboard API](../diet/README.md#dashboard-api): Day, Week
(Monday to Sunday, or the past 7 days), Month (a calendar month, or the past month) and Scans. Apart from the weight unit and the mark that nothing was eaten it only reads; records are changed in a chat.

- Every figure is shown as the server sends it. The app does not add, round or convert. In totals and changes the unit is
  small and gray (`quiet`).
- The dates, their arrows and the choice of days of Week and Month stay in place while the page scrolls. Their text stops growing at the first accessibility
  size, because at the largest they would take too much of the screen. On an iPhone held sideways, where they would take
  that at any size, they scroll away with the page.
- The name of the profile, when it has one, stands small over the dates in every view.
- Day begins with the calories and the weight side by side; they stack only at the accessibility
  text sizes. The ring shows the server's `calories`. A tap on a slice or its name below puts its
  figures in the middle, a tap elsewhere takes them away. A very small slice is drawn wide enough to see.
- The card of the calories is called "Calorie budget" when the net target is an "at most", and else "Calorie target".
- Below the ring stands how much of the budget is eaten, as "59% of 2199 kcal", and what is left or
  over. The budget includes the day's exercise. Only when there was some, dots below the figure mark
  it, and a tap shows the sum, such as "1800 + 399 exercise".
- A day without food up to today has one press under the ring (`NothingEaten`): "I ate nothing" marks the day, "Undo" takes the mark
  off. A marked day has the 0 of what was eaten and "Nothing eaten". Without the mark the 0 is not shown, as nothing is known: "—"
  stands in its place in the ring and the shares, with "No food record". On a page with nothing but "No records" the press stands under that. It
  saves once, for the day it was drawn for, and is disabled until that day is read again; nothing else sends the mark. Below it stand the
  server's words when it refused, until the day is read again after that, or "Not confirmed. Try again." until the day comes as it was
  wanted or with food.
- A change has one arrow in every view (`Way`): 45 degrees up or down, or level.
- Beside the weight stands how it changed since the last earlier day with one; a tap shows the words in a bubble under them,
  such as "Down 0.5 kg since Dec 29". Up to the normal text size the two stay on one row, whose type gets smaller where
  it has no room. With larger text they take two lines rather than shrink.
- The switch "kg | lb" stands where weights are: in Day's Weight card, the summary of Week and Month, and Scans, also without
  any weight or any record. It is one setting, which the server keeps for every device; only this switch
  and a chat change it. What it marks is the `weight_unit` of the answer on screen, so never another unit than the
  figures have. Pressing it disables it, saves the unit and reads the view again, whatever became of the save. Below
  it stand the server's words when it refused, or "lb is not confirmed. Choose again." when no figures in lb came:
  until the next choice, another view or, for the first, the next figures after that, for the second, figures in lb. Each half takes a tap within 44 points.
- Daily targets shows "50% of 130 g" with a bar for each; VoiceOver also reads what is left or over.
- How a day stands against its budget or a target has one color rule: `Color.level` takes the server's `level`, from red
  at 0 over orange and yellow to green at 1, and is gray without one. It colors the target's bar, the dot below the
  ring and the bars of Week and Month. Protein, fat and carbs have fixed colors that are none of these. The web page uses the same values; change both.
- "Eaten and burned" draws the server's `flow`: the base burn, each food and exercise in the order of the
  day, each from where the one before it ended, and a marker where the day ended, whose figure also stands
  at the top. There is no Net before what was eaten is known, by food or the mark, or without a base burn. A step
  of 0 kcal, such as "Nothing eaten", is a thin mark. A day that does not fit scrolls sideways,
  and half a column that fades at the edge says so. Under each column stand the icon and the name of its
  type. A tap on a column brings it into view and shows the step's `detail` in a bubble above the chart, in the
  place of the card's title, until the chart scrolls or changes its size or anything else is tapped. So it covers
  nothing of the chart and nothing that can be tapped. The bubble always has the whole text. When it opens out of sight, the
  page scrolls to it once. Nothing opens for an empty `detail`. `FlowLayout` and `Color.flow` hold its sizes and
  colors. The web page has the same except for the place of the bubble, which there is below the chart; change both.
- Below the chart a row with the number of records unfolds them, with what was eaten of the nutrients
  that have no target. The app remembers on the phone whether it is open. With nothing to list there is no such row.
- A net is a size and the name of its side, "665 kcal deficit", here and in Week and Month. Those words come whole from the
  server, as `figure` and `detail`; the app only shows the number of a `figure` by itself where a side has no room (`number`).
  The steps of the chart keep their signs. The app does not read the server's `kcal_net`, which is only for older builds and means something else.
- Food and exercise are listed in the order of their times, without the times.
- Food and Exercise are two panels with the number of items and the signed total. Every item has its type's
  `title` and icon, the server's `detail` as its name, and its calories; an item without `detail` has the title
  as its name. Under a food are its nutrients, in columns that line up down the list. No item takes a tap.
  VoiceOver reads the same. The app has no list of types: `title`, `icon` and `detail` come from the server.
  `Color.ground` and the three after it hold the colors. The web page has the same; change both.
- The icons are the web page's `packages/app/web/icons.svg`: `bundle.sh` copies it with its licenses into
  the app, and `Drawing` reads it. A name that the file does not have shows no icon. `test.sh` checks that
  every drawing can be read and that every type of `packages/diet/types.json` has one.
- Under the dates of Week a small switch chooses its days, "Mon–Sun" or "Past 7 days", and under those of Month "Calendar month"
  or "Past month" (`WeekKind`); the cards are the same. The app remembers the two choices on the phone. The server says
  which days a range has: the app asks for the one that holds a day, and the arrows go to its
  `previous` and `next`. Presses before an answer wait for it. A tap on a choice shows its range with today, also on the one that
  is chosen. Between the arrows stand the server's `title` over the dates, or without one the dates over the way back. Only when it
  does not answer does the app work out the dates itself, and where the arrows go (`WeekKind.range`).
- Week and Month begin with the net calories and the weight from the first to the last. A tap on either says which days it is of.
- The cards of days share one grid, a margin for the scale and equal columns (`Columns`), so a day stands at the same
  place in all. A tap chooses the day under it, and so does a finger that slides sideways; up and down it scrolls the
  page, also from a chart (`DayChoice`). A day without a value says so; days after today cannot be chosen. For VoiceOver each
  chart is one adjustable element that goes a day at a time. What the day says stands above it, in place of the card's
  figure, and covers no bar. Where the longest has no room there, it has a line of its own from the start, so that a tap
  moves nothing. When the head of the card is out of sight, the page scrolls to it.
- A bar's color, its words and whether a day met its goal come from the server. The app has no rule for what is good.
- Calories has two views of the same height, and the app remembers which was chosen. Net has one bar a day from a real zero line,
  with the sign that the server names in `up` upward, and the goal as a line that steps where it changed. Beside the line stand
  "goal", its number and its side, or beyond it where the zero is too near. The server's `sides` stand directly above and below
  the zero, so each side is named once (`marks`, `sideMarks`). The drawing begins lower, or ends higher, where such words would
  reach into what is there (`inset`). A row of Month's Breakdown is too low for that:
  there the words move and the bars keep their height. All words of a scale have the size in which "surplus" has room in the
  margin, which grows with the text (`Columns.word`). At the accessibility text sizes the net of that view
  has two lines over it, as a chosen day's net and base burn need them there.
  A bar with `cut` ends jagged at the edge of the drawing. In Week each net stands directly beyond the end of its bar
  (`middle(of:)`), and the drawing leaves room for it. It has the card's background, so that a goal's line goes behind it, and
  moves beyond a line that would touch its near edge. At the accessibility text sizes it stands on its end, as "no record" does.
  Breakdown has the nets in a row over its bars, and Month has none. Breakdown has two
  bars a day: burned, and eaten by type. There a tap takes the nearest part of the bar under it, because a small one is lower
  than a finger, or where there is none the day. Without a base burn there is no net, and only Breakdown shows.
- A nutrient's bar stands on zero and fills a gray track up to the day's goal. Above the goal it goes on, with a line across it
  there. A day with nothing eaten of it has the track and a thin mark; one without a record has neither.
- For a range in which a goal changes the server sends `goals`: its `caption`, which says what held when, stands under the head of the
  card, and a thin upright line at the first day of each other goal. They are in Net and the nutrients, not in Breakdown.
- A marked day counts, with 0: a thin mark at zero in Breakdown, where Week writes "0 kcal", and in each nutrient's empty track.
- On a day without a bar stands "no record", "open" today, or a dash when only its base burn is missing.
- A tap on a weekday of Calories opens it in Day, and Week is still on the same range afterwards.
- Month is drawn by the same views with thinner columns, which have no room for words: no nets above the bars, nothing on a day
  without a bar, and a name only under the days with a `label` from the server. What the chosen day says stands in the card's
  head with its date, which opens the day, also for VoiceOver (`DayFigures`): the server's `detail`,
  "no record" too, and in Calories also what
  was eaten, by type. The head is always as high as its longest day needs.
- Breakdown in Month has three low rows on the same days, the server's `rows`: eaten, exercise and net, each on its own scale
  under its name and the month's figure; the net has the direction, colors and ends of Net, which are the finished days'. Today can lie
  beyond them: cut, on the side of its sign, and 4 points long where the scale ends at zero. They are one chart: a tap
  chooses the day in all three, and its own figures take the place of the month's. Each name stands on its own row, with air to
  the one above it, and Net is as high.
- The choice of Net or Breakdown is one for Week and Month.
- The web page has the same measures and colors for Week and Month; change both.
- Each view, day and range opens at its top, and a press on Dashboard while it is open goes there too (`pressesForTop`).
  It is read again on opening a view, on coming back to the tab or the app, and on pulling down. There is no live
  update. If a read fails, the earlier figures stay below the reason. They go when the server refuses the records
  themselves (`records_invalid`, `records_unconverted`).
- Today is the day on the phone. Day goes back and forward from there; "Today" below the date of another day or week goes
  back to it. On coming back from the chats both show today again; the app returning to the front leaves the day as it was.
- A scan's missing measures are left out, and a chart has no point for them.

## Layout

- `Sources/API.swift`: requests, event stream parsing and error wording
- `Sources/Dashboard.swift`: the dashboard's answers and how figures are written
- `Sources/DashboardModel.swift`, `Sources/DashboardView.swift`: its reads and its four views
- `Sources/Week.swift`, `Sources/WeekView.swift`: the answer for a week or a month and its view
- `Sources/UnitSwitch.swift`: the switch of the weight unit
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
