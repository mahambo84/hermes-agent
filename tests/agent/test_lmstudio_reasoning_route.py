"""Tests for agent.lmstudio_reasoning.is_lmstudio_route.

Live bug found 2026-07-04: delegated sub-agents' runtime provider collapses
to "custom" (tools/delegate_tool.py's endpoint-identity handling) even when
their base_url points at the same LM Studio server as the parent agent
(provider="lmstudio"). Gating reasoning_effort support purely on the literal
"lmstudio" string caused every delegated call to silently skip
reasoning_effort entirely, always falling back to the model's own default
regardless of the caller's reasoning_config - defeating an operator's
attempt to disable reasoning for a digest pipeline whose per-event work
runs entirely through delegated sub-agents.
"""

from __future__ import annotations

from agent.lmstudio_reasoning import is_lmstudio_route


def test_lmstudio_provider_is_a_route() -> None:
    assert is_lmstudio_route("lmstudio") is True


def test_custom_provider_is_a_route() -> None:
    # Delegated sub-agents report provider="custom" even when routed at an
    # LM Studio base_url.
    assert is_lmstudio_route("custom") is True


def test_case_and_whitespace_insensitive() -> None:
    assert is_lmstudio_route(" LMStudio ") is True
    assert is_lmstudio_route(" Custom ") is True


def test_other_providers_are_not_routes() -> None:
    assert is_lmstudio_route("openrouter") is False
    assert is_lmstudio_route("anthropic") is False
    assert is_lmstudio_route("openai") is False


def test_none_and_empty_are_not_routes() -> None:
    assert is_lmstudio_route(None) is False
    assert is_lmstudio_route("") is False
