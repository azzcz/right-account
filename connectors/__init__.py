"""Sources: where statements and receipts come from, so the broker doesn't have to go looking for them.

Common interface (connectors/base.py):
  StatementSource.fetch(period) -> list[SourcedFile]   (email inbox: real IMAP, or the bundled demo inbox)
  ReceiptsSource.fetch(period)  -> SourcedFile         (management system: scheduled export file, or FRANK direct)
Every source says whether it is `simulated`; the UI labels simulated sources as such.
"""
from .base import ReceiptsSource, SourceError, SourcedFile, StatementSource  # noqa: F401
