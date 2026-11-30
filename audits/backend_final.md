# Backend final verification: Right Account (after 9103166)

Auditor: backend-auditor, 2026-11-26. I verified each item independently.

## Result
- `pytest -q` gives **249 passed, 1 xfailed** (strict, BE-F-01).
- Mutation harness: **53 mutations, 0 WRONG, 0 crashes** (35 same, 7 warning, 7 correct, 1 clean InputError).

| Area | R1 | R2 | R3 | R4 | **Final** |
|---|---|---|---|---|---|
| Correctness | 6 | 8.0 | 8.0 | 8.5 | **8.5** |
| Robustness | 5 | 8.0 | 8.0 | 8.5 | **8.5** |
| Security / GDPR | 7 | 8.5 | 9.0 | 9.0 | **9.0** |
| Code quality / reliability | 7.5 | 8.0 | 8.5 | 8.5 | **8.5** |
| Performance | 8 | 9.0 | 9.0 | 9.0 | **9.0** |

All five dimensions meet the ≥8.5 bar.

## Fixes verified

| ID | Verdict | Evidence |
|---|---|---|
| BE-R4-01 | **fixed** | Receipt numbers are netted on `norm_policy`. A receipt-less reversal with the same \|premium\| attaches to its receipt group. `r4_reverse_without_receipt_no` and `r4_reverse_receipt_leading_zero` both give +€82.92 "estorno indevido", with consistent email text: estorno 82,92, paid 0,00, due 82,92 |
| BE-R4-02 | **fixed** | In pass 4, in-period candidates take precedence over other-month twins. `r4_twins_premium_mismatch_no_recno` now gives the same headline and flags as its one-month control |

The builder's test change only removed the two strict markers; the assertions are unchanged.

## EXPECTED table: each row derived independently

The `correct` class is used only on an exact (owed, overpaid, n) match. Anything else still falls to WRONG. None of these rows masks a money error.

| Row | My derivation | Table | OK |
|---|---|---|---|
| `r4_net_crosses_zero` | Due 82.92 − net paid (82.92 − 100) = +100.00 → owed 1,376.88, overpaid 187.92, +1 flag = 16 | same | yes |
| `r4_acerto_leaves_2_cents` | GT-09: 184.20 − 35.98 = 148.22 vs 148.20 due, residual 0.02 ≤ tolerance → GT-09's −36 disappears: overpaid 151.92, 14 flags | same | yes |
| `r4_acerto_leaves_3_cents` | 148.23 vs 148.20 → −0.03 replaces −36.00: overpaid 151.95, 15 flags | same | yes |
| `r4_reverse_without_receipt_no` | Collected receipt paid and fully reversed → +82.92: owed 1,359.80, 16 flags | same | yes |
| `r4_reverse_receipt_leading_zero` | Same as above (`011459661` = `11459661`) | same | yes |
| `r4_twins_premium_mismatch_single_month` | N-03 premium +5% with the commission unchanged → commission paid = due (36.25) → `premium_mismatch` with **delta €0.00** → 16 flags, totals unchanged | same | yes. **Caveat:** this row encodes the open BE-17 behaviour (a zero-delta flag counted as an issue). When BE-17 is fixed, update this row to n=15 |

## New finding (low, not a blocker)

**BE-F-01 | low-med | A receipt-less reversal with a different premium is still attached and claimed.** `core/match.py` `_net_per_receipt`, rule `pick = same_prem if len(same_prem) == 1 else (cands if len(cands) == 1 else [])`.
The case: a −€40 reversal with premium −250 (the October receipt is 518.26), dated September, and no receipt number. It is attached to the only October receipt group on the policy and claimed as "estorno indevido, solicitamos a reposição de 40,00 €" with no warning. Which receipt the reversal belongs to is ambiguous (for example, a previous month's receipt on a monthly policy), so a confident claim to the insurer is not justified. Before the fix it was informational.
Fix: attach only when `len(same_prem) == 1`. Otherwise keep it informational with the text "estorno sem n.º de recibo — confirme a que recibo corresponde".
Repro: `tests/audit/test_reaudit_r4.py::test_f_loose_reversal_with_other_premium_not_claimed` (strict xfail).

**Still open, low:** BE-17 (zero-delta flags), BE-18 (aggregate rounding residual), B-03 (`/export` has no authentication; the run_id is random).
