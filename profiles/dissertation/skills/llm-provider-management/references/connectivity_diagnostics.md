---
name: lmstudio-integration
description: LMStudio model management and switching integration
category: model-management
---

## LMStudio Integration

**Current Active Model:** qwen/qwen3.5-9b
**Provider:** Local via LMStudio
**API:** http://192.168.2.107:1234/v1

## Switching Workflow
1. Check available models: `python3 /tmp/use_model.py list`
2. Switch provider: `python3 /tmp/providers_config.py set <provider>`
3. Select model: `python3 /tmp/use_model.py use "<model_name>"`

## Available Providers
- local (NVIDIA RTX 3090)
- openroute (OpenRouter)
- gigachat (GigaChat API)