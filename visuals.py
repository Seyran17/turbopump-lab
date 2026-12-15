"""
Visualization helpers: the animated turbopump diagram and the plots.
Uses Plotly. No physics here; everything is drawn from the results dict made by physics.solve().
"""

import base64
import io
import re
from pathlib import Path

import numpy as np
import plotly.graph_objects as go
from PIL import Image, ImageDraw

from physics.properties import BAR, T_BLADE_LIMIT

FUEL = "#2563c9"
LOX = "#0d8a8f"
HOT = "#ff4f00"
GRAY = "#8a8d93"

# Flow paths as polylines in diagram coordinates (x 0-100, y 0-100)
PATHS = {
    "fuel_feed":  ([15, 15], [94, 73], FUEL),
    "lox_feed":   ([85, 85], [94, 73], LOX),
    "fuel_main":  ([15, 15, 50], [73, 14, 14], FUEL),
    "lox_main":   ([85, 85, 50], [73, 14, 14], LOX),
    "fuel_bleed": ([15, 50], [44, 44], FUEL),
    "lox_bleed":  ([85, 50], [44, 44], LOX),
    "gg_gas":     ([50, 50], [44, 73], HOT),
    "exhaust":    ([50, 50], [73, 91], HOT),
}
# (Lines run to each component's centre; the pictures are drawn on top, so pipes
#  appear to plug into them.)

GAS_PATHS = ("gg_gas", "exhaust")   # hot gas; every other line carries liquid

COMP_DIR = Path(__file__).parent / "assets" / "components"

# Component pictures: (file, x0, y0, x1, y1)
COMPONENTS = {
    "rp1_tank":      ("rp1_tank.png", 3, 89, 27, 99),
    "lox_tank":      ("lox_tank.png", 73, 89, 97, 99),
    "fuel_pump":     ("pump.png", 5, 64, 25, 82),
    "lox_pump":      ("pump_lox.png", 75, 64, 95, 82),
    "turbine":       ("turbine.png", 37, 62, 63, 84),
    "gas_generator": ("gas_generator.png", 38, 36, 62, 52),
    "chamber":       ("chamber.png", 33, 3, 67, 24),
}

_IMG_CACHE = {}

# Where moving parts sit inside each picture, as fractions of the picture (u from the left,
# v from the top), and their radius as a fraction of the picture width.
ROTORS = {
    # pumps: the impeller is cut out of the picture as a circle centred exactly on its hub
    # (assets/components/rotor_pump*.webp) and spun about that point
    "fuel_pump": dict(comp="fuel_pump", u=433.0 / 700, v=334.5 / 603, r=124.0 / 700, squash=1.0,
                      sprite="rotor_pump.webp", dir=1),
    "lox_pump":  dict(comp="lox_pump", u=267.0 / 700, v=334.5 / 603, r=124.0 / 700, squash=1.0,
                      sprite="rotor_pump_lox.webp", dir=-1),
    # turbine: a bladed disc on the shaft axis, seen slightly from the side, with the hub,
    # shaft and bearing collar drawn back on top of it
    "turbine":   dict(comp="turbine", u=359.0 / 700, v=174.0 / 331, r=106.0 / 700, squash=0.95,
                      sprite="rotor_turbine.webp", dir=1,
                      hub=dict(sprite="turbine_hub.webp", u0=330.0 / 700, v0=130.0 / 331,
                               u1=476.0 / 700, v1=224.0 / 331)),
}
# Combustion zones inside the gas-generator and chamber pictures, and the nozzle exit
FLAME_ZONES = {
    "gg": dict(comp="gas_generator", u0=0.20, u1=0.60, v0=0.38, v1=0.66),
    "chamber": dict(comp="chamber", u0=0.15, u1=0.60, v0=0.38, v1=0.68),
}
NOZZLE_EXIT = dict(comp="chamber", u=0.875, v=0.555)


def _img_size(name):
    p = COMP_DIR / name
    try:
        with Image.open(p) as im:
            return im.size
    except OSError:
        return (700, 350)


def _data_uri(im, quality=88):
    """Encode a PIL image as a compact WebP data URI (keeps transparency, much smaller than PNG)."""
    buf = io.BytesIO()
    im.save(buf, format="WEBP", quality=quality, method=6)
    return "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode()


def _asset_uri(name):
    """A pre-made .webp sprite in assets/components as a data URI (None if missing)."""
    key = "sprite:" + name
    if key not in _IMG_CACHE:
        p = COMP_DIR / name
        _IMG_CACHE[key] = ("data:image/webp;base64," + base64.b64encode(p.read_bytes()).decode()) if p.exists() else None
    return _IMG_CACHE[key]


def _img(name):
    """Component picture as a data URI. Uses the pre-compressed .webp copy in
    assets/components (fast); falls back to compressing the .png if it's missing."""
    if name not in _IMG_CACHE:
        p = COMP_DIR / name
        webp = p.with_suffix(".webp")
        if webp.exists():
            _IMG_CACHE[name] = "data:image/webp;base64," + base64.b64encode(webp.read_bytes()).decode()
        elif p.exists():
            _IMG_CACHE[name] = _data_uri(Image.open(p))
        else:
            _IMG_CACHE[name] = None
    return _IMG_CACHE[name]



# ---------------------------------------------------------------------------
# Double-border rounded label frames (style: thick outer line, thin gap,
# inner line, light fill). Drawn at the exact pixel size of each label so the
# corners and line thickness never stretch.
# ---------------------------------------------------------------------------
PX_PER_X = 9.1          # approx. screen pixels per diagram unit (horizontal)
_FRAME_CACHE = {}


