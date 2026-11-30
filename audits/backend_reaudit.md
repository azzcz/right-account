# Backend re-audit: Right Account, after the fix round (6df2466..47605eb)

Auditor: backend-auditor, 2026-11-26. I verified the fixes independently rather than relying on the builder's report.

**What the builder claimed and what I found**
- 182 tests pass: confirmed.
- 0 xfails: confirmed. The builder removed my strict markers, and every test whose marker was removed now passes.
- 0 silent-wrong cases in the round-1 harness: confirmed. All 25 round-1 mutations now give either the same headline, a clear warning, or a clean InputError. Command: `python -m tests.audit.mutations`.

The builder also edited three of my round-1 LLM tests. Each edit made the fake document text contain the values (the new source-trace rule requires that) or asserted the new prompt wrapping. These are legitimate changes, not weakened tests.

**Now:** `pytest -q` gives 203 passed and 8 xfailed (strict, tagged `BE-R-NN`) in `tests/audit/test_reaudit.py`. Coverage of core+api is 91%.

## Scores (bar: 8.5)

| Area | Round 1 | Now | Meets bar? |
|---|---|---|---|
| Correctness | 6 | **8.0** | no: BE-R-01, BE-R-03 |
| Robustness | 5 | **8.0** | no: BE-R-02 (and BE-R-01) |
| Security / GDPR | 7 | **8.5** | yes |
| Code quality / reliability | 7.5 | **8.0** | no: BE-R-04 |
| Performance | 8 | **9.0** | yes |

## Round-1 fixes: verified

| ID | Verdict | How I checked |
|---|---|---|
| BE-01 duplicate file | fixed | Hash dedupe works, and the same statement in a different format (CSV + XLSX) is also caught by receipt overlap (`r_same_statement_other_format`) |
| BE-02 premium column | fixed | Premium column is chosen by meaning, not position; `reorder_receipts_cols` gives the same headline |
| BE-03 empty receipts | fixed | InputError |
| BE-04 period | fixed, but see BE-R-01 | Per-insurer period filter; a September statement against October receipts blocks that insurer with a warning |
| BE-05 clawback sign | fixed for unmatched negatives | Delta 0 plus a warning. Matched negatives: see BE-R-03 |
| BE-06 letters in numbers | fixed | Residual: BE-R-06 |
| BE-07 TOTAL check, unreadable rows | fixed | `r_total_row_disagrees` is warned |
| BE-08 LOB, BE-09 monthly instalments, BE-10 duplicate receipts, BE-11 period label | fixed | Unit tests and mutations |
| BE-12 size cap | fixed | Live: 25 MB → 413. Chunked uploads: BE-R-05 |
| BE-13 kill on timeout | fixed, but introduced BE-R-04 | |
| BE-14 LLM | fixed | System prompt, `<document>` wrapping, source-trace check, `resolve_rate`, truncation warning, opt-in Form field (an invalid value gives a clean 422) |
| BE-15 perf | fixed | 12 MB in 3.0 s (was 15 s) |
| BE-16 run_id | fixed | uuid4 run_id |
| BE-19 422 echo | fixed | No echo; docs hidden with `CC_ENV=production`, which is set in the Procfile and railway.json |
| BE-20 logging | fixed | Type-only messages |

## New adversarial mutations (round 2): 12 new

| Mutation | Result |
|---|---|
| `r_mixed_periods_in_statement` (1/3 of the lines dated September) | PASS: same result |
| `r_unicode_long_names` (NFD accents, emoji, 400-char name, U+2011 hyphen in a policy no.) | PASS: same result |
| `r_same_ids_across_insurers` (Tejo receipt reuses an Algarve policy and receipt no.) | PASS: same result |
| `r_split_statement_two_files` (one insurer, 2 files, disjoint receipts) | PASS: same result |
| `r_receipts_iso_dates_no_period` (no Período column, ISO dates) | PASS: same result |
| `r_same_statement_other_format` (CSV + XLSX of the same statement) | PASS: skipped with a warning |
| `r_total_row_disagrees` (TOTAL is €100 higher) | PASS: warned |
| `r_zero_rate_line` (paid at 0%) | PASS: rate_mismatch, +€82.92 (correct) |
| half-cent rounding trap (100.05 × 10% = 10.005) | PASS: HALF_UP gives 10.01; the insurer's 10.00 is within tolerance |
| **`r_late_receipts`** (collected 30/09, paid on the October statement) | **WRONG: 2 × unknown_policy "likely clawback", overpaid +€42.50** (BE-R-01) |
| **`r_two_insurers_one_file`** (combined CSV with a Seguradora column) | **WRONG: all 80 lines attributed to Tejo; Algarve lines become clawbacks (+€1,880 overpaid)** (BE-R-02) |
| **`r_negative_premium_matched`** (estorno of a collected receipt) | **Contradictory: delta +€82.92 owed, but the text says "paid twice in the insurer's favour"** (BE-R-03) |
| `r_correction_statement` (3-line rectificativo overlapping the main statement) | Ignored as a duplicate, with a warning (BE-R-07, low) |

## API re-probe (live uvicorn :8765, now stopped)

| Probe | Result |
|---|---|
| 25 MB request with Content-Length | 413 with a clear message |
| 30 MB chunked request | 400 "There was an error parsing the body" (BE-R-05) |
| 422 responses | No input echo |
| Invalid `allow_llm` | Clean 422 |
| Unreadable receipts | 422 with a user-facing message, no stack trace |
| Temp dirs | Cleaned |
| Orphan child processes | None |
| **Concurrency: 20 parallel calls (12 demo + 8 uploads)** | **2 × 504 after 63 s.** Over a further 48 + 32 demo runs, 3 and 1 more were 504 (about 5%) |

