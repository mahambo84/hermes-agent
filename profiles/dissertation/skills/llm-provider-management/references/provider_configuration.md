---
name: model-provider-switch
description: System for switching between local and cloud model providers
category: ai-agents
---

## Multi-Provider Model Configuration

**Providers Configured:**
1. Local (ACTIVE): http://192.168.2.107:1234/v1 with NVIDIA RTX 3090
2. OpenRoute.ai: https://api.openroute.ai/v1 via OpenRouter
3. GigaChat: http://localhost:8080/v1 with 3 models

## Usage
- python3 /tmp/providers_config.py set <provider>
- python3 /tmp/use_model.py list
- python3 /tmp/use_model.py use "<model_name>"