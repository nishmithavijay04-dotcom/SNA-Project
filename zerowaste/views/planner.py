"""Menu Planner: stock with expiry status, optimizer-built menu, reasons, shopping list and cooking guide."""
from datetime import date, timedelta
from uuid import uuid4
from zipfile import BadZipFile
from dataclasses import replace
from services.market_prices import market_prices, latest_quotes
import pandas as pd
from services import kitchen_store
import streamlit as st
import config as C
from services.menu_optimizer import plan_menu
from services.recipes import compare_indb, load_inventory
from services.scaler import cooking_guide
from ui import ctx, shell
from ui.kit import show, kpi_card, table, pill, note, money, esc, icon, empty, panel
from views.dashboard import _card_head

def _sample():
    return pd.read_csv(C.INVENTORY_SAMPLE)

def stock_records(inventory, today):
    return [{"item": r.item, "quantity_kg": float(r.quantity_kg),
             "price_per_kg": float(r.price_per_kg) if pd.notna(getattr(r, "price_per_kg", None)) else None,
             "expires": (today + timedelta(days=int(r.days_to_expiry))).isoformat() if r.days_to_expiry != 9999 else None}
            for r in inventory.itertuples()]


def _status(q, d):
    if q <= 0: return pill("Out of stock", "gray", dot=True)
    if d < 0: return pill("Expired", "red", dot=True)
    if d <= C.NEAR_EXPIRY_DAYS: return pill("Expiring soon", "amber", dot=True)
    return pill("Good", "green", dot=True)

def _guide_text(plan, guide):
    out = [f"{plan['meal']} for {plan['servings']} servings", ""]
    for g in guide:
        out += [f"== {g['name']} ({g['category']}) - {g['servings']} servings ==", g["note"], "Ingredients (total / per batch):"]
        out += [f"  {i['item']}: {i['kg']} kg / {i['per_batch_kg']} kg" for i in g["ingredients"]]
        out += ["Steps:"] + [f"  {n}. {s}" for n, s in enumerate(g["steps"], 1)] + [""]
    return "\n".join(out)

