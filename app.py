"""
Rocket Turbopump Virtual Lab (AME 310 project)

Run with:   python3 -m streamlit run app.py

This file is only the user interface. All thermodynamics live in the physics/ package,
mission rules in missions.py, and drawing code in visuals.py.
"""

import base64
from pathlib import Path

import plotly.graph_objects as go
from plotly.subplots import make_subplots

import numpy as np
import pandas as pd
import streamlit as st

from physics import Inputs, solve, warnings, sweep, status_checks, overall_level
from physics import properties as PR
from physics.properties import BAR
import missions as M
import visuals as V

st.set_page_config(page_title="Rocket Turbopump Virtual Lab", layout="wide")

MODES = ["Home", "System visualization", "Free-play mode", "Mission mode", "Comparison mode",
         "Live performance dashboard", "Validation and assumptions"]

ASSETS = Path(__file__).parent / "assets"

# Every operating condition the user can set.
#   field, label, min, max, slider step, default, unit, scale, typed-value step, number format, tooltip
# scale converts the displayed value to the model value (e.g. % -> fraction).
CONTROLS = [
    ("chamber_pressure_bar", "Chamber pressure", 30.0, 220.0, 5.0, 100.0, "bar", 1.0, 1.0, "%.1f",
     "Pressure in the main combustion chamber. The pumps must deliver 1.25 × this pressure, "
     "so it sets the pump pressure rise and the pump work."),
    ("main_flow", "Main propellant mass flow", 50.0, 500.0, 10.0, 250.0, "kg/s", 1.0, 1.0, "%.1f",
     "Propellant (fuel + LOX) burned in the main chamber each second. It sets the thrust. "
     "The gas-generator bleed is pumped in addition to this flow."),
    ("turbine_inlet_temp", "Turbine inlet temperature", 600.0, 1200.0, 10.0, 900.0, "K", 1.0, 5.0, "%.0f",
     "Temperature of the gas-generator gas entering the turbine. Hotter gas gives more work per kg, "
     "but the turbine blades are limited to 1000 K."),
    ("turbine_pressure_ratio", "Turbine pressure ratio", 2.0, 40.0, 1.0, 20.0, "", 1.0, 0.5, "%.1f",
     "Turbine inlet pressure divided by outlet pressure. A higher ratio extracts more work from each kg "
     "of gas, with diminishing returns. The outlet must stay above 1 bar."),
    ("turbine_eff", "Turbine efficiency", 30, 90, 1, 60, "%", 0.01, 1, "%d",
     "Isentropic efficiency of the turbine: actual work divided by the ideal (isentropic) work."),
    ("pump_eff", "Pump efficiency", 40, 90, 1, 70, "%", 0.01, 1, "%d",
     "Isentropic efficiency of both pumps: ideal work divided by the actual shaft work they need."),
    ("mixture_ratio", "Mixture ratio O/F", 2.0, 3.0, 0.1, 2.6, "", 1.0, 0.05, "%.2f",
     "Oxidizer-to-fuel mass ratio in the main chamber. It sets how the main flow splits between "
     "the LOX pump and the fuel pump."),
    ("tank_pressure_bar", "Tank pressure", 1.0, 6.0, 0.5, 3.0, "bar", 1.0, 0.1, "%.1f",
     "Pressure at the pump inlets. Below 2 bar the pumps risk cavitation."),
]
CONTROL = {c[0]: c for c in CONTROLS}


# ---------------------------------------------------------------------------
# Shared UI pieces
# ---------------------------------------------------------------------------
def _sync(src, dst):
    """Keep a slider and its number box showing the same value."""
    st.session_state[dst] = st.session_state[src]


def _reset(keys, value):
    for k in keys:
        st.session_state[k] = value


def _reset_all(prefix):
    for c in CONTROLS:
        _reset((f"{prefix}_{c[0]}", f"{prefix}_{c[0]}_num"), c[5])


def _fmt(fmt, v):
    return fmt % v


