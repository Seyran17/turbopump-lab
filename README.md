# Rocket Turbopump Virtual Lab

**David Hovsepian** · Thermodynamics (AME 310)

An interactive simulator of a gas-generator rocket turbopump, built with Python and Streamlit.
A turbine, driven by hot gas from a gas generator, powers a fuel (RP-1) pump and a liquid
oxygen (LOX) pump on a shared shaft. A small bleed of the pumped propellant feeds the gas
generator; the rest goes to the main combustion chamber. The app solves the steady-state
mass and energy balances for every component and lets you explore how changing one
operating condition affects the whole system.

## Run it

```
python3 -m pip install -r requirements.txt
python3 -m streamlit run app.py
```

## Modes

- **Learning mode**: for someone new to turbopumps. Drag each component (tanks, pumps,
  turbine, gas generator, main chamber) into its place on the diagram; each correct part opens a
  short explanation with its thermodynamics and numbers from the model. Then trace the fuel,
  oxidizer and power paths, answer a five-question quiz, and the engine starts
- **System visualization**: animated diagram of the turbopump showing pressure, temperature
  and mass flow at the inlet and outlet of every component, with the liquid propellants and
  the hot gas shown separately. Combustion in the gas generator and main chamber, the exhaust
  plume and the spinning turbine and pump rotors change with the operating conditions.
  Click the fuel pump, LOX pump, turbine, gas generator or combustion chamber to inspect it:
  an explanation, its operating conditions, its parameters and its governing equation
- **Free-play mode**: change chamber pressure, mass flow, turbine inlet temperature, turbine
  pressure ratio, component efficiencies, mixture ratio and tank pressure, and see live results
  and parameter-sweep charts (press ▶ Play to step through each chart point by point)
- **Mission mode**: engineering challenges
  1. Reach a target chamber pressure without exceeding the turbine inlet temperature limit
  2. Maximize pump efficiency (from a pump efficiency curve) while keeping the required mass flow
  3. Find one operating point that satisfies several engineering constraints at once
  4. Investigate how the turbine pressure ratio affects overall performance
  5. Bonus missions: Damaged turbine, Heavy lifter
- **Comparison mode**: two operating conditions side by side
- **Live performance dashboard**: live graphs of chamber pressure, mass flow rate, turbine
  temperature, pump power and thrust, with a new reading every 0.1 s. The readings move to the
  model's operating point with a first-order response and small sensor noise, like engine telemetry
- **Validation and assumptions**: live mass and energy conservation checks, state points,
  and the full list of modeling assumptions

## Controls and status indicators

- Every parameter has a slider, a number box for typing an exact value, its unit, its minimum
  and maximum, a reset-to-default button and a tooltip that explains it.
- Green / yellow / red status indicators show every operating limit (turbine temperature,
  shaft speed, gas-generator share, turbine outlet pressure, pump inlet pressure), whether the
  inputs are inside the model's valid range, and the live mass and energy conservation checks.

## Thermodynamic model

| Component | Model |
|---|---|
| Pumps | Steady flow, adiabatic, incompressible liquid: W = ṁ·ΔP / (ρ·η) |
| Turbine | Steady flow, adiabatic, ideal gas with constant cp and γ, isentropic efficiency |
| Shaft | η_mech · W_turbine = W_fuel pump + W_LOX pump (solved for the gas-generator flow) |
| Nozzle | Isentropic expansion of the chamber gas to ambient pressure (thrust estimate) |
| Gas generator | Treated as a specified hot-gas source; combustion is not modeled |

All property values and assumptions are listed in `physics/properties.py` and on the
Validation page. `validation_check.py` compares a hand calculation with the model.

## Code layout

| File | Purpose |
|---|---|
| `app.py` | Streamlit user interface only (home screen and all modes) |
| `physics/properties.py` | Fluid properties, model constants and operating limits |
| `physics/pump.py` | Pump model and pump efficiency curve |
| `physics/turbine.py` | Turbine model (ideal gas, isentropic efficiency) |
| `physics/system.py` | Shaft power balance, state points, thrust, warnings, sweeps |
| `missions.py` | Mission definitions and scoring |
| `visuals.py` | Animated system diagram, live dashboard and charts (Plotly) |
| `learning.py` | Learning mode (drag-and-drop build, flow tracing and quiz) |
| `validation_check.py` | Hand calculation compared with the model |
| `assets/` | Home-screen image and component pictures |

## Image credits

All images (the component illustrations: tanks, pumps, turbine, gas generator 
and combustion chamber) were created by David Hovsepian using an AI image generator. 
They are illustrative, not exact hardware drawings.
