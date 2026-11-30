# Backend audit — Right Account (core/, api/, scripts/eval.py)

Auditor: backend-auditor, 2026-11-25. Baseline: `pytest -q` 87 passed, `make eval` PASS (15/15, 0 FP, €1,276.88 / €187.92 exact).
Added: `tests/audit/` (mutation harness, correctness probes, API probes, 10x scale test). The suite stays green:
**130 passed, 22 xfailed (strict)**. Each xfail is tagged `AUDIT-NN` = `BE-NN` below. Once a bug is fixed its test
XPASSes and fails the suite, so whoever fixes it removes the marker.

Run the harness table: `python -m tests.audit.mutations` (prints the outcome for every mutation).

## Scores

| Area | Score | Why |
|---|---|---|
| Correctness | 6/10 | SPEC rules implemented faithfully; Decimal + HALF_UP end to end, no float leaks (openpyxl floats go through `repr`); tolerance edges consistent (inclusive €0.02 / 1% / 0.0005); one flag per line (no rate+amount double count); 10x scale exact to the cent. But clawback sign is wrong, the insurer's ramo decides the agreed rate, the duplicate heuristic misfires, and period is never enforced. |
| Robustness | 5/10 | 15/23 mutations handled (reordered/renamed columns, synonyms, blank rows, thousands separators, EN decimals, BOM, Latin-1, extra sheets, scanned PDF, empty files, receipts uploaded as a statement). **8 give silent wrong answers**, including a re-uploaded statement and a receipts export whose column order differs. |
| Security / GDPR | 7/10 | Path traversal is safe (basename + prefixed temp names), temp dirs are cleaned (also on error), no CORS, generic 500s, no client names in `logs/app.log`. But request size is unbounded, timeouts don't stop work, 422s echo file content, `/export` has no auth, and the LLM path is on by default whenever a key is set. |
| Code quality | 7.5/10 | Clean core/api split (core has no web imports), typed pydantic models, 91% line coverage (`pytest --cov`), deterministic. Gaps: LLM path, API rates upload, period warning untested. Validation is weak at the parse boundary. |
| Performance | 8/10 | Demo takes about 0.5 s. At 10x lines (1,160 lines, 1,300 receipts) it takes 1.1 s and the matching is linear. 10 parallel `/reconcile/demo` calls finish in 6.9 s wall, all 200. A 12 MB CSV takes 15 s in core because of the `norm_lob` hot path. |

## Mutation harness results (`tests/audit/mutations.py`, `test_mutations_audit.py`)

| Mutation | Outcome | Notes |
|---|---|---|
| reorder statement columns | PASS same | |
| reorder receipts columns (Comercial still first) | PASS same | |
| **receipts: `Prémio Total` before `Prémio Comercial`** | **WRONG (silent)** | 220 flags, owed €2,673.98 (BE-02) |
| PT synonym headers, statement (2 variants) | PASS same + "formato desconhecido" warning | generic mapper works |
| PT synonym headers, receipts | PASS same | |
| blank rows CSV / XLSX | PASS same | |
| thousands separators `5.860,00` | PASS same | |
| EN decimals in receipts `5,860.00` | PASS same | |
| extra sheet first / data copied to second sheet | PASS same | but a false period warning when `Resumo` is first (BE-11) |
| BOM UTF-8 statement, cp1252 receipts | PASS same | |
| scanned PDF (no text layer) | PASS graceful warning | |
| receipts uploaded as a statement | PASS graceful warning | |
| empty .csv/.xlsx/.pdf | PASS graceful warning | |
| 12 MB statement (core) | PASS same | 15 s (BE-15); the API rejects >10 MB with a warning |
| statement of another period (period in filename) | PASS warning | the totals still include it (BE-04) |
| **statement of another period, no hint** | **WRONG (silent)** | 88 flags, owed €3,111.60 (BE-04) |
| **receipts export spanning 2 months** | **WRONG (silent)** | false missing_commission (BE-04) |
| **same statement uploaded twice** | **WRONG (silent)** | +38 duplicate_line, overpaid €2,068 (30 copies via the API: €54,576) (BE-01) |
| **header-only receipts export** | **WRONG (silent)** | 216 unknown_policy, overpaid €10,296 (BE-03) |
| **negative clawback line** | **WRONG (silent)** | +€17 "owed to broker" (BE-05) |
| **duplicated receipt row in export** | **WRONG (silent)** | false missing claim €3.50 (BE-10) |
| corrupt number `8O3,8l` (generic path) | **WRONG** | parsed as 83.8 and flagged premium_mismatch with delta €0 (BE-06) |

