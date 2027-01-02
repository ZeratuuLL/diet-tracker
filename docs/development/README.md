# Developing Diet Tracker

Notes for changing this repository. [Set up Diet Tracker](../setup.md) covers installing and
running it. Read the [lessons](lessons-learned.md) before editing.

## Component guides

| Work | Read |
| --- | --- |
| Chat server, chat CLIs, conversations, HTTP interface | [Chat service](../../packages/agent/README.md) |
| Records, calculations, dashboard data, chat tools, assistant instructions | [Diet records](../../packages/diet/README.md) |
| Browser chat and dashboard | [Web app](../../packages/app/README.md) |
| iPhone app, its test app, builds and publishing | [iPhone app](../../packages/ios/README.md) |
| Installation, phone access, the setup check | [Set up Diet Tracker](../setup.md), `bin/setup-check` |

`packages/agent` is a chat service that knows nothing about food. `packages/diet` holds everything
that does, and reaches the service through its tool registry, its instructions and
`GET /v1/dashboard/…` and `/v1/preferences`.

## Constraints

1. **It only tracks.** A person may state daily targets for net calories, protein, fat, carbs and
   fiber, each at most, at least or exactly a number, and a day is shown against them. The net target
   is the only one saved for calories: the calories to eat on a day follow from it, the base burn and
   exercise, and calories to eat that a person states become a net target with the base burn they
   gave. Otherwise the app never derives a number from another. It never suggests one, checks them
   against each other or judges a day in words, except that it says whether a target was met. A color
   does say how good an amount is against its target, from red to green. That is intended.
   `calc.compare` in `packages/diet` alone decides both, from the value, the target and its rule; the
   server's `met` and `level` are their only source. The colors of the day's chart only tell what adds
   from what takes away, and net has one neutral color there whatever its sign. A person may also state
   their base burn, for the total burned and net of a day. It is never estimated from a weight, a scan
   or their basics. Net is
   written as an amount without a sign, "665 kcal deficit" or "179 kcal surplus", and exactly zero as
   "0 kcal"; the two words name its side and never say that it is good or bad. No other goals, no plans, recommendations or coaching, and no
   questions about a person's basics, in the app or in what the assistant is told. Food photos,
   barcode scanning, Apple Health and scan files are out of scope.
2. **Saved records are the history.** Every answer and figure comes from the store, never from a
   chat's earlier messages. Totals, averages, conversions and changes are computed once, in
   `packages/diet`; the clients and the model show them unchanged.
3. **Records are private.** Records, chats, tool inputs and answers stay in the records folder,
   outside every checkout, and out of Git, logs, pull requests and `.dev/`. Develop with made-up
   records in a folder of their own, and keep screenshots and read-outs of them there too.
4. **No keys, no accounts.** Chats use the CLI sign-in on the desktop. The server removes API keys
   from a CLI's environment, listens on `127.0.0.1` only and has no login, so its address is shared
   through private Tailscale Serve and never through Funnel.
5. **Anyone can run it.** Nothing in the repository names a person, a desktop, its paths, its
   Tailscale name or a GitHub account. Documentation writes `<owner>/<repo>`; publishing reads the
   repository from the checkout's `origin`, so real addresses appear only in the generated source
   list on the `test` branch.
6. **The repository root holds no agent instructions.** Chat CLIs start there, so `CLAUDE.md`,
   `AGENTS.md`, `.claude/`, `.codex/` and `.mcp.json` must not be added. Development instructions
   belong in this folder.
7. **One user on one desktop.** There is no login, user switching or separation of data, and no
   code that prepares for it. Several people on one desktop may come later. All state is
   therefore under the one folder `packages/paths.py` returns, so that a folder per person would
   need no change of format. Keep new state under it.

## Commands

From the repository root:

