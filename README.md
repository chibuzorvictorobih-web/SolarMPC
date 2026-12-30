# SolarMPC

**Predictive Control of a Solar PV–Battery System**

An interactive engineering simulator comparing rolling-horizon Model Predictive Control with a conventional solar-first controller. Explore battery state of charge, time-of-use tariffs, constrained dispatch, forecast uncertainty and controller performance.

## Run locally

With Python 3.12, from the repository root:

```bash
python -m pip install -r SolarMPC/requirements.txt
python -m streamlit run SolarMPC/app.py
```

## Deploy

Use [Streamlit Community Cloud](https://share.streamlit.io/) with branch `main`, entry point `SolarMPC/app.py`, and Python 3.12.

## Documentation and validation

See the [engineering documentation](SolarMPC/README.md) for the model equations, assumptions, example results and input data format. The [sample dataset](SolarMPC/data/example_profile.csv) can be uploaded directly in the application.

Run the numerical and interface tests from the repository root:

```bash
cd SolarMPC
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

The example scenarios are synthetic and intended for engineering exploration, not live plant control.
