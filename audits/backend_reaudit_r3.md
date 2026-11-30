# Backend re-audit, round 3: Right Account, after fix round 2 (ec35434..c531be2)

Auditor: backend-auditor, 2026-11-26. I verified every fix independently.

`pytest -q` now gives 227 passed and 4 xfailed (strict, tagged `BE-R3-NN`, in `tests/audit/test_reaudit_r3.py`). pytest no longer prints the fork DeprecationWarning.

## Scores (bar: 8.5)

| Area | R1 | R2 | R3 | Meets bar? |
|---|---|---|---|---|
| Correctness | 6 | 8.0 | **8.0** | no: BE-R3-01..04 |
| Robustness | 5 | 8.0 | **8.0** | no: BE-R3-01 (silent wrong answer on a two-month receipts export) |
| Security / GDPR | 7 | 8.5 | **9.0** | yes |
| Code quality / reliability | 7.5 | 8.0 | **8.5** | yes |
| Performance | 8 | 9.0 | **9.0** | yes |

## BE-R fixes: verified

| ID | Verdict | Evidence |
|---|---|---|
| BE-R-01 late receipts | **fixed**, but introduced BE-R3-01 | `r_late_receipts` gives the same headline plus a "paid in another month — normal" note |
| BE-R-02 two insurers in one file | **fixed** | `r_two_insurers_one_file` gives the same headline. Unknown names (`ALG`, `TEJO`) are dropped loudly, with no claims (`r3_combined_file_abbrev_names`) |
| BE-R-03 estorno text | **fixed for that case** | "Estorno indevido" flag with a consistent email. The same netting gap shows up in 3 other negative-line cases (BE-R3-02..04) |
| BE-R-04 fork deadlock | **fixed** | Workers come from a forkserver with core preloaded. Live uvicorn, 10 parallel × 5 rounds: **50/50 × 200**, owed €1,276.88 every time, max latency 4.6 s. 20 mixed demo+upload: 20/20 × 200. No DeprecationWarning. Only the forkserver and resource_tracker remain as children |
| BE-R-05 chunked 413 | **fixed** | Live: 30 MB chunked → 413 with the size message; the next request is fine |
| BE-R-06 number grouping | **fixed** | `12.5.3`, `--5` and `1.23.456,7` → None |
| BE-R-07 correction statement | **fixed for identical lines**, but see BE-R3-02 | A file of identical lines is still skipped as a duplicate. Changed lines are now kept |

### Scrutiny of the two tests the builder changed

1. **`test_timeout_cancels_work` (now uses a module-level `slow_job`).** It is *weaker* than before. The job writes its marker after 1 s, and the test checks 1.5 s after the 504. If a spawn/forkserver worker took more than about 1.5 s to start, the marker would not exist yet even if the kill failed. The test also cannot tell "killed" from "never started".
   I added `test_timeout_kills_a_started_child`. The job writes a `started` file with its pid, sleeps 4 s, then writes `done`. The test sets a 3 s timeout, waits 5 s more, and asserts that `started` exists, `done` does not, and the pid is gone. **It passes, so the kill is proven.** Keep both tests.
2. **The `EXPECTED` table in `mutations.py`.** It contains only `r_zero_rate_line` and `r_negative_premium_matched`, both at (€1,359.80, €187.92, 16). I derived those values myself in round 2: +€82.92 for paid-at-0%, and +€82.92 for reversing a collected receipt. A mutation is classified `correct` only on an **exact** headline match. Anything else still falls through to same/warning/WRONG, and `test_r_expected_changes_are_exact` asserts both values. **It hides nothing.**

## Harness

| Set | Result |
|---|---|
| Round-1 mutations (25) | all same / warning / clean InputError (re-run) |
| Round-2 mutations (13) | all same or `correct` (2) |
| **Round-3 new mutations (6)** | **2 graceful, 4 wrong** (below) |

