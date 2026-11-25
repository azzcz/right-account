"""Agreed commission rates (insurer x line of business)."""
from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any, Optional, Union

from .models import AgreedRate
from .normalize import norm_insurer, norm_lob, parse_rate


class RateTable:
    def __init__(self, rates: list[AgreedRate]):
        self.rates = rates
        self._idx: dict[tuple[str, str], Decimal] = {}
        self._names: dict[str, str] = {}
        for r in rates:
            k = norm_insurer(r.insurer)
            self._idx[(k, norm_lob(r.line_of_business))] = r.rate
            self._names[k] = r.insurer

    def get(self, insurer: str, lob: str) -> Optional[Decimal]:
        k = norm_insurer(insurer)
        lob = norm_lob(lob)
        if (k, lob) in self._idx:
            return self._idx[(k, lob)]
        return self._idx.get((k, "other"))

    def insurers(self) -> list[str]:
        return sorted(self._names.values())

    def canonical_name(self, insurer: str) -> Optional[str]:
        return self._names.get(norm_insurer(insurer))

    def __len__(self) -> int:
        return len(self.rates)


def parse_rates(data: Any) -> RateTable:
    """Accepts several JSON shapes:
    - {"Insurer": {"auto": 0.10, ...}, ...}
    - {"rates": [...]} or {"insurers": {...}} wrappers (plus metadata keys)
    - [{"insurer":..., "line_of_business":..., "rate":...}, ...]
    Rates > 1 or strings with % are treated as percentages.
    """
    out: list[AgreedRate] = []

    def add(ins: str, lob: str, rate: Any) -> None:
        r = parse_rate(rate if not isinstance(rate, float) else repr(rate))
        if r is not None:
            out.append(AgreedRate(insurer=str(ins), line_of_business=norm_lob(lob), rate=r))

    def walk(obj: Any) -> None:
        if isinstance(obj, list):
            for item in obj:
                if isinstance(item, dict) and "insurer" in item:
                    lob = item.get("line_of_business") or item.get("lob") or item.get("ramo") or "other"
                    if "rate" in item or "taxa" in item:
                        add(item["insurer"], lob, item.get("rate", item.get("taxa")))
                    elif isinstance(item.get("rates"), dict):
                        for l, v in item["rates"].items():
                            add(item["insurer"], l, v)
        elif isinstance(obj, dict):
            for key in ("rates", "insurers", "agreed_rates", "taxas"):
                if key in obj:
                    walk(obj[key])
                    return
            for ins, val in obj.items():
                if isinstance(val, dict) and val and all(not isinstance(v, (dict, list)) for v in val.values()):
                    for lob, rate in val.items():
                        if parse_rate(rate if not isinstance(rate, float) else repr(rate)) is not None:
                            add(ins, lob, rate)
                elif isinstance(val, dict) and isinstance(val.get("rates"), dict):
                    for lob, rate in val["rates"].items():
                        add(ins, lob, rate)

    walk(data)
    return RateTable(out)


def load_rates(source: Union[str, Path, bytes, dict, list]) -> RateTable:
    if isinstance(source, (dict, list)):
        return parse_rates(source)
    if isinstance(source, bytes):
        return parse_rates(json.loads(source.decode("utf-8-sig")))
    return parse_rates(json.loads(Path(source).read_text(encoding="utf-8-sig")))
