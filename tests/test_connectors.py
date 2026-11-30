"""Sources: IMAP inbox (fake server), demo inbox, classification, ERP connectors, end-to-end automatic retrieval."""
import imaplib
import logging
from decimal import Decimal as D
from email.message import EmailMessage
from pathlib import Path

import pytest

from connectors.base import ReceiptsSource, SourceError, SourcedFile, StatementSource, period_bounds
from connectors.classify import collect
from connectors.email_inbox import DEMO_INBOX, IMAP_PRESETS, DemoInbox, ImapInbox, attachments_from_message
from connectors.erp import DEMO_EXPORT, ERP_PROVIDERS, ExportFileReceipts, FrankDirectReceipts
from connectors.retrieve import gather, known_insurers
from core.pipeline import DATA_RAW, reconcile

PASSWORD = "app-pass-NEVER-LOG-91x"
SAMPLE = Path(__file__).resolve().parent.parent / "data" / "samples" / "unknown_layout_statement.pdf"


def _mail(subject, attachments, date="Tue, 03 Nov 2026 10:00:00 +0000"):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"], m["Date"] = "Seguradora <x@y.example>", "me@b.example", subject, date
    m.set_content("see attached")
    for name, data in attachments:
        m.add_attachment(data, maintype="application", subtype="octet-stream", filename=name)
    return m.as_bytes()


class FakeIMAP:
    """Minimal IMAP4 stand-in: records calls, serves fixed messages, refuses wrong passwords."""
    instances = []

    def __init__(self, host, port, timeout=None, messages=None, password="right"):
        self.host, self.port, self.calls = host, port, []
        self.messages = messages if messages is not None else []
        self.password = password
        FakeIMAP.instances.append(self)

    def login(self, user, pw):
        self.calls.append(("login", user))
        if pw != self.password:
            raise imaplib.IMAP4.error(f"[AUTHENTICATIONFAILED] Invalid credentials for {pw}")
        return "OK", [b"ok"]

    def select(self, mailbox, readonly=False):
        self.calls.append(("select", mailbox, readonly))
        return ("OK", [b"3"]) if mailbox == '"INBOX"' else ("NO", [b"no such folder"])

    def uid(self, cmd, *args):
        self.calls.append(("uid", cmd) + args)
        if cmd == "SEARCH":
            return "OK", [b" ".join(str(i + 1).encode() for i in range(len(self.messages)))]
        i = int(args[0]) - 1
        return "OK", [(b"%d (BODY[] {n})" % (i + 1), self.messages[i]), b")"]

    def logout(self):
        self.calls.append(("logout",))


def factory(messages, password=PASSWORD):
    return lambda host, port, timeout=None: FakeIMAP(host, port, timeout, messages, password)


def test_interfaces_and_presets():
    assert isinstance(DemoInbox(), StatementSource) and isinstance(ImapInbox("h", "u", "p"), StatementSource)
    assert isinstance(FrankDirectReceipts(), ReceiptsSource) and isinstance(ExportFileReceipts(), ReceiptsSource)
    assert IMAP_PRESETS["gmail"]["host"] == "imap.gmail.com" and IMAP_PRESETS["gmail"]["port"] == 993
    assert IMAP_PRESETS["outlook"]["host"] == "outlook.office365.com"
    assert ERP_PROVIDERS[:5] == ["Libax", "Lluni", "Gemese", "i2S", "segElevia (MPM)"]
    assert period_bounds("2026-10")[0].isoformat() == "2026-10-01" and period_bounds("2026-12")[1].isoformat() == "2027-02-01"
    with pytest.raises(SourceError):
        period_bounds("october")


def test_imap_fetch_readonly_peek_and_period_window():
    stm = (DATA_RAW / "algarve_garantia_comissoes_202610.csv").read_bytes()
    msgs = [_mail("Comissões", [("algarve.csv", stm)]), _mail("Foto", [("car.jpg", b"\xff\xd8\xff")])]
    FakeIMAP.instances.clear()
    box = ImapInbox("imap.example", "me@b.example", PASSWORD, imap_factory=factory(msgs))
    files = box.fetch("2026-10")
    assert [f.filename for f in files] == ["algarve.csv", "car.jpg"]
    assert files[0].origin.startswith("Email · Seguradora") and "“Comissões”" in files[0].origin
    calls = FakeIMAP.instances[-1].calls
    assert ("select", '"INBOX"', True) in calls  # read-only
    assert ("uid", "SEARCH", None, "(SINCE 01-Oct-2026 BEFORE 01-Dec-2026)") in calls
    assert all(c[3] == "(BODY.PEEK[])" for c in calls if c[:2] == ("uid", "FETCH"))  # never marks as read
    assert calls[-1] == ("logout",)


def test_imap_errors_are_plain_and_secret_free(caplog):
    caplog.set_level(logging.DEBUG)
    box = ImapInbox("imap.example", "me@b.example", "wrong-" + PASSWORD, imap_factory=factory([]))
    with pytest.raises(SourceError) as ei:
        box.fetch("2026-10")
    assert "app password" in str(ei.value) and PASSWORD not in str(ei.value)
    ok, msg = box.test()
    assert not ok and PASSWORD not in msg
    assert PASSWORD not in repr(box) and PASSWORD not in caplog.text

    def unreachable(host, port, timeout=None):
        raise OSError("connection refused")
    ok, msg = ImapInbox("nohost", "u", PASSWORD, imap_factory=unreachable).test()
    assert not ok and "Could not reach" in msg
    ok, msg = ImapInbox("", "u", "").test()
    assert not ok and "Enter the IMAP server" in msg
    ok, msg = ImapInbox("h", "u", PASSWORD, mailbox="Nope", imap_factory=factory([])).test()
    assert not ok and "Nope" in msg
    ok, msg = ImapInbox("h", "me", PASSWORD, imap_factory=factory([])).test()
    assert ok and "read-only" in msg


