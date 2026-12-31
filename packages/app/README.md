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

"Dashboard", above the chat list, opens `#/dashboard`: Day, Week (the last 7 days), Month (the
last 30) and Scans, from the [dashboard API](../diet/README.md#dashboard-api). `app.js` calls
`Dashboard.show(container)` and `Dashboard.hide()` and knows nothing else about it.

- A number is printed exactly as the server sends it. Nothing here adds, rounds or converts.
- Day shows how the weight changed since the last earlier day with one: an arrow up or down, or a
  level mark, and the size without its sign, in one color for both directions. The day compared
  with shows on hover, tap or focus. Calories by nutrient always gives both the calories and their
  share. Food and exercise are listed in the order of their times, without the times.
- On a day with a target, the Daily target card takes the place of Calories by nutrient. A row's bar
  is drawn from the row's figures over its `scale`: the target in gray with a mark at its end, a
  hatched piece after it for the calories burned, and what was eaten over both in one color, the
  same under and over the target. Every figure is also in the row's text.
- Calories, protein and fat come first and larger, then carbs and fiber.
- Today is this device's date. Days, weights and scans are listed newest first; charts run from
  old to new. A day in Week or Month opens it in Day.
- A day without food or exercise is a blank row and counts in no average. Its weight and summary
  still show.
- The records are read when a view is opened, when the page is looked at again and on reload.
  Nothing is updated while it is only on screen. When a read fails, the page says so: the figures
  of the same view stay, marked as possibly out of date, and those of another view are cleared.
- Charts are SVG built with attributes, because of the page policy above. Each value in a chart
  is also in text below it.