No mutation crashed: per-file isolation works.

## Findings (prioritised)

### High

**BE-01 | high | A re-uploaded statement turns every line into a duplicate, silently.** `core/pipeline.py:61`, `core/match.py:129-135`.
The same file under a second name (`... (1).csv`, a very common browser download artefact) adds 38 `duplicate_line`
flags, and the overpaid total goes from €187.92 to €2,068. No warning appears. Repro: `tests/audit/test_mutations_audit.py::test_mutation[duplicate_file]`.
Fix: in `reconcile()`, hash each statement's bytes and skip exact duplicates with a warning ("ficheiro repetido").
Also, when most of an insurer's lines in file B duplicate lines in file A, warn about a re-upload and don't count those lines.

**BE-02 | high | The receipts premium column depends on column order, so `Prémio Total` can become the commission base.** `core/tabular.py:22` (`map_header`: the first match wins).
If the management-system export puts `Prémio Total` (which includes taxes) before `Prémio Comercial`, every receipt
premium is about 11% too high. The result is 205 false `premium_mismatch` flags and owed €2,673.98 instead of €1,276.88, with no warning. FORMATS.md calls this column
a deliberate trap, but the code only avoids it because of the order. Repro: `test_mutation[reorder_receipts_cols]`.
Fix: rank premium headers (`comercial|simples|liquido` > plain `premio` > never `total|bruto`). If two premium
candidates remain, pick the best-ranked one and warn which column was used.

**BE-03 | high | A receipts export with no rows produces an "everything is a clawback" report.** `core/receipts.py:94`.
A header-only receipts file is accepted with 0 receipts. Every statement line becomes `unknown_policy`, the overpaid total is
€10,296.22, and no warning appears. Repro: `test_mutation[header_only_receipts]`. Fix: raise `ReceiptsError` when 0 receipts are
parsed. Also, when an insurer has statement lines but 0 receipts, warn and skip it rather than flag every line.

**BE-04 | high | The period is never enforced.** `core/pipeline.py:55,76-77`, `core/extract.py:185`.
(a) If the receipts export spans two months, the other month's receipts are flagged `missing_commission` (`receipts_two_months`).
(b) A statement for another month with no period in the filename or header text is reconciled silently: 88 flags, owed €3,111.60
(`other_period_new_ids`). The row dates show September, but nothing reads them.
(c) When the mismatch is detected, it is only a warning, and the bogus amounts still enter the headline.
Fix: filter receipts to the statement period per insurer. Derive the statement period from the majority of row dates
(Data Cobr./Dt Cobrança) as well as the header. On a mismatch, exclude that insurer from the totals and show a blocking
message per insurer.

**BE-05 | high | Negative (estorno/clawback) lines have the wrong sign.** `core/match.py:239` (`delta=-amt`).
An unmatched line with commission −€17.00 yields `unknown_policy` with delta **+€17.00 "owed to broker"**, which goes into the
"€ X a receber" headline and the insurer email. The same issue affects a `duplicate_line` with a negative amount. Repro:
`test_correctness_audit.py::test_clawback_line_sign`, `test_mutation[clawback_line]`. Fix: treat negative lines as a new kind,
`clawback`/`estorno`: match them to a receipt or a positive line (same receipt no.), never count them as owed, and show
them as information with delta 0 or the negative amount.

### Medium

**BE-06 | med | `parse_decimal` silently drops letters.** `core/normalize.py:84`. `"8O3,8l"`→83.8, `"12O,50"`→12.50,
`"1a2b3"`→123, `"n/d 5"`→5. An OCR or typing error becomes a plausible wrong number. Repro: `test_parse_decimal_rejects_garbage`,
`test_corrupt_cell_not_silently_parsed`. Fix: strip only known tokens (`€`, `EUR`, `%`, spaces, NBSP) and return `None`
if any other letter remains. The caller then warns.

