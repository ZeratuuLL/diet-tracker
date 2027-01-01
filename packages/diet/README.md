# Diet records

The saved records, every figure computed from them, the assistant's tools and instructions,
and the dashboard API. The [chat service](../agent/README.md) hosts the API and starts the
tools; the [web](../app/README.md) and [iPhone](../ios/README.md) dashboards show what the
API returns.

| Module | Owns |
| --- | --- |
| `store.py` | The records file: what may be saved, change, delete, the budget and targets, the base burn, and the two steps of a day summary |
| `calc.py` | All arithmetic: sums, what a day's calories are made of, a day against its budget and targets, its energy and net, averages, unit conversion, changes, rounding |
| `views.py` | The answers for a day, a period and the scans, from the records and `calc.py` |
| `dates.py` | Which calendar day "today" and "days ago" are on the person's device |
| `http.py` | The dashboard's requests |
| `records_cli.py` | `bin/diet records` |
| `tools.py` | The only registry of tools: their names, labels, descriptions, inputs and what each does |
| `tool_server.py` | Offers the registry to a chat CLI (`bin/diet-tools`) |
| `assistant.md` | The assistant's instructions, given to the CLI as written on every turn |

Tests: `uv run --frozen python -m unittest discover -s packages/diet/tests`

## Records

One file, `<storage folder>/diet/records.json`, holds everything. It is the only history:
no chat is read to answer a question about earlier days. Every write takes `records.lock`
and replaces the file whole, so a reader needs no lock.

```
{"version": 1,
 "next": {"food": 1, "exercise": 1, "weight": 1, "scan": 1},   the next ID number of each kind
 "food": [], "exercise": [], "weight": [], "scan": [],         records, in the order created
 "day_summary": [],
 "targets": {"kcal": [], "protein_g": [], "fat_g": [],         calorie budget and targets, each by date
             "carbs_g": [], "fiber_g": []},
 "resting": [],                                                base burn, by date
 "closes": {}}                                                 recaps shown, summary not yet saved
```

| Kind | ID | Own fields |
| --- | --- | --- |
| `food` | `f1` | `date`, `time`, `name`, `kcal`, `protein_g`, `fat_g`, `carbs_g`, `fiber_g`, `estimated` |
| `exercise` | `e1` | `date`, `time`, `name`, `type`, `minutes`, `distance`, `distance_unit`, `kcal` (burned), `estimated` |
| `weight` | `w1` | `date`, `time`, `value`, `unit` |
| `scan` | `s1` | `date`, `method`, `unit`, `total_mass`, `body_fat_pct`, `fat_mass`, `lean_mass`, `bone_mineral_content`, `visceral_fat`, `note` |

- Every record also has `id`, `kind`, `created_at` and `updated_at` (UTC). An ID is never
  used again, and a change keeps it. Delete removes the record.
- `date` is `YYYY-MM-DD`, the day on the person's device. `time` is `HH:MM` or null when
  unknown. Within a day, records are ordered by time, null last, then by creation.
- `kcal` is saved whole and grams with one decimal. Weights, scan masses and the
  body-fat percentage keep up to two decimals, in the unit stated, `kg` or `lb`.
- `estimated` is false only when every number came from the person.
- An exercise's `type` is one of `EXERCISE_TYPES` in `store.py`, the only list of them, and required
  for a new one. Another type is a line there and an icon in each client; a client shows a type it
  does not know like `other`.
- `minutes` is saved whole and `distance` with up to two decimals in `distance_unit`, `km` or `mi`;
  anything finer is rounded. Both are what the person stated, never converted or worked out, else
  null. Distance and unit are only set together, and clearing the distance clears both. An amount in
  another form, such as 400 m or 3 sets, stays in `name`.
- An exercise saved before these four fields existed keeps its form in the file until it is changed.
  A day's answer, in the dashboard and in chat, gives them as null; `delete_record` and
  `bin/diet records` give the record as saved.
