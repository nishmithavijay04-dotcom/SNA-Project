"""Dashboard tab: impact numbers, forecaster accuracy and optimizer evidence."""
import pandas as pd
import streamlit as st
import config as C
import state
from services import impact
from evaluation.optimizer_eval import evaluate

def render():
    st.subheader("Impact and evidence")
    f = state.model(); mt = f.metrics
    don = impact.read_donations()
    s = impact.donation_summary(don)
    st.markdown("**Food sent to partners (from your donation log)**")
    a, b, c, d = st.columns(4)
    a.metric("Batches", s["batches"]); b.metric("Food (kg)", f"{s['kg']:.1f}")
    c.metric("Meals (est.)", f"{s['meals']:.0f}"); d.metric("CO2e avoided (est., kg)", f"{s['co2e_kg']:.0f}")
    if len(don):
        st.dataframe(don.sort_values("date", ascending=False).head(10), hide_index=True)
    else:
        st.caption("No donations logged yet. Use 'Record this donation' on the Find partners tab.")

    sv = impact.forecaster_savings(mt)
    st.markdown("**Waste avoided by forecast-based planning (simulated on the held-out test period)**")
    if sv:
        e1, e2, e3 = st.columns(3)
        e1.metric("Less food wasted", f"{sv['pct']:.0f}%", help="At the same service level as the usual 'last week + 20%' plan")
        e2.metric("Servings saved", f"{sv['servings']:,.0f}")
        e3.metric("kg / CO2e kg (est.)", f"{sv['kg']:,.0f} / {sv['co2e_kg']:,.0f}")
        sq, fc = mt["sim_status_quo"], mt["sim_forecast"]
        st.caption(f"Usual plan: {sq['service']:.0%} of meals fully covered, {sq['waste']:,.0f} servings wasted. "
                   f"Forecast plan at {mt['target_service']:.0%} service: {fc['waste']:,.0f} wasted, {fc['service']:.0%} covered. "
                   "Comparing at equal service is the fair test: more buffer always means more waste.")
        st.line_chart(mt["weekly_waste"], height=220)
        st.caption("Weekly servings wasted (test period): usual plan vs forecaster.")
        tr = mt["tradeoff"].set_index("service")[["waste"]]
        st.line_chart(tr, height=200)
        st.caption("Waste vs service level for the forecaster. The usual plan sits at "
                   f"{sq['service']:.0%} service and {sq['waste']:,.0f} wasted servings.")
    st.markdown("**Forecast error by day type (test period, mean absolute error in servings)**")
    st.dataframe(pd.DataFrame(mt["by_day_type"]), hide_index=True)

    st.markdown("**Menu optimizer vs random menus**")
    if st.button("Run evaluation (10 random inventories)", key="dash_eval"):
        with st.spinner("Solving..."):
            summary, trials = evaluate(state.catalog(), pd.read_csv(C.INVENTORY_SAMPLE), trials=10)
        st.session_state["opt_eval"] = summary
    ev = st.session_state.get("opt_eval")
    if ev:
        x1, x2, x3 = st.columns(3)
        x1.metric("Near-expiry stock used", f"{ev['optimizer_near_used_pct']:.0f}%", f"{ev['optimizer_near_used_pct'] - ev['random_near_used_pct']:+.0f} pts vs random")
        x2.metric("Ingredients bought (Rs)", f"{ev['optimizer_buy_cost']:,.0f}", f"{ev['optimizer_buy_cost'] - ev['random_buy_cost']:+,.0f} vs random", delta_color="inverse")
        x3.metric("Meets nutrition target", f"{ev['optimizer_meets_nutrition_pct']:.0f}%", f"{ev['optimizer_meets_nutrition_pct'] - ev['random_meets_nutrition_pct']:+.0f} pts vs random")
        st.caption(f"Averages over {ev['trials']} random lunch inventories (450 servings). 'Random' = a random valid menu "
                   "(one staple, main and side) cooked from the same stock.")

    with st.expander("Assumptions and limits (put these in the report)"):
        st.markdown(f"""
- Demand history is **synthetic** (generic institutional kitchen); the pipeline accepts real logs unchanged.
- **The waste-reduction % depends on the random synthetic data.** Across six different random datasets during development it ranged from about 22% to 57% (mean about 43%); the figure shown is for the data currently loaded. The forecast-error gain over "same as last week" was steadier (about 34% to 46%).
- The 'usual plan' is simulated as last week's consumption + {C.STATUS_QUO_BUFFER:.0%}. Real kitchens differ.
- 1 meal = {C.MEAL_KG} kg of food and {C.CO2E_PER_KG} kg CO2e per kg of food waste are **assumed factors**; cite a source before presenting.
- Prices, nutrition values and recipe quantities are approximate seed data.
- Logged 'servings eaten' hides unmet demand when food runs out (censoring); the logs here also track a ran-out flag only in synthetic data.
- Nutrition, veg share, pot-time and labour limits are soft constraints: violations show as warnings.
""")
