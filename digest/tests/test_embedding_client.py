from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import unittest
from unittest import mock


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
        self.assertEqual(result.get("embedding_batches"), 0)

    def test_batches_aggregate_vectors(self) -> None:
        texts = [f"text-{i}" for i in range(5)]
        call_sizes: list[int] = []

        def fake_batch(*, texts, base_url, model, timeout_sec=12, retries=2):
            call_sizes.append(len(texts))
            return {
                "ok": True,
                "vectors": [[float(i)] for i in range(len(texts))],
                "latency_ms": 1,
                "error": None,
            }

        with mock.patch.object(embedding_client, "_embed_texts_single_batch", side_effect=fake_batch):
            result = embedding_client.embed_texts(
                texts,
                "http://127.0.0.1:1234/v1",
                "text-embedding-mxbai-embed-large-v1",
                batch_size=2,
            )
        self.assertTrue(result["ok"])
        self.assertEqual(len(result["vectors"]), 5)
        self.assertEqual(result["embedding_batches"], 3)
        self.assertEqual(call_sizes, [2, 2, 1])

    def test_batch_failure_reports_index(self) -> None:
        texts = ["a", "b", "c", "d"]

        def fake_batch(*, texts, base_url, model, timeout_sec=12, retries=2):
            if len(texts) == 2 and texts[0] == "c":
                return {"ok": False, "vectors": [], "latency_ms": 12, "error": "timed out"}
            return {
                "ok": True,
                "vectors": [[1.0] for _ in texts],
                "latency_ms": 1,
                "error": None,
            }

        with mock.patch.object(embedding_client, "_embed_texts_single_batch", side_effect=fake_batch):
            result = embedding_client.embed_texts(
                texts,
                "http://127.0.0.1:1234/v1",
                "model",
                batch_size=2,
            )
        self.assertFalse(result["ok"])
        self.assertIn("batch_1:", result.get("error", ""))
        self.assertEqual(result.get("embedding_failed_at_offset"), 2)
        self.assertEqual(len(result.get("vectors") or []), 2)


if __name__ == "__main__":
    unittest.main()
