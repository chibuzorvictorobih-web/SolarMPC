"""Hourly, AC-coupled PV/battery dispatch and rolling-horizon linear MPC."""
from dataclasses import dataclass
import numpy as np
import pandas as pd
from scipy.optimize import linprog
from scipy.sparse import lil_matrix

COLS = ["timestamp", "pv_kw", "load_kw", "tariff_per_kwh"]

@dataclass(frozen=True)
class Battery:
    capacity: float = 20.
    power: float = 5.
    min_soc: float = .1
    max_soc: float = .9
    initial_soc: float = .5
    charge_eff: float = .95
    discharge_eff: float = .95
    wear_cost: float = .015

    def __post_init__(self):
        vals = np.asarray(list(vars(self).values()), dtype=float)
        if not np.isfinite(vals).all():
            raise ValueError("Battery parameters must be finite.")
        if not (self.capacity > 0 and self.power > 0 and
                0 <= self.min_soc < self.max_soc <= 1 and
                self.min_soc <= self.initial_soc <= self.max_soc and
                0 < self.charge_eff <= 1 and 0 < self.discharge_eff <= 1 and
                self.wear_cost >= 0):
            raise ValueError("Invalid battery parameters or state-of-charge bounds.")

    @property
    def low(self): return self.capacity * self.min_soc
    @property
    def high(self): return self.capacity * self.max_soc
    @property
    def initial(self): return self.capacity * self.initial_soc


def make_profile(days=3, pv_peak=10., load_scale=4., weather="Variable cloud", seed=42):
    """Deterministic illustrative profiles, not measured data."""
    if not 1 <= days <= 31 or pv_peak < 0 or load_scale < 0:
        raise ValueError("Invalid example profile parameters.")
    rng = np.random.default_rng(seed)
    t = np.arange(days * 24)
    hour = t % 24
    sun = np.maximum(0., np.sin(np.pi * (hour - 6) / 12))
    cloud = {"Clear sky": 1., "Variable cloud": .82, "Overcast": .35}[weather]
    modulation = np.ones(len(t)) if weather == "Clear sky" else np.clip(cloud + rng.normal(0, .13, len(t)), .12, 1)
    pv = pv_peak * sun * modulation
    load = load_scale * (.48 + .27 * np.exp(-((hour-8)/2.5)**2) +
                         .62 * np.exp(-((hour-19)/3.)**2))
    load *= rng.uniform(.91, 1.09, len(t))
    tariff = np.where((hour >= 17) & (hour < 22), .42,
                     np.where(hour < 6, .12, .24))
    return pd.DataFrame({"timestamp": pd.date_range("2026-01-01", periods=len(t), freq="h"),
                         "pv_kw": pv, "load_kw": load, "tariff_per_kwh": tariff})


def validate_profile(df):
    if not set(COLS).issubset(df.columns):
        raise ValueError("CSV requires: " + ", ".join(COLS))
    if not 2 <= len(df) <= 744:
        raise ValueError("Supply 2–744 consecutive hourly observations.")
    out = df[COLS].copy()
    out["timestamp"] = pd.to_datetime(out.timestamp, errors="raise")
    if out.timestamp.isna().any() or not out.timestamp.diff().iloc[1:].eq(pd.Timedelta(hours=1)).all():
        raise ValueError("Timestamps must be valid, ordered, unique and exactly one hour apart.")
    for col in COLS[1:]:
        out[col] = pd.to_numeric(out[col], errors="raise")
        v = out[col].to_numpy(dtype=float)
        if not np.isfinite(v).all() or (v < 0).any():
            raise ValueError(f"{col} must contain finite nonnegative values.")
    return out.reset_index(drop=True)


def forecasts(pv, load, t, n, error, rng):
    """Synthetic forecast-error experiment: actual current interval is known;
    future samples are perturbed by errors increasing with lead time.
    This is not an independently trained forecasting model."""
    p, d = pv[t:t+n].copy(), load[t:t+n].copy()
    scale = error * np.sqrt(np.arange(n) / max(1, n-1))
    return np.maximum(0, p * (1 + rng.normal(0, scale))), np.maximum(0, d * (1 + rng.normal(0, scale)))


