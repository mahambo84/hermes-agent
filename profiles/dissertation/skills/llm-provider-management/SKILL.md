---
name: llm-provider-management
description: Complete LLM provider infrastructure management including local/cloud switching, LMStudio integration, connectivity diagnostics, and multi-provider orchestration
version: 2.0.0
author: Local Workflow
license: MIT
metadata:
  hermes:
    tags: [llm, providers, inference, model-management]
    category: mlops
---

# LLM Provider Management

## Overview

Complete infrastructure for managing multiple LLM providers including local and cloud switching, LMStudio integration, connectivity diagnostics, and multi-provider orchestration.

**Four Main Components**:
1. Multi-Provider Switching — Local/cloud model provider selection
2. LMStudio Integration — LMStudio-based local model management
3. Connectivity Diagnostics — Connection troubleshooting for all providers
4. Multi-Provider Orchestration — Coordinated switching between providers

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                  LLM Provider Management                      │
├─────────────────────────────────────────────────────────────┤
│  Provider Configuration                                      │
│  ├── Local Providers (LMStudio, Ollama)                      │
│  ├── Cloud Providers (OpenRouter, GigaChat)                  │
│  └── Fallback Chains (primary -> secondary -> tertiary)      │
├─────────────────────────────────────────────────────────────┤
│  Switching Logic                                             │
│  ├── Circuit Breaker (3 failures -> 10 min cooldown)         │
│  ├── Health Checks (latency, error rate)                     │
│  └── Model Selection (by task type)                          │
├─────────────────────────────────────────────────────────────┤
│  Diagnostics                                                 │
│  ├── Connectivity Tests                                      │
│  ├── Latency Profiling                                        │
│  └── Error Pattern Recognition                                │
└─────────────────────────────────────────────────────────────┘
```

## When to Use

Use this skill when:
- Switching between local and cloud LLM providers
- Troubleshooting model connectivity issues
- Managing LMStudio-based local model deployments
- Setting up multi-provider fallback chains
- Diagnosing provider-specific errors (timeout, auth, rate limit)

## Labeled Subsections

### Multi-Provider Switching (model-provider-switch)

System for switching between local and cloud model providers.

**Providers Configured**:
1. Local (ACTIVE): http://192.168.2.107:1234/v1 with NVIDIA RTX 3090
2. OpenRoute.ai: https://api.openroute.ai/v1 via OpenRouter
3. GigaChat: http://localhost:8080/v1 with 3 models

**Usage**:
```bash
python3 /tmp/providers_config.py set <provider>
python3 /tmp/use_model.py list
python3 /tmp/use_model.py use "<model_name>"
```

### Local Model Workflow (local-model-workflow)

Workflow for using local OpenAI-compatible models at 192.168.2.107:1234.

**Endpoint**: http://192.168.2.107:1234/v1
**Config Path**: /tmp/model_config.json
**Format**: OpenAI-compatible API

**Steps**:
1. Check configuration: `cat /tmp/model_config.json`
2. Use local endpoint for inference
3. Switch modes by updating config.json

**Notes**:
- Local model endpoint: http://192.168.2.107:1234/v1
- Config path: /tmp/model_config.json
- OpenAI-compatible API format

### Multi-Provider Model Switching System (multi-provider-model-switching)

Multi-provider switching system for local, OpenRoute.ai, and GigaChat with automatic environment configuration.

**Security Level**: internal

#### Providers Configured

| Provider | API Base | Hardware/Notes |
|----------|----------|----------------|
| **Local** | http://192.168.2.107:1234/v1 | NVIDIA RTX 3090 12GB, 5 local models |
| **OpenRoute.ai** | https://api.openroute.ai/v1 | 3 OpenRouter models via OpenRouter API |
| **GigaChat** | http://localhost:8080/v1 | MAX/Pro/Lite variants (32K/8K/2K context) |

#### Environment Variables

- `OPENROUTER_API_KEY` — OpenRoute.ai authentication
- `GIGACHAT_API_KEY` — GigaChat authentication
- Local provider: auto-configured, no additional auth required

#### Usage Examples

**Python API**:
```python
from pathlib import Path
import json

# Load and set provider
config = json.load(open('/tmp/providers_config.json'))
config['active_provider'] = 'local'  # or 'openroute', 'gigachat'
# Environment variables are automatically set
```

**CLI Commands**:
```bash
# List all providers
python3 /tmp/providers_config.py list

# Switch active provider
python3 /tmp/providers_config.py set <provider_name>

# List models for active provider
python3 /tmp/use_model.py list

