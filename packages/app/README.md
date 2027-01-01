# Web app

The browser side of Diet Tracker: chat history, model and effort selection, streaming
replies and the dashboard. `web/` is one flat folder of static files without a build step,
which the [chat service](../agent/README.md) serves; `__init__.py` says where it is
(`WEB_DIR`). Start the server with `bin/diet serve` and open <http://127.0.0.1:8490/>.

| File | Owns |
| --- | --- |
| `index.html`, `app.css` | The page, its colors in light and dark, and the controls |
| `app.js` | The chat, Settings, and which part of the page an address shows |
| `dashboard.js`, `dashboard.css` | Everything inside the dashboard |
| `icon.svg` | The browser tab's icon, drawn after the iPhone app's |
| `icons.svg` | The drawing of each type of food and exercise and of the base burn, with the licenses in `icons.LICENSE` |
| `commonmark.min.js` | A vendored Markdown parser, with its license beside it |

## Rules the page keeps

- All text from the server is written as text nodes. A reply's Markdown is parsed to a tree
  and built from known elements only, so HTML in a reply shows as the text it is.
- The server's page policy allows only the page's own scripts and styles: no inline script,
  no inline style and nothing loaded from elsewhere.
- A message is sent at most once. Nothing retries a turn request.
- A model is always one the server lists. The page shows the name the server sends for it.

## Running replies

The server runs a reply whether or not a page is connected. Opening or reloading a chat
whose reply is running shows the text so far and then the rest, whichever device started
it. After a lost connection the page shows "Reconnecting" and reads the chat again every
2 seconds until it knows the outcome. Stop ends the reply shown and no later one. The chat
list is read every 5 seconds while it, or an idle chat, is on screen.

## What a reply shows

- A line where each tool was called: "Calling tool Log food…", then "Tool Log food
  succeeded", "failed", "stopped" or "interrupted, result unknown". Neighbouring calls of
  one tool with the same outcome share a line with their count. They show no arguments.
- The model's thinking, when the CLI sends any, as a quieter card that opens and closes.
  "Hide thinking" hides all of it in this browser. It is left out of what is copied.
- A failed, stopped or interrupted reply as a notice that can be dismissed.

## Deleting a chat

Delete, at the top of an open chat, asks first and then moves the chat's files to the
server's `trash` folder. The page cannot restore a chat. The food and other records saved
from that chat stay.

## Settings

