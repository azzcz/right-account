"""Management-system (ERP) receipts sources.

ExportFileReceipts (REAL, works today): the broker's management system writes a scheduled receipts export (CSV/XLSX)
  to a folder, or the broker uploads it; we take the latest file and check it with the existing receipts loader
  (which maps the column headers). The exact export format per ERP is to be confirmed with each vendor.
FrankDirectReceipts (SIMULATED for the demo): same interface; in production it would call FRANK's existing
  integration with that ERP. No direct ERP API is assumed. The demo implementation returns the bundled October
  export (data/raw/recibos_cobrados_2026-10.csv).
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from core.receipts import ReceiptsError, parse_receipts

from .base import SourceError, SourcedFile, period_bounds

ROOT = Path(__file__).resolve().parent.parent
DEMO_EXPORT = ROOT / "data" / "raw" / "recibos_cobrados_2026-10.csv"
DEMO_BOOK = ROOT / "data" / "raw" / "carteira_apolices_2026-10.csv"
ERP_PROVIDERS = ["Libax", "Lluni", "Gemese", "i2S", "segElevia (MPM)", "Other"]
EXPORT_EXT = (".csv", ".xlsx")


def _check(name: str, data: bytes, period: str) -> str:
    try:
        recs, _ = parse_receipts(data, name)
    except ReceiptsError as e:
        raise SourceError(str(e)) from None
    except Exception:
        raise SourceError(f"{name}: not a readable receipts export.") from None
    n = sum(1 for r in recs if r.period == period)
    return f"{len(recs)} receipts ({n} collected in {period})"


@dataclass
class ExportFileReceipts:
    """REAL: latest receipts export from a folder (scheduled export) or an uploaded file."""
    provider: str = "Libax"
    folder: Optional[Path] = None
    upload: Optional[tuple[str, bytes]] = None
    simulated: bool = False

    @property
    def name(self) -> str:
        return f"{self.provider} · scheduled export file"

    def fetch(self, period: str) -> SourcedFile:
        period_bounds(period)
        if self.upload:
            name, data = self.upload
            return SourcedFile(name, data, f"{self.provider} export · uploaded file", "receipts",
                               _check(name, data, period))
        if not self.folder:
            raise SourceError("Choose the folder where the management system saves its exports, or upload one.")
        folder = Path(self.folder).expanduser()
        if not folder.is_dir():
            raise SourceError(f"Folder not found: {folder}")
        files = sorted((p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in EXPORT_EXT),
                       key=lambda p: (p.stat().st_mtime, p.name), reverse=True)
        errors = []
        for p in files[:10]:  # latest readable export wins
            data = p.read_bytes()
            try:
                return SourcedFile(p.name, data, f"{self.provider} export · {folder.name}/{p.name}", "receipts",
                                   _check(p.name, data, period))
            except SourceError as e:
                errors.append(str(e))
        raise SourceError("No readable receipts export in that folder." if not errors else errors[0])


@dataclass
class FrankDirectReceipts:
    """SIMULATED for the demo. In production: FRANK's existing <ERP> integration returns the receipts collected in
    the period. No direct ERP API is assumed."""
    provider: str = "Libax"
    simulated: bool = True

    @property
    def name(self) -> str:
        return f"{self.provider} · direct connection via FRANK (simulated)"

    def fetch(self, period: str) -> SourcedFile:
        period_bounds(period)
        if period != "2026-10":
            raise SourceError(f"The simulated {self.provider} connection only has demo data for October 2026.")
        data = DEMO_EXPORT.read_bytes()
        return SourcedFile(DEMO_EXPORT.name, data, f"{self.provider} via FRANK (simulated for the demo)", "receipts",
                           _check(DEMO_EXPORT.name, data, period), simulated=True)


@dataclass
class FrankDirectPortfolio:
    """SIMULATED for the demo: the portfolio (policy book) export through FRANK's existing ERP integration. Returns
    the bundled October export (data/raw/carteira_apolices_2026-10.csv). Feeds the Cross-sell and Retention tabs."""
    provider: str = "Libax"
    simulated: bool = True

    @property
    def name(self) -> str:
        return f"{self.provider} · portfolio via FRANK (simulated)"

    def fetch(self, period: str) -> SourcedFile:
        period_bounds(period)
        if period != "2026-10":
            raise SourceError(f"The simulated {self.provider} connection only has demo data for October 2026.")
        return SourcedFile(DEMO_BOOK.name, DEMO_BOOK.read_bytes(), f"{self.provider} via FRANK (simulated for the demo)",
                           "portfolio", "", simulated=True)
