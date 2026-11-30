"""App shell: guided first run (Connect -> Check -> Act), Overview cards, section switcher, connection status line
and per-item to-do status (To do -> Sent -> Done). Changing a status never sends anything."""
from __future__ import annotations

import html
from typing import Callable

import streamlit as st

HX = {
    "en": {
        "nav": "Section", "nav_ov": "Overview", "nav_comm": "Commissions", "nav_xs": "Cross-sell", "nav_ret": "Retention",
        "steps": ["Connect", "Check", "Act"], "step_aria": "Progress", "step_word": "Step",
        "g1_h": "Connect your sources",
        "g1_sub": "Read-only. Nothing is sent without your approval.",
        "g_inbox": "Email inbox", "g_inbox_txt": "Where insurers send commission statements.",
        "g_erp": "Management system", "g_erp_txt": "Receipts collected and the policy book.",
        "g_ai": "AI reader (optional)", "g_ai_txt": "Reads statements in layouts never seen before.",
        "g_inbox_btn": "Use demo inbox", "g_erp_btn": "Use demo Libax (simulated)", "g_ai_btn": "Skip AI",
        "g_demo_conns": "Use demo connections", "g_own": "⚙ Connect my own", "g_skip": "Skip — run the full demo",
        "g_next": "Next: check", "g_next_help": "Connect an inbox and a management system first.",
        "connected": "Connected", "not_connected": "Not connected", "skipped": "Off",
        "g2_h": "Ready to check {per}",
        "g2_demo_inbox": "5 statements from 5 insurers (demo inbox)",
        "g2_imap": "Statements from {who}",
        "g2_erp_sim": "Receipts and policy book from {erp} (simulated)",
        "g2_erp_exp": "Receipts from your {erp} export",
        "g2_ai_on": "AI reader on ({prov})", "g2_ai_off": "AI reader off: nothing leaves the server",
        "g2_run": "Run the check", "g2_back": "Back",
        "hint": "Start with Commissions: {n} items to review.",
        "ov_comm": "€ to recover", "ov_xs": "€ / year opportunity", "ov_ret": "€ / year at risk",
        "ov_comm_line": "{n} issues across {i} insurers", "ov_xs_line": "{n} opportunities · {c} clients",
        "ov_ret_line": "{h} high · {m} medium risk clients", "ov_none": "Load a portfolio export",
        "open": "Open", "open_aria": "Open {tab}",
        "status": "Status", "st_help": "Your follow-up only. Changing it never sends anything.",
        "s_todo": "To do", "s_sent": "Sent", "s_done": "Done", "all": "All",
        "progress": "{d} of {n} done",
        "line_inbox": "Inbox", "line_erp": "Management system", "line_ai": "AI",
        "line_demo": "demo", "line_off": "off", "line_none": "not connected", "line_sim": "simulated",
        "conn_btn": "⚙ Connections", "conn_h": "Connections", "conn_close": "Close",
        "upload_h": "Upload files instead", "start_over": "Start over",
    },
    "pt": {
        "nav": "Secção", "nav_ov": "Resumo", "nav_comm": "Comissões", "nav_xs": "Venda cruzada", "nav_ret": "Retenção",
        "steps": ["Ligar", "Conferir", "Agir"], "step_aria": "Progresso", "step_word": "Passo",
        "g1_h": "Ligue as suas fontes",
        "g1_sub": "Só leitura. Nada é enviado sem a sua aprovação.",
        "g_inbox": "Caixa de email", "g_inbox_txt": "Onde as seguradoras enviam os extratos de comissões.",
        "g_erp": "Sistema de gestão", "g_erp_txt": "Recibos cobrados e carteira de apólices.",
        "g_ai": "Leitor IA (opcional)", "g_ai_txt": "Lê extratos com formatos nunca vistos.",
        "g_inbox_btn": "Usar caixa de demonstração", "g_erp_btn": "Usar Libax de demonstração (simulado)",
        "g_ai_btn": "Saltar IA",
        "g_demo_conns": "Usar ligações de demonstração", "g_own": "⚙ Ligar as minhas",
        "g_skip": "Saltar — ver a demonstração completa",
        "g_next": "Seguinte: conferir", "g_next_help": "Ligue primeiro uma caixa de email e um sistema de gestão.",
        "connected": "Ligado", "not_connected": "Não ligado", "skipped": "Desligado",
        "g2_h": "Pronto para conferir {per}",
        "g2_demo_inbox": "5 extratos de 5 seguradoras (caixa de demonstração)",
        "g2_imap": "Extratos de {who}",
        "g2_erp_sim": "Recibos e carteira do {erp} (simulado)",
        "g2_erp_exp": "Recibos da exportação do {erp}",
        "g2_ai_on": "Leitor IA ligado ({prov})", "g2_ai_off": "Leitor IA desligado: nada sai do servidor",
        "g2_run": "Conferir", "g2_back": "Voltar",
        "hint": "Comece pelas Comissões: {n} itens para rever.",
        "ov_comm": "€ a recuperar", "ov_xs": "€ / ano de oportunidade", "ov_ret": "€ / ano em risco",
        "ov_comm_line": "{n} divergências em {i} seguradoras", "ov_xs_line": "{n} oportunidades · {c} clientes",
        "ov_ret_line": "{h} clientes de risco elevado · {m} médio", "ov_none": "Carregue a exportação da carteira",
        "open": "Abrir", "open_aria": "Abrir {tab}",
        "status": "Estado", "st_help": "Só para o seu acompanhamento. Mudar o estado nunca envia nada.",
        "s_todo": "Por fazer", "s_sent": "Enviado", "s_done": "Feito", "all": "Todos",
        "progress": "{d} de {n} feitos",
        "line_inbox": "Caixa", "line_erp": "Sistema de gestão", "line_ai": "IA",
        "line_demo": "demonstração", "line_off": "desligada", "line_none": "não ligado", "line_sim": "simulado",
        "conn_btn": "⚙ Ligações", "conn_h": "Ligações", "conn_close": "Fechar",
        "upload_h": "Em alternativa, carregar ficheiros", "start_over": "Recomeçar",
    },
}
NAV = ["ov", "comm", "xs", "ret"]
STATUSES = ["todo", "sent", "done"]
ICON = {"todo": "○", "sent": "✉", "done": "✓"}
# widget keys whose values must survive a section switch (Streamlit drops the state of widgets not rendered in a run)
PERSIST = ("f_", "xs_f_", "ch_f_", "email_", "xs_draft_", "ch_draft_", "ins_sel", "pick_")


