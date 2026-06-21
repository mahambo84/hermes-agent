---
name: multi-provider-model-switching
description: Multi-provider model switching system for local, OpenRoute.ai, and GigaChat
category: mlops
security_level: internal
---

# Multi-Provider Model Switching System

## Overview
A reusable system for managing and switching between multiple LLM providers (local, OpenRoute.ai, GigaChat) with automatic environment configuration.

## Providers Configured

### 1. Local Provider (`local`)
- **API Base:** `http://192.168.2.107:1234/v1`
- **Hardware:** NVIDIA RTX 3090 12GB
- **Models:** 5 local models (qwen3.5, yandex-gpt, qwen-coder, embedding models)
- **API Key:** Local (auto-configured)

### 2. OpenRoute.ai Provider (`openroute`)
- **API Base:** `https://api.openroute.ai/v1`
- **Models:** 3 OpenRouter models (Claude 3.5, GPT-4o, GPT-3.5)
- **API Key:** From `OPENROUTE_API_KEY` environment variable

### 3. GigaChat Provider (`gigachat`)
- **API Base:** `http://localhost:8080/v1`
- **Models:** 
  - GigaChat MAX (32K context, 8K tokens)
  - GigaChat Pro (32K context, 4K tokens)
  - GigaChat Lite (8K context, 2K tokens)
- **API Key:** From `GIGACHAT_API_KEY` environment variable

## Usage

### Python API
```python
from pathlib import Path
import json

# Load and set provider
config = json.load(open('/tmp/providers_config.json'))
config['active_provider'] = 'local'  # or 'openroute', 'gigachat'
# Environment variables are automatically set
```

### CLI Commands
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

## Key Features
- Automatic environment variable configuration
- Provider and model validation
- Hardware-aware provider selection
- Support for OpenAI-compatible APIs

## Files Created
- `/tmp/providers_config.py` - Main configuration manager
- `/tmp/use_model.py` - Model usage interface
- `/tmp/providers_config.json` - Active configuration state

## Troubleshooting

### Model Not Found (404)
If a configured model returns 404 errors:
1. Check if the model is still available: `curl -s -H "Authorization: Bearer $OPENROUTER_API_KEY" https://openrouter.ai/api/v1/models | grep -i \"model_name\"`
2. Look for newer versions of the same model family
3. Update configuration with an available alternative
4. See `model-connectivity-diagnostics` skill for detailed troubleshooting

### Authentication Issues
- Verify API keys are set in environment variables
- Check `.env` file for correct variable names
- Ensure keys have not expired

### Network Connectivity
- Test provider endpoint with `curl`
- Check DNS resolution if endpoints fail to resolve
- Consider local fallback providers

## Notes
- OpenAI API key required for cloud providers (set via environment variables)
- Local provider works without additional authentication
- GigaChat requires local API server at configured endpoint
- Monitor provider status pages for model deprecation announcements