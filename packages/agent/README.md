# Chat service

The local server behind Diet Tracker's chat. It starts the installed Claude Code or
Codex command-line tool for each message, saves the conversation, streams the reply and
serves the [web app](../app/README.md). It has no API keys and no accounts: each CLI uses
the login it already has on this desktop.

What the assistant can do and is told belongs to `packages/diet`: `tools.py` is the tool
registry, `tool_server.py` offers it to a CLI and `assistant.md` is the instructions.

## Run

From the repository root:

```bash
bin/diet serve                        # http://127.0.0.1:8490/
bin/diet serve --port <port>          # another port
DIET_TRACKER_HOME=<absolute folder> bin/diet serve   # another storage folder
```

The server listens on `127.0.0.1` only. `--allow-host <name>` also answers requests
addressed to that host name, which is how a private proxy on the same desktop, such as
Tailscale Serve, reaches it. One storage folder has one server at a time. Stop it with
Ctrl-C: a running reply is then saved as interrupted.

Tests: `uv run --frozen python -m unittest discover -s packages/agent/tests`

## Modules

| Module | Owns |
| --- | --- |
| `cli.py` | `bin/diet serve`, which ends with a message when the records cannot be read, `bin/diet records`, `bin/diet convert` and `bin/diet name` |
| `server.py` | HTTP routes, event streams, host and origin checks, web files, start and stop. Its module text is the API reference. |
| `runner.py` | One turn at a time per conversation: launch, events, Stop, outcome, restart recovery |
| `store.py` | Conversations: `meta.json` and the append-only `turns.jsonl`; its module text is the format |
| `runtimes/` | How each CLI is started and what its output means; `base.py` is the contract |
| `assistant_mode.py` | What a CLI may use and is told: tools, instructions, clock, per-turn environment |
| `model_catalog.py` | The models and efforts each CLI offers, and the oldest version offered |
| `procs.py` | Child processes, their identity and ending their group; the API keys removed from their environment |

## What a CLI gets for a turn

- The instructions in `packages/diet/assistant.md`, then the time in UTC and on the device
  the message came from.
- One tool server, `diet` (`bin/diet-tools`), with every tool allowed by exact name. Its
  own shell, file and web tools are off, and the person's CLI configuration is not loaded.
- `DIET_TRACKER_TURN` (`<conversation id>:<turn>`), `DIET_TRACKER_TIMEZONE` when the
  sending device named a known zone, and `DIET_TRACKER_HOME` when the server was started
  with one. These reach the tool server, which works on the records of that folder.
- The environment without `OPENAI_API_KEY` and `ANTHROPIC_API_KEY`, so the CLI's own login
  is used.

CLIs start in the checkout. Keep `CLAUDE.md`, `AGENTS.md`, `.claude/`, `.codex/` and
`.mcp.json` out of the repository root, so that a chat finds no instructions there.

## Tool calls

Both parsers give a call when it starts and its result when it ends. Only an answer in the
tool server's own form (`status` of `ok`, `error` or `rejected`) decides whether the call
shows as succeeded or failed; anything else a CLI prints leaves it as "result unknown".
A call without a result when its turn ends is saved as unknown too, never as a success.

## Storage

Under the storage folder (`packages/paths.py`): `conversations/<id>/`, `trash/` for deleted
chats, `turns/` for per-turn launch files, and `server.lock`. Folders are 0700 and files
0600. Each CLI also keeps its own session of a chat, in its own place.

Process identity uses a macOS call, so the server can only start a turn on macOS.