def _frame_png(w_px, h_px, scale=2):
    key = (w_px, h_px)
    if key in _FRAME_CACHE:
        return _FRAME_CACHE[key]
    W, H = w_px * scale, h_px * scale
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    r = min(H // 2, 9 * scale)
    outer, gap, inner = int(2.6 * scale), int(1.2 * scale), int(1.6 * scale)
    d.rounded_rectangle([0, 0, W - 1, H - 1], radius=r, fill=(17, 17, 17, 255))
    o = outer
    d.rounded_rectangle([o, o, W - 1 - o, H - 1 - o], radius=max(r - o, 1), fill=(255, 255, 255, 255))
    o2 = outer + gap
    d.rounded_rectangle([o2, o2, W - 1 - o2, H - 1 - o2], radius=max(r - o2, 1), fill=(17, 17, 17, 255))
    o3 = o2 + inner
    d.rounded_rectangle([o3, o3, W - 1 - o3, H - 1 - o3], radius=max(r - o3, 1), fill=(245, 245, 245, 255))
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    _FRAME_CACHE[key] = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    return _FRAME_CACHE[key]


def framed_label(fig, x, y, lines, size, anchor, px_per_y, color="#121314", align=None):
    """Add text with a double-border rounded frame behind it.

    lines   list of strings (HTML allowed); the first is usually bold
    anchor  'left', 'right' or 'center' (where x sits on the frame)
    """
    plain = [re.sub(r"<[^>]+>", "", ln) for ln in lines]
    char_w = 0.52 * size
    w_px = int(max(len(t) for t in plain) * char_w + 22)
    h_px = int(len(lines) * size * 1.32 + 18)
    w, h = w_px / PX_PER_X, h_px / px_per_y
    if anchor == "left":
        cx = x + w / 2
    elif anchor == "right":
        cx = x - w / 2
    else:
        cx = x
    fig.add_layout_image(dict(source=_frame_png(w_px, h_px), xref="x", yref="y", x=cx, y=y,
                              sizex=w, sizey=h, xanchor="center", yanchor="middle",
                              sizing="stretch", layer="above"))
    fig.add_annotation(x=cx, y=y, text="<br>".join(lines), showarrow=False,
                       xanchor="center", yanchor="middle", align=align or "center",
                       font=dict(size=size, color=color))


def _point_on_path(xs, ys, s):
    """Point at fraction s (0-1) of the total length of a polyline."""
    xs, ys = np.asarray(xs, float), np.asarray(ys, float)
    seg = np.hypot(np.diff(xs), np.diff(ys))
    total = seg.sum()
    d = (s % 1.0) * total
    for i, L in enumerate(seg):
        if d <= L or i == len(seg) - 1:
            f = d / L if L > 0 else 0
            return xs[i] + f * (xs[i + 1] - xs[i]), ys[i] + f * (ys[i + 1] - ys[i])
        d -= L
    return xs[-1], ys[-1]


def _point_and_dir(xs, ys, s):
    """Point at fraction s along a polyline plus the unit direction of travel there."""
    xs, ys = np.asarray(xs, float), np.asarray(ys, float)
    seg = np.hypot(np.diff(xs), np.diff(ys))
    d = (s % 1.0) * seg.sum()
    for i, L in enumerate(seg):
        if d <= L or i == len(seg) - 1:
            f = d / L if L > 0 else 0
            ux, uy = (xs[i + 1] - xs[i]) / L, (ys[i + 1] - ys[i]) / L
            return (xs[i] + f * (xs[i + 1] - xs[i]), ys[i] + f * (ys[i + 1] - ys[i])), (ux, uy)
        d -= L
    return (xs[-1], ys[-1]), (0.0, 1.0)


def _flow_rates(r):
    from physics.properties import GG_MIXTURE_RATIO
    s_f = 1 / (1 + GG_MIXTURE_RATIO)
    return {
        "fuel_feed": r["m_fuel_pump"], "lox_feed": r["m_lox_pump"],
        "fuel_main": r["m_main_fuel"], "lox_main": r["m_main_lox"],
        "fuel_bleed": s_f * r["m_gg"], "lox_bleed": (1 - s_f) * r["m_gg"],
        "gg_gas": r["m_gg"], "exhaust": r["m_gg"],
    }


def _state_label(st):
    return f"P {st['P']/BAR:.1f} bar<br>T {st['T']:.0f} K<br>ṁ {st['m']:.1f} kg/s"


def turbopump_diagram(r, x, running=True, n_frames=90, height=820):
    """Animated system diagram with P, T and m_dot at every component inlet and outlet."""
    fig = go.Figure()
    hot = x.turbine_inlet_temp > T_BLADE_LIMIT

    # Pipes (drawn under the component pictures): a gray pipe wall with the fluid inside.
    # Liquid lines are filled solid with propellant colour; gas lines are a faint orange haze.
    for name, (xs, ys, col) in PATHS.items():
        bleed = "bleed" in name
        wall_w, fluid_w = (10, 6) if bleed else (16, 11)
        fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", hoverinfo="skip", showlegend=False,
                                 line=dict(color="#5d6168", width=wall_w)))
        if name in GAS_PATHS:
            fluid = "rgba(255,120,40,0.35)" if running else "rgba(160,160,160,0.25)"
        else:
            fluid = col if running else "rgba(160,160,160,0.35)"
        fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", hoverinfo="skip", showlegend=False,
                                 line=dict(color=fluid, width=fluid_w), opacity=0.9))
    # Shaft linking turbine and pumps
    for xs in ([15, 50], [50, 85]):
        fig.add_trace(go.Scatter(x=xs, y=[73, 73], mode="lines", hoverinfo="skip",
                                 line=dict(color=GRAY, width=9), showlegend=False))

    # Component pictures
    for key, (fname, x0, y0, x1, y1) in COMPONENTS.items():
        im = _img(fname)
        if im is None:
            fig.add_shape(type="rect", x0=x0, y0=y0, x1=x1, y1=y1, line=dict(color=GRAY))
            continue
        fig.add_layout_image(dict(source=im, xref="x", yref="y", x=(x0 + x1) / 2, y=(y0 + y1) / 2,
                                  sizex=x1 - x0, sizey=y1 - y0, xanchor="center", yanchor="middle",
                                  sizing="contain", layer="above", opacity=1.0 if running else 0.45))
    # LOX tank picture has no label, so add one
    fig.add_annotation(x=85, y=94, text="<b>LOX</b>", showarrow=False, font=dict(size=22, color="#111"))

    # Hot-turbine outline
    if running and hot:
        for key in ("turbine", "gas_generator"):
            _, x0, y0, x1, y1 = COMPONENTS[key]
            fig.add_shape(type="rect", x0=x0, y0=y0, x1=x1, y1=y1,
                          line=dict(color="#c42b1c", width=3, dash="dot"))

    # Captions (name + key number) under each component
    on = running
    caps = [
        (15, 60.5, "Fuel pump", f"{r['w_fuel_pump']/1e6:.2f} MW in" if on else "off"),
        (85, 60.5, "LOX pump", f"{r['w_lox_pump']/1e6:.2f} MW in" if on else "off"),
        (34.5, 85.6, "Turbine", f"{r['w_turbine']/1e6:.2f} MW out · {r['shaft_rpm']:,.0f} rpm" if on else "off"),
        (50, 32.5, "Gas generator", f"{r['m_gg']:.1f} kg/s burned" if on else "off"),
        (50, 20.8, "Main chamber",
         f"{x.chamber_pressure_bar:.0f} bar · thrust {r['thrust']/1e3:,.0f} kN" if on else "off"),
        (50, 94.5, "Turbine exhaust", "dumped overboard" if on else "off"),
    ]
    px_per_y = (height - 66) / 100.0
    for cx, cy, title, sub in caps:
        red = on and hot and title in ("Turbine", "Gas generator")
        framed_label(fig, cx, cy, [f"<b>{title}</b>  {sub}"], 12, "center", px_per_y,
                     color="#c42b1c" if red else "#121314")

    # State-point labels (inlet / outlet of each component)
    if running:
        S = r["states"]
        # (label, x, y, side): each sits right beside the pipe where that stream
        # enters or leaves the component, in clear space next to the picture.
        labels = [
            ("Fuel pump inlet", 13.8, 86.4, "right"), ("Fuel pump outlet", 13.8, 53, "right"),
            ("LOX pump inlet", 86.2, 86.4, "left"), ("LOX pump outlet", 86.2, 53, "left"),
            ("Turbine inlet", 51.5, 58.3, "left"), ("Turbine outlet", 51.5, 85.6, "left"),
        ]
        for name, lx, ly, align in labels:
            st = S[name]
            framed_label(fig, lx, ly, [f"<b>{name}</b>", f"P  {st['P']/BAR:.1f} bar",
                                       f"T  {st['T']:.0f} K", f"ṁ  {st['m']:.1f} kg/s"],
                         11, align, px_per_y, color="#2a2c30", align="left")

    # Legend: liquid vs gas
    framed_label(fig, 0.8, 6, ['<span style="color:#2563c9">▬</span><span style="color:#0d8a8f">▬</span> Liquid (RP-1, LOX)',
                               '<span style="color:#ff7a28">●</span> Hot gas'],
                 11, "left", px_per_y, color="#2a2c30", align="left")

    # Animated fluid: liquid streaks slide along liquid lines, gas puffs drift and expand
    # along gas lines. Speed in each line scales with its mass flow rate.
    rates = _flow_rates(r)
    ref = {"fuel_feed": 70, "lox_feed": 180, "fuel_main": 70, "lox_main": 180,
           "fuel_bleed": 7, "lox_bleed": 3, "gg_gas": 10, "exhaust": 10}
    particle_idx_start = len(fig.data)
    rng = np.random.default_rng(7)
    puff_seed = {n: rng.uniform(0, 1, 18) for n in GAS_PATHS}

    def particles(frame):
        traces = []
        for name, (xs, ys, col) in PATHS.items():
            speed = 0.010 * np.clip(rates[name] / ref[name], 0.25, 3.0)
            if name in GAS_PATHS:
                n = 14
                seed = puff_seed[name]
                px, py, size, colr = [], [], [], []
                for k in range(n):
                    sk = (k / n + frame * speed * (0.8 + 0.4 * seed[k])) % 1.0
                    (x0, y0), (dx, dy) = _point_and_dir(xs, ys, sk)
                    wob = 0.9 * np.sin(frame * 0.35 + 6.28 * seed[k])
                    px.append(x0 - dy * wob)
                    py.append(y0 + dx * wob * 1.2)
                    grow = 1.0 + (1.6 * sk if name == "exhaust" else 0.3 * sk)
                    size.append((7 + 7 * seed[(k + 3) % n]) * grow)
                    colr.append("rgba(255,%d,40,%.2f)" % (90 + int(110 * seed[(k + 5) % n]),
                                                          0.75 - 0.4 * sk))
                traces.append(go.Scatter(x=px, y=py, mode="markers", hoverinfo="skip",
                                         showlegend=False, visible=running,
                                         marker=dict(size=size, color=colr, line=dict(width=0))))
            else:
                n = 9 if "bleed" not in name else 6
                px, py, sym = [], [], []
                for k in range(n):
                    (x0, y0), (dx, dy) = _point_and_dir(xs, ys, k / n + frame * speed)
                    px.append(x0)
                    py.append(y0)
                    sym.append("line-ew" if abs(dx) > abs(dy) else "line-ns")
                traces.append(go.Scatter(x=px, y=py, mode="markers", hoverinfo="skip",
                                         showlegend=False, visible=running,
                                         marker=dict(symbol=sym, size=16 if "bleed" not in name else 10,
                                                     line=dict(width=3, color="rgba(255,255,255,0.75)"))))
        return traces

    for t in particles(0):
        fig.add_trace(t)

    # Information the continuous (looping) animation needs, used by turbopump_diagram_html()
    fig._flow_meta = [dict(idx=particle_idx_start + i, xs=list(map(float, xs)), ys=list(map(float, ys)),
                           gas=name in GAS_PATHS, exhaust=name == "exhaust", bleed="bleed" in name,
                           speed=float(0.010 * np.clip(rates[name] / ref[name], 0.25, 3.0)),
                           seeds=[float(s) for s in puff_seed.get(name, [])])
                      for i, (name, (xs, ys, col)) in enumerate(PATHS.items())]
    fig._running = running

    # Combustion flames, exhaust plume and spinning rotors are drawn by JavaScript on a
    # canvas layered over the diagram (see _LOOP_JS). Their look depends on the operating
    # conditions passed in fig._fx.
    t_gg = (x.turbine_inlet_temp - 600.0) / 600.0          # 0 at 600 K, 1 at 1200 K
    p_c = (x.chamber_pressure_bar - 30.0) / 190.0           # 0 at 30 bar, 1 at 220 bar
    fig._fx = dict(
        running=running,
        boxes={k: dict(x0=v[1], y0=v[2], x1=v[3], y1=v[4], size=_img_size(v[0]))
               for k, v in COMPONENTS.items()},
        rotors=ROTORS, zones=FLAME_ZONES, nozzle=NOZZLE_EXIT,
        sprites={n: _asset_uri(n) for n in ("rotor_pump.webp", "rotor_pump_lox.webp",
                                             "rotor_turbine.webp", "turbine_hub.webp")},
        gg_heat=float(np.clip(t_gg, 0, 1)),
        gg_amount=float(np.clip(r["m_gg"] / 15.0, 0.25, 2.0)),
        ch_heat=float(np.clip(p_c, 0, 1)),
        ch_amount=float(np.clip(x.main_flow / 250.0, 0.3, 2.0)),
        plume_len=float(np.clip(4.0 + 12.0 * r["thrust"] / 1.5e6, 4.0, 17.0)),
        diamonds=int(np.clip(round(1 + np.log(max(x.chamber_pressure_bar, 1.5)) * 0.9), 2, 6)),
        spin=float(np.clip(0.30 * r["shaft_rpm"] / 20000.0, 0.06, 0.55)),   # rad per 60 ms
        hot=bool(x.turbine_inlet_temp > T_BLADE_LIMIT),
    )

    fig.update_xaxes(visible=False, range=[0, 100], fixedrange=True)
    fig.update_yaxes(visible=False, range=[0, 100], fixedrange=True)
    fig.update_layout(height=height, margin=dict(l=10, r=10, t=12, b=10),
                      plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)")
    return fig

