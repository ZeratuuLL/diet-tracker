# Diet records

The saved records, every figure computed from them, the assistant's tools and instructions,
and the dashboard API. The [chat service](../agent/README.md) hosts the API and starts the
tools; the [web](../app/README.md) and [iPhone](../ios/README.md) dashboards show what the
API returns.

| Module | Owns |
| --- | --- |
| `types.json` | The only list of food and exercise types |
| `schema.py` | The one definition of what the records file may hold |
| `store.py` | The records file: save, change, delete, the budget and targets, the base burn, and the two steps of a day summary |
| `convert.py` | `bin/diet convert`: older records to this version |
| `calc.py` | All arithmetic: sums, what a day's calories are made of, a day against its budget and targets, its energy and net, averages, unit conversion, changes, rounding |
| `views.py` | The answers for a day, a week, a period, a type and the scans, from the records and `calc.py`, and the words the dashboards show |
| `dates.py` | Which calendar day "today" and "days ago" are on the person's device |
| `http.py` | The dashboard's requests and the preferences |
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
{"version": 3,
 "preferences": {"weight_unit": "kg"},                         the unit weights are shown in, kg or lb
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
| `food` | `f1` | `date`, `time`, `name`, `type`, `kcal`, `protein_g`, `fat_g`, `carbs_g`, `fiber_g`, `estimated` |
| `exercise` | `e1` | `date`, `time`, `type`, `minutes`, `distance_km`, `steps`, `incline_pct`, `elevation_gain_m`, `pack_weight_kg`, `intensity`, `avg_heart_rate`, `note`, `kcal` (burned), `estimated` |
| `weight` | `w1` | `date`, `time`, `kg` |
| `scan` | `s1` | `date`, `method`, `total_mass_kg`, `body_fat_pct`, `fat_mass_kg`, `lean_mass_kg`, `bone_mineral_content_kg`, `visceral_fat_kg`, `note` |

- Every record also has `id`, `kind`, `created_at` and `updated_at` (UTC). An ID is never
  used again, and a change keeps it. Delete removes the record.
- `date` is `YYYY-MM-DD`, the day on the person's device. `time` is `HH:MM` or null when
  unknown. Within a day, records are ordered by time, null last, then by creation.
- `kcal` is saved whole and grams with one decimal, the body-fat percentage with up to two.
- A body weight and a scan's masses are kilograms, to a gram, whatever unit they were given in: a tenth of
  a pound comes back as it was. They are taken and shown with their `unit`, as `value` and `total_mass`; the
  kilograms are nowhere but in the file. `preferences.weight_unit` is the unit they are shown in, and that of a
  number given without one, looked up inside the write. Changing it changes no record.
- `estimated` is false only when every number came from the person.
- Every food and exercise has a `type`, one of those below. A meal or snack is one entry; each sweet,
  drink and alcoholic drink is its own.
- An exercise's amounts, `intensity` and `avg_heart_rate` are what the person stated, in metric, else
  null: never worked out or assumed. `note` holds their words that no field has, and is required for
  `other`. `distance_km` is saved to a metre, `incline_pct` and `pack_weight_kg` with one decimal, the
  others whole.
- A scan has at least one measure. What was not given is null. A figure that is not one of the measures goes in `note`.
- A day summary is `{date, text, totals, confirmed_at}`, one per date. Its totals are those
  at the time of confirming and do not follow later corrections.

### Types and schema

`types.json` is the only list of types: each has an `id`, the `name` people read, what it `covers`, which
the assistant chooses by, and the `icon`, the name of a drawing of the clients. `steps` has the same for
the chart's columns that are no record. Clients have no list of types: they show the `title`, `icon`
and `detail` the API gives. A new type is an entry there and its drawing.

`schema.py` states every field of the file once: its form, range, step, allowed values and whether it may be
null. The tools' inputs, the store's checks and the conversion are built from it, so a field is added or changed
there. A change that the saved records do not fit needs a new `VERSION` and a conversion.

- Every read and every write checks the whole document. A key that is not defined, a missing field, a wrong value, an
  ID used twice or another `version` makes the file unusable: it is left as it is, and nothing repairs or
  skips an entry. The message names the first one that is wrong.
- `bin/diet serve` then ends with that message, and so does `bin/diet records`. While the server runs, the dashboard
  gets status 503 and a tool answers with an error, both with the code `records_unconverted` (another version)
  or `records_invalid` and the message.
- A write compares the file with what it read right before it replaces it, and saves nothing when something
  else changed it (`records_replaced`).

### Converting older records

`convert.py` is the only code that knows version 1, where a food had no type and an exercise had a name and
fewer fields, and version 2, where weights and scans were saved in the unit they were given in. Version 1
takes both steps at once. It is run with the server stopped:

```bash
bin/diet convert                     # converts, or says how many entries need a type from you
bin/diet convert --list > FILE       # those entries as JSON; it changes nothing
bin/diet convert --types FILE        # that list with every "type" filled in
```

- It checks everything first and changes nothing unless all of it can be converted: fields it does not know,
  an entry without a type, a type that does not exist, a types file made for other entries or a result
  that is not valid are refused, by ID.
- It writes the old file beside the new one as `records.v1-<time>.json` or `records.v2-<time>.json`. To go back, put that file in
  the place of `records.json`.
- An exercise's name becomes its `note`, its distance kilometres; hiking becomes walking, and cardio, yoga and
  sports become other. Older records have one list of targets that state all five, with the unchanged ones
  copied: a value equal to the one before, or a null before any value, is taken as copied.
- Weights and scans become kilograms; a result that does not give every figure again in its old unit is
  refused. The unit shown is that of the most recent weight, without weights that of the most recent scan with a
  mass, else kg.
- The types file holds what the person ate: keep it with the records, outside the checkout.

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
  so the three may add up to 99 or 101. Fiber is not part of it.
- **Calories**: `calories` divides the calorie budget into what came from protein, fat and carbs and
  what is left. Without a budget, or past it, it divides the calories eaten. First, what each alcohol
  entry has beyond its own protein, fat and carbs (4, 9 and 4 kcal per gram) is set aside as `other`.
  When the grams explain at least 95% of the remaining calories, or more than all of them, the three
  share these in proportion. When they explain less, each keeps its own and the rest is `other` too.
  The parts are whole calories that add up to `total`: each is rounded down and the missing calories go
  to those that lost most. `pct` is the whole percent of `total`.
- **Budget and targets**: what was eaten is compared with the number the person set and, for
  calories, that day's exercise as extra. `pct`, `left` and `over` are all against that
  sum. `pct` can pass 100, and one of `left` and `over` is 0.
- **Averages** divide by the days that have a food or exercise record, not by the length of
  the period.
- **A week**, Monday to Sunday, counts the days before today that have a food record, also one of 0 kcal. An
  average is the sum of their exact amounts divided by how many they are; the percent of a goal is the sum of the
  amounts against the sum of the goals, over those of them that have a goal. Net is the sum, not the average, of
  the nets of those that have one. The percents of the food types add up to 100, the largest remainders rounded
  up. Exercise counts on every day before today, and the weight change up to and including today.
- **Weight** is shown with one decimal in the unit set in `preferences`. A day's
  weight is the last of its records in the order above.
- **Scans** are shown with one decimal, masses in the same unit as weights.
- **Changes** are the last shown value minus the first, so they agree with what is on screen.
- **Estimates**: `eaten` is true when any food record counted is an estimate, and covers
  calories eaten, the nutrients and the split; `burned` likewise for exercise.

## The assistant's tools

| Tool | Does |
| --- | --- |
| `log_food`, `log_exercise`, `log_weight`, `log_scan` | Save records: up to 20 foods at once, one of the others |
| `update_record`, `delete_record` | Change or delete a record of any kind by its ID |
| `get_day`, `get_period`, `get_scans` | The same answers as the dashboard API below; a day without `flow`, `weight_change`, `weight_trend` and `split` but with `target_starts`, and none with `kcal_net` |
| `get_week` | A calendar week as the dashboard API below gives it: this one, one some weeks ago or that of a date |
| `get_records` | How many foods or exercises of one type, or of all and of each, in up to 366 days, their sums, and the entries when they are at most 100 |
| `set_targets` | Set the calorie budget or targets from today or another day on, or with null none from then on |
| `delete_targets` | Remove the entries of the budget or targets that start on a day |
| `set_resting_burn` | Set the base burn from today or another day on, or with null none from then on |
| `delete_resting_burn` | Remove the base burn entry of a day |
| `get_latest_weight` | The most recent weight record, for an exercise estimate, and the unit set |
| `set_weight_unit` | Set the unit weights and scans are shown in, and taken in when none is stated |
| `recap_day`, `save_day_summary` | The two steps of closing a day |

- A tool takes a day as `date` or as `days_ago`, and as today without either. The tool works
  out "today" in the time zone of the device that sent the message, so the model does no
  calendar arithmetic. A record for today without a stated time gets the current time.
- An exercise's amounts are taken in the unit the person used (`distance` in km, mi, m or yd, `elevation_gain` in
  m or ft, `pack_weight` in kg or lb) and saved in metric.
