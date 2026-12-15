"""Learning mode: build the engine by dragging each component into place, trace how the
propellant and power flow through it, then answer a short quiz. Runs in the browser
(HTML + JavaScript in an iframe), so dragging is smooth and needs no server round trips.
Progress is kept in the browser tab (sessionStorage)."""
import json

import visuals as V
from physics import properties as pr
from physics.properties import BAR

NAMES = {
    "rp1_tank": "RP-1 fuel tank",
    "lox_tank": "LOX tank",
    "fuel_pump": "Fuel pump",
    "lox_pump": "LOX pump",
    "turbine": "Turbine",
    "gas_generator": "Gas generator",
    "chamber": "Main chamber + nozzle",
}

# Pipes between components: diagram coordinates (0-100, y up), colour, the two parts they join
PIPES = {
    "fuel_feed":  (V.PATHS["fuel_feed"][:2], V.FUEL, ("rp1_tank", "fuel_pump")),
    "lox_feed":   (V.PATHS["lox_feed"][:2], V.LOX, ("lox_tank", "lox_pump")),
    "fuel_main":  (V.PATHS["fuel_main"][:2], V.FUEL, ("fuel_pump", "chamber")),
    "lox_main":   (V.PATHS["lox_main"][:2], V.LOX, ("lox_pump", "chamber")),
    "fuel_bleed": (V.PATHS["fuel_bleed"][:2], V.FUEL, ("fuel_pump", "gas_generator")),
    "lox_bleed":  (V.PATHS["lox_bleed"][:2], V.LOX, ("lox_pump", "gas_generator")),
    "gg_gas":     (V.PATHS["gg_gas"][:2], V.HOT, ("gas_generator", "turbine")),
    "exhaust":    (V.PATHS["exhaust"][:2], V.HOT, ("turbine", "turbine")),
    "shaft_l":    (([15, 50], [73, 73]), "#6b7078", ("fuel_pump", "turbine")),
    "shaft_r":    (([50, 85], [73, 73]), "#6b7078", ("turbine", "lox_pump")),
}

# What belongs in each spot, shown after a wrong drop
HINTS = {
    "rp1_tank": "This spot is at the very start of the left (fuel) line. Something has to store the fuel before it is pumped.",
    "lox_tank": "This spot is at the very start of the right (oxidizer) line. Something has to store the liquid oxygen.",
    "fuel_pump": "This spot sits just below the fuel tank, on the fuel line. The fuel arrives here at only a few bar and leaves at over 100 bar.",
    "lox_pump": "This spot sits just below the LOX tank, on the oxygen line. The LOX arrives at tank pressure and must leave at injector pressure.",
    "turbine": "This spot is in the middle of the shaft that connects both pumps. Whatever goes here must supply their power.",
    "gas_generator": "Both bleed lines (one fuel, one LOX) meet here. A small amount of propellant is burned here to make hot gas.",
    "chamber": "Both main propellant lines end here. This is where most of the propellant is burned to make thrust.",
}