def line_chart(xs, ys, x_label, y_label, cur_x=None, cur_y=None, color=FUEL, hline=None,
               hline_label=None, fmt="{:.2f}", n_points=40):
    """Line chart that can be played: a marker moves from data point to data point,
    drawing the curve as it goes and showing each value.

    xs, ys        the swept data
    cur_x, cur_y  the current operating point (orange dot)
    hline         optional horizontal limit line (e.g. a constraint)
    """
    xs, ys = np.asarray(xs, float), np.asarray(ys, float)
    if len(xs) > n_points:                     # thin the data so each frame is one step
        idx = np.linspace(0, len(xs) - 1, n_points).round().astype(int)
        xs, ys = xs[idx], ys[idx]
    labels = [fmt.format(y) if np.isfinite(y) else "" for y in ys]

    fig = go.Figure()
    # 0: faint full curve with every data point marked
    fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines+markers", hoverinfo="x+y",
                             line=dict(color=color, width=2), marker=dict(size=4, color=color),
                             opacity=0.3, name=y_label))
    # 1: bold curve (drawn progressively during play)
    fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", line=dict(color=color, width=3.5),
                             hoverinfo="skip", name=y_label))
    # 2: moving point with its value
    fig.add_trace(go.Scatter(x=[xs[-1]], y=[ys[-1]], mode="markers+text", text=[""],
                             textposition="top center", textfont=dict(size=13, color=color),
                             marker=dict(size=11, color=color, line=dict(color="white", width=2)),
                             hoverinfo="skip", visible=True, name="Sweep"))
    # 3: current operating point
    if cur_x is not None:
        fig.add_trace(go.Scatter(x=[cur_x], y=[cur_y], mode="markers", name="Current",
                                 marker=dict(size=13, color=HOT, line=dict(color="white", width=2))))
    if hline is not None:
        fig.add_hline(y=hline, line=dict(color="#c42b1c", dash="dash", width=1.5),
                      annotation_text=hline_label or "", annotation_position="top left")

    fig.frames = [go.Frame(data=[go.Scatter(x=xs[:i + 1], y=ys[:i + 1]),
                                 go.Scatter(x=[xs[i]], y=[ys[i]], text=[labels[i]])],
                           traces=[1, 2], name=str(i)) for i in range(len(xs))]
    fig.update_layout(
        xaxis_title=x_label, yaxis_title=y_label, height=360, showlegend=False,
        margin=dict(l=10, r=10, t=44, b=10),
        updatemenus=[dict(type="buttons", direction="left", showactive=False, x=0, y=1.13,
                          xanchor="left", yanchor="top",
                          buttons=[dict(label="▶ Play", method="animate",
                                        args=[None, dict(frame=dict(duration=90, redraw=False),
                                                         transition=dict(duration=80, easing="linear"),
                                                         fromcurrent=False, mode="immediate")]),
                                   dict(label="❚❚", method="animate",
                                        args=[[None], dict(frame=dict(duration=0, redraw=False),
                                                           mode="immediate")])])])
    fig.update_yaxes(range=_padded_range(ys, cur_y, hline))
    return fig


