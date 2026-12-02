"""
Fluid properties and fixed model constants for the turbopump simulator.

All values are SI units unless the name says otherwise.
These are approximate, textbook-level values. Cite your sources for them in the report.
"""

# ---------------------------------------------------------------------------
# Liquid propellants (treated as incompressible)
# ---------------------------------------------------------------------------
RHO_LOX = 1141.0      # density of liquid oxygen [kg/m^3]
RHO_RP1 = 810.0       # density of RP-1 kerosene [kg/m^3]
CP_LOX = 1700.0       # specific heat of liquid oxygen [J/kg-K]
CP_RP1 = 2000.0       # specific heat of RP-1 [J/kg-K]
T_LOX_TANK = 90.0     # LOX storage temperature [K]
T_RP1_TANK = 290.0    # RP-1 storage temperature [K]

# ---------------------------------------------------------------------------
# Turbine drive gas (fuel-rich gas-generator products, ideal gas)
# ---------------------------------------------------------------------------
CP_GG = 2000.0        # constant specific heat of turbine gas [J/kg-K]
GAMMA_GG = 1.2        # ratio of specific heats of turbine gas [-]
GG_MIXTURE_RATIO = 0.35   # O/F of the fuel-rich gas generator [-]

# ---------------------------------------------------------------------------
# Main combustion chamber gas (used only for the nozzle / thrust estimate)
# ---------------------------------------------------------------------------
T_CHAMBER = 3500.0    # main chamber temperature [K]
GAMMA_CHAMBER = 1.2   # ratio of specific heats of chamber gas [-]
R_CHAMBER = 378.0     # gas constant of chamber gas [J/kg-K]

# ---------------------------------------------------------------------------
# Plumbing and machine assumptions
# ---------------------------------------------------------------------------
P_AMBIENT_BAR = 1.0           # sea-level ambient pressure [bar]
DISCHARGE_FACTOR = 1.25       # pump discharge = 1.25 x chamber pressure (injector + line losses)
GG_PRESSURE_FACTOR = 0.80     # turbine inlet pressure = 0.80 x pump discharge
MECH_EFFICIENCY = 0.98        # shaft / bearing mechanical efficiency [-]
G0 = 9.80665                  # standard gravity [m/s^2]

# ---------------------------------------------------------------------------
# Shaft speed (pump affinity law: pressure rise ~ N^2)
# ---------------------------------------------------------------------------
N_REF_RPM = 20000.0           # shaft speed at the reference pressure rise [rpm]
DP_REF_BAR = 122.0            # reference pump pressure rise [bar]

# ---------------------------------------------------------------------------
# Operating limits used for warnings
# ---------------------------------------------------------------------------
T_BLADE_LIMIT = 1000.0        # max turbine inlet temperature [K]
N_MAX_RPM = 36000.0           # shaft overspeed limit [rpm]
P_TANK_MIN_BAR = 2.0          # below this, pump inlet cavitation risk [bar]
GG_FRACTION_LIMIT = 0.06      # above this, gas-generator loss is excessive [-]

BAR = 1.0e5                   # 1 bar in Pa

# ---------------------------------------------------------------------------
# Pump efficiency curve (used when Inputs.pump_eff_curve is True)
#   Flow coefficient ratio  phi = (m_dot / M_DESIGN) / sqrt(dP / DP_REF)
#   (affinity laws: Q ~ N and dP ~ N^2, so Q/sqrt(dP) is fixed at the best point)
#   eta = ETA_PUMP_PEAK * (1 - PUMP_CURVE_K * (phi - 1)^2)
# ---------------------------------------------------------------------------
M_DESIGN = 250.0              # main flow at the pump's best efficiency point at DP_REF [kg/s]
ETA_PUMP_PEAK = 0.80          # best (peak) pump efficiency [-]
PUMP_CURVE_K = 2.5            # how quickly efficiency falls away from the best point [-]