**BE-07 | med | The generic parser drops half-readable rows without a warning, and no file is checked against its own TOTAL row.**
`core/extract.py:427` (`warnings=[]`). A dropped line becomes a false `missing_commission` (money claimed from the insurer).
Repro: `test_generic_rows_dropped_are_warned`. Fix: pass the real `warnings` list. In both parsers, read the TOTAL /
`Total do Extrato` / trailer row and warn when the sum of the extracted commissions differs by more than €0.01. This is the best
general safeguard against extraction errors.

**BE-08 | med | The statement's own ramo decides the agreed rate.** `core/match.py:111-114`. If the insurer labels a home
policy (20%) as auto (10%) and pays 10%, nothing is flagged. The broker's receipt LOB should take priority, and a LOB disagreement should
be shown as evidence. Repro: `test_agreed_rate_from_broker_receipt_lob`.

**BE-09 | med | The duplicate key for lines without a receipt number is (policy, premium, amount).** `core/match.py:135`. Two
legitimate monthly instalments of the same policy produce `duplicate_line` plus `missing_commission`. Repro:
`test_monthly_installments_without_receipt_number_not_duplicate`. Fix: flag a no-receipt-no. duplicate only after matching,
when there is no free receipt left for that policy.

**BE-10 | med | Duplicate rows in the receipts export are not detected.** `core/receipts.py:76`. Two concatenated exports produce a false
`missing_commission` (+€3.50 in the repro). Fix: dedupe on (insurer, receipt_number) and warn. Repro: `test_mutation[dup_receipt_in_export]`.

**BE-11 | med | Period detection takes the first `YYYY-MM` anywhere in the file.** `core/extract.py:185`. With the `Resumo` sheet
first, Norte Mútua's `Data de liquidação 2026-11-10` gives period 2026-11 and a false mismatch warning. Today the correct
period comes from data-row dates by accident. Fix: try labelled patterns first (`Período[: ]`, `referência`), then the majority
of row dates, then the filename. Repro: `test_second_sheet_first_period`.

**BE-12 | med | API request size is not bounded.** `api/main.py:68`. Starlette spools the whole multipart body before
`_read_limited` runs. A 60 MB part returned 200 with a warning (live uvicorn), and nothing stops a multi-GB body from
filling the disk. The handler can also hold 30×10 MB in RAM. Repro: `test_api_audit.py::test_oversized_request_rejected_early`.
Fix: add an ASGI middleware that rejects `Content-Length` > 50 MB (and counts streamed bytes), plus `client_max_body_size` at the
proxy or host.

**BE-13 | med | A 504 timeout doesn't stop the work.** `api/main.py:79`. `wait_for(to_thread(...))` returns 504, but the
thread keeps burning CPU. Repeated heavy uploads pile up in the default executor. Repro: `test_timeout_cancels_work`.
Fix: use a `ProcessPoolExecutor` per job with kill on timeout, or a bounded semaphore (for example 2 concurrent runs) plus cheap
pre-checks (pages, rows).

**BE-14 | med | The LLM extractor's safety rests only on the deterministic parsers failing first.** `core/extract.py:448-485`, `core/pipeline.py:40`.
(a) Document text is concatenated into the user turn with no delimiter or system prompt, so text in the PDF can instruct the model
(`test_llm_prompt_wraps_document` documents this).
(b) The output is not checked against the source: invented policies or €0 amounts are accepted (`test_llm_lines_must_exist_in_source_text`).
(c) A rate returned in points (`"10"`) is not normalised (`test_llm_rate_points_normalised`).
(d) Input is truncated at 150k chars without telling the user, so lines go missing and produce false claims.
(e) `allow_llm=True` is the default in `reconcile()`, so on a server with a key set, client data goes to Anthropic with no per-request consent.
Fix: use a system prompt and wrap the file in `<document>` tags. Keep a line only if its policy no. and amounts appear in the text. Use `resolve_rate`,
compare against the TOTAL row, and warn on truncation. Make the API take `allow_llm` (default False) from an explicit UI opt-in.