def _cards(r, x):
    """Short beginner-friendly explanation of every component, with numbers from the model."""
    S = r["states"]
    p_dis = r["p_discharge"] / BAR
    tank = x.tank_pressure_bar

    def card(what, why, idea, eq, nums):
        rows = "".join(f"<tr><td>{a}</td><td>{b}</td></tr>" for a, b in nums)
        return (f"<p class='what'>{what}</p><h4>Why it is needed</h4><p>{why}</p>"
                f"<h4>Thermodynamics</h4><p>{idea}</p>"
                + (f"<div class='eq'>{eq}</div>" if eq else "")
                + f"<h4>In this engine</h4><table>{rows}</table>")

    return {
        "rp1_tank": card(
            "Stores RP-1, a refined kerosene fuel, at low pressure.",
            "Tanks are huge, so they must be thin and light. That means they can only hold a few bar. "
            "The pumps, not the tanks, provide the high pressure the engine needs.",
            "The small tank pressure keeps the fuel above its vapor pressure at the pump inlet, "
            "so it does not boil and cavitate inside the pump.",
            "",
            [("Tank pressure", f"{tank:.1f} bar"), ("Fuel temperature", f"{S['Fuel pump inlet']['T']:.0f} K"),
             ("Fuel drawn", f"{r['m_fuel_pump']:.1f} kg/s")]),
        "lox_tank": card(
            "Stores liquid oxygen (LOX), the oxidizer, at about 90 K.",
            "A rocket carries its own oxygen because there is no air in space. Like the fuel tank, it is kept "
            "at low pressure so the tank can be light.",
            "LOX is a cryogenic liquid, close to its boiling point. The tank pressure keeps it liquid at the "
            "pump inlet.",
            "",
            [("Tank pressure", f"{tank:.1f} bar"), ("LOX temperature", f"{S['LOX pump inlet']['T']:.0f} K"),
             ("LOX drawn", f"{r['m_lox_pump']:.1f} kg/s")]),
        "fuel_pump": card(
            "A centrifugal pump: a spinning impeller flings the fuel outward and raises its pressure.",
            f"The chamber runs at {x.chamber_pressure_bar:.0f} bar, and the injector needs even more to push "
            f"the fuel in. The pump raises the fuel from {tank:.0f} bar to {p_dis:.0f} bar.",
            "A steady-flow device with work input. The liquid is treated as incompressible, so the work "
            "is the flow times the pressure rise, divided by density and efficiency.",
            "W = ṁ · ΔP / (ρ · η)",
            [("Pressure rise", f"{r['dp']/BAR:.0f} bar"), ("Fuel flow", f"{r['m_fuel_pump']:.1f} kg/s"),
             ("Power needed", f"{r['w_fuel_pump']/1e6:.2f} MW")]),
        "lox_pump": card(
            "A centrifugal pump for the liquid oxygen, on the same shaft as the fuel pump.",
            f"Same job as the fuel pump, but it moves about {x.mixture_ratio:.1f} times more mass, because the "
            f"engine burns {x.mixture_ratio:.1f} kg of oxygen for every kg of fuel (mixture ratio O/F).",
            "Same SSSF energy balance as the fuel pump. LOX is denser than RP-1, so each kilogram needs "
            "a little less work for the same pressure rise.",
            "W = ṁ · ΔP / (ρ · η)",
            [("Pressure rise", f"{r['dp']/BAR:.0f} bar"), ("LOX flow", f"{r['m_lox_pump']:.1f} kg/s"),
             ("Power needed", f"{r['w_lox_pump']/1e6:.2f} MW")]),
        "gas_generator": card(
            "A small combustor that burns a little of the fuel and LOX to make hot gas.",
            "The pumps need megawatts of power. The gas generator makes the hot, high-pressure gas that "
            "drives the turbine, which drives the pumps.",
            f"It runs fuel-rich (O/F ≈ {pr.GG_MIXTURE_RATIO}) on purpose, so the gas stays near "
            f"{x.turbine_inlet_temp:.0f} K instead of ~3500 K. Turbine blades would melt above about "
            f"{pr.T_BLADE_LIMIT:.0f} K.",
            "η_mech · ṁ_GG · w = W_fuel pump + W_LOX pump",
            [("Propellant burned here", f"{r['m_gg']:.1f} kg/s"), ("Share of all propellant", f"{100*r['gg_fraction']:.1f} %"),
             ("Gas temperature", f"{x.turbine_inlet_temp:.0f} K")]),
        "turbine": card(
            "Hot gas expands through rows of blades and spins the shaft.",
            "It is the engine of the engine: it turns the energy in the gas-generator gas into shaft work "
            "and drives both pumps. The used gas is dumped overboard.",
            "A steady-flow, adiabatic device with work output. For an ideal gas the work per kilogram depends "
            "on the inlet temperature and the pressure ratio.",
            "w = cp · T_in · [1 − PR^(−(γ−1)/γ)] · η_t",
            [("Power out", f"{r['w_turbine']/1e6:.2f} MW"), ("Shaft speed", f"{r['shaft_rpm']:,.0f} rpm"),
             ("Gas in → out", f"{x.turbine_inlet_temp:.0f} K → {r['turbine_t_out']:.0f} K")]),
        "chamber": card(
            "Burns the main flow of fuel and LOX, then the nozzle accelerates the hot gas to make thrust.",
            "This is where almost all of the propellant ends up. The whole turbopump exists to feed it at "
            "high pressure, because higher chamber pressure means more thrust from a smaller engine.",
            "The nozzle is an adiabatic SSSF device with no work: the drop in enthalpy becomes kinetic energy, "
            "h₁ − h₂ = (V₂² − V₁²)/2.",
            "Thrust ≈ ṁ · V_exit",
            [("Chamber pressure", f"{x.chamber_pressure_bar:.0f} bar"), ("Exit velocity", f"{r['v_exit']:,.0f} m/s"),
             ("Thrust", f"{r['thrust']/1e3:,.0f} kN")]),
    }


