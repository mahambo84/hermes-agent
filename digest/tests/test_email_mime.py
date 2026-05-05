"""Тесты MIME-сборки email-репро + outbox storage.

Покрытие:
* email_repro.build_mime — обязательные заголовки и multipart/alternative
* email_outbox enqueue/list — корректное создание pending записи и
  переходы между папками после drain (с моком SMTP).
"""
from __future__ import annotations

import importlib.util
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock


REPRO_PATH = Path("/home/maksim/.hermes/digest/scripts/email_repro.py")
OUTBOX_PATH = Path("/home/maksim/.hermes/digest/scripts/email_outbox.py")


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


class EmailReproMimeTests(unittest.TestCase):
    """Проверка обязательных заголовков и multipart структуры."""

    def setUp(self) -> None:
        self.repro = _load("email_repro", REPRO_PATH)

    def test_basic_headers_present(self) -> None:
        env = {
            "YANDEX_EMAIL": "bot@example.com",
            "EMAIL_HOME_ADDRESS": "owner@example.com",
        }
        draft = {"subject": "[Hermes] T", "body_text": "Тест русского текста"}
        msg = self.repro.build_mime(env, draft, "to@example.com")
        for h in ("From", "To", "Subject", "Reply-To", "Date", "Message-ID", "MIME-Version", "List-Unsubscribe"):
            self.assertIsNotNone(msg[h], f"missing header: {h}")
        self.assertIn("bot@example.com", msg["From"])
        self.assertIn("owner@example.com", msg["Reply-To"])

    def test_multipart_alternative_when_html(self) -> None:
        env = {"YANDEX_EMAIL": "bot@example.com"}
        draft = {"subject": "T", "body_text": "plain", "body_html": "<b>html</b>"}
        msg = self.repro.build_mime(env, draft, "to@example.com")
        self.assertTrue(msg.is_multipart())
        types = [p.get_content_type() for p in msg.walk()]
        self.assertIn("text/plain", types)
        self.assertIn("text/html", types)

    def test_quoted_printable_for_russian(self) -> None:
        env = {"YANDEX_EMAIL": "bot@example.com"}
        draft = {"subject": "T", "body_text": "Привет мир"}
        msg = self.repro.build_mime(env, draft, "to@example.com")
        plain = next(p for p in msg.walk() if p.get_content_type() == "text/plain")
        cte = plain["Content-Transfer-Encoding"]
        self.assertIn(cte, ("quoted-printable", "8bit", "base64"))


class EmailOutboxTests(unittest.TestCase):
    """Outbox lifecycle с подменой путей."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.outbox = _load("email_outbox", OUTBOX_PATH)
        self.outbox.OUTBOX_ROOT = self.tmp
        self.outbox.OUTBOX_PENDING = self.tmp / "pending"
        self.outbox.OUTBOX_SENT = self.tmp / "sent"
        self.outbox.OUTBOX_FAILED = self.tmp / "failed"
        self.outbox.OUTBOX_LOG = self.tmp / "outbox.log"
        self.outbox.ensure_dirs()

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _make_eml(self) -> Path:
        eml = self.tmp / "raw.eml"
        eml.write_bytes(
            b"From: a@x\r\nTo: b@y\r\nSubject: smoke\r\n\r\nbody\r\n"
        )
        return eml

    def test_enqueue_creates_files(self) -> None:
        eml = self._make_eml()
        rec_id = self.outbox.enqueue(eml, "to@x", subject="smoke", job_id="job1")
        self.assertTrue((self.outbox.OUTBOX_PENDING / f"{rec_id}.eml").exists())
        meta = json.loads((self.outbox.OUTBOX_PENDING / f"{rec_id}.meta.json").read_text())
        self.assertEqual(meta["recipient"], "to@x")
        self.assertEqual(meta["job_id"], "job1")

    def test_drain_success_moves_to_sent(self) -> None:
        eml = self._make_eml()
        rec_id = self.outbox.enqueue(eml, "to@x")
        with mock.patch.object(
            self.outbox, "_send_via_channel", return_value={"ok": True, "channel": "yandex", "elapsed_ms": 10}
        ):
            result = self.outbox.drain()
        self.assertEqual(result["sent"], 1)
        self.assertEqual(result["still_pending"], 0)
        self.assertTrue((self.outbox.OUTBOX_SENT / f"{rec_id}.eml").exists())

    def test_drain_failure_schedules_retry(self) -> None:
        eml = self._make_eml()
        rec_id = self.outbox.enqueue(eml, "to@x")
        with mock.patch.object(
            self.outbox, "_send_via_channel",
            return_value={"ok": False, "channel": "yandex", "error": "Timed out", "error_type": "TimeoutError"},
        ):
            result = self.outbox.drain()
        self.assertEqual(result["sent"], 0)
        self.assertEqual(result["still_pending"], 1)
        self.assertTrue((self.outbox.OUTBOX_PENDING / f"{rec_id}.eml").exists())
        meta = json.loads((self.outbox.OUTBOX_PENDING / f"{rec_id}.meta.json").read_text())
        self.assertEqual(meta["attempts"], 1)
        self.assertGreater(meta["next_attempt_at"], meta["enqueued_at"])


if __name__ == "__main__":
    unittest.main()
