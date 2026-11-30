"""Cross-sell and Retention tabs (same visual system as Commissions: cc-box headline, row-button table, evidence card).

Both read the portfolio export in st.session_state['book'] = {"name", "data", "messages", "origin", "simulated"},
loaded by the October demo (simulated Libax portfolio via FRANK + demo inbox), by the Sources step, or by the
upload below. Results are computed in-process (fast, deterministic) and cached per book.
"""
from __future__ import annotations

import csv
import html

from contact_ui import contact_actions
import io
from typing import Callable

import streamlit as st

from core import fmt
import home_ui

TX = {
    "en": {
        "tab_comm": "Commissions", "tab_xs": "Cross-sell", "tab_ret": "Retention",
        "empty_h": "No portfolio export loaded yet",
        "empty_xs": "Cross-sell needs your management system's <b>portfolio export</b> (policy book): one row per policy "
                    "with client, policy, insurer, line of business, status and annual premium (CSV or XLSX).",
        "empty_ret": "Retention needs your management system's <b>portfolio export</b> (policy book): one row per policy "
                     "with client, policy, insurer, line, status, annual and previous-year premium (CSV or XLSX). "
                     "Client emails from the connected inbox are read too.",
        "empty_demo": "▶ Run the October demo", "upload": "Upload a portfolio export (CSV or XLSX)",
        "xs_kicker": "Cross-sell · new business", "xs_unit": "/ year in new commission",
        "xs_meta": "{n} opportunities · {c} clients · {r} retain-first (high churn risk, not counted)",
        "ret_kicker": "Retention · clients at risk", "ret_unit": "/ year of commission at risk",
        "ret_meta": "{h} high-risk · {m} medium-risk clients (amount = high + medium) · {e}",
        "emails_kw": "{n} client emails read with the keyword classifier",
        "emails_ai": "{n} client emails classified by AI",
        "approval": "Nothing is sent without your approval.",
        "decide": "Decision support only: you decide. Nothing is sent or changed automatically. No sensitive data and "
                  "no health inference are used.",
        "f_product": "Product", "f_status": "Show", "f_band": "Risk band", "all": "All",
        "st_open": "Open opportunities", "st_rf": "Retain first", "b_high": "High", "b_medium": "Medium", "b_low": "Low",
        "c_client": "Client", "c_product": "Suggested product", "c_value": "€ / year", "c_lk": "Signals",
        "c_action": "Suggested action", "c_risk": "€ at risk", "c_band": "Risk",
        "top": "Showing the top {k} of {n}, ranked by expected commission × signals. Download the CSV for all.",
        "none": "Nothing matches these filters.", "pick": "Selected client",
        "why": "Why", "signals": "Signals", "evidence": "Policies", "points": "pts", "msgs": "Messages from this client", "no_msgs": "No messages from this client in the inbox: the score comes from the portfolio data below.", "portfolio": "Client portfolio", "from": "From", "intent": "Detected", "intents": {"cancel": "cancellation intent", "price": "price complaint", "service": "service complaint"},
        "draft": "Message to the client (PT-PT, editable)", "preview": "English preview (not sent)",
        "copy": "Copy message", "copied": "Copied", "open_mail": "Open in email app", "download": "Download message", "csv": "Download CSV (all)",
        "ai_btn": "✦ Personalise wording with AI", "ai_label": "Written by AI · review",
        "ai_fail": "The AI wording did not pass the checks (amounts/facts); the template is kept.",
        "ai_hint": "Connect an AI provider in Sources to personalise the wording (amounts and facts always come from your data).",
        "retain": "Retain first", "selected": "selected", "score": "Score",
        "rows_hint": "Click a row or press Enter on it to see the evidence.",
        "source": "Portfolio: {o}",
    },
    "pt": {
        "tab_comm": "Comissões", "tab_xs": "Venda cruzada", "tab_ret": "Retenção",
        "empty_h": "Ainda não há exportação de carteira",
        "empty_xs": "A venda cruzada precisa da <b>exportação da carteira</b> do seu sistema de gestão: uma linha por "
                    "apólice com cliente, apólice, seguradora, ramo, estado e prémio anual (CSV ou XLSX).",
        "empty_ret": "A retenção precisa da <b>exportação da carteira</b> do seu sistema de gestão: uma linha por apólice "
                     "com cliente, apólice, seguradora, ramo, estado, prémio anual e do ano anterior (CSV ou XLSX). "
                     "Os emails de clientes da caixa ligada também são lidos.",
        "empty_demo": "▶ Ver a demonstração de outubro", "upload": "Carregar exportação da carteira (CSV ou XLSX)",
        "xs_kicker": "Venda cruzada · novo negócio", "xs_unit": "/ ano em nova comissão",
        "xs_meta": "{n} oportunidades · {c} clientes · {r} a reter primeiro (risco de saída elevado, não contam)",
        "ret_kicker": "Retenção · clientes em risco", "ret_unit": "/ ano de comissão em risco",
        "ret_meta": "{h} clientes de risco elevado · {m} de risco médio (valor = elevado + médio) · {e}",
        "emails_kw": "{n} emails de clientes lidos pelo classificador de palavras-chave",
        "emails_ai": "{n} emails de clientes classificados por IA",
        "approval": "Nada é enviado sem a sua aprovação.",
        "decide": "Apoio à decisão: quem decide é o mediador. Nada é enviado nem alterado automaticamente. Não são usados "
                  "dados sensíveis nem inferências de saúde.",
        "f_product": "Produto", "f_status": "Mostrar", "f_band": "Nível de risco", "all": "Todos",
        "st_open": "Oportunidades abertas", "st_rf": "Reter primeiro", "b_high": "Elevado", "b_medium": "Médio",
        "b_low": "Baixo",
        "c_client": "Cliente", "c_product": "Produto sugerido", "c_value": "€ / ano", "c_lk": "Sinais",
        "c_action": "Ação sugerida", "c_risk": "€ em risco", "c_band": "Risco",
        "top": "A mostrar as {k} primeiras de {n}, por comissão esperada × sinais. Descarregue o CSV para ver todas.",
        "none": "Nada corresponde a estes filtros.", "pick": "Cliente selecionado",
        "why": "Porquê", "signals": "Sinais", "evidence": "Apólices", "points": "pts", "msgs": "Mensagens deste cliente", "no_msgs": "Sem mensagens deste cliente na caixa: a pontuação vem dos dados da carteira abaixo.", "portfolio": "Carteira do cliente", "from": "De", "intent": "Detetado", "intents": {"cancel": "intenção de anular", "price": "queixa de preço", "service": "queixa de serviço"},
        "draft": "Mensagem ao cliente (PT-PT, editável)", "preview": "Pré-visualização em inglês (não é enviada)",
        "copy": "Copiar mensagem", "copied": "Copiado", "open_mail": "Abrir no programa de email", "download": "Descarregar mensagem", "csv": "Descarregar CSV (tudo)",
        "ai_btn": "✦ Personalizar o texto com IA", "ai_label": "Escrito por IA · reveja",
        "ai_fail": "O texto da IA não passou as verificações (valores/factos); mantém-se o modelo.",
        "ai_hint": "Ligue um fornecedor de IA nas Fontes para personalizar o texto (valores e factos vêm sempre dos seus dados).",
        "retain": "Reter primeiro", "selected": "selecionado", "score": "Pontuação",
        "rows_hint": "Clique numa linha ou prima Enter para ver a evidência.",
        "source": "Carteira: {o}",
    },
}
TOP_K = 25


