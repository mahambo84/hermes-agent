"""LM Studio chat payload helpers for digest scripts (TTL from env/config)."""

from __future__ import annotations

import os
from typing import Any


def lmstudio_chat_payload_extras() -> dict[str, Any]:
    """Top-level OpenAI-compat fields for LM Studio (``ttl`` in seconds)."""
    raw = os.getenv("HERMES_LMSTUDIO_IDLE_TTL_SECONDS", "").strip()
    if not raw.isdigit():
        return {}
    ttl = int(raw)
    if ttl <= 0:
        return {}
    return {"ttl": ttl}