def _padded_range(ys, *extra):
    vals = [v for v in list(ys) + [e for e in extra if e is not None] if np.isfinite(v)]
    lo, hi = min(vals), max(vals)
    pad = 0.12 * (hi - lo if hi > lo else abs(hi) + 1)
    return [lo - pad, hi + pad]


def power_bars(cases):
    """Grouped bars of pump and turbine power for several named cases: {name: results}."""
    names = list(cases)
    fig = go.Figure()
    fig.add_trace(go.Bar(name="Fuel pump", x=names, y=[cases[n]["w_fuel_pump"]/1e6 for n in names],
                         marker_color=FUEL))
    fig.add_trace(go.Bar(name="LOX pump", x=names, y=[cases[n]["w_lox_pump"]/1e6 for n in names],
                         marker_color=LOX))
    fig.add_trace(go.Bar(name="Turbine", x=names, y=[cases[n]["w_turbine"]/1e6 for n in names],
                         marker_color=HOT))
    fig.update_layout(barmode="group", yaxis_title="Power (MW)", height=330,
                      margin=dict(l=10, r=10, t=20, b=10), legend=dict(orientation="h", y=1.1))
    return fig


# ---------------------------------------------------------------------------
# Continuously animated diagram (no Play button): the Plotly figure is drawn in a
# small HTML page and a JavaScript loop moves the liquid streaks and gas puffs
# every 60 ms for as long as the turbopump is running.
# ---------------------------------------------------------------------------
PLOTLY_JS = "https://cdn.plot.ly/plotly-2.35.2.min.js"

