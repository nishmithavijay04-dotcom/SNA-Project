"""Exercise ZeroWaste with the public Bengaluru synthetic fact table in a temporary log.

Source: https://github.com/Priyanka-Jyotiba/bengaluru-food-waste-analytics
Run: python scripts/check_synthetic_bengaluru.py PATH_TO_fact_food_waste.csv
"""
import argparse
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services import wastelog
from ui.charts import area_chart


def check(source):
    facts = pd.read_csv(source)
    # ZeroWaste models positive waste entries. The source also includes all-day records.
    entries = facts.loc[facts.meal_type.isin(wastelog.MEAL_ORDER) & facts.food_waste_kg.gt(0)]
    log = pd.DataFrame({
        "Date": pd.to_datetime(entries.date_key.astype(str), format="%Y%m%d"),
        "Meal": entries.meal_type,
        "Canteen_Section": entries.establishment_id,
        "Food_Category": "Unspecified",
        "Waste_Weight_kg": entries.food_waste_kg,
    })
    # Combine observations into a daily establishment/meal total. The source has no
    # ingredient-level waste prices. Zero is a test placeholder; no cost metric is tested.
    log = log.groupby(["Date", "Meal", "Canteen_Section", "Food_Category"], as_index=False).sum()
    log["Unit_Price_per_kg"] = 0
    log["Cost_Loss"] = 0
    with TemporaryDirectory() as folder:
        path = Path(folder) / "synthetic.csv"
        log.to_csv(path, index=False)
        imported = wastelog.load_log(path)
    if abs(imported.weight_kg.sum() - entries.food_waste_kg.sum()) > 0.001:
        raise ValueError("Waste weight changed during import")
    lunch = imported.loc[imported.meal == "Lunch"]
    recent = wastelog.window(lunch, days=14)
    points = wastelog.trend(recent, "Day")
    chart = area_chart(points)
    if "<svg" not in chart or abs(sum(kg for _, kg in points) - recent.weight_kg.sum()) > 0.001:
        raise ValueError("Chart does not represent filtered lunch totals")
    forecast = wastelog.expected_waste(lunch, "Lunch")
    holdout = wastelog.backtest_expected(lunch, meal="Lunch")
    if forecast["days"] < 21 or holdout["n"] == 0:
        raise ValueError("Insufficient synthetic history to exercise the forecast")
    print(f"{len(entries)} eligible source rows; {len(imported)} imported daily totals; "
          f"{len(points)} chart points; {holdout['n']} backtested synthetic lunch dates.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    check(parser.parse_args().source)
