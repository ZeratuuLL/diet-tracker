# Diet records

The saved records, every figure computed from them, the assistant's tools and instructions,
and the dashboard API. The [chat service](../agent/README.md) hosts the API and starts the
tools; the [web](../app/README.md) and [iPhone](../ios/README.md) dashboards show what the
API returns.

| Module | Owns |
| --- | --- |
| `types.json` | The only list of food and exercise types |
| `schema.py` | The one definition of what the records file may hold |
| `store.py` | The records file: save, change, delete, the days on which nothing was eaten, the targets and their rules, the base burn, and the two steps of a day summary |
| `convert.py` | `bin/diet convert`: older records to this version |
| `calc.py` | All arithmetic: sums, what a day's calories are made of, a value against its target and rule, a day's energy and net, averages, the scales of a range's charts, unit conversion, changes, rounding |
| `views.py` | The answers for a day, a range, a period, a type and the scans, from the records and `calc.py`, and the words the dashboards show |
| `dates.py` | Which calendar day "today" and "days ago" are on the person's device, and the first day and length of a range |
| `http.py` | The dashboard's requests, the preferences and the mark that nothing was eaten |
| `records_cli.py` | `bin/diet records` and `bin/diet name` |
| `tools.py` | The only registry of tools: their names, labels, descriptions, inputs and what each does |
| `tool_server.py` | Offers the registry to a chat CLI (`bin/diet-tools`) |
| `assistant.md` | The assistant's instructions, given to the CLI as written on every turn |

Tests: `uv run --frozen python -m unittest discover -s packages/diet/tests`

## Records

One file, `<storage folder>/diet/records.json`, holds everything. It is the only history:
no chat is read to answer a question about earlier days. Every write takes `records.lock`
and replaces the file whole, so a reader needs no lock.

