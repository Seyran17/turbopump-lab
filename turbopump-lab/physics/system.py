"""
Full turbopump system: two pumps and one turbine on a shared shaft,
driven by a gas generator (GG) that burns a small bleed of pumped propellant.

Solution steps (all algebraic, no iteration needed):
  1. Split the main propellant flow into fuel and LOX using the mixture ratio O/F.
  2. Pump discharge pressure = DISCHARGE_FACTOR x chamber pressure.
  3. Pump powers from W = m_dot * dP / (rho * eta).
     (The pumps also carry the GG bleed, so the pumped flow is main flow + GG flow.)
  4. Turbine specific work w from the ideal-gas isentropic relation and efficiency.
  5. Shaft power balance:  eta_mech * m_gg * w = W_fuel_pump + W_lox_pump
     Because pump flow includes m_gg, this is linear in m_gg and solved directly.
  6. Nozzle exit velocity and thrust, then delivered specific impulse.
"""

from dataclasses import dataclass, asdict
import numpy as np

from . import properties as pr
from .pump import pump, efficiency_from_curve
from .turbine import turbine, exhaust_velocity


@dataclass
class Inputs:
    chamber_pressure_bar: float = 100.0   # main chamber pressure [bar]
    main_flow: float = 250.0              # propellant flow to the main chamber [kg/s]
    mixture_ratio: float = 2.6            # main chamber O/F [-]
    tank_pressure_bar: float = 3.0        # tank (pump inlet) pressure [bar]
    turbine_inlet_temp: float = 900.0     # gas-generator / turbine inlet temperature [K]
    turbine_pressure_ratio: float = 20.0  # P_in / P_out across the turbine [-]
    turbine_eff: float = 0.60             # turbine isentropic efficiency [-]
    pump_eff: float = 0.70                # pump isentropic efficiency (both pumps) [-]
    pump_eff_curve: bool = False          # if True, pump efficiency comes from the pump curve


def solve(x: Inputs) -> dict:
    """Solve the steady operating point. Returns a dict of results and state points."""
    # --- Flow split ---------------------------------------------------------
    of = x.mixture_ratio
    m_main_fuel = x.main_flow / (1.0 + of)
    m_main_lox = x.main_flow * of / (1.0 + of)

    # GG bleed split (fuel-rich gas generator)
    gg_fuel_share = 1.0 / (1.0 + pr.GG_MIXTURE_RATIO)
    gg_lox_share = pr.GG_MIXTURE_RATIO / (1.0 + pr.GG_MIXTURE_RATIO)

    # --- Pressures ----------------------------------------------------------
    p_tank = x.tank_pressure_bar * pr.BAR
    p_chamber = x.chamber_pressure_bar * pr.BAR
    p_discharge = pr.DISCHARGE_FACTOR * p_chamber
    dp = p_discharge - p_tank

    # --- Pump efficiency: fixed input, or from the pump efficiency curve ------
    if x.pump_eff_curve:
        eta_p, phi = efficiency_from_curve(x.main_flow, dp, pr.M_DESIGN, pr.DP_REF_BAR * pr.BAR,
                                           pr.ETA_PUMP_PEAK, pr.PUMP_CURVE_K)
    else:
        eta_p, phi = x.pump_eff, float("nan")

    # --- Turbine work per kg of drive gas ------------------------------------
    p_turb_in = pr.GG_PRESSURE_FACTOR * p_discharge
    tb = turbine(x.turbine_inlet_temp, p_turb_in, x.turbine_pressure_ratio,
                 x.turbine_eff, pr.CP_GG, pr.GAMMA_GG)
    w = tb.specific_work

    # --- Shaft balance, solved for GG flow ----------------------------------
    # Pump work per kg pumped:  a_f = dP / (rho_f * eta),  a_o = dP / (rho_o * eta)
    a_f = dp / (pr.RHO_RP1 * eta_p)
    a_o = dp / (pr.RHO_LOX * eta_p)
    # eta_mech * m_gg * w = a_f*(m_main_fuel + s_f*m_gg) + a_o*(m_main_lox + s_o*m_gg)
    numerator = a_f * m_main_fuel + a_o * m_main_lox
    denominator = pr.MECH_EFFICIENCY * w - (a_f * gg_fuel_share + a_o * gg_lox_share)
    if denominator <= 0:
        raise ValueError("Turbine cannot supply enough work per kg: no balanced operating point.")
    m_gg = numerator / denominator

    m_fuel = m_main_fuel + gg_fuel_share * m_gg   # total through fuel pump
    m_lox = m_main_lox + gg_lox_share * m_gg      # total through LOX pump

    fp = pump(m_fuel, pr.RHO_RP1, pr.CP_RP1, pr.T_RP1_TANK, p_tank, p_discharge, eta_p)
    op = pump(m_lox, pr.RHO_LOX, pr.CP_LOX, pr.T_LOX_TANK, p_tank, p_discharge, eta_p)
    w_pumps = fp.power + op.power
    w_turbine = m_gg * w

    # --- Nozzle and thrust --------------------------------------------------
    p_amb = pr.P_AMBIENT_BAR * pr.BAR
    k_c = (pr.GAMMA_CHAMBER - 1.0) / pr.GAMMA_CHAMBER
    v_exit = np.sqrt(2.0 / k_c * pr.R_CHAMBER * pr.T_CHAMBER
                     * (1.0 - (p_amb / p_chamber) ** k_c)) if p_chamber > p_amb else 0.0
    v_turb_exhaust = exhaust_velocity(tb.t_out, tb.p_out, p_amb, pr.CP_GG, pr.GAMMA_GG)
    thrust = x.main_flow * v_exit + m_gg * v_turb_exhaust
    m_total = x.main_flow + m_gg
    isp = thrust / (m_total * pr.G0)
    isp_ideal = v_exit / pr.G0

    # --- Shaft speed (affinity law) -----------------------------------------
    n_rpm = pr.N_REF_RPM * np.sqrt(max(dp, 0.0) / (pr.DP_REF_BAR * pr.BAR))

    # --- State points (inlet/outlet of every component) ---------------------
    states = {
        "Fuel pump inlet":   dict(P=fp.p_in, T=fp.t_in, m=fp.m_dot),
        "Fuel pump outlet":  dict(P=fp.p_out, T=fp.t_out, m=fp.m_dot),
        "LOX pump inlet":    dict(P=op.p_in, T=op.t_in, m=op.m_dot),
        "LOX pump outlet":   dict(P=op.p_out, T=op.t_out, m=op.m_dot),
        "Turbine inlet":     dict(P=tb.p_in, T=tb.t_in, m=m_gg),
        "Turbine outlet":    dict(P=tb.p_out, T=tb.t_out, m=m_gg),
        "Main chamber":      dict(P=p_chamber, T=pr.T_CHAMBER, m=x.main_flow),
    }

    return dict(
        inputs=asdict(x),
        m_main_fuel=m_main_fuel, m_main_lox=m_main_lox,
        m_fuel_pump=m_fuel, m_lox_pump=m_lox, m_gg=m_gg, m_total=m_total,
        gg_fraction=m_gg / m_total,
        p_discharge=p_discharge, dp=dp,
        w_fuel_pump=fp.power, w_lox_pump=op.power, w_pumps=w_pumps,
        w_turbine=w_turbine, turbine_specific_work=w,
        turbine_t_out=tb.t_out, turbine_t_out_s=tb.t_out_s,
        turbine_p_in=tb.p_in, turbine_p_out=tb.p_out,
        v_exit=v_exit, v_turb_exhaust=v_turb_exhaust,
        thrust=thrust, isp=isp, isp_ideal=isp_ideal, engine_eff=isp / isp_ideal,
        shaft_rpm=n_rpm,
        pump_eff_used=eta_p, pump_flow_ratio=phi,
        main_fraction=x.main_flow / m_total,
        states=states,
        # Conservation residuals (should be ~0)
        res_energy=pr.MECH_EFFICIENCY * w_turbine - w_pumps,
        res_mass=(m_fuel + m_lox) - (x.main_flow + m_gg),
        res_turbine_first_law=m_gg * pr.CP_GG * (tb.t_in - tb.t_out) - w_turbine,
    )


