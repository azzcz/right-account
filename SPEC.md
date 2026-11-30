# Right Account — SPEC (single source of truth)

Hackathon: FRANK Winter 2026, AI Business Analyst track. Deadline Mon 30 Nov 2026 23:59 Lisbon.
Deliverable: live app link + short video. Judged on: understanding the advisor's problem, whether the tool would actually get used, before/after time, creativity, relevance, quality, execution.

## Problem
Portuguese insurance brokers (mediadores) receive monthly commission statements from each insurer, each in its own format (PDF, XLSX, CSV). They must reconcile every line against the receipts they collected (exported from their management system: Libax, Gemese, Lluni, i2S, MPM), catch missing/wrong commissions, and issue a certified invoice per insurer (DL 28/2019). Today: manual, Excel.

## Product
Broker drops statements + receipts export -> app normalises -> matches -> flags discrepancies -> shows "€ owed to you" -> per-insurer invoice-ready totals + discrepancy email draft (broker approves; nothing is sent automatically).

## Architecture
- `core/` pure Python domain logic (no web imports). Importable and unit-testable.
  - `core/models.py` pydantic models (below)
  - `core/extract.py` statement -> list[CommissionLine]. Strategy chain: (1) known-layout parsers per insurer, (2) generic header-mapping heuristic for unknown tabular files, (3) optional LLM extractor if env ANTHROPIC_API_KEY set (model `claude-sonnet-5-5`, strict JSON). Every line carries `confidence` and `source_ref` (file + page/row).
  - `core/receipts.py` receipts export -> list[Receipt]
  - `core/match.py` matching + discrepancy rules
  - `core/rates.py` agreed rates loader (`data/agreed_rates.json`)
  - `core/report.py` per-insurer summary, email draft (PT-PT), CSV export