```
{"version": 5,
 "profile": {"name": null,                                     shown in the dashboard's top bar, null for none
             "weight_unit": "kg",                              the unit weights are shown in, kg or lb
             "resting": [],                                    base burn, by date
             "targets": {"net_kcal": [], "protein_g": [],      net target and nutrient targets, each by date,
                         "fat_g": [], "carbs_g": [],           each with its rule
                         "fiber_g": []}},
 "next": {"food": 1, "exercise": 1, "weight": 1, "scan": 1},   the next ID number of each kind
 "food": [], "exercise": [], "weight": [], "scan": [],         records, in the order created
 "nothing_eaten": [],                                          days on which the person ate nothing, in order
 "day_summary": [],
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
  kilograms are nowhere but in the file. `profile.weight_unit` is the unit they are shown in, and that of a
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

### Nothing eaten

A day without a food record says nothing about what was eaten. When the person ate nothing on it, they say so and its
date goes in `nothing_eaten`. What was eaten is then known, 0, and the day counts like one with food: `eaten_known`
is true for both.

- A day has the mark or food records, never both. `schema.py` checks that on every read and write, and that the dates stand
  in order, each once.
- `set_nothing_eaten(date, today, marked)` sets it or takes it off. It refuses a day with food records, also of 0 kcal,
  and a day after `today`.
- Saving a food for a marked day, or moving one to it, takes the mark off in the same write, and `unmarked` has that day.
  When the write is refused, the mark stays.
- Nothing else sets it. Without its last food a day has no food record.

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
fewer fields, version 2, where weights and scans were saved in the unit they were given in, version 3, where
the calories to eat before exercise were saved instead of the net target, targets had no rule, and there was no
profile, and version 4, which had no `nothing_eaten`. An older version takes all its steps at once. `schema.py` keeps the older targets only to check those
files. It is run with the server stopped:

```bash
bin/diet convert                     # converts, or says how many entries need a type from you
bin/diet convert --list > FILE       # those entries as JSON; it changes nothing
bin/diet convert --types FILE        # that list with every "type" filled in
```

- It checks everything first and changes nothing unless all of it can be converted: fields it does not know,
  an entry without a type, a type that does not exist, a types file made for other entries or a result
  that is not valid are refused, by ID.
- It writes the old file beside the new one as `records.v1-<time>.json`, with the number of its version. To go back, put that file in
  the place of `records.json`.
- An exercise's name becomes its `note`, its distance kilometres; hiking becomes walking, and cardio, yoga and
  sports become other. Older records have one list of targets that state all five, with the unchanged ones
  copied: a value equal to the one before, or a null before any value, is taken as copied.
- Weights and scans become kilograms; a result that does not give every figure again in its old unit is
  refused. The unit shown is that of the most recent weight, without weights that of the most recent scan with a
  mass, else kg.
- The calorie target becomes the net target: that number minus the base burn of the day. Every day keeps what could be
  eaten on it. Each day on which a calorie target was set stays an entry, also a repeated value and a removal, and a day on which
  only the base burn changed gets one when that changes the net. A calorie target on days without a base burn cannot
  be kept: they have none for calories afterwards. The command says how many entries and how many such stretches there
  are. A result in which a day has another net, an entry is missing or too many, or anything else differs is refused.
- The profile takes the weight unit, the base burn and the targets, has no name, and gives every target its usual rule. To check
  it, the new file is put back into the old form and compared with the old one: every record, target and
  base burn, then every rule.
- `nothing_eaten` starts empty, and a result in which anything else differs from version 4 is refused: no day becomes one on
  which nothing was eaten.
- The types file holds what the person ate: keep it with the records, outside the checkout.

### Targets

A person may set a daily target for net calories, protein, fat, carbs and fiber. The net target says how the calories
eaten should compare with all that is burned: −400 is to burn 400 more, +300 to eat 300 more. Each is optional and
their own number, and has its own entries in `profile.targets`. An entry says what it is from its date until the
next entry of the same name, and null means none:

```json
"targets": {"net_kcal": [{"date": "2026-03-01", "value": -300, "rule": "le"}, {"date": "2026-03-10", "value": -400, "rule": "le"}],
            "protein_g": [{"date": "2026-03-10", "value": 120, "rule": "ge"}],
            "fat_g": [{"date": "2026-03-10", "value": 60, "rule": "le"}, {"date": "2026-03-20", "value": null, "rule": null}],
            "carbs_g": [], "fiber_g": [{"date": "2026-03-01", "value": 30, "rule": "ge"}]}