- A scan has at least one measure. What was not given is null, and `unit` is null when the
  scan has no mass. A figure that is not one of the measures goes in `note`.
- A day summary is `{date, text, totals, confirmed_at}`, one per date. Its totals are those
  at the time of confirming and do not follow later corrections.

### Budget and targets

A person may set a daily budget for calories and a daily target for protein, fat, carbs and
fiber. Each is optional and their own number. Each has its own entries in `targets`. An entry says
what it is from its date until the next entry of the same name, and null means none:

```json
"targets": {"kcal": [{"date": "2026-03-01", "value": 2000}, {"date": "2026-03-10", "value": 1800}],
            "protein_g": [{"date": "2026-03-10", "value": 120}],
            "fat_g": [{"date": "2026-03-10", "value": 60}, {"date": "2026-03-20", "value": null}],
            "carbs_g": [], "fiber_g": [{"date": "2026-03-01", "value": 30}]}
```

- What holds on a day is the last entry of that name dated on or before it. Before the first
  one there is none.
- `set_targets(date, changes)` takes any date, also one before every other entry. It writes one
  entry for each name in `changes`, replacing one of the same date, and touches no other name and
  no later entry. A value equal to the one before is kept too, because it ends an entry that is set
  between the two afterwards.
- `delete_targets(date, names)` takes out the entries of that date, so that the one before each
  holds on. When one of the names has none there, nothing is deleted. That differs from null, which
  ends a budget or target from that day.
- Each number is more than 0 and at most 100000, `kcal` whole and grams with one decimal. These
  limits say what can be stored, not what is sensible: nothing questions a number.
- A file saved before they existed has no `targets` key and is read as having none. Later files had
  one list of entries that stated all five, with the unchanged ones copied. `targets(document)` reads
  both: in such a list a value equal to the one before, or a null before any value, is treated as
  copied, because the file does not say whether the person set it that day. The first
  change of a budget or target saves the form above.

### Base burn

What the person's body burns in a day without exercise, as they stated it. People read "base burn"
everywhere; the older names `resting`, `resting_since` and `set_resting_burn` stay. Each entry in
`resting` says how many calories per day it is from its date until the next entry, and null means
none:

```json
"resting": [{"date": "2026-03-01", "kcal": 1740}, {"date": "2026-03-10", "kcal": 1730}]
```

- A day's base burn is that of the last entry dated on or before it. Before the first entry
  there is none.
- `set_resting(date, kcal)` takes any date, also one before every other entry, and replaces an
  entry of the same date. Later entries stay as they are.
- `delete_resting(date)` takes out an entry that was a mistake, so that the one before it holds on.
  That differs from null, which ends the base burn from that day.
- Nothing computed from it is saved, so a backdated change shows in every past day it covers.
- `kcal` is whole, more than 0 and at most 100000. It comes from the person only: nothing derives it
  from a weight, a scan or a target.
- A file without the key is read as having none.

### Closing a day

