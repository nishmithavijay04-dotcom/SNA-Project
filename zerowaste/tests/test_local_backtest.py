import pytest

from services.benchmarks import local_shift_backtest


def test_baseline_survives_zero_historical_diners_and_comparison_uses_same_dates():
    rows = [{"Date": f"2026-12-{day:02}", "Meal": "Lunch",
             "Expected diners": 0 if day <= 7 else 8,
             "Unserved surplus kg": 1 if day <= 7 else day}
            for day in range(1, 10)]
    row = local_shift_backtest(rows[::-1]).iloc[0]
    assert (row["First evaluation date"], row["Last evaluation date"]) == ("2026-12-08", "2026-12-09")
    assert (row["Held-out shifts"], row["Comparable shifts"]) == (2, 1)
    assert row["Meal mean MAE (kg)"] == pytest.approx((7 + (9 - 15 / 8)) / 2)
    assert row["Meal mean on comparable shifts (kg)"] == pytest.approx(9 - 15 / 8)
    assert row["Expected diners MAE (kg)"] == 6

def test_before_service_forecast_locks_inputs(data_files):
    from datetime import timedelta
    from services import kitchen_store as store

    today = store.kitchen_now().date()
    tomorrow = today + timedelta(days=1)
    for offset in range(7):
        day = (today - timedelta(days=offset)).isoformat()
        store.save(f"shift:{day}:Lunch", {"Date": day, "Meal": "Lunch", "Expected diners": 100,
                                         "Unserved surplus kg": 5})
    forecast = store.record_forecast(tomorrow, "Lunch", 120)
    assert forecast["Meal mean kg"] == 5 and forecast["Diner-scaled kg"] == 6
    with pytest.raises(ValueError, match="already"):
        store.record_forecast(tomorrow, "Lunch", 200)
    with pytest.raises(ValueError, match="future"):
        store.record_forecast(today, "Lunch", 120)
    with pytest.raises(ValueError, match="seven"):
        store.record_forecast(tomorrow, "Dinner", 120)
    assert store.forecasts() == [forecast]


def test_paired_forecasts_exclude_pending_and_single_method_shifts():
    import pandas as pd
    from services.benchmarks import paired_forecast_errors

    report = pd.DataFrame({
        "Meal": ["Lunch"] * 4, "Date": ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"],
        "Meal mean absolute error kg": [0, 4, 90, None],
        "Diner-scaled absolute error kg": [1, 1, None, None],
    })
    row = paired_forecast_errors(report).iloc[0]
    assert row["Matched shifts"] == 2 and row["Last shift"] == "2026-12-02"
    assert row["Meal mean MAE (kg)"] == 2 and row["Diner-scaled MAE (kg)"] == 1

def test_external_shifts_feed_benchmark_and_conflicts_roll_back(data_files):
    import pandas as pd
    from services import kitchen_store as store

    rows = [{"Date": f"2025-12-{day:02}", "Meal": "Lunch", "Expected diners": 80,
             "Meals served": 75, "Prepared kg": 30, "Unserved surplus kg": 3,
             "Prep waste kg": 1, "Plate waste kg": 2, "Handed over kg": 1}
            for day in range(1, 10)]
    data = pd.DataFrame(rows)
    assert store.import_shifts(data) == 9
    assert store.import_shifts(data) == 0
    assert local_shift_backtest(store.shifts()).iloc[0]["Held-out shifts"] == 2
    conflict = pd.DataFrame([{**rows[0], "Date": "2025-12-10"}, {**rows[0], "Meals served": 60}])
    with pytest.raises(ValueError, match="CSV row 3"):
        store.import_shifts(conflict)
    assert len(store.shifts()) == 9
