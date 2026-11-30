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


def _demo(at, view="comm"):
    """Skip the guide (full demo), then open a section."""
    at.button(key="btn_demo").click().run()
    assert not at.exception
    if view != "ov":
        at.radio(key="nav").set_value(view).run()
    return at


def _table_rows(at):
    return len([b for b in at.button if b.key and b.key.startswith("row_")])


def test_empty_state(embedded):
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    md = _md(at)
    assert "Connect your sources" in md and not at.info  # English default, guide step 1, no info box
    assert [b.key for b in at.button if b.proto.type == "primary"] == ["g_demo_conns"]  # one primary per screen
    assert at.button(key="btn_demo").label == "Skip — run the full demo"


def test_run_without_files_shows_error(embedded):
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.button(key="g_own").click().run()
    at.button(key="btn_run").click().run()
    assert not at.exception and at.error and "Upload at least" in at.error[0].value


@needs_data
def test_demo_flow_embedded_en_default_then_pt(embedded):
    at = AppTest.from_file(APP, default_timeout=120).run()
    _demo(at)
    md = _md(at)
    # net headline + gross breakdown, unambiguous EN euro format, plurals
    assert "€1,088.96 to settle in your favour" in md and "To settle in your favour · October 2026" not in md
    assert "€1,276.88" in md and "€187.92" in md and "15 issues" in md and "5 insurers" in md
    assert "October 2026" in md and "to be validated with brokers" in md
    assert not at.info  # embedded mode: no fallback banner
    assert len(at.selectbox(key='ins_sel').options) == 5 and len([a for a in at.text_area if a.key.startswith('email_')]) == 1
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
    _demo(at)
    assert any("did not respond" in i.value for i in at.info)


@needs_data
def test_query_param_autodemo(embedded):
    at = AppTest.from_file(APP, default_timeout=120)
    at.query_params["demo"] = "1"
    at.run()
    md = _md(at)
    assert not at.exception and "Connect your sources" not in md  # skips the guide, lands on the Overview
    assert at.radio(key="nav").value == "ov"
    assert "€1,088.96" in md and "€15,388.08" in md and "€625.94" in md
    assert "Inbox: demo ✓ · Management system: Libax (simulated) ✓" in md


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
    """after any filter change the picker, the highlighted row and the card agree."""
    at = AppTest.from_file(APP, default_timeout=120).run()
    _demo(at)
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
    """row -> dropdown, then dropdown -> row, never disagree."""
    at = AppTest.from_file(APP, default_timeout=120).run()
    _demo(at)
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


# ------------------------------------------------------------ sources / automatic retrieval / AI reader
def _all_md(at):
    return _md(at) + " " + " ".join(c.value for c in at.caption)


@needs_data
def test_demo_goes_through_simulated_inbox_and_libax(embedded):
    at = AppTest.from_file(APP, default_timeout=120).run()
    _demo(at)
    md = _md(at)
    assert "€1,088.96 to settle in your favour" in md
    assert "Fetched automatically: 5 statements from 5 insurers" in md
    assert "foto_carro.png" in md and "newsletter_novembro_2026.pdf" in md
    assert "Libax via FRANK (simulated for the demo)" in md and "Simulated for the demo" in md
    assert "known layout" in md and not at.info


@needs_data
def test_connect_demo_inbox_and_simulated_libax_then_fetch(embedded):
    at = AppTest.from_file(APP, default_timeout=120).run()
    at.button(key="g_own").click().run()  # Connections panel
    assert at.button(key="btn_fetch").proto.type == "secondary"
    at.button(key="btn_fetch").click().run()
    assert at.error and "Connect an email inbox" in at.error[0].value
    at.button(key="src_demo_inbox").click().run()
    md = _md(at)
    assert "Simulated for the demo" in md and "read-only" in md  # label + how the real one works
    at.radio(key="src_w_erp_mode").set_value("frank").run()
    at.selectbox(key="src_w_erp").set_value("Libax").run()
    at.button(key="src_erp_connect").click().run()
    md = _md(at)
    assert "FRANK's existing Libax integration; no direct API is assumed" in md
    assert at.button(key="btn_fetch").proto.type == "primary"
    assert at.button(key="btn_fetch").proto.label == "Fetch October automatically"
    at.button(key="btn_fetch").click().run()
    assert not at.exception and not at.error
    md = _md(at)
    assert "€1,088.96" in md and "Fetched automatically" in md and at.radio(key="nav").value == "ov"


