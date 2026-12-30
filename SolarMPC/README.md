# SolarMPC

**Predictive Control of a Solar PV–Battery System**

An interactive engineering laboratory for evaluating battery dispatch in a grid-connected solar microgrid. Compare rolling-horizon model predictive control (MPC) against a conventional solar-first rule-based controller using identical hourly load, generation, battery parameters and tariffs.

## Features

- Adjustable PV generation, weather, demand, time-of-use tariffs and battery parameters.
- Configurable prediction horizon, forecast perturbation and grid-charging policy.
- Constrained linear optimisation using SciPy's HiGHS solver at every hourly interval.
- Controller comparison: electricity cost, battery throughput cost, terminal energy adjustment, energy imports, peak demand, PV curtailment and state of charge.
- Labelled interactive charts, numerical tables and downloadable hourly results and settings.
- Built-in reproducible scenarios and support for user-supplied hourly CSV data.
- Automated numerical and application tests.

## Quick start

Use Python 3.12. From the directory containing `app.py`:

```bash
python -m venv .venv
```

Activate the environment on Windows:

```powershell
.venv\Scripts\Activate.ps1
```

Or on macOS/Linux:

```bash
source .venv/bin/activate
```

Install and launch:

```bash
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

The terminal displays the local address. The default three-day scenario runs automatically. Change parameters in the sidebar and select **Run simulation** to calculate a new scenario. Expand the sidebar on smaller screens.

## Deploy to Streamlit Community Cloud

1. Extract the project archive.
2. Create a GitHub repository named `SolarMPC`.
3. Upload the **contents** of the extracted SolarMPC folder (including hidden configuration folders) to the repository root.
4. Open [Streamlit Community Cloud](https://share.streamlit.io/) and create an app using the repository.
5. Choose the repository branch and set the main file path to `app.py`.
6. In advanced settings select Python 3.12, then deploy.

No API key, external data service or secret is required. The application dependencies are pinned to the versions used in the test environment. No database or account details are needed.

## Data format

The built-in profiles are synthetic, hourly, and deterministic for a fixed seed. Alternatively upload a CSV with 2–744 consecutive, unique, chronologically ordered hourly timestamps. The supplied `data/example_profile.csv` illustrates the format.

| Column | Meaning | Unit |
|---|---|---|
| timestamp | Beginning of each interval (ISO date and time) | hour |
| pv_kw | Average available AC PV generation during interval | kW |
| load_kw | Average demand during interval | kW |
| tariff_per_kwh | Grid energy purchase price | selected currency/kWh |

All numeric values must be finite and nonnegative. Tariff and throughput-cost values must use the same currency. Currency selection labels results; it does not perform exchange-rate conversion. Example tariffs are illustrative rather than market data. Missing, duplicate, irregular or nonnumeric observations are rejected.

## Engineering formulation

The system is represented as a single AC bus with unlimited grid import, no export, and controllable PV curtailment. Each interval is one hour. The dispatch variables are grid import, battery charging, battery discharging, curtailment and ending stored energy.

Power balance:

```text
PV + grid_import + discharge = load + charge + curtailment
```

Battery state equation:

```text
E_next = E + charge_efficiency × charge × dt
           − discharge × dt / discharge_efficiency
