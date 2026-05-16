from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest


MODULE_PATH = Path("/home/maksim/.hermes/digest/scripts/embedding_client.py")
SPEC = importlib.util.spec_from_file_location("embedding_client", MODULE_PATH)
if SPEC is None or SPEC.loader is None:
    raise ImportError(f"Cannot load module spec from {MODULE_PATH}")
embedding_client = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(embedding_client)


class EmbeddingClientTests(unittest.TestCase):
    def test_empty_input(self) -> None:
        result = embedding_client.embed_texts([], "http://127.0.0.1:1234/v1", "text-embedding-mxbai-embed-large-v1")
        self.assertTrue(result["ok"])
        self.assertEqual(result["vectors"], [])


if __name__ == "__main__":
    unittest.main()
