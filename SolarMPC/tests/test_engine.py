import numpy as np
import pandas as pd
import pytest
from engine import Battery, make_profile, validate_profile, simulate, metrics, plan

@pytest.mark.parametrize("mode", ["mpc", "rule"])
@pytest.mark.parametrize("weather", ["Clear sky", "Variable cloud", "Overcast"])
def test_constraints_and_conservation(mode, weather):
    b = Battery()
    d = simulate(make_profile(2, weather=weather), b, mode)
    np.testing.assert_allclose(d.pv_kw+d.grid_kw+d.discharge_kw,
                               d.load_kw+d.charge_kw+d.curtail_kw, atol=1e-8)
    np.testing.assert_allclose(d.energy_end_kwh, d.energy_start_kwh +
                               b.charge_eff*d.charge_kw-d.discharge_kw/b.discharge_eff, atol=1e-8)
    np.testing.assert_allclose(d.energy_start_kwh.iloc[1:], d.energy_end_kwh.iloc[:-1], atol=1e-8)
    assert d.energy_end_kwh.between(b.low-1e-8,b.high+1e-8).all()
    assert d.charge_kw.between(0,b.power+1e-8).all()
    assert d.discharge_kw.between(0,b.power+1e-8).all()
    assert (d.grid_kw >= 0).all()
    assert (d.curtail_kw <= d.pv_kw+1e-8).all()
    assert not ((d.charge_kw>1e-7)&(d.discharge_kw>1e-7)).any()
    assert d.energy_start_kwh.iloc[0]==b.initial

def test_known_two_hour_arbitrage():
    b=Battery(capacity=10,power=5,min_soc=0,max_soc=1,initial_soc=0,
              charge_eff=1,discharge_eff=1,wear_cost=0)
    c,d=plan(np.zeros(2),np.array([0.,5.]),np.array([.1,.5]),0,b)
    np.testing.assert_allclose(c,[5,0],atol=1e-6)
    np.testing.assert_allclose(d,[0,5],atol=1e-6)

def test_grid_charge_disabled():
    df=make_profile(2)
    d=simulate(df,Battery(),"mpc",grid_charging=False)
    assert (d.charge_kw <= np.maximum(0, d.pv_kw-d.load_kw)+1e-7).all()

def test_zero_pv_and_load():
    b=Battery()
    d=simulate(make_profile(1,pv_peak=0,load_scale=0),b)
    assert np.isfinite(d.select_dtypes("number")).all().all()
    assert np.isnan(metrics(d,b)["pv_utilisation_pct"])

def test_reproducibility():
    df=make_profile(1)
    pd.testing.assert_frame_equal(simulate(df,Battery()),simulate(df,Battery()))

@pytest.mark.parametrize("column,value", [("pv_kw",-1),("load_kw",np.nan),("tariff_per_kwh",np.inf)])
def test_invalid_numeric_data(column,value):
    df=make_profile(1)
    df.loc[0,column]=value
    with pytest.raises(ValueError): validate_profile(df)

def test_invalid_timestamps():
    df=make_profile(1)
    df.loc[1,"timestamp"]=df.loc[0,"timestamp"]
    with pytest.raises(ValueError): validate_profile(df)

def test_invalid_initial_soc():
    with pytest.raises(ValueError): Battery(initial_soc=.99)

def test_cost_identity():
    b=Battery()
    df=simulate(make_profile(1),b)
    m=metrics(df,b)
    assert m["energy_cost"] == pytest.approx((df.grid_kw*df.tariff_per_kwh).sum())
    assert m["adjusted_cost"] == pytest.approx(m["energy_cost"]+m["wear_cost"]+m["terminal_adjustment"])

def test_horizon_one_and_zero_tariff():
    df=make_profile(1)
    df["tariff_per_kwh"]=0.
    d=simulate(df,Battery(charge_eff=1,discharge_eff=1,wear_cost=0),horizon=1,error=0)
    assert not ((d.charge_kw>1e-7)&(d.discharge_kw>1e-7)).any()

def test_horizon_longer_than_data():
    df=make_profile(1).iloc[:2]
    d=simulate(df,Battery(),horizon=48)
    assert len(d)==2
