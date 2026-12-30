"""SolarMPC interactive engineering laboratory."""
from io import BytesIO
import altair as alt
import numpy as np
import pandas as pd
import streamlit as st
from engine import Battery, make_profile, validate_profile, simulate, metrics

st.set_page_config(page_title="SolarMPC", page_icon="☀️", layout="wide")
st.title("SolarMPC")
st.subheader("Predictive Control of a Solar PV–Battery System")
st.write("Compare rolling-horizon model predictive control with a conventional solar-first battery controller under the same demand, PV generation and electricity tariffs.")

@st.cache_data(show_spinner=False, max_entries=12)
def calculate(profile, battery, horizon, error, grid_charging):
    mpc = simulate(profile, battery, "mpc", horizon, error, grid_charging=grid_charging)
    rule = simulate(profile, battery, "rule")
    return mpc, rule

def csv_bytes(df):
    return df.to_csv(index=False).encode("utf-8")

def series_chart(df, fields, ylabel, title):
    colors = ["#006B70", "#A74700", "#433E9B", "#53616B"]
    columns = list(fields)
    long = df[["timestamp"]+columns].rename(columns=fields).melt("timestamp", var_name="Series", value_name="Value")
    names = list(fields.values())
    chart = alt.Chart(long, title=alt.Title(title, anchor="start", fontSize=15)).mark_line(strokeWidth=2.3).encode(
        x=alt.X("timestamp:T", title="Time"),
        y=alt.Y("Value:Q", title=ylabel, scale=alt.Scale(zero=True)),
        color=alt.Color("Series:N", scale=alt.Scale(domain=names, range=colors[:len(names)]), legend=alt.Legend(orient="top", title=None, columns=2)),
        strokeDash=alt.StrokeDash("Series:N", scale=alt.Scale(domain=names, range=[[1,0],[7,4],[2,3],[9,3,2,3]][:len(names)]), legend=None),
        tooltip=[alt.Tooltip("timestamp:T", title="Time", format="%b %d, %H:%M"), "Series:N", alt.Tooltip("Value:Q", format=".3f")]
    ).properties(height=300).interactive()
    st.altair_chart(chart, width="stretch", theme=None)

with st.sidebar:
    st.header("Scenario settings")
    source = st.radio("Input data", ["Example scenario", "Upload hourly CSV"])
    upload = None
    if source == "Upload hourly CSV":
        upload = st.file_uploader("Hourly PV, load and tariff data", type=["csv"], help="Required columns: timestamp, pv_kw, load_kw, tariff_per_kwh.")
        st.download_button("Download example CSV", csv_bytes(make_profile(1)), "example_profile.csv", "text/csv")
    with st.form("parameters"):
        if source == "Example scenario":
            days = st.slider("Simulation days", 1, 14, 3)
            weather = st.selectbox("Solar conditions", ["Variable cloud", "Clear sky", "Overcast"])
            peak = st.number_input("PV peak rating (kW)", 0., 1000., 10., step=1.)
            load = st.number_input("Reference load (kW)", 0., 1000., 4., step=.5)
            tariff_unit = st.selectbox("Tariff currency", ["USD", "EUR", "NGN", "GBP", "Currency units"])
            offpeak = st.number_input("Off-peak tariff (per kWh)", 0., 10000., .12, step=.01, format="%.3f")
            standard = st.number_input("Standard tariff (per kWh)", 0., 10000., .24, step=.01, format="%.3f")
            peak_tariff = st.number_input("Peak tariff (per kWh)", 0., 10000., .42, step=.01, format="%.3f")
        else:
            tariff_unit = st.selectbox("Tariff currency", ["USD", "EUR", "NGN", "GBP", "Currency units"])
        st.subheader("Battery")
        capacity = st.number_input("Nominal capacity (kWh)", 0.1, 10000., 20., step=1.)
        power = st.number_input("Charge/discharge limit (kW)", .1, 1000., 5., step=.5)
        bounds = st.slider("Allowed state of charge (%)", 0, 100, (10, 90), step=5)
        initial = st.slider("Initial state of charge (%)", 0, 100, 50, step=5)
        eff_c = st.slider("Charge efficiency (%)", 50, 100, 95)
        eff_d = st.slider("Discharge efficiency (%)", 50, 100, 95)
        wear = st.number_input("Battery throughput cost (per kWh)", 0., 10000., .015, step=.005, format="%.3f")
        st.subheader("Predictive controller")
        horizon = st.slider("Prediction horizon (hours)", 1, 48, 24)
        error = st.slider("Forecast noise at horizon end (%)", 0, 50, 10, help="Synthetic multiplicative forecast perturbation, not a measured forecasting accuracy.")
        grid_charge = st.checkbox("Allow grid charging in MPC", value=True)
        submit = st.form_submit_button("Run simulation", type="primary", width="stretch")
    st.caption("Changes take effect when you run the simulation.")

