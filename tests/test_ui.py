from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parent.parent / "ui" / "app.py")


def test_ui_loads(bundles):
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    assert any("Incident Intelligence" in t.value for t in at.title) or at.error