def keep_widget_state() -> None:
    for k in list(st.session_state.keys()):
        if isinstance(k, str) and k.startswith(PERSIST) and not k.endswith(("_m", "_fail")):
            st.session_state[k] = st.session_state[k]


CSS = """<style>
.st-key-nav [role="radiogroup"] { gap:0 !important; border-bottom:1px solid var(--line); flex-wrap:wrap; }
.st-key-nav [role="radiogroup"] > label { padding:.55rem 1.1rem !important; margin:0 !important; border-bottom:3px solid transparent;
  cursor:pointer; }
.st-key-nav [role="radiogroup"] > label > div:first-child { display:none !important; }
.st-key-nav [role="radiogroup"] > label p { font-size:1.05rem !important; font-weight:600; color:var(--ink); }
.st-key-nav [role="radiogroup"] > label:has(input:checked) { border-bottom-color:var(--accent); }
.st-key-nav [role="radiogroup"] > label:has(input:checked) p { font-weight:800; color:var(--brand9); }
.st-key-nav [role="radiogroup"] > label:has(input:focus-visible) { outline:3px solid var(--brand9); outline-offset:-3px; }
.cc-steps { display:flex; gap:.5rem; list-style:none; padding:0; margin:.2rem 0 1rem 0; flex-wrap:wrap; }
.cc-steps li { padding:.35rem .9rem; border-radius:999px; border:1px solid var(--line); color:var(--ink3); font-weight:600; }
.cc-steps li.done { color:var(--brand9); border-color:var(--brand9); }
.cc-steps li[aria-current="step"] { background:var(--brand9); color:#fff; border-color:var(--brand9); }
.cc-ov-k { font-weight:700; color:var(--ink); font-size:1.05rem; }
.cc-ov-n { font-size:2.4rem; font-weight:800; color:var(--brand9); line-height:1.15; font-variant-numeric:tabular-nums; }
.cc-ov-n.neg { color:var(--against); }
.cc-ov-l { color:var(--ink3); margin:.1rem 0 .5rem 0; }
.cc-line { color:var(--ink); font-size:.95rem; }
.cc-gcard-h { font-weight:800; font-size:1.15rem; color:var(--ink); }
.cc-hint { font-weight:700; color:var(--brand9); margin:.2rem 0 .6rem 0; }
</style>"""