# ------------------------------------------------------------------ data
def set_book(name: str, data: bytes, messages: list, origin: str, simulated: bool) -> None:
    st.session_state["book"] = {"name": name, "data": data, "messages": messages, "origin": origin,
                                "simulated": simulated}
    for k in ("xs_res", "ch_res", "xs_sel", "ch_sel", "book_err"):
        st.session_state.pop(k, None)
    for k in [k for k in st.session_state if str(k).startswith(("xs_draft_", "ch_draft_"))]:
        st.session_state.pop(k, None)


def load_demo_book() -> None:
    from connectors.email_inbox import DemoInbox
    from connectors.erp import FrankDirectPortfolio
    f = FrankDirectPortfolio("Libax").fetch("2026-10")
    set_book(f.filename, f.data, DemoInbox().fetch_messages("2026-10"), f.origin, True)


def _results():
    """(CrossSellResult, ChurnResult) for the loaded book, cached in session; None if no/invalid book."""
    from core import churn, crosssell
    from core.book import BookError, default_rates, parse_book
    b = st.session_state.get("book")
    if not b:
        return None
    sig = (b["name"], len(b["data"]), b.get("origin"))
    if "xs_res" not in st.session_state or st.session_state.get("res_for") != sig:
        st.session_state.pop("book_err", None)
        st.session_state["res_for"] = sig
        try:
            book, rates = parse_book(b["data"], b["name"]), default_rates()
        except BookError as e:
            st.session_state["book_err"] = str(e)
            st.session_state.pop("book", None)
            return None
        ch = churn.analyse(book, rates, b.get("messages") or [])
        st.session_state["ch_res"] = ch
        st.session_state["xs_res"] = crosssell.analyse(book, rates, ch)
    return st.session_state["xs_res"], st.session_state["ch_res"]


