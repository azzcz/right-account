"""Email inbox sources.

ImapInbox (REAL): stdlib imaplib, read-only (EXAMINE + BODY.PEEK, nothing is marked as read, moved or deleted).
  Credentials (host, port, user, app password) are typed by the user and kept only in the browser session; they are
  never logged, written to disk or included in error messages.
DemoInbox (SIMULATED): the bundled mailbox data/demo_inbox/*.eml (one email per insurer with its statement, plus
  distractors), used for the demo. Same parsing and classification code as the real inbox.
"""
from __future__ import annotations

import imaplib
import socket
from dataclasses import dataclass, field
from email import policy
from email.header import decode_header, make_header
from email.parser import BytesParser
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Callable, Optional

from .base import SourceError, SourcedFile, period_bounds

ROOT = Path(__file__).resolve().parent.parent
DEMO_INBOX = ROOT / "data" / "demo_inbox"
MAX_MESSAGES = 300
MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024

IMAP_PRESETS = {
    "gmail": {"label": "Gmail / Google Workspace", "host": "imap.gmail.com", "port": 993,
              "note": "Needs an app password (Google Account → Security → 2-Step Verification → App passwords)."},
    "outlook": {"label": "Outlook / Microsoft 365", "host": "outlook.office365.com", "port": 993,
                "note": "Microsoft 365 tenants may require OAuth instead of passwords; personal Outlook.com accounts "
                        "use an app password."},
    "custom": {"label": "Other (custom IMAP)", "host": "", "port": 993, "note": "Any IMAP server over SSL."},
}


def _hdr(v) -> str:
    try:
        return str(make_header(decode_header(str(v or "")))).strip()
    except Exception:
        return str(v or "").strip()


def attachments_from_message(raw: bytes, label: str = "Email", simulated: bool = False) -> list[SourcedFile]:
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    sender, subject = _hdr(msg.get("From")), _hdr(msg.get("Subject"))
    try:
        when = parsedate_to_datetime(msg.get("Date")).strftime("%d %b %Y")
    except Exception:
        when = ""
    out = []
    for part in msg.iter_attachments():
        name = part.get_filename()
        if not name:
            continue
        name = Path(_hdr(name).replace("\\", "/")).name
        try:
            data = part.get_payload(decode=True) or b""
        except Exception:
            continue
        if not data or len(data) > MAX_ATTACHMENT_BYTES:
            continue
        origin = f"{label} · {sender} · “{subject}”" + (f" · {when}" if when else "")
        out.append(SourcedFile(name, data, origin, simulated=simulated))
    return out


MAX_BODY_CHARS = 5000


def message_from_raw(raw: bytes) -> Optional[dict]:
    """Plain-text view of one email for the Retention tab: sender, subject, ISO date, body (truncated).
    Only the text is kept; attachments are ignored here."""
    try:
        msg = BytesParser(policy=policy.default).parsebytes(raw)
        try:
            when = parsedate_to_datetime(msg.get("Date")).date().isoformat()
        except Exception:
            when = ""
        part = msg.get_body(preferencelist=("plain",))
        body = part.get_content() if part is not None else ""
        return {"sender": _hdr(msg.get("From")), "subject": _hdr(msg.get("Subject")), "date": when,
                "body": str(body)[:MAX_BODY_CHARS]}
    except Exception:
        return None


