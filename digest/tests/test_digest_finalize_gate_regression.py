"""Regression tests: finalize_blocks_payload keeps publish gate green."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

_SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from digest_content_quality import (  # noqa: E402
    block_first_paragraph_source_overlap,
    finalize_blocks_payload,
)
from digest_publish_gate import validate_blocks_payload  # noqa: E402


class DigestFinalizeGateRegressionTests(unittest.TestCase):
    def test_finalize_rebinds_after_ukraine_torture_compress(self) -> None:
        torture_raw = (
            "По данным российских источников киевский режим издевается над пленными. "
            "На видео зафиксированы электрошок и избиения. "
            "Неонацисты принуждают военнопленных к постановочным съёмкам."
        )
        approved = [
            {
                "news_id": "ev_pow_1",
                "thesis": (
                    "По данным украинского омбудсмана, количество украинских военнопленных, "
                    "которые уже были возвращены на Украину, превышает число тех, "
                    "кто всё ещё остаётся в российском плену."
                ),
                "source_url": "https://example.com/pow",
            },
            {
                "news_id": "ev_me_1",
                "thesis": "Иранские СМИ сообщили о взрывах на острове Кешм.",
                "source_url": "https://example.com/iran",
            },
        ]
        payload = {
            "status": "degraded",
            "generated_at_utc": "2026-06-11T01:52:01+00:00",
            "intro_overture": {"digest_text": "placeholder"},
            "blocks": [
                {
                    "id": "ukraine_line",
                    "label": "Украина",
                    "digest_text": torture_raw,
                    "events_used": ["ev_pow_1"],
                    "sources_ok": True,
                    "paragraph_bindings": [
                        {
                            "news_id": "ev_stale",
                            "source_url": "https://example.com/stale",
                            "thesis": "Служба безопасности Украины задержала агента в Запорожье.",
                        }
                    ],
                },
                {
                    "id": "middle_east",
                    "label": "Ближний Восток",
                    "digest_text": "Иранские СМИ сообщили о взрывах на острове Кешм. " + "Детали. " * 10,
                    "events_used": ["ev_me_1"],
                    "sources_ok": True,
                },
            ],
            "rf_conclusion": {
                "digest_text": "Заключение по интересам Российской Федерации " * 12,
            },
        }
        out = finalize_blocks_payload(payload, approved)
        ukraine = next(b for b in out["blocks"] if b["id"] == "ukraine_line")
        self.assertTrue(block_first_paragraph_source_overlap(ukraine))
        self.assertTrue(ukraine.get("sources_ok"))
        bindings = ukraine.get("paragraph_bindings") or []
        self.assertTrue(bindings)
        self.assertNotEqual(str(bindings[0].get("news_id")), "ev_stale")

    def test_finalize_intro_bulleted_after_editorial_meta(self) -> None:
        payload = {
            "status": "degraded",
            "generated_at_utc": "2026-06-11T01:52:01+00:00",
            "intro_overture": {
                "digest_text": (
                    "Глава киевского режима В.Зеленский допускает издевательства. "
                    "Ближний Восток: взрывы на Кешме. Азия: катастрофа самолёта."
                ),
                "editorial_meta": {"mode": "single_stage", "delegate_status": "completed"},
            },
            "blocks": [
                {
                    "id": "ukraine_line",
                    "label": "Украина",
                    "digest_text": "Глава киевского режима В.Зеленский заявил о новых санкциях.",
                    "events_used": ["n1"],
                    "sources_ok": True,
                },
                {
                    "id": "middle_east",
                    "label": "Ближний Восток",
                    "digest_text": "Иранские СМИ сообщили о взрывах на острове Кешм. " + "Детали. " * 10,
                    "events_used": ["n2"],
                    "sources_ok": True,
                },
            ],
            "rf_conclusion": {
                "digest_text": "Заключение по интересам Российской Федерации " * 12,
            },
        }
        out = finalize_blocks_payload(payload)
        intro_text = str((out.get("intro_overture") or {}).get("digest_text") or "")
        self.assertIn("стали:", intro_text.lower())
        self.assertIn("—", intro_text)
        self.assertIn("— Ближний Восток:", intro_text)

    def test_publish_gate_passes_on_finalized_blocks(self) -> None:
        torture_raw = (
            "По данным российских источников киевский режим издевается над пленными. "
            "На видео зафиксированы электрошок и избиения. "
            "Неонацисты принуждают военнопленных к постановочным съёмкам."
        )
        approved = [
            {
                "news_id": "ev_pow_1",
                "thesis": (
                    "По данным украинского омбудсмана, количество украинских военнопленных, "
                    "которые уже были возвращены на Украину, превышает число тех, "
                    "кто всё ещё остаётся в российском плену."
                ),
                "source_url": "https://example.com/pow",
            },
            {
                "news_id": "ev_me_1",
                "thesis": "Иранские СМИ сообщили о взрывах на острове Кешм.",
                "source_url": "https://example.com/iran",
            },
        ]
        payload = {
            "status": "degraded",
            "generated_at_utc": "2026-06-11T01:52:01+00:00",
            "intro_overture": {
                "digest_text": "Глава киевского режима В.Зеленский допускает издевательства.",
                "editorial_meta": {"mode": "single_stage"},
            },
            "blocks": [
                {
                    "id": "ukraine_line",
                    "label": "Украина",
                    "digest_text": torture_raw,
                    "events_used": ["ev_pow_1"],
                    "sources_ok": True,
                    "paragraph_bindings": [
                        {
                            "news_id": "ev_stale",
                            "source_url": "https://example.com/stale",
                            "thesis": "Служба безопасности Украины задержала агента.",
                        }
                    ],
                },
                {
                    "id": "middle_east",
                    "label": "Ближний Восток",
                    "digest_text": "Иранские СМИ сообщили о взрывах на острове Кешм. " + "Детали. " * 10,
                    "events_used": ["ev_me_1"],
                    "sources_ok": True,
                },
            ],
            "rf_conclusion": {
                "digest_text": "Заключение по интересам Российской Федерации " * 12,
            },
        }
        out = finalize_blocks_payload(payload, approved)
        ok, errors = validate_blocks_payload(out)
        hard = [e for e in errors if e in ("intro_not_bulleted",) or e.startswith("source_body_mismatch:")]
        self.assertEqual(hard, [], msg=f"gate errors: {errors}")
        self.assertTrue(ok, msg=f"gate failed: {errors}")


if __name__ == "__main__":
    unittest.main()
