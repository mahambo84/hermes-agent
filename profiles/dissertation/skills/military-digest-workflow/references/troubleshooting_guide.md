# Military Digest Troubleshooting Guide (v1.0.0)

## Pipeline Diagnostics Checklist

### Phase 1: Source Collection Verification

**Check 1: Evidence Table Status**
```bash
cat ~/.hermes/digest/runtime/evidence_table_latest.json | jq '.events_total'
```

Expected: `> 5` for meaningful digest

**Check 2: Source Inventory**
```bash
cat ~/.hermes/digest/runtime/source_inventory_latest.json | jq '.sources[] | select(.status != "ok")'
```

Expected: Empty or minimal failures

### Phase 2: Telegram Channel Diagnostics

**Symptom**: All Telegram channels fail with MTProto asyncio error

**Error Pattern**:
```
mtproto_fetch_failed handle=@channel err=An asyncio.Future, a coroutine or an awaitable is required
```

**Root Cause**: `mtproto_fetch` function not properly handling async/await for session initialization.

**Mitigation Strategy**:
1. Extended window strategy (72h instead of 48h)
2. RSS-only fallback mode
3. Code update to fix asyncio handling

**Verification**:
```bash
# Check if RSS sources are working
python3 /home/maksim/.hermes/scripts/digest_collect_sources.py --rss-only
```

### Phase 3: High Duplicate Rate

**Symptom**: events_total high but unique_events low

**Root Cause**: Poor embeddings for short news titles causing false semantic duplicates.

**Fix Options**:
1. Disable embedding initially (use URL-based dedup only)
2. Improve title normalization (lowercase, remove punctuation)
3. Adjust similarity threshold

### Phase 4: Email Delivery Failures

**Symptom**: Digest published to Telegram but not email

**Root Cause**: SMTP authentication or rate limiting issues

**Impact**: Non-blocking; digest still delivered via Telegram

**Retry Strategy**: Exponential backoff with max 5 attempts

## Common Error Patterns

| Symptom | Likely Root Cause | Fix |
|---------|------------------|-----|
| Zero events despite collection | Semantic cache blocking | Clear cache (debug only) |
| Telegram channels all fail | Asyncio coroutine bug | Update code or use RSS-only |
| High duplicate rate | Poor embeddings | Disable embedding temporarily |
| Email delivery fails | SMTP issues | Check credentials, increase timeout |

## Debug Mode

```bash
HERMES_DIGEST_DEBUG=1 python3 /home/maksim/.hermes/scripts/digest_pipeline_orchestrator.py
```

This enables verbose logging for all pipeline stages.
