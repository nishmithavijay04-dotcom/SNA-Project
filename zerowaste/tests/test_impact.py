import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import pytest
import config as C
from services import impact

def test_donation_log_roundtrip_and_math(tmp_path):
    p = str(tmp_path / "d.csv")
    assert impact.read_donations(p).empty and impact.donation_summary(impact.read_donations(p))["kg"] == 0
    impact.log_donation({"date": "2026-10-01", "item": "pulao", "food_type": "Cooked rice / pulao / biryani", "qty_kg": 15, "partner": "A"}, p)
    impact.log_donation({"date": "2026-10-02", "item": "sambar", "food_type": "Curry / dal / sabzi / sambar", "qty_kg": 5, "partner": "B"}, p)
    df = impact.read_donations(p)
    assert len(df) == 2 and list(df.columns) == impact.COLS                         # header written once
    assert impact.donation_summary(df)["kg"] == 0
    a, b = df.batch_id
    impact.update_donation(a, impact.ACCEPTED, path=p, arrangement={"handover_mode": "Kitchen delivers", "meeting_point": "Main gate", "agreed_time": "2026-12-08 12:30"})
    impact.update_donation(a, impact.DELIVERED, 10, path=p)
    impact.update_donation(b, impact.CANCELLED, path=p)
    assert impact.donation_summary(impact.read_donations(p))["kg"] == 10


def test_legacy_plans_need_review(tmp_path):
    p = tmp_path / "old.csv"
    p.write_text("date,item,food_type,qty_kg,partner\n2025-08-10,Rice,Cooked,20,A\n")
    df = impact.read_donations(p)
    assert df.status.iloc[0] == impact.LEGACY and impact.donation_summary(df)["kg"] == 0
    impact.update_donation(df.batch_id.iloc[0], impact.DELIVERED, 20, p)
    s = impact.donation_summary(impact.read_donations(p))
    assert s == {"batches": 1, "kg": 20.0, "meals": 20 / C.MEAL_KG, "co2e_kg": 20 * C.CO2E_PER_KG}


def test_duplicate_plans_and_invalid_handovers(tmp_path):
    path = tmp_path / "donations.csv"
    record = {"batch_id": "batch-a", "date": "2026-12-06", "item": "Rice", "qty_kg": 5, "partner": "A"}
    for _ in range(2):
        impact.log_donation(record, path)
    assert len(impact.read_donations(path)) == 1
    impact.update_donation("batch-a", impact.ACCEPTED, path=path, arrangement={"handover_mode": "Kitchen delivers", "meeting_point": "Main gate", "agreed_time": "2026-12-08 12:30"})
    for weight in (0, -1, 6, float("nan")):
        with pytest.raises(ValueError):
            impact.update_donation("batch-a", impact.DELIVERED, weight, path)
    impact.update_donation("batch-a", impact.CANCELLED, path=path)
    with pytest.raises(ValueError):
        impact.update_donation("batch-a", impact.DELIVERED, 3, path)
    assert impact.donation_summary(impact.read_donations(path))["kg"] == 0