def step_indicator(x: dict, cur: int) -> None:
    items = []
    for i, name in enumerate(x["steps"], 1):
        cls = "done" if i < cur else ""
        cur_attr = " aria-current='step'" if i == cur else ""
        mark = "✓" if i < cur else ["①", "②", "③"][i - 1]
        items.append(f"<li class='{cls}'{cur_attr}><span class='cc-sr'>{x['step_word']} {i}: </span>"
                     f"<span aria-hidden='true'>{mark}</span> {html.escape(name)}</li>")
    st.markdown(f"<ol class='cc-steps' aria-label='{x['step_aria']}'>{''.join(items)}</ol>", unsafe_allow_html=True)


def conn_line(x: dict, ai_label: str | None) -> str:
    inbox, erp = st.session_state.get("src_inbox"), st.session_state.get("src_erp")
    if not inbox:
        i = f"{x['line_none']} ✕"
    elif inbox["mode"] == "demo":
        i = f"{x['line_demo']} ✓"
    else:
        i = f"{inbox['user']} ✓"
    if not erp:
        e = f"{x['line_none']} ✕"
    else:
        e = f"{erp['provider']}" + (f" ({x['line_sim']})" if erp["mode"] == "frank" else "") + " ✓"
    a = f"{ai_label} ✓" if ai_label else x["line_off"]
    return f"{x['line_inbox']}: {i} · {x['line_erp']}: {e} · {x['line_ai']}: {a}"


# ------------------------------------------------------------------ to-do status
def todo_get(kind: str, iid: str) -> str:
    return st.session_state.setdefault("todo", {}).get(f"{kind}:{iid}", "todo")


def todo_word(x: dict, s: str) -> str:
    return f"{ICON[s]} {x['s_' + s]}"


def todo_widget(x: dict, kind: str, iid: str) -> None:
    """Status of the selected item (one stable widget per list, so focus stays put when the selection changes)."""
    wkey = f"todo_w_{kind}"
    st.session_state[wkey] = todo_get(kind, iid)

    def _set() -> None:
        st.session_state.setdefault("todo", {})[f"{kind}:{iid}"] = st.session_state[wkey]
    st.radio(x["status"], STATUSES, key=wkey, horizontal=True, on_change=_set, help=x["st_help"],
             format_func=lambda s: todo_word(x, s))


def todo_progress(x: dict, kind: str, ids: list[str]) -> None:
    if not ids:
        return
    d = sum(1 for i in ids if todo_get(kind, i) == "done")
    st.progress(d / len(ids), text=x["progress"].format(d=d, n=len(ids)))


def todo_filter(x: dict, container, key: str) -> str:
    return container.selectbox(x["status"], ["__all__"] + STATUSES, key=key,
                               format_func=lambda s: x["all"] if s == "__all__" else todo_word(x, s))


def todo_match(kind: str, iid: str, flt: str) -> bool:
    return flt == "__all__" or todo_get(kind, iid) == flt


# ------------------------------------------------------------------ overview
def _set_nav(v: str) -> None:
    st.session_state["nav"] = v


def overview(x: dict, cards: list[tuple[str, str, str, str, str]], hint: str | None) -> None:
    """cards: (nav value, label, amount, one line, css class)."""
    if hint:
        st.markdown(f"<p class='cc-hint' role='status'>→ {html.escape(hint)}</p>", unsafe_allow_html=True)
    cols = st.columns(3, gap="medium")
    for n, (col, (nav, label, amount, line, cls)) in enumerate(zip(cols, cards)):
        with col, st.container(border=True, key=f"ov_card_{nav}"):
            st.markdown(f"<div class='cc-ov-k' role='heading' aria-level='2'>{html.escape(label)}</div>"
                        f"<div class='cc-ov-n {cls}' data-testid='cc-ov-{nav}'>{html.escape(amount)}</div>"
                        f"<div class='cc-ov-l'>{html.escape(line)}</div>", unsafe_allow_html=True)
            tab = x["nav_" + nav]
            st.button(f"{x['open']} {tab} →", key=f"ov_open_{nav}", on_click=_set_nav, args=(nav,),
                      type="primary" if n == 0 else "secondary", width="stretch")


def nav_bar(x: dict) -> str:
    if "_nav_next" in st.session_state:
        st.session_state["nav"] = st.session_state.pop("_nav_next")
    if st.session_state.get("nav") not in NAV:
        st.session_state["nav"] = "ov"
    return st.radio(x["nav"], NAV, key="nav", horizontal=True, label_visibility="collapsed",
                    format_func=lambda v: x["nav_" + v])


