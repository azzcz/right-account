"""Conta Certa — Streamlit front-end.

Talks to the API at API_URL (default http://localhost:8000). If the API is unreachable it falls back to running
core in-process and shows a small banner. Run: streamlit run app/streamlit_app.py
"""
from __future__ import annotations

import os
import sys
import time
from decimal import Decimal
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.match import fmt_eur  # noqa: E402
from core.models import ReconciliationResult  # noqa: E402
from core.report import TYPE_LABELS_EN, TYPE_LABELS_PT, discrepancies_csv  # noqa: E402

API_URL = os.environ.get("API_URL", "http://localhost:8000").rstrip("/")
MINUTES_PER_LINE_MANUAL = 1.5  # assumption for the before/after estimate (shown to the user as an estimate)

T = {
    "pt": {
        "title": "Conta Certa",
        "tagline": "Confira as comissões das seguradoras em segundos — e veja quanto lhe devem.",
        "step1": "1. Carregar ficheiros",
        "statements": "Extratos de comissões das seguradoras (PDF, Excel ou CSV)",
        "receipts": "Recibos cobrados (exportação do seu programa de gestão: CSV ou Excel)",
        "rates": "Taxas de comissão acordadas (JSON, opcional)",
        "run": "Conferir comissões",
        "demo": "Usar dados de demonstração",
        "need_files": "Carregue pelo menos um extrato e o ficheiro de recibos, ou experimente os dados de demonstração.",
        "processing": "A conferir…",
        "step2": "2. Resultado",
        "owed": "a receber",
        "owed_help": "Comissões em falta ou pagas a menos, a reclamar às seguradoras.",
        "issues": "divergências",
        "overpaid": "Pago a mais pelas seguradoras",
        "statement_total": "Total dos extratos",
        "time": "Tempo de conferência",
        "manual": "Estimativa manual",
        "manual_help": "Estimativa: {m} min por linha conferida à mão em Excel.",
        "lines": "linhas conferidas",
        "fuzzy": "correspondências aproximadas (formato da apólice diferente) — não são erros",
        "warnings": "Avisos",
        "filters_ins": "Seguradora",
        "filters_type": "Tipo de divergência",
        "table": "Divergências",
        "col_ins": "Seguradora", "col_type": "Tipo", "col_pol": "Apólice", "col_rec": "Recibo", "col_client": "Tomador",
        "col_exp": "Devido (€)", "col_act": "Pago (€)", "col_delta": "Diferença (€)", "col_sev": "Gravidade",
        "details": "Detalhe e evidência",
        "evidence": "Evidência",
        "no_issues": "Nenhuma divergência encontrada. Os extratos batem certo com os recibos cobrados.",
        "no_match_filter": "Nenhuma divergência com estes filtros.",
        "per_insurer": "Por seguradora",
        "invoice": "Valor a faturar (conforme extrato)",
        "invoice_help": "Valor da fatura de comissões a emitir à seguradora (DL 28/2019), igual ao total do extrato. "
                        "As divergências são reclamadas à parte, no email abaixo.",
        "claim": "A reclamar (líquido)",
        "expected": "Comissão devida (recibos × taxa acordada)",
        "email": "Rascunho de email (editável)",
        "download_email": "Descarregar email",
        "copy_hint": "Para copiar: use o ícone de cópia no canto do bloco abaixo.",
        "download_csv": "Descarregar divergências (CSV para Excel)",
        "files": "Ficheiros",
        "banner_local": "Servidor indisponível — a processar localmente neste computador. Os resultados são os mesmos.",
        "llm_on": "Atenção: extração com IA ativa — ficheiros de formato desconhecido podem ser enviados à API Anthropic.",
        "llm_off": "Os seus ficheiros não saem deste computador.",
        "error": "Não foi possível processar",
        "footer": "Dados de demonstração fictícios (seguradoras, clientes e mediadora inventados). "
                  "Nada é enviado às seguradoras sem a sua aprovação: os emails são rascunhos para rever. "
                  "Ferramenta de apoio — confirme sempre os valores antes de faturar.",
        "sev": {"high": "▲ Alta", "medium": "● Média", "low": "▽ Baixa"},
        "method": {"generic": "leitura automática (formato novo)", "llm": "IA", "erro": "erro"},
        "lang": "English",
        "new_run": "Nova conferência",
        "fz_stmt": "Apólice no extrato", "fz_rec": "Apólice nos recibos", "fz_score": "Semelhança do nome (%)",
    },
    "en": {
        "title": "Conta Certa",
        "tagline": "Check insurer commission statements in seconds — and see how much you are owed.",
        "step1": "1. Upload files",
        "statements": "Insurer commission statements (PDF, Excel or CSV)",
        "receipts": "Collected receipts (export from your management system: CSV or Excel)",
        "rates": "Agreed commission rates (JSON, optional)",
        "run": "Check commissions",
        "demo": "Use demo data",
        "need_files": "Upload at least one statement and the receipts file, or try the demo data.",
        "processing": "Checking…",
        "step2": "2. Result",
        "owed": "owed to you",
        "owed_help": "Missing or underpaid commissions to claim from insurers.",
        "issues": "issues",
        "overpaid": "Overpaid by insurers",
        "statement_total": "Statements total",
        "time": "Processing time",
        "manual": "Manual estimate",
        "manual_help": "Estimate: {m} min per line checked by hand in Excel.",
        "lines": "lines checked",
        "fuzzy": "approximate matches (different policy format) — not errors",
        "warnings": "Warnings",
        "filters_ins": "Insurer",
        "filters_type": "Issue type",
        "table": "Issues",
        "col_ins": "Insurer", "col_type": "Type", "col_pol": "Policy", "col_rec": "Receipt", "col_client": "Client",
        "col_exp": "Due (€)", "col_act": "Paid (€)", "col_delta": "Difference (€)", "col_sev": "Severity",
        "details": "Details and evidence",
        "evidence": "Evidence",
        "no_issues": "No issues found. Statements match the collected receipts.",
        "no_match_filter": "No issues match these filters.",
        "per_insurer": "By insurer",
        "invoice": "Amount to invoice (per statement)",
        "invoice_help": "Commission invoice amount to issue to the insurer (DL 28/2019), equal to the statement total. "
                        "Differences are claimed separately in the email below.",
        "claim": "To claim (net)",
        "expected": "Commission due (receipts × agreed rate)",
        "email": "Email draft (editable)",
        "download_email": "Download email",
        "copy_hint": "To copy: use the copy icon in the corner of the block below.",
        "download_csv": "Download issues (CSV for Excel)",
        "files": "Files",
        "banner_local": "Server unavailable — processing locally on this computer. Results are identical.",
        "llm_on": "Note: AI extraction is on — files in unknown formats may be sent to the Anthropic API.",
        "llm_off": "Your files never leave this computer.",
        "error": "Could not process",
        "footer": "Fictional demo data (insurers, clients and broker are made up). Nothing is sent to insurers without "
                  "your approval: emails are drafts to review. Decision-support tool — always confirm amounts before "
                  "invoicing.",
        "sev": {"high": "▲ High", "medium": "● Medium", "low": "▽ Low"},
        "method": {"generic": "automatic reading (new format)", "llm": "AI", "erro": "error"},
        "lang": "English",
        "new_run": "New check",
        "fz_stmt": "Policy on statement", "fz_rec": "Policy in receipts", "fz_score": "Name similarity (%)",
    },
}


