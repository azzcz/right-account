"""Multi-provider LLM client for the optional AI reader (plain httpx, no SDKs).

Providers: Anthropic, OpenAI, Google Gemini and any OpenAI-compatible endpoint (Mistral, Azure-style gateways,
local models via a base URL). The API key is supplied by the user per session (or, as a server-side fallback, via
environment variables). Rules:
  * the key is never logged, never written to disk, never part of an error message or repr();
  * every error is mapped to a short plain-English message (LLMError) that contains no key and no response body;
  * the document always goes in as DATA (user message inside <document> tags), the instructions in the system field.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Optional

# Model choices offered in the UI per provider (first = default). "Other…" in the UI allows any name.
MODEL_OPTIONS: dict[str, list[str]] = {
    "anthropic": ["claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-5-5"],
    "openai": ["gpt-5-mini", "gpt-5", "gpt-5-nano", "gpt-4.1"],
    "gemini": ["gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.5-flash-lite"],
    "openai_compatible": ["mistral-large-latest", "mistral-small-latest", "llama-3.3-70b-instruct"],
}
PROVIDERS: dict[str, dict] = {
    "anthropic": {"label": "Anthropic (Claude)", "model": "claude-sonnet-5-5", "env": "ANTHROPIC_API_KEY",
                  "base_url": "https://api.anthropic.com"},
    "openai": {"label": "OpenAI", "model": "gpt-5-mini", "env": "OPENAI_API_KEY",
               "base_url": "https://api.openai.com/v1"},
    "gemini": {"label": "Google Gemini", "model": "gemini-2.5-flash", "env": "GEMINI_API_KEY",
               "base_url": "https://generativelanguage.googleapis.com/v1beta"},
    "openai_compatible": {"label": "OpenAI-compatible endpoint", "model": "mistral-large-latest",
                          "env": "LLM_API_KEY", "base_url": ""},
}
DEFAULT_TIMEOUT_S = 90.0


class LLMError(RuntimeError):
    """Plain-English, secret-free error (safe to show in the UI and to log)."""


@dataclass(frozen=True)
class LLMConfig:
    provider: str
    model: str = ""
    api_key: str = field(default="", repr=False)
    base_url: str = ""

    def __post_init__(self):
        if self.provider not in PROVIDERS:
            raise LLMError(f"Unknown AI provider '{self.provider}'.")

    @property
    def resolved_model(self) -> str:
        return (self.model or "").strip() or PROVIDERS[self.provider]["model"]

    @property
    def resolved_base(self) -> str:
        return ((self.base_url or "").strip() or PROVIDERS[self.provider]["base_url"]).rstrip("/")

    @property
    def label(self) -> str:
        return PROVIDERS[self.provider]["label"]

    def usable(self) -> bool:
        return bool(self.api_key) and (self.provider != "openai_compatible" or bool(self.resolved_base))

    def __repr__(self) -> str:  # never show the key
        return f"LLMConfig(provider={self.provider!r}, model={self.resolved_model!r}, key={'set' if self.api_key else 'none'})"

    __str__ = __repr__


def config_from_env() -> Optional[LLMConfig]:
    """Server-side fallback: first provider whose env key is set (LLM_PROVIDER picks one explicitly)."""
    order = [os.environ.get("LLM_PROVIDER", "").strip().lower()] + list(PROVIDERS)
    for p in order:
        if p in PROVIDERS and os.environ.get(PROVIDERS[p]["env"]):
            return LLMConfig(p, os.environ.get("LLM_MODEL", ""), os.environ[PROVIDERS[p]["env"]],
                             os.environ.get("LLM_BASE_URL", ""))
    return None


def build_request(cfg: LLMConfig, system: str, user: str, max_tokens: int = 8000) -> tuple[str, dict, dict]:
    """(url, headers, json body) for one chat call. Keys go in headers only (never in the URL)."""
    model, base = cfg.resolved_model, cfg.resolved_base
    if cfg.provider == "anthropic":
        return (f"{base}/v1/messages",
                {"x-api-key": cfg.api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                {"model": model, "max_tokens": max_tokens, "temperature": 0, "system": system,
                 "messages": [{"role": "user", "content": user}]})
    if cfg.provider == "gemini":
        return (f"{base}/models/{model}:generateContent",
                {"x-goog-api-key": cfg.api_key, "content-type": "application/json"},
                {"systemInstruction": {"parts": [{"text": system}]},
                 "contents": [{"role": "user", "parts": [{"text": user}]}],
                 "generationConfig": {"temperature": 0, "maxOutputTokens": max_tokens}})
    # openai + openai_compatible: Chat Completions shape (no temperature: some current models only accept the default)
    return (f"{base}/chat/completions",
            {"authorization": f"Bearer {cfg.api_key}", "content-type": "application/json"},
            {"model": model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})


def response_text(provider: str, data) -> str:
    if not isinstance(data, dict):
        raise LLMError("The AI provider returned an unexpected response.")
    try:
        if provider == "anthropic":
            return "".join(b.get("text", "") for b in data.get("content", [])
                           if isinstance(b, dict) and b.get("type") == "text")
        if provider == "gemini":
            cands = data.get("candidates") or []
            if not cands:
                raise LLMError("The AI provider returned no answer (blocked or empty).")
            return "".join(p.get("text", "") for p in cands[0].get("content", {}).get("parts", []) if isinstance(p, dict))
        choices = data.get("choices") or []
        if not choices:
            raise LLMError("The AI provider returned no answer.")
        content = choices[0].get("message", {}).get("content") or ""
        if isinstance(content, list):  # some gateways return content parts
            content = "".join(c.get("text", "") for c in content if isinstance(c, dict))
        return str(content)
    except LLMError:
        raise
    except Exception as e:
        raise LLMError("The AI provider returned an unexpected response.") from None


_STATUS_MSG = {
    400: "The AI provider rejected the request (400). Check the model name.",
    401: "The AI provider rejected the API key (401). Check that you pasted the whole key.",
    403: "The API key has no access to this model (403).",
    404: "Model or endpoint not found (404). Check the model name and base URL.",
    429: "The AI provider is rate-limiting or the account has no credit (429). Try again in a minute.",
}


def complete(cfg: LLMConfig, system: str, user: str, *, transport=None, timeout: float = DEFAULT_TIMEOUT_S,
             max_tokens: int = 8000) -> str:
    """One call; returns the answer text or raises LLMError (secret-free)."""
    import httpx

    if not cfg.api_key:
        raise LLMError("No API key entered.")
    if not cfg.resolved_base:
        raise LLMError("Enter the base URL of the OpenAI-compatible endpoint.")
    url, headers, body = build_request(cfg, system, user, max_tokens)
    try:
        with httpx.Client(transport=transport, timeout=timeout) as client:
            r = client.post(url, headers=headers, json=body)
    except httpx.TimeoutException:
        raise LLMError("The AI provider did not answer in time (timeout).") from None
    except httpx.HTTPError:
        raise LLMError("Could not reach the AI provider (network error or wrong base URL).") from None
    if r.status_code >= 400:
        msg = _STATUS_MSG.get(r.status_code) or (
            f"The AI provider had a server error ({r.status_code}). Try again." if r.status_code >= 500
            else f"The AI provider refused the request ({r.status_code}).")
        raise LLMError(msg)
    try:
        data = r.json()
    except Exception:
        raise LLMError("The AI provider returned an unreadable response (not JSON).") from None
    return response_text(cfg.provider, data)


def test_connection(cfg: LLMConfig, *, transport=None, timeout: float = 20.0) -> tuple[bool, str]:
    """Minimal call. Returns (ok, plain-English message)."""
    try:
        complete(cfg, "Reply with the single word OK.", "Ping.", transport=transport, timeout=timeout, max_tokens=16)
    except LLMError as e:
        return False, str(e)
    return True, f"Connected to {cfg.label} · model {cfg.resolved_model}."


test_connection.__test__ = False  # not a pytest test

__all__ = ["PROVIDERS", "MODEL_OPTIONS", "LLMConfig", "LLMError", "config_from_env", "build_request", "response_text", "complete",
           "test_connection"]
