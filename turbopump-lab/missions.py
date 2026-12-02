"""
Mission definitions (game mechanics), kept separate from the physics and the UI.

The first four missions are the challenges set by the instructor:
  1. Achieve a target chamber pressure without exceeding the turbine inlet temperature limit
  2. Maximize pump efficiency while maintaining the required mass flow
  3. Find an operating point that satisfies multiple engineering constraints
  4. Investigate how changing the turbine pressure ratio affects overall performance
Two bonus missions follow.

Each mission has:
  - title and briefing
  - locked:   inputs forced to a value (the user can't change them)
  - check:    function returning [(criterion text, passed?), ...]
  - score:    (label, function returning a number, format) - an engineering-based score
  - chart:    optional name of a live chart drawn for the mission (see app.py)
  - insight:  short explanation shown after the mission is completed
"""

from physics.properties import BAR, T_BLADE_LIMIT, ETA_PUMP_PEAK


def _no_warnings(w):
    return ("No operating-limit warnings", len(w) == 0)


# Default score: share of pumped propellant that reaches the main chamber (makes thrust).
MAIN_SHARE = ("Propellant reaching the main chamber", lambda x, r: 100 * r["main_fraction"], "{:.2f} %")

TARGET_PC = 150            # mission 1 target chamber pressure [bar]
TEMP_CAP = 950             # mission 1 turbine inlet cap [K]
REQUIRED_FLOW = 300.0      # mission 2 required main flow [kg/s]
MIN_TURB_OUT_BAR = 3.0     # mission 4 minimum turbine outlet pressure [bar]


def best_pressure_ratio(x, r):
    """Highest pressure ratio (integer, slider max 40) that keeps the turbine outlet
    at or above MIN_TURB_OUT_BAR. Higher ratio = more work per kg = less gas-generator flow."""
    return min(40, int(r["turbine_p_in"] / BAR / MIN_TURB_OUT_BAR))


