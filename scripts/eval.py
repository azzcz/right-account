"""Score the reconciliation of data/raw against data/expected/ground_truth.json.

Prints precision/recall per discrepancy type, € error totals, and whether noise cases were (wrongly) flagged.
Exit code 0 only if recall = precision = 100% for every type, every delta matches to the cent and no noise is flagged.
"""
from __future__ import annotations

import json
import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.models import DISCREPANCY_TYPES  # noqa: E402
from core.normalize import norm_insurer, norm_policy  # noqa: E402
from core.pipeline import reconcile_demo  # noqa: E402

GT_PATH = ROOT / "data" / "expected" / "ground_truth.json"


def key(insurer: str, policy: str, receipt: str | None) -> tuple:
    return (norm_insurer(insurer), norm_policy(policy), (receipt or "").strip().upper())


def evaluate(result=None, gt: dict | None = None) -> dict:
    gt = gt or json.loads(GT_PATH.read_text(encoding="utf-8"))
    result = result or reconcile_demo()
    preds = result.discrepancies

    def match(e, d) -> bool:
        if d.type != e["type"] or norm_insurer(d.insurer) != norm_insurer(e["insurer"]):
            return False
        if e.get("receipt_number") and d.receipt_number:
            return d.receipt_number.strip().upper() == str(e["receipt_number"]).strip().upper()
        return norm_policy(d.policy_number) == norm_policy(e["policy_number"])

    used: set[int] = set()
    per_type = {t: {"tp": 0, "fp": 0, "fn": 0} for t in DISCREPANCY_TYPES}
    delta_errors = []
    missed = []
    for e in gt["errors"]:
        hit = next((i for i, d in enumerate(preds) if i not in used and match(e, d)), None)
        if hit is None:
            per_type[e["type"]]["fn"] += 1
            missed.append(e)
            continue
        used.add(hit)
        per_type[e["type"]]["tp"] += 1
        exp = Decimal(str(e["expected_delta_eur"]))
        if preds[hit].delta != exp:
            delta_errors.append((e["id"], str(exp), str(preds[hit].delta)))
    false_pos = [d for i, d in enumerate(preds) if i not in used]
    for d in false_pos:
        per_type[d.type]["fp"] += 1

    # noise cases must not appear among discrepancies
    noise_flagged = []
    for n in gt.get("noise_cases", []):
        recs = [r for r in str(n.get("receipt_number", "")).split("|") if r]
        pols = {norm_policy(n.get("receipt_policy_number")), norm_policy(n.get("statement_policy_number"))}
        for d in preds:
            if norm_insurer(d.insurer) != norm_insurer(n["insurer"]):
                continue
            if (d.receipt_number and d.receipt_number in recs) or norm_policy(d.policy_number) in pols:
                noise_flagged.append((n["id"], d.type, d.policy_number))

    rows = {}
    for t, c in per_type.items():
        tp, fp, fn = c["tp"], c["fp"], c["fn"]
        rows[t] = {
            **c,
            "precision": tp / (tp + fp) if (tp + fp) else 1.0,
            "recall": tp / (tp + fn) if (tp + fn) else 1.0,
        }
    gt_owed = Decimal(gt["summary"]["total_owed_to_broker"])
    gt_over = Decimal(gt["summary"]["total_overpaid_by_insurer"])
    out = {
        "per_type": rows,
        "tp": sum(c["tp"] for c in per_type.values()),
        "fp": len(false_pos),
        "fn": len(missed),
        "owed_pred": str(result.totals.owed_to_broker),
        "owed_gt": str(gt_owed),
        "overpaid_pred": str(result.totals.overpaid_by_insurer),
        "overpaid_gt": str(gt_over),
        "owed_abs_error": str(abs(result.totals.owed_to_broker - gt_owed)),
        "overpaid_abs_error": str(abs(result.totals.overpaid_by_insurer - gt_over)),
        "delta_errors": delta_errors,
        "missed": [m["id"] for m in missed],
        "false_positives": [(d.type, d.insurer, d.policy_number, d.receipt_number, str(d.delta)) for d in false_pos],
        "noise_flagged": noise_flagged,
        "noise_total": len(gt.get("noise_cases", [])),
        "warnings": result.warnings,
        "timing_ms": result.timings_ms.total,
    }
    out["passed"] = (out["fp"] == 0 and out["fn"] == 0 and not delta_errors and not noise_flagged
                     and out["owed_abs_error"] == "0.00" and out["overpaid_abs_error"] == "0.00")
    return out


def main() -> int:
    r = evaluate()
    print(f"{'type':<20}{'TP':>4}{'FP':>4}{'FN':>4}{'precision':>11}{'recall':>9}")
    for t, c in r["per_type"].items():
        print(f"{t:<20}{c['tp']:>4}{c['fp']:>4}{c['fn']:>4}{c['precision']:>10.0%}{c['recall']:>9.0%}")
    tp, fp, fn = r["tp"], r["fp"], r["fn"]
    print(f"{'ALL':<20}{tp:>4}{fp:>4}{fn:>4}{(tp / (tp + fp) if tp + fp else 1):>10.0%}{(tp / (tp + fn) if tp + fn else 1):>9.0%}")
    print(f"\nOwed to broker:   predicted {r['owed_pred']} € vs truth {r['owed_gt']} € (abs error {r['owed_abs_error']} €)")
    print(f"Overpaid by ins.: predicted {r['overpaid_pred']} € vs truth {r['overpaid_gt']} € (abs error {r['overpaid_abs_error']} €)")
    print(f"Per-item delta mismatches: {r['delta_errors'] or 'none'}")
    print(f"Noise cases flagged: {len(r['noise_flagged'])}/{r['noise_total']} {r['noise_flagged'] or ''}")
    if r["missed"]:
        print("Missed:", r["missed"])
    if r["false_positives"]:
        print("False positives:", *r["false_positives"], sep="\n  ")
    if r["warnings"]:
        print("Warnings:", *r["warnings"], sep="\n  ")
    print(f"Processing time: {r['timing_ms']:.0f} ms")
    print("\nRESULT:", "PASS" if r["passed"] else "FAIL")
    return 0 if r["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
