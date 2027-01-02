# Diet Tracker

Tell a chat what you ate, how you exercised, what you weigh or what a body scan showed. It
estimates calories, protein, fat, carbs and fiber, or the calories burned, and saves the
records. A dashboard shows the day, the week, the month and your scans.

It runs on your own desktop, uses the Claude Code or Codex sign-in you already have there, and
opens in a browser or in its iPhone app. It only tracks. You can tell it your
base burn, which is what your body burns in a day without exercise, and it shows your net calories.
Tell it a daily target for net calories, protein, fat, carbs or fiber too and see each day against
them, and how much you can still eat. It never suggests a target or base burn and gives no advice.

## Start

You need a Mac with [uv](https://docs.astral.sh/uv/getting-started/installation/) and a
signed-in Claude Code or Codex command-line tool. In a copy of this repository:

```bash
bin/setup-check     # says what is missing and how to get it
bin/diet serve      # then open http://127.0.0.1:8490/
```

[Set up Diet Tracker](docs/setup.md) has every step, including another folder or port, the
iPhone app and where your data is kept.

## More

- [Chat service](packages/agent/README.md), [records and calculations](packages/diet/README.md),
  [web app](packages/app/README.md), [iPhone app](packages/ios/README.md)
- [Developing Diet Tracker](docs/development/README.md)