SOC (%) = 100 × E / battery_capacity
```

Constraints:

- Minimum SOC × capacity ≤ E ≤ maximum SOC × capacity.
- Charge and discharge cannot exceed the specified power limit.
- Discharge is bounded by instantaneous residual demand.
- If grid charging is disabled, charge is bounded by instantaneous PV surplus.
- Grid import and curtailment are nonnegative; curtailment cannot exceed available PV.

The rolling-horizon linear objective minimises the sum of grid energy cost and an optional charge/discharge throughput cost, less a terminal stored-energy credit. A negligible additional throughput penalty breaks ties. This formulation discourages simultaneous charge/discharge without introducing binary variables under the nonnegative prices and efficiency limits used here.

For each hour, the controller receives the present PV, load and battery state, builds a prediction over the horizon, solves the linear programme, implements only the first action and repeats at the next hour. The final hour of the horizon is assigned a stored-energy value equal to the mean scenario energy tariff divided by charging efficiency. Tariffs are treated as known in advance.

Forecast experiments use the underlying scenario's future PV and load values with synthetic, lead-time-dependent multiplicative Gaussian perturbations. The present interval is known exactly. A fixed seed is used for repeatability. This is a controlled simulation of imperfect forecasts, not an independent or operational forecasting method. A zero setting provides perfect scenario foresight.

The benchmark charges from available PV surplus and discharges to cover residual load, subject to the same physical limits. It does not intentionally charge from the grid or anticipate tariffs. Disabling grid charging in MPC isolates the value of anticipatory scheduling more closely; enabling it allows tariff arbitrage.

## Performance interpretation

- **Grid purchases:** sum of hourly grid energy multiplied by the applicable tariff.
- **Throughput cost:** user-defined cost multiplied by total AC charging and discharging energy.
- **Operating cost:** grid purchases plus throughput cost.
- **End-energy adjustment:** (initial stored energy − final stored energy) / charge efficiency × mean tariff.
- **Adjusted total:** operating cost plus end-energy adjustment. This compares controllers with unequal final SOC using a common replacement-energy valuation; it is not a billed cost.
- **Adjusted cost reduction:** (benchmark adjusted cost − MPC adjusted cost) / benchmark adjusted cost × 100; undefined when the benchmark cost is zero or negative.
- **PV not curtailed:** fraction of available PV not discarded; undefined when generation is zero. This is not the share of load served by PV.
- **Battery throughput:** total AC charge plus discharge energy, not equivalent full cycles.

Negative cost reduction means MPC performed worse. Cost reduction does not imply a reduction in peak import or total grid energy: the optimisation targets operating economics, not these secondary measures.

### Reproducible example

Default settings: 72 hours, 10 kW PV peak, 4 kW reference load, variable clouds, 20 kWh / 5 kW battery, 10–90% SOC, initial 50%, charge and discharge efficiencies 95%, 24-hour prediction horizon, 10% forecast-noise setting, grid charging enabled. Example tariff: USD 0.12 before 06:00, USD 0.42 from 17:00 to 21:59, USD 0.24 otherwise; throughput cost USD 0.015/kWh.

| Metric | MPC | Rule-based |
|---|---:|---:|
| Grid purchases (USD) | 11.62 | 12.65 |
| Operating cost (USD) | 13.38 | 14.21 |
| Adjusted total (USD) | 15.47 | 16.29 |
| Grid import (kWh) | 62.14 | 60.85 |
| Peak grid import (kW) | 5.92 | 2.88 |
| Final SOC (%) | 10.00 | 10.00 |

The adjusted cost reduction in this illustrative case is approximately 5.1%. Results may exhibit small numerical differences across solver versions.

## Validation

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Tests cover power and battery energy conservation, state and power limits, simultaneous charging/discharging, a hand-checkable two-hour arbitrage example, grid charging policy, reproducibility, zero-generation/zero-load cases, invalid inputs, terminal cost calculations, short horizons and Streamlit interaction. GitHub Actions runs the suite on push and pull request.

## Project structure

```text
SolarMPC/
├── app.py                     Dashboard and result exports
├── engine.py                  Profiles, validation, MPC and benchmark
├── data/example_profile.csv    Sample hourly data
├── tests/                     Numerical and dashboard tests
├── .streamlit/config.toml      Interface theme and server settings
├── .github/workflows/tests.yml  Continuous testing
├── requirements.txt           Runtime dependencies
├── requirements-dev.txt       Test dependencies
└── README.md                  Setup, model and interpretation
```

## Scope and limitations

This is an educational simulation, not a validated live energy-management system. The model neglects battery temperature, voltage, detailed degradation, AC inverter clipping, grid import constraints, demand charges and export payments. Prices and example profiles are illustrative; actual savings are not guaranteed. The controller requires a separate forecasting system and hardware validation for real operation.

## Technical foundations

- Linear programming and receding-horizon control.
- SciPy HiGHS linear optimisation interface: https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.linprog.html
- Streamlit interface: https://streamlit.io/
