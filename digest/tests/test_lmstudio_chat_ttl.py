#!/usr/bin/env python3
"""Invariants for LM Studio chat payload extras (ttl provider gating)."""

from __future__ import annotations

import os
import sys
import unittest
from unittest.mock import patch

_SCRIPTS = __import__("pathlib").Path(__file__).resolve().parent.parent / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

import lmstudio_chat as lc  # noqa: E402


class LmstudioTtlGatingTests(unittest.TestCase):
    """``ttl`` is LM Studio-only and must never leak into cloud payloads."""

    def _env(self, value: str) -> dict[str, str]:
        return {"HERMES_LMSTUDIO_IDLE_TTL_SECONDS": value}

    def test_ttl_added_for_lmstudio_providers(self) -> None:
        with patch.dict(os.environ, self._env("3600"), clear=False):
            self.assertEqual(lc.lmstudio_chat_payload_extras("custom:lmstudio"), {"ttl": 3600})
            self.assertEqual(lc.lmstudio_chat_payload_extras("lmstudio"), {"ttl": 3600})

    def test_ttl_never_leaks_to_cloud_providers(self) -> None:
        with patch.dict(os.environ, self._env("3600"), clear=False):
            self.assertEqual(lc.lmstudio_chat_payload_extras("GigaChat"), {})
            self.assertEqual(lc.lmstudio_chat_payload_extras("OpenRouter"), {})

    def test_legacy_no_arg_keeps_lmstudio_behaviour(self) -> None:
        # * final_redactor talks to LM Studio only and calls without a provider.
        with patch.dict(os.environ, self._env("3600"), clear=False):
            self.assertEqual(lc.lmstudio_chat_payload_extras(), {"ttl": 3600})

    def test_disabled_when_ttl_zero_or_unset(self) -> None:
        with patch.dict(os.environ, self._env("0"), clear=False):
            self.assertEqual(lc.lmstudio_chat_payload_extras("custom:lmstudio"), {})
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(lc.lmstudio_chat_payload_extras("custom:lmstudio"), {})


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
