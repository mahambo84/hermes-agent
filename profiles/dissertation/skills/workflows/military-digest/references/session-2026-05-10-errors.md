# Session 2026-05-10: LLM Assessment Corruption & Timeout Recovery

## Error Patterns Discovered

### 1. LLM Assessment Corruption (news_assessments_latest.json)

**Symptom**: `thesis` field contains raw RSS/Telegram markup instead of cleaned text:
```json
{
  "thesis": "\"Putin – war criminal\" banner displayed on Narva Castle... [raw RSS markup]",
  "significance_1_10": 6,
  ...
}
```

**Root Cause**: Multi-agent pipeline's LLM assessment stage fails to properly extract/clean text from sources. The `thesis` field contains raw RSS feed titles, Telegram widget scripts, or aggregator navigation strings instead of processed content.

**Diagnosis Commands**:
```bash
# Check for raw markup in assessments
grep -E "Skip links|View @|data-telegram-post" /home/maksim/.hermes/digest/runtime/news_assessments_latest.json || echo "Clean assessments"

# Compare evidence table (clean) vs assessments (corrupted)
echo "=== Evidence (clean) ===" && cat /home/maksim/.hermes/digest/runtime/evidence_table_latest.json | python3 -c "import json,sys; d=json.load(sys.stdin); print(d['events'][0]['title'][:100])" 2>/dev/null || echo "No evidence"
echo "=== Assessments (check thesis) ===" && cat /home/maksim/.hermes/digest/runtime/news_assessments_latest.json | python3 -c "import json,sys; d=json.load(sys.stdin); print(d['news_assessments'][0]['thesis'][:100])" 2>/dev/null || echo "No assessments"
```

**Fallback Strategy**:
1. **Primary source of truth**: `evidence_table_latest.json` — contains clean event titles from collection stage
2. **When assessments corrupted**: Extract event data directly from evidence table, bypass LLM-processed assessments
3. **Manual extraction pattern**:
   ```python
   # Use evidence table instead of corrupted assessments
   with open('/home/maksim/.hermes/digest/runtime/evidence_table_latest.json') as f:
       evidence = json.load(f)
   
   for event in evidence.get('events', []):
       title = event.get('title', '')
       # Clean up title if needed (remove RSS/Telegram artifacts)
       clean_title = re.sub(r'\[SILENT\]|Skip links|View @|data-telegram-post', '', title)
   ```

**Key Principle**: Evidence table > LLM assessments. When assessments are corrupted, bypass them entirely.

---

### 2. Pipeline Items Structure (Degraded Mode Recovery)

When pipeline times out or fails partially, event data is preserved in:
`digest/runtime/pipeline/<run_id>/items/<event_id>/event_out.json`

**Structure**:
```json
{
  "payload": {
    "title": "...",
    "thesis": "...",
    "source_url": "...",
    "published_at": "...",
    "citations": [...]
  }
}
```

**Recovery Pattern**:
```bash
# Find latest pipeline run
LATEST_RUN=$(ls -td /home/maksim/.hermes/digest/runtime/pipeline/*/ | head -1)

# Extract event data from pipeline items
cat "$LATEST_RUN/items/ev_cluster_*/event_out.json" | python3 -c "import json,sys; d=json.load(sys.stdin); print(d['payload'])"
```

---

### 3. Missing Runtime Artifacts

**Observed**: `source_availability_report.json` NOT created after timeout
**Impact**: Cannot determine which sources succeeded/failed
**Workaround**: Check `source_coverage_latest.json` for per-source status

---

### 4. Tool Errors in Collection Stage

**Errors Observed**:
- `KeyError: 'handle'` in `web_render.py`
- `unhashable type: 'slice'` in OpenAI-compatible API call #2

**Diagnosis**:
```bash
# Check collection stage errors
tail -100 /tmp/digest_run.log | grep -E "KeyError|unhashable"
```

**Impact**: May cause partial data loss but does NOT block degraded-mode publication

---

### 5. Telegram Health Check File Not Created

**Symptom**: `tg_health_check.json` missing from runtime directory
**Root Cause**: Health check script not executed or failed silently
**Workaround**: Check individual source status in `source_coverage_latest.json`

---

## Timeout Recovery Pattern (Confirmed)

**Exit Code**: 124 (timeout after ~600 seconds)

**Recovery Steps**:
1. Do NOT block publication — use existing runtime artifacts
2. Check `evidence_table_latest.json` for partial events
3. Check `news_assessments_latest.json` for LLM-processed data
4. Form degraded digest with explicit `[EDITORIAL_NOTES]` block

**Canonical Command**:
```bash
HERMES_DIGEST_MODE=daily DIGEST_PIPELINE_BACKEND=hermes_delegate HERMES_DIGEST_ENABLE_EMBEDDING=1 VPN_ON=true timeout 600 python3 /home/maksim/.hermes/scripts/digest_collect_sources.py
```

---

## Degraded Mode Digest Template

When sources are limited, always include:

```
[EDITORIAL_NOTES]
Режим публикации: ДЕГРАДАЦИЯ (тайм-аут сбора данных)
Ограничения:
- Ограниченное покрытие источников из-за завершения сбора по таймауту
- Telegram-источники требуют дополнительной верификации
- Не все события прошли полный цикл LLM-оценки
```

**Never claim**: "Все источники проверены" or "Полное покрытие подтверждено" when any source snapshot is partial/failed.

---

## Validation Checklist (Degraded Mode)

Before finalizing:
- [ ] char_count <= 10000
- [ ] No critical terminology violations per `digest_style_rules.yaml`
- [ ] Explicit `[EDITORIAL_NOTES]` block present
- [ ] Required crisis/political topics covered OR explicitly marked as "not enough verified data"
- [ ] Blocked-resource status recorded with reason and autonomous fallback note
- [ ] Every scenario follows standard template (if scenarios included)
- [ ] Main text is bulletin-style: concise, factual, free of service/meta wording

---

## Key Learnings

1. **Evidence table survives LLM corruption** — always use as primary source when assessments are unreliable
2. **Pipeline items preserve event data** even after timeout — check `event_out.json` for degraded recovery
3. **Missing artifacts ≠ publication failure** — continue with available data, mark limitations explicitly
4. **Tool errors in collection stage** do not block degraded-mode publication
5. **Timeout ≠ No Data** — runtime artifacts survive process termination