def _quiz(r, x):
    p_dis = r["p_discharge"] / BAR
    return [
        dict(q="Why does a gas-generator engine burn some propellant in a separate small combustor?",
             a=["To make hot gas that spins the turbine, which powers the pumps",
                "To preheat the propellants before they enter the main chamber",
                "To cool the nozzle walls",
                "To raise the chamber pressure directly"],
             why=f"The gas generator burns about {100*r['gg_fraction']:.1f} % of the propellant only to drive "
                 f"the turbine. That turbine supplies the {r['w_pumps']/1e6:.1f} MW the pumps need."),
        dict(q=f"The pumps raise the liquid from {x.tank_pressure_bar:.0f} bar to {p_dis:.0f} bar. "
               "Treating the liquid as incompressible, which equation gives the pump power?",
             a=["W = ṁ · ΔP / (ρ · η)", "W = ṁ · cp · ΔT", "W = P · ΔV", "W = ṁ · (V₂² − V₁²)/2"],
             why="For an incompressible liquid, the SSSF energy balance reduces to w = v·ΔP = ΔP/ρ per kg. "
                 "Dividing by the efficiency gives the real shaft work."),
        dict(q="Which form of the first law describes the turbine?",
             a=["Steady flow, adiabatic: Ẇ = ṁ (h_in − h_out)",
                "Closed system: Q − W = ΔU",
                "Transient: m₂u₂ − m₁u₁ = m_i·h_i",
                "Constant pressure: W = P (V₂ − V₁)"],
             why="Gas flows through the turbine continuously and its state at each point does not change with "
                 "time, so it is an SSSF device. Heat loss is small, so Q ≈ 0."),
        dict(q="If you raise the turbine inlet temperature (same pressure ratio), what happens to the "
               "gas-generator flow?",
             a=["It goes down: each kilogram of gas now does more work",
                "It goes up: hotter gas needs more propellant",
                "It stays the same",
                "The turbine stops"],
             why="The turbine work per kg is proportional to T_in. The pumps still need the same power, "
                 "so less gas is needed. Try it in Free-play mode."),
        dict(q="Why is the gas generator run fuel-rich instead of at the best mixture ratio?",
             a=[f"To keep the gas below the ~{pr.T_BLADE_LIMIT:.0f} K turbine blade limit",
                "Because fuel is cheaper than oxygen",
                "To make the exhaust invisible",
                "Because the pumps cannot deliver enough LOX"],
             why="Burning at the best ratio would make gas near 3500 K, far too hot for spinning turbine "
                 "blades. Extra fuel absorbs heat and keeps the temperature down."),
    ]


