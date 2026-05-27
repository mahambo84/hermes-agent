#!/usr/bin/env python3
"""Load and compose digest block assembly prompt templates."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"
BLOCKS_DIR = PROMPTS_DIR / "blocks"


@lru_cache(maxsize=1)
def load_analytical_brief_core() -> str:
    path = PROMPTS_DIR / "analytical_brief_core.txt"
    if path.is_file():
        return path.read_text(encoding="utf-8").strip()
    return ""


def load_block_prompt(name: str, **variables: str | int) -> str:
    """Load prompts/blocks/{name}.txt with {var} substitution."""
    path = BLOCKS_DIR / f"{name}.txt"
    if not path.is_file():
        raise FileNotFoundError(f"block prompt not found: {path}")
    text = path.read_text(encoding="utf-8").strip()
    core = load_analytical_brief_core()
    merged = f"{core}\n\n{text}" if core else text
    safe = {k: str(v) for k, v in variables.items()}
    try:
        return merged.format(**safe)
    except KeyError:
        return merged