# ------------------------------------------------------------------ backend client
class BackendError(Exception):
    pass


def _api_call(path: str, files=None) -> ReconciliationResult:
    import httpx

    timeout = httpx.Timeout(90.0, connect=2.0)
    r = httpx.post(f"{API_URL}{path}", files=files, timeout=timeout)
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail", r.text)
        except Exception:
            detail = r.text
        raise BackendError(str(detail))
    return ReconciliationResult.model_validate(r.json())


def _local_reconcile(statements, receipts, rates_bytes) -> ReconciliationResult:
    from core.pipeline import InputError, reconcile, reconcile_demo
    from core.rates import load_rates

    try:
        if statements is None:
            return reconcile_demo()
        rt = None
        if rates_bytes:
            try:
                rt = load_rates(rates_bytes)
            except Exception:
                rt = None
        return reconcile(statements, receipts, rt)
    except InputError as e:
        raise BackendError(str(e))


def run_backend(statements=None, receipts=None, rates=None) -> tuple[ReconciliationResult, bool]:
    """Returns (result, used_local_fallback). statements=None means demo."""
    import httpx

    try:
        if statements is None:
            return _api_call("/reconcile/demo"), False
        files = [("statements", (n, b)) for n, b in statements] + [("receipts", receipts)]
        if rates:
            files.append(("rates", rates))
        return _api_call("/reconcile", files), False
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout, httpx.RemoteProtocolError, OSError):
        return _local_reconcile(statements, receipts, rates[1] if rates else None), True


# ------------------------------------------------------------------ UI helpers
def eur(d) -> str:
    return fmt_eur(Decimal(str(d)))


