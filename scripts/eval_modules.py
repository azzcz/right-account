"""Score the Cross-sell and Retention modules against data/expected/{crosssell,churn}_truth.json.

Churn: precision/recall of flagged clients (medium+high) over the WHOLE book, bands, scores and € at risk exact,
decoys stay low. Cross-sell: recall of seeded opportunities with exact € (premium, rate, commission), retain-first
cases excluded from the headline, decoys without an open opportunity (precision over seeded + decoy clients).
Exit code 0 = PASS. Run: python scripts/eval_modules.py (or make eval)
"""
from __future__ import annotations

import json
import sys
import time
from decimal import Decimal as D
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from connectors.email_inbox import DemoInbox  # noqa: E402
from core import churn, crosssell  # noqa: E402
from core.book import default_rates, load_demo_book  # noqa: E402


def main() -> int:
    t0 = time.perf_counter()
    xs_t = json.loads((ROOT / "data/expected/crosssell_truth.json").read_text(encoding="utf-8"))
    ch_t = json.loads((ROOT / "data/expected/churn_truth.json").read_text(encoding="utf-8"))
    book, rates = load_demo_book(), default_rates()
    ch = churn.analyse(book, rates, DemoInbox().fetch_messages("2026-10"))
    xs = crosssell.analyse(book, rates, ch)
    ok = True

    # ---- churn
    flagged = {r.client_id: r for r in ch.clients if r.band in ("high", "medium")}
    truth = {f["client_id"]: f for f in ch_t["flagged"]}
    tp = len(set(flagged) & set(truth))
    prec = tp / len(flagged) if flagged else 0.0
    rec = tp / len(truth) if truth else 0.0
    exact = sum(1 for cid, f in truth.items() if cid in flagged and flagged[cid].band == f["band"]
                and flagged[cid].score == f["score"] and flagged[cid].eur_at_risk == D(f["eur_at_risk"]))
    decoys_flagged = [d["client_id"] for d in ch_t["decoys"] if d["client_id"] in flagged]
    print("RETENTION (churn)")
    print(f"  flagged precision {prec:.2f}  recall {rec:.2f}  ({tp}/{len(truth)} seeded, {len(flagged)} flagged)")
    print(f"  band + score + € at risk exact: {exact}/{len(truth)}   decoys flagged: {len(decoys_flagged)}/{len(ch_t['decoys'])}")
    print(f"  headline: €{ch.eur_at_risk_flagged} / year at risk (high+medium), {ch.n_high} high, {ch.n_medium} medium")
    ok &= prec == 1.0 and rec == 1.0 and exact == len(truth) and not decoys_flagged

    # ---- cross-sell
    by = {(o.client_id, o.rule): o for o in xs.opportunities}
    found = exact_x = 0
    for e in xs_t["open"]:
        o = by.get((e["client_id"], e["rule"]))
        if o and o.status == "open":
            found += 1
            exact_x += (o.est_premium, o.rate, o.commission) == (D(e["est_premium"]), D(e["rate"]), D(e["commission"]))
    rf = sum(1 for e in xs_t["retain_first"] if (o := by.get((e["client_id"], e["rule"]))) and o.status == "retain_first")
    seeded = {e["client_id"] for e in xs_t["open"]} | {d["client_id"] for d in xs_t["decoys"]}
    flagged_x = {o.client_id for o in xs.opportunities if o.status == "open" and o.client_id in seeded}
    pos = {e["client_id"] for e in xs_t["open"]}
    prec_x = len(flagged_x & pos) / len(flagged_x) if flagged_x else 0.0
    decoy_x = [d["client_id"] for d in xs_t["decoys"] if d["client_id"] in flagged_x]
    head_ok = xs.total_commission == sum((o.commission for o in xs.opportunities if o.status == "open"), D(0))
    print("CROSS-SELL")
    print(f"  recall {found}/{len(xs_t['open'])}  precision (seeded+decoys) {prec_x:.2f}  € exact {exact_x}/{len(xs_t['open'])}")
    print(f"  retain-first {rf}/{len(xs_t['retain_first'])}   decoys with an opportunity: {len(decoy_x)}/{len(xs_t['decoys'])}")
    print(f"  headline: €{xs.total_commission} / year in new commission, {xs.n_open} opportunities, "
          f"{xs.n_clients_open} clients (sum check {'ok' if head_ok else 'FAIL'})")
    ok &= (found == exact_x == len(xs_t["open"]) and rf == len(xs_t["retain_first"]) and not decoy_x
           and prec_x == 1.0 and head_ok)
    print(f"Processing time: {(time.perf_counter() - t0) * 1000:.0f} ms")
    print(f"\nRESULT: {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
