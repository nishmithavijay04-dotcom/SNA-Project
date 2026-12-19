"""Partner directory: searchable table, colour-coded interactive map, details panel with directions."""
from datetime import date
from services import kitchen_store
import pandas as pd
import streamlit as st
from services.ngo_matcher import haversine_km, intake_label
from services.links import google_directions_url, google_place_url, osm_url
from ui import ctx, shell
from services.ngo_matcher import _txt as txt
from ui.kit import show, kpi_card, table, pill, esc, icon, kv, note, empty, panel
from ui.maps import directory_map, render_map
from views.dashboard import _card_head

LEVEL = {"no": ("Declined", "gray"), "yes": ("Confirmed", "green"), "likely": ("Reported", "amber"), "unconfirmed": ("Not confirmed", "gray")}

def render():
    p = ctx.partners().copy(); k = ctx.kitchen()
    shell.header("Partners", "Food banks, community kitchens, shelters and NGOs in Bengaluru that can receive surplus food")
    st.caption(ctx.dispatch_description(k))
    p["km"] = [haversine_km(k["lat"], k["lon"], a, b) if pd.notna(a) and pd.notna(b) else None for a, b in zip(p["latitude"], p["longitude"])]
    c = st.columns(4, gap="medium")
    with c[0]: show(kpi_card("Partners", str(len(p)), "building-2", "green", sub="from your research file", delay=0))
    with c[1]: show(kpi_card("With a location", str(int(p.latitude.notna().sum())), "map-pin", "blue", sub=f'{int(p.latitude.isna().sum())} without a map pin', delay=60))
    with c[2]: show(kpi_card("Accept surplus", str(int((p.accepts_surplus == "yes").sum())), "shield-check", "green", sub="published or partner-confirmed intake", delay=120))
    with c[3]: show(kpi_card("Reported partners", str(int((p.accepts_surplus == "likely").sum())), "badge-check", "amber", sub="redistribution partners, rules unclear", delay=180))
    st.write("")
    with panel():
        f = st.columns([2.6, 1.2, 1.2], gap="medium", vertical_alignment="bottom")
        search = f[0].text_input("Search", placeholder="Name, area or type…", key="dir_search")
        ctx.ensure("dir_level", "All")
        st.session_state.setdefault("dir_level", "All")
        if st.session_state["dir_level"] == "Confirmed":
            st.session_state["dir_level"] = "Accepts surplus"
        sort = f[1].selectbox("Sort by", ["Nearest", "Name"], key="dir_sort")
        loc_only = f[2].toggle("Only with location", key="dir_loc")
        level = st.selectbox("Surplus intake", ["All", "Accepts surplus", "Partner confirmed", "Reported", "Not confirmed", "Declined"], key="dir_level") or "All"
    d = p
    if search.strip():
        s = search.strip().lower(); d = d[d.apply(lambda r: s in f"{r['name']} {r['area']} {r['type']} {txt(r.get('service_area'))}".lower(), axis=1)]
    if level != "All":
        want = {"Accepts surplus": "yes", "Partner confirmed": "yes", "Reported": "likely",
                "Not confirmed": "unconfirmed", "Declined": "no"}[level]
        d = d[d.accepts_surplus == want]
        if level == "Partner confirmed":
            d = d[d.verified == "yes"]
    if loc_only:
        d = d[d.latitude.notna()]
    d = d.sort_values("km", na_position="last") if sort == "Nearest" else d.sort_values("name")
    if d.empty:
        show(empty("search", "No partners match", "Clear the search or change the filter.")); return
    names = list(d["name"])
    focus = st.session_state.pop("dir_focus", None)
    if focus in names:
        st.session_state["dir_selected"] = focus
    if st.session_state.get("dir_selected") not in names:
        st.session_state["dir_selected"] = names[0]
    l, r = st.columns([1.5, 1], gap="medium")
    with l:
        with panel():
            show(_card_head(f"{len(d)} partner(s)", "Nearest first uses straight-line distance from your kitchen"))
            rows = []
            for x in d.itertuples():
                lab, tone = LEVEL[x.accepts_surplus]
                if x.accepts_surplus == "yes":
                    lab = intake_label("yes", x.verified)
                rows.append([f'<span class="name">{esc(x.name)}</span><div class="zw-mini">{esc(txt(x.area) or "Bengaluru")} · {esc(txt(x.type))}</div>', esc(txt(x.phone) or "–"),
                             ("–" if x.km is None or pd.isna(x.km) else f"{x.km:.1f} km"), pill(lab, tone, dot=True)])
            show(table(["Partner", "Phone", "Distance", "Intake"], rows, ["", "", "num", ""], delay_step=15))
    with r:
        pts = [{"name": x.name, "lat": float(x.latitude), "lon": float(x.longitude), "phone": x.phone, "sub": f"{x.area} · {x.type}", "level": x.accepts_surplus, "coord_quality": x.coord_quality}
               for x in d.dropna(subset=["latitude"]).itertuples()]
        out = render_map(directory_map(k, pts, st.session_state.get("dir_selected")), key="dir_map", height=460)
        hit = ctx.consume("dir_map_tip", out["tooltip"])
        if hit in names and hit != st.session_state.get("dir_selected"):
            st.session_state["dir_selected"] = hit; st.rerun()
        show('<div class="zw-mini" style="margin-top:6px"><span style="color:#16A34A;font-weight:700">●</span> accepts surplus &nbsp; <span style="color:#F59E0B;font-weight:700">●</span> reported &nbsp; <span style="color:#94A3B8;font-weight:700">●</span> not confirmed &nbsp; <span style="color:#EF4444;font-weight:700">●</span> your kitchen. Click a pin for details.</div>')
    st.selectbox("Show full details for", names, key="dir_selected")
    x = d[d["name"] == st.session_state["dir_selected"]].iloc[0]
    lab, tone = LEVEL[x["accepts_surplus"]]
    if x["accepts_surplus"] == "yes":
        lab = intake_label("yes", x["verified"])
    with panel():
        a, b = st.columns([2.3, 1], gap="medium")
        with a:
            show(f'<div style="font-size:1.15rem;font-weight:800">{esc(x["name"])}</div><div class="zw-sub" style="margin-bottom:10px">{esc(x["type"])} {pill(lab, tone, dot=True)}</div>'
                 + kv([("Phone", esc(txt(x["phone"]) or "not listed")), ("Email", esc(txt(x["email"]) or "not listed")), ("Website", esc(txt(x["website"]) or "not listed")),
                       ("Address", esc(txt(x["address"]) or "not listed")), ("Cooked food", esc(txt(x["accepts_cooked"]) or "–")), ("Pickup", esc(txt(x["pickup"]) or "–")),
                       ("Service area", esc(txt(x.get("service_area")) or "Ask partner")),
                       ("Capacity per handover", esc(txt(x["capacity_kg"]) + " kg" if pd.notna(x["capacity_kg"]) else "Ask partner")),
                       ("Receiving hours", esc(f"{x['pickup_start']} – {x['pickup_end']}" if txt(x["pickup_start"]) and txt(x["pickup_end"]) else "Ask partner")),
                       ("Non-veg", esc(txt(x["accepts_nonveg"]) or "–")), ("Location quality", esc(x["coord_quality"] or "–"))]))
            if str(x["cooked_note"]).strip() and str(x["cooked_note"]) != "nan":
                show(f'<div class="zw-mini" style="margin-top:8px">Cooked food: {esc(x["cooked_note"])}</div>')
        with b:
            if txt(x["collection_url"]):
                st.link_button("Arrange collection", x["collection_url"], width="stretch")
            if txt(x["location_note"]):
                st.caption(txt(x["location_note"]))
                if txt(x["location_source"]):
                    st.link_button("Location source", x["location_source"])
            if pd.notna(x["latitude"]):
                if str(x["coord_quality"]).startswith("approx"):
                    st.caption("Approximate map pin. Call to confirm the receiving entrance before departure.")
                st.link_button("Directions to receiving entrance" if x["coord_quality"] == "confirmed entrance" else "Directions to approximate area", google_directions_url(k["lat"], k["lon"], x["latitude"], x["longitude"]), width="stretch")
                st.link_button("Open in Google Maps", google_place_url(x["latitude"], x["longitude"]), width="stretch")
                st.link_button("OpenStreetMap", osm_url(x["latitude"], x["longitude"]), width="stretch")
            else:
                show(note("No location on file", "Call to arrange collection or confirm a receiving address.", "warn", "triangle-alert"))
            if str(x["source_url"]).strip() and str(x["source_url"]) != "nan":
                st.link_button("Source", str(x["source_url"]), width="stretch")

    with st.expander("Record a partner check"):
        rev, checks = kitchen_store.read("partner checks")
        name = x["name"]
        with st.form(f"verify_{name}"):
            st.caption("Use details supplied directly by the partner. Confirming intake alone leaves the map pin unchanged.")
            intake = st.selectbox("Currently accepts surplus", ["yes", "no", "unconfirmed"], index=None)
            cooked = st.selectbox("Accepts cooked food", ["yes", "no", "unconfirmed"], index=None)
            pickup = st.selectbox("Offers pickup", ["yes", "no", "unconfirmed"], index=None)
            service_area = st.text_input("Confirmed neighbourhoods served (optional)", value=txt(x.get("service_area")))
            nonveg = st.selectbox("Accepts non-vegetarian food (optional)", ["yes", "no", "unknown"], index=None)
            capacity = st.number_input("Confirmed capacity (kg, optional)", value=None, min_value=0.1)
            opening = st.time_input("Start of receiving window (optional)", value=None)
            closing = st.time_input("End of receiving window (optional)", value=None)
            note_text = st.text_input("Contact role and confirmation details")
            la, lo = st.columns(2)
            lat = la.number_input("Confirmed entrance latitude (optional)", value=None, min_value=-90.0, max_value=90.0, format="%.6f")
            lon = lo.number_input("Confirmed entrance longitude (optional)", value=None, min_value=-180.0, max_value=180.0, format="%.6f")
            withdrawn = st.multiselect("Details the partner can no longer confirm", ["Receiving entrance", "Receiving hours", "Capacity"])
            if st.form_submit_button("Save partner check"):
                if None in (intake, cooked, pickup) or not note_text.strip() or ((lat is None) != (lon is None)) or ((opening is None) != (closing is None)):
                    st.error("Complete the intake and pickup fields, enter the confirmation details, and enter coordinates and receiving hours in pairs.")
                elif (("Receiving entrance" in withdrawn and lat is not None)
                      or ("Receiving hours" in withdrawn and opening is not None)
                      or ("Capacity" in withdrawn and capacity is not None)):
                    st.error("Choose either a replacement value or withdrawal for each detail.")
                else:
                    check = dict((checks or {}).get(name, {}))
                    check.update(accepts_surplus=intake, accepts_cooked=cooked, pickup=pickup, last_checked=date.today().isoformat(),
                                 verified="yes", verification_details=note_text.strip())
                    if service_area.strip():
                        check["service_area"] = service_area.strip()
                    if nonveg is not None:
                        check["accepts_nonveg"] = nonveg
                    if capacity is not None:
                        check["capacity_kg"] = capacity
                    if opening is not None:
                        check.update(pickup_start=opening.strftime("%H:%M"), pickup_end=closing.strftime("%H:%M"))
                    if lat is not None:
                        check.update(latitude=lat, longitude=lon, coord_quality="confirmed entrance", location_note="Receiving entrance confirmed directly.")
                    if "Receiving entrance" in withdrawn:
                        check.update(latitude=None, longitude=None, coord_quality="none",
                                     location_note="Entrance withdrawn. Call the partner for a receiving location.")
                    if "Receiving hours" in withdrawn:
                        check.update(pickup_start=None, pickup_end=None)
                    if "Capacity" in withdrawn:
                        check["capacity_kg"] = None
                    try:
                        kitchen_store.save("partner checks", {**(checks or {}), name:check}, rev)
                    except ValueError:
                        st.warning("The directory changed. Reload and check the latest details.")
                    else:
                        st.rerun()
        if txt(x["last_checked"]):
            st.write(f"Last checked {x['last_checked']} · {txt(x.get('verification_details'))}")

    with st.expander("Recorded coverage by area"):
        areas = p.assign(
            area=p.area.fillna("Area unknown"),
            cooked_confirmed=(p.accepts_cooked == "yes") & (p.accepts_surplus == "yes"),
            directly_checked=p.verified == "yes",
            has_hours=p.pickup_start.notna() & p.pickup_end.notna(),
        ).groupby("area").agg(Contacts=("name", "size"), Cooked=("cooked_confirmed","sum"),
                              Checked=("directly_checked","sum"), Hours=("has_hours","sum"))
        st.caption("Recorded partner locations. Collection networks may serve additional areas. Hours counts records with a receiving window.")
        st.dataframe(areas)
