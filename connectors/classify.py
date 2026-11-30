"""Classify attachments with the existing deterministic readers (no AI, nothing leaves the server):
insurer statement / receipts export / other. Deduplicates by content hash."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from core.book import looks_like_book
from core.extract import ExtractionError, detect_insurer, extract_statement, file_kind, raw_text
from core.receipts import parse_receipts

from .base import SourcedFile

DOC_EXT = (".pdf", ".xlsx", ".xls", ".csv")


@dataclass
class Collected:
    statements: list[SourcedFile] = field(default_factory=list)
    receipts: list[SourcedFile] = field(default_factory=list)
    portfolios: list[SourcedFile] = field(default_factory=list)  # policy-book exports (Cross-sell / Retention)
    ai_candidates: list[SourcedFile] = field(default_factory=list)  # insurer docs no deterministic reader can parse
    ignored: list[SourcedFile] = field(default_factory=list)
    duplicates: list[SourcedFile] = field(default_factory=list)

    def summary_en(self) -> str:
        ins = {f.detail for f in self.statements}
        parts = [f"{len(self.statements)} statement{'s' if len(self.statements) != 1 else ''} from "
                 f"{len(ins)} insurer{'s' if len(ins) != 1 else ''}"]
        if self.receipts:
            parts.append(f"{len(self.receipts)} receipts export{'s' if len(self.receipts) != 1 else ''}")
        if self.portfolios:
            parts.append(f"{len(self.portfolios)} portfolio export{'s' if len(self.portfolios) != 1 else ''}")
        if self.ai_candidates:
            parts.append(f"{len(self.ai_candidates)} for the AI reader")
        if self.ignored:
            parts.append(f"{len(self.ignored)} ignored: " + ", ".join(f.filename for f in self.ignored))
        if self.duplicates:
            parts.append(f"{len(self.duplicates)} duplicate{'s' if len(self.duplicates) != 1 else ''} skipped")
        return ", ".join(parts)


def classify(f: SourcedFile, known_insurers: list[str], period: str = "") -> SourcedFile:
    name = f.filename
    if not name.lower().endswith(DOC_EXT):
        f.kind, f.detail = "other", "not a PDF, Excel or CSV file"
        return f
    if name.lower().endswith(".xls"):
        f.kind, f.detail = "other", "old Excel .xls: re-save as .xlsx"
        return f
    if looks_like_book(f.data, name):  # checked first: a policy book also has insurer/policy/premium columns
        f.kind, f.detail = "portfolio", "portfolio export"
        return f
    try:
        res = extract_statement(f.data, name, known_insurers, period, allow_llm=False)
        if res.method.startswith("layout:") or not _looks_like_receipts(f):
            f.kind, f.detail = "statement", res.insurer
            return f
    except ExtractionError:
        pass
    except Exception:
        pass
    if _looks_like_receipts(f):
        f.kind, f.detail = "receipts", "receipts export"
        return f
    # unreadable by the deterministic readers: an insurer document the AI reader may read, or something else
    try:
        text = raw_text(file_kind(name, f.data), f.data)
    except Exception:
        text = ""
    ins = detect_insurer(text, "", known_insurers) if text.strip() else None
    if ins:
        f.kind, f.detail = "ai_candidate", ins
    else:
        f.kind, f.detail = "other", "not a commission statement or receipts export"
    return f


def _looks_like_receipts(f: SourcedFile) -> bool:
    if not f.filename.lower().endswith((".csv", ".xlsx")):
        return False
    try:
        recs, _ = parse_receipts(f.data, f.filename)
        return len(recs) > 0
    except Exception:
        return False


def collect(files: list[SourcedFile], known_insurers: list[str], period: str = "") -> Collected:
    out = Collected()
    seen: set[str] = set()
    for f in files:
        f.filename = Path(f.filename).name or "attachment"
        if f.sha256 in seen:
            f.kind, f.detail = "duplicate", "same file already found"
            out.duplicates.append(f)
            continue
        seen.add(f.sha256)
        classify(f, known_insurers, period)
        {"statement": out.statements, "receipts": out.receipts, "ai_candidate": out.ai_candidates,
         "portfolio": out.portfolios}.get(
            f.kind, out.ignored).append(f)
    return out