def _cell(text) -> str:
    return "`" + str(text).replace("`", "'") + "`"


def _empty(x: dict, kind: str, uid: str, on_demo: Callable[[], None]) -> None:
    if st.session_state.get("book_err"):
        st.error("⛔ " + st.session_state["book_err"])
    st.markdown(f"<section class='cc-box'><div class='cc-kicker'>{x['empty_h']}</div>"
                f"<p class='cc-hero-sub'>{x['empty_' + kind]}</p></section>", unsafe_allow_html=True)
    if st.button(x["empty_demo"], key=f"{uid}_demo"):  # secondary: one primary button per page (Commissions)
        on_demo()
        st.rerun()
    _uploader(x, uid)


def _uploader(x: dict, uid: str) -> None:
    up = st.file_uploader(x["upload"], type=["csv", "xlsx"], key=f"{uid}_up")
    if up is not None and st.session_state.get(f"{uid}_up_done") != (up.name, up.size):
        st.session_state[f"{uid}_up_done"] = (up.name, up.size)
        msgs = (st.session_state.get("book") or {}).get("messages") or st.session_state.get("inbox_messages") or []
        set_book(up.name, up.getvalue(), msgs, "uploaded file", False)
        st.rerun()


def _headline(kicker: str, amount: str, unit: str, meta: str, aria: str) -> None:
    st.markdown(f"""<section class="cc-box" role="status" aria-label="{html.escape(aria)}">
        <div class="cc-kicker">{html.escape(kicker)}</div>
        <div class="cc-amount" data-testid="cc-headline-{aria[:2].lower()}">{amount} <span style="font-size:1.3rem;font-weight:700">{html.escape(unit)}</span></div>
        <div class="cc-meta">{html.escape(meta)}</div></section>""", unsafe_allow_html=True)


def _client_messages(x: dict, client_id: str) -> None:
    """The client's own emails (sender, date, subject, full text and what was detected), so the broker reads the
    case in context before acting. Comes from the connected inbox; nothing here is generated."""
    res = st.session_state.get("ch_res")
    notes = [n for n in (getattr(res, "emails", None) or []) if n.client_id == client_id]
    st.markdown(f"<div class='cc-evh'>{html.escape(x['msgs'])} ({len(notes)})</div>", unsafe_allow_html=True)
    if not notes:
        st.caption(x["no_msgs"])
        return
    for n in notes:
        tags = ", ".join(x["intents"].get(i, i) for i in n.intents) or "—"
        head = " · ".join(v for v in (n.date[:16].replace("T", " "), f"{x['from']}: {n.sender}" if n.sender else "") if v)
        body = html.escape(n.body or "").replace("\n", "<br/>")
        st.markdown(f"<div class='cc-preview' tabindex='0' role='region' aria-label='{html.escape(n.subject)}'>"
                    f"<b>{html.escape(n.subject)}</b><br/><span style='font-size:.9em'>{html.escape(head)}</span>"
                    f"<br/><br/>{body}<br/><br/><i>{html.escape(x['intent'])}: {html.escape(tags)}</i></div>",
                    unsafe_allow_html=True)


