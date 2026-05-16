from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest

MODULE_PATH = Path("/home/maksim/.hermes/digest/scripts/vector_clustering.py")
SPEC = importlib.util.spec_from_file_location("vector_clustering", MODULE_PATH)
if SPEC is None or SPEC.loader is None:
    raise ImportError(f"Cannot load module spec from {MODULE_PATH}")
vector_clustering = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(vector_clustering)


class VectorClusteringTests(unittest.TestCase):
    def test_cosine_similarity_basic(self) -> None:
        self.assertGreater(vector_clustering.cosine_similarity([1.0, 0.0], [0.9, 0.1]), 0.9)

    def test_cluster_vectors(self) -> None:
        ids = ["a", "b", "c"]
        vectors = [[1.0, 0.0], [0.99, 0.01], [0.0, 1.0]]
        result = vector_clustering.cluster_vectors(ids, vectors, threshold_dup=0.98, threshold_update=0.8)
        self.assertIn("cluster_of", result)
        self.assertEqual(result["cluster_of"]["a"], result["cluster_of"]["b"])


if __name__ == "__main__":
    unittest.main()