def input_panel(prefix, locked=None, container=st):
    """Draw the operating-condition controls and return an Inputs object.

    Each parameter has a slider (with a tooltip), a number box for typing an exact value,
    its unit, its minimum and maximum, and a button that resets it to the default.
    `locked` = {field: model value} for inputs a mission fixes."""
    locked = locked or {}
    vals = {}
    container.button("↺ Reset all to defaults", key=f"{prefix}_reset_all", on_click=_reset_all,
                     args=(prefix,), width="stretch")
    for field, label, lo, hi, step, default, unit, scale, nstep, fmt, tip in CONTROLS:
        ks, kn = f"{prefix}_{field}", f"{prefix}_{field}_num"
        text = f"{label} ({unit})" if unit else label
        u = f" {unit}" if unit else ""
        limits = f"min {_fmt(fmt, lo)} · max {_fmt(fmt, hi)}{u}"
        if field == "pump_eff" and locked.get("pump_eff_curve"):
            container.markdown(f"**{text}** · set by the pump efficiency curve", help=tip)
            vals[field] = 0.70          # ignored: the curve sets the efficiency
            continue
        if field in locked:
            v = type(lo)(locked[field] / scale)
            container.slider(text + " · locked", lo, hi, v, step, disabled=True, key=ks + "_locked", help=tip)
            container.caption(f"Locked at {_fmt(fmt, v)}{u} by this mission")
            vals[field] = locked[field]
            continue
        if ks not in st.session_state:
            st.session_state[ks] = default
        if kn not in st.session_state:
            st.session_state[kn] = st.session_state[ks]
        container.slider(text, lo, hi, step=step, key=ks, help=tip, on_change=_sync, args=(ks, kn))
        c1, c2, c3 = container.columns([1.25, 1.35, 0.6], vertical_alignment="center", gap="small")
        c1.number_input(text + " value", min_value=lo, max_value=hi, step=nstep, key=kn, format=fmt,
                        label_visibility="collapsed", on_change=_sync, args=(kn, ks),
                        help=f"Type an exact value ({limits})")
        c2.caption(limits)
        c3.button("↺", key=ks + "_reset", help=f"Reset to default: {_fmt(fmt, default)}{u}",
                  on_click=_reset, args=((ks, kn), default))
        vals[field] = st.session_state[ks] * scale
    for field, value in locked.items():          # locks that aren't sliders (e.g. pump curve)
        if field not in vals:
            vals[field] = value
    return Inputs(**vals)


def inputs_from_state(prefix):
    """Current Inputs from the values stored by input_panel (used by the live dashboard)."""
    return Inputs(**{c[0]: st.session_state.get(f"{prefix}_{c[0]}", c[5]) * c[7] for c in CONTROLS})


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


STATUS_STYLE = {"ok": ("#16a34a", "NOMINAL"), "caution": ("#d97706", "CAUTION"),
                "fail": ("#dc2626", "LIMIT EXCEEDED")}


def status_panel(x, r, compact=False, label="System status"):
    """Green / yellow / red operating-status indicators for every limit, the model's valid
    range and the conservation checks, plus a message for anything that isn't green."""
    checks = status_checks(x, r)
    lvl = overall_level(checks)
    color, word = STATUS_STYLE[lvl]
    n_c = sum(c["level"] == "caution" for c in checks)
    n_f = sum(c["level"] == "fail" for c in checks)
    summary = "all checks green" if lvl == "ok" else f"{n_f} red · {n_c} yellow"
    html = (f'<div class="tp-status" style="border-color:{color}">'
            f'<span class="tp-dot tp-big" style="background:{color}"></span>'
            f'<b>{label}: <span style="color:{color}">{word}</span></b>'
            f'<span class="tp-sum">{summary}</span></div>')
    if not compact:
        chips = "".join(
            f'<div class="tp-chip" title="{c["message"] or "Within limits"}">'
            f'<span class="tp-dot" style="background:{STATUS_STYLE[c["level"]][0]}"></span>'
            f'<div><div class="tp-name">{c["name"]}</div>'
            f'<div class="tp-val">{c["value"]} <span class="tp-lim">({c["limit"]})</span></div></div></div>'
            for c in checks)
        html += f'<div class="tp-grid">{chips}</div>'
    st.markdown(html, unsafe_allow_html=True)
    for c in checks:
        if c["level"] == "fail":
            st.error(f"**{c['name']}:** {c['message']}", icon="🔴")
        elif c["level"] == "caution":
            st.warning(f"**{c['name']}:** {c['message']}", icon="🟡")
    return checks


