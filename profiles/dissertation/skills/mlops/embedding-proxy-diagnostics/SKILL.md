---
name: embedding-proxy-diagnostics
description: Diagnose and troubleshoot embedding proxy issues in Hermes/Honcho system
trigger_conditions: |
  - Embedding requests fail or use fallback provider unexpectedly
  - Need to verify LMStudio model loading status
  - Dimension mismatch errors (not 1536 dim)
  - Provider switching issues (LMStudio → OpenRouter)
  - Log analysis for embedding proxy failures
pitfalls: |
  - Model loading is async — wait 10-15 seconds after loading in LMStudio UI
  - Healthz endpoint can be ok even if model not loaded
  - Fallback is transparent — requests may succeed via OpenRouter without visible error
  - Dimension normalization — proxy trims 2560→1536 and L2-normalizes
  - VPN interference — Amnezia VPN may block embedding endpoints
  - **CRITICAL: LMStudio `/v1/models` list shows `status: None` for loaded models** — this does NOT mean model is ready. Must test actual embeddings endpoint to verify model works. A model can appear in the list but still return "No models loaded" on embedding requests.
  - Model name mismatch — configured model (`qwen3-embedding-4b`) may not match what's actually loaded. Check LMStudio UI directly for loaded model names.
references:
  - /home/maksim/.hermes/services/embedding_proxy/README.md
  - https://docs.honcho.dev/v3/guides/integrations/hermes
  - https://huggingface.co/bartowski/Qwen_Qwen3-Embedding-4B-GGUF
  - /home/maksim/.hermes/skills/mlops/embedding-proxy-diagnostics/references/embedding-proxy-debug-session-2026-05-03.md
---

# Embedding Proxy Diagnostics & Troubleshooting

## Purpose

Diagnose and troubleshoot embedding proxy issues in the Hermes/Honcho system. Covers LMStudio model loading, fallback behavior, dimension validation, and log analysis.

## Quick Commands Reference

### Health Check
```bash
curl -s http://127.0.0.1:8092/healthz | jq
```

Expected output structure:
```json
{
  "status": "ok",
  "primary": {
    "provider": "lmstudio",
    "base": "http://192.168.2.107:1234/v1",
    "model": "qwen3-embedding-4b"
  },
  "fallback": {
    "provider": "openrouter",
    "key_set": true
  },
  "target_dim": 1536
}
```

### Embedding Test Request
```bash
curl -s http://127.0.0.1:8092/v1/embeddings \
    -H 'Content-Type: application/json' \
    -d '{"model":"qwen3-embedding-4b","input":"тест"}' \
    | jq '{provider, dim}'
```

Expected: `{"provider": "lmstudio", "dim": 1536}` or fallback to openrouter

### LMStudio Model Status Check (UNRELIABLE!)

```bash
# ⚠️ This endpoint is NOT reliable for determining model readiness!
curl -s http://192.168.2.107:1234/v1/models | jq '.data[] | select(.id == "qwen3-embedding-4b")'

# Output may show status: None even when model is loaded
```

### LMStudio Embeddings Test (RELIABLE!)

```bash
# ✅ Always test actual embeddings endpoint!
curl -s http://192.168.2.107:1234/v1/embeddings \
    -H 'Content-Type: application/json' \
    -d '{"model":"<MODEL_NAME>","input":["test"]}' | jq '{provider, dim}'

# Expected: {"dim": 1536} or error message if model not loaded
```

### LMStudio Process Check
```bash
ps aux | grep -i "lmstudio\|llama" | grep -v grep
```

### Recent Log Analysis
```bash
tail -n 10 ~/.hermes/digest/runtime/embedding_proxy.log | jq '.'
```

## Common Issues & Solutions

### Issue 1: "No models loaded" Error (CRITICAL)

**Symptoms:**
- Provider shows as "openrouter" (fallback)
- Logs show: `lmstudio_error: "No models loaded. Please load a model..."`
- Healthz shows primary provider but requests fail

**Root Cause:** LMStudio `/v1/models` endpoint is unreliable! Models can appear in the list with `status: None` but still fail on actual embedding requests. The configured model name may not match what's actually loaded.

**Diagnosis:**
```bash
# Check if model exists in LMStudio (NOT reliable!)
curl -s http://192.168.2.107:1234/v1/models | jq '.data[] | select(.id == "qwen3-embedding-4b")'

# TEST ACTUAL EMBEDDINGS ENDPOINT (RELIABLE!)
curl -s http://192.168.2.107:1234/v1/embeddings \
    -d '{"model":"<MODEL_NAME>","input":["test"]}' | jq '.data[0]'
```