# Use specific model
python3 /tmp/use_model.py use "<model_name>"
```

#### Files Created

- `/tmp/providers_config.py` — Main configuration manager
- `/tmp/use_model.py` — Model usage interface
- `/tmp/providers_config.json` — Active configuration state

#### Troubleshooting

**Model Not Found (404)**:
1. Check model availability via provider API
2. Look for newer versions of same model family
3. Update configuration with available alternative
4. See `model-connectivity-diagnostics` skill for detailed troubleshooting

**Authentication Issues**:
- Verify API keys in environment variables
- Check `.env` file for correct variable names
- Ensure keys have not expired

**Network Connectivity**:
- Test provider endpoint with `curl`
- Check DNS resolution if endpoints fail to resolve
- Consider local fallback providers

#### Key Features

- Automatic environment variable configuration
- Provider and model validation
- Hardware-aware provider selection
- Support for OpenAI-compatible APIs

### LMStudio Integration (lmstudio-integration)

LMStudio-based local model management and switching.

**Features**:
- Local GGUF model hosting
- Model library management
- Inference optimization
- API compatibility with OpenAI format

**Configuration**:
- LMStudio server: http://localhost:1234/v1 (or custom port)
- Model selection via UI or CLI
- Context window configuration per model

### Connectivity Diagnostics (model-connectivity-diagnostics)

Connection troubleshooting for all LLM providers.

**Diagnostic Checks**:
1. Provider endpoint reachability (curl test)
2. Authentication validity (token check)
3. Rate limit status (headers inspection)
4. Latency profiling (response time measurement)

**Common Issues**:
- Timeout errors: Check network, VPN, proxy settings
- Authentication failures: Verify API keys, tokens
- Rate limit exceeded: Implement backoff, use fallback provider
- Connection refused: Check if service is running on expected port

### Multi-Provider Orchestration (multi-provider-model-switching)

Coordinated switching between multiple providers with circuit breaker patterns.

**Circuit Breaker Logic**:
- 3 consecutive failures -> Open circuit for 10 minutes
- Automatic fallback to next provider in chain
- Circuit reset on successful request

**Fallback Chain Example**:
Primary: LMStudio (local, fast)
Secondary: GigaChat (local alternative)
Tertiary: OpenRouter (cloud fallback)

**Task-Based Selection**:
- Lead sentence generation: LMStudio (speed priority)
- Assessment batch processing: LMStudio or GigaChat
- Translation (Arabic->Russian): LMStudio qwen3.5
- Editorial gate: No LLM required
- Topic brief multi-perspective: LMStudio

## Circuit Breaker Implementation

```python
# Circuit breaker state tracking
circuit_state = {
    "provider": "lmstudio",
    "state": "closed",  # closed, open, half-open
    "failure_count": 0,
    "last_failure_time": None
}

def check_circuit(provider):
    if circuit_state["provider"] == provider and circuit_state["state"] == "open":
        now = datetime.now()
        if circuit_state["last_failure_time"]:
            elapsed = (now - circuit_state["last_failure_time"]).total_seconds()
            if elapsed > 600:  # 10 minute cooldown
                circuit_state["state"] = "half-open"
                return True
        return False
    return True

def record_failure(provider):
    circuit_state["failure_count"] += 1
    if circuit_state["failure_count"] >= 3:
        circuit_state["state"] = "open"
        circuit_state["last_failure_time"] = datetime.now()
```

## Provider Selection Strategy

**By Task Type**:
| Task | Primary | Fallback | Rationale |
|------|---------|----------|-----------|
| Lead sentence (fast) | LMStudio | GigaChat | Speed priority |
| Assessment (batch) | LMStudio | OpenRouter | Cost efficiency |
| Translation | LMStudio qwen3.5 | OpenRouter | Domain expertise |
| Editorial gate | None | None | Rule-based only |
| Topic brief | LMStudio | GigaChat | Multi-perspective |

**Circuit Breaker**: 3 consecutive primary failures -> 10 minute skip -> fallback

**State Tracking**: `runtime/model_circuit_state.json`

## References

- references/provider_configuration.md — Provider setup and configuration
- references/connectivity_diagnostics.md — Connection troubleshooting guide
- references/circuit_breaker_patterns.md — Circuit breaker implementation details

## Related Skills

- military-digest-workflow — Uses multi-provider switching for digest LLM tasks
- hermes-debugging — Debugging methodology for provider issues
- advanced-web-scraping — Alternative when providers are unavailable

## Best Practices

1. **Always have fallback** — Never rely on single provider
2. **Track circuit state** — Log failures for debugging
3. **Test connectivity regularly** — Health checks prevent surprises
4. **Match provider to task** — Don't use cloud for simple local tasks
5. **Monitor costs** — Cloud usage can add up quickly

## Common Scenarios

### Local Provider Unreachable

Symptom: Connection refused to http://localhost:1234/v1

Root Cause: LMStudio server not running or wrong port

Fix: Start LMStudio server or update endpoint configuration

### Cloud API Rate Limit

Symptom: 429 Too Many Requests from OpenRouter

Root Cause: Exceeded rate limit or quota

Fix: Implement exponential backoff, switch to local provider

### Authentication Failure

Symptom: 401 Unauthorized from provider

Root Cause: Invalid API key or expired token

Fix: Refresh credentials, check environment variables
