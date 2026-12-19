"""Persistent donation plans and measured handovers."""
import math
import os
import tempfile
from datetime import datetime
from pathlib import Path
from uuid import uuid4

import pandas as pd
from filelock import FileLock
import config as C

BASE = ["date", "item", "food_type", "qty_kg", "partner"]
COLS = BASE + ["batch_id", "status", "actual_kg", "prepared_at", "updated_at", "handover_mode", "meeting_point", "agreed_time", "chilled_promptly"]
PLANNED = "Planned"
ACCEPTED = "Accepted"
DELIVERED = "Handed over"
CANCELLED = "Cancelled"
LEGACY = "Needs review"


def read_donations(path=None):
    path = Path(path or C.DONATION_LOG)
    if not path.exists():
        return pd.DataFrame(columns=COLS)
    df = pd.read_csv(path, keep_default_na=False)
    # Older records were written on plan confirmation, before a handover was recorded.
    if "batch_id" not in df:
        df["batch_id"] = [f"legacy-{i}" for i in range(len(df))]
        df["status"] = LEGACY
    df = df.reindex(columns=COLS, fill_value="")
    df["date"] = pd.to_datetime(df["date"], format="ISO8601")
    df["actual_kg"] = pd.to_numeric(df["actual_kg"], errors="coerce").astype(float)
    df["updated_at"] = df["updated_at"].astype("string")
    return df


def _write(df, path):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="", dir=path.parent,
                                     suffix=".tmp", delete=False) as temp:
        name = temp.name
    try:
        df.to_csv(name, index=False)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def clear_donations(path=None):
    path = Path(path or C.DONATION_LOG)
    with FileLock(str(path) + ".lock"):
        path.unlink(missing_ok=True)


def log_donation(record, path=None):
    """Create a plan. Repeated saves of the same batch preserve its first recipient."""
    path = Path(path or C.DONATION_LOG)
    path.parent.mkdir(parents=True, exist_ok=True)
    qty = float(record["qty_kg"])
    if not math.isfinite(qty) or qty <= 0:
        raise ValueError("Enter a positive measured surplus weight.")
    batch_id = record.get("batch_id") or str(uuid4())
    with FileLock(str(path) + ".lock"):
        df = read_donations(path)
        if batch_id in df["batch_id"].values:
            return batch_id
        row = {**record, "date": pd.Timestamp(record["date"]), "status": PLANNED, "batch_id": batch_id, "actual_kg": float("nan"),
               "updated_at": datetime.now().isoformat(timespec="seconds")}
        df.loc[len(df)] = [row.get(c, "") for c in COLS]
        _write(df, path)
    return batch_id


def update_donation(batch_id, status, actual_kg=None, path=None, *, arrangement=None):
    path = Path(path or C.DONATION_LOG)
    with FileLock(str(path) + ".lock"):
        df = read_donations(path)
        rows = df.index[df.batch_id == batch_id]
        if len(rows) != 1:
            raise ValueError("This plan no longer exists.")
        i = rows[0]
        current = df.at[i, "status"]
        transitions = {PLANNED: (ACCEPTED, CANCELLED), ACCEPTED: (DELIVERED, CANCELLED),
                       LEGACY: (ACCEPTED, DELIVERED, CANCELLED)}
        if status not in transitions.get(current, ()):
            raise ValueError(f"This plan is already marked {current.lower()}. Refresh to see its status.")
        if status == DELIVERED:
            if actual_kg is None or not math.isfinite(actual_kg) or not 0 < actual_kg <= float(df.at[i, "qty_kg"]):
                raise ValueError("Enter a handover weight above zero and within the measured batch weight.")
            df.at[i, "actual_kg"] = actual_kg
        if status == ACCEPTED:
            arrangement = arrangement or {}
            if arrangement.get("handover_mode") not in ("Kitchen delivers", "Partner collects"):
                raise ValueError("Select the agreed handover method.")
            if not str(arrangement.get("meeting_point") or "").strip():
                raise ValueError("Enter the meeting point agreed with the partner.")
            try:
                datetime.strptime(arrangement.get("agreed_time") or "", "%Y-%m-%d %H:%M")
            except (ValueError, TypeError):
                raise ValueError("Enter the agreed local date and time as YYYY-MM-DD HH:MM.") from None
            for col in ("handover_mode", "meeting_point", "agreed_time"):
                df.at[i, col] = arrangement[col]
        df.at[i, "status"] = status
        df.at[i, "updated_at"] = datetime.now().isoformat(timespec="seconds")
        _write(df, path)


def donation_summary(df):
    handed = df[df["status"] == DELIVERED]
    kg = float(pd.to_numeric(handed["actual_kg"]).sum())
    return {"batches": len(handed), "kg": kg, "meals": kg / C.MEAL_KG, "co2e_kg": kg * C.CO2E_PER_KG}