**Solution:**
1. Test each available model directly on `/v1/embeddings` endpoint
2. Find which model actually works (may differ from configured name)
3. Update `LMSTUDIO_EMBEDDING_MODEL` env var to working model name
4. Restart embedding proxy service

**Example from 2026-05-03:**
- Configured: `qwen3-embedding-4b` (NOT WORKING - returned HTTP 400)
- Working: `text-embedding-mxbai-embed-large-v1` (✅ SUCCESS)
- Both showed `status: None` in `/v1/models` list

### Issue 2: Dimension Mismatch (not 1536)

**Symptoms:**
- Embedding returns different dimension than expected
- Honcho/pgvector errors about vector size

**Diagnosis:**
```bash
curl -s http://127.0.0.1:8092/v1/embeddings \
    -d '{"model":"qwen3-embedding-4b","input":"test"}' \
    | jq '.data[0].embedding | length'
```

**Solution:**
- Verify `EMBEDDING_TARGET_DIM=1536` in proxy config
- Check LMStudio model metadata for actual dimension
- May need to reload correct GGUF file variant

### Issue 3: OpenRouter Fallback Exhausted

**Symptoms:**
- Logs show: `openrouter:403:{\"error\":{\"message\":\"Key limit exceeded\"}}`
- All requests fail after fallback attempts

**Diagnosis:**
```bash
# Check recent failures
tail -n 20 ~/.hermes/digest/runtime/embedding_proxy.log | jq 'select(.fallback)'
```

**Solution:**
1. Wait for rate limit reset (check OpenRouter dashboard)
2. Or load LMStudio model to use primary provider
3. Verify `OPENROUTER_API_KEY` in `.env` is valid

### Issue 4: Both Providers Failing

**Symptoms:**
- Logs show: `both_providers_failed:<error1>:|<error2>`
- Complete service outage

**Diagnosis:**
```bash
# Check both endpoints
curl -s http://192.168.2.107:1234/v1/models | jq '.data'
curl -s https://openrouter.ai/api/v1/models | jq '.data[0].id'

# Check proxy service
systemctl --user status hermes-embedding-proxy.service
```

**Solution:**
1. Restart embedding proxy service
2. Verify network connectivity to both providers
3. Check firewall/VPN rules (Amnezia may block certain ports)

## Log Analysis Patterns

### Key Log Fields
| Field | Meaning |
|-------|---------|
| `provider` | Which provider was used |
| `fallback` | Whether fallback was triggered |
| `error` | Error message from failed provider |
| `latency_ms` | Response time (if successful) |
| `input_chars` | Input text length |

### Common Error Patterns

**LMStudio Errors:**
- `lmstudio:400:{\"error\":\"No models loaded...\"}` → Model not loaded
- `lmstudio:503` → Service unavailable
- `lmstudio:timeout` → LMStudio unresponsive

**OpenRouter Errors:**
- `openrouter:403:{\"message\":\"Key limit exceeded\"}` → Rate limited
- `openrouter:429` → Too many requests
- `openrouter:503` → Service unavailable

## Environment Variables Reference

| Variable | Default | Purpose |
|----------|---------|---------|
| `LMSTUDIO_BASE_URL` | `http://192.168.2.107:1234/v1` | LMStudio endpoint |
| `LMSTUDIO_EMBEDDING_MODEL` | `qwen3-embedding-4b` | Model name in LMStudio |
| `LMSTUDIO_TIMEOUT_SEC` | `20` | Request timeout |
| `OPENROUTER_API_KEY` | (from .env) | OpenRouter API key |
| `OPENROUTER_EMBEDDING_MODEL` | `openai/text-embedding-3-small` | Fallback model |
| `EMBEDDING_TARGET_DIM` | `1536` | Target vector dimension |
| `HERMES_EMBEDDING_PROXY_PORT` | `8092` | Proxy port |

## Service Management

### Start/Stop
```bash
# Via systemd user unit
systemctl --user start hermes-embedding-proxy.service
systemctl --user stop hermes-embedding-proxy.service
systemctl --user status hermes-embedding-proxy.service

# Manual
~/.hermes/services/embedding_proxy/run.sh
```

### Logs
```bash
journalctl --user -u hermes-embedding-proxy -f
tail -n 50 ~/.hermes/digest/runtime/embedding_proxy.log
```

## Session Notes Template

When creating session-specific reference files, include:
1. Timestamp of issue occurrence
2. Exact error messages from logs
3. Commands run and their outputs
4. Actions taken to resolve
5. Current state after resolution

Example log entry for reference:
```json
{
  "ts": "2026-05-03T20:31:49+00:00",
  "provider": "openrouter",
  "fallback": true,
  "lmstudio_error": "No models loaded",
  "input_chars": 39
}
```