@dataclass(repr=False)
class ImapInbox:
    host: str
    user: str
    password: str = field(repr=False)
    port: int = 993
    mailbox: str = "INBOX"
    timeout: float = 20.0
    imap_factory: Optional[Callable[..., imaplib.IMAP4]] = None  # injectable for tests
    name: str = "Email inbox (IMAP)"
    simulated: bool = False

    def __repr__(self) -> str:
        return f"ImapInbox(host={self.host!r}, port={self.port}, user={self.user!r}, password=***)"

    def _connect(self):
        if not self.host or not self.user or not self.password:
            raise SourceError("Enter the IMAP server, the email address and the app password.")
        factory = self.imap_factory or imaplib.IMAP4_SSL
        try:
            conn = factory(self.host, int(self.port), timeout=self.timeout)
        except (socket.timeout, TimeoutError):
            raise SourceError(f"The mail server {self.host} did not answer in time.") from None
        except (OSError, imaplib.IMAP4.error):
            raise SourceError(f"Could not reach the mail server {self.host}:{self.port}.") from None
        try:
            conn.login(self.user, self.password)
        except imaplib.IMAP4.error:
            _safe_logout(conn)
            raise SourceError("The mail server rejected the login. For Gmail and Outlook use an app password, "
                              "not your normal password.") from None
        return conn

    def test(self) -> tuple[bool, str]:
        try:
            conn = self._connect()
        except SourceError as e:
            return False, str(e)
        try:
            typ, _ = conn.select(_q(self.mailbox), readonly=True)
            if typ != "OK":
                return False, f"Logged in, but the folder '{self.mailbox}' was not found."
            return True, f"Connected to {self.host} as {self.user} (read-only)."
        except imaplib.IMAP4.error:
            return False, f"Logged in, but the folder '{self.mailbox}' could not be opened."
        finally:
            _safe_logout(conn)

    def fetch(self, period: str) -> list[SourcedFile]:
        out: list[SourcedFile] = []
        for raw in self._raw(period):
            out.extend(attachments_from_message(raw, "Email"))
        return out

    def fetch_messages(self, period: str) -> list[dict]:
        """Email texts in the same window (read-only), for the Retention tab."""
        return [m for m in (message_from_raw(r) for r in self._raw(period)) if m]

    def _raw(self, period: str) -> list[bytes]:
        start, end = period_bounds(period)
        conn = self._connect()
        try:
            typ, _ = conn.select(_q(self.mailbox), readonly=True)
            if typ != "OK":
                raise SourceError(f"The folder '{self.mailbox}' was not found.")
            crit = f'(SINCE {start.strftime("%d-%b-%Y")} BEFORE {end.strftime("%d-%b-%Y")})'
            typ, data = conn.uid("SEARCH", None, crit)
            if typ != "OK":
                raise SourceError("The mail server refused the search.")
            uids = (data[0] or b"").split()[-MAX_MESSAGES:]
            out: list[bytes] = []
            for uid in uids:
                typ, parts = conn.uid("FETCH", uid, "(BODY.PEEK[])")
                if typ != "OK" or not parts:
                    continue
                raw = next((p[1] for p in parts if isinstance(p, tuple) and len(p) > 1), None)
                if raw:
                    out.append(raw)
            return out
        except imaplib.IMAP4.error:
            raise SourceError("The mail server returned an error while reading messages.") from None
        except (OSError, socket.timeout):
            raise SourceError("The connection to the mail server was lost.") from None
        finally:
            _safe_logout(conn)


def _q(mailbox: str) -> str:
    return '"' + mailbox.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _safe_logout(conn) -> None:
    try:
        conn.logout()
    except Exception:
        pass


@dataclass
class DemoInbox:
    """SIMULATED inbox for the demo: data/demo_inbox/*.eml."""
    folder: Path = DEMO_INBOX
    name: str = "Demo inbox"
    simulated: bool = True

    def messages(self) -> list[Path]:
        return sorted(self.folder.glob("*.eml"))

    def fetch_messages(self, period: str) -> list[dict]:
        """Email texts in the period window, for the Retention tab."""
        return [m for m in (message_from_raw(r) for r in self._raw(period)) if m]

    def _raw(self, period: str) -> list[bytes]:
        start, end = period_bounds(period)
        out = []
        for p in self.messages():
            raw = p.read_bytes()
            msg = BytesParser(policy=policy.default).parsebytes(raw, headersonly=True)
            try:
                d = parsedate_to_datetime(msg.get("Date")).date()
                if not (start <= d < end):
                    continue
            except Exception:
                pass
            out.append(raw)
        return out

    def fetch(self, period: str) -> list[SourcedFile]:
        start, end = period_bounds(period)
        out = []
        for p in self.messages():
            raw = p.read_bytes()
            msg = BytesParser(policy=policy.default).parsebytes(raw, headersonly=True)
            try:
                d = parsedate_to_datetime(msg.get("Date")).date()
                if not (start <= d < end):
                    continue
            except Exception:
                pass
            out.extend(attachments_from_message(raw, "Demo inbox", simulated=True))
        return out