def _draft_block(x: dict, lang: str, uid: str, item, personalise, ai_cfg, note, copy_button) -> None:
    key = f"{uid}_draft_{item.client_id}_{getattr(item, 'rule', 'r')}"
    if key not in st.session_state:
        st.session_state[key] = item.draft_pt
        st.session_state[key + "_m"] = "template"
    if st.session_state.get(key + "_m") == "ai":
        st.markdown(f"<span class='cc-tag-ai'>✦ {html.escape(x['ai_label'])}</span>", unsafe_allow_html=True)
    text = st.text_area(x["draft"], key=key, height=260)
    st.markdown(f"<div class='cc-label'>{x['preview']}</div><div class='cc-preview' tabindex='0' role='region' "
                f"aria-label='{x['preview']}'>{html.escape(item.draft_en).replace(chr(10), '<br/>')}</div>",
                unsafe_allow_html=True)
    with st.container(horizontal=True, gap="small", vertical_alignment="center"):
        copy_button(text, x["copy"], x["copied"], f"{x['copy']} · {item.client_name}", uid=key)
        # email / WhatsApp / Teams / call invite: each only opens the broker's own tool, pre-filled
        contact_actions(text, st.session_state.get("lang", "EN"), key, who=item.client_name)
        st.download_button(x["download"], text.encode("utf-8"), file_name=f"mensagem_{item.client_id}.txt",
                           mime="text/plain", key=f"dl_{key}")
        if ai_cfg is not None and st.button(x["ai_btn"], key=f"ai_{key}"):
            out = personalise(item, ai_cfg)
            if out.draft_method == "ai":
                st.session_state[key] = out.draft_pt
                st.session_state[key + "_m"] = "ai"
            else:
                st.session_state[key + "_fail"] = True
            st.rerun()
    if st.session_state.pop(key + "_fail", False):
        st.warning(x["ai_fail"])
    if ai_cfg is None:
        note(x["ai_hint"])
    note(f"<b>{x['approval']}</b>")


def _rows(uid: str, items: list, sel_key: str, cells_fn, sign_fn) -> None:
    ids = [f"{o.client_id}|{getattr(o, 'rule', '')}" for o in items]
    if st.session_state.get(sel_key) not in ids:
        st.session_state[sel_key] = ids[0]

    def select(i: str) -> None:
        st.session_state[sel_key] = i

    with st.container(key=f"{uid}_rows", gap=None):
        for n, (i, o) in enumerate(zip(ids, items), 1):
            cur = i == st.session_state[sel_key]
            cells = [_cell(f"▶ {n}" if cur else str(n))] + [_cell(c) for c in cells_fn(o)]
            if cur:
                cells.append(_cell("selected"))
            with st.container(key=f"irow_{sign_fn(o)}_{uid}{n}"):
                st.button(" ".join(cells), key=f"{uid}_row_{i}", on_click=select, args=(i,), width="stretch")


