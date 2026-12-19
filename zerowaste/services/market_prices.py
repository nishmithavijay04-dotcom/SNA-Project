"""Read a Karnataka AGMARKNET export with modal prices quoted in INR per quintal."""
import pandas as pd


def market_prices(upload, ingredients):
    data = pd.read_csv(upload)
    data.columns = data.columns.str.strip().str.lower().str.replace(r"[^a-z0-9]+", "_", regex=True).str.strip("_")
    data = data.rename(columns={"price_date": "arrival_date", "modal_x0020_price": "modal_price"})
    required = {"state", "market", "commodity", "arrival_date", "modal_price"}
    if not required.issubset(data.columns):
        raise ValueError("Missing columns: " + ", ".join(sorted(required - set(data.columns))))
    data = data[data.state.astype(str).str.strip().str.lower() == "karnataka"].copy()
    data["item"] = data.commodity.astype(str).str.strip().str.lower()
    data["date"] = pd.to_datetime(data.arrival_date, dayfirst=True, errors="coerce", format="mixed")
    data["price"] = pd.to_numeric(data.modal_price, errors="coerce") / 100
    data = data[data["item"].isin(ingredients) & data.price.between(0, float("inf"), inclusive="neither")]
    data = data.dropna(subset=["date", "market"])
    data = data[data.date <= pd.Timestamp.today().normalize()]
    if data.empty:
        raise ValueError("No dated Karnataka prices matched a planner ingredient.")
    return data


def latest_quotes(data, market):
    quotes = []
    for item, group in data[data.market == market].groupby("item"):
        day = group.date.max()
        quotes.append({"item": item, "price": float(group.loc[group.date == day, "price"].median()),
                       "market": market, "date": day.date().isoformat()})
    return quotes
