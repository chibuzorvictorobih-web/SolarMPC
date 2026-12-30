from pathlib import Path
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / "app.py")

def test_default_and_run():
    at=AppTest.from_file(APP,default_timeout=60).run()
    assert not at.exception
    assert at.title[0].value=="SolarMPC"
    assert len(at.metric)==3
    at.slider[0].set_value(1)
    at.button[0].click().run()
    assert not at.exception
    assert len(at.metric)==3
    assert len(at.session_state["result"][0])==24

def test_invalid_soc_keeps_last_valid_run():
    at=AppTest.from_file(APP,default_timeout=60).run()
    next(s for s in at.slider if s.label=="Initial state of charge (%)").set_value(0)
    at.button[0].click().run()
    assert not at.exception
    assert at.error
    assert len(at.session_state["result"][0])==72