_LOOP_JS = """
const gd = document.getElementById('diagram');
Plotly.newPlot(gd, FIG.data, FIG.layout, {displayModeBar: false, responsive: true, staticPlot: true});
function pd(xs, ys, s) {
  s = ((s % 1) + 1) % 1;
  const seg = []; let tot = 0;
  for (let i = 0; i < xs.length - 1; i++) { const L = Math.hypot(xs[i+1]-xs[i], ys[i+1]-ys[i]); seg.push(L); tot += L; }
  let d = s * tot;
  for (let i = 0; i < seg.length; i++) {
    if (d <= seg[i] || i === seg.length - 1) {
      const f = seg[i] > 0 ? d / seg[i] : 0, ux = (xs[i+1]-xs[i]) / seg[i], uy = (ys[i+1]-ys[i]) / seg[i];
      return [xs[i] + f*(xs[i+1]-xs[i]), ys[i] + f*(ys[i+1]-ys[i]), ux, uy];
    }
    d -= seg[i];
  }
  return [xs[xs.length-1], ys[ys.length-1], 0, 1];
}
// ---- picture geometry: where a point inside a component picture lands in data units
function geo(comp) {
  const b = FX.boxes[comp], L = gd._fullLayout._size, sx = L.w / 100, sy = L.h / 100;
  const bw = (b.x1 - b.x0) * sx, bh = (b.y1 - b.y0) * sy;
  const sc = Math.min(bw / b.size[0], bh / b.size[1]);
  const iw = b.size[0] * sc, ih = b.size[1] * sc;
  const cx = (b.x0 + b.x1) / 2 * sx, cy = (b.y0 + b.y1) / 2 * sy;
  return {sx, sy, iw, ih, left: cx - iw / 2, bottom: cy - ih / 2, L};
}
function at(comp, u, v) { const g = geo(comp); return [(g.left + u * g.iw) / g.sx, (g.bottom + (1 - v) * g.ih) / g.sy]; }
function lerp(a, b, t) { return a + (b - a) * t; }
function rnd(i) { const s = Math.sin(i * 12.9898) * 43758.5453; return s - Math.floor(s); }
function flameRGB(heat) {
  // heat 0..1: deep red -> orange -> yellow-white
  const h = Math.min(1, Math.max(0, heat));
  if (h < 0.5) { const t = h / 0.5; return [200 + 55 * t, 45 + 105 * t, 15]; }
  const t = (h - 0.5) / 0.5; return [255, 150 + 100 * t, 20 + 200 * t];
}
const cv = document.getElementById('fx'), ctx = cv.getContext('2d');
function fitCanvas() {
  const dpr = window.devicePixelRatio || 1;
  cv.width = gd.clientWidth * dpr; cv.height = gd.clientHeight * dpr;
  cv.style.width = gd.clientWidth + 'px'; cv.style.height = gd.clientHeight + 'px';
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
}
// pixel position of a point (u, v) inside a component picture
function pix(comp, u, v) {
  const g = geo(comp), L = g.L;
  return [L.l + g.left + u * g.iw, L.t + L.h - g.bottom - g.ih + v * g.ih, g];
}
function blob(x, y, r, rgb, a) {
  const gr = ctx.createRadialGradient(x, y, 0, x, y, r);
  gr.addColorStop(0, 'rgba(' + Math.round(Math.min(255, rgb[0] + 40)) + ',' + Math.round(Math.min(255, rgb[1] + 60)) + ',' + Math.round(Math.min(255, rgb[2] + 80)) + ',' + a.toFixed(3) + ')');
  gr.addColorStop(0.45, 'rgba(' + Math.round(rgb[0]) + ',' + Math.round(rgb[1]) + ',' + Math.round(rgb[2]) + ',' + (a * 0.6).toFixed(3) + ')');
  gr.addColorStop(1, 'rgba(' + Math.round(rgb[0]) + ',' + Math.round(rgb[1] * 0.5) + ',0,0)');
  ctx.fillStyle = gr; ctx.beginPath(); ctx.arc(x, y, r, 0, 6.2832); ctx.fill();
}
function flame(zone, n, heat, speed, frame, seed) {
  const z = FX.zones[zone], g = geo(z.comp);
  const H = (z.v1 - z.v0) * g.ih;
  for (let k = 0; k < n; k++) {
    const r1 = rnd(seed + k), r2 = rnd(seed + 7 * k + 3), r3 = rnd(seed + 13 * k + 5);
    const s = (((r1 + frame * speed * (0.6 + 0.8 * r2)) % 1) + 1) % 1;      // 0 at injector, 1 at exit
    const u = lerp(z.u0, z.u1, s);
    const v = lerp(z.v0, z.v1, 0.5 + (r2 - 0.5) * (0.85 - 0.45 * s) + 0.05 * Math.sin(frame * 0.4 + 9 * r3));
    const p = pix(z.comp, u, v);
    const flick = 0.7 + 0.3 * Math.sin(frame * 0.9 + 17 * r3);
    const rad = H * (0.16 + 0.14 * r3) * (1.05 - 0.35 * s) * flick;
    blob(p[0], p[1], rad, flameRGB(heat * (1 - 0.35 * s) + 0.15 * r3), (0.30 + 0.25 * heat) * flick * (1 - 0.4 * s));
  }
}
const SPRITES = {};
for (const [k, uri] of Object.entries(FX.sprites || {})) if (uri) { const im = new Image(); im.src = uri; SPRITES[k] = im; }
function ready(im) { return im && im.complete && im.naturalWidth > 0; }
function rotor(name, angle) {
  const R = FX.rotors[name], p = pix(R.comp, R.u, R.v), g = p[2], rad = R.r * g.iw, im = SPRITES[R.sprite];
  if (!ready(im)) return;
  ctx.save(); ctx.translate(p[0], p[1]); ctx.scale(R.squash, 1);
  ctx.beginPath(); ctx.arc(0, 0, rad, 0, 6.2832); ctx.clip();
  ctx.rotate(angle); ctx.drawImage(im, -rad, -rad, 2 * rad, 2 * rad);
  ctx.restore();
  if (name === 'turbine') {
    // hot gas from the gas generator lights the turbine blades from the inlet side
    ctx.save(); ctx.translate(p[0], p[1]); ctx.scale(R.squash, 1);
    ctx.beginPath(); ctx.arc(0, 0, rad, 0, 6.2832); ctx.clip();
    const gl = ctx.createLinearGradient(-rad, 0, rad * 0.4, 0), h = 0.10 + 0.18 * FX.gg_heat;
    gl.addColorStop(0, 'rgba(255,120,20,' + h.toFixed(3) + ')'); gl.addColorStop(1, 'rgba(255,120,20,0)');
    ctx.fillStyle = gl; ctx.fillRect(-rad, -rad, 2 * rad, 2 * rad); ctx.restore();
    const H = R.hub, hub = SPRITES[H.sprite];
    if (ready(hub)) {
      const a0 = pix(R.comp, H.u0, H.v0), a1 = pix(R.comp, H.u1, H.v1);
      ctx.drawImage(hub, a0[0], a0[1], a1[0] - a0[0], a1[1] - a0[1]);
    }
  }
}
function effects(frame) {
  if (!FX.running) return;
  if (cv.width !== Math.round(gd.clientWidth * (window.devicePixelRatio || 1))) fitCanvas();
  ctx.clearRect(0, 0, cv.width, cv.height);
  ctx.globalCompositeOperation = 'lighter';
  // combustion in the gas generator: colour follows the turbine inlet temperature, size the GG flow
  flame('gg', Math.round(9 + 9 * FX.gg_amount), FX.gg_heat, 0.020 * (0.6 + 0.4 * FX.gg_amount), frame, 11);
  // combustion in the main chamber: brightness follows chamber pressure, size the main flow
  flame('chamber', Math.round(10 + 12 * FX.ch_amount), 0.55 + 0.45 * FX.ch_heat, 0.024 * (0.6 + 0.4 * FX.ch_amount), frame, 31);
  // exhaust plume leaving the nozzle: its length follows the thrust
  const e = pix(FX.nozzle.comp, FX.nozzle.u, FX.nozzle.v), pg = e[2], sx = pg.sx;
  const len = FX.plume_len * sx, halfH = 0.28 * pg.ih, hot = flameRGB(0.45 + 0.5 * FX.ch_heat);
  for (let k = 0; k < 30; k++) {
    const r1 = rnd(70 + k), r2 = rnd(91 + 3 * k);
    const s = (((r1 + frame * 0.035 * (0.7 + 0.6 * r2)) % 1) + 1) % 1;
    blob(e[0] + s * len, e[1] + (r2 - 0.5) * 2 * halfH * (0.5 + 0.9 * s) + 2 * Math.sin(frame * 0.5 + 10 * r1),
         halfH * (0.45 + 0.6 * s), hot, 0.42 * (1 - s));
  }
  // shock diamonds in the plume (more at higher chamber pressure)
  for (let k = 0; k < FX.diamonds; k++) {
    const f = (k + 0.6) / (FX.diamonds + 0.5), w = halfH * (0.55 - 0.3 * f);
    const x0 = e[0] + f * len * 0.8, a = 0.55 * (1 - 0.6 * f) * (0.85 + 0.15 * Math.sin(frame * 0.8 + k));
    ctx.fillStyle = 'rgba(255,245,215,' + a.toFixed(3) + ')';
    ctx.beginPath(); ctx.moveTo(x0 - w * 1.4, e[1]); ctx.lineTo(x0, e[1] - w * 0.8);
    ctx.lineTo(x0 + w * 1.4, e[1]); ctx.lineTo(x0, e[1] + w * 0.8); ctx.closePath(); ctx.fill();
  }
  ctx.globalCompositeOperation = 'source-over';
  // turbine and pump impellers spin at a rate set by the shaft speed
  for (const name of ['turbine', 'fuel_pump', 'lox_pump']) {
    const d = FX.rotors[name].dir;
    rotor(name, frame * FX.spin * d);
  }
  // overheating: pulse a red glow on the turbine
  if (FX.hot) {
    const T = FX.rotors.turbine, p = pix('turbine', T.u, T.v), a = 0.25 + 0.2 * Math.sin(frame * 0.3);
    ctx.globalCompositeOperation = 'lighter'; blob(p[0], p[1], p[2].ih * 0.6, [255, 30, 0], a);
    ctx.globalCompositeOperation = 'source-over';
  }
}

// ---- clickable components: transparent hotspots over each picture + an info panel
function placeHotspots() {
  for (const el of document.querySelectorAll('.hot')) {
    const g = geo(el.dataset.comp), L = g.L;
    el.style.left = (L.l + g.left) + 'px';
    el.style.top = (L.t + L.h - g.bottom - g.ih) + 'px';
    el.style.width = g.iw + 'px'; el.style.height = g.ih + 'px';
  }
}
function openPanel(comp) {
  const info = INFO[comp]; if (!info) return;
  const p = document.getElementById('panel');
  p.innerHTML = info; p.style.display = 'block';
  p.querySelector('.x').onclick = () => { p.style.display = 'none'; };
}
for (const el of document.querySelectorAll('.hot')) el.onclick = () => openPanel(el.dataset.comp);
document.addEventListener('keydown', e => { if (e.key === 'Escape') document.getElementById('panel').style.display = 'none'; });
window.addEventListener('resize', () => { placeHotspots(); fitCanvas(); });
placeHotspots(); fitCanvas();

let frame = 0;
function tick() {
  frame += 1;
  const L = {x: [], y: [], 'marker.symbol': []}, Li = [];
  const G = {x: [], y: [], 'marker.size': [], 'marker.color': []}, Gi = [];
  for (const m of META) {
    if (m.gas) {
      const n = 14, px = [], py = [], sz = [], cl = [];
      for (let k = 0; k < n; k++) {
        const sd = m.seeds[k];
        const sk = (((k / n + frame * m.speed * (0.8 + 0.4 * sd)) % 1) + 1) % 1;
        const p = pd(m.xs, m.ys, sk);
        const wob = 0.9 * Math.sin(frame * 0.35 + 6.28 * sd);
        px.push(p[0] - p[3] * wob); py.push(p[1] + p[2] * wob * 1.2);
        const grow = 1 + (m.exhaust ? 1.6 * sk : 0.3 * sk);
        sz.push((7 + 7 * m.seeds[(k + 3) % n]) * grow);
        cl.push('rgba(255,' + (90 + Math.floor(110 * m.seeds[(k + 5) % n])) + ',40,' + (0.75 - 0.4 * sk).toFixed(2) + ')');
      }
      G.x.push(px); G.y.push(py); G['marker.size'].push(sz); G['marker.color'].push(cl); Gi.push(m.idx);
    } else {
      const n = m.bleed ? 6 : 9, px = [], py = [], sym = [];
      for (let k = 0; k < n; k++) {
        const p = pd(m.xs, m.ys, k / n + frame * m.speed);
        px.push(p[0]); py.push(p[1]); sym.push(Math.abs(p[2]) > Math.abs(p[3]) ? 'line-ew' : 'line-ns');
      }
      L.x.push(px); L.y.push(py); L['marker.symbol'].push(sym); Li.push(m.idx);
    }
  }
  if (Li.length) Plotly.restyle(gd, L, Li);
  if (Gi.length) Plotly.restyle(gd, G, Gi);
}
// flames, plume and rotors run on the display refresh (smooth); time is counted in
// 60 ms "frames" so speeds match the flow particles
const T0 = performance.now();
function fxLoop(now) { effects((now - T0) / 60); requestAnimationFrame(fxLoop); }
const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
if (RUNNING && !still) { setInterval(tick, 60); requestAnimationFrame(fxLoop); }
else if (RUNNING) { const draw0 = () => effects(0); draw0(); setTimeout(draw0, 300); }
"""


