from concurrent.futures import ThreadPoolExecutor
from io import StringIO
from datetime import date
import sqlite3
import pytest

from services import kitchen_store as store, wastelog
from services.market_prices import market_prices, latest_quotes
from scripts.kitchen_backup import backup, restore
from helpers import click, view


def test_cooking_survives_session_and_deducts_stock(ui):
    at = view("planner")
    click(at, "pl_go")
    plan = at.session_state["plan"]
    used = plan["ingredients"].query("from_stock_kg > 0")
    assert not used.empty
    click(at, "cook_" + plan["id"])
    rev, records = store.read("inventory")
    assert rev == 1
    assert store.read("cooked:" + plan["id"])[1]["servings"] == plan["servings"]
    fresh = view("planner")
    assert not fresh.exception
    assert fresh.session_state["stock_revision"] == 1
    assert all(r["expires"] is None or date.fromisoformat(r["expires"]) for r in records)
    with pytest.raises(ValueError):
        store.save("inventory", [], 0)


def test_local_records_backup_and_concurrent_entries(data_files):
    store.save("settings", {"headcount": 42})
    with ThreadPoolExecutor(2) as threads:
        list(threads.map(lambda kg: wastelog.append_entry("2026-12-01","Lunch","A","Rice",kg), [1.11,2.22]))
    archive = data_files / "backup.zip"
    backup(data_files, archive)
    target = data_files / "restored"
    restore(archive, target)
    assert len(wastelog.load_log(target / "waste_log.csv")) == 2602
    with sqlite3.connect(target / "kitchen.sqlite3") as db:
        assert db.execute("SELECT revision FROM records WHERE name='settings'").fetchone() == (1,)


def test_market_quotes_filter_and_convert():
    csv = StringIO("State,Market,Commodity,Arrival_Date,Modal_Price\nKarnataka,Bangalore,Tomato,01/12/2025,5000\nKarnataka,Bangalore,Tomato,02/12/2025,3000\n")
    assert latest_quotes(market_prices(csv, {"tomato"}), "Bangalore") == [
        {"item":"tomato", "price":30.0, "market":"Bangalore", "date":"2025-12-02"}]

def test_recipe_yield_trial_persists_once(ui):
    at = view("planner")
    next(w for w in at.text_input if w.label == "Kitchen batch reference").set_value("Lunch-1")
    for label, value in [("Planned portions", 24), ("Net cooked food weight (kg)", 5.0),
                         ("Portions produced from the whole batch", 20)]:
        next(w for w in at.number_input if w.label == label).set_value(value)
    def submit():
        next(w for w in at.button if w.label == "Save measured yield").click().run()
    submit()
    submit()
    rows = store.yield_trials()
    assert len(rows) == 1
    assert rows[0]["Average cooked grams per portion"] == 250
    assert rows[0]["Difference in portions"] == -4
    assert not at.exception
