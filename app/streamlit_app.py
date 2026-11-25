"""Conta Certa — Streamlit front-end.

RUN_MODE=embedded (default when API_URL is not set): runs core in-process, no banner (Streamlit Community Cloud).
RUN_MODE=api (default when API_URL is set): calls the API; if it fails, falls back to in-process with a banner.
Run: streamlit run app/streamlit_app.py
"""
from __future__ import annotations

import html
import json
import sys
import time
from pathlib import Path
from urllib.parse import quote

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
for p in (str(ROOT), str(ROOT / "app")):
    if p not in sys.path:
        sys.path.insert(0, p)

import settings  # noqa: E402
from core import fmt  # noqa: E402
from core.messages import localise  # noqa: E402
from core.models import ReconciliationResult  # noqa: E402
from core.report import (ACTIONS_EN, ACTIONS_PT, TYPE_LABELS_EN, TYPE_LABELS_PT, discrepancies_csv,  # noqa: E402
                         is_important_warning)

T = {
    "pt": {
        "tagline": "Confira as comissões das seguradoras em segundos — e saiba quanto lhe devem.",
        "step1": "Carregar ficheiros",
        "step1_again": "Carregar outros ficheiros",
        "statements": "Extratos de comissões das seguradoras",
        "statements_help": "PDF, Excel (XLSX) ou CSV · até 10 MB por ficheiro · pode juntar vários",
        "receipts": "Recibos cobrados (exportação do seu programa de gestão)",
        "receipts_help": "CSV ou Excel · até 10 MB",
        "rates": "Taxas de comissão acordadas (opcional)",
        "rates_help": "JSON · se não carregar, usamos a tabela de taxas configurada",
        "drop": "Arraste os ficheiros para aqui", "browse": "Escolher ficheiros",
        "run": "Conferir comissões",
        "demo": "Usar dados de demonstração",
        "need_files": "Carregue pelo menos um extrato e o ficheiro de recibos — ou experimente os dados de demonstração.",
        "processing": "A conferir…",
        "net_pos": "a regularizar a seu favor",
        "net_neg": "a regularizar a favor das seguradoras",
        "net_zero": "nada a regularizar",
        "owed": "em falta ou pagos a menos (a receber)",
        "overpaid": "pagos a mais pelas seguradoras",
        "net": "líquido",
        "issues_s": "divergência", "issues_p": "divergências",
        "ins_s": "seguradora", "ins_p": "seguradoras",
        "lines_s": "linha conferida", "lines_p": "linhas conferidas",
        "before": "À mão", "after": "Com o Conta Certa",
        "review": "para rever", "lines_word": "linhas", "per_line": "linha",
        "fuzzy": "correspondências aproximadas (apólice escrita de outra forma) — não são erros",
        "fz_stmt": "Apólice no extrato", "fz_rec": "Apólice nos recibos", "fz_score": "Semelhança do nome (%)",
        "warnings_imp": "Atenção antes de faturar",
        "warnings_other": "Outras notas",
        "filters_ins": "Seguradora", "filters_type": "Tipo", "filters_dir": "Mostrar",
        "all_f": "Todas", "all_m": "Todos",
        "dir_all": "Tudo", "dir_pos": "A seu favor", "dir_neg": "A favor da seg.",
        "table": "Divergências",
        "pick": "Ver detalhe e evidência da divergência",
        "email_preview": "",
        "col_ins": "Seguradora", "col_type": "Tipo", "col_pol": "Apólice", "col_rec": "Recibo",
        "col_client": "Tomador", "col_exp": "Devido", "col_act": "Pago", "col_delta": "A seu favor",
        "col_sev": "Gravidade",
        "detail": "Detalhe", "what": "O que se passa", "todo": "O que fazer", "evidence": "Evidência (ficheiro e linha)",
        "no_issues": "Nenhuma divergência. Os extratos batem certo com os recibos cobrados.",
        "no_match_filter": "Nenhuma divergência com estes filtros.",
        "per_insurer": "Por seguradora",
        "invoice": "A faturar (conforme extrato)",
        "invoice_help": "Fatura de comissões a emitir à seguradora (DL 28/2019) = total do extrato. "
                        "As divergências são reclamadas à parte, no email.",
        "receive": "A receber", "paid_more": "Pago a mais",
        "email": "Rascunho de email para a seguradora (pode editar)",
        "copy": "Copiar email", "copied": "Copiado ✓",
        "open_mail": "Abrir no programa de email",
        "download_email": "Descarregar (.txt)",
        "download_csv": "Descarregar divergências (Excel/CSV)",
        "files": "Ficheiros",
        "banner_local": "O servidor da API não respondeu — conferência feita neste computador. Os resultados são os mesmos.",
        "privacy": "🔒 Ficheiros processados neste servidor e apagados após a conferência. Nada é enviado a terceiros.",
        "llm_on": "⚠️ Extração com IA ativa — ficheiros de formato desconhecido podem ser enviados à API Anthropic.",
        "error": "Não foi possível conferir",
        "error_generic": "ocorreu um erro inesperado. Tente de novo ou use os dados de demonstração.",
        "footer": "Dados de demonstração fictícios (seguradoras, clientes e mediadora inventados). "
                  "Nada é enviado às seguradoras sem a sua aprovação: os emails são rascunhos para rever. "
                  "Ferramenta de apoio — confirme sempre os valores antes de faturar.",
        "sev": {"high": "▲ Alta", "medium": "● Média", "low": "▽ Baixa"},
        "new_run": "Nova conferência",
        "est": settings.ESTIMATE_LABEL_PT,
    },
    "en": {
        "tagline": "Check insurer commission statements in seconds — and see how much you are owed.",
        "step1": "Upload files",
        "step1_again": "Upload other files",
        "statements": "Insurer commission statements",
        "statements_help": "PDF, Excel (XLSX) or CSV · up to 10 MB per file · several allowed",
        "receipts": "Collected receipts (export from your management system)",
        "receipts_help": "CSV or Excel · up to 10 MB",
        "rates": "Agreed commission rates (optional)",
        "rates_help": "JSON · if not provided, the configured rate table is used",
        "drop": "Drag files here", "browse": "Browse files",
        "run": "Check commissions",
        "demo": "Use demo data",
        "need_files": "Upload at least one statement and the receipts file — or try the demo data.",
        "processing": "Checking…",
        "net_pos": "to settle in your favour",
        "net_neg": "to settle in the insurers' favour",
        "net_zero": "nothing to settle",
        "owed": "missing or underpaid (owed to you)",
        "overpaid": "overpaid by insurers",
        "net": "net",
        "issues_s": "issue", "issues_p": "issues",
        "ins_s": "insurer", "ins_p": "insurers",
        "lines_s": "line checked", "lines_p": "lines checked",
        "before": "By hand", "after": "With Conta Certa",
        "review": "to review", "lines_word": "lines", "per_line": "line",
        "fuzzy": "approximate matches (policy written differently) — not errors",
        "fz_stmt": "Policy on statement", "fz_rec": "Policy in receipts", "fz_score": "Name similarity (%)",
        "warnings_imp": "Check before invoicing",
        "warnings_other": "Other notes",
        "filters_ins": "Insurer", "filters_type": "Type", "filters_dir": "Show",
        "all_f": "All", "all_m": "All",
        "dir_all": "Everything", "dir_pos": "In your favour", "dir_neg": "Insurer's favour",
        "table": "Issues",
        "pick": "Show details and evidence for issue",
        "email_preview": "English translation (for reference only — the email is sent in Portuguese)",
        "col_ins": "Insurer", "col_type": "Type", "col_pol": "Policy", "col_rec": "Receipt",
        "col_client": "Client", "col_exp": "Due", "col_act": "Paid", "col_delta": "In your favour",
        "col_sev": "Severity",
        "detail": "Details", "what": "What's wrong", "todo": "What to do", "evidence": "Evidence (file and row)",
        "no_issues": "No issues. Statements match the collected receipts.",
        "no_match_filter": "No issues match these filters.",
        "per_insurer": "By insurer",
        "invoice": "To invoice (per statement)",
        "invoice_help": "Commission invoice to issue to the insurer (DL 28/2019) = statement total. "
                        "Differences are claimed separately in the email.",
        "receive": "Owed to you", "paid_more": "Overpaid",
        "email": "Email draft to the insurer — Portuguese, as sent (editable)",
        "copy": "Copy email", "copied": "Copied ✓",
        "open_mail": "Open in email app",
        "download_email": "Download (.txt)",
        "download_csv": "Download issues (Excel/CSV)",
        "files": "Files",
        "banner_local": "The API server did not respond — checked on this computer instead. Results are identical.",
        "privacy": "🔒 Files processed on this server and deleted after the check. Nothing is sent to third parties.",
        "llm_on": "⚠️ AI extraction on — files in unknown formats may be sent to the Anthropic API.",
        "error": "Could not check",
        "error_generic": "an unexpected error occurred. Try again or use the demo data.",
        "footer": "Fictional demo data (insurers, clients and broker are made up). Nothing is sent to insurers without "
                  "your approval: emails are drafts to review. Decision-support tool — always confirm amounts before "
                  "invoicing.",
        "sev": {"high": "▲ High", "medium": "● Medium", "low": "▽ Low"},
        "new_run": "New check",
        "est": settings.ESTIMATE_LABEL_EN,
    },
}