`open_close(date, turn)` notes that a chat turn shows the day's recap. `save_summary(date,
text, turn)` then saves only from a later turn of the same chat, and only while the day's
food, exercise and weight records, budget, targets and base burn are the ones recapped. Otherwise
it raises `CloseRefused` with `no_recap`, `same_turn`, `other_chat` or `records_changed`. So a
summary is never saved in the turn that showed the recap, nor with figures the person has not seen.

The store cannot know whether the person said that the day is over, or agreed to the recap.
Judging that is the assistant's part, and `assistant.md` says how: it closes a day only when
told that the day is finished, and recaps again after every correction.

A later change of the records or the base burn does not alter a saved summary. Only closing the
day again, with a new recap and confirmation, replaces it. Neither its text nor its totals hold the
base burn, the total burned or net, so a backdated change to the base burn cannot make them
wrong; the day's own `energy` beside it follows the change.

## Calculation

Clients and the assistant show the figures as they are: they do not add, round or convert.
The arithmetic is decimal and rounds halves up. Whole numbers are written without a decimal
point.

- **Net** is calories eaten minus the total burned, which is the day's base burn and its
  exercise. The whole day's base burn counts, also today. A day without a food record or without a
  base burn has no net. A period's average covers only the days that have one. A half rounds away
  from zero. The base burn does not add to the calorie budget.
- `kcal_burned` in totals, sums and averages, and `extra` of the calorie budget, are **exercise
  alone**. Only `energy.burned` is the total.
- `kcal_net` and `estimated.net` in the HTTP answers leave the base burn out. They are there only
  for iPhone builds from before `energy`; the tools and `bin/diet records` leave them out, also from
  saved summaries, where `kcal_net` is still stored.
- **Split** is each nutrient's share of 4 × protein + 9 × fat + 4 × carbs, in whole percent,
  so the three may add up to 99 or 101. It also gives each nutrient's part of the calories
  eaten, in the same proportion and in whole calories that add up exactly: each part is
  rounded down and the missing calories go to those that lost most. Fiber is not part of it.
- **Calories**: `calories` divides the calorie budget into what came from protein, fat and carbs and
  what is left. Without a budget, or past it, it divides the calories eaten. When 4, 9 and 4 kcal
  per gram explain at least 95% of the calories eaten, or more than all of them, the three share
  them in proportion. When they explain less, as with alcohol, each keeps its own and the rest is
  `other`. The parts are whole calories and add up to `total`; `pct` is the whole percent of it.
- **Budget and targets**: what was eaten is compared with the number the person set and, for
  calories, that day's exercise as extra. `pct`, `left` and `over` are all against that
  sum. `pct` can pass 100, and one of `left` and `over` is 0.
- **Averages** divide by the days that have a food or exercise record, not by the length of
  the period.
- **Weight** is shown with one decimal in the unit of the most recent weight record. A day's
  weight is the last of its records in the order above.
- **Scans** are shown with one decimal, masses in the unit of the most recent scan that has
  a mass.
- **Changes** are the last shown value minus the first, so they agree with what is on screen.
- **Estimates**: `eaten` is true when any food record counted is an estimate, and covers
  calories eaten, the nutrients and the split; `burned` likewise for exercise.

## The assistant's tools

| Tool | Does |
| --- | --- |
| `log_food`, `log_exercise`, `log_weight`, `log_scan` | Save records: up to 20 foods at once, one of the others |
| `update_record`, `delete_record` | Change or delete a record of any kind by its ID |
| `get_day`, `get_period`, `get_scans` | The same answers as the dashboard API below; a day without `flow`, `weight_change`, `weight_trend` and `split` but with `target_starts`, and none with `kcal_net` |
| `set_targets` | Set the calorie budget or targets from today or another day on, or with null none from then on |
| `delete_targets` | Remove the entries of the budget or targets that start on a day |
| `set_resting_burn` | Set the base burn from today or another day on, or with null none from then on |
| `delete_resting_burn` | Remove the base burn entry of a day |
| `get_latest_weight` | The most recent weight record, for an exercise estimate |
| `recap_day`, `save_day_summary` | The two steps of closing a day |

- A tool takes a day as `date` or as `days_ago`, and as today without either. The tool works
  out "today" in the time zone of the device that sent the message, so the model does no
  calendar arithmetic. A record for today without a stated time gets the current time.
- Every answer is `{"status": "ok", "data"}`, `{"status": "rejected", "error":
  "invalid_parameter", "parameter", "message"}` or `{"status": "error", "error",
  "message"}`. The errors are `not_found` and `close_refused`, which also has `reason`.
- `close_open` in the answer of a write means that a recap of that day was shown and no
  longer matches the records. Scans are not in a recap, so writing one never sets it. Setting a
  budget, target or base burn does not set it either; a summary is still refused when one that holds
  on the day is no longer the one recapped.
- `target_starts` gives, for each of the five names, the start date of the entry that holds on the
  day, also of one that says none, and null without an entry. The chat finds an entry to delete by it.

A change to `tools.py` or `assistant.md` needs live chats on both CLIs besides the tests:
only a real model shows whether it still logs without asking, repeats the tools' numbers
unchanged, chooses a fitting type of exercise, gives no advice, proposes no budget, target or base
burn and waits for the confirmation when closing a day.

## Dashboard API

`GET` only, under `/v1/dashboard`. A malformed date or day count is 400 `invalid_request`,
any other path 404 `not_found`. The examples are abbreviated.

`/day/{YYYY-MM-DD}`

```json
{"date": "2026-03-10", "weekday": "Tuesday", "has_records": true,
 "totals": {"kcal_eaten": 470, "kcal_burned": 410, "kcal_net": 60,
            "protein_g": 33.9, "fat_g": 18, "carbs_g": 50.1, "fiber_g": 8.1,
            "estimated": {"eaten": true, "burned": true, "net": true}},
 "energy": {"resting": 1730, "resting_since": "2026-03-10", "exercise": 410, "burned": 2140, "net": -1670},
 "calories": {"whole": "budget", "total": 2210,
              "slices": [{"name": "protein", "kcal": 128, "pct": 6}, {"name": "fat", "kcal": 153, "pct": 7},
                         {"name": "carbs", "kcal": 189, "pct": 9}, {"name": "left", "kcal": 1740, "pct": 79}]},
 "split": {"protein_pct": 27, "fat_pct": 33, "carbs_pct": 40,
           "protein_kcal": 128, "fat_kcal": 153, "carbs_kcal": 189},
 "targets": [{"name": "kcal", "unit": "kcal", "kind": "limit", "target": 1800, "extra": 410, "budget": 2210,
              "eaten": 470, "pct": 21, "left": 1740, "over": 0, "estimated": true},
             {"name": "protein_g", "unit": "g", "kind": "reach", "target": 30, "extra": 0, "budget": 30,
              "eaten": 33.9, "pct": 113, "left": 0, "over": 3.9, "estimated": true}],
 "flow": {"low": -2140, "high": 0, "steps": [
   {"kind": "base", "id": null, "name": null, "type": null, "kcal": -1730, "from": 0, "to": -1730},
   {"kind": "exercise", "id": "e1", "name": "5 km run", "type": "running", "kcal": -410, "from": -1730, "to": -2140},
   {"kind": "food", "id": "f1", "name": "eggs on toast", "type": null, "kcal": 470, "from": -2140, "to": -1670},
   {"kind": "net", "id": null, "name": null, "type": null, "kcal": -1670, "from": 0, "to": -1670}]},
 "food": ["the day's food records"], "exercise": ["its exercise records"],
 "weight": {"value": 82.4, "unit": "kg"}, "weights": ["its weight records, as saved"],
 "weight_change": {"value": -0.5, "since": "2026-03-09"},
 "weight_trend": {"days": 14, "start": "2026-02-25", "end": "2026-03-10", "unit": "kg",
                  "points": [{"date": "2026-03-09", "value": 82.9}, {"date": "2026-03-10", "value": 82.4}]},
 "summary": {"text": "…", "totals": {}, "confirmed_at": "2026-03-10T21:04:11Z"}}
