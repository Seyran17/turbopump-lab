"""
Hand-calculation check for the report.

Run with:   python3 validation_check.py

Works through the baseline case step by step with plain arithmetic, then compares
against the model in physics/system.py. The two should agree to round-off.
"""

from physics import Inputs, solve
from physics import properties as pr

x = Inputs()   # baseline: 100 bar, 250 kg/s, 900 K, PR 20, eta_t 0.60, eta_p 0.70, O/F 2.6, 3 bar tanks

# ---- Hand calculation ------------------------------------------------------
m_f = 250 / 3.6                       # main fuel flow [kg/s]
m_o = 250 * 2.6 / 3.6                 # main LOX flow [kg/s]
p_d = 1.25 * 100e5                    # pump discharge [Pa]
dp = p_d - 3e5                        # pump pressure rise [Pa]
a_f = dp / (810 * 0.70)               # fuel pump work per kg [J/kg]
a_o = dp / (1141 * 0.70)              # LOX pump work per kg [J/kg]
w_t = 2000 * 900 * 0.60 * (1 - 20 ** (-0.2 / 1.2))   # turbine work per kg gas [J/kg]
s_f = 1 / 1.35                        # fuel share of GG bleed
s_o = 0.35 / 1.35                     # LOX share of GG bleed
m_gg = (a_f * m_f + a_o * m_o) / (0.98 * w_t - (a_f * s_f + a_o * s_o))
W_pumps = a_f * (m_f + s_f * m_gg) + a_o * (m_o + s_o * m_gg)
T_out = 900 - w_t / 2000

hand = {"m_gg": m_gg, "w_pumps": W_pumps, "turbine_specific_work": w_t, "turbine_t_out": T_out}

# ---- Model -------------------------------------------------------------------
r = solve(x)

print(f"{'Quantity':28s}{'Hand calc':>16s}{'Model':>16s}{'Rel. diff':>12s}")
for k, v in hand.items():
    diff = abs(r[k] - v) / abs(v)
    print(f"{k:28s}{v:16.4f}{r[k]:16.4f}{diff:12.1e}")

print("\nConservation residuals (should be ~0):")
print(f"  Energy  (eta_mech*W_t - W_pumps): {r['res_energy']:.3e} W")
print(f"  Mass    (pumped - delivered):     {r['res_mass']:.3e} kg/s")
print(f"  Turbine first law:                {r['res_turbine_first_law']:.3e} W")