- Every answer is `{"status": "ok", "data"}`, `{"status": "rejected", "error":
  "invalid_parameter", "parameter", "message"}` or `{"status": "error", "error",
  "message"}`. The errors are `not_found`, `close_refused`, which also has `reason`, and those of a
  records file that cannot be used.
- `close_open` in the answer of a write means that a recap of that day was shown and no
  longer matches the records. Scans are not in a recap, so writing one never sets it. Setting a
  budget, target or base burn does not set it either; a summary is still refused when one that holds
  on the day is no longer the one recapped.
- `target_starts` gives, for each of the five names, the start date of the entry that holds on the
  day, also of one that says none, and null without an entry. The chat finds an entry to delete by it.

A change to `tools.py` or `assistant.md` needs live chats on both CLIs besides the tests:
only a real model shows whether it still logs without asking, repeats the tools' numbers
unchanged, chooses fitting types and entries, gives no advice, proposes no budget, target or base
burn and waits for the confirmation when closing a day.

## Dashboard API

`GET` only, under `/v1/dashboard`. A malformed date or day count is 400 `invalid_request`,
any other path 404 `not_found`, and records that cannot be used 503 with the message to show. The examples are abbreviated.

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
 "split": {"protein_pct": 27, "fat_pct": 33, "carbs_pct": 40},
 "targets": [{"name": "kcal", "unit": "kcal", "kind": "limit", "target": 1800, "extra": 410, "budget": 2210,
              "eaten": 470, "pct": 21, "left": 1740, "over": 0, "estimated": true},
             {"name": "protein_g", "unit": "g", "kind": "reach", "target": 30, "extra": 0, "budget": 30,
              "eaten": 33.9, "pct": 113, "left": 0, "over": 3.9, "estimated": true}],
 "flow": {"low": -2140, "high": 0, "steps": [
   {"kind": "base", "id": null, "title": "Base burn", "icon": "base", "detail": "1730 a day since Mar 10",
    "kcal": -1730, "from": 0, "to": -1730},
   {"kind": "exercise", "id": "e1", "title": "Running", "icon": "running", "detail": "5 km · 28 min · 152 bpm",
    "kcal": -410, "from": -1730, "to": -2140},
   {"kind": "food", "id": "f1", "title": "Breakfast", "icon": "breakfast", "detail": "eggs on toast",
    "kcal": 470, "from": -2140, "to": -1670},
   {"kind": "net", "id": null, "title": "Net", "icon": null, "detail": "", "kcal": -1670, "from": 0, "to": -1670}]},
 "food": [{"id": "f1", "title": "Breakfast", "icon": "breakfast", "detail": "eggs on toast"}],
 "exercise": [{"id": "e1", "title": "Running", "icon": "running", "detail": "5 km · 28 min · 152 bpm"}],
 "weight": {"value": 82.4, "unit": "kg"}, "weights": ["its weight records, each with value and unit"],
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
Each `food` and `exercise` is the record as saved, with the words to show, which never say one thing twice:

