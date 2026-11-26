import re
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from core.pipeline import DATA_RAW

APP = str(Path(__file__).resolve().parent.parent / "app" / "streamlit_app.py")
needs_data = pytest.mark.skipif(not (DATA_RAW / "recibos_cobrados_2026-10.csv").exists(), reason="no data")


@pytest.fixture
def embedded(monkeypatch):
    monkeypatch.delenv("API_URL", raising=False)
    monkeypatch.delenv("RUN_MODE", raising=False)


@pytest.fixture
def api_down(monkeypatch):
    monkeypatch.setenv("API_URL", "http://127.0.0.1:9")  # closed port: API configured but failing
    monkeypatch.delenv("RUN_MODE", raising=False)


def _md(at):
    return " ".join(m.value for m in at.markdown)


def _table_rows(at):
    return len([b for b in at.button if b.key and b.key.startswith("row_")])


def test_empty_state(embedded):
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    md = _md(at)
    assert "Find the commissions insurers owe you" in md and not at.info  # English default, hero, no info box
    assert [b.key for b in at.button if b.proto.type == "primary"] == ["btn_demo"]  # one primary per screen


def test_run_without_files_shows_error(embedded):
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.button(key="btn_run").click().run()
    assert not at.exception and at.error and "Upload at least" in at.error[0].value


@needs_data
def test_demo_flow_embedded_en_default_then_pt(embedded):
    at = AppTest.from_file(APP, default_timeout=120).run()
    at.button(key="btn_demo").click().run()
    assert not at.exception
    md = _md(at)
    # net headline + gross breakdown, unambiguous EN euro format, plurals
    assert "€1,088.96 to settle in your favour" in md and "To settle in your favour · October 2026" not in md
    assert "€1,276.88" in md and "€187.92" in md and "15 issues" in md and "5 insurers" in md
    assert "October 2026" in md and "to be validated with brokers" in md
    assert not at.info  # embedded mode: no fallback banner
    assert len(at.selectbox(key='ins_sel').options) == 5 and len(at.text_area) == 1
    email = at.text_area[0].value  # the email itself stays in formal PT-PT
    assert email.startswith("Assunto:") and "Exmos. Senhores" in email
    assert "seu sistema" not in email and "confirme antes" not in email
    assert "English preview" in md and "Dear Sir or Madam" in md and "not sent" in md  # EN preview alongside
    assert _table_rows(at) == 15  # one clickable row button per issue
    # escaping: table is HTML, so file-derived text must be escaped
    assert "<script" not in md
    # filters
    at.selectbox(key="f_type_en").set_value("duplicate_line").run()
    assert not at.exception and _table_rows(at) == 2
    at.radio(key="f_dir_en").set_value("pos").run()
    assert not at.exception and any("No issues match" in w.value for w in at.warning)
    # PT toggle
    at.radio(key="lang").set_value("PT").run()
    md = _md(at)
    assert not at.exception and "1.088,96 € a regularizar a seu favor" in md and "15 divergências" in md
    assert "outubro de 2026" in md
    # filters re-render in PT with their defaults (no stale EN state)
    assert at.selectbox(key="f_type_pt").value is None and at.radio(key="f_dir_pt").value == "all"
    # email edits survive the language switch (key has no language)
    at.text_area[0].set_value("EDITADO").run()
    at.radio(key="lang").set_value("EN").run()
    assert at.text_area[0].value == "EDITADO"
    # reset
    at.button(key="btn_new").click().run()
    assert not at.exception and not at.text_area


@needs_data
def test_banner_only_when_api_configured_and_down(api_down):
    at = AppTest.from_file(APP, default_timeout=120).run()
    at.button(key="btn_demo").click().run()
    assert not at.exception
    assert any("did not respond" in i.value for i in at.info)


@needs_data
def test_query_param_autodemo(embedded):
    at = AppTest.from_file(APP, default_timeout=120)
    at.query_params["demo"] = "1"
    at.run()
    assert not at.exception and "to settle in your favour" in _md(at)


def _detail_title(at):
    return next(m.value for m in at.markdown if "cc-detail-title" in m.value)


def _picker(at):
    return next(sb for sb in at.selectbox if sb.key and sb.key.startswith("pick_"))


def _selected_row(at):
    sel = [b for b in at.button if b.key and b.key.startswith("row_") and "(selected)" in b.label]
    assert len(sel) == 1, [b.key for b in sel]
    return sel[0].key.split("_")[-1]


def _assert_in_sync(at):
    """Single source of truth: highlighted row == dropdown value == card."""
    p = _picker(at)
    row_id = _selected_row(at)
    assert p.value == row_id, (p.value, row_id)
    assert at.session_state["sel_id"] == row_id
    return row_id


@needs_data
def test_detail_follows_filters_never_stale(embedded):
    """UX-R-01 regression: after any filter change the picker, the highlighted row and the card agree."""
    at = AppTest.from_file(APP, default_timeout=120).run()
    at.button(key="btn_demo").click().run()
    for step in [lambda: at.radio(key="f_dir_en").set_value("neg"),
                 lambda: at.selectbox(key="f_ins_en").set_value("Norte Mútua"),
                 lambda: at.radio(key="f_dir_en").set_value("all"),
                 lambda: at.selectbox(key="f_type_en").set_value("rate_mismatch")]:
        step()
        at.run()
        assert not at.exception
        _assert_in_sync(at)


@needs_data
def test_row_and_dropdown_stay_in_sync_both_ways(embedded):
    """UX-R3-01: row -> dropdown, then dropdown -> row, never disagree."""
    at = AppTest.from_file(APP, default_timeout=120).run()
    at.button(key="btn_demo").click().run()
    rows = [b for b in at.button if b.key and b.key.startswith("row_")]
    # row then dropdown
    rows[5].click().run()
    assert not at.exception and _assert_in_sync(at) == rows[5].key.split("_")[-1]
    title_row = _detail_title(at)
    assert re.search(r"cc-detail-title[^>]*>(\d+)\.", title_row).group(1) == "6"
    p = _picker(at)
    p.set_value(p.options[0] if False else _picker(at).options[0]).run()
    first_id = at.session_state["sel_id"]
    assert not at.exception and _assert_in_sync(at) == first_id
    assert re.search(r"cc-detail-title[^>]*>(\d+)\.", _detail_title(at)).group(1) == "1"
    # dropdown then row
    p = _picker(at)
    p.set_value(p.options[2]).run()
    assert _assert_in_sync(at)
    rows = [b for b in at.button if b.key and b.key.startswith("row_")]
    rows[9].click().run()
    assert not at.exception and _assert_in_sync(at) == rows[9].key.split("_")[-1]
    assert re.search(r"cc-detail-title[^>]*>(\d+)\.", _detail_title(at)).group(1) == "10"
