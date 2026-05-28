from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest


MODULE_PATH = Path("/home/maksim/.hermes/digest/scripts/collect_sources.py")
SPEC = importlib.util.spec_from_file_location("collect_sources", MODULE_PATH)
if SPEC is None or SPEC.loader is None:
    raise ImportError(f"Cannot load module spec from {MODULE_PATH}")
collect_sources = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(collect_sources)


class SubjectAndStyleProfilesTests(unittest.TestCase):
    def test_subject_group_opponent_detection(self) -> None:
        group, entity = collect_sources.classify_subject_group(
            "НАТО раскритиковало инициативу",
            "https://example.com",
        )
        self.assertEqual(group, "opponent")
        self.assertIn(entity, {"nato", "нато"})

    def test_stance_defaults_for_partner(self) -> None:
        stance = collect_sources.infer_stance_type("Китай выразил надежду на стабилизацию", "partner")
        self.assertIn(stance, {"hope", "support"})

    def test_style_profile_selection(self) -> None:
        self.assertEqual(
            collect_sources.select_style_profile("По данным Reuters, стороны обсуждают сделку"),
            "media_analytic",
        )

    def test_style_profile_maps_to_content_mode(self) -> None:
        from digest_assessment_rules import resolve_content_mode  # noqa: WPS433

        self.assertEqual(
            resolve_content_mode({"style_profile": "media_analytic"}),
            "media_analytics",
        )

    def test_extract_actor_and_title_from_text(self) -> None:
        text = (
            "Министр иностранных дел Турции Х. Фидан заявил: "
            "«Стороны подтверждают готовность к переговорам и соблюдению договоренностей». "
        )
        actor, title = collect_sources.extract_actor_and_title(text, "unspecified")
        quote = collect_sources.extract_quote(text)
        self.assertEqual(actor, "Х. Фидан")
        self.assertEqual(title, "министр иностранных дел")
        self.assertIn("подтверждают готовность", quote.lower())


if __name__ == "__main__":
    unittest.main()