- `title` is the type's name, and `icon` its drawing.
- `detail` names it without repeating the type: a food's name; all of an exercise's measurements, else its note; for
  `other` its note and then its measurements.

`detail` is `""` when nothing was stated. A note beside measurements is shown only for `other`; the
chat has it. A step of `flow` has `title`, `icon` and `detail` too. The detail of `base` is the base
burn and its start day, with the year when it is another than the day's, and that of `net` is `""`.
An exercise's `name`, `distance` and `distance_unit`, and a step's `name` and `type`, are only for
iPhone builds from before `title`.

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

`/week/{any day of the week YYYY-MM-DD}/{the device's today YYYY-MM-DD}`

```json
{"start": "2026-12-21", "end": "2026-12-27", "today": "2026-12-31", "title": "Last week",
 "previous": "2026-12-14", "next": "2026-12-28", "empty": false, "counted": 6,
 "partial": "6 of 7 days counted: 1 without food.",
 "days": [{"date": "2026-12-21", "state": "counted"}],
 "net": {"value": -1283, "unit": "kcal", "days": 6, "note": "6 of 7 days"},
 "weight": {"value": 82.1, "unit": "kg", "date": "2026-12-27", "note": "82.1 kg on Dec 27",
            "change": {"value": -0.7, "since": "2026-12-20"}},
 "weight_line": {"unit": "kg", "low": 81.5, "high": 82.5,
                 "ticks": [{"value": 81.5, "label": "81.5"}, {"value": 82, "label": "82.0"}, {"value": 82.5, "label": "82.5"}],
                 "points": [null, null, {"value": 82.4, "label": "82.4 kg"}]},
 "calories": {"average": 1687, "pct": 86, "goal_days": 6, "high": 2173,
              "headline": {"met": 5, "days": 6, "note": "5 of 6 days on goal"},
              "days": [{"date": "2026-12-23", "state": "counted", "net": 179, "budget": 1800, "note": null,
                        "burned": {"kcal": 1740, "parts": [{"type": "base", "title": "Base burn", "icon": "base",
                                                            "kcal": 1740, "detail": "Base burn, 1740 kcal"}]},
                        "eaten": {"kcal": 1919, "parts": [{"type": "lunch", "title": "Lunch", "icon": "lunch",
                                                           "kcal": 704, "detail": "Lunch, 704 kcal"}]},
                        "goal": {"over": 119, "note": "119 over", "spoken": "119 kcal over",
                                 "detail": "1919 of 1800 kcal"}}]},
 "no_goals": null,
 "trackers": [{"name": "protein_g", "title": "Protein", "unit": "g", "kind": "reach", "no_goal": null,
               "average": 100.9, "pct": 78, "pct_note": null, "goal": 130, "goal_days": 6, "high": 130, "high_pct": 100,
               "days": [{"amount": 100, "goal": 130, "pct": 77, "detail": "77% · 100 of 130 g"},
                        {"amount": null, "goal": 130, "pct": null, "detail": ""}]}],
 "food_types": {"kcal": 10119, "rows": [{"type": "dinner", "title": "Dinner", "icon": "dinner", "count": 6, "kcal": 3784, "pct": 38}]},
 "exercise": {"count": 3, "kcal": 962, "rows": [{"type": "swimming", "title": "Swimming", "icon": "swimming", "count": 2,
                                                  "kcal": 589, "detail": "60 min"}]}}
```

