"""Made-up records to look at the dashboards with.

``uv run --frozen python -m packages.diet.tests.example <folder>`` writes two days of food,
exercise and weight, today's and yesterday's, and two scans, 90 and 3 days ago, into an
empty storage folder. Start the server with ``DIET_TRACKER_HOME=<folder>`` to see them.
"""
import argparse
import sys
from datetime import date, timedelta
from pathlib import Path

from packages.diet import dates
from packages.diet.schema import KINDS
from packages.diet.store import Records


def _food(day: str, time: str | None, type_: str, name: str, kcal: float, protein: float, fat: float, carbs: float, fiber: float,
          estimated: bool = True) -> dict:
    return {"date": day, "time": time, "name": name, "type": type_, "kcal": kcal, "protein_g": protein, "fat_g": fat,
            "carbs_g": carbs, "fiber_g": fiber, "estimated": estimated}


def write(records: Records, today: date) -> None:
    def day(back: int) -> str:
        return (today - timedelta(days=back)).isoformat()
    records.set_name("Test user")
    records.add_many("food", [_food(day(0), "08:10", "breakfast", "two boiled eggs", 155, 12.6, 10.6, 1.1, 0),
                              _food(day(0), "08:10", "breakfast", "a banana", 105, 1.3, 0.4, 27, 3.1),
                              _food(day(0), "15:30", "snack", "a protein bar", 210, 20, 7, 22, 5, estimated=False),
                              _food(day(1), None, "lunch", "a bowl of beef noodles", 650, 35, 20, 80, 4)])
    records.add_many("exercise", [
        {"date": day(0), "time": "07:00", "type": "running", "minutes": 30, "distance_km": 5,
         "note": "treadmill", "kcal": 410, "estimated": True},
        {"date": day(1), "time": None, "type": "other", "minutes": 40, "note": "yoga", "kcal": 140,
         "estimated": True}])
    records.add_many("weight", [{"date": day(0), "time": "07:30", "value": 82.4, "unit": "kg"},
                                {"date": day(1), "time": "07:30", "value": 82.9, "unit": "kg"}])
    records.add_many("scan", [
        {"date": day(90), "method": "DEXA", "unit": "kg", "total_mass": 84, "body_fat_pct": 24.8, "fat_mass": 20.8,
         "lean_mass": 60.2, "bone_mineral_content": 3, "visceral_fat": 0.9},
        {"date": day(3), "method": "DEXA", "unit": "kg", "total_mass": 82.8, "body_fat_pct": 23.1, "fat_mass": 19.1,
         "lean_mass": 60.6, "bone_mineral_content": 3.1, "visceral_fat": 0.7}])


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m packages.diet.tests.example", description=__doc__.split("\n")[0])
    parser.add_argument("folder", type=Path, help="a storage folder without records")
    records = Records(parser.parse_args(argv).folder.expanduser().absolute())
    document = records.read()
    if any(document[kind] for kind in KINDS):
        parser.error("this folder already holds records")
    today = dates.today(None)
    write(records, today)
    print(f"Wrote the example records for {today.isoformat()}.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
