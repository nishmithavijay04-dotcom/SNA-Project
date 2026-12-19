"""Chronological benchmarks using only information available before service."""
from pathlib import Path
import pandas as pd
import config as C


def school_benchmark():
    data = pd.read_csv(Path(C.BASE_DIR) / "data" / "raw" / "finland_school_waste.csv").sort_values("DATE")
    train, test = data.iloc[:-20], data.iloc[-20:]
    menu_mean = train.groupby("MENU")["PW kg"].mean()
    estimate = test.MENU.map(menu_mean).fillna(train["PW kg"].mean())
    return {"train_days": len(train), "test_days": len(test),
            "mean_mae": (test["PW kg"] - train["PW kg"].mean()).abs().mean(),
            "menu_mae": (test["PW kg"] - estimate).abs().mean(),
            "kg_per_100": 100 * data["PW kg"].sum() / data.DINERS.sum()}


def local_shift_backtest(records):
    data = pd.DataFrame(records)
    results = []
    if data.empty:
        return pd.DataFrame()
    for meal, shifts in data.sort_values("Date").groupby("Meal"):
        baseline_errors = []
        paired_errors = []
        for i in range(7, len(shifts)):
            history, row = shifts.iloc[:i], shifts.iloc[i]
            surplus = history["Unserved surplus kg"]
            actual = row["Unserved surplus kg"]
            baseline_error = abs(actual - surplus.mean())
            baseline_errors.append(baseline_error)
            expected = history["Expected diners"].sum()
            if expected > 0:
                scaled = surplus.sum() / expected * row["Expected diners"]
                paired_errors.append((baseline_error, abs(actual - scaled)))
        if baseline_errors:
            results.append({
                "Meal": meal,
                "First evaluation date": shifts.iloc[7]["Date"],
                "Last evaluation date": shifts.iloc[-1]["Date"],
                "Held-out shifts": len(baseline_errors),
                "Meal mean MAE (kg)": sum(baseline_errors) / len(baseline_errors),
                "Comparable shifts": len(paired_errors),
                "Meal mean on comparable shifts (kg)": (
                    sum(base for base, _ in paired_errors) / len(paired_errors) if paired_errors else None),
                "Expected diners MAE (kg)": (
                    sum(scaled for _, scaled in paired_errors) / len(paired_errors) if paired_errors else None),
            })
    return pd.DataFrame(results)


def paired_forecast_errors(report):
    errors = ["Meal mean absolute error kg", "Diner-scaled absolute error kg"]
    matched = report.dropna(subset=errors)
    return matched.groupby("Meal", as_index=False).agg(**{
        "Matched shifts": ("Date", "size"),
        "First shift": ("Date", "min"),
        "Last shift": ("Date", "max"),
        "Meal mean MAE (kg)": (errors[0], "mean"),
        "Diner-scaled MAE (kg)": (errors[1], "mean"),
    })