- `title` is "This week", "Last week" or null. `next` is null for the current week. `empty` means no food, exercise or
  weigh-in. `partial` says which days are not counted, and is null when all seven are.
- `days`, those of `calories` and of a tracker, and the `points` of `weight_line` each have seven entries, Monday
  first. A day's `state` is `counted`; `empty`, before today and without food; `today`; or `future`. Sums,
  averages and shares of food are over the counted days, and the totals of `exercise` over every day before today.
  Today has its amounts so far, and a future day only the goals of the trackers.
- `net.value` is null when `net.days` is 0; `note` then says why. `weight.value` and
  `weight_line` are null without a weigh-in, `change` also without an earlier one.
- `calories` is for a card with two bars a day, and null when no day up to today has food or exercise. `burned` is the
  day's base burn, then each type of exercise, and null without a base burn. `eaten` is each type of food, and null
  without food. Their `parts` are in the order of the types and add up to `kcal`. `budget` is the day's with its
  exercise, null without food or a calorie target. `goal`, for a counted day with a budget, says how far the day was
  over it, 0 when it was not. `headline` counts these days, and is null without one. `high` is the largest `burned`,
  `eaten` or `budget`. `average`, `pct` and `goal_days` are as in a tracker, for the chat.
- `trackers` has `protein_g`, `fat_g`, `carbs_g` and `fiber_g`, or nothing when no day up to today has food. An
  `amount` is null on a day without food, and 0 when the foods add up to 0. A `goal` is the target in force that day.
  `average` is null without a counted day. The week's `goal` is the average of those of the `goal_days` counted days
  with one; it and `pct` are null when that is 0. `pct_note` ("4 days") is there when only some counted days have a goal.
  `high` is the largest amount or goal of the seven days, and `high_pct` the largest percent, at least 100.
