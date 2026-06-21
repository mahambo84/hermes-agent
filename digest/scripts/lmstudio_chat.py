"""LM Studio chat payload helpers for digest scripts (TTL from env/config)."""

from __future__ import annotations

import os
from typing import Any


def _is_lmstudio_provider(provider: str | None) -> bool:
    """True for LM Studio providers (``lmstudio`` / ``custom:lmstudio``)."""
    norm = (provider or "").strip().lower()
    if norm in {"lmstudio", "custom:lmstudio"}:
        return True
    return norm.startswith("custom:") and norm.split(":", 1)[-1] == "lmstudio"


def lmstudio_chat_payload_extras(provider: str | None = None) -> dict[str, Any]:
    """Top-level OpenAI-compat fields for LM Studio (``ttl`` in seconds).

    ``ttl`` is an LM Studio-specific field. When ``provider`` is supplied and is
    not an LM Studio provider, return ``{}`` so the field never leaks into
    GigaChat / OpenRouter payloads (those APIs reject unknown top-level keys).
    Calling without ``provider`` keeps the legacy behaviour for LM Studio-only
    call sites.
    """
    # ! ttl must never reach cloud providers — gate strictly by provider.
    if provider is not None and not _is_lmstudio_provider(provider):
        return {}
    raw = os.getenv("HERMES_LMSTUDIO_IDLE_TTL_SECONDS", "").strip()
    if not raw.isdigit():
        return {}
    ttl = int(raw)
    if ttl <= 0:
        return {}
    return {"ttl": ttl}
