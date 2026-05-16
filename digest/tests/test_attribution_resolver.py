from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest


MODULE_PATH = Path("/home/maksim/.hermes/digest/scripts/attribution_resolver.py")
SPEC = importlib.util.spec_from_file_location("attribution_resolver", MODULE_PATH)
if SPEC is None or SPEC.loader is None:
    raise ImportError(f"Cannot load module spec from {MODULE_PATH}")
attribution_resolver = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(attribution_resolver)


class AttributionResolverTests(unittest.TestCase):
    def test_recover_actor_from_neighbors(self) -> None:
        current = {"statement_actor": "requires_actor_resolution", "statement_actor_title": "requires_title_resolution"}
        neighbors = [{"event_id": "e2", "similarity": 0.91}]
        store = {
            "e2": {
                "citations": [
                    {"statement_actor": "Х. Фидан", "statement_actor_title": "министр иностранных дел"}
                ]
            }
        }
        out = attribution_resolver.recover_actor_from_neighbors(current, neighbors, store)
        self.assertEqual(out["statement_actor"], "Х. Фидан")


if __name__ == "__main__":
    unittest.main()
