# Right Account

Reconciles Portuguese insurance broker (mediador) commission statements against the receipts the broker actually
collected, flags every missing or wrong commission, and shows **"€ X a receber"** with a ready-to-send (after review)
discrepancy email per insurer. Built for the FRANK Winter 2026 hackathon (AI Business Analyst track).

Broker drops the monthly statements (PDF / XLSX / CSV, one layout per insurer) plus the receipts export from their
management system. The app normalises, matches, flags and totals the whole month in about 1 second, a job that takes hours by hand in Excel.

## Run

```bash
make api    # FastAPI on :8000
make app    # Streamlit on :8501 (API_URL defaults to http://localhost:8000)
make test   # pytest (unit, extraction on real files, API, Streamlit AppTest)
make eval   # score against data/expected/ground_truth.json
```

The Streamlit app works without the API: if the API can't be reached it runs `core` in-process and shows a small
banner. Click **"Usar dados de demonstração"** to load the synthetic October 2026 set in one click.

Optional: set `ANTHROPIC_API_KEY` to enable the LLM extractor (`claude-sonnet-5-5`). It only runs for files that the
deterministic parsers can't read, and the UI says when it's on. Without the key, no data leaves the machine.

## Architecture

```
               +-------------------------------+
  browser ---> | app/streamlit_app.py (PT/EN)  |
               |  httpx -> API_URL             |---- API down? --> import core in-process (banner)
               +---------------+---------------+
                               | multipart / JSON
               +---------------v---------------+
               | api/main.py  FastAPI          |  /health  /reconcile  /reconcile/demo  /export/{run_id}.csv
               |  10 MB/file, 60 s timeout,    |  temp dir deleted after each run, logs/app.log
               |  per-file errors -> warnings  |
               +---------------+---------------+
                               |
  core/ (pure Python, no web imports) ---------------------------------------------------------------
   pipeline.py   files -> ReconciliationResult (timings, warnings, per-file isolation)
   extract.py    statement -> CommissionLine[]  strategy chain:
                   1. known layouts (5 insurers, content signature)  confidence 0.99
                   2. generic PT header mapping (CSV/XLSX/PDF grid or borderless)  0.85
                   3. LLM extractor (only if ANTHROPIC_API_KEY)  0.70
   receipts.py   management-system export -> Receipt[]
   rates.py      data/agreed_rates.json -> RateTable
   match.py      4-pass matching + 6 discrepancy rules (Decimal, HALF_UP)
   report.py     per-insurer summary, PT/EN email drafts, CSV (Excel-PT) export
   normalize.py / tabular.py   PT numbers (1.234,56), Latin-1, offset headers, totals rows, policy normalisation
```

Matching passes: (1) insurer + receipt number, (2) insurer + policy + premium ±€0.01, (3) fuzzy: normalised policy
(`AU-0045123` = `AU45123`) + client-name similarity ≥ 85 + premium within 1%, (4) the only open receipt on the same
normalised policy, so that premium differences get reported. Pass 1 runs over all lines before the others, so a noisy line can't
take a receipt that another line names exactly.

Discrepancies (delta > 0 = owed to the broker): `missing_commission` (+premium × agreed rate), `rate_mismatch`,
`amount_mismatch`, `premium_mismatch` (each = receipt premium × agreed rate − paid), `duplicate_line` (−paid),
`unknown_policy` (−paid, a likely clawback). Each one carries PT/EN explanations and evidence (file + page/row).
Receipts for insurers with no uploaded statement produce a warning, not false "missing" flags.

## Evaluation

`make eval` runs the full pipeline on `data/raw/` and compares it with `data/expected/ground_truth.json` (15 seeded
errors and 5 noise cases, written by the data agent). It reports precision and recall per discrepancy type, the
per-item delta to the cent, the totals error in €, and whether any noise case was flagged. It exits non-zero unless
everything is exact.

Current result: **15/15 detected, 0 false positives, 100% precision and recall for every type, 0/5 noise flagged,
owed €1,276.88 and overpaid €187.92, both exact**. The generic extractor alone (with the known layouts turned off)
also scores 15/15; a test checks this.

## Data

All insurers, clients, NIFs and the broker are fictional. File layouts are documented in `data/FORMATS.md`.