# ------------------------------------------------------------------ Cross-sell tab
def render_crosssell(lang: str, note, copy_button, ai_cfg, on_demo) -> None:
    from core.crosssell import personalise
    x = TX[lang]
    res = _results()
    if res is None:
        _empty(x, "xs", "xs", on_demo)
        return
    xs, _ = res
    E = lambda v: fmt.eur(v, lang)  # noqa: E731
    _headline(x["xs_kicker"], E(xs.total_commission), x["xs_unit"],
              x["xs_meta"].format(n=xs.n_open, c=xs.n_clients_open, r=xs.n_retain_first), "Cross-sell result")
    note(html.escape(x["source"].format(o=st.session_state["book"]["origin"])) + " · " + f"<b>{x['approval']}</b>")
    products = sorted({o.product for o in xs.opportunities})
    hx = home_ui.HX[lang]
    _id = lambda o: f"{o.client_id}|{o.rule}"  # noqa: E731
    home_ui.todo_progress(hx, "x", [_id(o) for o in xs.opportunities if o.status == "open"])
    f1, f2, f3 = st.columns([1, 1, 0.8])
    prod = f1.selectbox(x["f_product"], ["__all__"] + products, key="xs_f_prod",
                        format_func=lambda p: x["all"] if p == "__all__" else p)
    stat = f2.selectbox(x["f_status"], ["open", "retain_first"], key="xs_f_stat",
                        format_func=lambda s: x["st_open"] if s == "open" else x["st_rf"])
    tflt = home_ui.todo_filter(hx, f3, "xs_f_todo")
    items = [o for o in xs.opportunities if o.status == stat and (prod == "__all__" or o.product == prod)
             and home_ui.todo_match("x", _id(o), tflt)]
    if not items:
        st.info(x["none"])
        return
    shown = items[:TOP_K]
    if len(items) > TOP_K:
        note(x["top"].format(k=TOP_K, n=len(items)))
    left, right = st.columns([1.6, 1], gap="medium")
    with left:
        st.markdown(f"<div class='cc-thead' aria-hidden='true'><span>#</span><span>{x['c_client']}</span>"
                    f"<span>{x['c_product']}</span><span class='r'>{x['c_value']}</span><span>{x['c_lk']} · {hx['status']}</span></div>",
                    unsafe_allow_html=True)
        _rows("xs", shown, "xs_sel",
              lambda o: [o.client_name, o.product, E(o.commission), f"{o.likelihood}/4"
                         + (f" · {x['retain']}" if o.status == "retain_first" else "")
                         + " · " + home_ui.todo_word(hx, home_ui.todo_get("x", _id(o)))],
              lambda o: "pos" if o.status == "open" else "zero")
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=";")
        w.writerow(["client_id", "client", "type", "rule", "product", "status", "est_premium", "rate", "commission",
                    "signals", "main_insurer", "churn_band"])
        for o in xs.opportunities:
            w.writerow([o.client_id, o.client_name, o.client_type, o.rule, o.product, o.status,
                        fmt.number(o.est_premium, 2, "pt"), fmt.number(o.rate * 100, 2, "pt"),
                        fmt.number(o.commission, 2, "pt"), o.likelihood, o.main_insurer, o.churn_band])
        st.download_button(x["csv"], buf.getvalue().encode("utf-8-sig"), file_name=f"cross_sell_{xs.as_of}.csv",
                           mime="text/csv", key="xs_csv")
    with right:
        sel = st.session_state["xs_sel"]
        o = next(o for o in shown if f"{o.client_id}|{o.rule}" == sel)
        with st.container(border=True, key="xs_detail"):
            st.markdown(f"<div class='cc-dhead' aria-live='polite'>{html.escape(o.client_name)} · "
                        f"{html.escape(o.product)}</div><div class='cc-damt pos'>{E(o.commission)} "
                        f"<span class='cc-dsev'>{html.escape(x['c_value'])}</span></div>", unsafe_allow_html=True)
            home_ui.todo_widget(hx, "x", sel)
            sig = o.signals_pt if lang == "pt" else o.signals_en
            ev = "".join(f"<li>{html.escape(s)}</li>" for s in sig)
            pol = "".join(f"<li>{html.escape(s)}</li>" for s in o.evidence)
            with st.expander(f"{x['why']} · {x['signals']} ({o.likelihood}/4)", expanded=True):
                st.markdown(html.escape(o.explanation_pt if lang == "pt" else o.explanation_en))
                st.markdown(f"<ul class='cc-ev'>{ev}</ul><div class='cc-evh'>{x['portfolio']}</div>"
                            f"<ul class='cc-ev'>{pol}</ul>", unsafe_allow_html=True)
            _client_messages(x, o.client_id)
            _draft_block(x, lang, "xs", o, personalise, ai_cfg, note, copy_button)