def warnings(x: Inputs, r: dict) -> list:
    """Operating-limit and physical-validity warnings."""
    out = []
    if x.turbine_inlet_temp > pr.T_BLADE_LIMIT:
        out.append(f"Turbine inlet {x.turbine_inlet_temp:.0f} K is above the "
                   f"{pr.T_BLADE_LIMIT:.0f} K blade temperature limit.")
    if r["turbine_p_out"] < pr.P_AMBIENT_BAR * pr.BAR:
        out.append(f"Turbine outlet would be {r['turbine_p_out']/pr.BAR:.2f} bar, below ambient "
                   f"pressure. The gas can't exhaust; lower the pressure ratio.")
    if r["shaft_rpm"] > pr.N_MAX_RPM:
        out.append(f"Shaft speed {r['shaft_rpm']:,.0f} rpm exceeds the {pr.N_MAX_RPM:,.0f} rpm limit.")
    if x.tank_pressure_bar < pr.P_TANK_MIN_BAR:
        out.append(f"Tank pressure {x.tank_pressure_bar:.1f} bar risks cavitation at the pump inlets.")
    if r["gg_fraction"] > pr.GG_FRACTION_LIMIT:
        out.append(f"{100*r['gg_fraction']:.1f}% of propellant goes to the gas generator: "
                   f"large performance penalty.")
    return out


def sweep(x: Inputs, field: str, values) -> dict:
    """Vary one input over `values`, keeping the others fixed. Returns arrays of key outputs."""
    keys = ["gg_fraction", "m_gg", "w_pumps", "turbine_t_out", "isp", "thrust", "shaft_rpm",
            "pump_eff_used", "turbine_p_out", "turbine_specific_work"]
    out = {k: [] for k in keys}
    for v in values:
        xi = Inputs(**{**asdict(x), field: float(v)})
        try:
            r = solve(xi)
            for k in keys:
                out[k].append(r[k])
        except ValueError:
            for k in keys:
                out[k].append(np.nan)
    return {k: np.array(v) for k, v in out.items()}
