"""Unit tests for the "custom" provider profile's LM Studio reasoning wiring.

Live bug found 2026-07-04: delegated sub-agents always report
provider="custom" (tools/delegate_tool.py's endpoint-identity handling),
indistinguishable at this layer from a real Ollama/vLLM/llama.cpp endpoint.
The profile previously always emitted the Ollama-style extra_body.think
toggle, which LM Studio's OpenAI-compatible endpoint doesn't recognize
(silently ignored) - so reasoning_config never actually disabled reasoning
for any delegated call routed at an LM Studio server, regardless of what
the caller requested. The profile now probes /api/v1/models capabilities
and switches to LM Studio's real top-level reasoning_effort vocabulary
when the probe succeeds, falling back to the original think=False
behavior only when it doesn't (a genuine non-LM-Studio custom endpoint).
"""

from __future__ import annotations

from unittest.mock import patch

import pytest


@pytest.fixture
def custom_profile():
    """Resolve the registered "custom" provider profile.

    Going through providers.get_provider_profile keeps the test honest -
    if someone replaces the registered class with a plain ProviderProfile,
    every assertion below collapses.
    """
    import model_tools  # noqa: F401
    import providers

    profile = providers.get_provider_profile("custom")
    assert profile is not None, "custom provider profile must be registered"
    return profile


class TestCustomProfileLmstudioReasoning:
    def test_disabled_maps_to_reasoning_effort_none_when_lmstudio_detected(self, custom_profile):
        with patch(
            "hermes_cli.models.lmstudio_model_reasoning_options",
            return_value=["off", "on"],
        ):
            extra_body, top_level = custom_profile.build_api_kwargs_extras(
                reasoning_config={"enabled": False},
                model="qwen/qwen3.6-35b-a3b",
                base_url="http://192.168.2.107:1234/v1",
            )
        assert top_level == {"reasoning_effort": "none"}
        assert "think" not in extra_body

    def test_enabled_medium_maps_to_reasoning_effort_medium(self, custom_profile):
        with patch(
            "hermes_cli.models.lmstudio_model_reasoning_options",
            return_value=["off", "on"],
        ):
            extra_body, top_level = custom_profile.build_api_kwargs_extras(
                reasoning_config={"enabled": True, "effort": "medium"},
                model="qwen/qwen3.6-35b-a3b",
                base_url="http://192.168.2.107:1234/v1",
            )
        assert top_level == {"reasoning_effort": "medium"}
        assert extra_body == {}

    def test_unsupported_effort_omitted_not_sent_raw(self, custom_profile):
        # * The original "low" mistake: an effort a toggle model can't
        # * honor must be omitted, never sent raw (LM Studio's server
        # * otherwise logs an unsupported-setting warning and substitutes
        # * "on" itself, silently negating the caller's intent).
        with patch(
            "hermes_cli.models.lmstudio_model_reasoning_options",
            return_value=["off", "on"],
        ):
            extra_body, top_level = custom_profile.build_api_kwargs_extras(
                reasoning_config={"enabled": True, "effort": "low"},
                model="qwen/qwen3.6-35b-a3b",
                base_url="http://192.168.2.107:1234/v1",
            )
        assert top_level == {}
        assert extra_body == {}

    def test_non_lmstudio_endpoint_falls_back_to_think_toggle(self, custom_profile):
        # * A real Ollama/vLLM/llama.cpp endpoint: /api/v1/models probe
        # * fails/returns empty, so the original think=false behavior must
        # * be preserved exactly - no regression for actual Ollama users.
        with patch(
            "hermes_cli.models.lmstudio_model_reasoning_options",
            return_value=[],
        ):
            extra_body, top_level = custom_profile.build_api_kwargs_extras(
                reasoning_config={"enabled": False},
                model="qwen3:14b",
                base_url="http://localhost:11434/v1",
            )
        assert extra_body == {"think": False}
        assert top_level == {}

    def test_no_model_or_base_url_falls_back_to_think_toggle(self, custom_profile):
        # * Callers that don't pass model/base_url (or pass None) must not
        # * crash and must preserve legacy behavior.
        extra_body, top_level = custom_profile.build_api_kwargs_extras(
            reasoning_config={"enabled": False},
        )
        assert extra_body == {"think": False}
        assert top_level == {}

    def test_ollama_num_ctx_still_applied_alongside_reasoning(self, custom_profile):
        with patch(
            "hermes_cli.models.lmstudio_model_reasoning_options",
            return_value=[],
        ):
            extra_body, top_level = custom_profile.build_api_kwargs_extras(
                reasoning_config={"enabled": False},
                ollama_num_ctx=8192,
                model="qwen3:14b",
                base_url="http://localhost:11434/v1",
            )
        assert extra_body["options"]["num_ctx"] == 8192
        assert extra_body["think"] is False
