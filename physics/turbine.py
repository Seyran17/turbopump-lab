"""
Turbine model: steady-state, steady-flow, adiabatic, ideal gas with constant cp.

Isentropic outlet temperature:
    T_out,s = T_in * (P_out / P_in)^((gamma - 1) / gamma)
Isentropic efficiency:
    eta_t = (T_in - T_out) / (T_in - T_out,s)
Specific work (first law, KE and PE neglected):
    w = cp * (T_in - T_out) = cp * eta_t * T_in * (1 - PR^(-(gamma - 1) / gamma))
"""

from dataclasses import dataclass


@dataclass
class TurbineResult:
    t_in: float          # inlet temperature [K]
    p_in: float          # inlet pressure [Pa]
    t_out: float         # actual outlet temperature [K]
    t_out_s: float       # isentropic outlet temperature [K]
    p_out: float         # outlet pressure [Pa]
    specific_work: float  # work per kg of gas [J/kg]


def turbine(t_in, p_in, pressure_ratio, eta, cp, gamma):
    """Return the turbine state change for one kg of drive gas.

    pressure_ratio = P_in / P_out (> 1)
    """
    if pressure_ratio <= 1.0:
        raise ValueError("Turbine pressure ratio must be greater than 1.")
    if not 0.0 < eta <= 1.0:
        raise ValueError("Turbine efficiency must be between 0 and 1.")
    k = (gamma - 1.0) / gamma
    p_out = p_in / pressure_ratio
    t_out_s = t_in * pressure_ratio ** (-k)
    t_out = t_in - eta * (t_in - t_out_s)
    w = cp * (t_in - t_out)
    return TurbineResult(t_in, p_in, t_out, t_out_s, p_out, w)


def exhaust_velocity(t, p, p_exit, cp, gamma):
    """Ideal velocity of gas expanded isentropically from (t, p) to p_exit.

    V = sqrt(2 * cp * T * (1 - (p_exit / p)^((gamma - 1) / gamma)))
    Returns 0 if the gas is already at or below the exit pressure.
    """
    if p <= p_exit:
        return 0.0
    k = (gamma - 1.0) / gamma
    return (2.0 * cp * t * (1.0 - (p_exit / p) ** k)) ** 0.5