_PANEL_CSS = """
html,body{margin:0;background:transparent;overflow:hidden;font-family:"Source Sans Pro",Arial,sans-serif}
#wrap{position:relative}
#fx{z-index:2}.hot{z-index:3}#hint{z-index:3}
.hot{position:absolute;border-radius:12px;cursor:pointer;outline:2px dashed transparent;transition:outline-color .15s,background .15s}
.hot:hover{outline-color:#ff4f00;background:rgba(255,79,0,0.07)}
.hot:hover::after{content:"Click to inspect";position:absolute;left:50%;top:-22px;transform:translateX(-50%);
  background:#111;color:#fff;font-size:12px;padding:2px 8px;border-radius:6px;white-space:nowrap}
#panel{display:none;position:absolute;top:10px;right:10px;width:360px;max-height:calc(100% - 20px);overflow:auto;
  background:#ffffff;color:#1b1f2a;border:1px solid #d0d3d9;border-radius:12px;box-shadow:0 8px 28px rgba(0,0,0,.35);
  padding:14px 16px;font-size:13.5px;line-height:1.4;z-index:10}
#panel h3{margin:0 26px 4px 0;font-size:18px}
#panel .role{color:#3a4356;margin:0 0 10px}
#panel h4{margin:12px 0 4px;font-size:13px;text-transform:uppercase;letter-spacing:.04em;color:#e8590c}
#panel table{width:100%;border-collapse:collapse}
#panel td{padding:3px 4px;border-bottom:1px solid #eceef1}
#panel td:last-child{text-align:right;font-variant-numeric:tabular-nums;font-weight:600}
#panel .eq{background:#f2f3f5;border-radius:8px;padding:6px 8px;font-family:Menlo,Consolas,monospace;font-size:12.5px}
#panel .x{position:absolute;top:8px;right:10px;border:none;background:none;font-size:22px;cursor:pointer;color:#6b7280}
#panel .dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:5px}
#hint{position:absolute;left:12px;top:8px;font-size:12px;color:#6b7280;background:rgba(255,255,255,.8);
  padding:2px 8px;border-radius:6px}
"""

CLICKABLE = ("fuel_pump", "lox_pump", "turbine", "gas_generator", "chamber")


def _rows(pairs):
    return "<table>" + "".join(f"<tr><td>{a}</td><td>{b}</td></tr>" for a, b in pairs) + "</table>"


def _state_rows(st, label):
    return [(f"{label} pressure", f"{st['P']/BAR:.1f} bar"), (f"{label} temperature", f"{st['T']:.1f} K"),
            (f"{label} mass flow", f"{st['m']:.2f} kg/s")]


def component_info(r, x):
    """HTML for the inspection panel of each clickable component."""
    from physics import properties as pr
    S = r["states"]
    dot = lambda ok: f'<span class="dot" style="background:{"#16a34a" if ok else "#dc2626"}"></span>'
    info = {}

    def card(title, role, conditions, params, eq, note=""):
        return (f'<button class="x" title="Close">×</button><h3>{title}</h3><p class="role">{role}</p>'
                f'<h4>Operating conditions</h4>{_rows(conditions)}'
                f'<h4>Component parameters</h4>{_rows(params)}'
                f'<h4>Governing equation</h4><div class="eq">{eq}</div>'
                + (f'<p class="role" style="margin-top:8px">{note}</p>' if note else ""))

    for key, title, liquid, rho, w in (("fuel_pump", "Fuel pump (RP-1)", "RP-1 kerosene", pr.RHO_RP1, r["w_fuel_pump"]),
                                       ("lox_pump", "LOX pump", "liquid oxygen", pr.RHO_LOX, r["w_lox_pump"])):
        name = "Fuel" if key == "fuel_pump" else "LOX"
        i, o = S[f"{name} pump inlet"], S[f"{name} pump outlet"]
        info[key] = card(
            title,
            f"Centrifugal pump that raises {liquid} from tank pressure to the injector feed pressure. "
            f"It also supplies its share of the gas-generator bleed. It is driven by the turbine on a shared shaft.",
            _state_rows(i, "Inlet") + _state_rows(o, "Outlet"),
            [("Pressure rise ΔP", f"{r['dp']/BAR:.1f} bar"), ("Liquid density ρ", f"{rho:.0f} kg/m³"),
             ("Efficiency η", f"{100*r['pump_eff_used']:.1f} %"), ("Shaft power in", f"{w/1e6:.3f} MW"),
             ("Ideal (isentropic) power", f"{w*r['pump_eff_used']/1e6:.3f} MW"),
             ("Temperature rise from losses", f"{o['T']-i['T']:.2f} K"),
             ("Shaft speed", f"{r['shaft_rpm']:,.0f} rpm")],
            "W = ṁ · ΔP / (ρ · η)",
            "Incompressible, adiabatic SSSF device. The work lost to inefficiency heats the liquid slightly.")

    ti, to = S["Turbine inlet"], S["Turbine outlet"]
    info["turbine"] = card(
        "Turbine",
        "Extracts work from the hot gas-generator gas and drives both pumps through the shared shaft. "
        "The expanded gas is then dumped overboard.",
        _state_rows(ti, "Inlet") + _state_rows(to, "Outlet"),
        [("Pressure ratio P_in/P_out", f"{x.turbine_pressure_ratio:.1f}"),
         ("Isentropic efficiency", f"{100*x.turbine_eff:.0f} %"),
         ("Isentropic outlet temperature", f"{r['turbine_t_out_s']:.1f} K"),
         ("Specific work w", f"{r['turbine_specific_work']/1e3:.1f} kJ/kg"),
         ("Power output", f"{r['w_turbine']/1e6:.3f} MW"),
         ("Mechanical efficiency", f"{100*pr.MECH_EFFICIENCY:.0f} %"),
         ("Shaft speed", f"{r['shaft_rpm']:,.0f} rpm"),
         (f"{dot(x.turbine_inlet_temp <= pr.T_BLADE_LIMIT)}Blade temperature margin",
          f"{pr.T_BLADE_LIMIT - x.turbine_inlet_temp:+.0f} K")],
        "w = cp · T_in · [1 − PR^(−(γ−1)/γ)] · η_t",
        f"Ideal gas, cp = {pr.CP_GG/1000:.1f} kJ/kg·K, γ = {pr.GAMMA_GG}.")

    s_f = 1 / (1 + pr.GG_MIXTURE_RATIO)
    info["gas_generator"] = card(
        "Gas generator",
        "Small combustor that burns a fuel-rich bleed of both propellants to make the turbine's drive gas. "
        "Running fuel-rich keeps the gas cool enough for the turbine blades.",
        [("Fuel in", f"{s_f*r['m_gg']:.2f} kg/s"), ("LOX in", f"{(1-s_f)*r['m_gg']:.2f} kg/s"),
         ("Gas out (to turbine)", f"{r['m_gg']:.2f} kg/s"), ("Outlet pressure", f"{ti['P']/BAR:.1f} bar"),
         ("Outlet temperature", f"{ti['T']:.0f} K")],
        [("Mixture ratio O/F", f"{pr.GG_MIXTURE_RATIO:.2f} (fuel-rich)"),
         ("Share of pumped propellant", f"{100*r['gg_fraction']:.2f} %"),
         (f"{dot(r['gg_fraction'] <= pr.GG_FRACTION_LIMIT)}Share limit", f"{100*pr.GG_FRACTION_LIMIT:.0f} %"),
         ("Pressure vs pump discharge", f"{100*pr.GG_PRESSURE_FACTOR:.0f} %")],
        "η_mech · ṁ_GG · w = W_fuel pump + W_LOX pump",
        "The gas-generator flow is set by the shaft power balance. Its combustion chemistry is not modeled: "
        "it is treated as a hot-gas source at the chosen temperature.")

    info["chamber"] = card(
        "Main combustion chamber and nozzle",
        "Burns the main propellant flow at chamber pressure. The hot gas expands through the nozzle to make thrust.",
        [("Chamber pressure", f"{x.chamber_pressure_bar:.1f} bar"), ("Chamber temperature", f"{pr.T_CHAMBER:.0f} K"),
         ("Main propellant flow", f"{x.main_flow:.1f} kg/s"), ("Fuel / LOX", f"{r['m_main_fuel']:.1f} / {r['m_main_lox']:.1f} kg/s"),
         ("Exit pressure (ambient)", f"{pr.P_AMBIENT_BAR:.1f} bar")],
        [("Mixture ratio O/F", f"{x.mixture_ratio:.2f}"), ("Exit velocity", f"{r['v_exit']:,.0f} m/s"),
         ("Thrust (sea level)", f"{r['thrust']/1e3:,.0f} kN"), ("Delivered Isp", f"{r['isp']:.1f} s"),
         ("Ideal Isp (no GG loss)", f"{r['isp_ideal']:.1f} s"), ("Engine efficiency", f"{100*r['engine_eff']:.1f} %")],
        "v_e = √( 2γ/(γ−1) · R · T_c · [1 − (P_a/P_c)^((γ−1)/γ)] )",
        f"Isentropic nozzle expansion, γ = {pr.GAMMA_CHAMBER}, R = {pr.R_CHAMBER:.0f} J/kg·K.")
    return info