```

- `rule` is `le`, at most; `ge`, at least; or `eq`, exactly. It goes with the value, and is null with null. When the
  person names none, the usual one is saved: `ge` for protein, fiber and a net target above 0, `le` for fat, carbs and a net
  target of 0 or less. What a rule means for a value is only in `calc.compare`, see [Calculation](#calculation).
- What holds on a day is the last entry of that name dated on or before it. Before the first
  one there is none.
- `set_targets(date, changes)` takes any date, also one before every other entry. It writes one
  entry for each name in `changes`, with the rule of `<name>_rule`, replacing one of the same date, and touches no other
  name and no later entry. A value equal to the one before is kept too, because it ends an entry that is set
  between the two afterwards. A rule without its value is refused.
- `delete_targets(date, names)` takes out the entries of that date, so that the one before each
  holds on. When one of the names has none there, nothing is deleted. That differs from null, which
  ends a target from that day.
- `net_kcal` is whole, from −100000 to 100000. Grams are more than 0 and at most 100000, with one decimal. These
  limits say what can be stored, not what is sensible: nothing questions a number. Only a net target of exactly 0 is
  refused, because it has no percent.
- Nothing else is stored for calories. `set_targets` also takes `eat_kcal`, calories to eat before exercise, and saves the
  net target that they are with the base burn in force on `date`. Without one it refuses. A later change of the base burn
  moves the calories to eat and not the net target.

### Base burn

What the person's body burns in a day without exercise, as they stated it. People read "base burn"
everywhere; the older names `resting`, `resting_since` and `set_resting_burn` stay. Each entry in
`profile.resting` says how many calories per day it is from its date until the next entry, and null means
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
food, exercise and weight records, the mark that nothing was eaten, targets, their rules and base burn are the ones recapped. Otherwise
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
  exercise. The whole day's base burn counts, also today. A day without `eaten_known` or without a
  base burn has no net. A period's average covers only the days that have one. A half rounds away
  from zero.
- `kcal_burned` in totals, sums and averages, and `extra` of the `kcal` row of a day, are **exercise
  alone**. Only `energy.burned` is the total.
- `kcal_net` and `estimated.net` in the HTTP answers leave the base burn out. They are there only
  for iPhone builds from before `energy`; the tools and `bin/diet records` leave them out, also from
  saved summaries, where `kcal_net` is still stored.
- **Split** is each nutrient's share of 4 × protein + 9 × fat + 4 × carbs, in whole percent,
  so the three may add up to 99 or 101. Fiber is not part of it.
- **Calories**: `calories` divides the calories to eat on the day into what came from protein, fat and carbs and
  what is left. Without that number, or past it, it divides the calories eaten. First, what each alcohol
  entry has beyond its own protein, fat and carbs (4, 9 and 4 kcal per gram) is set aside as `other`.
  When the grams explain at least 95% of the remaining calories, or more than all of them, the three
  share these in proportion. When they explain less, each keeps its own and the rest is `other` too.
  The parts are whole calories that add up to `total`: each is rounded down and the missing calories go
  to those that lost most. `pct` is the whole percent of `total`.
- **The calories to eat** on a day are its base burn, its net target and its exercise together: the most with `le`, the
  least with `ge`, the amount to hit with `eq`. A day without a base burn or a net target has no such number, nor has
  one on which they come to 0 or less.
- **A day's targets**: the calories eaten are compared with the calories to eat, and the grams with the number the person
  set. `pct`, `left` and `over` are all against the `budget` of the row. `pct` can pass 100, and one of `left` and `over` is 0.
- **A value against its target**: `calc.compare` gives `pct`, the whole percent the value is of the target, `met`, and
  `level`, which says from 0, bad, to 1, good, which color it gets. It is the only code that knows good from bad. With
  s = value / target, and `level` cut at 0 and 1, from the exact values, with four decimals:

  | The target is | When | `met` | `level` |
  | --- | --- | --- | --- |
  | to be reached | `ge` above 0, `le` below 0 | s ≥ 1 | s |
  | not to be passed | `le` above 0, `ge` below 0 | s ≤ 1 | 1 − s |
  | to be hit | `eq` | within a tenth of the target | 1 − the distance of s from 1 |
  | 0, for the net only | `le`, `ge` | net ≤ 0, net ≥ 0 | 1 when met, else 0; `pct` is null |

  The calories of a day are met, and get their `level`, by its net against the net target, not by their percentage. `met`
  and `level` are null on a day without `eaten_known`. `level` is for drawing only, so the chat does not get it.
- **Averages** divide by the days that have a food or exercise record or the mark that nothing was eaten, not by the length of
  the period.
- **A range**, such as a week, counts the days before today that have a food record, also one of 0 kcal, or the mark that nothing was eaten. An
  average is the sum of their exact amounts divided by how many they are. Net is the sum, not the average, of
  the nets of those that have one. The percents of the food types add up to 100, the largest remainders rounded
  up. Exercise counts on every day before today, and the weight change up to and including today: from the last weigh-in before
  the range, or else the first in it, to the last.
- **The scale of a range's nets** holds the nets of its finished days and its goals, between whole hundreds. A net counts at most
  1000, three times the typical net, which is the lower median of those that are not 0, or three times the largest
  goal, whichever is most. A nutrient's ends at the largest amount, at most twice the largest goal. So one far day does not press
  the others flat: it is cut there.
- **Weight** is shown with one decimal in the unit set in the profile. A day's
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
| `set_nothing_eaten` | Mark a day as one on which nothing was eaten, or take the mark off; `text` says what was done. `log_food` and `update_record` say in `nothing_eaten_removed` that they took one off |
| `get_day`, `get_period`, `get_scans` | The same answers as the dashboard API below; a day without `flow`, `weight_change` and `split` but with `target_starts`, and none with `kcal_net`, `profile_name` or what is only for drawing. On a day without `eaten_known` the chat gets no zeros for what was eaten: its amounts in `totals` and `targets`, and `calories`, are null, as are those of such a day in `per_day`, and the sums when no day has one. A `summary` has no `totals` for the chat: the day's own are current |
| `get_range` | A range as the dashboard API below gives it: a week, the past 7 days, a month or the past month; the current one, an earlier one or that of a date; without what is only for drawing, such as a `level` or a scale, and for a month without the types of each day |
| `get_records` | How many foods or exercises of one type, or of all and of each, in up to 366 days, their sums, null when there is no such food, unless nothing was eaten on each of the days, and the entries when they are at most 100; with foods also the days marked in `nothing_eaten` |
| `set_targets` | Set targets with their rules from today or another day on, or with null none from then on; `saved` says in words what holds. With `eat_kcal` it takes calories to eat and says in `converted` which net target they became |
| `delete_targets` | Remove the entries of targets that start on a day |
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
  target or base burn does not set it either; a summary is still refused when one that holds
  on the day is no longer the one recapped.
- `target_starts` gives, for each of the five names, the start date of the entry that holds on the
  day, also of one that says none, and null without an entry. The chat finds an entry to delete by it.

A change to `tools.py` or `assistant.md` needs live chats on both CLIs besides the tests:
only a real model shows whether it still logs without asking, repeats the tools' numbers
unchanged, chooses fitting types and entries, gives no advice, proposes no target or base
burn and waits for the confirmation when closing a day.

## Dashboard API

`GET` only, under `/v1/dashboard`. A malformed date or day count is 400 `invalid_request`,
any other path 404 `not_found`, and records that cannot be used 503 with the message to show. The examples are abbreviated.

Every answer has `profile_name`, null without one, and `weight_unit`, `kg` or `lb`: the unit set in
[`/v1/preferences`](#preferences), in which it gives every weight and mass. It is there also when the answer has no weight, where each `unit` is null.

`/day/{YYYY-MM-DD}`

```json
{"date": "2026-03-10", "profile_name": null, "weight_unit": "kg", "weekday": "Tuesday", "has_records": true,
 "nothing_eaten": false, "eaten_known": true,
 "totals": {"kcal_eaten": 470, "kcal_burned": 410, "kcal_net": 60,
            "protein_g": 33.9, "fat_g": 18, "carbs_g": 50.1, "fiber_g": 8.1,
            "estimated": {"eaten": true, "burned": true, "net": true}},
 "energy": {"resting": 1730, "resting_since": "2026-03-10", "exercise": 410, "burned": 2140, "net": -1670,
            "net_target": 70, "net_rule": "le", "net_met": true},
 "calories": {"whole": "budget", "total": 2210,
              "slices": [{"name": "protein", "kcal": 128, "pct": 6}, {"name": "fat", "kcal": 153, "pct": 7},
                         {"name": "carbs", "kcal": 189, "pct": 9}, {"name": "left", "kcal": 1740, "pct": 79}]},
 "split": {"protein_pct": 27, "fat_pct": 33, "carbs_pct": 40},
 "targets": [{"name": "kcal", "unit": "kcal", "kind": "limit", "rule": "le", "target": 1800, "extra": 410, "budget": 2210,
              "eaten": 470, "pct": 21, "left": 1740, "over": 0, "met": true, "level": 1, "estimated": true},
             {"name": "protein_g", "unit": "g", "kind": "reach", "rule": "ge", "target": 30, "extra": 0, "budget": 30,
              "eaten": 33.9, "pct": 113, "left": 0, "over": 3.9, "met": true, "level": 1, "estimated": true}],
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
 "summary": {"text": "…", "totals": {}, "confirmed_at": "2026-03-10T21:04:11Z"}}