_CSS = """
:root{--fg:#1f2430;--muted:#5b6270;--line:#d9dce2;--bg:#ffffff;--panel:#f6f7f9;--slot:#fbfbfc;--accent:#ff4f00}
body.dark{--fg:#f2f3f5;--muted:#a9afbd;--line:#3a3f4b;--bg:#0e1117;--panel:#1a1d24;--slot:#141820}
*{box-sizing:border-box}
html,body{margin:0;background:transparent;color:var(--fg);font-family:"Source Sans Pro",Arial,sans-serif}
#top{display:flex;align-items:center;gap:14px;flex-wrap:wrap;margin:0 0 10px}
#steps{display:flex;gap:6px}
.step{padding:4px 12px;border-radius:999px;border:1px solid var(--line);font-size:13px;color:var(--muted)}
.step.on{background:var(--accent);border-color:var(--accent);color:#fff;font-weight:600}
.step.done{border-color:#16a34a;color:#16a34a}
#msg{flex:1;min-width:260px;font-size:15px;padding:8px 12px;border-radius:10px;background:var(--panel);border:1px solid var(--line)}
#msg.bad{border-color:#dc2626;background:linear-gradient(rgba(220,38,38,.10),rgba(220,38,38,.10)),var(--panel)}
#msg.good{border-color:#16a34a;background:linear-gradient(rgba(22,163,74,.10),rgba(22,163,74,.10)),var(--panel)}
#reset{border:1px solid var(--line);background:transparent;color:var(--muted);border-radius:8px;padding:6px 10px;cursor:pointer;font-size:13px}
#main{display:flex;gap:14px;align-items:flex-start}
#boardwrap{flex:1;min-width:0}
#board{position:relative;width:100%;aspect-ratio:4/3;max-height:640px;border:1px solid var(--line);border-radius:14px;
  background:var(--bg);overflow:hidden;user-select:none}
#pipes{position:absolute;inset:0;width:100%;height:100%}
.slot{position:absolute;border:2px dashed var(--line);border-radius:12px;background:var(--slot);display:flex;
  align-items:center;justify-content:center;color:var(--muted);font-size:26px;font-weight:700;cursor:pointer;
  transition:border-color .15s,background .15s,transform .15s}
.slot.hover,.slot.target{border-color:var(--accent);background:rgba(255,79,0,.08)}
.slot.filled{border-color:transparent;background:transparent;cursor:default}
.slot.filled.trace{cursor:pointer}
.slot.filled.trace:hover{outline:2px solid rgba(255,79,0,.6);outline-offset:2px}
.slot.lit{outline:3px solid #16a34a;outline-offset:3px;border-radius:12px}
.slot img.part{width:100%;height:100%;object-fit:contain;pointer-events:none}
.slot .tag{position:absolute;bottom:-14px;left:50%;transform:translateX(-50%);font-size:12px;color:var(--muted);
  white-space:nowrap;font-weight:600;background:var(--bg);padding:0 6px;border-radius:6px;z-index:2}
.shake{animation:shake .35s}
@keyframes shake{20%{transform:translateX(-6px)}40%{transform:translateX(6px)}60%{transform:translateX(-4px)}80%{transform:translateX(4px)}}
.pop{animation:pop .35s}
@keyframes pop{0%{transform:scale(.85)}60%{transform:scale(1.06)}100%{transform:scale(1)}}
#side{width:300px;flex:none;display:flex;flex-direction:column;gap:10px}
#tray{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.piece{border:1px solid var(--line);border-radius:10px;background:var(--panel);padding:6px;cursor:grab;touch-action:none;
  display:flex;flex-direction:column;align-items:center;gap:2px;color:var(--fg);font:inherit;font-size:13px;font-weight:600}
.piece img{width:100%;height:62px;object-fit:contain;pointer-events:none}
.piece.sel{border-color:var(--accent);box-shadow:0 0 0 2px var(--accent)}
.piece:focus-visible{outline:2px solid var(--accent)}
#ghost{position:fixed;pointer-events:none;z-index:50;width:120px;opacity:.9;transform:translate(-50%,-50%);display:none;
  filter:drop-shadow(0 6px 10px rgba(0,0,0,.35))}
#card{border:1px solid var(--line);border-radius:12px;background:var(--panel);padding:12px 14px;font-size:14px;line-height:1.4}
#card h3{margin:0 0 4px;font-size:18px}
#card h4{margin:10px 0 2px;font-size:12px;text-transform:uppercase;letter-spacing:.05em;color:var(--accent)}
#card p{margin:0}
#card .what{color:var(--muted)}
#card .eq{margin-top:6px;background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:5px 8px;
  font-family:Menlo,Consolas,monospace;font-size:12.5px}
#card table{width:100%;border-collapse:collapse;margin-top:2px}
#card td{padding:2px 0;border-bottom:1px solid var(--line)}
#card td:last-child{text-align:right;font-weight:600;font-variant-numeric:tabular-nums}
#quiz{display:none;position:absolute;inset:0;background:rgba(0,0,0,.45);align-items:center;justify-content:center;z-index:20}
#qbox{width:min(620px,92%);background:var(--bg);color:var(--fg);border-radius:14px;padding:18px 20px;box-shadow:0 12px 40px rgba(0,0,0,.4)}
#qbox h3{margin:0 0 4px;font-size:13px;color:var(--accent);text-transform:uppercase;letter-spacing:.05em}
#qbox .q{font-size:18px;font-weight:600;margin:0 0 12px}
.opt{display:block;width:100%;text-align:left;margin:6px 0;padding:10px 12px;border-radius:10px;border:1px solid var(--line);
  background:var(--panel);color:var(--fg);font:inherit;font-size:15px;cursor:pointer}
.opt:hover:not([disabled]){border-color:var(--accent)}
.opt.right{border-color:#16a34a;background:rgba(22,163,74,.12)}
.opt.wrong{border-color:#dc2626;background:rgba(220,38,38,.10)}
#why{margin:10px 0 0;font-size:14px;color:var(--muted);display:none}
#next{margin-top:12px;padding:8px 16px;border:none;border-radius:8px;background:var(--accent);color:#fff;font:inherit;font-weight:600;cursor:pointer;display:none}
.rotor{position:absolute;pointer-events:none;will-change:transform}
.flow{stroke-dasharray:1.2 2.2;animation:flow 0.9s linear infinite}
@keyframes flow{to{stroke-dashoffset:-3.4}}
#glow{position:absolute;pointer-events:none;border-radius:0 50% 50% 0;transform-origin:left center;opacity:0;transition:opacity .6s;
  background:radial-gradient(ellipse 100% 50% at 0% 50%,rgba(255,245,215,.95),rgba(255,170,60,.8) 25%,rgba(255,100,20,.45) 60%,rgba(255,80,0,0))}
#glow.on{opacity:1;animation:flick .12s infinite alternate}
@keyframes flick{from{transform:scaleX(1)}to{transform:scaleX(1.08)}}
@media (max-width:860px){#main{flex-direction:column}#side{width:100%}#tray{grid-template-columns:repeat(4,1fr)}}
@media (prefers-reduced-motion:reduce){.flow,#glow.on{animation:none}}
"""

