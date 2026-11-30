"""Contact actions for any drafted message: email, WhatsApp, a Teams meeting or a scheduled phone call.

Every action only OPENS the broker's own app (mail client, WhatsApp, Teams) or downloads a calendar invite
(.ics) pre-filled with the draft. Nothing is sent from Right Account: the broker picks the recipient and
presses send (or saves the meeting) in their own tool.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timedelta
from urllib.parse import quote
from zoneinfo import ZoneInfo

import streamlit as st

LISBON = ZoneInfo("Europe/Lisbon")

LABELS = {
    "EN": {"email": "Email", "whatsapp": "WhatsApp", "teams": "Teams meeting", "call": "Schedule call (.ics)",
           "email_h": "Opens your email app with this message; you add the recipient and press send.",
           "whatsapp_h": "Opens WhatsApp with this message; you pick the contact and press send.",
           "teams_h": "Opens a new Teams meeting with this subject and message; you add attendees and the time.",
           "call_h": "Downloads a 15-minute calendar invite for the next working day at 10:00 (editable in your "
                     "calendar) with the message as notes.",
           "call_title": "Call"},
    "PT": {"email": "Email", "whatsapp": "WhatsApp", "teams": "Reunião Teams", "call": "Agendar chamada (.ics)",
           "email_h": "Abre o seu programa de email com esta mensagem; escolhe o destinatário e envia.",
           "whatsapp_h": "Abre o WhatsApp com esta mensagem; escolhe o contacto e envia.",
           "teams_h": "Abre uma nova reunião Teams com este assunto e mensagem; adiciona participantes e a hora.",
           "call_h": "Descarrega um convite de 15 minutos para o próximo dia útil às 10:00 (editável no seu "
                     "calendário) com a mensagem como notas.",
           "call_title": "Chamada"},
}


def split_subject(text: str) -> tuple[str, str]:
    """Drafts start with 'Assunto: …' / 'Subject: …' followed by a blank line."""
    subject, _, body = text.partition("\n\n")
    if not subject.startswith(("Assunto:", "Subject:")):
        return "", text
    return subject.replace("Assunto: ", "").replace("Subject: ", "").strip(), body


def _next_working_day_10h(now: datetime | None = None) -> datetime:
    now = now or datetime.now(LISBON)
    day = now.date() + timedelta(days=1)
    while day.weekday() >= 5:  # Saturday/Sunday -> Monday
        day += timedelta(days=1)
    return datetime(day.year, day.month, day.day, 10, 0, tzinfo=LISBON)


def _ics_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")


def call_invite(title: str, notes: str, start: datetime | None = None, minutes: int = 15) -> bytes:
    """A minimal RFC 5545 calendar event (no attendees: the broker adds the client in their calendar)."""
    start = (start or _next_working_day_10h()).astimezone(ZoneInfo("UTC"))
    end = start + timedelta(minutes=minutes)
    fmt = "%Y%m%dT%H%M%SZ"
    uid = hashlib.sha256(f"{title}{notes}{start}".encode()).hexdigest()[:16] + "@right-account"
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Right Account//EN", "BEGIN:VEVENT",
             f"UID:{uid}", f"DTSTAMP:{datetime.now(ZoneInfo('UTC')).strftime(fmt)}",
             f"DTSTART:{start.strftime(fmt)}", f"DTEND:{end.strftime(fmt)}",
             f"SUMMARY:{_ics_escape(title)}", f"DESCRIPTION:{_ics_escape(notes)}", "END:VEVENT", "END:VCALENDAR"]
    return ("\r\n".join(lines) + "\r\n").encode("utf-8")


def links(text: str) -> dict[str, str]:
    """URLs that open the broker's own tools pre-filled (no recipient: the broker chooses it)."""
    subject, body = split_subject(text)
    return {
        "email": f"mailto:?subject={quote(subject)}&body={quote(body)}",
        "whatsapp": f"https://wa.me/?text={quote(body if body else text)}",
        "teams": "https://teams.microsoft.com/l/meeting/new?"
                 f"subject={quote(subject or 'Right Account')}&content={quote(body[:1500])}",
    }


def contact_actions(text: str, lang: str, key: str, who: str = "") -> None:
    """Render the four actions in a row. Call inside a horizontal container next to Copy/Download."""
    lb = LABELS.get(lang, LABELS["EN"])
    u = links(text)
    subject, _ = split_subject(text)
    st.link_button(lb["email"], u["email"], help=lb["email_h"])
    st.link_button(lb["whatsapp"], u["whatsapp"], help=lb["whatsapp_h"])
    st.link_button(lb["teams"], u["teams"], help=lb["teams_h"])
    title = f"{lb['call_title']}: {who}" if who else (subject or lb["call_title"])
    st.download_button(lb["call"], call_invite(title, text), file_name=f"call_{key[-24:]}.ics",
                       mime="text/calendar", key=f"ics_{key}", help=lb["call_h"])
