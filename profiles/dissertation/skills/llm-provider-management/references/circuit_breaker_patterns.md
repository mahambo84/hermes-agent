---
name: model-connectivity-diagnostics
description: Diagnose and troubleshoot LLM connectivity issues, including deprecated models and provider availability
category: model-management
security_level: internal
---

# Model Connectivity Diagnostics

## Overview
Systematic approach to diagnose LLM connectivity issues, identify deprecated or unavailable models, and suggest migration paths. Use when a configured model stops working or when you need to verify provider health.

## Common Symptoms
- Model returns 404 or "model not found" errors
- API calls fail with authentication errors
- Provider endpoint unreachable
- Model exists but produces unexpected errors

## Diagnostic Workflow

### 1. Check Provider API Connectivity
```bash
# For OpenRouter
curl -s -H "Authorization: Bearer $OPENROUTER_API_KEY" https://openrouter.ai/api/v1/models | head -20

# For local OpenAI-compatible endpoints
curl -s http://localhost:8080/v1/models 2>&1 | head -10

# Check response for error messages
```

### 2. Verify Configured Model Exists
```bash
# Extract current model from config
grep -A2 "model:" ~/.hermes/config.yaml | grep "default:"

# Search for model in provider's list
curl -s -H "Authorization: Bearer $OPENROUTER_API_KEY" https://openrouter.ai/api/v1/models | grep -i "deepseek-v3.2"
```

### 3. Check Configuration Files
```bash
# View current model configuration
cat ~/.hermes/config.yaml | head -20

# Check environment variables
grep -i OPENROUTER /home/maksim/.env 2>/dev/null
echo $OPENROUTER_API_KEY | head -c 5
```

### 4. Review Error Logs
```bash
# Check Hermes error logs
tail -50 ~/.hermes/logs/errors.log | grep -i "model\|404\|not found"

# Look for recent connectivity issues
grep -i "failed to fetch\|name resolution\|connection" ~/.hermes/logs/errors.log | tail -10
```

### 5. Test Alternative Models
```bash
# List available models from provider
curl -s -H "Authorization: Bearer $OPENROUTER_API_KEY" https://openrouter.ai/api/v1/models | grep -i "deepseek\|gpt\|claude" | head -30

# Check local alternatives
curl -s http://localhost:8080/v1/models 2>/dev/null | python3 -m json.tool | grep "id"
```

## Common Issues & Solutions

### Deprecated Model (e.g., deepseek/deepseek-v3.2)
**Symptoms:** Model returns 404, not in provider's model list
**Solution:**
1. Identify newer versions of same model family:
   ```bash
   curl -s -H "Authorization: Bearer $OPENROUTER_API_KEY" https://openrouter.ai/api/v1/models | grep -i "deepseek" | grep -v "free"
   ```
2. Update configuration:
   ```bash
   # Edit config.yaml
   sed -i "s/deepseek\\/deepseek-v3.2/deepseek\\/deepseek-v4-flash/" ~/.hermes/config.yaml
   ```
3. Common migration paths:
   - `deepseek/deepseek-v3.2` → `deepseek/deepseek-v4-flash` (faster, cheaper)
   - `deepseek/deepseek-v3.2` → `deepseek/deepseek-v4-pro` (more capable)
   - Check canonical slug (e.g., `deepseek/deepseek-v4-pro-20260423`)

### Provider Authentication Issues
**Symptoms:** 401 Unauthorized, "Missing Authentication header"
**Solution:**
1. Verify API key is set:
   ```bash
   echo $OPENROUTER_API_KEY | wc -c
   ```
2. Check .env file:
   ```bash
   cat ~/.hermes/.env 2>/dev/null | grep OPENROUTER
   ```
3. Update credentials if needed

### Network Connectivity Issues
**Symptoms:** Name resolution errors, timeout
**Solution:**
1. Check DNS resolution:
   ```bash
   nslookup openrouter.ai
   ```
2. Test basic connectivity:
   ```bash
   ping -c 2 openrouter.ai
   curl -I https://openrouter.ai/api/v1/models
   ```

### Local Endpoint Issues
**Symptoms:** Connection refused, authorization required
**Solution:**
1. Verify local server is running:
   ```bash
   ps aux | grep -i "gigachat\|localhost:8080"
   ```
2. Check authentication requirements:
   ```bash
   curl -v http://localhost:8080/v1/models
   ```

## Migration Examples

### OpenRouter Model Migration
```bash
# Before: deepseek/deepseek-v3.2 (deprecated)
# After: deepseek/deepseek-v4-flash

# 1. Find alternatives
curl -s -H "Authorization: Bearer $OPENROUTER_API_KEY" https://openrouter.ai/api/v1/models | jq -r '.data[] | select(.id | startswith("deepseek/")) | .id' | sort

# 2. Update config
patch ~/.hermes/config.yaml << 'EOF'
*** Update File: ~/.hermes/config.yaml
@@ model section @@
 model:
-  default: deepseek/deepseek-v3.2
+  default: deepseek/deepseek-v4-flash
   provider: openrouter
EOF

# 3. Verify
grep -A2 "model:" ~/.hermes/config.yaml
```

### Local Provider Fallback
If cloud provider fails, consider local fallback:
```bash
# Update config to use local provider
patch ~/.hermes/config.yaml << 'EOF'
*** Update File: ~/.hermes/config.yaml
@@ model section @@
 model:
-  default: deepseek/deepseek-v4-flash
-  provider: openrouter
+  default: giga-chat
+  provider: gigachat
+  base_url: http://localhost:8080/v1
EOF
```

## Verification Steps
After making changes:
1. Restart Hermes or wait for next session
2. Test with simple query
3. Check logs for errors
4. Verify model responds correctly

## Notes
- Model deprecation is common; check provider announcements
- Always have fallback providers configured
- Monitor error logs for early detection
- Keep API keys updated and secure

## Related Skills
- `multi-provider-model-switching` - Switch between different providers
- `model-provider-switch` - Local vs cloud provider management
- `lmstudio-integration` - Local model management