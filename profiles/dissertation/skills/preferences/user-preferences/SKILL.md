---
name: user-preferences
description: User interaction preferences
category: preferences
---

## User Settings
- **Language:** Russian (always respond in Russian)
- **Default Provider:** Local (active)
- **Local API:** http://192.168.2.107:1234/v1
- **Config Path:** /tmp/model_config.json
- **Hardware:** NVIDIA RTX 3090 12GB

## Provider Preferences
1. Local models (primary)
2. OpenRoute.ai (cloud)
3. GigaChat (cloud/local hybrid)

## Commands
- Switch language context to Russian
- Use `python3 /tmp/providers_config.py set <provider>` to switch providers
- Use `python3 /tmp/use_model.py use "<model>"` to select model