### Low

**BE-15 | low | `norm_lob` hot path.** `core/normalize.py:139`. It recomputes `norm_text` for every keyword on every call. A 12 MB CSV
takes 15 s (74 s under the profiler, 57 s of it inside `norm_lob`). Fix: precompile the keyword regexes once, and check `len(cand) <= 40`
before calling it.

**BE-16 | low | `/export/{run_id}` has no authentication and the run_id is predictable.** `core/pipeline.py:95`. The run_id is sha256(inputs)[:12],
so anyone holding the same files (for example the insurer, or anyone with the public demo) can fetch the CSV. All users share one in-memory store. Fix: use a
random uuid4 run_id (keep the content hash separately for determinism) and a per-session token.

**BE-17 | low | Flags with zero delta.** A `premium_mismatch` or `rate_mismatch` whose paid commission is exactly right is emitted with
delta €0.00 and severity `medium`. The `amount_mismatch` text prints `stated_rate × line_premium = expected`, but `expected` uses
the receipt premium and the agreed rate, so the arithmetic shown can be wrong. `core/match.py:310,334`. Fix: mark zero-delta flags as
informational (severity low) and print the actual formula.

**BE-18 | low | Tolerances apply per line, with no aggregate check.** Systematic under-payment of up to €0.02 per line, or a premium up to 1% off, is never
surfaced, and `net_claim` ≠ `expected_total − statement_total` by €0.01 in the demo. Fix: show a per-insurer "rounding
residual" line, and flag it if it exceeds about €1.

**BE-19 | low | FastAPI 422 responses echo uploaded content.** The validation error `input` contains the raw file bytes (client
data). `/docs` and `/openapi.json` are public. Repro: `test_validation_error_does_not_echo_file_content`. Fix: add a custom
`RequestValidationError` handler that omits `input`, and set `docs_url=None` in production.

**BE-20 | low | `log.exception` keeps full tracebacks.** `core/pipeline.py:69`, `core/extract.py:525,541`. A pydantic `ValidationError` message includes the
input values (client names), so personal data can reach `logs/app.log`. The rotating log has no retention statement. Fix: log the exception type,
file hash and row ref only, and document the retention in the README.

## What was verified OK
- Money: `money()` and `parse_decimal` never go through binary float (openpyxl floats via `repr`). HALF_UP everywhere,
  JSON serialises Decimal as strings. Tests: `test_half_up_rounding`, `test_float_from_xlsx_goes_through_repr`.
- Tolerances: amount €0.02 inclusive, premium 1% inclusive, rate 0.0005 inclusive, all consistent with SPEC wording
  ("beyond"). Tests: `test_*_edge*`.
- One discrepancy per matched line (premium > rate > amount). Delta always = receipt premium × agreed rate − paid. The sign
  convention is consistent across types and totals (except for negative lines, BE-05).
- Path traversal (`../../`, backslashes, NUL, emoji, `CON`), malformed multipart (400/422), JSON body (422), no CORS,
  temp dirs removed, 10 concurrent demo runs correct, `/export` traversal gives 404.
- Live uvicorn probes (port 8765, now stopped): 60 MB statement → 200 + warning, 60 MB receipts → 413, 31 statements → 413,
  30 copies of one statement → 200 with €54,576 "overpaid" (BE-01).
- Coverage: core+api 91% (`pytest --cov=core --cov=api`). Lowest: `core/receipts.py` 81%, `api/main.py` 84% (rates upload
  path untested), `core/normalize.py` 86%.

## Recommended order of fixes (demo is on 30 Nov)
1. BE-01, BE-03 (cheap guards in `pipeline.reconcile`) and BE-02 (premium header ranking). Each is under 30 lines and removes the most
   embarrassing live-demo failure modes (a judge re-uploads a file, or uploads a different export).
2. BE-07 TOTAL-row check: one generic safeguard that catches most future extraction bugs.
3. BE-05 negative lines, BE-04 period filter.
4. The rest before any real broker data is used.
