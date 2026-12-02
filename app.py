"""
Rocket Turbopump Virtual Lab (AME 310 project)

Run with:   python3 -m streamlit run app.py

This file is only the user interface. All thermodynamics live in the physics/ package,
mission rules in missions.py, and drawing code in visuals.py.
"""

import base64
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

from physics import Inputs, solve, warnings, sweep
from physics.properties import BAR
import missions as M
import visuals as V

st.set_page_config(page_title="Rocket Turbopump Virtual Lab", layout="wide")

MODES = ["Home", "System visualization", "Free-play mode", "Mission mode", "Comparison mode",
         "Validation and assumptions"]

ASSETS = Path(__file__).parent / "assets"

# (field, label, min, max, step, default, unit, scale) ; scale converts slider value to model value
CONTROLS = [
    ("chamber_pressure_bar", "Chamber pressure", 30.0, 220.0, 5.0, 100.0, "bar", 1.0),
    ("main_flow", "Main propellant mass flow", 50.0, 500.0, 10.0, 250.0, "kg/s", 1.0),
    ("turbine_inlet_temp", "Turbine inlet temperature", 600.0, 1200.0, 10.0, 900.0, "K", 1.0),
    ("turbine_pressure_ratio", "Turbine pressure ratio", 2.0, 40.0, 1.0, 20.0, "", 1.0),
    ("turbine_eff", "Turbine efficiency", 30, 90, 1, 60, "%", 0.01),
    ("pump_eff", "Pump efficiency", 40, 90, 1, 70, "%", 0.01),
    ("mixture_ratio", "Mixture ratio O/F", 2.0, 3.0, 0.1, 2.6, "", 1.0),
    ("tank_pressure_bar", "Tank pressure", 1.0, 6.0, 0.5, 3.0, "bar", 1.0),
]


# ---------------------------------------------------------------------------
# Shared UI pieces
# ---------------------------------------------------------------------------
def input_panel(prefix, locked=None, container=st):
    """Draw sliders and return an Inputs object. `locked` = {field: model value}."""
    locked = locked or {}
    vals = {}
    for field, label, lo, hi, step, default, unit, scale in CONTROLS:
        key = f"{prefix}_{field}"
        text = f"{label} ({unit})" if unit else label
        if field == "pump_eff" and locked.get("pump_eff_curve"):
            container.caption("Pump efficiency (%) · set by the pump efficiency curve")
            vals[field] = 0.70          # ignored: the curve sets the efficiency
            continue
        if field in locked:
            v = locked[field] / scale
            container.slider(text + " · locked", lo, hi, type(lo)(v), step, disabled=True,
                             key=key + "_locked")
            vals[field] = locked[field]
        else:
            v = container.slider(text, lo, hi, default, step, key=key)
            vals[field] = v * scale
    for field, value in locked.items():          # locks that aren't sliders (e.g. pump curve)
        if field not in vals:
            vals[field] = value
    return Inputs(**vals)


def safe_solve(x):
    try:
        return solve(x), None
    except ValueError as e:
        return None, str(e)


def metric_row(r):
    c = st.columns(3) + st.columns(3)
    c[0].metric("Pump power needed", f"{r['w_pumps']/1e6:.2f} MW")
    c[1].metric("Turbine work per kg", f"{r['turbine_specific_work']/1e3:.0f} kJ/kg")
    c[2].metric("Gas-generator flow", f"{r['m_gg']:.2f} kg/s")
    c[3].metric("Propellant to GG", f"{100*r['gg_fraction']:.2f} %")
    c[4].metric("Thrust (sea level)", f"{r['thrust']/1e3:,.0f} kN")
    c[5].metric("Delivered Isp", f"{r['isp']:.1f} s")


def show_warnings(x, r):
    w = warnings(x, r)
    if w:
        for msg in w:
            st.error(msg, icon="⚠️")
    else:
        st.success("All operating limits satisfied.", icon="✅")
    return w


def state_table(r):
    rows = [dict(Station=k, **{"P (bar)": v["P"] / BAR, "T (K)": v["T"], "ṁ (kg/s)": v["m"]})
            for k, v in r["states"].items()]
    return pd.DataFrame(rows).style.format({"P (bar)": "{:.1f}", "T (K)": "{:.1f}", "ṁ (kg/s)": "{:.2f}"})


# ---------------------------------------------------------------------------
# Main menu
# ---------------------------------------------------------------------------
if "mode" not in st.session_state:
    st.session_state.mode = "Home"


def go_to(m):
    st.session_state.mode = m


mode = st.session_state.mode


