"""Custom / Ollama (local) provider profile.

Covers any endpoint registered as provider="custom", including local
Ollama instances. Key quirks:
  - ollama_num_ctx → extra_body.options.num_ctx (local context window)
  - reasoning_config disabled → extra_body.think = False (Ollama/vLLM/
    llama.cpp convention)

Live bug found 2026-07-04: delegated sub-agents always report
provider="custom" (tools/delegate_tool.py's endpoint-identity handling),
even when their base_url points at an LM Studio server — indistinguishable
from a real Ollama endpoint at this layer. This profile used to always emit
the Ollama-style extra_body.think=False, which LM Studio's OpenAI-compatible
endpoint doesn't recognize (silently ignored — reasoning stayed on
regardless of reasoning_config). We now probe the endpoint's
/api/v1/models capabilities (LM-Studio-specific, safely returns [] for any
non-LM-Studio server) and, when it responds, use LM Studio's real
reasoning_effort vocabulary instead — the same resolution
run_agent.AIAgent._lmstudio_reasoning_options_cached() uses for
provider="lmstudio" directly, so a delegated call and its parent agent
can't drift. Falls back to the original think=False behavior when the
probe is empty (genuine Ollama/vLLM/llama.cpp/other custom endpoint).
"""

import time
from typing import Any

from providers import register_provider
from providers.base import ProviderProfile

# * Keyed on (model, base_url) so a per-request probe isn't needed. Mirrors
# * run_agent.AIAgent._lmstudio_reasoning_options_cached()'s cache contract:
# * non-empty (real LM Studio, capabilities don't change) cached forever,
# * empty (probe failure OR genuinely non-LM-Studio endpoint) retried after
# * 60s rather than on every single request.
_LM_REASONING_OPTS_CACHE: dict[tuple[str, str], tuple[list[str], float]] = {}


def _lmstudio_allowed_reasoning_options(model: str, base_url: str) -> list[str]:
    key = (model, base_url)
    cached = _LM_REASONING_OPTS_CACHE.get(key)
    if cached is not None:
        opts, ts = cached
        if opts or (time.monotonic() - ts) < 60:
            return opts
    try:
        from hermes_cli.models import lmstudio_model_reasoning_options
        opts = lmstudio_model_reasoning_options(model, base_url)
    except Exception:
        opts = []
    _LM_REASONING_OPTS_CACHE[key] = (opts, time.monotonic())
    return opts


class CustomProfile(ProviderProfile):
    """Custom/Ollama local provider — think=false and num_ctx support."""

    def build_api_kwargs_extras(
        self,
        *,
        reasoning_config: dict | None = None,
        ollama_num_ctx: int | None = None,
        model: str | None = None,
        base_url: str | None = None,
        **ctx: Any,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        extra_body: dict[str, Any] = {}
        top_level: dict[str, Any] = {}

        # Ollama context window
        if ollama_num_ctx:
            options = extra_body.get("options", {})
            options["num_ctx"] = ollama_num_ctx
            extra_body["options"] = options

        if reasoning_config and isinstance(reasoning_config, dict):
            allowed_options = (
                _lmstudio_allowed_reasoning_options(model, base_url)
                if model and base_url else []
            )
            if allowed_options:
                from agent.lmstudio_reasoning import resolve_lmstudio_effort

                effort = resolve_lmstudio_effort(reasoning_config, allowed_options)
                if effort is not None:
                    top_level["reasoning_effort"] = effort
            else:
                # Not an LM Studio endpoint (or probe failed) — original
                # Ollama/vLLM/llama.cpp convention.
                _effort = (reasoning_config.get("effort") or "").strip().lower()
                _enabled = reasoning_config.get("enabled", True)
                if _effort == "none" or _enabled is False:
                    extra_body["think"] = False

        return extra_body, top_level

    def fetch_models(
        self,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout: float = 8.0,
    ) -> list[str] | None:
        """Custom/Ollama: base_url is user-configured; fetch if set."""
        if not (base_url or self.base_url):
            return None
        return super().fetch_models(api_key=api_key, base_url=base_url, timeout=timeout)


custom = CustomProfile(
    name="custom",
    aliases=(
        "ollama",
        "local",
        "vllm",
        "llamacpp",
        "llama.cpp",
        "llama-cpp",
    ),
    env_vars=(),  # No fixed key — custom endpoint
    base_url="",  # User-configured
    # Without this, no max_tokens is sent and Ollama falls back to its internal
    # num_predict=128, truncating responses after a few tokens (#39281). This is
    # only a floor used when the user hasn't set model.max_tokens — they can
    # override per-model — so we set it generously rather than lowballing it.
    default_max_tokens=65536,
)

register_provider(custom)
