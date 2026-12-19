"""Versioned local kitchen records shared by Streamlit sessions."""
from datetime import datetime, timedelta, timezone
import math
import json
import sqlite3
from contextlib import closing
from pathlib import Path
import config as C


def _connect():
    db = sqlite3.connect(Path(C.DATA_DIR) / "kitchen.sqlite3")
    db.execute("CREATE TABLE IF NOT EXISTS records (name TEXT PRIMARY KEY, revision INTEGER, value TEXT)")
    return db


def read(name):
    with closing(_connect()) as db:
        row = db.execute("SELECT revision, value FROM records WHERE name=?", (name,)).fetchone()
    return (row[0], json.loads(row[1])) if row else (0, None)


def save(name, value, revision=None, *, cooked=None):
    with closing(_connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT revision FROM records WHERE name=?", (name,)).fetchone()
        current = row[0] if row else 0
        if revision is not None and current != revision:
            raise ValueError("Stock changed in another session. Reload saved stock and apply your edits again.")
        db.execute("INSERT OR REPLACE INTO records VALUES (?, ?, ?)", (name, current + 1, json.dumps(value, allow_nan=False)))
        if cooked is not None:
            db.execute("INSERT INTO records VALUES (?, 1, ?)", ("cooked:" + cooked["id"], json.dumps(cooked, allow_nan=False)))
        return current + 1

def _records(prefix):
    with closing(_connect()) as db:
        rows = db.execute("SELECT value FROM records WHERE name LIKE ? ORDER BY name DESC", (prefix + ":%",)).fetchall()
    return [json.loads(row[0]) for row in rows]

def shifts():
    return _records("shift")


def yield_trials():
    return _records("yield")


def forecasts():
    return _records("forecast")


def kitchen_now():
    return datetime.now(timezone(timedelta(hours=5, minutes=30)))


def record_forecast(day, meal, diners):
    if meal not in ("Breakfast", "Lunch", "Dinner") or not isinstance(diners, int) or diners < 0:
        raise ValueError("Choose a meal and enter the expected diner count.")
    key = f"{day.isoformat()}:{meal}"
    with closing(_connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        now = kitchen_now()
        if day <= now.date():
            raise ValueError("Choose a future service date in Bengaluru.")
        if db.execute("SELECT 1 FROM records WHERE name IN (?, ?)", ("forecast:" + key, "shift:" + key)).fetchone():
            raise ValueError("This meal already has a saved forecast or measurement.")
        history = [json.loads(row[0]) for row in db.execute("SELECT value FROM records WHERE name LIKE 'shift:%'")]
        history = [r for r in history if r["Meal"] == meal and r["Date"] <= now.date().isoformat()]
        if len(history) < 7:
            raise ValueError("Record at least seven measured shifts of this meal first.")
        surplus = sum(r["Unserved surplus kg"] for r in history)
        expected = sum(r["Expected diners"] for r in history)
        record = {"Date": day.isoformat(), "Meal": meal, "Saved at": now.isoformat(timespec="seconds"),
                  "Expected diners": diners, "Historical shifts": len(history),
                  "Meal mean kg": surplus / len(history),
                  "Diner-scaled kg": surplus * diners / expected if expected else None}
        db.execute("INSERT INTO records VALUES (?, 1, ?)", ("forecast:" + key, json.dumps(record, allow_nan=False)))
    return record

SHIFT_FIELDS = ("Date", "Meal", "Expected diners", "Meals served", "Prepared kg",
                "Unserved surplus kg", "Prep waste kg", "Plate waste kg", "Handed over kg")


def import_shifts(frame):
    missing = set(SHIFT_FIELDS) - set(frame.columns)
    if missing:
        raise ValueError("Missing columns: " + ", ".join(sorted(missing)))
    if frame.empty:
        raise ValueError("The file contains no shifts.")
    added = 0
    today = kitchen_now().date()
    with closing(_connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        for line, raw in enumerate(frame.to_dict("records"), start=2):
            try:
                day = datetime.strptime(str(raw["Date"]).strip(), "%Y-%m-%d").date()
                meal = str(raw["Meal"]).strip().title()
                if day > today or meal not in ("Breakfast", "Lunch", "Dinner"):
                    raise ValueError("Check the service date and meal.")
                row = {"Date": day.isoformat(), "Meal": meal}
                for field in SHIFT_FIELDS[2:]:
                    value = float(raw[field])
                    if not math.isfinite(value) or value < 0:
                        raise ValueError(f"{field} must be a finite, non-negative number.")
                    if field in ("Expected diners", "Meals served"):
                        if not value.is_integer() or (field == "Meals served" and value < 1):
                            raise ValueError(f"Invalid count for {field}.")
                        value = int(value)
                    row[field] = value
                if (row["Handed over kg"] > row["Unserved surplus kg"] or
                    row["Plate waste kg"] + row["Unserved surplus kg"] > row["Prepared kg"] + 1e-9):
                    raise ValueError("Measured weights exceed the available food.")
                key = f"shift:{day}:{meal}"
                existing = db.execute("SELECT value FROM records WHERE name=?", (key,)).fetchone()
                if existing:
                    if json.loads(existing[0]) != row:
                        raise ValueError(f"A different measurement exists for {day} {meal}.")
                    continue
                db.execute("INSERT INTO records VALUES (?, 1, ?)", (key, json.dumps(row)))
                added += 1
            except (ValueError, TypeError) as error:
                raise ValueError(f"CSV row {line}: {error}") from error
    return added