"Settings", at the foot of the chat list, opens a dialog with what holds for the whole app: now the
weight unit, kg or lb, from [`/v1/preferences`](../diet/README.md#preferences).

- The server keeps the unit and already sends every weight in it, so the page converts nothing and
  keeps no unit in the browser. It is read each time the dialog opens, since a chat or another
  device can change it.
- A choice is sent at once, one after the other, and the dashboard then reads its view again. When
  the server refuses it, the control goes back and the server's sentence stands below until the
  next choice or until the dialog opens again. Nothing is read while a choice is on its way.
- When no answer came, the choice may still have been saved. The page reads the unit until the
  server says what is set, and marks neither unit before that.

## Dashboard

"Dashboard", above the chat list, opens `#/dashboard`: Day, Week (Monday to Sunday), Month (the
last 30 days) and Scans, from the [dashboard API](../diet/README.md#dashboard-api). `app.js` calls
`Dashboard.show(container)`, `Dashboard.hide()` and, after a change in Settings, `Dashboard.refresh()`,
and knows nothing else about it.

- A number is printed exactly as the server sends it. Nothing here adds, rounds or converts.
- Day shows how the weight changed since the last earlier day with one: an arrow up or down, or a
  level mark, and the size without its sign, in one color for both directions. The day compared
  with shows on hover, tap or focus. Under it a small line has the weigh-ins of `weight_trend`, the
  fourteen days up to the day shown, placed by date. It has no axis, figures or hover, and what it
  shows is in its label. Food and exercise are listed in the order of their times,
  without the times.
- Opened, the lists are two panels, Food and Exercise, each with its own background, its count and
  its signed total of the day. Every item is its icon in a circle, the `title` small, the `detail`
  larger below it, and the calories at the right edge. An exercise without a `detail` has its `title`
  in that place. A food has its nutrients in four columns, in the same place in every item, so that
  they compare down the list; with enlarged text two by two. Nothing in the panels takes a press.
- The page has no list of types: `title`, `icon` and `detail` come from the server.
  What is read aloud is put together here from `title`, `detail` and the figure. `icon`
  is the id of a drawing in `icons.svg`, which the page reads once and the iPhone app copies. To
  swap a drawing, change it there; look at it at 18 px on a plain and on a sharp screen. All have
  the color of the text around them. An icon that the file does not have is left out.
- Beside the weight, a ring shows the `calories` of the day: what came from protein, fat, carbs and
  anything else, and in gray what is left of the budget. Without a budget, or past it, the whole
  ring is what was eaten. Its middle says what was eaten. Beside or under it stand the percentage
  "of" the budget and what is left or over. When exercise added to the budget, hovering, focusing
  or tapping the budget shows its two parts, `target` and `extra`, over the line above, or
  lower where the top of the page would cut that off. Hovering over a part of the ring or picking
  it, there or in the legend, shows that part's own calories and share instead. The arcs are drawn
  from `kcal`; a very small one takes room from the others so that it can be seen.
- Daily targets has one bar for each nutrient with a target, and the percentage "of" that target,
  which is never cut off. What is left or over is in the text for assistive technology. Nothing in
  the card can be pressed.
- "Eaten and burned" draws the day step by step from `flow`: Base burn, then every food and exercise
  in the order of the day, each from where the one before it ended. Order and levels are the
  server's, and no time is shown. Above it stands the net, when there is one.
- Net is no column. The last line leads to a short flat mark at the level where the day ended, with
  "Net" and its figure at the right of it: 24 by 4 px, or 16 by 4 px and without the figure in a
  chart under 600 px, where the figure in the title is near. Closer to the zero line than 0.8 of the
  text's size, the words stand on the net's side of that line.
- Pointing at a column, focusing or tapping it shows its `detail`, which says only what the chart
  does not. Without one the column is no button. The description stands under the types, over the
  button below, lets presses through and covers nothing of the chart. When that is below the
  window's edge, tapping or keyboard focus scrolls just far enough; pointing leaves the page as it
  is. A long name makes it grow downward. It closes when the chart is drawn for another width.
- Under a column stand the icon and the `title` of its type on one line, which is never cut. The
  least width and the size of this text are made for the longest title, now "Swimming": measure a
  longer one.
- The columns share the card's width while each has at least 64 px. Otherwise only the chart scrolls
  sideways, and a half column that fades into the card shows that there is more. A change of day
  starts at the left again; the same day read again stays where it was. The width grows with the
  size of the text.
- The chart's colors (`--gain`, `--loss`) are kept apart from those of the nutrients
  and the levels, and the iPhone app uses the same. On a white card, `--loss` is only 2.2 to 1,
  under the usual 3 to 1, on purpose: every warm color dark enough for 3 to 1 and still unlike the
  levels looked brown. Each bar has its signed figure and its type, so none depends on its color.
- Under the chart, one button opens the nutrients without a target, the food and the exercise. The
  device remembers that (`diet-tracker.day-lists` in local storage).
- Week shows one calendar week: how the net and the weight changed, the weigh-ins, the calories, a
  tracker for each nutrient and the types of food and exercise. The arrows go a week at a time, never
  past the current one. Nothing here adds or averages: bars, points and ticks are only placed from
  the server's numbers.
- All charts of Week have their seven days in the same places (`weekCard`): the room for the scale
  (`--gutter`) is the same in every card, so change it for all of them.
- In the Calories card the left bar of a day is what was burned, base burn and then each exercise,
  and the right one what was eaten, by type. A part has its icon only where it is high enough. The
  line across the eaten bar is the day's budget. The weekday under the bars opens that day, from
  which Week goes back to the same week; otherwise it opens on the current one. The mark below it, a
  check or how much was over, shows the budget's figures. The card comes from `calories` alone and
  does not follow the switch.
- What a point, bar, part or mark of Week says stands in the line above the chart, over its day, so
  that it covers nothing of the chart. With that line scrolled out of view it stands under the chart.
  Only in a window too low for either does it cover an end of the chart. Nothing that is laid over
  a chart may take the pointer: check with a real pointer, because a scripted click reaches a
  covered bar too.
- One switch shows all trackers as amounts or as percents of the goal, and the device remembers it
  (`diet-tracker.week-trackers`). In a week without any goal it stays on the amounts and says why,
  until the next press, key, scroll or detail, or for a few seconds; the remembered choice is kept.
  Bars have the colors of Daily targets, gray without a goal, and today's are lighter.
- Net is always `energy.net`, in the table of Month too. The `kcal_net` that the API still
  has is an older figure without the base burn: do not show it.
- A nutrient has one color wherever a color means that nutrient (`--protein`, `--fat`, `--carbs`,
  `--other`, `--left`). They are told apart with color blindness too, so check a changed one
  against the others. The iPhone app uses the same values.
- The color of a bar, and of the dot beside the calories' percentage, says how much is used:
  `levelColor` blends the `--level-…` colors in OKLCH between the points in `LEVELS`, by the row's
  `kind`. The percentage always stands beside it.
- In Month, calories, protein and fat come first and larger, then carbs and fiber.
- Today is this device's date. Days, weights and scans are listed newest first; charts run from
  old to new. A day in Month opens it in Day.
- Coming back from a chat or the chat list, the dashboard shows today in the view that was chosen.
  Until then it stays on the day the person went to.
- A day without food or exercise is a blank row and counts in no average. Its weight and summary
  still show.
- The records are read when a view is opened, when the page is looked at again and on reload.
  Nothing is updated while it is only on screen. The same answer again leaves the page as it is,
  with the description that is open. When a read fails, the page says so: the figures of the same
  view stay, marked as possibly out of date, and those of another view are cleared. When the records
  themselves cannot be read (`records_invalid`, `records_unconverted`), all are cleared.
- Charts are SVG built with attributes, because of the page policy above. Each value in a chart
  is also in text beside it, except the earlier weigh-ins of the small line in Day and the days of
  Week's charts, whose figures show on hover, tap or focus.
