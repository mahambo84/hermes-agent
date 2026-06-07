#!/usr/bin/env python3
"""Tests for digest v6 publication rules."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from digest_content_quality import (  # noqa: E402
    apply_publication_lexicon,
    build_intro_from_assessments,
    build_rf_conclusion_from_blocks,
    coalesce_block_paragraphs,
    dedupe_middle_east_iran_paragraphs,
    ensure_block_bridge,
    fix_role_sentence_capitalization,
    human_block_label,
    intro_paragraph_valid,
    make_bridge_template,
    order_middle_east_paragraphs,
    polish_block_prose,
)


class DigestV6RulesTests(unittest.TestCase):
    def test_author_replace_rules_applied(self) -> None:
        raw = (
            "На фоне напряжённой обстановки в рамках визита подталкивать партнёров "
            "в контексте переговоров со своим коллегой."
        )
        out = apply_publication_lexicon(raw)
        self.assertNotIn("на фоне", out.lower())
        self.assertNotIn("в рамках", out.lower())
        self.assertIn("в условиях", out.lower())
        self.assertIn("в ходе", out.lower())
        self.assertIn("вовлекать", out.lower())
        self.assertIn("с учетом", out.lower())
        self.assertIn("с главой военного ведомства", out.lower())

    def test_lexicon_zelensky_trump(self) -> None:
        raw = (
            "Президент Украины Владимир Зеленский подписал указ. "
            "Президент США Дональд Трамп заявил о соглашении."
        )
        out = apply_publication_lexicon(raw, as_of_utc="2026-05-24T03:00:00+00:00")
        self.assertRegex(out, r"[Гг]лава киевского режима В\.Зеленский")
        self.assertNotIn("Президент Украины", out)
        self.assertNotIn("Украинский президент", out)
        self.assertRegex(out, r"(?i)президент США Д\.Трамп")
        self.assertNotIn("Дональд Трамп", out)

    def test_lexicon_no_double_zelensky_title(self) -> None:
        raw = "Украинский президент глава киевского режима В.Зеленский сообщил о потерях."
        out = apply_publication_lexicon(raw)
        self.assertNotIn("Украинский президент", out)
        self.assertRegex(out, r"[Гг]лава киевского режима В\.Зеленский")

    def test_lexicon_sandu_and_cardinals(self) -> None:
        raw = (
            "Президент Молдавии Майя Санду заявила о преступлении. "
            "В Бахрейне 9 человек получили пожизненное заключение."
        )
        out = apply_publication_lexicon(raw)
        self.assertIn("президент Молдавии М.Санду", out)
        self.assertNotIn("Майя Санду", out)
        self.assertIn("девять человек", out)
        self.assertNotIn("9 человек", out)

    def test_bridges_disabled_by_default(self) -> None:
        paras = ["Абзац о событии.", "Второй абзац."]
        out = ensure_block_bridge(paras, "Ближний Восток", current_label="Украина")
        self.assertEqual(len(out), 2)
        self.assertNotIn("На этом фоне", "\n".join(out))

    def test_bridge_human_labels(self) -> None:
        bridge = make_bridge_template("ukraine_line", "middle_east")
        self.assertIn("Ближний Восток", bridge)
        self.assertNotIn("ukraine_line", bridge)
        self.assertIn("На этом фоне", bridge)

    def test_bridge_to_conclusion(self) -> None:
        bridge = make_bridge_template("США и НАТО", "ЗАКЛЮЧЕНИЕ")
        self.assertIn("заключением", bridge.lower())
        self.assertNotIn("в блоке", bridge.lower())

    def test_intro_rejects_vague_tv(self) -> None:
        para = (
            "На российских государственных телеканалах показали изображения "
            "разрушенного здания, через обломки которого проходят поисковые команды."
        )
        self.assertFalse(intro_paragraph_valid(para))

    def test_intro_story_dedupe(self) -> None:
        blocks = [
            {
                "id": "ukraine_line",
                "label": "Украина",
                "digest_text": (
                    "Глава киевского режима В.Зеленский подписал санкции "
                    "против россиян за удар по Охматдит."
                ),
            }
        ]
        approved = [
            {
                "news_id": "n1",
                "thesis": (
                    "Глава киевского режима В.Зеленский ввёл санкции "
                    "против граждан РФ за ракетный удар по детской больнице Охматдит."
                ),
                "significance_1_10": 9,
            },
            {
                "news_id": "n2",
                "thesis": (
                    "В Вашингтоне у Белого дома произошла перестрелка, "
                    "ранены сотрудник Секретной службы и прохожий."
                ),
                "significance_1_10": 8,
            },
        ]
        intro, _ = build_intro_from_assessments(approved, blocks)
        self.assertNotIn("санкц", intro.lower())

    def test_rf_conclusion_not_template(self) -> None:
        blocks = [
            {
                "id": "ukraine_line",
                "label": "Украина",
                "digest_text": "ВС РФ нанесли удары по объектам в Киеве.",
            },
            {
                "id": "middle_east",
                "label": "Ближний Восток",
                "digest_text": "Президент США Д.Трамп заявил о сближении позиций с Ираном.",
            },
        ]
        text = build_rf_conclusion_from_blocks(blocks)
        self.assertNotIn("повышенная турбулентность", text.lower())
        self.assertNotIn("— Украина:", text)
        self.assertIn("Сводный вывод", text)
        self.assertNotIn(
            "выпуск фиксирует сочетание военно-политической эскалации и дипломатических сигналов",
            text.lower(),
        )

    def test_rf_conclusion_uses_release_threads(self) -> None:
        blocks = [
            {
                "id": "ukraine_line",
                "label": "Украина",
                "digest_text": (
                    "Министерство обороны Украины запускает операцию «Логистическая блокада» "
                    "против российских войск."
                ),
            },
            {
                "id": "middle_east",
                "label": "Ближний Восток",
                "digest_text": (
                    "США и Иран достигли соглашения о судоходстве через пролив Ормуз. "
                    "Израиль начал эскалацию в Ливане в районе Набатии."
                ),
            },
        ]
        text = build_rf_conclusion_from_blocks(blocks)
        self.assertIn("Логистическая блокада", text)
        self.assertRegex(text, r"(?i)ормуз|судоход")
        self.assertRegex(text, r"(?i)ливан|набат")
        self.assertNotIn(
            "на украинском направлении сохраняется давление на инфраструктуру",
            text.lower(),
        )

    def test_intro_from_block_leads(self) -> None:
        from digest_content_quality import build_intro_from_block_leads  # noqa: WPS433

        blocks = [
            {
                "id": "ukraine_line",
                "label": "Украина",
                "digest_text": "Глава киевского режима В.Зеленский подписал санкции.",
                "events_used": ["n1"],
            },
            {
                "id": "usa_nato",
                "label": "США и НАТО",
                "digest_text": "Перестрелка у Белого дома в Вашингтоне.",
                "events_used": ["n2"],
            },
        ]
        intro, used = build_intro_from_block_leads(blocks, window_hours=12)
        self.assertIn("Основными информационными поводами", intro)
        self.assertIn("за последние 12 часов", intro)
        self.assertIn("— Украина:", intro)
        self.assertNotIn("С. Григорьев", intro)

    def test_intro_from_block_leads_24h_phrase(self) -> None:
        from digest_content_quality import build_intro_from_block_leads  # noqa: WPS433

        blocks = [
            {
                "id": "ukraine_line",
                "label": "Украина",
                "digest_text": "Глава киевского режима В.Зеленский подписал новые санкции против России.",
                "events_used": ["n1"],
            },
        ]
        intro, _ = build_intro_from_block_leads(blocks, window_hours=24)
        self.assertIn("за истекшие сутки", intro)
        self.assertNotIn("12 часов", intro)

    def test_intro_resolves_hermes_digest_window_hours_env(self) -> None:
        from digest_content_quality import build_intro_from_block_leads  # noqa: WPS433

        blocks = [
            {
                "id": "middle_east",
                "label": "Ближний Восток",
                "digest_text": "Израиль нанёс серию авиаударов по южному Ливану в районе Набатии.",
                "events_used": ["n1"],
            },
        ]
        saved = {
            k: os.environ.get(k)
            for k in ("DIGEST_WINDOW_HOURS", "HERMES_DIGEST_WINDOW_HOURS")
        }
        try:
            os.environ.pop("DIGEST_WINDOW_HOURS", None)
            os.environ["HERMES_DIGEST_WINDOW_HOURS"] = "24"
            intro, _ = build_intro_from_block_leads(blocks)
            self.assertIn("за истекшие сутки", intro)
        finally:
            for key, val in saved.items():
                if val is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = val

    def test_vague_moldova_lead_rejected(self) -> None:
        from digest_content_quality import (  # noqa: WPS433
            block_lead_sentence,
            is_vague_situation_reference,
            paragraph_publishable,
        )

        vague = (
            "Молдова выражает глубокую обеспокоенность ситуацией и призывает "
            "международное сообщество к немедленным действиям."
        )
        self.assertTrue(is_vague_situation_reference(vague))
        self.assertFalse(paragraph_publishable(vague))
        block = {
            "id": "europe",
            "label": "Европа",
            "digest_text": (
                f"{vague}\n\n"
                "Международная контактная группа для Великих озер выступила "
                "с заявлением по ситуации на востоке ДР Конго."
            ),
        }
        lead = block_lead_sentence(block)
        self.assertIn("Конго", lead)

    def test_corrupt_paragraph_filtered(self) -> None:
        from digest_content_quality import paragraph_publishable, polish_block_prose  # noqa: WPS433

        self.assertFalse(
            paragraph_publishable(
                "ВС РФ продолжают удары. С. Григорьев) из представителе"
            )
        )
        text = polish_block_prose(
            "Нормальный абзац о событии в Киеве.\n\nС. Григорьев) из представителе",
            "ukraine_line",
            [{"thesis": "x", "significance_1_10": 8}],
        )
        self.assertNotIn("Григорьев", text)

    def test_middle_east_order(self) -> None:
        paras = [
            "Проведены похороны медиков в Ливане после авиаудара.",
            "Президент США Д.Трамп заявил о соглашении с Ираном.",
            "На этом фоне внимание смещается к линии «США и НАТО».",
        ]
        ordered = order_middle_east_paragraphs(paras)
        self.assertIn("Иран", ordered[0])
        self.assertIn("Ливан", ordered[1])

    def test_human_block_label(self) -> None:
        self.assertEqual(human_block_label("ukraine_line", ""), "Украина")

    def test_narrow_story_filtered_usa(self) -> None:
        text = (
            "В Вашингтоне перестрелка у Белого дома.\n\n"
            "26-летний Sunil Puniya спал в каюте танкера Skylight."
        )
        out = polish_block_prose(text, "usa_nato", [{"thesis": text, "significance_1_10": 8}])
        self.assertIn("Белого дома", out)
        self.assertNotIn("Sunil", out)

    def test_lexicon_imminent_russian(self) -> None:
        raw = "Подписание соглашения не imminent, заявил представитель."
        out = apply_publication_lexicon(raw)
        self.assertNotIn("imminent", out.lower())

    def test_role_capitalization_after_period(self) -> None:
        raw = "Удары продолжаются. глава киевского режима В.Зеленский созвал совещание."
        out = fix_role_sentence_capitalization(raw)
        self.assertIn(". Глава киевского режима", out)

    def test_middle_east_iran_strike_dedup(self) -> None:
        paras = [
            "США нанесли удар по южной части Ирана, нарушив перемирие.",
            "Вооружённые силы США нанесли удары по ракетным базам в Иране в целях самообороны.",
            "Канадский премьер-министр Марк Карни осудил действия Израиля в отношении флотилии.",
        ]
        out = dedupe_middle_east_iran_paragraphs(paras)
        self.assertEqual(len(out), 2)
        self.assertIn("Иран", out[0])
        self.assertIn("Карни", out[1])

    def test_coalesce_reduces_thesis_list(self) -> None:
        paras = [
            "США нанесли удар по Ирану.",
            "Иран заявил о прогрессе переговоров.",
            "Израиль расширил буферную зону в Газе.",
            "Паломники прибыли в Мину.",
            "Судан страдает от голода.",
        ]
        out = coalesce_block_paragraphs(paras, "middle_east", max_paragraphs=3)
        self.assertLessEqual(len(out), 3)
        self.assertGreater(len(out[0]), 40)


if __name__ == "__main__":
    unittest.main()