def turbopump_diagram_html(r, x, running=True, height=820):
    """HTML page with the diagram, animated continuously while the turbopump runs.
    Components are clickable: clicking one opens a panel with its details."""
    import json
    fig = turbopump_diagram(r, x, running, height=height)
    meta, run, fx = fig._flow_meta, fig._running, fig._fx
    fig_json = fig.to_json()
    info = component_info(r, x) if running else {}
    hots = "".join(f'<div class="hot" data-comp="{c}" title="Click to inspect"></div>' for c in CLICKABLE) if running else ""
    hint = '<div id="hint">Click any component to inspect it</div>' if running else ""
    return (f'<html><head><script src="{PLOTLY_JS}"></script><style>{_PANEL_CSS}</style></head>'
            f'<body><div id="wrap"><div id="diagram" style="width:100%;height:{height}px"></div>'
            f'<canvas id="fx" style="position:absolute;left:0;top:0;pointer-events:none"></canvas>'
            f'{hots}{hint}<div id="panel"></div></div><script>'
            f'const FIG = {fig_json}; const META = {json.dumps(meta)}; const FX = {json.dumps(fx)}; '
            f'const INFO = {json.dumps(info)}; '
            f'const RUNNING = {"true" if run else "false"};'
            f'{_LOOP_JS}</script></body></html>')


# ---------------------------------------------------------------------------
# Live performance dashboard (runs in the browser)
# ---------------------------------------------------------------------------
# Python sends the steady operating point the engine is heading to. The page then produces
# a reading every 0.1 s: each quantity follows its target with a first-order response
# (time constant TAU) plus a little smoothed sensor noise. Everything updates in place, so
# the charts scroll smoothly instead of being redrawn by the server. The history is kept in
# the browser tab (sessionStorage), so changing an input or the running switch continues the
# same traces.
DASH_DT = 0.1           # s between readings
DASH_WINDOW = 60.0      # s of history shown
DASH_PANELS = [
    # key, title, unit, decimals, colour, time constant (s), value when shut down
    ("pc", "Chamber pressure", "bar", 1, HOT, 1.0, 1.01325),
    ("flow", "Total mass flow rate", "kg/s", 1, LOX, 0.8, 0.0),
    ("t_turb", "Turbine inlet temperature", "K", 0, "#c42b1c", 1.5, 300.0),
    ("pump", "Pump power", "MW", 2, FUEL, 0.8, 0.0),
    ("thrust", "Thrust", "kN", 0, "#7c3aed", 1.0, 0.0),
    ("gg", "Gas-generator flow", "kg/s", 2, GRAY, 0.8, 0.0),
]

_DASH_CSS = """
:root{--fg:#31333f;--muted:#555b66;--unit:#6b7280;--line:#e3e5e8;--tile:rgba(255,255,255,0)}
body.dark{--fg:#fafafa;--muted:#b4b8c5;--unit:#9aa0ad;--line:#3a3f4b;--tile:rgba(255,255,255,0.03)}
html,body{margin:0;background:transparent;font-family:"Source Sans Pro",Arial,sans-serif;color:var(--fg)}
#metrics{display:grid;grid-template-columns:repeat(6,1fr);gap:10px;margin:2px 2px 6px}
.m{border:1px solid var(--line);border-radius:10px;padding:8px 12px;background:var(--tile)}
.m .l{font-size:13px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.m .v{font-size:26px;font-weight:600;font-variant-numeric:tabular-nums;line-height:1.2}
.m .v small{font-size:14px;font-weight:400;color:var(--unit);margin-left:3px}
#status{font-size:14px;color:var(--muted);margin:0 2px 2px}
#status b{color:var(--fg)}
.dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:6px;vertical-align:1px}
@media (max-width:760px){#metrics{grid-template-columns:repeat(3,1fr)}}
"""