| R3 mutation | Result |
|---|---|
| `r3_xlsx_formulas_no_cache` (Comissão = formulas, no cached values) | PASS, graceful: file refused with a warning; Tejo not reconciled; no claims |
| `r3_combined_file_abbrev_names` (`ALG`/`TEJO` in the Seguradora column) | PASS, graceful: 80 lines dropped with 2 warnings; no claims |
| **`r3_two_month_export_twins`** (export covers Sep + Oct; Sep twins listed first) | **WRONG, silent: 3 false `missing_commission`, owed +€149.17.** The only warning says "3 receipts from another month paid on this statement — normal" (BE-R3-01) |
| **`r3_correction_acerto_line`** (rectificativo line −€36 fixing GT-09's overpayment) | **WRONG: "Estorno indevido" +€36 — the email asks for the €36 back**, alongside GT-09's −€36 (BE-R3-02) |
| **`r3_pay_and_reverse_uncollected`** (+17 and −17 on a receipt the broker never collected) | **WRONG: +€17 "cobrado por nós… solicitamos a reposição" and −€17 "não temos registo da cobrança"** in the same email (BE-R3-03) |
| **`r3_negative_receipt_and_line`** (refund receipt −€200 and its −€17 line) | **WRONG: amount_mismatch with delta €0.00** ("−17 não corresponde a −17") (BE-R3-04) |

## Findings

**BE-R3-01 | high | A two-month receipts export makes in-period receipts look missing.** `core/match.py` passes 2–4 (`first_free` over `by_policy*`). This is a regression from the BE-R-01 fix, which now matches against all receipts.
For statement lines without a receipt number (the noise cases N-01..N-03), `first_free` takes the first open receipt on the policy. In this mutation that is the September twin. The October receipt is then left unmatched and claimed as `missing_commission` (+€149.17). The note "paid in another month — normal" makes the result look trustworthy. Brokers routinely export a date range, so this is likely in real use.
Fix: in passes 2–4, order the candidates in-period first (`sorted(cands, key=other_period)`). Only fall back to another month when no in-period receipt fits. Repro: `test_r3_two_month_export_prefers_in_period_receipts`.

**BE-R3-02 | med-high | A correcting estorno line is treated as an unjustified clawback.** `core/match.py` duplicate branch → `_clawback_collected`.
Any negative line on a receipt already paid in the statement is called "estorno indevido" with delta = −amt. That ignores what was *due*. The insurer's −€36 acerto brings GT-09 from €184.20 paid to €148.20, which is exactly the amount due, yet the email asks for €36 back.
Fix: **net all statement lines per (insurer, receipt_number) before comparing with expected**. Sum the commissions, keep the evidence of every line, and emit one discrepancy on the net (delta = expected − Σpaid). Use "estorno indevido" only when Σpaid < expected *because of* a negative line. Repro: `test_r3_acerto_line_settles_the_receipt`.

**BE-R3-03 | med | Pay-and-reverse of an uncollected receipt produces a contradictory email.** This has the same root cause as BE-R3-02.
The +17 becomes `unknown_policy` −17. The −17 becomes "estorno indevido num recibo cobrado por nós" +17, but no receipt was collected. The net is 0 but the gross headline is inflated by +€17 on each side, and the email both asks for reinstatement and asks the insurer to confirm the collection.
Fix: with per-receipt netting, Σpaid = 0 and there is no receipt, so produce no claim (at most an informational note). `_clawback_collected` must never be used when no receipt was matched. Repro: `test_r3_pay_and_reverse_uncollected_nets_to_nothing`.

**BE-R3-04 | low-med | A refund receipt plus its matching negative line is flagged with delta €0.00.** `core/match.py` matched-negative branch.
A negative line matched to a negative receipt goes to `_clawback_collected` with delta 0. It is labelled amount_mismatch and listed as an issue.
Fix: skip any flag with |delta| ≤ AMOUNT_TOL when premium, rate and amount are consistent (here: −200 × 8.5% = −17). More generally, never emit a money flag with delta 0 (see also BE-17). Repro: `test_r3_negative_receipt_and_line_consistent`.

**Diff review: no other regressions found.**
- The per-line insurer canonicalisation keeps the old single-insurer behaviour (all 38 earlier mutations pass).
- The BodySizeLimit rewrite no longer raises through Starlette. `_run_killable` handles `EOFError` (child died) as a 500.
- The forkserver preload includes `core.pipeline`. The spawn fallback is used where forkserver is unavailable (macOS default and Windows).
- Low notes, not blockers: `_MP_CTX` is chosen at import time, so `CC_MP_START` must be set before the import. A lone negative line matched to a positive receipt still claims delta = expected + |estorno| (for example +20 on a 10 commission). Per-receipt netting (BE-R3-02) fixes that wording too.

## Changes needed to reach ≥8.5

1. **BE-R3-01**: in-period-first candidate ordering in match passes 2–4 (a few lines). This alone lifts robustness to 8.5.
2. **BE-R3-02/03/04**: net statement lines per receipt before comparing. Remove the per-line `_clawback_collected` paths, keep "estorno indevido" only for a net shortfall caused by a negative line, and drop zero-delta money flags. This lifts correctness to 8.5–9.

Each fix has a strict xfail in `tests/audit/test_reaudit_r3.py`. When it XPASSes, remove the marker. Re-run `python -m tests.audit.mutations`: every row must be same / warning / correct / input_err.