def render():
    cat = ctx.catalog()
    shell.header("Menu Planner", "Turn the stock in your store room into a menu that uses near-expiry food first")
    with st.expander("Compare recipe quantities with INDB"):
        st.markdown("[Indian Nutrient Databank source workbooks](https://github.com/lindsayjaacks/Indian-Nutrient-Databank-INDB-)")
        st.caption("Compare matching ingredients in upma, poha and sambar using the published serving counts and gram weights. Confirm cooked yield with a kitchen batch before changing portions.")
        ingredients = st.file_uploader("INDB recipes.xlsx", type="xlsx")
        servings_file = st.file_uploader("INDB recipes_servingsize.xlsx", type="xlsx")
        if ingredients and servings_file:
            try:
                comparison = compare_indb(ingredients, servings_file, cat)
            except (ValueError, OSError, KeyError, BadZipFile):
                st.warning("Check that both files are readable INDB workbooks in the indicated order.")
            else:
                if comparison.empty:
                    st.info("No matching ingredient weights and serving counts found.")
                else:
                    st.dataframe(comparison.round(2), hide_index=True)
    with st.expander("Record a recipe yield trial"):
        with st.form("recipe_yield"):
            dish = st.selectbox("Trial recipe", cat.recipes.index, format_func=lambda key: cat.recipes.loc[key, "name"])
            trial = st.text_input("Kitchen batch reference", help="Use a distinct reference for each cooking trial.")
            planned = st.number_input("Planned portions", min_value=1, value=None)
            weight = st.number_input("Net cooked food weight (kg)", min_value=0.001, value=None, format="%.3f")
            portions = st.number_input("Portions produced from the whole batch", min_value=1, value=None)
            submitted = st.form_submit_button("Save measured yield")
        if submitted:
            if not trial.strip() or None in (planned, weight, portions):
                st.warning("Enter the batch reference and all three measurements.")
            else:
                record = {"Recipe": cat.recipes.loc[dish, "name"], "Batch": trial.strip(),
                          "Recorded": kitchen_store.kitchen_now().date().isoformat(), "Planned portions": planned,
                          "Cooked kg": weight, "Actual portions": portions, "Difference in portions": portions - planned,
                          "Average cooked grams per portion": round(1000 * weight / portions, 1)}
                try:
                    kitchen_store.save(f"yield:{dish}:{trial.strip().casefold()}", record, revision=0)
                except ValueError:
                    st.warning("This recipe and batch reference already have a recorded trial.")
                else:
                    st.success("Measured yield saved.")
        trials = kitchen_store.yield_trials()
        if trials:
            st.dataframe(pd.DataFrame(trials), hide_index=True)
    price_revision, prices = kitchen_store.read("market prices")
    with st.expander("Market reference prices"):
        st.link_button("Get AGMARKNET market prices", "https://data.gov.in/resource/variety-wise-daily-market-prices-data-commodity")
        st.caption("Import Karnataka quotations in rupees per quintal. For each matching ingredient the planner uses the median quote on its latest market date.")
        upload = st.file_uploader("AGMARKNET CSV (₹ per quintal)", type="csv")
        if upload is not None:
            try:
                imported = market_prices(upload, cat.prices)
                market = st.selectbox("Market", sorted(imported.market.unique()))
                quotes = latest_quotes(imported, market)
                st.dataframe(quotes, hide_index=True)
                if st.button("Use these prices (₹/kg)"):
                    kitchen_store.save("market prices", quotes, price_revision)
                    st.rerun()
            except (ValueError, UnicodeError) as err:
                st.error(str(err))
        if prices:
            st.caption("Active wholesale references, in ₹/kg")
            st.dataframe(prices, hide_index=True)
    if prices:
        cat = replace(cat, prices={**cat.prices, **{r["item"]: r["price"] for r in prices}})
    today = date.today()
    revision, record = kitchen_store.read("inventory")
    if "inventory_df" not in st.session_state or st.session_state.get("stock_day", today) != today:
        inv = _sample()
        if record is not None:
            inv = pd.DataFrame(record, columns=["item", "quantity_kg", "expires", "price_per_kg"])
            inv["days_to_expiry"] = inv.pop("expires").map(lambda x: (date.fromisoformat(x) - today).days if x else None)
        st.session_state["inventory_df"] = inv
        st.session_state["stock_revision"] = revision
    st.session_state["stock_day"] = today
    if revision != st.session_state.get("stock_revision", 0):
        st.warning("Stock has changed since this session loaded it.")
        if st.button("Reload saved stock"):
            st.session_state.pop("inventory_df", None)
            st.rerun()
        return
    inv_df = st.session_state["inventory_df"]
    if "price_per_kg" not in inv_df:
        inv_df = inv_df.assign(price_per_kg=float("nan"))
    stock = inv_df.copy(); stock["quantity_kg"] = pd.to_numeric(stock["quantity_kg"], errors="coerce").fillna(0); stock["days_to_expiry"] = pd.to_numeric(stock["days_to_expiry"], errors="coerce").fillna(9999)
    n_items = int((stock["quantity_kg"] > 0).sum()); n_soon = int(((stock["days_to_expiry"] >= 0) & (stock["days_to_expiry"] <= C.NEAR_EXPIRY_DAYS) & (stock["quantity_kg"] > 0)).sum())
    n_exp = int(((stock["days_to_expiry"] < 0) & (stock["quantity_kg"] > 0)).sum()); n_out = int((stock["quantity_kg"] <= 0).sum())
    c = st.columns(4, gap="medium")
    with c[0]: show(kpi_card("Items in stock", str(n_items), "package", "green", sub=f'<b>{stock.quantity_kg.sum():,.0f} kg</b> in total', delay=0))
    with c[1]: show(kpi_card("Expiring soon", str(n_soon), "clock", "amber", sub=f'within <b>{C.NEAR_EXPIRY_DAYS} days</b>', delay=60))
    with c[2]: show(kpi_card("Expired", str(n_exp), "circle-alert", "red", sub="ignored by the planner", delay=120))
    with c[3]: show(kpi_card("Out of stock", str(n_out), "x", "gray", sub="will be bought if needed", delay=180))
    st.write("")

    l, r = st.columns([1.5, 1], gap="medium")
    with l:
        with panel():
            show(_card_head("Stock overview", "Status is based on days to expiry from the cooking day"))
            rows = [[f'<span class="name">{esc(x.item.title())}</span>', f"{x.quantity_kg:,.1f} kg", ("–" if x.days_to_expiry > 9000 else f"{x.days_to_expiry:.0f} d"), _status(x.quantity_kg, x.days_to_expiry)]
                    for x in stock.sort_values("days_to_expiry").itertuples()]
            show(table(["Item", "Quantity", "Days left", "Status"], rows, ["", "num", "num", ""], delay_step=15))
    with r:
        with panel():
            show(_card_head("Plan the meal"))
            S = ctx.settings()
            ctx.ensure("pl_meal", "Lunch"); ctx.ensure("pl_nonveg", True); ctx.ensure("pl_pots", int(S["pots"])); ctx.ensure("pl_staff", int(S["staff"]))
            ctx.ensure("pl_window", int(S["window_min"])); ctx.ensure("pl_veg", int(S["veg_target"]))
            st.session_state.setdefault("pl_meal", "Lunch")
            meal = st.segmented_control("Meal", C.MEALS, key="pl_meal") or "Lunch"
            ctx.ensure(f"pl_servings_{meal}", int(S["headcount"]))
            servings = st.number_input("Servings to cook", min_value=20, max_value=20000, step=10, key=f"pl_servings_{meal}")
            nonveg = st.toggle("Include non-veg dishes", key="pl_nonveg")
            with st.expander("Kitchen limits"):
                k1, k2 = st.columns(2)
                pots = k1.number_input("Pots / vessels", min_value=1, max_value=50, key="pl_pots")
                staff = k2.number_input("Cooks available", min_value=1, max_value=50, key="pl_staff")
                window = k1.number_input("Cooking window (min)", min_value=30, max_value=600, step=15, key="pl_window")
                veg = k2.slider("Min veg share %", 0, 100, key="pl_veg")
            go = st.button("Plan menu", type="primary", key="pl_go", width="stretch")
    with st.expander("Edit stock (quantities, expiry days, add or remove rows)"):
        edited = st.data_editor(inv_df, num_rows="dynamic", key=f"pl_inventory_{revision}_{today}", hide_index=True, width="stretch",
                                column_config={"item": st.column_config.SelectboxColumn("Item", options=sorted(cat.prices), required=True),
                                               "price_per_kg": st.column_config.NumberColumn("Invoice ₹/kg", min_value=0.01),
                                               "quantity_kg": st.column_config.NumberColumn("Quantity (kg)", min_value=0.0),
                                               "days_to_expiry": st.column_config.NumberColumn("Days to expiry", step=1)})
        apply_stock = st.button("Apply changes to stock", key="pl_apply")
        reset_stock = st.button("Reset to sample stock", key="pl_reset")
        if apply_stock or reset_stock:
            try:
                inventory, _ = load_inventory(_sample() if reset_stock else edited, cat)
                kitchen_store.save("inventory", stock_records(inventory, today), revision)
            except (ValueError, OverflowError) as err:
                st.error(str(err))
            else:
                st.session_state.pop("inventory_df", None)
                st.session_state.pop("plan", None)
                st.rerun()

    signature = (meal, servings, nonveg, pots, staff, window, veg, edited.to_json(), today, price_revision)
    if go:
        try:
            inv, notes = load_inventory(edited, cat)
            plan = plan_menu(cat, inv, meal, int(servings), kitchen={"pots": int(pots), "staff": int(staff), "window_min": int(window), "veg_target": veg / 100}, allow_nonveg=nonveg)
            plan["id"] = str(uuid4())
            plan["input_signature"] = signature
            plan["notes"] = notes
            st.session_state["plan"] = plan
        except ValueError as e:
            st.session_state.pop("plan", None); st.error(f"Check your stock table: {e}")
    plan = st.session_state.get("plan")
    if plan and plan.get("input_signature") != signature:
        st.warning("Stock or meal settings changed. Select Plan menu to refresh the shopping list and cooking guide.")
        return
    if not plan:
        show(empty("chef-hat", "No menu yet", "Set the meal and servings, then press <b>Plan menu</b>. The planner covers demand exactly, uses near-expiry stock first and buys as little as possible."))
        return
    if plan["status"] in ("infeasible", "no_solution"):
        st.error(f"No valid menu found: {plan['reason']}"); return
    t = plan["totals"]
    st.write("")
    show(f'<div class="zw-note good"><span class="zw-ico green">{icon("circle-check")}</span><div><b>Menu ready: {plan["servings"]} servings of {esc(plan["meal"].lower())}</b>'
         f'<p>{t["dishes"]} dishes · {t["batches"]} batches · uses {plan["near_expiry"]["pct_used"]:.0f}% of your near-expiry stock.</p></div></div>')
    st.write("")
    c = st.columns(4, gap="medium")
    with c[0]: show(kpi_card("To buy", f"₹{t['buy_cost']:,.0f}", "wallet", "amber", sub="approximate Indian wholesale prices", delay=0))
    with c[1]: show(kpi_card("Near-expiry stock used", f'{plan["near_expiry"]["pct_used"]:.0f}', "leaf", "green", unit="%", sub=f'<b>{plan["near_expiry"]["used_kg"]:.1f}</b> of {plan["near_expiry"]["stock_kg"]:.1f} kg', delay=60))
    with c[2]: show(kpi_card("Calories per plate", f'{t["kcal_per_plate"]:.0f}', "flame", "red", unit="kcal", delay=120))
    with c[3]: show(kpi_card("Protein per plate", f'{t["protein_per_plate"]:.1f}', "beef", "blue", unit="g", delay=180))
    for w in plan["warnings"]:
        show('<div style="height:8px"></div>' + note("Heads up", esc(w), "warn", "triangle-alert"))
    st.write("")
    a, b = st.columns([1.7, 1], gap="medium")
    with a:
        with panel():
            show(_card_head("The menu", "Servings and batches per dish"))
            tone = {"staple": "amber", "main": "green", "side": "violet"}
            rows = [[pill(d["category"].title(), tone[d["category"]]), f'<span class="name">{esc(d["name"])}</span>', f'{d["servings"]}', f'{d["batches"]}',
                     pill("Veg", "green") if d["veg"] else pill("Non-veg", "red"), f'{d["kcal"]:.0f} kcal · {d["protein_g"]:.0f} g']
                    for d in plan["menu"]]
            show(table(["Course", "Dish", "Servings", "Batches", "Diet", "Per serving"], rows, ["", "", "num", "num", "", ""]))
    with b:
        with panel():
            show(_card_head("Why this menu"))
            for e in plan["explanations"]:
                show(f'<div style="display:flex;gap:8px;margin:8px 0;font-size:.86rem"><span style="color:#16A34A;flex:none">{icon("check", 16, 3)}</span><span>{esc(e)}</span></div>')
    ing = plan["ingredients"]; shop = ing[ing["buy_kg"] > 0][["item", "buy_kg", "price_per_kg", "buy_cost"]]
    with panel():
        h1, h2 = st.columns([3, 1.2], vertical_alignment="center")
        with h1: show(_card_head("Shopping list", "What to buy on top of your stock"))
        if len(shop):
            h2.download_button("Download CSV", shop.to_csv(index=False), "shopping_list.csv", "text/csv", key="pl_dl_shop", width="stretch")
            show(table(["Item", "Buy (kg)", "₹ / kg", "Cost (₹)"], [[esc(x.item.title()), f"{x.buy_kg:,.2f}", f"{x.price_per_kg:,.0f}", f"{x.buy_cost:,.0f}"] for x in shop.itertuples()], ["", "num", "num", "num"]))
        else:
            show(note("Nothing to buy", "Your stock covers this whole menu.", "good", "circle-check"))
    with st.expander("All ingredients: need vs stock"):
        st.dataframe(ing, hide_index=True, width="stretch")
    guide = cooking_guide(plan, cat)
    show(_card_head("Cooking guide", "Scaled ingredients, batches and steps for each dish"))
    for g in guide:
        with st.expander(f"{g['name']}  ·  {g['servings']} servings  ·  {g['batches']} batch(es)"):
            st.write(g["note"])
            st.dataframe(pd.DataFrame(g["ingredients"]).rename(columns={"item": "Ingredient", "kg": "Total (kg)", "per_batch_kg": "Per batch (kg)"}), hide_index=True, width="stretch")
            for n, s in enumerate(g["steps"], 1):
                st.markdown(f"{n}. {s}")
    st.download_button("Download full cooking guide (text)", _guide_text(plan, guide), "cooking_guide.txt", "text/plain", key="pl_dl_guide")

    with st.expander("Record cooking and update stock"):
        st.caption("Confirm the servings cooked and the quantities taken from kitchen stock. Purchased ingredients are excluded.")
        cooked_servings = st.number_input("Servings actually cooked", min_value=1, value=int(servings), key=f"actual_{plan['id']}")
        usage = ing.loc[ing.from_stock_kg > 0, ["item", "from_stock_kg"]].reset_index(drop=True)
        actual = st.data_editor(usage, disabled=["item"], hide_index=True, key=f"used_{plan['id']}",
                                column_config={"from_stock_kg": st.column_config.NumberColumn("Used from stock (kg)", min_value=0.0)})
        if st.button("Confirm cooking and deduct stock", key=f"cook_{plan['id']}"):
            try:
                inventory, _ = load_inventory(edited, cat)
                remaining = inventory.astype({"quantity_kg": float}).set_index("item")
                quantities = actual.set_index("item").from_stock_kg
                if quantities.isna().any() or (quantities < 0).any() or (quantities > remaining.loc[quantities.index, "quantity_kg"]).any():
                    raise ValueError("Each quantity must be within the available stock.")
                remaining.loc[quantities.index, "quantity_kg"] -= quantities
                receipt = {"id": plan["id"], "date": today.isoformat(), "meal": meal, "servings": cooked_servings,
                           "dishes": [dish["name"] for dish in plan["menu"]], "used_kg": quantities.to_dict()}
                kitchen_store.save("inventory", stock_records(remaining.reset_index(), today), revision, cooked=receipt)
            except ValueError as err:
                st.error(str(err))
            else:
                st.session_state.pop("inventory_df", None)
                st.session_state.pop("plan", None)
                st.session_state["_toast"] = "Cooking recorded and stock updated."
                st.rerun()