The 504s are caused by the fork. A `py-spy dump` of a stuck child shows it blocked in `RotatingFileHandler.shouldRollover` → `parse_receipts` (core/receipts.py:106) inside the forked child. The parent was multi-threaded (asyncio to_thread workers plus the event loop) and another thread held the log stream's buffer lock at fork time. Python only re-initialises the *handler* locks after a fork, not the `BufferedWriter` lock. The B-07 concern is real (BE-R-04).

## Diff review: bugs introduced or left by the fix round

**BE-R-01 | high | The period filter turns timing differences into false clawbacks.** `core/pipeline.py` period guard (the `kept_receipts` loop).
Out-of-period receipts are removed *before* matching. A receipt the broker collected on 30/09 and the insurer paid in October (very common at month end) becomes `unknown_policy` "commission paid without collection, likely clawback". That claim then goes into the insurer email. The only signal is a generic "2 receipts of 2026-09 excluded" warning.
Fix: match against all receipts. Apply the period filter only to the *unmatched* receipts (so other-month receipts are never claimed as missing). Report matched out-of-period receipts as information ("paid in a different month").
Test: `test_r_late_receipts_not_flagged`.

**BE-R-02 | high | Files that hold more than one insurer are attributed to one insurer.** `core/extract.py` `extract_statement` / `rows_to_lines`.
The header mapping finds a `Seguradora` column (the `insurer` field), but `rows_to_lines` ignores it. `detect_insurer` picks the longest insurer name in the text. A consolidated file therefore books Algarve's 38 lines as Tejo `unknown_policy`: overpaid +€1,880, an email to Tejo about Algarve policies, and Algarve's receipts "not verified".
Fix: when an insurer column is mapped, set `CommissionLine.insurer` per row (canonicalised via the rates table or receipts) and group by it. If the values are unknown, warn and refuse rather than guess.
Test: `test_r_two_insurers_one_file_split_by_column`.

**BE-R-03 | med | Negative lines on collected receipts get contradictory text.** `core/match.py` duplicate branch (the receipt-number `dkey` path) and premium_mismatch.
A positive line plus a matching estorno line produces `duplicate_line` with delta **+€82.92** (owed to the broker, per the builder's decision). The explanation still says "comissão de -82,92 € paga em duplicado (a favor da seguradora)", and that sentence is copied into the insurer email. A lone negative line on a collected receipt becomes `premium_mismatch` with delta +20 (10 due + 10 reversed). That arithmetic is defensible but mislabelled.
Fix: use a separate `clawback`/estorno explanation branch: "Estorno de X € num recibo que consta como cobrado — pedimos a reposição", with delta = −amt. Also mark `is_clawback=True` (it is currently False on this path).
Test: `test_r_negative_line_on_collected_receipt_explained_consistently`.

**BE-R-04 | high (demo reliability) | `fork()` from the threaded server deadlocks about 5% of concurrent runs.** `api/main.py` `_run_killable`.
Each deadlock gives a 504 after 60 s. pytest also prints the DeprecationWarning "multi-threaded, use of fork() may lead to deadlocks". On macOS, `get_context("fork")` exists, so the documented fallback never triggers there.
Fix: create a module-level `_MP_CTX = mp.get_context("forkserver")` (or "spawn") with `set_forkserver_preload(["core.pipeline"])`, and pass only picklable, module-level callables (`reconcile`, `reconcile_demo` already are). Keep the kill on timeout. Alternatively, a `ProcessPoolExecutor(mp_context=forkserver, max_tasks_per_child=1)` whose worker is terminated on timeout.
Test: `test_r_killable_runs_do_not_fork_threaded_server`.

**BE-R-05 | low | An oversized chunked upload returns 400, not 413.** `api/main.py` BodySizeLimit. Starlette's form parser catches `_TooLarge` and turns it into "There was an error parsing the body". The request is still rejected, but the user gets a misleading message.
Fix: record the overflow in `scope["state"]` and convert it to 413 in an exception handler, or end the stream (return `http.disconnect`) instead of raising.
Test: `test_r_chunked_oversize_is_413`.

**BE-R-06 | low | `parse_decimal` still accepts malformed grouping.** `core/normalize.py`. `"12.5.3"` → 1253, `"1.23.456,7"` → 123456.7, `"--5"` → 5.
Fix: require thousands groups of exactly 3 digits (`^\d{1,3}([.,  ]\d{3})*([.,]\d+)?$`) and reject more than one sign.
Test: `test_r_parse_decimal_rejects_malformed_grouping`.

**BE-R-07 | low | A correction statement (rectificativo) that overlaps the main statement is dropped as a duplicate.** `core/pipeline.py` receipt-overlap rule (≥50%). There is a warning, but genuine adjustments are lost.
Fix: only treat a file as a duplicate when the overlapping lines are also equal in amount. Otherwise warn that it "looks like a correction statement" and process it with dedupe per line.

**Still open from round 1 (low):** BE-17 (zero-delta flags have severity medium) and BE-18 (no aggregate rounding residual). `/export` has no authentication; the run_id is now random (48 bits) and that is acceptable for the demo (B-03).

## Changes needed to reach ≥8.5

1. **Code quality / reliability → 8.5:** BE-R-04 (forkserver/spawn context). This is the only change needed for that dimension, and it is also the main live-demo risk.
2. **Correctness → 8.5:** BE-R-01 (match first, period-filter only unmatched receipts) and BE-R-03 (estorno explanation and email text).
3. **Robustness → 8.5:** BE-R-02 (split by the insurer column), plus BE-R-01.
4. Nice to have: BE-R-05, BE-R-06, BE-R-07.

Each fix has a strict xfail in `tests/audit/test_reaudit.py`. When it XPASSes, remove the marker.
