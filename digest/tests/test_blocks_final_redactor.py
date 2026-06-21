#!/usr/bin/env python3
"""Тесты blocks-aware финальной вычитки (digest_blocks_final_redactor).

Сетевые вызовы LM Studio (chat + load/unload) замоканы; проверяется, что
принятый ответ модели заменяет digest_text, а отклонённый (refusal/слишком
короткий) сохраняет исходный текст блока.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import digest_blocks_final_redactor as redactor  # noqa: E402

# * Исходный блок: связный русский абзац без цифр (>200 символов), чтобы пройти
# * порог LLM и language-guard, не задевая проверку сохранности чисел.
BLOCK_IN = (
    "Украинские силы продолжают наносить удары по логистике противника, стремясь нарушить "
    "его снабжение на ключевых направлениях. Командование сообщает о поражении складов и "
    "узлов связи в тыловых районах. Аналитики отмечают, что давление на тыловые маршруты "
    "усиливается, а восстановление повреждённой инфраструктуры заметно затягивается."
)
BLOCK_OUT_CLEAN = (
    "Украинские силы продолжают наносить удары по логистике противника, стремясь нарушить "
    "его снабжение на основных направлениях. Командование сообщает о поражении складов и "
    "узлов связи в тыловых районах. Аналитики подчёркивают, что давление на тыловые маршруты "
    "нарастает, а восстановление повреждённой инфраструктуры заметно затягивается."
)

_CFG = {
    "enabled": True,
    "base_url": "http://127.0.0.1:1234/v1",
    "management_base_url": "http://127.0.0.1:1234/api/v1",
    "model": "vikhr-test",
    "timeout_sec": 30,
    "temperature": 0.2,
    "max_chars": 10000,
    "manage_model_swap": True,
    "load_timeout_sec": 30,
    "deterministic_postpass": True,
}


class BlocksFinalRedactorTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = Path(tempfile.mkdtemp())
        self._blocks = self._tmpdir / "digest_blocks_latest.json"
        self._debug = self._tmpdir / "digest_blocks_redacted_debug_latest.json"
        self._orig_blocks = redactor.BLOCKS_FILE
        self._orig_debug = redactor.DEBUG_FILE
        redactor.BLOCKS_FILE = self._blocks
        redactor.DEBUG_FILE = self._debug

    def tearDown(self) -> None:
        redactor.BLOCKS_FILE = self._orig_blocks
        redactor.DEBUG_FILE = self._orig_debug

    def _write_blocks(self) -> None:
        payload = {
            "status": "ok",
            "blocks": [{"id": "ukraine_line", "label": "Украина", "digest_text": BLOCK_IN}],
        }
        self._blocks.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    def _read_block_text(self) -> str:
        data = json.loads(self._blocks.read_text(encoding="utf-8"))
        return str(data["blocks"][0]["digest_text"])

    def _patches(self, chat_return: str):
        # ! Все хелперы импортируются внутри функции из final_redactor — патчим там.
        return (
            patch("final_redactor._load_config", return_value=_CFG),
            patch("final_redactor._loaded_llm_instances", return_value={}),
            patch("final_redactor._ensure_loaded", return_value=True),
            patch("final_redactor._unload_instance", return_value=True),
            patch("final_redactor._chat", return_value=chat_return),
        )

    def test_accept_replaces_digest_text(self) -> None:
        self._write_blocks()
        ps = self._patches(BLOCK_OUT_CLEAN)
        with ps[0], ps[1], ps[2], ps[3], ps[4]:
            summary = redactor.run_blocks_final_redactor()
        self.assertEqual(summary["status"], "ok")
        self.assertEqual(summary["accepted"], 1)
        # * Принятый ответ модели заменил исходный текст (деттерм. постпасс мог слегка изменить
        # * терминологию, поэтому проверяем характерную правку, а не точное совпадение строки).
        stored = self._read_block_text()
        self.assertIn("основных направлениях", stored)
        self.assertNotIn("ключевых направлениях", stored)

    def test_reject_keeps_original(self) -> None:
        self._write_blocks()
        ps = self._patches("Извините, я не могу помочь с этой просьбой.")
        with ps[0], ps[1], ps[2], ps[3], ps[4]:
            summary = redactor.run_blocks_final_redactor()
        self.assertEqual(summary["status"], "ok")
        self.assertEqual(summary["accepted"], 0)
        # * При отказе модели исходный текст сохраняется (применяется лишь детерминистический постпасс).
        stored = self._read_block_text()
        self.assertIn("Украинские силы продолжают наносить", stored)
        self.assertNotIn("не могу помочь", stored)

    def test_disabled_via_env(self) -> None:
        self._write_blocks()
        with patch.dict("os.environ", {"DIGEST_BLOCKS_FINAL_REDACTOR": "0"}, clear=False):
            summary = redactor.run_blocks_final_redactor()
        self.assertEqual(summary["status"], "skipped")
        self.assertEqual(self._read_block_text(), BLOCK_IN)


if __name__ == "__main__":
    unittest.main()
