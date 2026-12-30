# Web app

The browser side of Diet Tracker: chat history, model and effort selection and streaming
replies. `web/` is one flat folder of static files without a build step, which the
[chat service](../agent/README.md) serves; `__init__.py` says where it is (`WEB_DIR`).
Start the server with `bin/diet serve` and open <http://127.0.0.1:8490/>.

`commonmark.min.js` is a vendored Markdown parser with its license beside it.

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