- `no_goal` is the words for a tracker without a goal on any of the seven days, and `no_goals` those for a week
  in which no tracker has one; else they are null.
- `food_types` and `exercise` have the largest calories first. Every `pct` is null when their sum is 0. An exercise's `detail` has the summed
  distance and minutes, "5 km in 1 of 2" when not all state it, and `""` when none does.

`/scans`

```json
{"unit": "kg",
 "scans": [{"id": "s2", "date": "2026-03-07", "method": "DEXA", "total_mass": 82.8,
            "body_fat_pct": 23.1, "fat_mass": 19.1, "lean_mass": 60.6, "bone_mineral_content": 3.1,
            "visceral_fat": 0.7, "note": null}],
 "change": {"from": "2025-12-10", "to": "2026-03-07", "total_mass": -1.2, "body_fat_pct": -1.7, "fat_mass": -1.7,
            "lean_mass": 0.4, "bone_mineral_content": 0.1, "visceral_fat": -0.2}}
```

Oldest first. `unit`, `method`, `note` and each measure can be null. `change`
compares the first and the last scan: null with fewer than two, and null for a measure that
either of them lacks. `unit` is null when no scan has a mass.

### Preferences

`GET /v1/preferences` gives `{"weight_unit": "lb", "weight_units": ["kg", "lb"]}`: the unit set and those to
choose from. `POST /v1/preferences` with `{"weight_unit": "kg"}` saves it and gives the same answer; any other
value is 400. Every answer above follows it from then on.

## Commands

```bash
bin/diet records                      # every saved record, budget, target and base burn, as JSON; weights in the unit set
bin/diet records --date 2026-03-10    # those of one date
```

It only reads, from the folder in `DIET_TRACKER_HOME` or the default one. The output is
private health data: keep it out of the checkout.

`bin/diet convert` is described under [Converting older records](#converting-older-records).

To see the dashboards with made-up records for today, yesterday and two scans, fill an
empty folder and start the server on it:

```bash
uv run --frozen python -m packages.diet.tests.example <folder>
DIET_TRACKER_HOME=<folder> bin/diet serve
```