```

`split`, `weight` and `summary` are null when there is nothing to show. `nothing_eaten` is the person's mark that they ate
nothing, and `eaten_known` whether the day has that or a food record: without it, show "no food record" and not the 0 of
the amounts. `has_records` means `eaten_known` or an exercise record; a day without one can still have a weight or a summary.
`energy` has the base burn that holds on the day and the start date of its entry, exercise, both
together as `burned`, `net`, and the net target in force with its rule and whether the net meets it, also when there is
no `kcal` row. Without a base burn `resting`, `burned` and `net` are null; `net` also
is without `eaten_known`. `resting_since` is null only when no entry holds, not when the entry says none.
`calories` has its slices in the order `protein`, `fat`, `carbs`, `other`, `left`, without those of
0 kcal; `whole` is `eaten` without a `kcal` row in `targets` or past it. `split` is only for iPhone builds from
before `calories`; the tools leave it out.
Each `food` and `exercise` is the record as saved, with the words to show, which never say one thing twice:

- `title` is the type's name, and `icon` its drawing.
- `detail` names it without repeating the type: a food's name; all of an exercise's measurements, else its note; for
  `other` its note and then its measurements.

`detail` is `""` when nothing was stated. A note beside measurements is shown only for `other`; the
chat has it. A step of `flow` has `title`, `icon` and `detail` too. The detail of `base` is the base
burn and its start day, with the year when it is another than the day's, and that of `net` is `""`.
Only `net` has a `figure`, "665 kcal deficit"; that of every other step is null.
An exercise's `name`, `distance` and `distance_unit`, and a step's `name` and `type`, are only for
iPhone builds from before `title`.

`flow` is the day's calories step by step, for a chart: `base`, the base burn, when there is one; each
`food` (plus) and `exercise` (minus), starting where the step before ended; and `net`, from 0, when
`energy.net` is not null. On a day with the mark, `nothing`, "Nothing eaten" with 0 kcal and no icon, follows the base burn. The last item ends at the net. Foods and exercises are in one order: by time,
without a time last, among equals by creation, then food first. `low` and `high` are the lowest and
highest level reached, 0 included. `steps` is empty on a day without `has_records`.
`weight_change` is this day's `weight` minus that of `since`, the last earlier day with one,
in the unit of `weight`. It is null when either is missing.

`targets` has one entry for the calories to eat and one for each nutrient's target in force that day, in the
order `kcal`, `protein_g`, `fat_g`, `carbs_g`, `fiber_g`. `target` is the number the person set, or for `kcal` the base burn
and the net target together; `extra` is the exercise, for `kcal` only, and `budget` both together. `rule` is that of the
target, for `kcal` of the net target. `level` is the one thing the clients make a color from, and `met` the one thing that
says whether a target is met; for `kcal` both are those of the net. See [Calculation](#calculation). `kind`, `reach` with the
rule `ge` and else `limit`, is only for iPhone builds from before `rule`.

`/period/{last day YYYY-MM-DD}/{days, 1 to 30}`

```json
{"profile_name": null, "weight_unit": "kg", "start": "2026-03-04", "end": "2026-03-10", "days": 7, "days_with_records": 2,
 "per_day": [{"date": "2026-03-10", "weekday": "Tuesday", "has_records": true,
              "nothing_eaten": false, "eaten_known": true, "kcal_eaten": 470, "kcal_burned": 410, "kcal_net": 60,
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

`/range/{kind}/{any day of the range YYYY-MM-DD}/{the device's today YYYY-MM-DD}`

| `kind` | The range that holds the day | `title` |
| --- | --- | --- |
| `week` | Monday to Sunday | "This week", "Last week" |
| `last7` | the 7 days that end today, the 7 before them, and so on | "Past 7 days" |
| `month` | the 1st to the last day of the month | "This month", "Last month" |
| `past-month` | 28 to 31 days that end on today's day number, or on the last day of a shorter month, and start the day after the range before ends. On Jan 15: Dec 16 to Jan 15, Nov 16 to Dec 15 | "Past month" |

The answer has the same fields and the same arithmetic for every kind. For `last7` and `past-month` a day after today is
400. Only the two month kinds have a day's `label` and the `rows` of `calories`, which are null for the others.

```json
{"profile_name": "Test user", "weight_unit": "kg", "kind": "week", "length": 7, "start": "2026-12-21", "end": "2026-12-27", "today": "2026-12-31", "title": "Last week",
 "previous": "2026-12-20", "next": "2026-12-28", "empty": false, "counted": 6,
 "partial": "6 of 7 days counted: 1 without a food record.",
 "days": [{"date": "2026-12-21", "state": "counted", "nothing_eaten": false, "label": null}],
 "net": {"value": -1283, "unit": "kcal", "figure": "1283 kcal deficit", "days": 6, "detail": "6 of 7 days"},
 "weight": {"unit": "kg", "from": {"value": 82.8, "date": "2026-12-20"}, "to": {"value": 82.1, "date": "2026-12-27"},
            "change": -0.7, "way": "down", "detail": "Dec 20 to Dec 27"},
 "weight_line": {"unit": "kg", "low": 81.5, "high": 82.5,
                 "ticks": [{"value": 81.5, "label": "81.5"}, {"value": 82, "label": "82.0"}, {"value": 82.5, "label": "82.5"}],
                 "points": [null, null, {"value": 82.4, "label": "82.4 kg"}]},
 "calories": {"average": 1687, "high": 2113, "rows": null,
              "net": {"up": "negative", "low": -700, "high": 200,
                      "ticks": [{"value": 0, "label": "0"}, {"value": -400, "label": "400", "side": "deficit", "goal": true}],
                      "sides": {"up": null, "down": "surplus"},
                      "headline": {"met": 2, "days": 6, "note": "2 of 6 days met"}, "notice": null, "goals": null,
                      "days": [{"value": -665, "figure": "665 kcal deficit", "goal": -400, "rule": "le", "met": true, "level": 1, "cut": false,
                                "detail": "665 kcal deficit · goal 400 deficit"}]},
              "days": [{"date": "2026-12-23", "state": "counted", "net": 179, "note": null,
                        "burned": {"kcal": 1740, "parts": [{"type": "base", "title": "Base burn", "icon": "base",
                                                            "kcal": 1740, "detail": "Base burn, 1740 kcal"}]},
                        "eaten": {"kcal": 1919, "parts": [{"type": "lunch", "title": "Lunch", "icon": "lunch",
                                                           "kcal": 704, "detail": "Lunch, 704 kcal"}]},
                        "line": "Eaten 1919 · Burned 1740 · 179 kcal surplus"}]},
 "trackers": [{"name": "protein_g", "title": "Protein", "unit": "g", "average": 100.9, "high": 130,
               "target": {"value": 130, "rule": "ge", "label": "≥ 130 g"}, "goals": null,
               "days": [{"amount": 95.8, "goal": 130, "rule": "ge", "pct": 74, "met": false, "level": 0.7369, "cut": false,
                         "detail": "95.8 g · 74% of 130 g"},
                        {"amount": null, "goal": 130, "rule": "ge", "pct": null, "met": null, "level": null, "cut": false,
                         "detail": "no record"}]}],
 "food_types": {"kcal": 10119, "rows": [{"type": "dinner", "title": "Dinner", "icon": "dinner", "count": 6, "kcal": 3784, "pct": 38}]},
 "exercise": {"count": 3, "kcal": 962, "rows": [{"type": "swimming", "title": "Swimming", "icon": "swimming", "count": 2,
                                                  "kcal": 589, "detail": "60 min"}]}}
```

- `title` is null for every other range. `previous` is the day before `start` and `next` the day after `end`, null when
  the range holds today or is later: asking for that day gives the range beside this one. `empty` means no food, mark that
  nothing was eaten, exercise or weigh-in. `partial` says which days are not counted, and is null when all are.
- `days`, those of `calories`, of its `net` and of a tracker, and the `points` of `weight_line` each have `length` entries, `start`
  first. A day's `state` is `counted`; `empty`, before today and without a food record or the mark; `today`; or `future`. `nothing_eaten`
  is the mark: the amounts of such a day are 0, and like one with food it is counted once it is before today. A range with only a
  marked today is not `empty` and has `calories` and `trackers`, but no counted day. Sums,
  averages and shares of food are over the counted days, and the totals of `exercise` over every day before today.
  Today has its amounts so far, and a future day only the goals of today: one that starts later is not used before its day.
- A day's `label` is what stands under its column, on the 1st, 8th, 15th, 22nd and 29th day of a `month` ("1", "8") and
  of a `past-month`; there with the month on the first of them and on the first in the next month ("Dec 16", "23", "30",
  "Jan 6", "13"). It is null on the other days and for the weeks.
- A net and a net goal are written as a size and the name of its side: `deficit` when less was eaten than burned, `surplus`
  when more. The numbers keep their sign. `views.py` writes every such text whole, so a client never joins a number and a side; where
  it shows the number alone, that is the part of a `figure` before its first space. A net of exactly 0 is "0 kcal", and a goal of 0 "no
  surplus" for at most and "no deficit" for at least. A rule goes with the size: at most −400 is "at least 400 deficit".
- `net.value` and its `figure` are null when `net.days` is 0; `detail` is then the words to show in its place: "No base burn on the counted
  days", "No finished day yet" or, for an `empty` range, "—".
- `weight` goes from the last weigh-in before the range, or else the first in it, to the last. `way` is `down`, `up` or `level`. With a
  single weigh-in and none before it, `from`, `change` and `way` are null and `detail` is "Dec 27, first weigh-in". Without any, `to`
  and `weight_line` are null too, and it is "No weigh-in". The day of `from` has its year when that is not the year of `to`.
- `calories` has each day's parts, and is null when no day up to today has food, the mark or exercise. `burned` is the
  day's base burn, then each type of exercise, and null without a base burn. `eaten` is each type of food, and null
  without a food record or the mark. Their `parts` are in the order of the types and add up to `kcal`, and `high` is the largest
  `burned` or `eaten`. `note` is "no record" on an `empty` day and "0 kcal" on a marked one, whose `eaten` has 0 `kcal` and no parts, to stand in the
  place of the bar of `eaten`, and else null.
  `line` is the figures of a day in words: also "No record", "No record · Burned 1740 kcal", with exercise that day "No
  food record · Burned 2040 kcal", "Eaten 450 kcal" and, for today, "Eaten 1673 · Burned 2129 · 456 kcal deficit so far". An exact 0 is "Net 0 kcal" there. It is
  null for a future day. For the month kinds it has the words of the `rows` and the base burn: "Eaten 1448 · Exercise 373 ·
  Base burn 1740 · 665 kcal deficit", "No food record · Exercise 300 kcal".
- The `rows` of a month are what was eaten, the exercise and the net, each with a bar for every day:

  ```json
  [{"name": "eaten", "title": "Eaten", "figure": "1658 kcal a day", "up": "positive", "low": 0, "high": 2000,
    "ticks": [{"value": 2000, "label": "2000"}], "values": [1681, 1703, 1786]},
   {"name": "exercise", "title": "Exercise", "figure": "5873 kcal", "up": "positive", "low": 0, "high": 500,
    "ticks": [{"value": 500, "label": "500"}], "values": [387, 219, null]},
   {"name": "net", "title": "Net", "figure": "8127 kcal deficit", "up": "negative", "low": -900, "high": 200,
    "ticks": [{"value": 0, "label": "0"}, {"value": -900, "label": "900", "side": "deficit"}], "values": [-446, -256, 46]}]
  ```

  `figure` is over the finished days, "No exercise" when there is none, and null without a counted day. The row of the net
  has the `up`, `low` and `high` of `calories.net`, whose `days` have the `level` and the `cut` of its bars. Today's net is in
  it, and can lie beyond that scale, which is the finished days'. A row without a value has no `ticks`.
- `calories.net` is for a chart of each day's net against its goal. `up` is the direction to draw upward, `negative` or
  `positive`: the sign of the goal that held last up to today, at 0 that of its rule, and `positive` without a goal. `low` and
  `high` are the ends of the scale, `ticks` the lines to label, the `goal` marked and with its `side`. `sides` has the words
  that stand alone above (`up`) and below (`down`) the line of 0: null for the side that the goal's label names, and for one that the
  scale does not reach. A day with `cut` lies beyond them and keeps
  its real `value`. `met` and `level` are null for a day that is not compared: today, one to come, and one without a net or a
  goal. `headline` counts the compared days and is null without one. `notice` is the words for a range without a goal. When no day has a base
  burn, it says that instead, `days` and `sides` are null, and there is no scale.
- `goals`, in `calories.net` and in each tracker, is for a range in which the goal changes: `caption` says which held when, "Goal:
  400 deficit to Dec 27 · 390 deficit from Dec 28", and `starts` has the places in `days` of the days on which another one begins. It is null when
  the same goal, or none, holds on all days, and when there is no chart of the net. From four goals on the caption gives the first day of each, "Dec 1
  400 deficit · Dec 5 390 deficit". Days without a goal are "none". The rule of a net goal is named when it is not the usual one for the value, and when
  the range has the same value with another rule.
- The `figure` of a day's net is "665 kcal deficit", today "456 kcal deficit so far", and null without a net. Its `detail` is "665 kcal
  deficit · goal 400 deficit", without a goal and today the `figure`, and else
  "no base burn, so no net" or the words of a tracker's day without food. It is null for one to come.
- `trackers` has `protein_g`, `fat_g`, `carbs_g` and `fiber_g`, or nothing when no day up to today has food or the mark. An
  `amount` is null on a day without a food record, and 0 on a marked day or when the foods add up to 0. A `goal` with its `rule` is the target in force that
  day, or null; `target` is the one that held last up to today. `average` is null without a counted day. `high` is the end of the scale,
  and a day with `cut` lies beyond it. Today has its `pct` and `level`, but `met` is null. The `detail` of a day is "95.8 g · 74% of
  130 g", "62.5 g so far · 48% of 130 g", without a goal "95.8 g", "no record" or, with exercise that day, "no food record", the last two
  today with "so far", and null for one to come.
- `food_types` and `exercise` have the largest calories first. Every `pct` is null when their sum is 0. An exercise's
  `detail` has the summed distance and minutes, "5 km in 1 of 2" when not all state it, and `""` when none does.

`/scans`

```json
{"profile_name": null, "weight_unit": "kg", "unit": "kg",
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

### Marking a day

`POST /v1/nothing-eaten` with `{"date": "2026-12-11", "today": "2026-12-31", "marked": true}` marks the day as one on which
nothing was eaten, and with `false` takes the mark off; `today` is the day on the person's device. It answers
`{"date": "2026-12-11", "nothing_eaten": true}`, also when that was so already. A day with food records or after `today`
is 400 with the words to show.

## Commands

```bash
bin/diet records                      # every saved record, target and base burn, as JSON; weights in the unit set
bin/diet records --date 2026-03-10    # those of one date
bin/diet name "Test user"             # the name in the dashboard's top bar; "" for none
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