@needs_data
def test_ai_switch_with_mocked_provider(embedded, monkeypatch):
    import core.llm as llm
    from tests import fake_llm

    key = "sk-apptest-NEVER-LOG-42"
    calls = []

    def fake_complete(cfg, system, user, **kw):
        calls.append((cfg.provider, cfg.api_key == key))
        return "OK" if user == "Ping." else fake_llm.read_document(user)
    monkeypatch.setattr(llm, "complete", fake_complete)
    at = AppTest.from_file(APP, default_timeout=120).run()
    at.button(key="g_own").click().run()
    assert "AI reader off: nothing leaves the server." in _md(at)
    # without AI: the unseen-layout letter can't be read -> Algarve not checked
    at.button(key="ai_unseen").click().run()
    assert not at.exception and "€1,088.96" not in _md(at) and calls == []
    at.button(key="btn_conn").click().run()  # the check closed the panel; reopen it
    at.selectbox(key="ai_w_provider").set_value("gemini").run()
    assert at.selectbox(key="ai_w_model_gemini").value == "gemini-2.5-flash"
    at.selectbox(key="ai_w_model_gemini").set_value("__other__").run()
    assert at.text_input(key="ai_w_model_custom_gemini").value == ""
    at.selectbox(key="ai_w_model_gemini").set_value("gemini-2.5-flash").run()
    at.text_input(key="ai_w_key").input(key).run()
    at.button(key="ai_test").click().run()
    md = _md(at)
    assert "Connected to Google Gemini" in md and "sent to Google Gemini" in md and key not in md
    at.button(key="ai_unseen").click().run()
    assert not at.exception
    at.radio(key="nav").set_value("comm").run()
    md = _md(at)
    assert "€1,088.96 to settle in your favour" in md and "Read by AI · check" in md
    assert any(b.key and b.key.startswith("row_") and "Algarve Garantia · AI" in b.proto.label for b in at.button)
    assert ("gemini", True) in calls
    # forget the key: connection gone, switch falls back to 'not connected'
    at.button(key="btn_conn").click().run()
    at.button(key="ai_forget").click().run()
    assert "ai_conn" not in at.session_state and at.session_state["ai_w_key"] == ""


def test_three_tabs_demo_flow(embedded):
    """One demo click loads all three tabs: Commissions headline unchanged, Cross-sell and Retention headlines,
    row selection -> evidence card, drafts, PT toggle covers the new copy."""
    at = AppTest.from_file(APP, default_timeout=120).run()
    _demo(at, "ov")
    assert at.radio(key="nav").options == ["Overview", "Commissions", "Cross-sell", "Retention"]
    md = _md(at)
    assert "€1,088.96" in md and "€15,388.08" in md and "€625.94" in md
    at.radio(key="nav").set_value("xs").run()
    md = _md(at)
    assert "€15,388.08" in md and "/ year in new commission" in md and "Nothing is sent without your approval." in md
    at.radio(key="nav").set_value("ret").run()
    md = _md(at)
    assert "€625.94" in md and "/ year of commission at risk" in md and "3 high-risk" in md
    rows = [b for b in at.button if b.key and b.key.startswith("ch_row_")]
    assert len(rows) == 6
    teresa = next(b for b in rows if "Teresa" in b.proto.label)
    teresa.click().run()
    md = _md(at)
    assert "+35 pts" in md and "Email: cancellation intent" in md and "Call the client this week" in md
    d = at.text_area(key="ch_draft_C0217_r").value
    assert d.startswith("Assunto:") and "Exmo(a)." in d
    at.radio(key="nav").set_value("xs").run()
    at.selectbox(key="xs_f_stat").set_value("retain_first").run()
    assert len([b for b in at.button if b.key and b.key.startswith("xs_row_")]) == 2
    at.radio(key="lang").set_value("PT").run()
    md = _md(at)
    assert not at.exception and at.radio(key="nav").options == ["Resumo", "Comissões", "Venda cruzada", "Retenção"]
    assert "/ ano em nova comissão" in md
    at.radio(key="nav").set_value("ret").run()
    assert "/ ano de comissão em risco" in _md(at)


def test_tabs_upload_portfolio_and_bad_file(embedded):
    from core.book import DEMO_BOOK
    at = AppTest.from_file(APP, default_timeout=120).run()
    _demo(at, "xs")
    # AppTest cannot drive st.file_uploader; exercise the same path the uploader uses
    import growth_ui  # noqa: F401  (app dir is on sys.path inside the app)
    at.session_state["book"] = {"name": "bad.csv", "data": b"a;b\n1;2\n", "messages": [], "origin": "uploaded file",
                                "simulated": False}
    at.run()
    assert not at.exception and "does not look like a portfolio export" in "".join(e.value for e in at.error)
    at.session_state["book"] = {"name": DEMO_BOOK.name, "data": DEMO_BOOK.read_bytes(), "messages": [],
                                "origin": "uploaded file", "simulated": False}
    at.run()
    assert not at.exception and "/ year in new commission" in _md(at)
    at.radio(key="nav").set_value("ret").run()
    assert "0 client emails" in _md(at)