# ------------------------------------------------------------------ guide
def guide_step1(x: dict, ai_label: str | None, on_demo: Callable[[], None]) -> None:
    step_indicator(x, 1)
    st.markdown(f"<div class='cc-hero-h' role='heading' aria-level='2'>{x['g1_h']}</div>"
                f"<p class='cc-hero-sub'>{x['g1_sub']}</p>", unsafe_allow_html=True)
    inbox, erp = st.session_state.get("src_inbox"), st.session_state.get("src_erp")
    c1, c2, c3 = st.columns(3, gap="medium")

    def card(col, key, title, txt, on, status_extra, btn, cb):
        with col, st.container(border=True, key=f"g_card_{key}"):
            st.markdown(f"<div class='cc-gcard-h' role='heading' aria-level='3'>{html.escape(title)}</div>"
                        f"<div class='cc-ov-l'>{html.escape(txt)}</div>"
                        f"<div class='cc-st {'on' if on else 'off'}'><span aria-hidden='true'>{'●' if on else '○'}</span> "
                        f"{html.escape(status_extra)}</div>", unsafe_allow_html=True)
            if not on:
                st.button(btn, key=f"g_{key}_demo", on_click=cb, width="stretch")

    def _inbox():
        st.session_state["src_inbox"] = {"mode": "demo"}

    def _erp():
        st.session_state["src_erp"] = {"mode": "frank", "provider": "Libax"}

    def _skip_ai():
        st.session_state["ai_enabled"] = False
        st.session_state["ai_skipped"] = True
        st.session_state.pop("ai_w_on", None)

    card(c1, "inbox", x["g_inbox"], x["g_inbox_txt"], bool(inbox),
         (x["connected"] + (f" · {x['line_demo']}" if inbox and inbox["mode"] == "demo" else "")) if inbox
         else x["not_connected"], x["g_inbox_btn"], _inbox)
    card(c2, "erp", x["g_erp"], x["g_erp_txt"], bool(erp),
         f"{x['connected']} · {erp['provider']}" if erp else x["not_connected"], x["g_erp_btn"], _erp)
    ai_done = bool(ai_label) or st.session_state.get("ai_skipped")
    card(c3, "ai", x["g_ai"], x["g_ai_txt"], bool(ai_done),
         f"{x['connected']} · {ai_label}" if ai_label else (x["skipped"] if ai_done else x["not_connected"]),
         x["g_ai_btn"], _skip_ai)

    def _demo_conns():
        _inbox()
        _erp()
        if not ai_label:
            _skip_ai()
        st.session_state["guide_step"] = 2

    def _next():
        st.session_state["guide_step"] = 2

    def _own():
        st.session_state["show_conn"] = True

    ready = bool(inbox) and bool(erp)
    with st.container(horizontal=True, gap="small", key="g1_actions"):
        if ready:
            st.button(x["g_next"] + " →", key="g_next", type="primary", on_click=_next)
        else:
            st.button(x["g_demo_conns"], key="g_demo_conns", type="primary", on_click=_demo_conns)
        st.button(x["g_own"], key="g_own", on_click=_own)
        if st.button(x["g_skip"], key="btn_demo"):
            on_demo()
            st.rerun()


def guide_step2(x: dict, per: str, ai_label: str | None, on_run: Callable[[], None]) -> None:
    step_indicator(x, 2)
    inbox, erp = st.session_state.get("src_inbox") or {}, st.session_state.get("src_erp") or {}
    st.markdown(f"<div class='cc-hero-h' role='heading' aria-level='2'>{html.escape(x['g2_h'].format(per=per))}</div>",
                unsafe_allow_html=True)
    lines = [
        ("✉", x["g2_demo_inbox"] if inbox.get("mode") == "demo"
         else x["g2_imap"].format(who=f"{inbox.get('user', '')} @ {inbox.get('host', '')}")),
        ("▦", (x["g2_erp_sim"] if erp.get("mode") == "frank" else x["g2_erp_exp"]).format(erp=erp.get("provider", ""))),
        ("✦", x["g2_ai_on"].format(prov=ai_label) if ai_label else x["g2_ai_off"]),
    ]
    st.markdown("<ul class='cc-ev' data-testid='cc-fetch-plan'>" + "".join(
        f"<li><span aria-hidden='true'>{i}</span> {html.escape(s)}</li>" for i, s in lines) + "</ul>",
        unsafe_allow_html=True)

    def _back():
        st.session_state["guide_step"] = 1
    with st.container(horizontal=True, gap="small", key="g2_actions"):
        if st.button(x["g2_run"], key="btn_check", type="primary"):
            on_run()
            st.rerun()
        st.button(x["g2_back"], key="g_back", on_click=_back)