# Store an immutable submitted scenario; editing the form does not relabel old results.
if submit:
    try:
        battery = Battery(capacity, power, bounds[0]/100, bounds[1]/100, initial/100, eff_c/100, eff_d/100, wear)
        if source == "Upload hourly CSV":
            if upload is None:
                raise ValueError("Upload an hourly CSV before running.")
            profile = validate_profile(pd.read_csv(BytesIO(upload.getvalue())))
            label = "Uploaded hourly data"
        else:
            profile = make_profile(days, peak, load, weather)
            hour = profile.timestamp.dt.hour
            profile["tariff_per_kwh"] = np.select([hour < 6, (hour >= 17)&(hour < 22)], [offpeak, peak_tariff], default=standard)
            label = f"Example · {weather}"
        with st.spinner("Solving hourly dispatch and checking the benchmark…"):
            mpc, rule = calculate(profile, battery, horizon, error/100, grid_charge)
        st.session_state.result = (mpc, rule, battery, horizon, error, grid_charge, tariff_unit, label)
    except (ValueError, RuntimeError, TypeError, OverflowError) as exc:
        st.error(f"Scenario could not run: {exc}")
elif "result" not in st.session_state:
    battery = Battery()
    with st.spinner("Running the default example…"):
        mpc, rule = calculate(make_profile(), battery, 24, .10, True)
    st.session_state.result = (mpc, rule, battery, 24, 10, True, "USD", "Example · Variable cloud")

if "result" not in st.session_state:
    st.stop()

mpc, rule, battery, horizon, error, grid_charge, currency, label = st.session_state.result
m, r = metrics(mpc, battery), metrics(rule, battery)
savings = r["adjusted_cost"] - m["adjusted_cost"]
relative = 100*savings/r["adjusted_cost"] if r["adjusted_cost"] > 1e-9 else None
st.caption(f"Displayed run: {label} | {len(mpc)} hours | {battery.capacity:g} kWh battery | {horizon} h horizon | {error}% forecast noise | MPC grid charging {'allowed' if grid_charge else 'disabled'}")
st.header("Controller comparison")
a, b, c = st.columns(3)
a.metric(f"MPC adjusted cost ({currency})", f"{m['adjusted_cost']:,.2f}")
b.metric(f"Rule-based adjusted cost ({currency})", f"{r['adjusted_cost']:,.2f}")
c.metric("Adjusted cost reduction", f"{relative:.1f}%" if relative is not None else "Not defined", f"{savings:+,.2f} {currency}", delta_color="normal")
st.caption("Adjusted cost includes electricity purchases, battery throughput cost and a signed valuation of the difference in final stored energy. It is not the electricity bill. A negative reduction means MPC cost more.")
tabs = st.tabs(["Performance", "Dispatch & SOC", "Inputs & results", "Model & assumptions"])
with tabs[0]:
    labels = {
        "energy_cost": ("Grid purchases", currency), "wear_cost": ("Battery throughput cost", currency),
        "operating_cost": ("Operating cost", currency), "terminal_adjustment": ("End-energy adjustment", currency),
        "adjusted_cost": ("Adjusted total", currency), "grid_kwh": ("Grid energy imported", "kWh"),
        "peak_grid_kw": ("Peak grid import", "kW"), "curtail_kwh": ("PV energy curtailed", "kWh"),
        "pv_utilisation_pct": ("PV not curtailed", "%"), "throughput_kwh": ("Battery AC throughput", "kWh"),
        "end_soc_pct": ("Final state of charge", "%")}
    comparison = pd.DataFrame([{"Metric": name, "Unit": unit, "MPC": m[k], "Rule-based": r[k]} for k,(name,unit) in labels.items()])
    st.dataframe(comparison, hide_index=True, width="stretch", column_config={"MPC":st.column_config.NumberColumn(format="%.2f"), "Rule-based":st.column_config.NumberColumn(format="%.2f")})
    st.download_button("Download comparison CSV", csv_bytes(comparison), "controller_comparison.csv", "text/csv")
    combined = pd.DataFrame({"timestamp": mpc.timestamp, "mpc_grid":mpc.grid_kw, "rule_grid":rule.grid_kw,
                             "mpc_cost": (mpc.energy_cost+mpc.wear_cost).cumsum(), "rule_cost":(rule.energy_cost+rule.wear_cost).cumsum()})
    series_chart(combined, {"mpc_grid":"MPC","rule_grid":"Rule-based"}, "Grid import (kW)", "Grid demand")
    series_chart(combined, {"mpc_cost":"MPC","rule_cost":"Rule-based"}, f"Operating cost ({currency})", "Cumulative operating cost (before terminal adjustment)")