def hero_image_html():
    """Use the student's own photo (assets/turbopump.png or .jpg) if present, else the drawing."""
    for name, mime in (("turbopump.png", "image/png"), ("turbopump.jpg", "image/jpeg"),
                       ("turbopump.jpeg", "image/jpeg"), ("turbopump_model.svg", "image/svg+xml")):
        p = ASSETS / name
        if p.exists():
            data = base64.b64encode(p.read_bytes()).decode()
            return (f'<img src="data:{mime};base64,{data}" alt="Rocket turbopump model" '
                    f'style="width:min(720px,100%);height:auto;border-radius:12px">')
    return ""


# Each page is drawn inside its own container. When you switch pages, Streamlit swaps
# the whole container at once, so the previous page's buttons don't linger (faded) on
# screen while the new page is still loading.
with st.container(key="page_" + mode.replace(" ", "_")):

    # Every mode except Home gets a way back to the home screen
    if mode != "Home":
        st.button("← Back to home", key="back_home", on_click=go_to, args=("Home",))

    # ---------------------------------------------------------------------------
    # 0. Home screen
    # ---------------------------------------------------------------------------
    if mode == "Home":
        st.markdown("""
<style>
.stApp, [data-testid="stHeader"] {background: #4a4d52;}
[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"],
[data-testid="stExpandSidebarButton"] {display: none !important;}
[data-testid="stMain"] p, [data-testid="stMain"] [data-testid="stCaptionContainer"] {color: #d4d6da !important;}
.home-title {text-align:center; font-size:2.8rem; line-height:1.1; font-weight:700; color:#ffffff; margin:0.4rem 0 0.3rem;}
.home-sub {text-align:center; color:#d4d6da; font-size:1.05rem; margin:0 0 1.2rem;}
.home-img {text-align:center; margin-bottom:1.6rem;}
[data-testid="stMain"] div[data-testid="stButton"] button {
    min-height:64px; background:#2f3236; color:#ffffff; border:1px solid #6b6f76; border-radius:10px;}
[data-testid="stMain"] div[data-testid="stButton"] button p {font-size:1.2rem !important; font-weight:600; color:#ffffff !important;}
[data-testid="stMain"] div[data-testid="stButton"] button:hover {border-color:#ff4f00; background:#26282b;}
</style>""", unsafe_allow_html=True)

        st.markdown('<div class="home-title">Rocket Turbopump Virtual Lab</div>', unsafe_allow_html=True)
        st.markdown('<div class="home-sub">AME 310 · Gas-generator turbopump simulator</div>',
                    unsafe_allow_html=True)
        st.markdown(f'<div class="home-img">{hero_image_html()}</div>', unsafe_allow_html=True)

        home_modes = [
            ("System visualization", "Animated diagram with pressure, temperature and mass flow "
                                     "at every component."),
            ("Free-play mode", "Change any operating condition and explore how the system responds."),
            ("Mission mode", "Engineering challenges with goals, limits and scores."),
            ("Comparison mode", "Put two operating conditions side by side."),
        ]
        _, mid, _ = st.columns([1, 3, 1])
        with mid:
            for name, desc in home_modes:
                st.button(name, key="home_" + name, on_click=go_to, args=(name,), width="stretch")
                st.caption(desc)
            st.button("Validation and assumptions", key="home_valid", on_click=go_to,
                      args=("Validation and assumptions",), width="stretch")

    # ---------------------------------------------------------------------------
    # 1. System visualization mode
    # ---------------------------------------------------------------------------
    elif mode == "System visualization":
        st.title("System visualization")
        st.caption("Animated gas-generator turbopump. Each component shows pressure, temperature "
                   "and mass flow at its inlet and outlet.")
        st.sidebar.subheader("Operating conditions")
        x = input_panel("main", container=st.sidebar)
        running = st.toggle("Run turbopump", value=True)
        r, err = safe_solve(x)
        if err:
            st.error(err)
        else:
            if running:
                metric_row(r)
                show_warnings(x, r)
            st.iframe(V.turbopump_diagram_html(r, x, running), height=830)
            if running:
                with st.expander("State-point table"):
                    st.dataframe(state_table(r), width="stretch", hide_index=True)

    # ---------------------------------------------------------------------------
    # 2. Free-play mode
    # ---------------------------------------------------------------------------
    elif mode == "Free-play mode":
        st.title("Free-play mode")
        st.caption("Change any operating condition without restrictions and see how the whole "
                   "system responds.")
        st.sidebar.subheader("Operating conditions")
        x = input_panel("main", container=st.sidebar)
        r, err = safe_solve(x)
        if err:
            st.error(err)
        else:
            metric_row(r)
            show_warnings(x, r)
            st.subheader("Parameter sweep")
            st.caption("Press ▶ Play on any chart to step through the points one at a time.")
            sweepable = {c[1]: c for c in CONTROLS}
            choice = st.selectbox("Vary this parameter (others stay at current values)",
                                  list(sweepable)[:6])
            field, label, lo, hi, step, default, unit, scale = sweepable[choice]
            xs_ui = np.linspace(lo, hi, 40)
            data = sweep(x, field, xs_ui * scale)
            cur = getattr(x, field) / scale
            xl = f"{label} ({unit})" if unit else label
            c1, c2 = st.columns(2)
            c1.plotly_chart(V.line_chart(xs_ui, 100 * data["gg_fraction"], xl, "Propellant to GG (%)",
                                         cur, 100 * r["gg_fraction"], V.GRAY), width="stretch")
            c2.plotly_chart(V.line_chart(xs_ui, data["isp"], xl, "Delivered Isp (s)",
                                         cur, r["isp"], V.FUEL), width="stretch")
            c3, c4 = st.columns(2)
            c3.plotly_chart(V.line_chart(xs_ui, data["w_pumps"] / 1e6, xl, "Pump power (MW)",
                                         cur, r["w_pumps"] / 1e6, V.LOX), width="stretch")
            c4.plotly_chart(V.line_chart(xs_ui, data["turbine_t_out"], xl, "Turbine outlet temp (K)",
                                         cur, r["turbine_t_out"], V.HOT), width="stretch")

    # ---------------------------------------------------------------------------
    # 3. Mission mode
    # ---------------------------------------------------------------------------
    elif mode == "Mission mode":
        st.title("Mission mode")
        titles = [m["title"] for m in M.MISSIONS]
        pick = st.selectbox("Choose a mission", titles)
        mission = M.MISSIONS[titles.index(pick)]
        st.info(mission["brief"])
        st.sidebar.subheader("Operating conditions")
        x = input_panel("mission_" + str(titles.index(pick)), locked=mission["locked"],
                        container=st.sidebar)
        r, err = safe_solve(x)
        if err:
            st.error(err)
        else:
            w = warnings(x, r)
            criteria, passed, score_label, score_text = M.evaluate(mission, x, r, w)
            left, right = st.columns([1, 1])
            with left:
                st.subheader("Objectives")
                for text, ok in criteria:
                    st.markdown(f"{'✅' if ok else '⬜'} {text}")
                if passed:
                    st.success("Mission complete!")
                    if st.session_state.get("last_win") != pick:
                        st.balloons()
                    st.session_state["last_win"] = pick
                else:
                    st.warning("Mission in progress: adjust the operating conditions in the sidebar.")
            with right:
                st.subheader("Engineering score")
                st.metric(score_label, score_text)
                if passed:
                    st.info("**What this shows:** " + mission["insight"])
            metric_row(r)
            for msg in w:
                st.error(msg, icon="⚠️")

            # Live charts for the investigation-style missions
            if mission["chart"] == "pump_curve":
                st.subheader("Pump efficiency curve")
                st.caption("Each point is the pump efficiency at that chamber pressure, with the "
                           "required flow held fixed. Press ▶ Play to step through the points.")
                pcs = np.arange(60, 221, 5.0)
                data = sweep(x, "chamber_pressure_bar", pcs)
                st.plotly_chart(V.line_chart(pcs, 100 * data["pump_eff_used"], "Chamber pressure (bar)",
                                             "Pump efficiency (%)", x.chamber_pressure_bar,
                                             100 * r["pump_eff_used"], V.FUEL,
                                             hline=100 * 0.798, hline_label="Target"),
                                width="stretch")
            elif mission["chart"] == "pressure_ratio":
                st.subheader("Turbine pressure ratio investigation")
                st.caption("Both charts sweep the turbine pressure ratio with everything else held at "
                           "your current values. Press ▶ Play to step through the points.")
                prs = np.arange(2, 41, 1.0)
                data = sweep(x, "turbine_pressure_ratio", prs)
                c1, c2 = st.columns(2)
                c1.plotly_chart(V.line_chart(prs, 100 * data["gg_fraction"], "Turbine pressure ratio",
                                             "Propellant to GG (%)", x.turbine_pressure_ratio,
                                             100 * r["gg_fraction"], V.GRAY), width="stretch")
                c2.plotly_chart(V.line_chart(prs, data["turbine_p_out"] / BAR, "Turbine pressure ratio",
                                             "Turbine outlet pressure (bar)", x.turbine_pressure_ratio,
                                             r["turbine_p_out"] / BAR, V.HOT, hline=M.MIN_TURB_OUT_BAR,
                                             hline_label="Minimum outlet pressure"),
                                width="stretch")

            st.iframe(V.turbopump_diagram_html(r, x, True, height=760), height=770)

    # ---------------------------------------------------------------------------
    # 4. Comparison mode
    # ---------------------------------------------------------------------------
    elif mode == "Comparison mode":
        st.title("Comparison mode")
        st.caption("Set two operating conditions side by side and compare the results.")
        ca, cb = st.columns(2)
        with ca:
            st.subheader("Case A")
            xa = input_panel("A", container=ca)
        with cb:
            st.subheader("Case B")
            xb = input_panel("B", container=cb)
        ra, ea = safe_solve(xa)
        rb, eb = safe_solve(xb)
        if ea or eb:
            st.error(ea or eb)
        else:
            rows = [
                ("Pump discharge pressure (bar)", lambda r: r["p_discharge"] / BAR, 1),
                ("Fuel pump power (MW)", lambda r: r["w_fuel_pump"] / 1e6, 2),
                ("LOX pump power (MW)", lambda r: r["w_lox_pump"] / 1e6, 2),
                ("Turbine power (MW)", lambda r: r["w_turbine"] / 1e6, 2),
                ("Turbine outlet temperature (K)", lambda r: r["turbine_t_out"], 0),
                ("Gas-generator flow (kg/s)", lambda r: r["m_gg"], 2),
                ("Propellant to GG (%)", lambda r: 100 * r["gg_fraction"], 2),
                ("Shaft speed (rpm)", lambda r: r["shaft_rpm"], 0),
                ("Thrust (kN)", lambda r: r["thrust"] / 1e3, 0),
                ("Delivered Isp (s)", lambda r: r["isp"], 1),
            ]
            df = pd.DataFrame([dict(Quantity=n, **{"Case A": round(f(ra), d), "Case B": round(f(rb), d),
                                                   "B − A": round(f(rb) - f(ra), d)})
                               for n, f, d in rows])
            st.dataframe(df, width="stretch", hide_index=True)
            st.plotly_chart(V.power_bars({"Case A": ra, "Case B": rb}), width="stretch")
            wa, wb = warnings(xa, ra), warnings(xb, rb)
            c1, c2 = st.columns(2)
            for col, w, name in ((c1, wa, "A"), (c2, wb, "B")):
                with col:
                    if w:
                        for msg in w:
                            st.error(f"Case {name}: {msg}")
                    else:
                        st.success(f"Case {name}: all limits satisfied.")

    # ---------------------------------------------------------------------------
    # 5. Validation and assumptions
    # ---------------------------------------------------------------------------
    else:
        st.title("Validation and assumptions")
        st.sidebar.subheader("Operating conditions")
        x = input_panel("main", container=st.sidebar)
        r, err = safe_solve(x)
        if err:
            st.error(err)
        else:
            st.subheader("Conservation checks (live)")
            checks = [
                ("Shaft energy balance: η_mech·W_turbine − W_pumps", r["res_energy"], r["w_pumps"], "W"),
                ("Mass balance: pumped flow − (chamber + GG flow)", r["res_mass"], r["m_total"], "kg/s"),
                ("Turbine first law: ṁ·cp·ΔT − W_turbine", r["res_turbine_first_law"], r["w_turbine"], "W"),
            ]
            st.dataframe(pd.DataFrame([dict(Check=n, Residual=f"{v:.3e} {u}",
                                            **{"Relative error": f"{abs(v)/ref:.1e}"})
                                       for n, v, ref, u in checks]),
                         width="stretch", hide_index=True)
            st.subheader("State points")
            st.dataframe(state_table(r), width="stretch", hide_index=True)
        st.subheader("Modeling assumptions")
        st.markdown("""
- Steady state, steady flow (SSSF) in every device; kinetic and potential energy changes neglected except in the nozzle.
- **Pumps:** incompressible liquids (ρ_LOX = 1141 kg/m³, ρ_RP-1 = 810 kg/m³), adiabatic, W = ṁ·ΔP/(ρ·η). Pump discharge = 1.25 × chamber pressure. Both pumps also supply the gas-generator bleed.
- **Turbine:** ideal gas, constant cp = 2.0 kJ/kg·K, γ = 1.2 (approximate fuel-rich gas-generator products), adiabatic, isentropic efficiency. Inlet pressure = 0.8 × pump discharge.
- **Shaft:** η_mech·W_turbine = W_fuel pump + W_LOX pump, with η_mech = 0.98. This balance sets the gas-generator flow.
- **Gas generator:** treated as a given hot-gas source at the chosen turbine inlet temperature (fuel-rich, O/F = 0.35). Combustion is not modeled.
- **Nozzle:** isentropic expansion from 3500 K chamber gas (γ = 1.2, R = 378 J/kg·K) to 1 bar ambient. Turbine exhaust is also expanded to 1 bar and adds a small thrust.
- **Shaft speed:** pump affinity law (ΔP ∝ N²), 20,000 rpm at a 122 bar pressure rise.
- **Limits:** turbine inlet ≤ 1000 K, shaft ≤ 36,000 rpm, tank pressure ≥ 2 bar (simple cavitation check), gas-generator share ≤ 6%.
""")