# ------------------------------------------------------------------ Retention tab
def render_retention(lang: str, note, copy_button, ai_cfg, on_demo) -> None:
    from core.churn import personalise
    x = TX[lang]
    res = _results()
    if res is None:
        _empty(x, "ret", "ch", on_demo)
        return
    _, ch = res
    E = lambda v: fmt.eur(v, lang)  # noqa: E731
    em = (x["emails_ai"] if ch.email_method == "ai" else x["emails_kw"]).format(n=ch.emails_matched)
    _headline(x["ret_kicker"], E(ch.eur_at_risk_flagged), x["ret_unit"],
              x["ret_meta"].format(h=ch.n_high, m=ch.n_medium, e=em), "Retention result")
    note(f"<b>{x['approval']}</b>")
    hx = home_ui.HX[lang]
    _rid = lambda r: f"{r.client_id}|"  # noqa: E731
    home_ui.todo_progress(hx, "r", [_rid(r) for r in ch.clients if r.band in ("high", "medium")])
    f1, f2 = st.columns([2, 1])
    band = f1.selectbox(x["f_band"], ["flagged", "high", "medium", "low"], key="ch_f_band", help=x["decide"],
                        format_func=lambda b: {"flagged": f"{x['b_high']} + {x['b_medium']}", "high": x["b_high"],
                                               "medium": x["b_medium"], "low": x["b_low"]}[b])
    tflt = home_ui.todo_filter(hx, f2, "ch_f_todo")
    items = [r for r in ch.clients if (r.band in ("high", "medium") if band == "flagged" else r.band == band)
             and home_ui.todo_match("r", _rid(r), tflt)]
    if not items:
        st.info(x["none"])
        return
    shown = items[:TOP_K]
    if len(items) > TOP_K:
        note(x["top"].format(k=TOP_K, n=len(items)))
    bands = {"high": x["b_high"], "medium": x["b_medium"], "low": x["b_low"]}
    left, right = st.columns([1.6, 1], gap="medium")
    with left:
        st.markdown(f"<div class='cc-thead' aria-hidden='true'><span>#</span><span>{x['c_client']}</span>"
                    f"<span>{x['c_action']}</span><span class='r'>{x['c_risk']}</span><span>{x['c_band']} · {hx['status']}</span></div>",
                    unsafe_allow_html=True)
        _rows("ch", shown, "ch_sel",
              lambda r: [r.client_name, r.action_pt if lang == "pt" else r.action_en, E(r.eur_at_risk),
                         f"{bands[r.band]} · " + home_ui.todo_word(hx, home_ui.todo_get("r", _rid(r)))],
              lambda r: "neg" if r.band == "high" else "zero")
    with right:
        sel = st.session_state["ch_sel"]
        r = next(r for r in shown if f"{r.client_id}|" == sel)
        with st.container(border=True, key="ch_detail"):
            st.markdown(f"<div class='cc-dhead' aria-live='polite'>{html.escape(r.client_name)} · "
                        f"{html.escape(bands[r.band])}</div><div class='cc-damt neg'>{E(r.eur_at_risk)} "
                        f"<span class='cc-dsev'>{html.escape(x['c_risk'])} · {x['score']} {r.score}/100</span></div>",
                        unsafe_allow_html=True)
            st.markdown(f"**{x['c_action']}:** " + html.escape(r.action_pt if lang == "pt" else r.action_en))
            home_ui.todo_widget(hx, "r", sel)
            sig = "".join(f"<li><b>+{s.points} {x['points']}</b> · {html.escape(s.label_pt if lang == 'pt' else s.label_en)}"
                          + (f" — {html.escape(s.evidence)}" if s.evidence else "") + "</li>" for s in r.signals)
            pol = "".join(f"<li>{html.escape(p)}</li>" for p in r.policies)
            _client_messages(x, r.client_id)
            with st.expander(f"{x['signals']} · {x['portfolio']}", expanded=True):
                st.markdown(f"<ul class='cc-ev'>{sig}</ul><div class='cc-evh'>{x['portfolio']}</div>"
                            f"<ul class='cc-ev'>{pol}</ul>", unsafe_allow_html=True)
            _draft_block(x, lang, "ch", r, personalise, ai_cfg, note, copy_button)
