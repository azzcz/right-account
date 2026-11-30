"""Contact actions: pre-filled links and calendar invites, never a send."""
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from contact_ui import LISBON, _next_working_day_10h, call_invite, links, split_subject  # noqa: E402

DRAFT = "Assunto: Renovação da apólice AU-1\n\nExmo. Senhor,\nPodemos falar? 100% & mais\n\nCumprimentos"


def test_split_subject():
    assert split_subject(DRAFT)[0] == "Renovação da apólice AU-1"
    assert split_subject("no subject here") == ("", "no subject here")


def test_links_are_prefilled_and_have_no_recipient():
    u = links(DRAFT)
    assert u["email"].startswith("mailto:?subject=Renova%C3%A7%C3%A3o")
    assert "%26" in u["email"] and "%25" in u["email"]  # & and % escaped, body not cut
    assert u["whatsapp"].startswith("https://wa.me/?text=")
    assert u["teams"].startswith("https://teams.microsoft.com/l/meeting/new?subject=")


def test_next_working_day_skips_weekend():
    fri = datetime(2026, 11, 27, 15, 0, tzinfo=LISBON)
    nxt = _next_working_day_10h(fri)
    assert nxt.weekday() == 0 and nxt.hour == 10


def test_call_invite_is_valid_ics():
    ics = call_invite("Call: Ana; Lda, test", DRAFT).decode()
    assert ics.startswith("BEGIN:VCALENDAR\r\n") and "END:VEVENT" in ics
    assert "SUMMARY:Call: Ana\; Lda\\, test" in ics
    assert "\\n" in ics.split("DESCRIPTION:")[1]  # newlines escaped, one property line