_DASH_JS = """
const P = CFG.panels, KEY = 'turbopump_dash_v2', DT = CFG.dt, WIN = CFG.window;
// follow the app's light/dark theme (read the Streamlit page behind this frame)
function isDark() {
  try {
    const d = window.parent.document, el = d.querySelector('.stApp') || d.body;
    const m = getComputedStyle(el).backgroundColor.match(/\d+(\.\d+)?/g);
    if (m) return (0.299 * m[0] + 0.587 * m[1] + 0.114 * m[2]) < 128;
  } catch (e) {}
  return window.matchMedia('(prefers-color-scheme: dark)').matches;
}
let DARK = null;
function applyTheme() {
  const d = isDark(); if (d === DARK) return; DARK = d;
  document.body.classList.toggle('dark', d);
  const fg = d ? '#fafafa' : '#31333f', grid = d ? '#2c313c' : '#eef0f3', tick = d ? '#4a5060' : '#c9ccd2';
  layout.font.color = fg;
  for (const k of Object.keys(layout)) if (/^[xy]axis/.test(k)) { layout[k].gridcolor = grid; layout[k].tickcolor = tick; layout[k].linecolor = tick; }
  for (const a of layout.annotations) if (!a.text.startsWith('Blade')) a.font.color = fg;
  for (const tr of data) if (tr.mode === 'markers') tr.marker.line.color = d ? '#0e1117' : '#ffffff';
}
const MAXN = Math.round(WIN / DT) + 2;
function off() { const o = {}; for (const p of P) o[p.key] = p.off; return o; }
let S = null;
try { S = JSON.parse(sessionStorage.getItem(KEY) || 'null'); } catch (e) { S = null; }
if (!S || S.clear !== CFG.clear_id || !S.hist) S = {clear: CFG.clear_id, t: 0, y: off(), n: {}, hist: []};
function save() { try { sessionStorage.setItem(KEY, JSON.stringify(S)); } catch (e) {} }
function gauss() { let u = 0, v = 0; while (!u) u = Math.random(); while (!v) v = Math.random();
  return Math.sqrt(-2 * Math.log(u)) * Math.cos(6.283185 * v); }
const target = CFG.running ? CFG.target : off();

// ---- metric tiles
const mt = document.getElementById('metrics');
for (const p of P) mt.insertAdjacentHTML('beforeend',
  `<div class="m"><div class="l">${p.title}</div><div class="v" id="v_${p.key}">–</div></div>`);

// ---- charts: one subplot per quantity, 3 rows x 2 columns
const gd = document.getElementById('chart');
const data = [], layout = {height: CFG.height, margin: {l: 52, r: 18, t: 34, b: 40}, showlegend: false,
  paper_bgcolor: 'rgba(0,0,0,0)', plot_bgcolor: 'rgba(0,0,0,0)', font: {family: 'Source Sans Pro, Arial', size: 12, color: '#31333f'},
  annotations: [], shapes: [], hovermode: 'x unified'};
const cols = 2, rows = 3, gx = 0.07, gy = 0.11;
const top0 = {};   // sticky y-axis tops (only change when really needed, so axes don't twitch)
P.forEach((p, i) => {
  const r = Math.floor(i / cols), c = i % cols, ax = i ? (i + 1) : '';
  const w = (1 - gx * (cols - 1)) / cols, h = (1 - gy * (rows - 1)) / rows;
  const x0 = c * (w + gx), y1 = 1 - r * (h + gy);
  layout['xaxis' + ax] = {domain: [x0, x0 + w], anchor: 'y' + ax, range: [0, WIN], showgrid: true,
    gridcolor: '#eef0f3', zeroline: false, ticks: 'outside', ticklen: 3, tickcolor: '#c9ccd2',
    title: r === rows - 1 ? {text: 'Time (s)', standoff: 4} : undefined};
  layout['yaxis' + ax] = {domain: [y1 - h, y1], anchor: 'x' + ax, rangemode: 'tozero', gridcolor: '#eef0f3',
    zeroline: false, fixedrange: true, ticks: 'outside', ticklen: 3, tickcolor: '#c9ccd2'};
  layout.annotations.push({text: `<b>${p.title}</b> (${p.unit})`, x: x0, y: y1, xref: 'paper', yref: 'paper',
    xanchor: 'left', yanchor: 'bottom', showarrow: false, font: {size: 14}, yshift: 4});
  data.push({x: [], y: [], xaxis: 'x' + ax, yaxis: 'y' + ax, mode: 'lines', line: {color: p.color, width: 2.4, shape: 'spline', smoothing: 0.6},
             fill: 'tozeroy', fillcolor: p.fill, hovertemplate: '%{y:.' + p.dec + 'f} ' + p.unit + '<extra></extra>'});
  data.push({x: [], y: [], xaxis: 'x' + ax, yaxis: 'y' + ax, mode: 'markers', marker: {size: 9, color: p.color,
             line: {color: '#fff', width: 2}}, hoverinfo: 'skip'});
  if (p.limit) {
    layout.shapes.push({type: 'line', xref: 'x' + ax + ' domain', x0: 0, x1: 1, yref: 'y' + ax, y0: p.limit, y1: p.limit,
      line: {color: '#dc2626', dash: 'dash', width: 1.5}});
    layout.annotations.push({text: 'Blade limit ' + p.limit + ' K', xref: 'x' + ax + ' domain', x: 0.01, yref: 'y' + ax,
      y: p.limit, xanchor: 'left', yanchor: 'bottom', showarrow: false, font: {size: 11, color: '#dc2626'}});
  }
});
function niceTop(v) { const e = Math.pow(10, Math.floor(Math.log10(v))), m = v / e;
  return (m <= 1 ? 1 : m <= 1.5 ? 1.5 : m <= 2 ? 2 : m <= 2.5 ? 2.5 : m <= 3 ? 3 : m <= 4 ? 4 : m <= 5 ? 5 : m <= 6 ? 6 : m <= 8 ? 8 : 10) * e; }
function render() {
  applyTheme();
  const H = S.hist, t = H.map(h => h.t), tEnd = S.t;
  const xr = [Math.max(0, tEnd - WIN), Math.max(WIN, tEnd)];
  const upd = {};
  P.forEach((p, i) => {
    const ax = i ? (i + 1) : '', ys = H.map(h => h[p.key]);
    data[2 * i].x = t; data[2 * i].y = ys;
    data[2 * i + 1].x = t.length ? [t[t.length - 1]] : []; data[2 * i + 1].y = ys.length ? [ys[ys.length - 1]] : [];
    let need = Math.max(1e-6, p.limit || 0, target[p.key]);
    for (const v of ys) if (v > need) need = v;
    need *= 1.12;
    let tp = top0[p.key];
    if (!tp || need > tp || need < 0.55 * tp) tp = top0[p.key] = niceTop(need);
    layout['yaxis' + ax].range = [0, tp];
    layout['xaxis' + ax].range = xr;
    const v = S.y[p.key];
    document.getElementById('v_' + p.key).innerHTML =
      v.toLocaleString('en-US', {minimumFractionDigits: p.dec, maximumFractionDigits: p.dec}) + '<small>' + p.unit + '</small>';
  });
  layout.datarevision = S.t;
  Plotly.react(gd, data, layout, {displayModeBar: false, responsive: true});
  let settled = true;
  for (const p of P) if (Math.abs(S.y[p.key] - target[p.key]) > 0.01 * Math.max(Math.abs(target[p.key]), 1)) settled = false;
  const st = CFG.running ? (settled ? ['Running · steady state', '#16a34a'] : ['Running · settling', '#f59e0b'])
                         : (settled ? ['Shut down', '#6b7280'] : ['Shutting down', '#f59e0b']);
  document.getElementById('status').innerHTML = `<span class="dot" style="background:${st[1]}"></span>Engine: <b>${st[0]}</b>`
    + ` · t = ${S.t.toFixed(1)} s · a reading every ${DT} s`;
}
function step() {
  S.t = Math.round((S.t + DT) * 1000) / 1000;
  const rec = {t: S.t};
  for (const p of P) {
    S.y[p.key] += (target[p.key] - S.y[p.key]) * (1 - Math.exp(-DT / p.tau));
    // smoothed sensor noise (about 0.3 %), so traces look like real telemetry rather than static
    const n = S.n[p.key] = 0.85 * (S.n[p.key] || 0) + 0.527 * gauss();
    const y = S.y[p.key];
    rec[p.key] = y > 0 && Math.abs(y - p.off) > 1e-6 ? y * (1 + 0.003 * n) : y;
  }
  S.hist.push(rec);
  while (S.hist.length > MAXN) S.hist.shift();
}
// fixed 0.1 s steps tied to the wall clock (keeps real time even if the browser lags)
let last = performance.now(), acc = 0, saved = 0;
render();
function loop(now) {
  acc += Math.min(2000, now - last) / 1000; last = now;
  let k = 0; while (acc >= DT && k < 30) { step(); acc -= DT; k++; }
  if (k) { render(); if (now - saved > 400) { save(); saved = now; } }
  requestAnimationFrame(loop);
}
requestAnimationFrame(loop);
window.addEventListener('pagehide', save);
"""


def dashboard_html(target, running, clear_id=0, height=640):
    """Live telemetry page. target: steady values for each DASH_PANELS key."""
    import json

    def fill(c):
        if c.startswith("#") and len(c) == 7:
            return f"rgba({int(c[1:3], 16)},{int(c[3:5], 16)},{int(c[5:7], 16)},0.08)"
        return "rgba(120,120,120,0.08)"

    panels = [dict(key=k, title=t, unit=u, dec=d, color=c, fill=fill(c), tau=tau, off=off,
                   limit=(T_BLADE_LIMIT if k == "t_turb" else None))
              for k, t, u, d, c, tau, off in DASH_PANELS]
    cfg = dict(panels=panels, target={k: float(v) for k, v in target.items()}, running=bool(running),
               clear_id=int(clear_id), dt=DASH_DT, window=DASH_WINDOW, height=height)
    return (f'<html><head><script src="{PLOTLY_JS}"></script><style>{_DASH_CSS}</style></head><body>'
            f'<div id="metrics"></div><div id="status"></div><div id="chart"></div>'
            f'<script>const CFG = {json.dumps(cfg)};{_DASH_JS}</script></body></html>')