```

`split`, `weight` and `summary` are null when there is nothing to show. `has_records` means
a food or exercise record; a day without one can still have a weight or a summary.
`energy` has the base burn that holds on the day and the start date of its entry, exercise, both
together as `burned`, and `net`. Without a base burn `resting`, `burned` and `net` are null; `net` also
is without food. `resting_since` is null only when no entry holds, not when the entry says none.
`calories` has its slices in the order `protein`, `fat`, `carbs`, `other`, `left`, without those of
0 kcal; `whole` is `eaten` without a budget or past it. `split` is only for iPhone builds from
before `calories`; the tools leave it out.
`flow` is the day's calories step by step, for a chart: `base`, the base burn, when there is one; each
`food` (plus) and `exercise` (minus), starting where the step before ended; and `net`, from 0, when
`energy.net` is not null. The last item ends at the net. Foods and exercises are in one order: by time,
without a time last, among equals by creation, then food first. `low` and `high` are the lowest and
highest level reached, 0 included. `steps` is empty on a day without food and exercise.
`weight_change` is this day's `weight` minus that of `since`, the last earlier day with one,
in the unit of `weight`. It is null when either is missing.
`weight_trend` covers the day and the 13 days before it. `points` has each of these days with a
weigh-in, oldest first, with the figure `weight` shows on that day. `unit` is null without points.

`targets` has one entry for the calorie budget and one for each target set for that day, in the
order `kcal`, `protein_g`, `fat_g`, `carbs_g`, `fiber_g`, and is empty when none is set. `kind`
is fixed by the name: `limit` for calories, fat and carbs, `reach` for protein and fiber. The
clients color a bar by it. `target` is the number the person set, `extra` the exercise,
and `budget` both together.

`/period/{last day YYYY-MM-DD}/{days, 1 to 30}`

```json
{"start": "2026-03-04", "end": "2026-03-10", "days": 7, "days_with_records": 2,
 "per_day": [{"date": "2026-03-10", "weekday": "Tuesday", "has_records": true,
              "kcal_eaten": 470, "kcal_burned": 410, "kcal_net": 60,
              "protein_g": 33.9, "fat_g": 18, "carbs_g": 50.1, "fiber_g": 8.1,
              "estimated": {"eaten": true, "burned": true, "net": true},
              "energy": {"resting": 1730, "resting_since": "2026-03-10", "exercise": 410, "burned": 2140, "net": -1670}}],
 "sums": {"kcal_eaten": 1120, "kcal_burned": 550, "protein_g": 68.9, "fat_g": 38, "carbs_g": 130.1, "fiber_g": 12.1},
 "averages": {"kcal_eaten": 560, "kcal_burned": 275, "protein_g": 34.5, "fat_g": 19, "carbs_g": 65.1, "fiber_g": 6.1},
 "estimated": {"eaten": true, "burned": true, "net": true},
 "energy": {"net_average": -1670, "net_days": 1},
 "weight": {"unit": "kg", "points": [{"date": "2026-03-09", "value": 82.9}, {"date": "2026-03-10", "value": 82.4}],
            "change": -0.5}}