with tabs[1]:
    soc = pd.DataFrame({"timestamp":mpc.timestamp, "mpc":mpc.soc_pct,"rule":rule.soc_pct,
                        "min":battery.min_soc*100,"max":battery.max_soc*100})
    series_chart(soc, {"mpc":"MPC","rule":"Rule-based","min":"Minimum SOC","max":"Maximum SOC"}, "End-of-hour SOC (%)", "Battery state of charge")
    choice = st.radio("Controller to inspect", ["MPC", "Rule-based"], horizontal=True)
    selected = mpc if choice == "MPC" else rule
    series_chart(selected, {"pv_kw":"PV generation","load_kw":"Load","grid_kw":"Grid import","curtail_kw":"PV curtailed"}, "Power (kW)", f"{choice} · AC power balance")
    series_chart(selected, {"charge_kw":"Charge","discharge_kw":"Discharge"}, "Power (kW)", f"{choice} · Battery dispatch")
    st.caption("Both charge and discharge are plotted as positive magnitudes. SOC values are recorded at the end of each hourly interval.")
with tabs[2]:
    series_chart(mpc, {"pv_kw":"PV generation","load_kw":"Load"}, "Power (kW)", "Actual input profiles")
    series_chart(mpc, {"tariff_per_kwh":"Electricity tariff"}, f"{currency}/kWh", "Time-of-use tariff")
    st.write("The table and CSV provide the numerical data underlying every chart.")
    st.dataframe(mpc, hide_index=True, width="stretch")
    x, y, z = st.columns(3)
    x.download_button("Download MPC CSV", csv_bytes(mpc), "mpc_dispatch.csv", "text/csv")
    y.download_button("Download benchmark CSV", csv_bytes(rule), "rule_dispatch.csv", "text/csv")
    z.download_button("Download input CSV", csv_bytes(mpc[["timestamp","pv_kw","load_kw","tariff_per_kwh"]]), "input_profile.csv", "text/csv")
    run_config = pd.DataFrame([dict(vars(battery), horizon_hours=horizon, forecast_noise_pct=error,
                                    grid_charging=grid_charge, currency=currency, scenario=label, random_seed=42)])
    st.download_button("Download run settings", csv_bytes(run_config), "run_settings.csv", "text/csv")
with tabs[3]:
    st.markdown("""
### How the controllers work
**MPC:** solve a constrained linear programme over the prediction horizon, apply only its first action, update battery energy, and solve again at the next hour. Future PV and demand are represented by perturbed scenario values, with the current interval known exactly. Tariffs are assumed known. The rule-based benchmark charges from PV surplus and discharges to cover demand when PV is insufficient; it does not anticipate future prices or charge from the grid.

**Power and energy balance:** positive charge and discharge are AC-side powers. The grid covers remaining unmet demand. Surplus is curtailed; grid export is not modelled.
""")
    st.latex(r"P_{PV}+P_{grid}+P_{dis}=P_{load}+P_{ch}+P_{curt}")
    st.latex(r"E_{t+1}=E_t+\eta_c P_{ch}\Delta t-P_{dis}\Delta t/\eta_d")
    st.latex(r"\min\sum_{k=0}^{H-1}[\pi_k P_{grid,k}+c_w(P_{ch,k}+P_{dis,k})]\Delta t-vE_H")
    st.markdown("""
The terminal energy value is the mean scenario tariff divided by charge efficiency. Battery energy and power remain within their specified limits; the model also limits discharge to residual load and, if grid charging is disabled, charge to PV surplus. A small throughput tie-break penalty avoids unnecessary cycling.

**Comparison:** the signed end-energy adjustment values the energy needed to restore initial SOC (or credits energy above it), using the same reference price. It reduces bias from unequal final SOC but does not represent an actual transaction.

### Limitations
- Hourly, grid-connected, AC-coupled system with unlimited grid import and no export.
- Constant efficiencies and power limits; no thermal, voltage, degradation or inverter dynamics.
- Synthetic example data and forecast perturbations use a fixed random seed. They are not field measurements or a validated forecasting algorithm.
- The benchmark is intentionally simple; grid-charging permission can be disabled for a closer policy comparison.
- Results are for engineering exploration, not equipment sizing, financial guarantees or live plant control.
""")
