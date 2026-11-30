"""Right Account — Streamlit front-end.

RUN_MODE=embedded (default when API_URL is not set): runs core in-process, no banner (Streamlit Community Cloud).
RUN_MODE=api (default when API_URL is set): calls the API; if it fails, falls back to in-process with a banner.
Run: streamlit run app/streamlit_app.py
"""
from __future__ import annotations

import html
import json
import re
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
import growth_ui  # noqa: E402
import home_ui  # noqa: E402
from contact_ui import contact_actions  # noqa: E402
from core import fmt  # noqa: E402
from core.messages import localise  # noqa: E402
from core.models import ReconciliationResult  # noqa: E402
from core.report import (ACTIONS_EN, ACTIONS_PT, CLAWBACK_ACTION, TYPE_LABELS_EN, TYPE_LABELS_PT,  # noqa: E402
                         discrepancies_csv, is_important_warning, type_label)

T = {
    "pt": {
        "src_h": "Fontes",
        "src_sub": "Os extratos e os recibos são obtidos automaticamente. O carregamento manual continua disponível abaixo.",
        "c_inbox": "Caixa de email", "c_erp": "Programa de gestão", "c_ai": "Leitor com IA (opcional)",
        "st_off": "Não ligado", "st_on": "Ligado", "st_sim": "Simulado para a demonstração",
        "sim_inbox": "Simulado para a demonstração: caixa de correio incluída na app (5 seguradoras + 3 emails a ignorar). A versão real lê a sua caixa por IMAP, só em leitura.",
        "sim_erp": "Simulado para a demonstração. Em produção usa a integração que o FRANK já tem com o {erp}; não assumimos nenhuma API direta.",
        "use_demo_inbox": "Usar a caixa de demonstração (simulada)",
        "imap_setup": "Ligar a sua caixa (IMAP, só leitura)",
        "preset": "Fornecedor de email", "imap_host": "Servidor IMAP", "imap_port": "Porta",
        "imap_user": "Endereço de email", "imap_pw": "Palavra-passe de aplicação", "imap_box": "Pasta",
        "connect": "Testar e ligar", "forget": "Esquecer", "disconnect": "Desligar",
        "creds_note": "Credenciais guardadas só nesta sessão do browser; nunca em disco nem nos registos.",
        "erp_provider": "Programa", "erp_mode": "Ligação",
        "erp_frank": "Ligação direta via FRANK (simulada)", "erp_export": "Ficheiro de exportação agendada",
        "erp_export_note": "Lê a exportação de recibos mais recente (CSV/Excel). O formato exato de cada programa está por confirmar; o leitor de recibos reconhece os nomes de colunas habituais.",
        "erp_upload": "Exportação de recibos", "erp_folder": "Ou pasta no servidor onde o programa grava a exportação",
        "erp_connect": "Ligar",
        "ai_switch": "Usar o leitor com IA para ficheiros que não conseguimos ler",
        "ai_provider": "Fornecedor", "ai_model": "Modelo", "ai_model_other": "Outro…", "ai_model_custom": "Nome do modelo", "ai_key": "Chave da API",
        "ai_base": "URL base (endpoint compatível com OpenAI)",
        "ai_model_note": "Modelo por defeito sugerido; confirme o nome atual no seu fornecedor.",
        "ai_test": "Testar ligação", "forget_key": "Esquecer a chave", "ai_setup": "Fornecedor e chave da API",
        "ai_unseen_note": "Momento IA: a Algarve Garantia envia o extrato como carta em texto corrido, sem tabela.",
        "ai_off_note": "Leitor com IA desligado: nada sai do servidor.",
        "ai_on_note": "Leitor com IA ligado: o texto dos ficheiros que os leitores normais não conseguem ler é enviado a {prov}. Nada mais sai do servidor.",
        "ai_env": "Chave configurada no servidor ({prov}).",
        "ai_unseen": "Experimentar um extrato num formato nunca visto",
        "period": "Período", "fetch": "Obter {per} automaticamente",
        "fetch_need": "Ligue uma caixa de email e o programa de gestão (ou use os simulados) para obter os ficheiros automaticamente.",
        "manual_h": "Ou carregue os ficheiros à mão",
        "prov_h": "De onde vieram os ficheiros", "prov_file": "Ficheiro", "prov_from": "Origem", "prov_how": "Como foi lido",
        "how_layout": "formato conhecido", "how_generic": "leitor genérico", "how_llm": "Lido por IA · confirme",
        "how_err": "não foi possível ler", "how_dup": "repetido, ignorado", "how_nc": "não conferido",
        "how_receipts": "leitor de recibos",
        "fetched_line": "Obtido automaticamente: {s}.",
        "ai_badge": "Lido por IA · confirme",
        "tagline": "Conferência de comissões para mediadores de seguros",
        "net_short": "líquido", "net_claim": "Líquido a reclamar", "net_owe": "Líquido a devolver",
        "invoice_line": "Fature o total do extrato ({inv}) como habitualmente. Reclame a diferença de {net} com o email abaixo.",
        "hero_h": "Descubra as comissões que as seguradoras lhe devem",
        "hero_sub": "Junte os extratos do mês e a exportação dos recibos cobrados: recebe o valor a reclamar, a evidência e o email pronto a enviar.",
        "hero_meta": "Sem configuração · extratos obtidos de uma caixa de email simulada · dados fictícios · 3 segundos",
        "step1": "Carregar ficheiros",
        "step1_again": "Carregar outros ficheiros",
        "statements": "Extratos de comissões das seguradoras",
        "statements_help": "PDF, Excel (XLSX) ou CSV · até 10 MB por ficheiro · pode juntar vários",
        "receipts": "Recibos cobrados (exportação do seu programa de gestão)",
        "receipts_help": "CSV ou Excel · até 10 MB",
        "rates": "Taxas de comissão acordadas (opcional)",
        "rates_help": "JSON · se não carregar, usamos a tabela de taxas configurada",
        "rates_help_en_short": "",
        "pick_insurer": "Seguradora",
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
        "before": "À mão", "after": "Com o Right Account",
        "review": "para rever", "lines_word": "linhas", "per_line": "linha",
        "fuzzy": "apólices escritas de outra forma, associadas automaticamente (não são erros)",
        "fz_stmt": "Apólice no extrato", "fz_rec": "Apólice nos recibos", "fz_score": "Semelhança do nome (%)",
        "warnings_imp": "Atenção antes de faturar",
        "warnings_other": "Outras notas",
        "filters_ins": "Seguradora", "filters_type": "Tipo", "filters_dir": "Mostrar",
        "all_f": "Todas", "all_m": "Todos",
        "dir_all": "Tudo", "dir_pos": "A seu favor", "dir_neg": "A favor da seg.",
        "table": "Divergências",
        "pick": "Ver detalhe e evidência da divergência",
        "rows_hint": "Clique numa linha (ou use Tab + Enter) para ver a evidência (ao lado, ou abaixo em ecrãs pequenos).",
        "selected_word": "(selecionada)",
        "under_1s": "menos de 1 s", "result_aria": "Resultado da conferência",
        "ba_aria": "Antes e depois", "estimate": "estimativa", "to_check": "a conferir", "issue_word": "divergência",
        "legend": "Coluna «A seu favor»: + = a seguradora deve-lhe · − = a seguradora pagou a mais. Ordenado pelo valor.",
        "table_aria": "Tabela de divergências; escolha uma abaixo para ver o detalhe",
        "preview_note": "",
        "copy_aria": "Copiar o email em português para",
        "hero_title": "Confira cada extrato de comissões contra os recibos que cobrou — em segundos.",
        "hero_demo": "▶ Ver a demonstração de outubro (5 seguradoras, 216 recibos)",
        "hero_own": "Ou carregue os seus ficheiros abaixo.",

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
        "llm_on": "⚠️ Leitor com IA ligado — o texto de ficheiros de formato desconhecido pode ser enviado ao fornecedor de IA escolhido.",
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
        "src_h": "Sources",
        "src_sub": "Statements and receipts are fetched for you. Manual upload is still available below.",
        "c_inbox": "Email inbox", "c_erp": "Management system", "c_ai": "AI reader (optional)",
        "st_off": "Not connected", "st_on": "Connected", "st_sim": "Simulated for the demo",
        "sim_inbox": "Simulated for the demo: a mailbox bundled with the app (5 insurers + 3 emails to ignore). The real version reads your own mailbox over IMAP, read-only.",
        "sim_erp": "Simulated for the demo. In production this uses FRANK's existing {erp} integration; no direct API is assumed.",
        "use_demo_inbox": "Use the demo inbox (simulated)",
        "imap_setup": "Connect your inbox (IMAP, read-only)",
        "preset": "Email provider", "imap_host": "IMAP server", "imap_port": "Port",
        "imap_user": "Email address", "imap_pw": "App password", "imap_box": "Folder",
        "connect": "Test and connect", "forget": "Forget", "disconnect": "Disconnect",
        "creds_note": "Credentials are kept only in this browser session; never on disk or in logs.",
        "erp_provider": "System", "erp_mode": "Connection",
        "erp_frank": "Direct connection via FRANK (simulated)", "erp_export": "Scheduled export file",
        "erp_export_note": "Reads the latest receipts export (CSV/Excel). The exact export format of each system is to be confirmed; the receipts reader maps the usual column names.",
        "erp_upload": "Receipts export", "erp_folder": "Or a server folder where the system saves its export",
        "erp_connect": "Connect",
        "ai_switch": "Use the AI reader for files we can't read",
        "ai_provider": "Provider", "ai_model": "Model", "ai_model_other": "Other…", "ai_model_custom": "Model name", "ai_key": "API key",
        "ai_base": "Base URL (OpenAI-compatible endpoint)",
        "ai_model_note": "Suggested default; check the current model name with your provider.",
        "ai_test": "Test connection", "forget_key": "Forget key", "ai_setup": "Provider and API key",
        "ai_unseen_note": "AI moment: Algarve Garantia sends its statement as a free-text letter, with no table.",
        "ai_off_note": "AI reader off: nothing leaves the server.",
        "ai_on_note": "AI reader on: the text of files our normal readers can't parse is sent to {prov}. Nothing else leaves the server.",
        "ai_env": "Key configured on the server ({prov}).",
        "ai_unseen": "Try a statement in an unseen layout",
        "period": "Period", "fetch": "Fetch {per} automatically",
        "fetch_need": "Connect an email inbox and the management system (or use the simulated ones) to fetch the files automatically.",
        "manual_h": "Or upload files by hand",
        "prov_h": "Where the files came from", "prov_file": "File", "prov_from": "From", "prov_how": "How it was read",
        "how_layout": "known layout", "how_generic": "generic reader", "how_llm": "Read by AI · check",
        "how_err": "could not read", "how_dup": "duplicate, skipped", "how_nc": "not checked",
        "how_receipts": "receipts reader",
        "fetched_line": "Fetched automatically: {s}.",
        "ai_badge": "Read by AI · check",
        "tagline": "Commission reconciliation for insurance brokers",
        "net_short": "net", "net_claim": "Net to claim", "net_owe": "Net to return",
        "invoice_line": "Invoice the statement total ({inv}) as usual. Claim the {net} difference with the email below.",
        "hero_h": "Find the commissions insurers owe you",
        "hero_sub": "Drop this month's statements and your receipts export; get the amount to claim, the evidence and the email to send.",
        "hero_meta": "No setup · statements fetched from a simulated inbox · fictional data · 3 seconds",
        "step1": "Upload files",
        "step1_again": "Upload other files",
        "statements": "Insurer commission statements",
        "statements_help": "PDF, Excel (XLSX) or CSV · up to 10 MB per file · several allowed",
        "receipts": "Collected receipts (export from your management system)",
        "receipts_help": "CSV or Excel · up to 10 MB",
        "rates": "Agreed commission rates (optional)",
        "rates_help": "JSON · if not provided, the configured rate table is used",
        "rates_help_en_short": "If not provided, the configured rate table is used.",
        "pick_insurer": "Insurer",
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
        "before": "By hand", "after": "With Right Account",
        "review": "to review", "lines_word": "lines", "per_line": "line",
        "fuzzy": "policies written differently, matched automatically (not errors)",
        "fz_stmt": "Policy on statement", "fz_rec": "Policy in receipts", "fz_score": "Name similarity (%)",
        "warnings_imp": "Check before invoicing",
        "warnings_other": "Other notes",
        "filters_ins": "Insurer", "filters_type": "Type", "filters_dir": "Show",
        "all_f": "All", "all_m": "All",
        "dir_all": "Everything", "dir_pos": "In your favour", "dir_neg": "Insurer's favour",
        "table": "Issues",
        "pick": "Show details and evidence for issue",
        "rows_hint": "Click a row (or Tab + Enter) to see its evidence (on the right, or below on small screens).",
        "selected_word": "(selected)",
        "under_1s": "under 1 s", "result_aria": "Reconciliation result",
        "ba_aria": "Before and after", "estimate": "estimate", "to_check": "to check", "issue_word": "issue",
        "legend": "“In your favour”: + = the insurer owes you · − = the insurer overpaid you. Sorted by amount.",
        "table_aria": "Issues table; choose one below to read its details",
        "preview_note": "The insurer receives the Portuguese version on the left.",
        "copy_aria": "Copy the Portuguese email for",
        "hero_title": "Check every insurer commission statement against the receipts you collected — in seconds.",
        "hero_demo": "▶  Run the October demo (5 insurers, 216 receipts)",
        "hero_own": "Or upload your own files below.",

        "email_preview": "English preview (for you, not sent)",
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
        "email": "Email to the insurer — Portuguese (PT-PT), editable",
        "copy": "Copy email", "copied": "Copied ✓",
        "open_mail": "Open in email app",
        "download_email": "Download (.txt)",
        "download_csv": "Download issues (Excel/CSV)",
        "files": "Files",
        "banner_local": "The API server did not respond — checked on this computer instead. Results are identical.",
        "privacy": "🔒 Files processed on this server and deleted after the check. Nothing is sent to third parties.",
        "llm_on": "⚠️ AI reader on — the text of files in unknown formats may be sent to the chosen AI provider.",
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


def _api_call(path: str, files=None, data=None) -> ReconciliationResult:
    import httpx

    timeout = httpx.Timeout(90.0, connect=2.0)
    r = httpx.post(f"{settings.api_url()}{path}", files=files, data=data, timeout=timeout)
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail", "")
        except Exception:
            detail = ""
        raise BackendError(detail if isinstance(detail, str) and detail else f"HTTP {r.status_code}")
    return ReconciliationResult.model_validate(r.json())


def _local_reconcile(statements, receipts, rates_bytes, ai=None) -> ReconciliationResult:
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
        return reconcile(statements, receipts, rt, allow_llm=ai is not None, llm_config=ai)
    except InputError as e:
        raise BackendError(str(e))


def run_backend(statements=None, receipts=None, rates=None, ai=None) -> tuple[ReconciliationResult, bool]:
    """Returns (result, fell_back). statements=None means the bundled demo files. ai: core.llm.LLMConfig or None
    (None = AI reader off: nothing leaves the server)."""
    if settings.run_mode() == "embedded":
        return _local_reconcile(statements, receipts, rates[1] if rates else None, ai), False
    import httpx

    try:
        if statements is None:
            return _api_call("/reconcile/demo"), False
        files = [("statements", (n, b)) for n, b in statements] + [("receipts", receipts)]
        if rates:
            files.append(("rates", rates))
        data = None
        if ai is not None:
            data = {"allow_llm": "true", "ai_provider": ai.provider, "ai_model": ai.model, "ai_key": ai.api_key,
                    "ai_base_url": ai.base_url}
        return _api_call("/reconcile", files, data), False
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout, httpx.RemoteProtocolError, OSError):
        return _local_reconcile(statements, receipts, rates[1] if rates else None, ai), True


# ------------------------------------------------------------------ styling
def inject_css(t: dict, lang: str) -> None:
    """Deliberate visual system: one brand blue, neutral inks with
    >= 7:1 contrast for text, 3.6:1 field/card borders (WCAG 1.4.11), tabular numerals, 8 px spacing grid,
    visible 3 px focus ring with white gap (WCAG 2.4.7), big projector-readable headline."""
    uploader_pt = ""
    if lang == "pt":  # Streamlit's uploader chrome is English-only; translate it in PT mode only (WCAG 2.5.3)
        uploader_pt = f"""
        [data-testid="stFileUploaderDropzoneInstructions"] span,
        [data-testid="stFileUploaderDropzoneInstructions"] small {{ display:none; }}
        [data-testid="stFileUploaderDropzoneInstructions"] > div::after {{ content:"{t['drop']}"; color:var(--ink); }}
        [data-testid="stFileUploaderDropzone"] button [data-testid="stMarkdownContainer"] p {{ display:none; }}
        [data-testid="stFileUploaderDropzone"] button [data-testid="stMarkdownContainer"]::after {{ content:"{t['browse']}"; font-size:1rem; }}
        """
    st.markdown(
        f"""
        <style>
        :root {{ --ink:#111827; --ink2:#374151; --ink3:#4B5563; --brand9:#1E1B4B; --brand7:#4338CA; --brand05:#EEF0FE;
                 --surface:#F5F6FD; --line:#6B7280; --hair:#DADDF5; --accent:#FBBF24; --against:#9A3412; }}
        html, body, [class*="st-"] {{ font-feature-settings:"tnum" 1, "lnum" 1; }}
        /* Streamlit's top bar (Fork / GitHub / menu on Community Cloud) is fixed and overlaps the page: hide it */
        header[data-testid="stHeader"], [data-testid="stToolbar"], [data-testid="stDecoration"] {{ display:none !important; }}
        /* section switcher (Overview | Commissions | Cross-sell | Retention): a radio group styled as tabs */
        .st-key-nav [role="radiogroup"] {{ gap:4px; border-bottom:2px solid #DCDFEA; }}
        .st-key-nav [role="radiogroup"] label {{ padding:10px 18px; margin:0 0 -2px 0; border-bottom:3px solid transparent; cursor:pointer; }}
        .st-key-nav [role="radiogroup"] label > div > div:first-child:not([data-testid]) {{ display:none; }}
        .st-key-nav [role="radiogroup"] label p {{ font-size:1.05rem; font-weight:600; color:#4A5168; }}
        .st-key-nav [role="radiogroup"] label[data-selected="true"] {{ border-bottom-color:#4F46E5; }}
        .st-key-nav [role="radiogroup"] label[data-selected="true"] p {{ color:#1E1B4B; font-weight:700; }}
        .st-key-nav [role="radiogroup"] label:has(input:focus-visible) {{ outline:3px solid #4F46E5; outline-offset:2px; border-radius:6px; }}
        .block-container, [data-testid="stMainBlockContainer"] {{ padding-top:1.25rem !important; padding-bottom:2rem; max-width:1200px; }}
        h1, h2, h3 {{ color:var(--ink); letter-spacing:-.01em; }}
        h2, h3 {{ font-size:1.45rem !important; font-weight:700 !important; margin-top:.2rem !important; padding-top:.4rem !important; }}
        .cc-top {{ display:flex; gap:.8rem; align-items:center; margin:0; }}
        .cc-logo {{ display:inline-flex; align-items:center; justify-content:center; width:2.7rem; height:2.7rem;
                    border-radius:12px; background:var(--brand9); color:#fff; font-weight:800; font-size:1rem; flex:none; }}
        div.cc-brand {{ font-size:1.75rem; font-weight:800; color:var(--brand9); margin:0; padding:0; line-height:1.1; }}
        .cc-tag {{ font-size:1rem; color:var(--ink2); }}
        .cc-hero {{ font-size:1.3rem; font-weight:600; color:var(--ink); margin:.6rem 0 .8rem 0; max-width:52rem; }}
        .cc-box {{ background:var(--surface); border:1px solid var(--line); border-left:6px solid var(--accent);
                   border-radius:14px; padding:1.1rem 1.4rem; box-shadow:0 1px 2px rgba(17,24,39,.06); }}
        .cc-kicker {{ font-size:.82rem; font-weight:700; letter-spacing:.06em; text-transform:uppercase; color:var(--ink2); }}
        .cc-amount {{ font-size:clamp(2.6rem,5.2vw,4rem); font-weight:800; line-height:1; color:var(--brand9);
                      font-variant-numeric:tabular-nums; letter-spacing:-.02em; margin:.35rem 0 .45rem 0;
                      overflow-wrap:normal; word-break:normal; }}
        .cc-amount.neg {{ color:var(--against); }}
        .cc-break {{ font-size:1.08rem; color:var(--ink); }}
        .cc-meta {{ font-size:1rem; color:var(--ink2); margin-top:.3rem; }}
        .cc-sr, .sr-only {{ position:absolute !important; width:1px; height:1px; overflow:hidden; clip:rect(0 0 0 0);
                            white-space:nowrap; }}
        .cc-ba {{ border:1px solid var(--line); border-radius:14px; padding:1.1rem 1.3rem; background:#fff;
                  display:grid; grid-template-columns:1fr 1fr; gap:.6rem 1.2rem; box-shadow:0 1px 2px rgba(17,24,39,.06); }}
        .cc-ba .lbl {{ font-size:.8rem; font-weight:700; letter-spacing:.06em; text-transform:uppercase; color:var(--ink2); }}
        .cc-ba .num {{ font-size:2.35rem; font-weight:800; line-height:1.05; font-variant-numeric:tabular-nums; margin:.2rem 0; }}
        .cc-ba .before .num {{ color:var(--ink2); }} .cc-ba .after .num {{ color:var(--brand9); }}
        .cc-ba .sub {{ font-size:.95rem; color:var(--ink); }}
        .cc-ba .foot {{ grid-column:1/-1; font-size:.88rem; color:var(--ink3); border-top:1px solid var(--hair); padding-top:.45rem; }}
        .cc-note {{ font-size:.95rem; color:var(--ink3); margin:.15rem 0 .45rem 0; }}
        .cc-label {{ font-size:.9rem; color:var(--ink); margin-bottom:.35rem; }}
        .cc-preview {{ border:1px dashed var(--line); border-radius:10px; padding:.8rem 1rem; background:#FCFCFB;
                       color:var(--ink); font-size:.95rem; line-height:1.5; max-height:390px; overflow:auto; }}
        .cc-footer {{ display:block; font-size:.9rem; color:var(--ink3); border-top:1px solid var(--hair);
                      padding-top:.8rem; margin-top:2rem; }}
        .cc-table-wrap {{ overflow-x:auto; border:1px solid var(--line); border-radius:12px; margin:.3rem 0 .9rem 0; }}
        table.cc-table {{ width:100%; border-collapse:collapse; font-size:1rem; color:var(--ink); }}
        .cc-table th {{ background:var(--surface); text-align:left; font-weight:700; padding:.6rem .75rem;
                        border-bottom:1px solid var(--line); white-space:nowrap; }}
        .cc-table td {{ padding:.5rem .75rem; border-bottom:1px solid var(--hair); vertical-align:top; }}
        .cc-table tbody tr:nth-child(even) td {{ background:#FAFAFF; }}
        .cc-table .num {{ text-align:right; font-variant-numeric:tabular-nums; white-space:nowrap; }}
        .cc-table .mono {{ font-variant-numeric:tabular-nums; white-space:nowrap; }}
        .cc-table .pos {{ color:var(--brand9); }} .cc-table .neg {{ color:var(--against); }}
        .cc-table .sev {{ white-space:nowrap; }}
        div[data-testid="stMetricValue"] {{ font-size:1.5rem; font-variant-numeric:tabular-nums; color:var(--ink); }}
        div[data-testid="stMetricLabel"] p {{ color:var(--ink2); }}
        [data-testid="stTextArea"] textarea {{ font-size:1rem !important; line-height:1.5 !important; }}
        [data-baseweb="select"] > div, [data-baseweb="textarea"], [data-baseweb="input"] {{
            border:1px solid var(--line) !important; background:#FFFFFF !important; }}
        [data-testid="stFileUploaderDropzone"] {{ border:1px dashed var(--line) !important; background:var(--surface) !important; }}
        .stButton button[kind="secondary"], .stDownloadButton button, .stLinkButton a {{ border:1px solid var(--line) !important; }}
        .stButton button, .stDownloadButton button, .stLinkButton a {{ border-radius:10px; font-weight:600; min-height:2.6rem; }}
        [data-testid="stVerticalBlockBorderWrapper"] {{ border-color:var(--line) !important; }}
        [data-testid="stTab"][aria-selected="true"] p {{ font-weight:700; }}
        *:focus-visible {{ outline:3px solid var(--brand9) !important; outline-offset:2px !important;
                           box-shadow:0 0 0 2px #fff !important; }}
        [data-baseweb="select"] > div:focus-within, [data-baseweb="textarea"]:focus-within {{
            outline:3px solid var(--brand9); outline-offset:2px; }}
        /* hero (landing) */
        .st-key-hero {{ background:var(--surface); border:1px solid var(--line); border-left:6px solid var(--accent);
                        border-radius:16px; padding:1.4rem 1.6rem 1rem 1.6rem; margin:.4rem 0 1rem 0; }}
        div.cc-hero-h {{ font-size:2rem !important; font-weight:800 !important; color:var(--brand9) !important;
                        margin:0 0 .3rem 0 !important; padding:0 !important; }}
        .cc-hero-sub {{ font-size:1.15rem; color:var(--ink); max-width:48rem; margin:0 0 .9rem 0; }}
        .cc-hero-meta {{ font-size:.95rem; color:var(--ink3); margin:.5rem 0 0 0; }}
        .st-key-hero .stButton button {{ min-height:3.2rem; font-size:1.12rem; padding:0 1.6rem; }}
        /* detail card beside the grid */
        .st-key-detail_card, .st-key-xs_detail, .st-key-ch_detail {{ position:sticky; top:.8rem; }}
        .cc-dhead {{ font-size:1.1rem; font-weight:700; color:var(--ink); margin-top:.2rem; }}
        .cc-damt {{ font-size:1.9rem; font-weight:800; font-variant-numeric:tabular-nums; color:var(--ink); }}
        .cc-damt.pos {{ color:var(--brand9); }} .cc-damt.neg {{ color:var(--against); }}
        .cc-dsev {{ font-size:1rem; font-weight:600; color:var(--ink2); margin-left:.5rem; }}
        /* insurer metric card */
        .cc-ins {{ display:grid; grid-template-columns:repeat(4, 1fr); gap:.4rem 1.2rem; border:1px solid var(--line);
                   border-radius:14px; padding:1rem 1.3rem; background:#fff; margin:.3rem 0 .4rem 0; }}
        .cc-ins .lbl {{ font-size:.8rem; font-weight:700; letter-spacing:.06em; text-transform:uppercase; color:var(--ink2); }}
        .cc-ins .num {{ font-size:1.6rem; font-weight:800; font-variant-numeric:tabular-nums; color:var(--ink); }}
        .cc-ins .num.pos {{ color:var(--brand9); }} .cc-ins .num.neg {{ color:var(--against); }}
        .cc-ins .explain {{ grid-column:1/-1; font-size:1rem; color:var(--ink); border-top:1px solid var(--hair); padding-top:.5rem; }}
        /* email action row: same height, left aligned */
        .cc-copy {{ font:400 1rem "Source Sans", "Source Sans Pro", "Source Sans 3", sans-serif; height:2.6rem; min-height:2.6rem; padding:0 .75rem;
                    border-radius:10px; border:1px solid var(--brand7); background:var(--brand7); color:#fff; cursor:pointer; }}
        .cc-copy:hover {{ background:var(--brand9); }}
        .st-key-email_actions .stButton button, .st-key-email_actions .stDownloadButton button,
        .st-key-email_actions .stLinkButton a {{ min-height:2.6rem; }}
        /* issues table: header + one button per row, laid out as a grid of cells (code spans in the label) */
        .cc-thead, [class*="st-key-irow_"] button p {{ display:grid; grid-template-columns:2.2rem minmax(0,1.25fr) minmax(0,1.25fr) 6.6rem 5.6rem;
                        column-gap:.6rem; align-items:center; width:100%; text-align:left; margin:0; }}
        .cc-thead {{ font-weight:700; color:var(--ink); background:var(--surface); border:1px solid var(--line);
                     border-radius:12px 12px 0 0; padding:.55rem .8rem; font-size:.95rem; }}
        .cc-thead .r {{ text-align:right; }}
        :is(.st-key-issue_rows, .st-key-xs_rows, .st-key-ch_rows) {{ border:1px solid var(--line); border-top:0; border-radius:0 0 12px 12px; overflow:hidden; gap:0 !important; }}
        :is(.st-key-issue_rows, .st-key-xs_rows, .st-key-ch_rows) > div {{ margin:0 !important; }}
        [class*="st-key-irow_"] {{ gap:0 !important; }}
        :is(.st-key-issue_rows, .st-key-xs_rows, .st-key-ch_rows) [class*="st-key-irow_"] .stButton button {{ width:100%; border:0 !important; border-bottom:1px solid var(--hair) !important;
              border-radius:0 !important; background:#fff !important; color:var(--ink) !important; padding:.5rem .8rem !important;
              min-height:2.7rem; justify-content:flex-start !important; box-shadow:none !important; }}
        :is(.st-key-issue_rows, .st-key-xs_rows, .st-key-ch_rows) [class*="st-key-irow_"] .stButton button:hover {{ background:var(--brand05) !important; }}
        [class*="st-key-irow_"] button code {{ background:none !important; color:inherit !important; padding:0 !important;
              font-family:inherit !important; font-size:.98rem !important; white-space:nowrap; overflow:hidden;
              text-overflow:ellipsis; border:0 !important; }}
        [class*="st-key-irow_"] button code:nth-of-type(1) {{ color:var(--ink3) !important; font-variant-numeric:tabular-nums; }}
        [class*="st-key-irow_"] button code:nth-of-type(4) {{ text-align:right; font-weight:800 !important; font-size:1.1rem !important;
              font-variant-numeric:tabular-nums; }}
        [class*="st-key-irow_pos"] button code:nth-of-type(4) {{ color:var(--brand9) !important; }}
        [class*="st-key-irow_neg"] button code:nth-of-type(4) {{ color:var(--against) !important; }}
        :is(.st-key-issue_rows, .st-key-xs_rows, .st-key-ch_rows) [class*="st-key-irow_"] .stButton button:has(code:nth-of-type(6)) {{ background:var(--brand05) !important;
              box-shadow:inset 5px 0 0 var(--brand7) !important; color:var(--ink) !important; }}
        [class*="st-key-irow_"] button:has(code:nth-of-type(6)) code:nth-of-type(1) {{ color:var(--brand9) !important; font-weight:800 !important; }}
        [class*="st-key-irow_"] button > div, [class*="st-key-irow_"] button > div > span,
        [class*="st-key-irow_"] button [data-testid="stMarkdownContainer"] {{ width:100% !important; display:block !important; }}
        [class*="st-key-irow_"] button p {{ justify-items:start; }}
        [class*="st-key-irow_"] button code:nth-of-type(4) {{ justify-self:end; }}
        [class*="st-key-irow_"] button code:nth-of-type(6) {{ position:absolute !important; width:1px; height:1px; overflow:hidden;
              clip:rect(0 0 0 0); white-space:nowrap; }}
        [class*="st-key-irow_"] button code {{ max-width:100%; }}
        @media (max-width: 640px) {{
          .cc-thead, [class*="st-key-irow_"] button p {{ grid-template-columns:2.2rem 1fr 6.2rem !important; }}
          .cc-thead span:nth-child(3), .cc-thead span:nth-child(5),
          [class*="st-key-irow_"] button code:nth-of-type(3), [class*="st-key-irow_"] button code:nth-of-type(5) {{ display:none !important; }}
        }}
        [class*="st-key-irow_"] button:focus-visible {{ outline:3px solid var(--brand9) !important; outline-offset:-3px !important; }}
        .cc-evh {{ font-weight:700; margin-top:.2rem; }}
        ul.cc-ev {{ margin:.2rem 0 0 1.1rem; padding:0; }}
        ul.cc-ev li {{ margin:.15rem 0; color:var(--ink); }}
        .cc-file {{ overflow-wrap:anywhere; }}
        /* sources cards */
        .cc-card-h {{ font-size:1.12rem; font-weight:700; color:var(--ink); margin:0 0 .2rem 0; }}
        .cc-st {{ font-size:.95rem; font-weight:600; color:var(--ink2); margin:.1rem 0 .35rem 0; }}
        .cc-st.on {{ color:var(--brand9); }} .cc-st.err {{ color:var(--against); }}
        .cc-st.sim {{ color:#7C2D12; }}
        .cc-tag-sim, .cc-tag-ai {{ display:inline-block; font-size:.8rem; font-weight:700; border-radius:999px;
              padding:.05rem .5rem; margin-left:.3rem; border:1px solid currentColor; white-space:nowrap; }}
        .cc-tag-sim {{ color:#7C2D12; background:#FFF7ED; }}
        .cc-tag-ai {{ color:#5B21B6; background:#F5F3FF; }}
        {uploader_pt}
        </style>
        """,
        unsafe_allow_html=True,
    )


def note(text: str) -> None:
    st.markdown(f"<div class='cc-note'>{text}</div>", unsafe_allow_html=True)


def copy_button(text: str, label: str, done: str, aria: str = "", uid: str = "cc") -> None:
    """Copy-to-clipboard button rendered in the page DOM (st.html + JS), not an iframe: same height/style as the
    other buttons and no extra focus stops."""
    safe = json.dumps(text).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    bid = "cc-copy-" + "".join(ch for ch in uid if ch.isalnum())[:40]
    st.html(
        f"""<button id="{bid}" class="cc-copy" type="button" aria-label="{html.escape(aria or label)}" style="font-family:'Source Sans','Source Sans 3','Source Sans Pro',sans-serif;font-size:1rem;font-weight:400;line-height:1;height:2.6rem;padding:0 .75rem">{html.escape(label)}</button>
        <script>
        (function() {{
          const b = document.getElementById({json.dumps(bid)}); if (!b) return;
          const t = {safe};
          b.onclick = async () => {{
            try {{ await navigator.clipboard.writeText(t); }}
            catch (e) {{ const a = document.createElement('textarea'); a.value = t; document.body.appendChild(a);
                         a.select(); document.execCommand('copy'); a.remove(); }}
            b.innerText = {json.dumps(done)};
          }};
        }})();
        </script>""",
        width="content", unsafe_allow_javascript=True,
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
    per = fmt.period_label(res.period, lang)
    manual_h = n_lines * settings.MANUAL_MIN_PER_LINE / 60
    review_min = max(1, round(n_issues * settings.REVIEW_MIN_PER_ISSUE))
    mpl = fmt.number(settings.MANUAL_MIN_PER_LINE, 1, lang)
    mpi = fmt.number(settings.REVIEW_MIN_PER_ISSUE, 2, lang).rstrip("0").rstrip(",.")
    run_s = t["under_1s"] if elapsed_s < 1 else fmt.seconds(elapsed_s, lang)
    c_head, c_ba = st.columns([1.15, 1])
    with c_head:
        st.markdown(
            f"""<section class="cc-box" role="status" aria-live="polite" aria-label="{html.escape(t['result_aria'])}">
            <div class="cc-kicker">{head_txt} · {per}</div>
            <div class="cc-amount {head_cls}" data-testid="cc-headline">{E(abs(net))}</div>
            <div class="cc-sr">{E(abs(net))} {head_txt}</div>
            <div class="cc-break"><b>{E(owed, signed=True)}</b> {t['owed']}</div>
            <div class="cc-break"><b>{E(-over) if over else E(over)}</b> {t['overpaid']}</div>
            <div class="cc-meta">{fmt.plural(n_issues, t['issues_s'], t['issues_p'])} ·
            {fmt.plural(n_lines, t['lines_s'], t['lines_p'])} ·
            {fmt.plural(len(res.insurers), t['ins_s'], t['ins_p'])}</div></section>""",
            unsafe_allow_html=True,
        )
    with c_ba:
        st.markdown(
            f"""<section class="cc-ba" data-testid="cc-before-after" aria-label="{html.escape(t['ba_aria'])}">
            <div class="before"><div class="lbl">{t['before']} ({t['estimate']}*)</div>
              <div class="num">~{fmt.hours(manual_h, lang)}</div>
              <div class="sub">{n_lines} {t['lines_word']} × {mpl} min</div></div>
            <div class="after"><div class="lbl">{t['after']}</div>
              <div class="num">~{review_min + 1} min</div>
              <div class="sub">{run_s} {t['to_check']} + ~{review_min} min {t['review']}
              {fmt.plural(n_issues, t['issues_s'], t['issues_p'])}</div></div>
            <div class="foot">* {mpl} min/{t['per_line']} · {mpi} min/{t['issue_word']}: {t['est']}</div>
            </section>""",
            unsafe_allow_html=True,
        )
    note(t["privacy"] if not res.llm_enabled else t["llm_on"])
    render_provenance(res, t)
    ai_files = {f for f, m in res.extraction_methods.items() if m == "llm"}
    ai_ins = {s.insurer for s in res.insurers if ai_files & set(s.statement_files)}

    imp = [localise(w, lang) for w in res.warnings if is_important_warning(w)]
    other = [localise(w, lang) for w in res.warnings if not is_important_warning(w)]
    if imp:
        st.warning("**" + t["warnings_imp"] + "**\n\n" + "\n".join(f"- {w}" for w in imp))
    if other:
        with st.expander(f"{t['warnings_other']} ({len(other)})"):
            for w in other:
                st.markdown(f"- {w}")

    # ---------------- discrepancies
    st.header(t["table"], anchor=False)
    if not res.discrepancies:
        st.success("✅ " + t["no_issues"])
    else:
        insurers = sorted({d.insurer for d in res.discrepancies})
        types = sorted({d.type for d in res.discrepancies}, key=lambda x: labels[x])
        hx = home_ui.HX[lang]
        home_ui.todo_progress(hx, "c", [d.id for d in res.discrepancies])
        f1, f2, f3, f4 = st.columns([1, 1, 1.4, 0.9])
        sel_ins = f1.selectbox(t["filters_ins"], [None] + insurers, format_func=lambda x: t["all_f"] if x is None else x,
                               key=f"f_ins_{lang}")
        sel_type = f2.selectbox(t["filters_type"], [None] + types,
                                format_func=lambda x: t["all_m"] if x is None else labels[x], key=f"f_type_{lang}")
        sel_dir = f3.radio(t["filters_dir"], ["all", "pos", "neg"], horizontal=True, key=f"f_dir_{lang}",
                           format_func=lambda x: t[f"dir_{x}"], help=t["legend"])
        sel_todo = home_ui.todo_filter(hx, f4, f"f_todo_{lang}")
        rows = [d for d in res.discrepancies
                if (sel_ins is None or d.insurer == sel_ins) and (sel_type is None or d.type == sel_type)
                and (sel_dir == "all" or (sel_dir == "pos" and d.delta > 0) or (sel_dir == "neg" and d.delta < 0))
                and home_ui.todo_match("c", d.id, sel_todo)]
        rows.sort(key=lambda d: (-abs(d.delta), d.insurer, d.policy_number))
        if not rows:
            st.warning(t["no_match_filter"])
        else:
            render_issues(rows, t, lang, labels, actions, E, f"{lang}_{sel_ins}_{sel_type}_{sel_dir}_{sel_todo}", ai_ins)
        st.download_button(t["download_csv"], discrepancies_csv(res.discrepancies).encode("utf-8-sig"),
                           file_name=f"right_account_{res.period}.csv", mime="text/csv", key="dl_csv")
    if res.fuzzy_matches:
        with st.expander(f"≈ {len(res.fuzzy_matches)} {t['fuzzy']}"):
            st.dataframe(pd.DataFrame([{t["col_ins"]: f.insurer, t["fz_stmt"]: f.line_policy, t["fz_rec"]: f.receipt_policy,
                                        t["col_rec"]: f.receipt_number, t["fz_score"]: f.name_score}
                                       for f in res.fuzzy_matches]), hide_index=True, width="stretch")

    # ---------------- per insurer
    if res.insurers:
        st.header(t["per_insurer"], anchor=False)
        names = [s.insurer for s in res.insurers]
        nets = {s.insurer: s.net_claim for s in res.insurers}
        chosen = st.selectbox(t["pick_insurer"], names, key="ins_sel",
                              format_func=lambda n: f"{n} · {t['net_short']} {E(nets[n], signed=True)}")
        for s in [x for x in res.insurers if x.insurer == chosen]:
            net_lbl = t["net_claim"] if s.net_claim >= 0 else t["net_owe"]
            st.markdown(
                f"""<section class="cc-ins" aria-label="{html.escape(s.insurer)}">
                <div><div class="lbl">{t['receive']}</div><div class="num pos">{E(s.owed_to_broker)}</div></div>
                <div><div class="lbl">{t['paid_more']}</div><div class="num neg">{E(s.overpaid_by_insurer)}</div></div>
                <div><div class="lbl">{net_lbl}</div><div class="num">{E(abs(s.net_claim))}</div></div>
                <div><div class="lbl">{t['invoice']}</div><div class="num">{E(s.invoice_amount)}</div></div>
                <div class="explain">{t['invoice_line'].format(inv=E(s.invoice_amount), net=E(abs(s.net_claim)))}</div>
                </section>""", unsafe_allow_html=True)
            ai_tag = f" <span class='cc-tag-ai'>{html.escape(t['ai_badge'])}</span>" if s.insurer in ai_ins else ""
            note(f"{t['files']}: {html.escape(', '.join(s.statement_files))}{ai_tag} · "
                 f"{fmt.plural(s.line_count, t['lines_s'], t['lines_p'])}")
            key = f"email_{res.run_id}_{s.insurer}"
            if key not in st.session_state:
                st.session_state[key] = s.email_draft_pt
            if lang == "pt":
                text = st.text_area(t["email"], height=360, key=key)
            else:
                ce, cp = st.columns([3, 2])
                with ce:
                    text = st.text_area(t["email"], height=380, key=key)
                with cp:
                    st.markdown(f"<div class='cc-label'>{t['email_preview']}</div>", unsafe_allow_html=True)
                    prev = html.escape(s.email_draft_en).replace("\n", "<br/>")
                    st.markdown(f"<div class='cc-preview' tabindex='0' role='region' aria-label='{t['email_preview']}'>"
                                f"{prev}</div>", unsafe_allow_html=True)
                    note(t["preview_note"])
            subject, _, body = text.partition("\n\n")
            subject = subject.replace("Assunto: ", "").replace("Subject: ", "")
            with st.container(horizontal=True, gap="small", key="email_actions", vertical_alignment="center"):
                copy_button(text, t["copy"], t["copied"], f"{t['copy_aria']} {s.insurer}", uid=key)
                # email / WhatsApp / Teams / call invite: each only opens the broker's own tool, pre-filled
                contact_actions(text, st.session_state.get("lang", "EN"), key, who=s.insurer)
                st.download_button(t["download_email"], text.encode("utf-8"),
                                   file_name=f"email_{s.insurer.split()[0].lower()}_{s.period}.txt",
                                   mime="text/plain", key=f"dl_{key}")


def _cell(text: str) -> str:
    """One table cell inside a row-button label (markdown code span, styled as a cell by CSS)."""
    return "`" + str(text).replace("`", "'") + "`"


def render_issues(rows, t: dict, lang: str, labels: dict, actions: dict, E, fkey: str, ai_ins=frozenset()) -> None:
    """Issues table (left) + evidence card (right, sticky).

    Single source of truth: st.session_state['sel_id']. Each table row is ONE button (whole row clickable, keyboard
    operable, accessible name = the row's text); the dropdown is bound to the same state through callbacks, so the
    highlighted row, the dropdown and the card can never disagree. Keys include the filter state."""
    ids = [d.id for d in rows]
    by_id = {d.id: d for d in rows}
    pick_key = f"pick_{fkey}"
    if st.session_state.get("sel_id") not in by_id:
        st.session_state["sel_id"] = ids[0]
    if st.session_state.get(pick_key) not in by_id:
        st.session_state[pick_key] = st.session_state["sel_id"]

    def select(i: str) -> None:
        st.session_state["sel_id"] = i
        st.session_state[pick_key] = i

    def picked() -> None:
        st.session_state["sel_id"] = st.session_state[pick_key]

    cur = st.session_state["sel_id"]
    left, right = st.columns([1.6, 1], gap="medium")
    with left:
        st.markdown(
            f"<div class='cc-thead' aria-hidden='true'><span>#</span><span>{html.escape(t['col_ins'])}</span>"
            f"<span>{html.escape(t['col_type'])}</span><span class='r'>{html.escape(t['col_delta'])}</span>"
            f"<span>{html.escape(home_ui.HX[lang]['status'])}</span></div>", unsafe_allow_html=True)
        with st.container(key="issue_rows", gap=None):
            for n, d in enumerate(rows, 1):
                sign = "pos" if d.delta > 0 else ("neg" if d.delta < 0 else "zero")
                marker = f"▶ {n}" if d.id == cur else str(n)
                ins_txt = f"{d.insurer} · AI" if d.insurer in ai_ins else d.insurer
                cells = [_cell(marker), _cell(ins_txt), _cell(type_label(d, lang)),
                         _cell(fmt.eur(d.delta, lang, signed=True)),
                         _cell(home_ui.todo_word(home_ui.HX[lang], home_ui.todo_get("c", d.id)))]
                if d.id == cur:
                    cells.append(_cell(t["selected_word"]))  # visually hidden by CSS, read by screen readers
                label = " ".join(cells)
                # stable key (no selection in it): the focused row is not remounted on Enter
                with st.container(key=f"irow_{sign}_{n}"):
                    st.button(label, key=f"row_{fkey}_{d.id}", on_click=select, args=(d.id,), width="stretch",
                              type="secondary",  # same component for every row: focus survives the rerun
                              help=None)
    with right:
        with st.container(border=True, key="detail_card"):
            st.selectbox(
                t["pick"], ids, key=pick_key, on_change=picked,
                format_func=lambda i: f"{ids.index(i) + 1} · {E(by_id[i].delta, signed=True)} · {by_id[i].insurer}")
            d = by_id[st.session_state["sel_id"]]
            sign_cls = "pos" if d.delta > 0 else ("neg" if d.delta < 0 else "")
            st.markdown(
                f"<div class='cc-dhead' data-testid='cc-detail-title' aria-live='polite' aria-atomic='true'>{ids.index(d.id) + 1}. "
                f"{html.escape(type_label(d, lang))} · {html.escape(d.insurer)}</div>"
                f"<div class='cc-damt {sign_cls}'>{E(d.delta, signed=True)} "
                f"<span class='cc-dsev'>{html.escape(t['dir_pos'] if d.delta > 0 else t['dir_neg'] if d.delta < 0 else '')}"
                f" · {html.escape(t['sev'][d.severity])}</span></div>", unsafe_allow_html=True)
            home_ui.todo_widget(home_ui.HX[lang], "c", d.id)
            if d.insurer in ai_ins:
                st.markdown(f"<span class='cc-tag-ai'>✦ {html.escape(t['ai_badge'])}</span>", unsafe_allow_html=True)
            st.markdown(f"**{t['col_pol']}:** {d.policy_number} · **{t['col_rec']}:** {d.receipt_number or '—'}  \n"
                        f"**{t['col_client']}:** {d.client_name or '—'}  \n"
                        f"**{t['col_exp']}:** {E(d.expected) if d.expected is not None else '—'} · "
                        f"**{t['col_act']}:** {E(d.actual) if d.actual is not None else '—'}")
            todo = (CLAWBACK_ACTION[lang] if d.is_clawback and d.delta > 0 else actions[d.type])
            st.markdown(f"**{t['todo']}:** " + todo)
            with st.expander(t["evidence"], expanded=False):
                st.markdown(f"**{t['what']}:** " + (d.explanation_pt if lang == "pt" else d.explanation_en))
                items = "".join(f"<li>{evidence_html(e, lang)}</li>" for e in d.evidence)
                st.markdown(f"<ul class='cc-ev'>{items}</ul>", unsafe_allow_html=True)


def evidence_html(e: str, lang: str) -> str:
    """Evidence as plain text: label, then the file name in bold (wraps anywhere), then the location."""
    txt = evidence_text(e, lang)
    label, sep, rest = txt.partition(": ")
    if not sep:
        return html.escape(txt)
    m = re.match(r"^(\S+\.(?:csv|xlsx|xlsm|pdf))(.*)$", rest, re.I)
    if m:
        return (f"{html.escape(label)}: <b class='cc-file'>{html.escape(m.group(1))}</b>"
                f"{(' — ' + html.escape(m.group(2).strip())) if m.group(2).strip() else ''}")
    return f"{html.escape(label)}: {html.escape(rest)}"


EVIDENCE_EN = [("1.ª ocorrência", "1st occurrence"), ("Duplicado", "Duplicate"), ("Extrato", "Statement"),
               ("Recibos", "Receipts"), ("Recibo", "Receipt"), ("sem linha correspondente", "no matching line"),
               ("sem correspondência", "no match"), ("Correspondência por", "Matched by"),
               ("n.º de recibo", "receipt no."), ("apólice + prémio", "policy + premium"),
               ("aproximação (apólice normalizada + nome)", "approximate (normalised policy + name)"),
               ("Taxa acordada", "Agreed rate"), ("Taxa no extrato", "Statement rate"), ("Ramo diferente", "Different line"),
               ("pág.", "p."), ("linha", "row"), ("folha", "sheet")]


def evidence_text(e: str, lang: str) -> str:
    """Translate the evidence LABELS only; file names and sheet names (inside quotes) are kept verbatim."""
    if lang == "pt":
        return e
    label, sep, rest = e.partition(": ")
    labels = dict(EVIDENCE_EN)
    label = labels.get(label, label)
    if not sep:
        return labels.get(e, e)
    whole = {"sem linha correspondente": "no matching line", "sem correspondência": "no match",
             "n.º de recibo": "receipt no.", "apólice + prémio": "policy + premium",
             "aproximação (apólice normalizada + nome)": "approximate (normalised policy + name)"}
    if rest in whole:
        return f"{label}: {whole[rest]}"
    parts = re.split(r"('[^']*')", rest)  # keep quoted sheet names untouched
    for i, part in enumerate(parts):
        if not part.startswith("'"):
            part = re.sub(r"\bpág\.", "p.", part)
            part = re.sub(r"\blinha\b", "row", part)
            part = re.sub(r"\bfolha\b", "sheet", part)
            parts[i] = part
    rest = "".join(parts)
    if label in ("Agreed rate", "Statement rate"):
        rest = rest.replace(",", ".")
    return f"{label}: {rest}"


def issues_table(rows, t: dict, labels: dict, lang: str, sr_only: bool = False) -> str:
    """Real <table> (screen-reader friendly, tabular numbers, sign + words, never colour alone). Columns kept to
    what fits at 1280 px; receipt/due/paid are in the detail panel. All file-derived text is HTML-escaped."""
    esc = html.escape
    cols = [("#", "num"), (t["col_ins"], ""), (t["col_type"], ""), (t["col_delta"], "num"), (t["col_pol"], ""),
            (t["col_client"], ""), (t["col_sev"], "")]
    head = "".join(f"<th scope='col' class='{c}'>{esc(h)}</th>" for h, c in cols)
    body = []
    for i, d in enumerate(rows, 1):
        cls = "pos" if d.delta > 0 else ("neg" if d.delta < 0 else "zero")
        body.append(
            f"<tr><td class='num'>{i}</td><td>{esc(d.insurer)}</td><td>{esc(type_label(d, lang))}</td>"
            f"<td class='num {cls}'><b>{fmt.eur(d.delta, lang, signed=True)}</b></td>"
            f"<td class='mono'>{esc(d.policy_number)}</td><td class='client'>{esc(d.client_name)}</td>"
            f"<td class='sev {d.severity}'>{esc(t['sev'][d.severity])}</td></tr>")
    if sr_only:
        return (f"<div class='cc-sr'><table><caption>{esc(t['table_aria'])}</caption>"
                f"<thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table></div>")
    return (f"<div class='cc-table-wrap' tabindex='0' role='region' aria-label='{esc(t['table_aria'])}'>"
            f"<table class='cc-table'><caption class='cc-sr'>{esc(t['table_aria'])}</caption>"
            f"<thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table></div>")


# ------------------------------------------------------------------ main
def do_run(t: dict, demo: bool, stm_files=None, rec_file=None, rates_file=None) -> None:
    """Manual upload (fallback, always available). demo=True goes through automatic retrieval (simulated inbox +
    simulated Libax connection), so the demo itself shows the files being fetched."""
    if demo:
        do_fetch(t, "2026-10", demo=True)
        return
    stm = [(f.name, f.getvalue()) for f in stm_files]
    rec = (rec_file.name, rec_file.getvalue())
    rates = (rates_file.name, rates_file.getvalue()) if rates_file else None
    _run_and_store(t, stm, rec, rates, ai_config())


def upload_section(t: dict, with_demo: bool = True) -> None:
    c1, c2 = st.columns([3, 2])
    with c1:
        stm_files = st.file_uploader(t["statements"], type=["pdf", "xlsx", "csv"], accept_multiple_files=True,
                                     key="up_stm")
        if t is T["pt"]:
            note(t["statements_help"])
    with c2:
        rec_file = st.file_uploader(t["receipts"], type=["csv", "xlsx"], key="up_rec")
        if t is T["pt"]:
            note(t["receipts_help"])
        rates_file = st.file_uploader(t["rates"], type=["json"], key="up_rates")
        note(t["rates_help"] if t is T["pt"] else t["rates_help_en_short"])
    b1, b2, _ = st.columns([1, 1, 2])
    ready = bool(stm_files) and rec_file is not None
    run_clicked = b1.button(t["run"], type="primary" if ready else "secondary", key="btn_run", width="stretch")
    demo_clicked = b2.button("▶ " + t["demo"], key="btn_demo2", width="stretch") if with_demo else False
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


# ------------------------------------------------------------------ sources (automatic retrieval)
SAMPLES = ROOT / "data" / "samples"
UNSEEN_SAMPLE = SAMPLES / "unknown_layout_statement.pdf"


def ai_config():
    """The active AI reader config (core.llm.LLMConfig) or None when the switch is off or nothing is connected.
    The user's key lives only in st.session_state (this browser session)."""
    from core.llm import LLMConfig, config_from_env

    if not st.session_state.get("ai_enabled"):
        return None
    c = st.session_state.get("ai_conn")
    if c:
        return LLMConfig(c["provider"], c["model"], c["api_key"], c["base_url"])
    return config_from_env()


def _period_options() -> list[str]:
    from datetime import date

    d = date.today()
    out, y, m = [], d.year, d.month
    for _ in range(12):
        m -= 1
        if m == 0:
            y, m = y - 1, 12
        out.append(f"{y}-{m:02d}")
    if "2026-10" not in out:
        out.insert(0, "2026-10")
    return out


def _status(on: bool, sim: bool, t: dict, extra: str = "") -> None:
    txt = t["st_sim"] if (on and sim) else (t["st_on"] if on else t["st_off"])
    cls = "sim" if (on and sim) else ("on" if on else "off")
    mark = "◐" if cls == "sim" else ("●" if on else "○")
    st.markdown(f"<div class='cc-st {cls}'><span aria-hidden='true'>{mark}</span> {html.escape(txt)}"
                f"{(' · ' + html.escape(extra)) if extra else ''}</div>", unsafe_allow_html=True)


def _inbox_card(t: dict) -> None:
    from connectors.email_inbox import IMAP_PRESETS, ImapInbox

    conn = st.session_state.get("src_inbox")
    st.markdown(f"<div class='cc-card-h' role='heading' aria-level='3'>✉ {t['c_inbox']}</div>", unsafe_allow_html=True)
    if conn and conn["mode"] == "demo":
        _status(True, True, t)
        note(t["sim_inbox"])
    elif conn:
        _status(True, False, t, f"{conn['user']} @ {conn['host']}")
    else:
        _status(False, False, t)
    if conn:
        if st.button(t["disconnect"], key="src_inbox_off"):
            st.session_state.pop("src_inbox", None)
            st.rerun()
    else:
        if st.button(t["use_demo_inbox"], key="src_demo_inbox", width="stretch"):
            st.session_state["src_inbox"] = {"mode": "demo"}
            st.rerun()
    with st.expander(t["imap_setup"], expanded=False):
        preset = st.selectbox(t["preset"], list(IMAP_PRESETS), key="src_w_preset",
                              format_func=lambda k: IMAP_PRESETS[k]["label"])
        p = IMAP_PRESETS[preset]
        note(html.escape(p["note"]))
        host = st.text_input(t["imap_host"], value=p["host"], key=f"src_w_host_{preset}")
        port = st.number_input(t["imap_port"], value=p["port"], min_value=1, max_value=65535, step=1,
                               key="src_w_port")
        user = st.text_input(t["imap_user"], key="src_w_user")
        pw = st.text_input(t["imap_pw"], type="password", key="src_w_pw")
        box = st.text_input(t["imap_box"], value="INBOX", key="src_w_box")
        note(t["creds_note"])
        if st.button(t["connect"], key="src_imap_connect"):
            ok, msg = ImapInbox(host.strip(), user.strip(), pw, int(port), box.strip() or "INBOX").test()
            st.session_state["src_inbox_msg"] = (ok, msg)
            if ok:
                st.session_state["src_inbox"] = {"mode": "imap", "host": host.strip(), "port": int(port),
                                                 "user": user.strip(), "password": pw, "mailbox": box.strip() or "INBOX"}
            st.rerun()
        if st.session_state.get("src_inbox_msg"):
            ok, msg = st.session_state["src_inbox_msg"]
            st.markdown(f"<div class='cc-st {'on' if ok else 'err'}' role='status'>{'✓' if ok else '✕'} "
                        f"{html.escape(msg)}</div>", unsafe_allow_html=True)


def _erp_card(t: dict) -> None:
    from connectors.base import SourceError
    from connectors.erp import ERP_PROVIDERS, ExportFileReceipts

    conn = st.session_state.get("src_erp")
    st.markdown(f"<div class='cc-card-h' role='heading' aria-level='3'>▦ {t['c_erp']}</div>", unsafe_allow_html=True)
    if conn:
        _status(True, conn["mode"] == "frank", t, conn["provider"] + (" · " + t["erp_export"] if conn["mode"] == "export" else ""))
        if conn["mode"] == "frank":
            note(t["sim_erp"].format(erp=html.escape(conn["provider"])))
        if st.button(t["disconnect"], key="src_erp_off"):
            st.session_state.pop("src_erp", None)
            st.rerun()
        return
    _status(False, False, t)
    prov = st.selectbox(t["erp_provider"], ERP_PROVIDERS, key="src_w_erp")
    mode = st.radio(t["erp_mode"], ["frank", "export"], key="src_w_erp_mode",
                    format_func=lambda m: t["erp_frank"] if m == "frank" else t["erp_export"])
    up, folder = None, ""
    if mode == "frank":
        note(t["sim_erp"].format(erp=html.escape(prov)))
    else:
        note(t["erp_export_note"])
        up = st.file_uploader(t["erp_upload"], type=["csv", "xlsx"], key="src_w_erp_up")
        folder = st.text_input(t["erp_folder"], key="src_w_erp_folder")
    if st.button(t["erp_connect"], key="src_erp_connect", width="stretch"):
        if mode == "frank":
            st.session_state["src_erp"] = {"mode": "frank", "provider": prov}
            st.session_state.pop("src_erp_msg", None)
        else:
            src = ExportFileReceipts(prov, folder=Path(folder) if folder.strip() else None,
                                     upload=(up.name, up.getvalue()) if up else None)
            try:
                src.fetch(st.session_state.get("src_period") or "2026-10")
                st.session_state["src_erp"] = {"mode": "export", "provider": prov, "folder": folder.strip(),
                                               "upload": (up.name, up.getvalue()) if up else None}
                st.session_state.pop("src_erp_msg", None)
            except SourceError as e:
                st.session_state["src_erp_msg"] = str(e)
        st.rerun()
    if st.session_state.get("src_erp_msg"):
        st.markdown(f"<div class='cc-st err' role='status'>✕ {html.escape(st.session_state['src_erp_msg'])}</div>",
                    unsafe_allow_html=True)


def _ai_card(t: dict) -> None:
    from core.llm import MODEL_OPTIONS, PROVIDERS, LLMConfig, config_from_env, test_connection

    st.markdown(f"<div class='cc-card-h' role='heading' aria-level='3'>✦ {t['c_ai']}</div>", unsafe_allow_html=True)
    conn = st.session_state.get("ai_conn")
    env = config_from_env()
    if conn:
        _status(True, False, t, f"{PROVIDERS[conn['provider']]['label']} · {conn['model'] or PROVIDERS[conn['provider']]['model']}")
    elif env:
        _status(True, False, t, t["ai_env"].format(prov=env.label))
    else:
        _status(False, False, t)
    if "ai_w_on" not in st.session_state:
        st.session_state["ai_w_on"] = bool(st.session_state.get("ai_enabled"))

    def _sync_on():
        st.session_state["ai_enabled"] = st.session_state["ai_w_on"]
    st.toggle(t["ai_switch"], key="ai_w_on", on_change=_sync_on)
    cfg_now = ai_config()
    note(t["ai_on_note"].format(prov=html.escape(cfg_now.label)) if cfg_now else t["ai_off_note"])
    with st.expander(t["ai_setup"], expanded=False):
        prov = st.selectbox(t["ai_provider"], list(PROVIDERS), key="ai_w_provider",
                            format_func=lambda k: PROVIDERS[k]["label"])
        opts = MODEL_OPTIONS.get(prov, [PROVIDERS[prov]["model"]]) + ["__other__"]
        model = st.selectbox(t["ai_model"], opts, key=f"ai_w_model_{prov}",  # sentinel value: label follows the language
                             format_func=lambda m: t["ai_model_other"] if m == "__other__" else m)
        if model == "__other__":
            model = st.text_input(t["ai_model_custom"], key=f"ai_w_model_custom_{prov}")
        note(t["ai_model_note"])
        base = ""
        if prov == "openai_compatible":
            base = st.text_input(t["ai_base"], placeholder="https://api.mistral.ai/v1", key="ai_w_base")
        key = st.text_input(t["ai_key"], type="password", key="ai_w_key")
        note(t["creds_note"])
        if st.button(t["ai_test"], key="ai_test", width="stretch"):
            cfg = LLMConfig(prov, model.strip(), key.strip(), base.strip())
            ok, msg = test_connection(cfg)
            st.session_state["ai_msg"] = (ok, msg)
            if ok:
                st.session_state["ai_conn"] = {"provider": prov, "model": model.strip(), "api_key": key.strip(),
                                               "base_url": base.strip()}
                st.session_state["ai_enabled"] = True
                st.session_state.pop("ai_w_on", None)
            st.rerun()

        def _forget():
            st.session_state["ai_w_key"] = ""
            for k in ("ai_conn", "ai_msg"):
                st.session_state.pop(k, None)
        st.button(t["forget_key"], key="ai_forget", on_click=_forget, width="stretch")
        if st.session_state.get("ai_msg"):
            ok, msg = st.session_state["ai_msg"]
            st.markdown(f"<div class='cc-st {'on' if ok else 'err'}' role='status'>{'✓' if ok else '✕'} "
                        f"{html.escape(msg)}</div>", unsafe_allow_html=True)
    note(t["ai_unseen_note"])
    if st.button(t["ai_unseen"], key="ai_unseen", width="stretch"):
        do_fetch(t, "2026-10", demo=True, unseen=True)
        st.rerun()


def sources_section(t: dict, lang: str) -> None:
    st.header(t["src_h"], anchor=False)
    note(t["src_sub"])
    c1, c2, c3 = st.columns(3, gap="medium")
    with c1, st.container(border=True, key="card_inbox"):
        _inbox_card(t)
    with c2, st.container(border=True, key="card_erp"):
        _erp_card(t)
    with c3, st.container(border=True, key="card_ai"):
        _ai_card(t)
    opts = _period_options()
    if st.session_state.get("src_period") not in opts:
        st.session_state["src_period"] = "2026-10"
    ready = bool(st.session_state.get("src_inbox")) and bool(st.session_state.get("src_erp"))
    p1, p2, _ = st.columns([1, 1.6, 1.4], vertical_alignment="bottom")
    period = p1.selectbox(t["period"], opts, key="src_period", format_func=lambda p: fmt.period_label(p, lang))
    month = fmt.period_label(period, lang).split(" ")[0]
    if p2.button(t["fetch"].format(per=month), key="btn_fetch", type="primary" if ready else "secondary",
                 width="stretch"):
        if not ready:
            st.session_state["error"] = t["fetch_need"]
            st.session_state.pop("result", None)
        else:
            do_fetch(t, period)
        st.rerun()


def _inbox_source():
    from connectors.email_inbox import DemoInbox, ImapInbox

    c = st.session_state.get("src_inbox")
    if not c:
        return None
    if c["mode"] == "demo":
        return DemoInbox()
    return ImapInbox(c["host"], c["user"], c["password"], c["port"], c["mailbox"])


def _erp_source():
    from connectors.erp import ExportFileReceipts, FrankDirectReceipts

    c = st.session_state.get("src_erp")
    if not c:
        return None
    if c["mode"] == "frank":
        return FrankDirectReceipts(c["provider"])
    return ExportFileReceipts(c["provider"], folder=Path(c["folder"]) if c.get("folder") else None,
                              upload=c.get("upload"))


def _fetch_summary(g, lang: str) -> str:
    col = g.collected
    n, ni = len(g.statements), len({f.detail for f in g.statements})
    if lang == "pt":
        parts = [f"{fmt.plural(n, 'extrato', 'extratos')} de {fmt.plural(ni, 'seguradora', 'seguradoras')}"]
        if col.ignored:
            parts.append(f"{len(col.ignored)} ignorado(s): " + ", ".join(f.filename for f in col.ignored))
        if col.duplicates:
            parts.append(f"{len(col.duplicates)} repetido(s)")
        parts.append(f"recibos: {g.receipts.origin}")
    else:
        parts = [f"{fmt.plural(n, 'statement', 'statements')} from {fmt.plural(ni, 'insurer', 'insurers')}"]
        if col.ignored:
            parts.append(f"{len(col.ignored)} ignored: " + ", ".join(f.filename for f in col.ignored))
        if col.duplicates:
            parts.append(f"{len(col.duplicates)} duplicate(s) skipped")
        parts.append(f"receipts: {g.receipts.origin}")
    return " · ".join(parts)


def do_fetch(t: dict, period: str, demo: bool = False, unseen: bool = False) -> None:
    """Automatic retrieval: statements from the inbox + receipts from the management system, then reconcile.
    demo=True uses the simulated demo inbox + simulated Libax connection (same files as the bundled demo)."""
    from connectors.base import SourceError, SourcedFile
    from connectors.email_inbox import DemoInbox
    from connectors.erp import FrankDirectReceipts
    from connectors.retrieve import gather

    lang = "en" if t is T["en"] else "pt"
    st.session_state.pop("error", None)
    if demo:  # the status line shows what the demo used
        st.session_state["src_inbox"] = {"mode": "demo"}
        st.session_state["src_erp"] = {"mode": "frank", "provider": "Libax"}
    ai = ai_config()
    try:
        inbox = DemoInbox() if demo else _inbox_source()
        erp = FrankDirectReceipts("Libax") if demo else _erp_source()
        g = gather(inbox, erp, period, use_ai=ai is not None)
    except SourceError as e:
        st.session_state["error"] = f"{t['error']}: {e}"
        st.session_state.pop("result", None)
        return
    except Exception:
        st.session_state["error"] = f"{t['error']}: {t['error_generic']}"
        st.session_state.pop("result", None)
        return
    files = list(g.statements)
    if unseen:  # the 'AI moment': Algarve's statement arrives as a free-text letter no reader has seen before
        files = [f for f in files if not f.filename.startswith("algarve")] + [SourcedFile(
            UNSEEN_SAMPLE.name, UNSEEN_SAMPLE.read_bytes(), "Sample · Algarve Garantia letter in an unseen layout "
            "(data/samples)", "statement", "Algarve Garantia")]
    prov = [{"file": f.filename, "origin": f.origin, "simulated": f.simulated, "role": "statement"} for f in files]
    prov.append({"file": g.receipts.filename, "origin": g.receipts.origin, "simulated": g.receipts.simulated,
                 "role": "receipts"})
    try:  # Cross-sell / Retention: portfolio export (simulated via FRANK in the demo, or found in the inbox)
        msgs = inbox.fetch_messages(period) if hasattr(inbox, "fetch_messages") else []
        st.session_state["inbox_messages"] = msgs
        if demo:
            growth_ui.load_demo_book()
        elif g.collected.portfolios:
            pf = g.collected.portfolios[0]
            growth_ui.set_book(pf.filename, pf.data, msgs, pf.origin, pf.simulated)
    except Exception:
        pass  # the commissions check never fails because of the portfolio
    summary = _fetch_summary(g, lang)
    _run_and_store(t, [(f.filename, f.data) for f in files], (g.receipts.filename, g.receipts.data), None, ai)
    if "result" in st.session_state:
        st.session_state["provenance"] = (prov, summary)


def _run_and_store(t: dict, stm, rec, rates, ai) -> None:
    st.session_state.pop("error", None)
    st.session_state.pop("provenance", None)
    with st.spinner(t["processing"]):
        t0 = time.perf_counter()
        try:
            res, fell_back = run_backend(stm, rec, rates, ai)
            st.session_state["result"] = (res.model_dump(mode="json"), fell_back, time.perf_counter() - t0)
            st.session_state.pop("tbl", None)
            _after_run()
        except BackendError as e:
            st.session_state["error"] = f"{t['error']}: {localise(str(e), 'en' if t is T['en'] else 'pt')}"
            st.session_state.pop("result", None)
        except Exception:  # never show a stack trace or exception name to the broker
            st.session_state["error"] = f"{t['error']}: {t['error_generic']}"
            st.session_state.pop("result", None)


def how_read(method: str, t: dict) -> str:
    if method.startswith("layout:"):
        return t["how_layout"]
    return {"generic": t["how_generic"], "llm": t["how_llm"], "erro": t["how_err"], "repetido": t["how_dup"],
            "não conferido": t["how_nc"]}.get(method, method or "—")


def render_provenance(res: ReconciliationResult, t: dict) -> None:
    pv = st.session_state.get("provenance")
    if not pv:
        return
    prov, summary = pv
    note(html.escape(t["fetched_line"].format(s=summary)))
    sim = f" <span class='cc-tag-sim'>{html.escape(t['st_sim'])}</span>"
    rows = []
    for p in prov:
        how = t["how_receipts"] if p["role"] == "receipts" else how_read(res.extraction_methods.get(p["file"], ""), t)
        badge = "<span class='cc-tag-ai'>" if how == t["how_llm"] else "<span>"
        rows.append(f"<tr><td class='cc-file'>{html.escape(p['file'])}</td><td>{html.escape(p['origin'])}"
                    f"{sim if p['simulated'] else ''}</td><td>{badge}{html.escape(how)}</span></td></tr>")
    with st.expander(f"{t['prov_h']} ({len(prov)})", expanded=False):
        st.markdown(f"<div class='cc-table-wrap'><table class='cc-table'><caption class='cc-sr'>{html.escape(t['prov_h'])}"
                    f"</caption><thead><tr><th scope='col'>{t['prov_file']}</th><th scope='col'>{t['prov_from']}</th>"
                    f"<th scope='col'>{t['prov_how']}</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>",
                    unsafe_allow_html=True)



def set_doc_lang(lang: str) -> None:
    """WCAG 3.1.1: the document language follows the UI language (in-page script, no iframe = no focus stop)."""
    st.html(f"<script>document.documentElement.lang='{'pt-PT' if lang == 'pt' else 'en'}';</script>",
            unsafe_allow_javascript=True)


def _reset_all() -> None:
    for k in list(st.session_state.keys()):
        if k not in ("lang", "_auto_demo_done") and not str(k).startswith("ai_"):
            st.session_state.pop(k, None)


def _after_run() -> None:
    if "result" in st.session_state:
        st.session_state["_nav_next"] = "ov"  # applied before the switcher renders (can't set a rendered widget)
        st.session_state["show_hint"] = True
        st.session_state["show_conn"] = False
        st.session_state.pop("guide_step", None)


def _connections_panel(t: dict, lang: str) -> None:
    hx = home_ui.HX[lang]
    with st.container(border=True, key="conn_panel"):
        h1, h2 = st.columns([5, 1], vertical_alignment="center")
        h1.markdown(f"<div class='cc-hero-h' role='heading' aria-level='2' style='font-size:1.5rem !important'>"
                    f"{hx['conn_h']}</div>", unsafe_allow_html=True)

        def _close():
            st.session_state["show_conn"] = False
        h2.button(hx["conn_close"], key="btn_conn_close", on_click=_close, width="stretch")
        sources_section(t, lang)
        st.subheader(hx["upload_h"], anchor=False)
        upload_section(t, with_demo=False)


def _overview(t: dict, lang: str) -> None:
    hx = home_ui.HX[lang]
    E = lambda v: fmt.eur(v, lang)  # noqa: E731
    res = ReconciliationResult.model_validate(st.session_state["result"][0])
    net = res.totals.owed_to_broker - res.totals.overpaid_by_insurer
    n_ins = len({d.insurer for d in res.discrepancies})
    cards = [("comm", hx["ov_comm"], E(abs(net)), hx["ov_comm_line"].format(n=len(res.discrepancies), i=n_ins),
              "" if net >= 0 else "neg")]
    g = growth_ui._results()
    if g:
        xs, ch = g
        cards.append(("xs", hx["ov_xs"], E(xs.total_commission),
                      hx["ov_xs_line"].format(n=xs.n_open, c=xs.n_clients_open), ""))
        cards.append(("ret", hx["ov_ret"], E(ch.eur_at_risk_flagged),
                      hx["ov_ret_line"].format(h=ch.n_high, m=ch.n_medium), "neg"))
    else:
        cards += [("xs", hx["ov_xs"], "—", hx["ov_none"], ""), ("ret", hx["ov_ret"], "—", hx["ov_none"], "")]
    hint = hx["hint"].format(n=len(res.discrepancies)) if st.session_state.get("show_hint") else None
    home_ui.overview(hx, cards, hint)
    render_provenance(res, t)
    note(t["privacy"] if not res.llm_enabled else t["llm_on"])


def main() -> None:
    st.set_page_config(page_title="Right Account — commission check", page_icon="€", layout="wide")
    if st.query_params.get("lang", "").lower() == "pt" and "lang" not in st.session_state:
        st.session_state["lang"] = "PT"
    lang = "pt" if st.session_state.get("lang", "EN") == "PT" else "en"
    t = T[lang]
    hx = home_ui.HX[lang]
    home_ui.keep_widget_state()
    inject_css(t, lang)
    st.markdown(home_ui.CSS, unsafe_allow_html=True)

    # ?demo=1 runs the demo on first load and skips the guide
    if st.query_params.get("demo") == "1" and not st.session_state.get("_auto_demo_done"):
        st.session_state["_auto_demo_done"] = True
        do_run(t, True)
        _after_run()
    has_result = "result" in st.session_state
    started = has_result or st.session_state.get("guide_step", 1) > 1 or bool(st.session_state.get("src_inbox")) \
        or bool(st.session_state.get("src_erp"))
    top_l, top_r = st.columns([5, 2.2], vertical_alignment="center")
    with top_l:
        st.markdown(f"""<header class='cc-top'><span class='cc-logo' aria-hidden='true'>€✓</span>
            <span><div class='cc-brand' role='heading' aria-level='1'>Right Account</div><span class='cc-tag'>{t['tagline']}</span></span></header>""",
                    unsafe_allow_html=True)
    with top_r:
        r1, r2 = st.columns([1.1, 1], vertical_alignment="center")
        with r1:
            st.radio("Language / Idioma", ["EN", "PT"], horizontal=True, key="lang", label_visibility="collapsed")
        if started and r2.button(hx["start_over"], key="btn_new"):
            _reset_all()
            st.rerun()

    cfg = ai_config()
    ai_label = cfg.label if cfg else None
    if has_result:
        s1, s2 = st.columns([5, 1.2], vertical_alignment="center")
        s1.markdown(f"<div class='cc-line' role='status'>{html.escape(home_ui.conn_line(hx, ai_label))}</div>",
                    unsafe_allow_html=True)

        def _toggle():
            st.session_state["show_conn"] = not st.session_state.get("show_conn")
        s2.button(hx["conn_btn"], key="btn_conn", on_click=_toggle, width="stretch")
    if st.session_state.get("error"):
        st.error("⛔ " + st.session_state["error"])
    if st.session_state.get("show_conn"):
        _connections_panel(t, lang)

    def demo_all() -> None:
        do_run(t, True)
        _after_run()

    if not has_result:
        if st.session_state.get("guide_step", 1) == 2 and st.session_state.get("src_inbox") \
                and st.session_state.get("src_erp"):
            per = st.session_state.get("src_period") or "2026-10"

            def run_check() -> None:
                inbox, erp = st.session_state["src_inbox"], st.session_state["src_erp"]
                if inbox["mode"] == "demo" and erp == {"mode": "frank", "provider": "Libax"} and per == "2026-10":
                    do_fetch(t, per, demo=True)  # same files as the bundled demo, incl. the portfolio
                else:
                    do_fetch(t, per)
                _after_run()
            home_ui.guide_step2(hx, fmt.period_label(per, lang), ai_label, run_check)
        else:
            home_ui.guide_step1(hx, ai_label, demo_all)
    else:
        view = home_ui.nav_bar(hx)
        if view != "ov":
            st.session_state["show_hint"] = False
        if view == "ov":
            _overview(t, lang)
        elif view == "comm":
            _commissions_tab(t, lang)
        elif view == "xs":
            growth_ui.render_crosssell(lang, note, copy_button, cfg, demo_all)
        else:
            growth_ui.render_retention(lang, note, copy_button, cfg, demo_all)

    st.markdown(f"<footer class='cc-footer'>{t['footer']}</footer>", unsafe_allow_html=True)
    set_doc_lang(lang)


def _commissions_tab(t: dict, lang: str) -> None:
    data, fell_back, elapsed = st.session_state["result"]
    render_result(ReconciliationResult.model_validate(data), t, lang, fell_back, elapsed)


main()