def plan(pv, load, tariff, energy, b, terminal_value=0., grid_charging=True):
    """LP variables per hour: import, charge, discharge, curtail, end energy.
    Minimise import cost + AC battery throughput charge."""
    n = len(pv)
    g, c, d, s, e = [np.arange(i*n, (i+1)*n) for i in range(5)]
    obj = np.zeros(5*n)
    obj[g] = tariff
    obj[c] = obj[d] = b.wear_cost + 1e-7
    obj[e[-1]] = -terminal_value
    eq = lil_matrix((2*n, 5*n))
    rhs = np.zeros(2*n)
    bounds = [(0, None)] * (5*n)
    for i in range(n):
        eq[i, g[i]], eq[i, c[i]], eq[i, d[i]], eq[i, s[i]] = 1, -1, 1, -1
        rhs[i] = load[i] - pv[i]
        eq[n+i, e[i]], eq[n+i, c[i]], eq[n+i, d[i]] = 1, -b.charge_eff, 1/b.discharge_eff
        if i: eq[n+i, e[i-1]] = -1
        else: rhs[n+i] = energy
        bounds[c[i]] = (0, b.power if grid_charging else min(b.power, max(0., pv[i]-load[i])))
        bounds[d[i]] = (0, min(b.power, max(0., load[i]-pv[i])))
        bounds[s[i]] = (0, pv[i])
        bounds[e[i]] = (b.low, b.high)
    result = linprog(obj, A_eq=eq.tocsr(), b_eq=rhs, bounds=bounds, method="highs")
    if not result.success:
        raise RuntimeError("Dispatch optimisation failed: " + result.message)
    return result.x[c], result.x[d]


def simulate(profile, b, controller="mpc", horizon=24, error=.1, seed=42, grid_charging=True):
    if controller not in {"mpc", "rule"} or not 1 <= horizon <= 72 or not 0 <= error <= 1:
        raise ValueError("Invalid controller, horizon or forecast error.")
    df = validate_profile(profile)
    pv, load, price = (df[x].to_numpy(dtype=float) for x in COLS[1:])
    rng = np.random.default_rng(seed)
    energy = b.initial
    rows = []
    for t in range(len(df)):
        if controller == "mpc":
            n = min(horizon, len(df)-t)
            f_pv, f_load = forecasts(pv, load, t, n, error, rng)
            charge, discharge = plan(f_pv, f_load, price[t:t+n], energy, b,
                                     terminal_value=float(price.mean()) / b.charge_eff,
                                     grid_charging=grid_charging)
            c, d = float(charge[0]), float(discharge[0])
        else:
            c = min(b.power, max(0., pv[t]-load[t]), max(0., b.high-energy)/b.charge_eff)
            d = min(b.power, max(0., load[t]-pv[t]), max(0., energy-b.low)*b.discharge_eff)
        # Clip insignificant numerical noise and respect physical energy bounds.
        c = min(max(0., c), b.power, max(0., b.high-energy)/b.charge_eff)
        d = min(max(0., d), b.power, max(0., energy-b.low)*b.discharge_eff)
        net = load[t] - pv[t] + c - d
        grid, curtail = max(0., net), max(0., -net)
        start = energy
        energy += b.charge_eff*c - d/b.discharge_eff
        rows.append((start, energy, 100*energy/b.capacity, c, d, grid, curtail,
                     grid*price[t], (c+d)*b.wear_cost))
    names = ["energy_start_kwh", "energy_end_kwh", "soc_pct", "charge_kw", "discharge_kw",
             "grid_kw", "curtail_kw", "energy_cost", "wear_cost"]
    return pd.concat([df, pd.DataFrame(rows, columns=names)], axis=1)


def metrics(df, b, reference_tariff=None):
    ref = float(df.tariff_per_kwh.mean()) if reference_tariff is None else reference_tariff
    energy_cost = float(df.energy_cost.sum())
    wear = float(df.wear_cost.sum())
    end = float(df.energy_end_kwh.iloc[-1])
    # Signed terminal energy valuation, not a billed charge. Replacement uses AC input.
    adjustment = (b.initial-end) / b.charge_eff * ref
    base = float(df.pv_kw.sum())
    return {"energy_cost": energy_cost, "wear_cost": wear, "operating_cost": energy_cost+wear,
            "terminal_adjustment": adjustment, "adjusted_cost": energy_cost+wear+adjustment,
            "grid_kwh": float(df.grid_kw.sum()), "peak_grid_kw": float(df.grid_kw.max()),
            "curtail_kwh": float(df.curtail_kw.sum()), "pv_utilisation_pct":
            100*(1-float(df.curtail_kw.sum())/base) if base > 0 else np.nan,
            "throughput_kwh": float((df.charge_kw+df.discharge_kw).sum()),
            "end_soc_pct": 100*end/b.capacity}
