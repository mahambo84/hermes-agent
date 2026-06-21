import unittest
from unittest.mock import patch

import collector
from collector import GlobalRateLimiter, fetch_history_resilient


class _FakeFloodWait(Exception):
    def __init__(self, value: int):
        super().__init__(f"FloodWait:{value}")
        self.value = value


class _FakeMessage:
    def __init__(self, message_id: int):
        self.id = message_id


class TestCollectorResilience(unittest.IsolatedAsyncioTestCase):
    async def test_returns_empty_status_when_probe_has_no_messages(self):
        async def _fake_fetch_history(client, username, limit):
            return []

        with patch.object(collector, "fetch_history", _fake_fetch_history):
            result = await fetch_history_resilient(
                client=object(),
                username="channel",
                limit=10,
                probe_limit=2,
                max_retries_per_chat=2,
                base_delay_sec=0.01,
                rate_limiter=GlobalRateLimiter(10_000),
            )

        self.assertEqual(result.status, "empty")
        self.assertEqual(result.messages, [])

    async def test_uses_probe_as_partial_when_full_fetch_fails(self):
        calls = {"count": 0}

        async def _fake_fetch_history(client, username, limit):
            calls["count"] += 1
            if calls["count"] == 1:
                return [_FakeMessage(1), _FakeMessage(2)]
            raise RuntimeError("temporary failure")

        with patch.object(collector, "fetch_history", _fake_fetch_history):
            result = await fetch_history_resilient(
                client=object(),
                username="channel",
                limit=20,
                probe_limit=2,
                max_retries_per_chat=0,
                base_delay_sec=0.01,
                rate_limiter=GlobalRateLimiter(10_000),
            )

        self.assertEqual(result.status, "partial_probe_only")
        self.assertEqual(len(result.messages), 2)

    async def test_floodwait_exhausted_status(self):
        async def _fake_fetch_history(client, username, limit):
            raise _FakeFloodWait(1)

        with patch.object(collector, "fetch_history", _fake_fetch_history), patch.object(
            collector, "FloodWait", _FakeFloodWait
        ):
            result = await fetch_history_resilient(
                client=object(),
                username="channel",
                limit=10,
                probe_limit=2,
                max_retries_per_chat=1,
                base_delay_sec=0.01,
                rate_limiter=GlobalRateLimiter(10_000),
            )

        self.assertEqual(result.status, "floodwait_exhausted")
        self.assertGreaterEqual(result.flood_wait_count, 1)


if __name__ == "__main__":
    unittest.main()
