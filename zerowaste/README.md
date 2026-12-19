# ZeroWaste Kitchen

A Streamlit web app for institutional kitchens: track and understand food waste, plan menus from near-expiry stock,
predict batch/event waste risk, and find safe, reachable partners for surplus food (with an interactive map).
Runs on your computer and opens in the browser.

## Run
    pip install -r requirements.txt
    streamlit run app.py          # opens http://localhost:8501
    pytest -q                     # service and page tests
    ZW_E2E=1 pytest tests/e2e -q  # 17 real-browser tests (needs: playwright install chromium)

## Pages
Dashboard - KPIs, trend, categories, pattern reality check, recent activity
Waste Log - filters, analytics, financial impact, honest pattern tests, entries (log new waste)
Forecast & Risk - expected waste per meal (backtested) and batch/event waste-risk predictor (what-if levers)
Menu Planner - stock with expiry status, optimizer-built menu, shopping list, cooking guide
Redistribution - weigh unserved food, find a recipient, save a plan, and record acceptance and handover. Dashboard impact uses the actual weight handed over. Earlier donation records appear under Manage handovers for review.
Partners - searchable directory with colour-coded map and details
Settings & Data - kitchen location (pick on the map), preferences, data sources and model cards

## Your data (in data/raw and data/source_partners.xlsx)
- Dataset Propely.csv: canteen waste log (new entries are appended to data/waste_log.csv; the original is never changed)
- food_wastage_data.csv: event waste records (duplicates removed) -> risk model
- bengaluru_food_redistribution_partners.xlsx -> data/partners.csv (python scripts/convert_partners.py)
Menu Planner uses reference recipes/prices (data/recipes.csv etc.): typical values, not kitchen data.

## Honest limits
- Waste per entry in the canteen log is statistically similar across meals/sections/categories/weekdays (no hotspot);
  expected waste is the plain average (best in backtest).
- Event risk model is accurate on its own dataset (CV error ~2 units vs 8.7 for guessing the average) but that data is event catering.
- Partner map positions are approximate area centres; most partners have not publicly confirmed surplus intake. Nothing is contacted.
- Safe-time windows, trip-time factors, 0.4 kg/meal and 2.5 kg CO2e/kg are assumptions in config.py.
- legacy/ holds the earlier synthetic demand forecaster (not used by the app).

## Kitchen records and benchmarks
Menu Planner saves stock with calendar expiry dates, invoice prices and cooking records. Kitchen settings, partner checks, shift measurements and selected market prices are stored locally in data/kitchen.sqlite3. Set ZW_DATA_DIR to use a separate copy of the data directory.
Run python scripts/kitchen_backup.py backup kitchen-backup.zip to snapshot the live logs and database. Run python scripts/kitchen_backup.py restore kitchen-backup.zip --into restored-records to recover them into a new directory. To use recovered records, copy them into a separate complete data directory and start the app with ZW_DATA_DIR pointing there.
In Waste Log, use Shift measurements once per date and meal. Forecast & Risk evaluates future shifts chronologically after seven earlier measurements of that meal.
The independent Finnish school benchmark uses selected columns converted to CSV from Kuusisto, Latva and Wilén (2026), Food waste dataset: secondary school in Finland 2024–2025, https://doi.org/10.5281/zenodo.20825233, licensed under CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/). The final 20 intervention days are held out.