# ------------------------------------------------------------ guided first run / overview / to-do / connections
def test_guide_flow_demo_connections_then_check(embedded):
    at = AppTest.from_file(APP, default_timeout=120).run()
    assert "aria-current='step'" in _md(at) and "Connect your sources" in _md(at)
    at.button(key="g_demo_conns").click().run()
    md = _md(at)
    assert not at.exception and "Ready to check October 2026" in md
    assert "5 statements from 5 insurers" in md and "Receipts and policy book from Libax (simulated)" in md
    assert [b.key for b in at.button if b.proto.type == "primary"] == ["btn_check"]
    at.button(key="btn_check").click().run()
    md = _md(at)
    assert not at.exception and at.radio(key="nav").value == "ov"
    assert "€1,088.96" in md and "€15,388.08" in md and "€625.94" in md
    assert "Start with Commissions: 15 items to review." in md
    assert "Inbox: demo ✓ · Management system: Libax (simulated) ✓ · AI: off" in md
    at.button(key="btn_new").click().run()  # Start over -> step 1
    assert not at.exception and "Connect your sources" in _md(at)


def test_guide_step_by_step_and_pt(embedded):
    at = AppTest.from_file(APP, default_timeout=120).run()
    at.button(key="g_inbox_demo").click().run()
    at.button(key="g_erp_demo").click().run()
    at.button(key="g_ai_demo").click().run()
    at.radio(key="lang").set_value("PT").run()
    assert not at.exception and "Ligue as suas fontes" in _md(at)
    at.button(key="g_next").click().run()
    assert "Pronto para conferir outubro de 2026" in _md(at)
    at.button(key="g_back").click().run()
    assert "Ligue as suas fontes" in _md(at)


def test_overview_open_button_switches_section(embedded):
    at = AppTest.from_file(APP, default_timeout=120).run()
    _demo(at, "ov")
    at.button(key="ov_open_ret").click().run()
    assert not at.exception and at.radio(key="nav").value == "ret" and "/ year of commission at risk" in _md(at)
    at.radio(key="nav").set_value("ov").run()
    at.button(key="ov_open_comm").click().run()
    assert at.radio(key="nav").value == "comm" and _table_rows(at) == 15


def _progress(at):
    return [p.proto.text for p in at.get("progress")]


def test_todo_status_updates_progress_and_filter(embedded):
    at = AppTest.from_file(APP, default_timeout=120).run()
    _demo(at)
    assert _progress(at) == ["0 of 15 done"]
    at.radio(key="todo_w_c").set_value("done").run()
    assert not at.exception and _progress(at) == ["1 of 15 done"]
    assert any("✓ Done" in b.label for b in at.button if b.key.startswith("row_"))  # word + icon, not colour
    at.selectbox(key="f_todo_en").set_value("done").run()
    assert _table_rows(at) == 1
    at.selectbox(key="f_todo_en").set_value("todo").run()
    assert _table_rows(at) == 14
    # status survives a section switch; Retention has its own list
    at.radio(key="nav").set_value("ret").run()
    assert _progress(at) == ["0 of 6 done"]
    at.radio(key="todo_w_r").set_value("sent").run()
    assert any("✉ Sent" in b.label for b in at.button if b.key.startswith("ch_row_"))
    at.radio(key="nav").set_value("comm").run()
    assert _progress(at) == ["1 of 15 done"]
    assert "never sends anything" in at.radio(key="todo_w_c").help


def test_connections_panel_opens_from_results(embedded):
    at = AppTest.from_file(APP, default_timeout=120).run()
    _demo(at, "ov")
    assert not [b for b in at.button if b.key == "btn_fetch"]
    at.button(key="btn_conn").click().run()
    md = _md(at)
    assert not at.exception and "Upload files instead" in [h.value for h in at.subheader]
    for k in ("btn_fetch", "btn_run", "ai_test", "ai_forget", "btn_conn_close"):
        assert at.button(key=k)
    assert at.selectbox(key="ai_w_provider")
    at.button(key="btn_conn_close").click().run()
    assert not [b for b in at.button if b.key == "btn_fetch"]
