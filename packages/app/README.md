# Web app

The browser side of Diet Tracker: chat history, model and effort selection, streaming
replies and the dashboard. `web/` is one flat folder of static files without a build step,
which the [chat service](../agent/README.md) serves; `__init__.py` says where it is
(`WEB_DIR`). Start the server with `bin/diet serve` and open <http://127.0.0.1:8490/>.

| File | Owns |
| --- | --- |
| `index.html`, `app.css` | The page, its colors in light and dark, and the controls |
| `app.js` | The chat, and which part of the page an address shows |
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

## Dashboard

The page opens on the dashboard, in Day on today: the bare address and any it does not know become
`#/dashboard`. On a narrow window the chat list is a page of its own, `#/chats`, and the dashboard
has a New chat of its own in its header; `#/new` is a new chat and `#/c/{id}` a saved one.

"Dashboard", above the chat list, leads back to it: Day, Week (Monday to Sunday or the
last 7 days), Month (the last 30) and Scans, from the [dashboard API](../diet/README.md#dashboard-api).
`app.js` calls `Dashboard.show(container, saveUnit, name)` and `Dashboard.hide()` and knows nothing
else about it. `name` is the line under "Dashboard" that takes the `profile_name` of each answer; it
takes no room without one.

- "kg | lb" stands beside the title of the Weight card in Day and Month, beside Weight in Week's
  summary, and beside the title of Scans. All of them have it, also without a record at all. It and
  the chat change the one unit of [`/v1/preferences`](../diet/README.md#preferences), which the
  server keeps and already sends every weight in: the page converts nothing and keeps no unit in the
  browser. The unit marked is the `weight_unit` of the answer whose figures are on screen, never one
  read apart from them.
- A press takes no further one until the unit is saved and the view read again, whatever became of
  the save; the mark comes with the figures. When the server refuses, its sentence stands under the
  switch until the next choice or another view. When the save or the reading after it gets no
  answer, the page says that the unit is not confirmed, until figures in it come. It repeats neither
  the save nor the reading.
- A number is printed exactly as the server sends it. Nothing here adds, rounds or converts.
- Day shows how the weight changed since the last earlier day with one: an arrow up or down to the
  right, or a level one (`direction`, also for Week), and the size without its sign, in one color
  for both directions. The day compared with shows on hover, tap or focus. The weight and its change
  stay in one row, whose type follows the width of the card: the longest, "181.7 lb" with "12.3 lb",
  has to fit at 320 px. Only enlarged text may wrap it. Food and exercise are listed in the order of
  their times, without the times.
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
  anything else, and in gray what is left of the budget. The card is a "Calorie budget" when its
  `rule` is `le` and else a "Calorie target". Without a budget, or past it, the whole ring is what
  was eaten. Its middle says what was eaten. Beside or under it stand the percentage "of" the budget
  and what is left or over. When exercise added to the budget, hovering, focusing or tapping the
  budget shows its two parts, `target` and `extra`, over the line above, or lower where the top of
  the page would cut that off. Hovering over a part of the ring or picking it, there or in the
  legend, shows that part's own calories and share instead. The arcs are drawn from `kcal`; a very
  small one takes room from the others so that it can be seen.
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
- Net is always `energy.net`, in the table of Month too. The `kcal_net` that the API still
  has is an older figure without the base burn: do not show it.
- A nutrient has one color wherever a color means that nutrient (`--protein`, `--fat`, `--carbs`,
  `--other`, `--left`). They are told apart with color blindness too, so check a changed one
  against the others. The iPhone app uses the same values.
- The color of a bar, and of the dot beside the calories' percentage, comes from the
  server's `level`: `levelColor` goes from 0 for red over orange and yellow to 1 for green, mixing the
  `--level-…` colors between those in OKLCH. Without a `level` the color is gray. Never work out a
  color from a percentage here. In Day the percentage always stands beside it. In Week a day's net
  stands above its bar, and a nutrient's amount and percentage show on hover, tap or focus; every bar
  there has its figures in the text for assistive technology.
- The bar with the views and the dates is arranged by the width of the dashboard, not of the window,
  because the chat list takes some of it (`@container dash`, in em for enlarged text). In Day and
  Week the name of the day or week stands over its date, between the arrows; "Today" under another
  one leads back.
- In Month, calories, protein and fat come first and larger, then carbs and fiber.
- Today is this device's date. Days, weights and scans are listed newest first; charts run from
  old to new. A day in Week or Month opens it in Day.
- Coming back from a chat or the chat list, the dashboard shows today in the view that was chosen.
  Until then it stays on the day the person went to.
- In Month, a day without food or exercise is a blank row and counts in no average. Its weight and summary
  still show.
- The records are read when a view is opened, when the page is looked at again and on reload.
  Nothing is updated while it is only on screen. When a read fails, the page says so: the figures
  of the same view stay, marked as possibly out of date, and those of another view are cleared. When
  the records themselves cannot be read (`records_invalid`, `records_unconverted`), all are cleared.
- Because of the page policy above, the charts of Day, Month and Scans are SVG built with attributes.
  Those of Week are HTML elements with CSS, whose heights and colors the script sets on each element's
  `style`, which the policy allows.

### Week

Week draws one answer of `/range`. The page places bars, points and ticks by the server's numbers and
works out nothing else: what is met, the `level` of a color, the ends of a scale and every sentence
come with the answer.

- `WEEKS` has the two ways to choose the days, and the device remembers the choice
  (`diet-tracker.week-range`). The name, the dates and the weeks beside it come with the answer. An
  arrow pressed before the answer waits for it. Pressing a way to choose, also the one shown, leads to
  its days with today. A day opened from Week leads back to the same days.
- The summary has the net, and the first and the last weight with one arrow between them, by `way`, and
  then the size of the change without an arrow. What they count (`detail`) shows on hover, tap or focus.
  Without a net its `detail` stands in its place.
- All charts have their days in the same places (`weekChart`), as many as the answer has (`--days`).
  The room for the scale (`--gutter`) is the same in every card, so change it for all.
- The Calories card has two views in one place, so that nothing below moves: Net, at first, and
  Breakdown. The device remembers which (`diet-tracker.week-calories`). When no day has a base burn
  (`net.days` is null), only Breakdown is there, with the `notice`.
- Net (`netChart`) has a real zero line, and `up` is the sign that is drawn upward. The goal is a line at
  each day's own `goal`, with a step where it changed. Its label stands beside the line, or beyond it
  where the line is nearer to zero than 16% of the height. A bar that is `cut` ends jagged at the edge.
- Breakdown has two bars a day from zero: what was burned, base burn and then each exercise, and what
  was eaten, by type. A part has its icon only where it is high enough. Today is lighter here, and only
  here.
- A nutrient (`tracker`) is Day's bar stood upright: a gray track up to the day's `goal`, filled by the
  amount, which goes on over it with a line across at the goal. An amount of 0 is a thin mark on the
  track. A day without a goal has a gray bar and no track.
- A day without a food record has no bar and no track, so that it is not taken for zero. It says "no
  record", on two lines, or upright where a column is too narrow for that.
- A finger that moves sideways on a chart selects the day under it, without a hold, and the last one
  stays selected (`sliding`); a tap selects too. Up and down it scrolls the page, also from a chart
  (`touch-action`). Days to come are passed over. In Breakdown a slide, or a press beside the parts,
  tells of the whole day (`line`), and a tap on a part of that part.
- What a day says stands in the line above the chart, over its day, so that it covers nothing of the
  chart, or under the chart when that line is scrolled out of view. Nothing that is laid over a chart
  may take the pointer: check with a real pointer, because a scripted click reaches a covered bar too.