STATUS_CSS = """
<style>
.tp-status{display:flex;align-items:center;gap:10px;padding:10px 14px;border:2px solid;border-radius:10px;
  margin:4px 0 8px;background:rgba(127,127,127,0.06)}
.tp-sum{margin-left:auto;opacity:.75;font-size:.9rem}
.tp-dot{display:inline-block;width:12px;height:12px;border-radius:50%;flex:none;box-shadow:0 0 6px rgba(0,0,0,.25)}
.tp-big{width:16px;height:16px}
.tp-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:8px;margin-bottom:10px}
.tp-chip{display:flex;gap:9px;align-items:flex-start;padding:8px 10px;border-radius:9px;background:rgba(127,127,127,0.08)}
.tp-chip .tp-dot{margin-top:4px}
.tp-name{font-size:.85rem;font-weight:600}
.tp-val{font-size:.85rem;font-variant-numeric:tabular-nums}
.tp-lim{opacity:.6}
[data-testid="stSidebar"][aria-expanded="true"]{min-width:340px}
</style>
"""


def state_table(r):
    rows = [dict(Station=k, **{"P (bar)": v["P"] / BAR, "T (K)": v["T"], "ṁ (kg/s)": v["m"]})
            for k, v in r["states"].items()]
    return pd.DataFrame(rows).style.format({"P (bar)": "{:.1f}", "T (K)": "{:.1f}", "ṁ (kg/s)": "{:.2f}"})