```bash
bin/setup-check [--home <folder>] [--port <port>]
DIET_TRACKER_HOME=<folder> bin/diet serve [--port <port>] [--allow-host <device>.<tailnet>.ts.net]
DIET_TRACKER_HOME=<folder> bin/diet records [--date YYYY-MM-DD]
DIET_TRACKER_HOME=<folder> bin/diet convert [--list | --types <file>]
DIET_TRACKER_HOME=<folder> bin/diet name "Test user"
uv run --frozen python -m unittest discover -s packages/agent/tests
uv run --frozen python -m unittest discover -s packages/diet/tests
packages/ios/test.sh
packages/ios/build.sh [version]
packages/ios/build-test.sh
packages/ios/build-sim.sh [--test]
packages/ios/publish-test.sh [--dry-run]
```

`bin/diet records` and `bin/diet convert --list` print private records: send their output, and keep the
types file made from the list, only in the records' own folder.
Component tests write made-up stores to `Diet Tracker Dev/unit` beside the default records folder,
or below `DIET_TRACKER_TEST_HOME`, and remove them.

Tests cover small components with known input and output. There is no simulated model, server or
site: check a change to the chat by sending real messages on both CLIs, and a change to a screen
by looking at it, also at phone width.

## Names, ports and storage

| Item | Value | Set in |
| --- | --- | --- |
| Records folder | `~/Library/Application Support/Diet Tracker`; elsewhere `$XDG_DATA_HOME/diet-tracker` or `~/.local/share/diet-tracker` | `packages/paths.py`, `bin/setup-check` |
| Folder settings | `DIET_TRACKER_HOME`, `DIET_TRACKER_TEST_HOME` (tests) | `packages/paths.py`, `packages/testing.py` |
| Server port | 8490, or `--port` | `packages/agent/server.py`, `bin/setup-check` |
| Tailscale HTTPS port | none; each person picks an unused one | |
| iPhone apps | `app.diettracker.ios`, `app.diettracker.ios.test` | `packages/ios` |
| Release tags | `ios-v<version>`; test builds `ios-test-<build>` | `packages/ios` |

A development server needs its own port and folder. It must not share either with the server a
person really uses.

## What works only on macOS

- Running a chat turn: `packages/agent/procs.py` identifies a child process through a macOS call.
  Elsewhere the server starts, but a turn cannot. This is what another system needs first.
- The default records folder, which already has a value for other systems.
- The iPhone builds, and the optional service in the setup guide.

Keep other code free of macOS-only choices.

## Phone channels

The released app is a GitHub release `ios-v<version>` holding an `.ipa`. The test app is a
pre-release per build and an entry in `packages/ios/test-source.json` on the `test` branch. That
branch holds the code of the first published test build plus one commit per build that changes only
this file; it is never merged. [The iPhone guide](../../packages/ios/README.md) has the commands.

Facts about [Sidelight](https://github.com/second-light/Sidelight), checked in the source and
documentation of version 1.5.0, that this shape depends on:

- It reads GitHub release pages and source lists without signing in and has no setting for a
  token. A private repository therefore gives "There's no GitHub page there, or it's private".
- From a GitHub page it takes the newest release and leaves pre-releases out unless **Use test
  versions** is on. A page with only pre-releases has it switched on. Until the first `ios-v` release
  exists, the repository's page therefore offers the test app.
- A source list can be at any `https` address.
- It installs a version only when it is newer than the one on the phone.

Apple's limits for a free account, 3 sideloaded apps on a phone and 7 days per signature, are not
Sidelight's; it renews signatures but cannot raise the number.

## Left to a person

An agent prepares these and reports the steps, but does not take them unasked: merging, publishing an
`ios-v` release, changing the repository's visibility, installing the permanent service, adding an
app in Sidelight, and the trial on a real phone.

## Origin

The chat service, web chat and iPhone chat were copied from a personal-assistant app at commit
`a02173112cdd568e326c5eb6c1fd4f5b7ebf5a8c` and reduced to what this app uses. They are maintained
here; nothing reads the other project, and the two change independently.

## Where information belongs

| Information | Owner |
| --- | --- |
| Introduction and shortest start | Root `README.md` |
| Installing, running, phone access, a person's data | `docs/setup.md` |
| Constraints, names, commands and this table | This document |
| A component's interface, format and behavior | Its `README.md`, and module text beside the code |
| What the assistant is told | `packages/diet/assistant.md` |
| Lessons | `docs/development/lessons-learned.md` |