- `api/` FastAPI app (`api/main.py`), thin wrapper over core. Runs on :8000.
- `app/` Streamlit front (`app/streamlit_app.py`), talks to API over HTTP (`API_URL` env, default http://localhost:8000). If API unreachable, falls back to importing core directly (resilience) and shows a small banner.
- `tests/` pytest. `make test` / `pytest -q` must pass.
- `data/raw/` synthetic input files; `data/expected/ground_truth.json` the seeded errors (for evaluation).

## Data contracts (core/models.py)
CommissionLine: insurer:str, statement_period:str (YYYY-MM), policy_number:str, client_name:str, line_of_business: Literal["auto","home","health","life","workers_comp","liability","other"], receipt_number:str|None, premium:Decimal, commission_rate:Decimal|None (0-1), commission_amount:Decimal, confidence:float, source_ref:str
Receipt: insurer:str, policy_number:str, receipt_number:str, client_name:str, line_of_business:str, premium:Decimal, collected_date:date, period:str
AgreedRate: insurer:str, line_of_business:str, rate:Decimal
Discrepancy: id:str, type: Literal["missing_commission","rate_mismatch","amount_mismatch","duplicate_line","unknown_policy","premium_mismatch"], insurer:str, policy_number:str, receipt_number:str|None, expected:Decimal|None, actual:Decimal|None, delta:Decimal (positive = owed to broker), explanation_pt:str, explanation_en:str, evidence:list[str], severity: Literal["high","medium","low"]
ReconciliationResult: period, insurers:list[InsurerSummary], discrepancies:list[Discrepancy], totals (statement_total, expected_total, owed_to_broker, overpaid_by_insurer), match_stats (matched, fuzzy_matched, unmatched_receipts, unmatched_lines), timings_ms (extract, match, total)

## Matching rules
1. Exact key: (insurer, receipt_number) else (insurer, policy_number, premium within €0.01).
2. Fuzzy fallback: same insurer, policy number normalised (strip spaces/dashes/leading zeros, case) + client name similarity (rapidfuzz >= 85) + premium within 1%. Mark fuzzy.
3. Discrepancies: receipt with no line -> missing_commission (expected = premium*agreed_rate). Line rate != agreed rate (tolerance 0.0005) -> rate_mismatch. commission_amount != premium*rate (tolerance €0.02) -> amount_mismatch. Same (insurer, receipt) twice -> duplicate_line (delta negative: insurer overpaid; still flag honestly). Line with no receipt -> unknown_policy (delta = -stated commission: commission paid on a receipt the broker never collected, likely clawback; see memory/decisions.md). Premium differs from receipt beyond 1% -> premium_mismatch.
Money in Decimal, round HALF_UP to cents. Never float for money.

## Synthetic dataset (period 2026-10)
5 fictional-but-realistic-layout insurers. Use FICTIONAL insurer names to avoid impersonating real companies: "Atlântica Seguros", "Lusitânia Proteção", "Tejo Vida & Não Vida", "Norte Mútua", "Algarve Garantia". Formats: 2 PDF (different table layouts, PT number format 1.234,56), 2 XLSX (one with merged header rows/offset start row), 1 CSV (semicolon, Latin-1 encoding).
Receipts export `data/raw/recibos_cobrados_2026-10.csv` (as from a broker management system) ~180-250 receipts. Broker: fictional "Mediadora Silva & Filhos, Lda".
Seed ~12-15 errors across types with ground truth in `data/expected/ground_truth.json` (type, insurer, policy, receipt, expected delta). Also include 2-3 "noise" cases that must NOT be flagged (policy number formatting differences like "AU-00123" vs "AU123") to test fuzzy matching.
`data/agreed_rates.json` per insurer x line of business (realistic PT ranges e.g. auto 8-12%, home 15-20%, life 5-25%).

## UX principles (for the Streamlit app)
- Language: PT-PT UI with EN toggle. Broker persona: 50-year-old agency owner, not technical.
- One screen flow: 1) Carregar ficheiros 2) Resultado. Big headline metric "€ X a receber" + issue count. Timer showing processing seconds (before/after story).
- Discrepancy table sortable, filter by insurer/type, each row expandable with evidence (source file + row/page).
- Per-insurer tab: totals, invoice-ready amount, email draft (editable text area), "copy" + download.
- "Usar dados de demonstração" button loads synthetic set in one click (demo safety).
- Accessible: high contrast, no colour-only meaning, clear empty/error states.
- Footer: synthetic data disclaimer; "nothing is sent without your approval".

## Non-functional
- Resilience: every file processed independently; a bad file produces a visible warning, never crashes the run. API has timeouts; Streamlit falls back to in-process core.
- Determinism: same inputs -> same outputs. Logging via `logging` to `logs/app.log`.
- Security/GDPR: no data leaves the machine unless LLM extractor enabled (show that clearly); uploaded files held in temp dir and deleted after run.
- Run: `make api`, `make app`, `make test`, `make eval` (scores reconciliation against ground_truth: precision/recall per type).

## Amendments (builder-agent, fix round 2026-11-25; reasons in memory/decisions.md)
- UI language: English primary, PT-PT toggle. The insurer email draft is always formal PT-PT, with an English preview.
- Headline = NET (owed to broker − overpaid by insurer) with the gross breakdown beside it.
- Negative (estorno) statement lines without a receipt: `unknown_policy` with delta 0 (never "owed"), plus a warning.
- No-receipt-number duplicates are decided after matching; agreed rate comes from the broker's receipt LOB first.
- Period: statement period = labelled header > period column > majority of row dates > filename. Receipts outside an
  insurer's statement period are excluded (warning); an insurer whose period has no receipts is not reconciled.
- Identical or re-uploaded statements are skipped (warning). Receipts deduped on (insurer, receipt no.). 0 receipts = input error.
- `reconcile(..., allow_llm=False)` by default; the API takes an explicit `allow_llm` form field. LLM output is validated
  against the source text. `run_id` is random; `input_hash` gives determinism.
- Deployment: `RUN_MODE=embedded|api` (embedded default without `API_URL`), see DEPLOY.md.