MISSIONS = [
    dict(
        title="1 · Target chamber pressure",
        brief=f"Reach a chamber pressure of at least {TARGET_PC} bar without letting the turbine "
              f"inlet temperature exceed {TEMP_CAP} K. Higher pressure needs more pump power, "
              f"and the turbine has to supply it without overheating.",
        locked={},
        check=lambda x, r, w: [
            (f"Chamber pressure ≥ {TARGET_PC} bar", x.chamber_pressure_bar >= TARGET_PC),
            (f"Turbine inlet temperature ≤ {TEMP_CAP} K", x.turbine_inlet_temp <= TEMP_CAP),
            ("Shaft power balanced (turbine power = pump power)", abs(r["res_energy"]) < 1.0),
            _no_warnings(w),
        ],
        score=MAIN_SHARE,
        chart=None,
        insight="With the temperature capped, the turbine can only get more work per kg of gas "
                "from a higher pressure ratio or better efficiency, or the gas generator must burn more.",
    ),
    dict(
        title="2 · Maximize pump efficiency",
        brief=f"The engine needs {REQUIRED_FLOW:.0f} kg/s of propellant (locked). Pump efficiency now "
              f"comes from the pump's efficiency curve: a pump is most efficient only at its best "
              f"operating point. Change the chamber pressure (which sets the pump speed) to get the "
              f"pump efficiency as high as possible, at least {100*ETA_PUMP_PEAK - 0.2:.1f} %.",
        locked={"main_flow": REQUIRED_FLOW, "pump_eff_curve": True},
        check=lambda x, r, w: [
            (f"Mass flow = {REQUIRED_FLOW:.0f} kg/s maintained", abs(x.main_flow - REQUIRED_FLOW) < 1e-6),
            (f"Pump efficiency ≥ {100*ETA_PUMP_PEAK - 0.2:.1f} %", r["pump_eff_used"] >= ETA_PUMP_PEAK - 0.002),
            _no_warnings(w),
        ],
        score=("Pump efficiency", lambda x, r: 100 * r["pump_eff_used"], "{:.2f} %"),
        chart="pump_curve",
        insight="By the affinity laws, flow scales with shaft speed and pressure rise with speed "
                "squared. The pump hits its best efficiency when the flow matches the speed set "
                "by the pressure rise: too little or too much flow for that speed wastes energy.",
    ),
    dict(
        title="3 · Multi-constraint design point",
        brief="Find one operating point that satisfies every engineering constraint at once. "
              "Fixing one often breaks another, so you'll need to balance them.",
        locked={},
        check=lambda x, r, w: [
            ("Chamber pressure ≥ 160 bar", x.chamber_pressure_bar >= 160),
            ("Thrust ≥ 1100 kN", r["thrust"] >= 1.1e6),
            ("Turbine inlet temperature ≤ 950 K", x.turbine_inlet_temp <= 950),
            ("Gas-generator share ≤ 5 %", r["gg_fraction"] <= 0.05),
            ("Shaft speed ≤ 30,000 rpm", r["shaft_rpm"] <= 30000),
            ("Turbine outlet pressure ≥ 2 bar", r["turbine_p_out"] >= 2 * BAR),
            _no_warnings(w),
        ],
        score=MAIN_SHARE,
        chart=None,
        insight="Real engines are designed this way: every limit (temperature, speed, pressure, "
                "propellant loss) cuts down the space of possible designs, and the engineer picks "
                "a point inside what's left.",
    ),
    dict(
        title="4 · Turbine pressure ratio study",
        brief=f"Investigate how the turbine pressure ratio affects performance. Find the pressure "
              f"ratio that sends the least propellant to the gas generator while keeping the "
              f"turbine outlet at {MIN_TURB_OUT_BAR:.0f} bar or more (so the gas can still exhaust). "
              f"Watch the chart as you move the slider.",
        locked={},
        check=lambda x, r, w: [
            (f"Turbine outlet pressure ≥ {MIN_TURB_OUT_BAR:.0f} bar", r["turbine_p_out"] >= MIN_TURB_OUT_BAR * BAR),
            ("Lowest possible gas-generator flow for these conditions",
             int(round(x.turbine_pressure_ratio)) == best_pressure_ratio(x, r)),
            _no_warnings(w),
        ],
        score=("Gas-generator share (lower is better)", lambda x, r: 100 * r["gg_fraction"], "{:.2f} %"),
        chart="pressure_ratio",
        insight="Raising the pressure ratio lets each kg of gas do more work, so less gas is "
                "needed, but with diminishing returns: going from 5 to 10 helps far more than "
                "going from 30 to 35. The limit is the outlet pressure, since the gas must still "
                "be able to leave the turbine.",
    ),
    dict(
        title="Bonus · Damaged turbine",
        brief="Blade erosion has dropped turbine efficiency to 45 %. Keep 100 bar in the chamber "
              "with no more than 4 % of propellant sent to the gas generator.",
        locked={"turbine_eff": 0.45},
        check=lambda x, r, w: [
            ("Chamber pressure ≥ 100 bar", x.chamber_pressure_bar >= 100),
            ("Gas-generator share ≤ 4 %", r["gg_fraction"] <= 0.04),
            _no_warnings(w),
        ],
        score=MAIN_SHARE,
        chart=None,
        insight="A less efficient turbine needs more gas for the same power, so you have to "
                "recover work elsewhere: hotter gas, a higher pressure ratio, or better pumps.",
    ),
    dict(
        title="Bonus · Heavy lifter",
        brief="Design point for a large booster engine: at least 180 bar and 1000 kN of "
              "sea-level thrust, inside every limit.",
        locked={},
        check=lambda x, r, w: [
            ("Chamber pressure ≥ 180 bar", x.chamber_pressure_bar >= 180),
            ("Thrust ≥ 1000 kN", r["thrust"] >= 1.0e6),
            _no_warnings(w),
        ],
        score=MAIN_SHARE,
        chart=None,
        insight="Thrust comes mostly from mass flow; chamber pressure mostly sets how hard "
                "the pumps (and so the turbine) have to work.",
    ),
]


def evaluate(mission, x, r, w):
    """Return (criteria list, all_passed, score label, score text)."""
    criteria = mission["check"](x, r, w)
    passed = all(ok for _, ok in criteria)
    label, fn, fmt = mission["score"]
    return criteria, passed, label, fmt.format(fn(x, r))