# ------------------------------------------------------------------ backend client
class BackendError(Exception):
    pass


def _api_call(path: str, files=None) -> ReconciliationResult:
    import httpx

    timeout = httpx.Timeout(90.0, connect=2.0)
    r = httpx.post(f"{settings.api_url()}{path}", files=files, timeout=timeout)
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail", "")
        except Exception:
            detail = ""
        raise BackendError(detail if isinstance(detail, str) and detail else f"HTTP {r.status_code}")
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
                rt = rt if len(rt) else None
            except Exception:
                rt = None
        return reconcile(statements, receipts, rt)
    except InputError as e:
        raise BackendError(str(e))


def run_backend(statements=None, receipts=None, rates=None) -> tuple[ReconciliationResult, bool]:
    """Returns (result, fell_back). statements=None means demo."""
    if settings.run_mode() == "embedded":
        return _local_reconcile(statements, receipts, rates[1] if rates else None), False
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


# ------------------------------------------------------------------ styling
def inject_css(t: dict) -> None:
    """Deliberate visual system: one green brand colour, neutral greys with >= 4.5:1 contrast, tabular numbers,
    visible keyboard focus, cards with consistent radius/spacing. Uploader chrome translated (Streamlit has no i18n)."""
    st.markdown(
        f"""
        <style>
        :root {{ --cc-green:#0b5d3b; --cc-green-dark:#0b3d2e; --cc-tint:#f1f8f4; --cc-line:#cfe0d6;
                 --cc-text:#111827; --cc-muted:#374151; --cc-neg:#9a3412; }}
        html, body, [class*="st-"] {{ font-feature-settings: "tnum" 1, "lnum" 1; }}
        .block-container {{ padding-top: 1rem; padding-bottom: 2rem; max-width: 1220px; }}
        h2, h3 {{ color: var(--cc-text); letter-spacing: -0.01em; }}
        .cc-top {{ display:flex; gap:.8rem; align-items:center; margin:0 0 .6rem 0; }}
        .cc-logo {{ display:inline-flex; align-items:center; justify-content:center; width:2.6rem; height:2.6rem;
                    border-radius:.7rem; background:var(--cc-green); color:#fff; font-weight:800; font-size:1rem; }}
        .cc-brand {{ font-size:1.5rem; font-weight:800; color:var(--cc-green-dark); line-height:1.1; }}
        .cc-tag {{ font-size:1rem; color:var(--cc-muted); }}
        .cc-box {{ border:2px solid var(--cc-green); border-radius:16px; padding:1rem 1.35rem; background:var(--cc-tint); }}
        .cc-headline {{ font-size:2.75rem; font-weight:800; line-height:1.08; color:var(--cc-green-dark); margin:0; }}
        .cc-headline.neg {{ color:var(--cc-neg); }}
        .cc-break {{ font-size:1.1rem; color:var(--cc-text); margin-top:.45rem; }}
        .cc-meta {{ font-size:1rem; color:var(--cc-muted); margin-top:.3rem; }}
        .cc-ba {{ border:1px solid var(--cc-line); border-radius:16px; padding:1rem 1.2rem; background:#fff;
                  font-size:1.05rem; color:var(--cc-text); line-height:1.6; }}
        .cc-ba .big {{ font-size:1.5rem; font-weight:800; color:var(--cc-green-dark); }}
        .cc-ba .old {{ font-size:1.25rem; font-weight:700; color:var(--cc-muted); text-decoration:line-through; }}
        .cc-note {{ font-size:.95rem; color:var(--cc-muted); margin:.15rem 0 .4rem 0; }}
        .cc-label {{ font-size:.9rem; color:var(--cc-text); margin-bottom:.35rem; }}
        .cc-preview {{ white-space:pre-wrap; border:1px dashed var(--cc-line); border-radius:10px; padding:.75rem .9rem;
                       background:#fafafa; color:var(--cc-text); font-size:.92rem; max-height:360px; overflow:auto; }}
        .cc-footer {{ font-size:.92rem; color:var(--cc-muted); border-top:1px solid #d1d5db; padding-top:.8rem; margin-top:2rem; }}
        .cc-table-wrap {{ overflow-x:auto; border:1px solid var(--cc-line); border-radius:12px; margin:.4rem 0 .8rem 0; }}
        .cc-table-wrap:focus-visible {{ outline:3px solid var(--cc-green); outline-offset:2px; }}
        table.cc-table {{ width:100%; border-collapse:collapse; font-size:.97rem; color:var(--cc-text); }}
        .cc-table th {{ background:var(--cc-tint); text-align:left; font-weight:700; padding:.55rem .7rem;
                        border-bottom:1px solid var(--cc-line); white-space:nowrap; }}
        .cc-table td {{ padding:.5rem .7rem; border-bottom:1px solid #e5e7eb; vertical-align:top; }}
        .cc-table tbody tr:nth-child(even) td {{ background:#fbfdfc; }}
        .cc-table .num {{ text-align:right; font-variant-numeric:tabular-nums; white-space:nowrap; }}
        .cc-table .mono {{ font-variant-numeric:tabular-nums; white-space:nowrap; }}
        .cc-table .pos {{ color:var(--cc-green-dark); }}
        .cc-table .neg {{ color:var(--cc-neg); }}
        .cc-table .sev {{ white-space:nowrap; }}
        .sr-only {{ position:absolute; width:1px; height:1px; overflow:hidden; clip:rect(0 0 0 0); white-space:nowrap; }}
        div[data-testid="stMetricValue"] {{ font-size:1.45rem; font-variant-numeric:tabular-nums; }}
        div[data-testid="stMetricLabel"] p {{ color:var(--cc-muted); }}
        button:focus-visible, a:focus-visible, [role="tab"]:focus-visible, input:focus-visible, textarea:focus-visible,
        [role="radio"]:focus-visible, summary:focus-visible {{ outline:3px solid var(--cc-green) !important; outline-offset:2px; }}
        .stButton button, .stDownloadButton button, .stLinkButton a {{ border-radius:10px; font-weight:600; }}
        /* Uploader chrome translated: hide default texts/icons, show ours */
        [data-testid="stFileUploaderDropzoneInstructions"] span,
        [data-testid="stFileUploaderDropzoneInstructions"] small {{ display:none; }}
        [data-testid="stFileUploaderDropzoneInstructions"] > div::after {{ content:"{t['drop']}"; font-size:1rem; color:var(--cc-text); }}
        [data-testid="stFileUploaderDropzone"] button > * {{ display:none !important; }}
        [data-testid="stFileUploaderDropzone"] button::after {{ content:"{t['browse']}"; font-size:1rem; }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def note(text: str) -> None:
    st.markdown(f"<div class='cc-note'>{text}</div>", unsafe_allow_html=True)


def copy_button(text: str, label: str, done: str) -> None:
    safe = json.dumps(text).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    st.iframe(
        f"""<button id="b" style="font: 15px sans-serif; padding: 7px 14px; border-radius: 8px; border: 1px solid #0b5d3b;
        background:#0b5d3b; color:#fff; cursor:pointer">{label}</button>
        <script>
        const t = {safe};
        document.getElementById('b').onclick = async () => {{
          try {{ await navigator.clipboard.writeText(t); }}
          catch (e) {{ const a = document.createElement('textarea'); a.value = t; document.body.appendChild(a);
                       a.select(); document.execCommand('copy'); a.remove(); }}
          document.getElementById('b').innerText = {json.dumps(done)};
        }};
        </script>""",
        height=46,
    )


# ------------------------------------------------------------------ result
def render_result(res: ReconciliationResult, t: dict, lang: str, fell_back: bool, elapsed_s: float) -> None:
    labels = TYPE_LABELS_PT if lang == "pt" else TYPE_LABELS_EN
    actions = ACTIONS_PT if lang == "pt" else ACTIONS_EN
    E = lambda x, signed=False: fmt.eur(x, lang, signed)  # noqa: E731
    if fell_back:
        st.info("ℹ️ " + t["banner_local"])

    n_lines = sum(s.line_count for s in res.insurers)
    n_issues = len(res.discrepancies)
    owed, over = res.totals.owed_to_broker, res.totals.overpaid_by_insurer
    net = owed - over
    head_cls, head_txt = ("", t["net_pos"]) if net > 0 else (("neg", t["net_neg"]) if net < 0 else ("", t["net_zero"]))
    c_head, c_ba = st.columns([3, 2])
    with c_head:
        st.markdown(
            f"""<div class="cc-box" role="status" aria-live="polite">
            <div class="cc-headline {head_cls}" data-testid="cc-headline">{E(abs(net))} {head_txt}</div>
            <div class="cc-break"><b>{E(owed)}</b> {t['owed']} · <b>{E(over)}</b> {t['overpaid']}</div>
            <div class="cc-meta">{fmt.plural(n_issues, t['issues_s'], t['issues_p'])} ·
            {fmt.plural(n_lines, t['lines_s'], t['lines_p'])} ·
            {fmt.plural(len(res.insurers), t['ins_s'], t['ins_p'])} · {fmt.period_label(res.period, lang)}</div></div>""",
            unsafe_allow_html=True,
        )
    with c_ba:
        manual_h = n_lines * settings.MANUAL_MIN_PER_LINE / 60
        review_min = max(1, round(n_issues * settings.REVIEW_MIN_PER_ISSUE))
        mpl = fmt.number(settings.MANUAL_MIN_PER_LINE, 1, lang)
        st.markdown(
            f"""<div class="cc-ba" data-testid="cc-before-after">
            {t['before']}: <span class="old">~{fmt.hours(manual_h, lang)}</span>
            <span class="cc-note">({n_lines} {t['lines_word']} × {mpl} min)</span><br/>
            {t['after']}: <span class="big">{fmt.seconds(elapsed_s, lang)}</span>
            + ~{review_min} min {t['review']} {fmt.plural(n_issues, t['issues_s'], t['issues_p'])}<br/>
            <span class="cc-note">{mpl} min/{t['per_line']}: <i>{t['est']}</i></span></div>""",
            unsafe_allow_html=True,
        )
    note(t["privacy"] if not res.llm_enabled else t["llm_on"])

    imp = [localise(w, lang) for w in res.warnings if is_important_warning(w)]
    other = [localise(w, lang) for w in res.warnings if not is_important_warning(w)]
    if imp:
        st.warning("**" + t["warnings_imp"] + "**\n\n" + "\n".join(f"- {w}" for w in imp))
    if other:
        with st.expander(f"{t['warnings_other']} ({len(other)})"):
            for w in other:
                st.markdown(f"- {w}")

    # ---------------- discrepancies
    st.subheader(t["table"])
    if not res.discrepancies:
        st.success("✅ " + t["no_issues"])
    else:
        insurers = sorted({d.insurer for d in res.discrepancies})
        types = sorted({d.type for d in res.discrepancies}, key=lambda x: labels[x])
        f1, f2, f3 = st.columns([1, 1, 1.5])
        sel_ins = f1.selectbox(t["filters_ins"], [None] + insurers, format_func=lambda x: t["all_f"] if x is None else x,
                               key="f_ins")
        sel_type = f2.selectbox(t["filters_type"], [None] + types,
                                format_func=lambda x: t["all_m"] if x is None else labels[x], key="f_type")
        sel_dir = f3.radio(t["filters_dir"], ["all", "pos", "neg"], horizontal=True, key="f_dir",
                           format_func=lambda x: t[f"dir_{x}"])
        rows = [d for d in res.discrepancies
                if (sel_ins is None or d.insurer == sel_ins) and (sel_type is None or d.type == sel_type)
                and (sel_dir == "all" or (sel_dir == "pos" and d.delta > 0) or (sel_dir == "neg" and d.delta < 0))]
        if not rows:
            st.warning(t["no_match_filter"])
        else:
            st.markdown(issues_table(rows, t, labels, lang), unsafe_allow_html=True)
            opts = list(range(len(rows)))
            pick = st.selectbox(
                t["pick"], opts, key="pick",
                format_func=lambda i: f"{i + 1}. {rows[i].insurer} · {labels[rows[i].type]} · {rows[i].policy_number} · "
                                      f"{E(rows[i].delta, signed=True)}")
            d = rows[pick if pick is not None and pick < len(rows) else 0]
            with st.container(border=True):
                st.markdown(f"**{labels[d.type]} · {d.insurer} · {d.policy_number} · "
                            f"{E(d.delta, signed=True)}** ({t['sev'][d.severity]})")
                st.markdown(f"**{t['what']}:** " + (d.explanation_pt if lang == "pt" else d.explanation_en))
                st.markdown(f"**{t['todo']}:** " + actions[d.type])
                st.markdown(f"**{t['evidence']}:**\n" + "\n".join(f"- `{evidence_text(e, lang)}`" for e in d.evidence))
        st.download_button(t["download_csv"], discrepancies_csv(res.discrepancies).encode("utf-8-sig"),
                           file_name=f"conta_certa_{res.period}.csv", mime="text/csv", key="dl_csv")
    if res.fuzzy_matches:
        with st.expander(f"≈ {len(res.fuzzy_matches)} {t['fuzzy']}"):
            st.dataframe(pd.DataFrame([{t["col_ins"]: f.insurer, t["fz_stmt"]: f.line_policy, t["fz_rec"]: f.receipt_policy,
                                        t["col_rec"]: f.receipt_number, t["fz_score"]: f.name_score}
                                       for f in res.fuzzy_matches]), hide_index=True, width="stretch")

    # ---------------- per insurer
    if res.insurers:
        st.subheader(t["per_insurer"])
        tabs = st.tabs([f"{s.insurer} ({s.discrepancy_count})" for s in res.insurers])
        for tab, s in zip(tabs, res.insurers):
            with tab:
                a, b, c, dcol = st.columns(4)
                a.metric(t["receive"], E(s.owed_to_broker))
                b.metric(t["paid_more"], E(s.overpaid_by_insurer))
                c.metric(f"{t['net'].capitalize()} ({t['net_pos'] if s.net_claim >= 0 else t['net_neg']})",
                         E(abs(s.net_claim)))
                dcol.metric(t["invoice"], E(s.invoice_amount), help=t["invoice_help"])
                note(f"{t['files']}: {', '.join(s.statement_files)} · "
                     f"{fmt.plural(s.line_count, t['lines_s'], t['lines_p'])}")
                key = f"email_pt_{res.run_id}_{s.insurer}"
                if lang == "pt":
                    text = st.text_area(t["email"], value=s.email_draft_pt, height=330, key=key)
                else:
                    ce, cp = st.columns(2)
                    with ce:
                        text = st.text_area(t["email"], value=s.email_draft_pt, height=360, key=key)
                    with cp:
                        st.markdown(f"<div class='cc-label'>{t['email_preview']}</div>", unsafe_allow_html=True)
                        prev = html.escape(s.email_draft_en).replace("\n", "<br/>")
                        st.markdown(f"<div class='cc-preview' role='region' aria-label='{t['email_preview']}'>"
                                    f"{prev}</div>", unsafe_allow_html=True)
                subject, _, body = text.partition("\n\n")
                subject = subject.replace("Assunto: ", "").replace("Subject: ", "")
                b1, b2, b3 = st.columns([1, 1.3, 1])
                with b1:
                    copy_button(text, t["copy"], t["copied"])
                b2.link_button(t["open_mail"], f"mailto:?subject={quote(subject)}&body={quote(body)}")
                b3.download_button(t["download_email"], text.encode("utf-8"),
                                   file_name=f"email_{s.insurer.split()[0].lower()}_{s.period}.txt",
                                   mime="text/plain", key=f"dl_{key}")


EVIDENCE_EN = [("1.ª ocorrência", "1st occurrence"), ("Duplicado", "Duplicate"), ("Extrato", "Statement"),
               ("Recibos", "Receipts"), ("Recibo", "Receipt"), ("sem linha correspondente", "no matching line"),
               ("sem correspondência", "no match"), ("Correspondência por", "Matched by"),
               ("n.º de recibo", "receipt no."), ("apólice + prémio", "policy + premium"),
               ("aproximação (apólice normalizada + nome)", "approximate (normalised policy + name)"),
               ("Taxa acordada", "Agreed rate"), ("Taxa no extrato", "Statement rate"), ("Ramo diferente", "Different line"),
               ("pág.", "p."), ("linha", "row"), ("folha", "sheet")]


def evidence_text(e: str, lang: str) -> str:
    if lang == "pt":
        return e
    for a, b in EVIDENCE_EN:
        e = e.replace(a, b)
    return e.replace(",", ".") if e.startswith("Agreed rate") or e.startswith("Statement rate") else e


def issues_table(rows, t: dict, labels: dict, lang: str) -> str:
    """Real <table> (screen-reader friendly, tabular numbers, sign + words, never colour alone). All file-derived
    text is HTML-escaped."""
    esc = html.escape
    head = "".join(f"<th scope='col'{' class=num' if n else ''}>{esc(h)}</th>" for h, n in [
        ("#", True), (t["col_ins"], False), (t["col_type"], False), (t["col_pol"], False), (t["col_rec"], False),
        (t["col_exp"], True), (t["col_act"], True), (t["col_delta"], True), (t["col_sev"], False)])
    body = []
    for i, d in enumerate(rows, 1):
        cls = "pos" if d.delta > 0 else ("neg" if d.delta < 0 else "zero")
        body.append(
            f"<tr><td class='num'>{i}</td><td>{esc(d.insurer)}</td><td>{esc(labels[d.type])}</td>"
            f"<td class='mono'>{esc(d.policy_number)}</td><td class='mono'>{esc(d.receipt_number or '—')}</td>"
            f"<td class='num'>{fmt.eur(d.expected, lang) if d.expected is not None else '—'}</td>"
            f"<td class='num'>{fmt.eur(d.actual, lang) if d.actual is not None else '—'}</td>"
            f"<td class='num {cls}'><b>{fmt.eur(d.delta, lang, signed=True)}</b></td>"
            f"<td class='sev {d.severity}'>{esc(t['sev'][d.severity])}</td></tr>")
    return (f"<div class='cc-table-wrap' tabindex='0' role='region' aria-label='{esc(t['table'])}'>"
            f"<table class='cc-table'><caption class='sr-only'>{esc(t['table'])}</caption>"
            f"<thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table></div>")


# ------------------------------------------------------------------ main
def do_run(t: dict, demo: bool, stm_files=None, rec_file=None, rates_file=None) -> None:
    st.session_state.pop("error", None)
    with st.spinner(t["processing"]):
        t0 = time.perf_counter()
        try:
            if demo:
                res, fell_back = run_backend()
            else:
                stm = [(f.name, f.getvalue()) for f in stm_files]
                rec = (rec_file.name, rec_file.getvalue())
                rates = (rates_file.name, rates_file.getvalue()) if rates_file else None
                res, fell_back = run_backend(stm, rec, rates)
            st.session_state["result"] = (res.model_dump(mode="json"), fell_back, time.perf_counter() - t0)
            st.session_state.pop("tbl", None)
        except BackendError as e:
            st.session_state["error"] = f"{t['error']}: {localise(str(e), 'en' if t is T['en'] else 'pt')}"
            st.session_state.pop("result", None)
        except Exception:  # never show a stack trace or exception name to the broker
            st.session_state["error"] = f"{t['error']}: {t['error_generic']}"
            st.session_state.pop("result", None)


def upload_section(t: dict) -> None:
    c1, c2 = st.columns([3, 2])
    with c1:
        stm_files = st.file_uploader(t["statements"], type=["pdf", "xlsx", "csv"], accept_multiple_files=True,
                                     key="up_stm")
        note(t["statements_help"])
    with c2:
        rec_file = st.file_uploader(t["receipts"], type=["csv", "xlsx"], key="up_rec")
        note(t["receipts_help"])
        rates_file = st.file_uploader(t["rates"], type=["json"], key="up_rates")
        note(t["rates_help"])
    b1, b2, _ = st.columns([1, 1, 2])
    run_clicked = b1.button(t["run"], type="primary", key="btn_run", width="stretch")
    demo_clicked = b2.button("▶ " + t["demo"], key="btn_demo", width="stretch")
    if run_clicked:
        if not stm_files or rec_file is None:
            st.session_state["error"] = t["need_files"]
            st.session_state.pop("result", None)
        else:
            do_run(t, False, stm_files, rec_file, rates_file)
        st.rerun()
    if demo_clicked:
        do_run(t, True)
        st.rerun()


def main() -> None:
    st.set_page_config(page_title="Conta Certa", page_icon="€", layout="wide")
    lang = "pt" if st.session_state.get("lang", "EN") == "PT" else "en"
    t = T[lang]
    inject_css(t)

    top_l, top_r = st.columns([6, 1.2])
    with top_l:
        st.markdown(f"""<header class='cc-top'><span class='cc-logo' aria-hidden='true'>€✓</span>
            <span><span class='cc-brand'>Conta Certa</span><br/><span class='cc-tag'>{t['tagline']}</span></span></header>""",
                    unsafe_allow_html=True)
    with top_r:
        st.radio("Language / Idioma", ["EN", "PT"], horizontal=True, key="lang")

    # ?demo=1 runs the demo on first load (live pitch safety)
    if st.query_params.get("demo") == "1" and not st.session_state.get("_auto_demo_done"):
        st.session_state["_auto_demo_done"] = True
        do_run(t, True)

    if st.session_state.get("error"):
        st.error("⛔ " + st.session_state["error"])
    if "result" in st.session_state:
        data, fell_back, elapsed = st.session_state["result"]
        render_result(ReconciliationResult.model_validate(data), t, lang, fell_back, elapsed)
        if st.button(t["new_run"], key="btn_new"):
            for k in ("result", "error", "up_stm", "up_rec", "up_rates", "tbl"):
                st.session_state.pop(k, None)
            st.rerun()
        with st.expander(t["step1_again"], expanded=False):
            upload_section(t)
    else:
        st.subheader(t["step1"])
        upload_section(t)
        if not st.session_state.get("error"):
            st.info("📂 " + t["need_files"])

    st.markdown(f"<div class='cc-footer'>{t['footer']}</div>", unsafe_allow_html=True)


main()
