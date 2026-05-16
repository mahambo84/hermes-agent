from __future__ import annotations

import tempfile
import unittest
from email.message import EmailMessage
import importlib.util
from pathlib import Path

MODULE_PATH = Path("/home/maksim/.hermes/digest/scripts/run_digest_pipeline.py")
SPEC = importlib.util.spec_from_file_location("run_digest_pipeline", MODULE_PATH)
if SPEC is None or SPEC.loader is None:
    raise ImportError(f"Cannot load module spec from {MODULE_PATH}")
pipeline = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pipeline)


class RunDigestPipelineDeliveryPolicyTests(unittest.TestCase):
    def test_compute_issue_window_key_is_stable_for_same_payload(self) -> None:
        draft = {"publication_date": "2026-05-07 06:30 UTC"}
        key1 = pipeline._compute_issue_window_key(draft, "daily")
        key2 = pipeline._compute_issue_window_key(draft, "daily")
        self.assertEqual(key1, key2)

    def test_resolve_telegram_env_accepts_legacy_names(self) -> None:
        env = {
            "TELEGRAM_BOT_TOKEN": "test-token",
            "TELEGRAM_CHAT_ID": "12345",
        }
        token, chat = pipeline._resolve_telegram_env(env)
        self.assertEqual(token, "test-token")
        self.assertEqual(chat, "12345")

    def test_enqueue_to_outbox_skips_duplicate_idempotency_key(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pipeline.OUTBOX_PENDING = root / "pending"
            pipeline.OUTBOX_SENT = root / "sent"
            pipeline.OUTBOX_FAILED = root / "failed"

            msg = EmailMessage()
            msg["Subject"] = "test"
            msg["From"] = "bot@example.com"
            msg["To"] = "dst@example.com"
            msg.set_content("hello")

            first = pipeline.enqueue_to_outbox(
                msg=msg,
                recipient="dst@example.com",
                subject="test",
                job_id="job-1",
                idempotency_key="digest:window:dst",
            )
            second = pipeline.enqueue_to_outbox(
                msg=msg,
                recipient="dst@example.com",
                subject="test",
                job_id="job-2",
                idempotency_key="digest:window:dst",
            )

            self.assertIsNotNone(first.get("id"))
            self.assertEqual(second.get("status"), "idempotent_skip")


if __name__ == "__main__":
    unittest.main()
