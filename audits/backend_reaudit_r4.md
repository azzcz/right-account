# Backend re-audit, round 4: Right Account, after fix round 3 (007e814, 0160ee1, 4bb713c)

Auditor: backend-auditor, 2026-11-26. I verified the fixes independently.

`pytest -q` now gives 246 passed and 3 xfailed (strict, tagged `BE-R4-NN`, in `tests/audit/test_reaudit_r4.py`).

## Scores (bar: 8.5)

| Area | R1 | R2 | R3 | **R4** | Meets bar? |
|---|---|---|---|---|---|
| Correctness | 6 | 8.0 | 8.0 | **8.5** | yes |
| Robustness | 5 | 8.0 | 8.0 | **8.5** | yes |
| Security / GDPR | 7 | 8.5 | 9.0 | **9.0** | yes |
| Code quality / reliability | 7.5 | 8.0 | 8.5 | **8.5** | yes |
| Performance | 8 | 9.0 | 9.0 | **9.0** | yes |

**No blockers.** Neither remaining finding produces a false claim in the insurer email or a wrong net amount (BE-R4-01 under-claims, with a warning). Both are recommended fixes before real broker data is used.

## BE-R3 fixes: verified

| ID | Verdict | Evidence |
|---|---|---|
| BE-R3-01 two-month export | **fixed** for passes 1–3 | Candidate lists are sorted in-period first. `r3_two_month_export_twins` gives the same headline. Pass 4 gap: BE-R4-02 |
| BE-R3-02 acerto | **fixed** | GT-09 plus the −€36 acerto nets to the amount due, with no flag |
| BE-R3-03 pay and reverse, uncollected | **fixed** | Same headline plus a "paid and reversed — no effect" note |
| BE-R3-04 refund pair | **fixed** | No zero-delta flag |

**Test changes by the builder:** only the 4 strict markers were removed. The assertions are unchanged.

**Full harness:** 45 earlier mutations give 35 same, 7 warning, 2 correct (exact, from the `EXPECTED` table) and 1 InputError. There are 0 WRONG and 0 crashes.

**Concurrency** (live uvicorn, 10 parallel × 3 rounds): **30/30 × 200**, owed €1,276.88 every time, max latency 8.0 s (the first round includes forkserver warm-up). No tracebacks or warnings in the server log. A 25 MB upload still returns 413.

## Netting diff review: edge cases probed

| Edge case | Probe | Result |
|---|---|---|
| 3+ lines per receipt (pay, reverse, re-pay) | `r4_three_lines_pay_reverse_repay` | PASS: same headline |
| Two identical payments + one reversal | `test_r4_two_identical_plus_one_reverse_nets_to_one_payment` | PASS: nets to one payment, no flag |
| Net crosses zero (+82.92, −100 on a collected receipt) | `r4_net_crosses_zero` | PASS: owed +€100.00 (due 82.92 − paid −17.08), email shows estorno, net paid and due |
| Tolerance boundary: residual €0.02 | `r4_acerto_leaves_2_cents` | PASS: no flag |
| Tolerance boundary: residual €0.03 | `r4_acerto_leaves_3_cents` | PASS: one −€0.03 flag |
| Netting across insurers | `test_r4_netting_never_crosses_insurers` | PASS: the key is (insurer, receipt no.); the other insurer's estorno stays separate (informational) |
| **Reversal line without a receipt no.** | `r4_reverse_without_receipt_no` | **MISS** (BE-R4-01) |
| **Reversal written with a leading zero (`011459661`)** | `r4_reverse_receipt_leading_zero` | **MISS** (BE-R4-01) |
| **Two-month export + premium-mismatched line without a receipt no.** | `r4_twins_premium_mismatch_no_recno` vs its one-month control | **WRONG labels** (BE-R4-02) |

## Findings

**BE-R4-01 | med | Some reversals are not netted with the paid line.** `core/match.py` `_net_per_receipt`.
The netting key is the raw upper-cased receipt number, and lines without a receipt number are never netted. So in these two cases:
- an estorno line that omits the receipt number, or
- one that writes it with a leading zero,

the reversal stays a separate negative line. The receipt is already used by the paid line, so the reversal becomes "estorno de −82,92 € sem recibo correspondente — não entra no valor a receber". The broker under-claims €82.92. The warning is factually wrong (the policy *has* a collected receipt), though it is visible.
Fix:
1. Key the netting groups on `norm_policy(receipt_number)`, as pass 1 already does with `by_recno_norm`.
2. Attach a negative line without a receipt number to a group on the same (insurer, normalised policy) when exactly one group exists for that policy.
3. Otherwise keep it informational, but change the text to "sem n.º de recibo — confirme a que recibo corresponde".

Repro: `test_r4_reversal_netted_by_policy_or_normalised_receipt[...]`.

**BE-R4-02 | low-med | Pass 4 counts other-month receipts.** `core/match.py` pass 4.
Pass 4 pairs a line only when there is exactly one open receipt on the normalised policy, and it counts receipts from other months. With a two-month export there are two candidates. A line without a receipt number whose premium is more than 1% off then becomes `unknown_policy` −€36.25 plus `missing_commission` +€36.25, instead of a single `premium_mismatch`. The net is the same, but the gross amounts and the email labels are wrong.
Fix: `cands_in = [i for i in cands if not other_period(receipts[i])]`. Pair with it when `len(cands_in) == 1`, and only fall back to all candidates when `cands_in` is empty.
Repro: `test_r4_pass4_prefers_in_period_receipt`.

**Notes (not scored, low):**
- Two *different* positive amounts on one receipt (for example a double payment with a 1-cent difference) are netted and reported as `amount_mismatch`, not `duplicate_line`. The delta is right; only the label differs.
- The zero-delta `premium_mismatch` from BE-17 is still emitted, as seen in the one-month control mutation.

## Summary
All five dimensions now meet 8.5. Before using real broker data, fix BE-R4-01 (a few lines in `_net_per_receipt`) and BE-R4-02 (one line in pass 4). Each fix has a strict xfail; when it XPASSes, remove the marker.