```

`per_day` has one entry for every day, oldest first, with zeros for a day without records.
`averages` is null when no day has records.
`energy` is always there: `net_average` is the average net over the `net_days` days that have one,
and null when `net_days` is 0. A period without weight records has a null `unit`, no points and a
null `change`; `change` needs two points.

`/scans`

```json
{"unit": "kg",
 "scans": [{"id": "s2", "date": "2026-03-07", "method": "DEXA", "saved_unit": "kg", "total_mass": 82.8,
            "body_fat_pct": 23.1, "fat_mass": 19.1, "lean_mass": 60.6, "bone_mineral_content": 3.1,
            "visceral_fat": 0.7, "note": null}],
 "change": {"from": "2025-12-10", "to": "2026-03-07", "total_mass": -1.2, "body_fat_pct": -1.7, "fat_mass": -1.7,
            "lean_mass": 0.4, "bone_mineral_content": 0.1, "visceral_fat": -0.2}}
```

Oldest first. `unit`, `method`, `saved_unit`, `note` and each measure can be null. `change`
compares the first and the last scan: null with fewer than two, and null for a measure that
either of them lacks.

## Commands

```bash
bin/diet records                      # every saved record, budget, target and base burn, as JSON
bin/diet records --date 2026-03-10    # those of one date
```

It only reads, from the folder in `DIET_TRACKER_HOME` or the default one. The output is
private health data: keep it out of the checkout.

To see the dashboards with made-up records for today, yesterday and two scans, fill an
empty folder and start the server on it:

```bash
uv run --frozen python -m packages.diet.tests.example <folder>
DIET_TRACKER_HOME=<folder> bin/diet serve
```
