import os
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from core.pipeline import DATA_RAW

APP = str(Path(__file__).resolve().parent.parent / "app" / "streamlit_app.py")
needs_data = pytest.mark.skipif(not (DATA_RAW / "recibos_cobrados_2026-10.csv").exists(), reason="no data")


@pytest.fixture(autouse=True)
def no_api(monkeypatch):
    # point at a closed port so the app exercises the in-process fallback
    monkeypatch.setenv("API_URL", "http://127.0.0.1:9")


def _md(at):
    return " ".join(m.value for m in at.markdown)


def test_empty_state():
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    assert any("Carregue" in i.value for i in at.info)


def test_run_without_files_shows_error():
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.button(key="btn_run").click().run()
    assert not at.exception and at.error and "Carregue" in at.error[0].value


@needs_data
def test_demo_flow_pt_and_en():
    at = AppTest.from_file(APP, default_timeout=120).run()
    at.button(key="btn_demo").click().run()
    assert not at.exception
    md = _md(at)
    assert "1.276,88 € a receber" in md and "15 divergências" in md
    assert any("localmente" in i.value for i in at.info)  # fallback banner
    assert len(at.tabs) == 5 and len(at.text_area) == 5
    assert "Exmos. Senhores" in at.text_area[0].value
    assert "Dados de demonstração fictícios" in md
    # filter by type
    at.multiselect(key="f_type").set_value(["duplicate_line"]).run()
    assert not at.exception and at.dataframe[-1].value.shape[0] == 2
    # EN toggle
    at.toggle(key="lang_en").set_value(True).run()
    assert not at.exception and "1.276,88 € owed to you" in _md(at)
    assert "Dear Sirs" in at.text_area[0].value