st.markdown(STATUS_CSS, unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Live performance dashboard
# ---------------------------------------------------------------------------
# The steady-state model gives the operating point the engine is heading to. The live
# readings follow it with a first-order response (time constant TAU) plus small sensor
# noise, the way real engine telemetry settles after a start or a throttle change.
DASH_DT = 0.5                 # seconds between readings
DASH_WINDOW = 60.0            # seconds of history shown
TAU = {"pc": 1.0, "flow": 0.8, "t_turb": 1.5, "pump": 0.8, "thrust": 1.0, "gg": 0.8}
DASH_OFF = {"pc": PR.P_AMBIENT_BAR, "flow": 0.0, "t_turb": 300.0, "pump": 0.0, "thrust": 0.0, "gg": 0.0}


def _dash_targets(x, r, running):
    if not running or r is None:
        return dict(DASH_OFF)
    return {"pc": x.chamber_pressure_bar, "flow": r["m_total"], "t_turb": x.turbine_inlet_temp,
            "pump": r["w_pumps"] / 1e6, "thrust": r["thrust"] / 1e3, "gg": r["m_gg"]}


def _dash_step(x, r, running):
    d = st.session_state.setdefault("dash", {"t": 0.0, "y": dict(DASH_OFF), "hist": []})
    target = _dash_targets(x, r, running)
    rng = np.random.default_rng()
    d["t"] += DASH_DT
    for k, tgt in target.items():
        d["y"][k] += (tgt - d["y"][k]) * (1.0 - np.exp(-DASH_DT / TAU[k]))
    reading = {k: v * (1.0 + 0.004 * rng.standard_normal()) if v > 0 else v for k, v in d["y"].items()}
    reading["t"] = d["t"]
    d["hist"].append(reading)
    d["hist"] = [h for h in d["hist"] if h["t"] >= d["t"] - DASH_WINDOW]
    return d


def dashboard_figure(hist):
    t = [h["t"] for h in hist]
    panels = [("pc", "Chamber pressure (bar)", V.HOT, None),
              ("flow", "Total mass flow rate (kg/s)", V.LOX, None),
              ("t_turb", "Turbine inlet temperature (K)", "#c42b1c", (PR.T_BLADE_LIMIT, "Blade limit")),
              ("pump", "Pump power (MW)", V.FUEL, None),
              ("thrust", "Thrust (kN)", "#7c3aed", None),
              ("gg", "Gas-generator flow (kg/s)", V.GRAY, None)]
    fig = make_subplots(rows=3, cols=2, subplot_titles=[p[1] for p in panels],
                        vertical_spacing=0.11, horizontal_spacing=0.08)
    for i, (k, title, color, limit) in enumerate(panels):
        row, col = i // 2 + 1, i % 2 + 1
        ys = [h[k] for h in hist]
        fig.add_trace(go.Scatter(x=t, y=ys, mode="lines", line=dict(color=color, width=2.4),
                                 hovertemplate="%{y:.2f} at %{x:.1f} s<extra></extra>"), row=row, col=col)
        if ys:
            fig.add_trace(go.Scatter(x=[t[-1]], y=[ys[-1]], mode="markers+text", text=[f"{ys[-1]:,.1f}"],
                                     textposition="middle left", marker=dict(size=9, color=color),
                                     hoverinfo="skip"), row=row, col=col)
        if limit:
            fig.add_hline(y=limit[0], line=dict(color="#dc2626", dash="dash", width=1.5),
                          annotation_text=limit[1], annotation_position="top left", row=row, col=col)
        top = max(ys + [limit[0] if limit else 0, 1e-6]) * 1.15
        fig.update_yaxes(range=[0, top], row=row, col=col)
    t_end = t[-1] if t else DASH_WINDOW
    fig.update_xaxes(range=[max(0.0, t_end - DASH_WINDOW), max(DASH_WINDOW, t_end)], title_text="Time (s)",
                     title_standoff=2)
    fig.update_layout(height=760, showlegend=False, margin=dict(l=10, r=10, t=40, b=10),
                      transition=dict(duration=0))
    return fig


@st.fragment(run_every=DASH_DT)
def live_dashboard():
    x = inputs_from_state("main")
    r, err = safe_solve(x)
    running = st.session_state.get("dash_run", True) and err is None
    d = _dash_step(x, r, running)
    y = d["y"]
    c = st.columns(5)
    c[0].metric("Chamber pressure", f"{y['pc']:.1f} bar")
    c[1].metric("Mass flow rate", f"{y['flow']:.1f} kg/s")
    c[2].metric("Turbine temperature", f"{y['t_turb']:.0f} K")
    c[3].metric("Pump power", f"{y['pump']:.2f} MW")
    c[4].metric("Thrust", f"{y['thrust']:,.0f} kN")
    settled = all(abs(y[k] - v) <= 0.01 * max(abs(v), 1.0) for k, v in _dash_targets(x, r, running).items())
    state = ("Running · steady state" if settled else "Running · settling") if running else (
        "Shut down" if settled else "Shutting down")
    st.caption(f"Engine: **{state}** · t = {d['t']:.1f} s · readings every {DASH_DT:.1f} s")
    st.plotly_chart(dashboard_figure(d["hist"]), width="stretch", key="dash_chart")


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
            ("Live performance dashboard", "Live graphs of chamber pressure, mass flow, turbine "
                                           "temperature, pump power and thrust."),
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
                   "and mass flow at its inlet and outlet. The flames, exhaust plume and spinning "
                   "rotors change with the operating conditions. **Click any component to inspect it.**")
        st.sidebar.subheader("Operating conditions")
        x = input_panel("main", container=st.sidebar)
        running = st.toggle("Run turbopump", value=True)
        r, err = safe_solve(x)
        if err:
            st.error(err)
        else:
            if running:
                metric_row(r)
                status_panel(x, r)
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
            status_panel(x, r)
            st.subheader("Parameter sweep")
            st.caption("Press ▶ Play on any chart to step through the points one at a time.")
            sweepable = {c[1]: c for c in CONTROLS}
            choice = st.selectbox("Vary this parameter (others stay at current values)",
                                  list(sweepable)[:6])
            field, label, lo, hi, step, default, unit, scale = sweepable[choice][:8]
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
            status_panel(x, r, compact=True)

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
            c1, c2 = st.columns(2)
            for col, xc, rc, name in ((c1, xa, ra, "A"), (c2, xb, rb, "B")):
                with col:
                    status_panel(xc, rc, compact=True, label=f"Case {name} status")

    # ---------------------------------------------------------------------------
    # 5. Live performance dashboard
    # ---------------------------------------------------------------------------
    elif mode == "Live performance dashboard":
        st.title("Live performance dashboard")
        st.caption("Live telemetry of the engine. Change any operating condition in the sidebar and "
                   "watch the readings move to the new operating point. The model gives the steady "
                   "operating point; the readings approach it with a first-order response "
                   "(time constants 0.8–1.5 s) and small sensor noise, like real engine telemetry.")
        st.sidebar.subheader("Operating conditions")
        x = input_panel("main", container=st.sidebar)
        r, err = safe_solve(x)
        c1, c2, _ = st.columns([1.3, 1, 3], vertical_alignment="center")
        c1.toggle("Engine running", value=True, key="dash_run")
        if c2.button("Clear graphs"):
            st.session_state.pop("dash", None)
        if err:
            st.error(err)
        else:
            status_panel(x, r, compact=True)
        live_dashboard()

    # ---------------------------------------------------------------------------
    # 6. Validation and assumptions
    # ---------------------------------------------------------------------------
    else:
        st.title("Validation and assumptions")
        st.sidebar.subheader("Operating conditions")
        x = input_panel("main", container=st.sidebar)
        r, err = safe_solve(x)
        if err:
            st.error(err)
        else:
            st.subheader("Operating status")
            status_panel(x, r)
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
