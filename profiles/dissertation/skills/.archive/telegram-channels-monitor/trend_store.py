#!/usr/bin/env python3
"""
Хранилище трендов тем между запусками.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass
class TrendStore:
    path: Path
    data: dict[str, int]

    @classmethod
    def load(cls, path: Path) -> "TrendStore":
        if not path.exists():
            return cls(path=path, data={})
        try:
            parsed = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(parsed, dict):
                normalized = {str(k): int(v) for k, v in parsed.items() if isinstance(v, int) or str(v).isdigit()}
                return cls(path=path, data=normalized)
        except Exception:
            pass
        return cls(path=path, data={})

    def trend_delta(self, topic: str, current_count: int) -> int:
        previous = int(self.data.get(topic, 0))
        return int(current_count) - previous

    def save_counts(self, counts: dict[str, int]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(counts, ensure_ascii=False, indent=2, sort_keys=True),
            encoding="utf-8",
        )
