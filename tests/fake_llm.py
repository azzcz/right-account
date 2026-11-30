"""A deterministic stand-in for an AI provider, for tests and the AppTest AI flow.

`read_document(user_text)` plays the model: it reads the free-text 'Aviso' notices of
data/samples/unknown_layout_statement.pdf and answers with the JSON array the system prompt asks for.
`transport(provider)` wraps that answer in each provider's real response shape behind an httpx.MockTransport,
and records the requests it saw (so tests can check URLs, headers and bodies)."""
from __future__ import annotations

import json
import re

import httpx

LOB = {"automovel": "auto", "habitacao": "home", "saude": "health", "vida": "life",
       "acidentes de trabalho": "workers_comp", "responsabilidade civil": "liability"}
_AVISO = re.compile(r"Recibo (?:(\S+) )?relativo à apólice (.+?) \(([^)]+)\), tomador (.+?), cobrado em (\S+)\. "
                    r"Prémio comercial de ([\d.,-]+) EUR; comissão à taxa de ([\d,]+)% no valor de ([\d.,-]+) EUR")


def _dec(s: str) -> str:
    return s.replace(".", "").replace(",", ".")


def read_document(user_text: str) -> str:
    text = re.sub(r"\s+", " ", user_text)
    items = []
    for i, m in enumerate(_AVISO.finditer(text), 1):
        rec, pol, ramo, cli, _dt, prem, taxa, com = m.groups()
        import unicodedata
        r = "".join(c for c in unicodedata.normalize("NFKD", ramo.lower()) if not unicodedata.combining(c))
        items.append({"policy_number": pol, "receipt_number": rec or None, "client_name": cli,
                      "line_of_business": LOB.get(r, "other"), "premium": _dec(prem),
                      "commission_rate": str(round(float(_dec(taxa)) / 100, 4)), "commission_amount": _dec(com),
                      "row": f"Aviso {i}"})
    return json.dumps(items, ensure_ascii=False)


def user_text_of(provider: str, body: dict) -> str:
    if provider == "anthropic":
        return body["messages"][0]["content"]
    if provider == "gemini":
        return body["contents"][0]["parts"][0]["text"]
    return body["messages"][-1]["content"]


def wrap(provider: str, text: str) -> dict:
    if provider == "anthropic":
        return {"content": [{"type": "text", "text": text}]}
    if provider == "gemini":
        return {"candidates": [{"content": {"parts": [{"text": text}]}}]}
    return {"choices": [{"message": {"role": "assistant", "content": text}}]}


def transport(provider: str, answer=None, seen: list | None = None) -> httpx.MockTransport:
    """answer: None -> read_document(user text); str -> fixed text; callable(user_text) -> text."""
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if seen is not None:
            seen.append(request)
        ut = user_text_of(provider, body)
        txt = read_document(ut) if answer is None else (answer(ut) if callable(answer) else answer)
        return httpx.Response(200, json=wrap(provider, txt))
    return httpx.MockTransport(handler)