_JS = r"""
const C = CFG, KEY = 'turbopump_learn_v1', IDS = Object.keys(C.names);
const $ = s => document.querySelector(s), board = $('#board'), tray = $('#tray'), msg = $('#msg');
// ---------- theme (follow the Streamlit page behind this frame)
function isDark() {
  try { const d = window.parent.document, el = d.querySelector('.stApp') || d.body;
        const m = getComputedStyle(el).backgroundColor.match(/\d+(\.\d+)?/g);
        if (m) return (0.299 * m[0] + 0.587 * m[1] + 0.114 * m[2]) < 128; } catch (e) {}
  return matchMedia('(prefers-color-scheme: dark)').matches;
}
function theme() { document.body.classList.toggle('dark', isDark()); }
theme(); setInterval(theme, 1500);
// ---------- state
const TASKS = [
  {text: 'Follow the <b>fuel</b>: click the parts the RP-1 passes through, from where it is stored to where it makes thrust.',
   seq: ['rp1_tank', 'fuel_pump', 'chamber']},
  {text: 'Now follow the <b>liquid oxygen</b> the same way.', seq: ['lox_tank', 'lox_pump', 'chamber']},
  {text: 'Follow the <b>power</b>: click where the small propellant bleed is burned, the part its hot gas spins, then the two parts that the shaft drives.',
   seq: ['gas_generator', 'turbine', ['fuel_pump', 'lox_pump'], ['fuel_pump', 'lox_pump']]},
];
const LINK = {'rp1_tank|fuel_pump': ['fuel_feed'], 'fuel_pump|chamber': ['fuel_main'], 'lox_tank|lox_pump': ['lox_feed'],
  'lox_pump|chamber': ['lox_main'], 'gas_generator|turbine': ['gg_gas', 'exhaust'], 'turbine|fuel_pump': ['shaft_l'],
  'turbine|lox_pump': ['shaft_r'], 'fuel_pump|turbine': ['shaft_l'], 'lox_pump|turbine': ['shaft_r']};
let S = null;
try { S = JSON.parse(sessionStorage.getItem(KEY) || 'null'); } catch (e) {}
const FRESH = () => ({stage: 0, placed: [], task: 0, pos: 0, last: null, lit: [], hit: [], q: 0, score: 0, answered: null,
                      order: IDS.slice().sort(() => Math.random() - 0.5)});
if (!S || !S.order) S = FRESH();
function save() { try { sessionStorage.setItem(KEY, JSON.stringify(S)); } catch (e) {} }
// ---------- geometry: diagram units (0-100, y up) -> board percentages
const box = id => { const b = C.boxes[id]; return {l: b.x0, t: 100 - b.y1, w: b.x1 - b.x0, h: b.y1 - b.y0}; };
// ---------- build the board
const svg = $('#pipes');
for (const [name, p] of Object.entries(C.pipes)) {
  const pts = p.xs.map((x, i) => x + ',' + (100 - p.ys[i])).join(' ');
  svg.insertAdjacentHTML('beforeend',
    `<polyline id="p_${name}" points="${pts}" fill="none" stroke-linecap="round" stroke-linejoin="round" vector-effect="non-scaling-stroke"/>` +
    `<polyline id="f_${name}" points="${pts}" fill="none" stroke-linecap="round" vector-effect="non-scaling-stroke" stroke="rgba(255,255,255,.85)" stroke-width="2.4" class="flow" style="display:none"/>`);
}
const slots = {};
for (const id of IDS) {
  const b = box(id), el = document.createElement('div');
  el.className = 'slot'; el.dataset.id = id; el.textContent = '?';
  Object.assign(el.style, {left: b.l + '%', top: b.t + '%', width: b.w + '%', height: b.h + '%'});
  el.tabIndex = 0; el.setAttribute('role', 'button'); el.setAttribute('aria-label', 'Empty spot');
  el.addEventListener('click', () => slotClick(id));
  el.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); slotClick(id); } });
  board.appendChild(el); slots[id] = el;
}
const exLabel = document.createElement('div');
Object.assign(exLabel.style, {position: 'absolute', left: '51.5%', top: '6%', fontSize: '12px', color: 'var(--muted)', display: 'none'});
exLabel.textContent = 'turbine exhaust, dumped overboard ↑'; board.appendChild(exLabel);
// ---------- pieces in the tray
const pieces = {};
for (const id of S.order) {
  const el = document.createElement('button');
  el.className = 'piece'; el.dataset.id = id;
  el.innerHTML = `<img src="${C.imgs[id]}" alt=""><span>${C.names[id]}</span>`;
  tray.appendChild(el); pieces[id] = el; dragify(el);
}
// ---------- messages and info card
function say(html, kind) { msg.innerHTML = html; msg.className = kind || ''; }
function showCard(id) {
  $('#card').innerHTML = `<h3>${C.names[id]}</h3>${C.cards[id]}`; $('#card').style.display = 'block';
}
// ---------- drag and drop (mouse, pen and touch) + tap-to-place
let sel = null, drag = null;
const ghost = $('#ghost');
function select(id) {
  sel = sel === id ? null : id;
  for (const p of Object.values(pieces)) p.classList.toggle('sel', p.dataset.id === sel);
  for (const s of Object.values(slots)) s.classList.toggle('target', !!sel && !s.classList.contains('filled'));
  if (sel) say(`Now click the spot where the <b>${C.names[sel]}</b> belongs.`);
}
function slotAt(x, y) { const el = document.elementFromPoint(x, y); return el && el.closest ? el.closest('.slot') : null; }
function dragify(el) {
  el.addEventListener('pointerdown', e => {
    if (S.stage !== 0) return;
    drag = {id: el.dataset.id, x: e.clientX, y: e.clientY, moving: false};
    el.setPointerCapture(e.pointerId);
  });
  el.addEventListener('pointermove', e => {
    if (!drag || drag.id !== el.dataset.id) return;
    if (!drag.moving && Math.hypot(e.clientX - drag.x, e.clientY - drag.y) > 6) {
      drag.moving = true; ghost.src = C.imgs[drag.id]; ghost.style.display = 'block'; el.style.opacity = .35;
    }
    if (drag.moving) {
      ghost.style.left = e.clientX + 'px'; ghost.style.top = e.clientY + 'px';
      const s = slotAt(e.clientX, e.clientY);
      for (const x of Object.values(slots)) x.classList.toggle('hover', x === s && !x.classList.contains('filled'));
    }
  });
  const end = e => {
    if (!drag || drag.id !== el.dataset.id) return;
    const d = drag; drag = null; ghost.style.display = 'none'; el.style.opacity = '';
    for (const x of Object.values(slots)) x.classList.remove('hover');
    if (!d.moving) { select(d.id); return; }
    const s = slotAt(e.clientX, e.clientY);
    if (s && !s.classList.contains('filled')) place(d.id, s.dataset.id);
  };
  el.addEventListener('pointerup', end);
  el.addEventListener('pointercancel', () => { drag = null; ghost.style.display = 'none'; el.style.opacity = ''; });
  el.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); select(el.dataset.id); } });
  el.addEventListener('click', e => e.preventDefault());
}
function slotClick(id) {
  if (S.stage === 0) { if (sel && !slots[id].classList.contains('filled')) place(sel, id); else if (!sel) say('Pick a part from the tray first (drag it, or click it and then click a spot).'); }
  else if (S.stage === 1) traceClick(id);
  else if (slots[id].classList.contains('filled')) showCard(id);
}
// ---------- stage 1: assemble
function place(pid, sid) {
  if (pid !== sid) {
    slots[sid].classList.remove('shake'); void slots[sid].offsetWidth; slots[sid].classList.add('shake');
    say(`Not quite — the <b>${C.names[pid]}</b> doesn't go there. Hint: ${C.hints[sid]}`, 'bad');
    return;
  }
  S.placed.push(pid); save();
  fill(pid, true); select(null);
  showCard(pid);
  const left = IDS.length - S.placed.length;
  if (left) say(`Correct! The <b>${C.names[pid]}</b> is in place. ${left} part${left > 1 ? 's' : ''} to go.`, 'good');
  else startTrace();
  refresh();
}
function fill(id, anim) {
  const s = slots[id];
  s.classList.add('filled'); s.textContent = ''; s.setAttribute('aria-label', C.names[id]);
  s.innerHTML = `<img class="part" src="${C.imgs[id]}" alt="${C.names[id]}"><span class="tag">${C.names[id]}</span>`;
  if (anim) { s.classList.remove('pop'); void s.offsetWidth; s.classList.add('pop'); }
  if (pieces[id]) pieces[id].remove();
}
// ---------- stage 2: trace the flow
function startTrace() { S.stage = 1; S.task = 0; S.pos = 0; S.last = null; S.hit = []; save(); refresh(); taskMsg(); }
function taskMsg(extra) {
  const T = TASKS[S.task];
  say((extra ? extra + '<br>' : '') + `<b>Trace ${S.task + 1} of ${TASKS.length}:</b> ${T.text}`, extra ? 'good' : '');
}
function traceClick(id) {
  const T = TASKS[S.task], want = T.seq[S.pos];
  const ok = Array.isArray(want) ? (want.includes(id) && !S.hit.includes(id)) : want === id;
  if (!ok) {
    slots[id].classList.remove('shake'); void slots[id].offsetWidth; slots[id].classList.add('shake');
    const exp = Array.isArray(want) ? 'one of the parts on the shaft' : (S.pos === 0 ? 'the starting point' : 'the next part');
    say(`Not that one. Look at the lines: which part comes ${S.pos === 0 ? 'first' : 'next'}? (You're looking for ${exp}.)<br><b>Trace ${S.task + 1}:</b> ${T.text}`, 'bad');
    return;
  }
  if (S.last) {
    const k = S.last + '|' + id, pk = LINK[k] || (S.task === 2 && S.pos >= 3 ? LINK['turbine|' + id] : null);
    for (const p of (pk || [])) if (!S.lit.includes(p)) S.lit.push(p);
  }
  if (id === 'gas_generator') for (const p of ['fuel_bleed', 'lox_bleed']) if (!S.lit.includes(p)) S.lit.push(p);
  S.hit.push(id); S.last = (S.task === 2 && S.pos >= 2) ? 'turbine' : id; S.pos++;
  showCard(id);
  if (S.pos >= T.seq.length) {
    S.task++; S.pos = 0; S.last = null; S.hit = [];
    if (S.task >= TASKS.length) { save(); refresh(); return startQuiz(); }
    save(); refresh(); taskMsg('Nice — that path is traced.');
  } else { save(); refresh(); taskMsg('Correct!'); }
}
// ---------- stage 3: quiz
const quiz = $('#quiz');
function startQuiz() { S.stage = 2; save(); refresh(); showQ(); }
function showQ() {
  const Q = C.quiz[S.q]; quiz.style.display = 'flex';
  $('#qn').textContent = `Question ${S.q + 1} of ${C.quiz.length}`; $('#qq').textContent = Q.q;
  const opts = $('#opts'); opts.innerHTML = '';
  const order = Q.a.map((_, i) => i).sort((a, b) => ((a * 7 + S.q * 3) % 5) - ((b * 7 + S.q * 3) % 5));
  for (const i of order) {
    const b = document.createElement('button'); b.className = 'opt'; b.textContent = Q.a[i]; b.dataset.i = i;
    b.onclick = () => answer(i); opts.appendChild(b);
  }
  $('#why').style.display = 'none'; $('#next').style.display = 'none';
  say('Quick check: answer the questions to start the engine.');
}
function answer(i) {
  const Q = C.quiz[S.q], right = i === 0;
  if (right) S.score++;
  for (const b of document.querySelectorAll('.opt')) {
    b.disabled = true;
    if (+b.dataset.i === 0) b.classList.add('right'); else if (+b.dataset.i === i) b.classList.add('wrong');
  }
  $('#why').innerHTML = (right ? '<b>Correct.</b> ' : '<b>Not quite.</b> ') + Q.why; $('#why').style.display = 'block';
  const nb = $('#next'); nb.style.display = 'inline-block';
  nb.textContent = S.q + 1 < C.quiz.length ? 'Next question' : 'Start the engine 🚀';
  save();
}
$('#next').onclick = () => {
  S.q++;
  if (S.q < C.quiz.length) { save(); showQ(); }
  else { quiz.style.display = 'none'; S.stage = 3; save(); refresh(); finish(); }
};
// ---------- stage 4: engine running
function finish() {
  say(`<b>Engine started!</b> You scored ${S.score} / ${C.quiz.length} on the quiz. Click any part to review it, ` +
      `then open <b>System visualization</b> or <b>Free-play mode</b> (buttons below) to run the real simulation.`, 'good');
}
// ---------- spinning rotors and the flame, placed on the pictures
const rotors = {};
for (const [id, R] of Object.entries(C.rotors)) {
  const im = document.createElement('img'); im.className = 'rotor'; im.src = C.sprites[R.sprite]; im.style.display = 'none';
  board.appendChild(im); rotors[id] = {el: im, R};
  if (R.hub) { const h = document.createElement('img'); h.className = 'rotor'; h.src = C.sprites[R.hub.sprite]; h.style.display = 'none';
    board.appendChild(h); rotors[id].hub = h; }
}
const glow = $('#glow');
function picRect(id) {   // where the picture actually sits inside its slot (object-fit: contain)
  const s = slots[id], bw = s.clientWidth, bh = s.clientHeight, [iw, ih] = C.sizes[id];
  const sc = Math.min(bw / iw, bh / ih), w = iw * sc, h = ih * sc;
  return {x: s.offsetLeft + (bw - w) / 2, y: s.offsetTop + (bh - h) / 2, w, h};
}
let ang = 0, lastT = performance.now();
function spin(now) {
  const run = S.stage === 3, dt = Math.min(100, now - lastT); lastT = now; ang += dt * 0.006;
  for (const [id, o] of Object.entries(rotors)) {
    const show = run && S.placed.includes(id);
    o.el.style.display = show ? 'block' : 'none'; if (o.hub) o.hub.style.display = show ? 'block' : 'none';
    if (!show) continue;
    const p = picRect(id), R = o.R, rad = R.r * p.w, cx = p.x + R.u * p.w, cy = p.y + R.v * p.h;
    Object.assign(o.el.style, {left: (cx - rad) + 'px', top: (cy - rad) + 'px', width: 2 * rad + 'px', height: 2 * rad + 'px',
      transform: `scaleX(${R.squash}) rotate(${(ang * R.dir).toFixed(3)}rad)`, clipPath: 'circle(50%)'});
    if (o.hub) { const H = R.hub; Object.assign(o.hub.style, {left: (p.x + H.u0 * p.w) + 'px', top: (p.y + H.v0 * p.h) + 'px',
      width: ((H.u1 - H.u0) * p.w) + 'px', height: ((H.v1 - H.v0) * p.h) + 'px', transform: 'none'}); }
  }
  if (run && S.placed.includes('chamber')) {
    // exhaust plume at the nozzle exit
    const p = picRect('chamber'), w = p.w * 0.75, h = p.h * 0.5;
    Object.assign(glow.style, {left: (p.x + 0.86 * p.w) + 'px', top: (p.y + 0.555 * p.h - h / 2) + 'px', width: w + 'px', height: h + 'px'});
    glow.classList.add('on');
  } else glow.classList.remove('on');
  requestAnimationFrame(spin);
}
requestAnimationFrame(spin);
// ---------- redraw pipes, step pills, trace highlights
function refresh() {
  for (const [name, p] of Object.entries(C.pipes)) {
    const a = p.ends[0], b = p.ends[1], con = S.placed.includes(a) && S.placed.includes(b);
    const ln = $('#p_' + name), fl = $('#f_' + name);
    ln.setAttribute('stroke', con ? p.color : 'var(--line)');
    ln.setAttribute('stroke-width', con ? (name.startsWith('shaft') ? 5 : 6) : 3);
    ln.setAttribute('stroke-dasharray', con ? '' : '6 6');
    const flowing = con && !name.startsWith('shaft') && (S.stage === 3 || S.lit.includes(name));
    fl.style.display = flowing ? 'inline' : 'none';
  }
  exLabel.style.display = S.placed.includes('turbine') ? 'block' : 'none';
  for (const [id, s] of Object.entries(slots)) {
    s.classList.toggle('trace', S.stage === 1 || S.stage === 3);
    s.classList.toggle('lit', S.stage === 1 && S.hit.includes(id));
  }
  document.querySelectorAll('.step').forEach((el, i) => {
    el.classList.toggle('on', i === Math.min(S.stage, 3)); el.classList.toggle('done', i < S.stage);
  });
  $('#tray').style.display = S.stage === 0 ? 'grid' : 'none';
}
$('#reset').onclick = () => { try { sessionStorage.removeItem(KEY); } catch (e) {} location.reload(); };
// ---------- restore saved progress
for (const id of S.placed) fill(id, false);
refresh();
if (S.stage === 0) say(S.placed.length ? `Welcome back — ${IDS.length - S.placed.length} parts left to place.`
  : '<b>Build the engine.</b> Drag each part from the tray into the spot where it belongs (or click a part, then click a spot). The lines show what connects to what.');
else if (S.stage === 1) taskMsg();
else if (S.stage === 2) showQ();
else finish();
if (S.stage === 0 && !S.placed.length) $('#card').style.display = 'none';
"""