def inject_css() -> None:
    st.markdown(
        """
        <style>
        .cc-headline {font-size: 3.2rem; font-weight: 800; line-height: 1.1; color: #0b3d2e; margin: 0.2rem 0;}
        .cc-sub {font-size: 1.15rem; color: #1f2937;}
        .cc-box {border: 2px solid #0b3d2e; border-radius: 12px; padding: 1rem 1.4rem; background: #f3faf6;}
        .cc-footer {font-size: 0.9rem; color: #374151; border-top: 1px solid #d1d5db; padding-top: .8rem; margin-top: 2rem;}
        div[data-testid="stMetricValue"] {font-size: 1.6rem;}
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_result(res: ReconciliationResult, t: dict, lang: str, local: bool, elapsed_s: float) -> None:
    labels = TYPE_LABELS_PT if lang == "pt" else TYPE_LABELS_EN
    st.header(t["step2"])
    if local:
        st.info("ℹ️ " + t["banner_local"])
    n_lines = sum(s.line_count for s in res.insurers)
    owed = res.totals.owed_to_broker
    st.markdown(
        f"""<div class="cc-box" role="status" aria-label="{eur(owed)} {t['owed']}">
        <div class="cc-headline" data-testid="cc-headline">{eur(owed)} {t['owed']}</div>
        <div class="cc-sub">{len(res.discrepancies)} {t['issues']} · {n_lines} {t['lines']} · {len(res.insurers)}
        {'seguradoras' if lang == 'pt' else 'insurers'} · {res.period}</div></div>""",
        unsafe_allow_html=True,
    )
    st.caption(t["owed_help"])
    manual_h = n_lines * MINUTES_PER_LINE_MANUAL / 60
    c1, c2, c3, c4 = st.columns(4)
    c1.metric(t["statement_total"], eur(res.totals.statement_total))
    c2.metric(t["overpaid"], eur(res.totals.overpaid_by_insurer))
    c3.metric(t["time"], f"{elapsed_s:.1f} s")
    c4.metric(t["manual"], f"~{manual_h:.1f} h", help=t["manual_help"].format(m=MINUTES_PER_LINE_MANUAL))
    st.caption(("🔒 " + t["llm_off"]) if not res.llm_enabled else ("⚠️ " + t["llm_on"]))

    if res.warnings:
        with st.expander(f"⚠️ {t['warnings']} ({len(res.warnings)})", expanded=any("não" in w or "erro" in w for w in res.warnings)):
            for w in res.warnings:
                st.markdown(f"- {w}")
    if res.fuzzy_matches:
        with st.expander(f"≈ {len(res.fuzzy_matches)} {t['fuzzy']}"):
            st.dataframe(pd.DataFrame([{t["col_ins"]: f.insurer, t["fz_stmt"]: f.line_policy, t["fz_rec"]: f.receipt_policy,
                                        t["col_rec"]: f.receipt_number, t["fz_score"]: f.name_score} for f in res.fuzzy_matches]),
                         hide_index=True, width="stretch")

    # ---------------- discrepancies
    st.subheader(t["table"])
    if not res.discrepancies:
        st.success("✅ " + t["no_issues"])
    else:
        insurers = sorted({d.insurer for d in res.discrepancies})
        types = sorted({d.type for d in res.discrepancies}, key=lambda x: labels[x])
        f1, f2 = st.columns(2)
        sel_ins = f1.multiselect(t["filters_ins"], insurers, default=insurers, key="f_ins")
        sel_types = f2.multiselect(t["filters_type"], types, default=types, format_func=lambda x: labels[x], key="f_type")
        rows = [d for d in res.discrepancies if d.insurer in sel_ins and d.type in sel_types]
        if not rows:
            st.warning(t["no_match_filter"])
        else:
            df = pd.DataFrame([{
                t["col_ins"]: d.insurer, t["col_type"]: labels[d.type], t["col_pol"]: d.policy_number,
                t["col_rec"]: d.receipt_number or "—", t["col_client"]: d.client_name,
                t["col_exp"]: float(d.expected) if d.expected is not None else None,
                t["col_act"]: float(d.actual) if d.actual is not None else None,
                t["col_delta"]: float(d.delta), t["col_sev"]: t["sev"][d.severity],
            } for d in rows])
            money_cfg = st.column_config.NumberColumn(format="%.2f €")
            st.dataframe(df, hide_index=True, width="stretch",
                         column_config={t["col_exp"]: money_cfg, t["col_act"]: money_cfg, t["col_delta"]: money_cfg})
            st.markdown(f"**{t['details']}**")
            for d in rows:
                sign = "+" if d.delta > 0 else ""
                with st.expander(f"{t['sev'][d.severity]} · {labels[d.type]} · {d.insurer} · {d.policy_number} · "
                                 f"{sign}{eur(d.delta)}"):
                    st.write(d.explanation_pt if lang == "pt" else d.explanation_en)
                    st.markdown(f"**{t['evidence']}:**")
                    for e in d.evidence:
                        st.markdown(f"- `{e}`")
        st.download_button(t["download_csv"], discrepancies_csv(res.discrepancies).encode("utf-8-sig"),
                           file_name=f"conta_certa_{res.period}.csv", mime="text/csv", key="dl_csv")

    # ---------------- per insurer
    if res.insurers:
        st.subheader(t["per_insurer"])
        tabs = st.tabs([f"{s.insurer} ({s.discrepancy_count})" for s in res.insurers])
        for tab, s in zip(tabs, res.insurers):
            with tab:
                a, b, c = st.columns(3)
                a.metric(t["invoice"], eur(s.invoice_amount), help=t["invoice_help"])
                b.metric(t["claim"], eur(s.net_claim),
                         help=f"+{eur(s.owed_to_broker)} / −{eur(s.overpaid_by_insurer)}")
                c.metric(t["expected"], eur(s.expected_total))
                meth = ", ".join(f"{f}" for f in s.statement_files)
                st.caption(f"{t['files']}: {meth} · {s.line_count} {t['lines']}")
                draft = s.email_draft_pt if lang == "pt" else s.email_draft_en
                key = f"email_{lang}_{res.run_id}_{s.insurer}"
                text = st.text_area(t["email"], value=draft, height=320, key=key)
                st.download_button(t["download_email"], text.encode("utf-8"),
                                   file_name=f"email_{s.insurer.split()[0].lower()}_{s.period}.txt",
                                   mime="text/plain", key=f"dl_{key}")
                st.caption(t["copy_hint"])
                st.code(text, language=None)


def main() -> None:
    st.set_page_config(page_title="Conta Certa", page_icon="€", layout="wide")
    inject_css()
    lang = "en" if st.session_state.get("lang_en") else "pt"
    t = T[lang]
    top_l, top_r = st.columns([5, 1])
    with top_l:
        st.title(t["title"])
        st.markdown(f"<div class='cc-sub'>{t['tagline']}</div>", unsafe_allow_html=True)
    with top_r:
        st.toggle(t["lang"], key="lang_en")

    st.header(t["step1"])
    c1, c2 = st.columns([3, 2])
    with c1:
        stm_files = st.file_uploader(t["statements"], type=["pdf", "xlsx", "csv"], accept_multiple_files=True,
                                     key="up_stm")
    with c2:
        rec_file = st.file_uploader(t["receipts"], type=["csv", "xlsx"], key="up_rec")
        rates_file = st.file_uploader(t["rates"], type=["json"], key="up_rates")
    b1, b2, _ = st.columns([1, 1, 2])
    run_clicked = b1.button(t["run"], type="primary", key="btn_run", width="stretch")
    demo_clicked = b2.button("▶ " + t["demo"], key="btn_demo", width="stretch")

    if run_clicked or demo_clicked:
        st.session_state.pop("error", None)
        if run_clicked and (not stm_files or rec_file is None):
            st.session_state["error"] = t["need_files"]
            st.session_state.pop("result", None)
        else:
            with st.spinner(t["processing"]):
                t0 = time.perf_counter()
                try:
                    if demo_clicked:
                        res, local = run_backend()
                    else:
                        stm = [(f.name, f.getvalue()) for f in stm_files]
                        rec = (rec_file.name, rec_file.getvalue())
                        rates = (rates_file.name, rates_file.getvalue()) if rates_file else None
                        res, local = run_backend(stm, rec, rates)
                    st.session_state["result"] = (res.model_dump(mode="json"), local, time.perf_counter() - t0)
                except BackendError as e:
                    st.session_state["error"] = f"{t['error']}: {e}"
                    st.session_state.pop("result", None)
                except Exception as e:  # never show a stack trace to the broker
                    st.session_state["error"] = f"{t['error']}: {type(e).__name__}"
                    st.session_state.pop("result", None)

    if st.session_state.get("error"):
        st.error("⛔ " + st.session_state["error"])
    if "result" in st.session_state:
        data, local, elapsed = st.session_state["result"]
        render_result(ReconciliationResult.model_validate(data), t, lang, local, elapsed)
    elif not st.session_state.get("error"):
        st.info("📂 " + t["need_files"])

    st.markdown(f"<div class='cc-footer'>{t['footer']}</div>", unsafe_allow_html=True)


main()
