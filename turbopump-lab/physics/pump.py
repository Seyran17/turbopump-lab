"""
Pump model: steady-state, steady-flow, adiabatic, incompressible liquid.

First law for an SSSF pump (KE and PE changes neglected):
    W_in = m_dot * (h_out - h_in)
For an incompressible liquid, the ideal (isentropic) work is v * dP, so
    W_in = m_dot * dP / (rho * eta)
The work lost to inefficiency shows up as a small temperature rise:
    dT = (1 - eta) / eta * dP / (rho * c)
"""

from dataclasses import dataclass


@dataclass
class PumpResult:
    m_dot: float      # mass flow [kg/s]
    p_in: float       # inlet pressure [Pa]
    p_out: float      # outlet pressure [Pa]
    t_in: float       # inlet temperature [K]
    t_out: float      # outlet temperature [K]
    power: float      # shaft power absorbed [W]
    power_ideal: float  # isentropic power [W]


def pump(m_dot, rho, c_liquid, t_in, p_in, p_out, eta):
    """Return the operating point of one pump.

    m_dot    mass flow rate [kg/s]
    rho      liquid density [kg/m^3]
    c_liquid liquid specific heat [J/kg-K]
    t_in     inlet temperature [K]
    p_in     inlet pressure [Pa]
    p_out    outlet pressure [Pa]
    eta      isentropic efficiency [0-1]
    """
    if not 0.0 < eta <= 1.0:
        raise ValueError("Pump efficiency must be between 0 and 1.")
    dp = p_out - p_in
    power_ideal = m_dot * dp / rho
    power = power_ideal / eta
    t_out = t_in + (1.0 - eta) / eta * dp / (rho * c_liquid)
    return PumpResult(m_dot, p_in, p_out, t_in, t_out, power, power_ideal)


def efficiency_from_curve(m_dot_main, dp, m_design, dp_ref, eta_peak, k):
    """Pump efficiency from a parabolic efficiency curve around the best efficiency point.

    By the pump affinity laws, flow scales with shaft speed (Q ~ N) and pressure rise
    with speed squared (dP ~ N^2). So the ratio Q / sqrt(dP) is fixed at the best point.
    phi = (m_dot / m_design) / sqrt(dP / dP_ref) equals 1 at the best efficiency point.
    Returns (eta, phi).
    """
    phi = (m_dot_main / m_design) / (dp / dp_ref) ** 0.5
    eta = eta_peak * (1.0 - k * (phi - 1.0) ** 2)
    return max(eta, 0.20), phi