def test_attachment_filename_is_sanitised():
    raw = _mail("x", [("../../etc/passwd.csv", b"a;b\n1;2\n")])
    assert attachments_from_message(raw)[0].filename == "passwd.csv"


def test_classification_and_dedupe():
    stm = (DATA_RAW / "atlantica_seguros_extrato_2026-10.pdf").read_bytes()
    files = [SourcedFile("a.pdf", stm, "o"), SourcedFile("a_copy.pdf", stm, "o"),
             SourcedFile("recibos.csv", DEMO_EXPORT.read_bytes(), "o"),
             SourcedFile("photo.jpg", b"\xff\xd8\xff", "o"), SourcedFile("notes.pdf", b"%PDF-broken", "o"),
             SourcedFile(SAMPLE.name, SAMPLE.read_bytes(), "o")]
    col = collect(files, known_insurers(), "2026-10")
    assert [f.filename for f in col.statements] == ["a.pdf"] and col.statements[0].detail == "Atlântica Seguros"
    assert [f.filename for f in col.receipts] == ["recibos.csv"]
    assert [f.filename for f in col.duplicates] == ["a_copy.pdf"]
    assert [f.filename for f in col.ai_candidates] == [SAMPLE.name]  # insurer document only AI can read
    assert {f.filename for f in col.ignored} == {"photo.jpg", "notes.pdf"}
    assert "1 statement from 1 insurer" in col.summary_en() and "photo.jpg" in col.summary_en()


def test_demo_inbox_is_simulated_and_classifies():
    files = DemoInbox().fetch("2026-10")
    assert all(f.simulated for f in files) and len(list(DEMO_INBOX.glob("*.eml"))) == 12  # 8 + 4 client emails (Retention)
    col = collect(files, known_insurers(), "2026-10")
    assert len(col.statements) == 5 and len({f.detail for f in col.statements}) == 5
    assert {f.filename for f in col.ignored} == {"foto_carro.png", "newsletter_novembro_2026.pdf"}
    assert DemoInbox().fetch("2025-01") == []  # outside the window


def test_erp_export_folder_and_upload(tmp_path):
    (tmp_path / "old.csv").write_bytes(b"not;a;receipts\n1;2;3\n")
    src = ExportFileReceipts("Gemese", folder=tmp_path)
    with pytest.raises(SourceError):
        src.fetch("2026-10")
    good = tmp_path / "export_recibos.csv"
    good.write_bytes(DEMO_EXPORT.read_bytes())
    f = src.fetch("2026-10")
    assert f.filename == "export_recibos.csv" and "216 receipts" in f.detail and not f.simulated
    f2 = ExportFileReceipts("i2S", upload=("r.csv", DEMO_EXPORT.read_bytes())).fetch("2026-10")
    assert "uploaded" in f2.origin
    with pytest.raises(SourceError, match="Folder not found"):
        ExportFileReceipts("Lluni", folder=tmp_path / "missing").fetch("2026-10")
    with pytest.raises(SourceError, match="Choose the folder"):
        ExportFileReceipts("Lluni").fetch("2026-10")


def test_frank_direct_is_simulated():
    src = FrankDirectReceipts("Libax")
    f = src.fetch("2026-10")
    assert src.simulated and f.simulated and "simulated" in f.origin.lower() and "simulated" in src.name
    with pytest.raises(SourceError, match="only has demo data"):
        src.fetch("2026-09")


def test_automatic_retrieval_end_to_end_exact():
    g = gather(DemoInbox(), FrankDirectReceipts("Libax"), "2026-10")
    r = reconcile([(f.filename, f.data) for f in g.statements], (g.receipts.filename, g.receipts.data))
    assert r.totals.owed_to_broker == D("1276.88") and r.totals.overpaid_by_insurer == D("187.92")
    assert len(r.discrepancies) == 15 and all(m.startswith("layout:") for m in r.extraction_methods.values())


def test_retrieval_via_imap_with_receipts_in_the_inbox():
    msgs = [_mail(p.name, [(p.name, p.read_bytes())]) for p in sorted(DATA_RAW.iterdir()) if p.is_file()]
    g = gather(ImapInbox("h", "u", PASSWORD, imap_factory=factory(msgs)), None, "2026-10")
    assert g.receipts.filename == "recibos_cobrados_2026-10.csv" and len(g.statements) == 5
    r = reconcile([(f.filename, f.data) for f in g.statements], (g.receipts.filename, g.receipts.data))
    assert r.totals.owed_to_broker - r.totals.overpaid_by_insurer == D("1088.96")


def test_gather_errors():
    with pytest.raises(SourceError, match="No insurer statements"):
        gather(ImapInbox("h", "u", PASSWORD, imap_factory=factory([])), FrankDirectReceipts(), "2026-10")
    msgs = [_mail("x", [("a.pdf", (DATA_RAW / "atlantica_seguros_extrato_2026-10.pdf").read_bytes())])]
    with pytest.raises(SourceError, match="No receipts export"):
        gather(ImapInbox("h", "u", PASSWORD, imap_factory=factory(msgs)), None, "2026-10")