def learning_html(r, x):
    cards = _cards(r, x)
    quiz = _quiz(r, x)
    boxes = {k: dict(x0=v[1], y0=v[2], x1=v[3], y1=v[4]) for k, v in V.COMPONENTS.items()}
    sizes = {k: list(V._img_size(v[0])) for k, v in V.COMPONENTS.items()}
    imgs = {k: V._img(v[0]) for k, v in V.COMPONENTS.items()}
    pipes = {n: dict(xs=xy[0], ys=xy[1], color=c, ends=list(e)) for n, (xy, c, e) in PIPES.items()}
    sprites = {n: V._asset_uri(n) for n in ("rotor_pump.webp", "rotor_pump_lox.webp", "rotor_turbine.webp", "turbine_hub.webp")}
    cfg = dict(names=NAMES, hints=HINTS, cards=cards, quiz=quiz, boxes=boxes, sizes=sizes, imgs=imgs,
               pipes=pipes, rotors=V.ROTORS, sprites=sprites)
    steps = "".join(f'<span class="step">{i + 1}. {t}</span>' for i, t in
                    enumerate(["Build", "Trace the flow", "Quiz", "Engine running"]))
    return (f'<html><head><style>{_CSS}</style></head><body>'
            f'<div id="top"><div id="steps">{steps}</div><div id="msg"></div>'
            f'<button id="reset" title="Clear progress and start again">↺ Start over</button></div>'
            f'<div id="main"><div id="boardwrap"><div id="board"><svg id="pipes" viewBox="0 0 100 100" '
            f'preserveAspectRatio="none"></svg><div id="glow"></div>'
            f'<div id="quiz"><div id="qbox"><h3 id="qn"></h3><p class="q" id="qq"></p><div id="opts"></div>'
            f'<p id="why"></p><button id="next"></button></div></div></div></div>'
            f'<div id="side"><div id="tray"></div><div id="card"></div></div></div>'
            f'<img id="ghost" alt="">'
            f'<script>const CFG = {json.dumps(cfg)};{_JS}</script></body></html>')
