# Comprehensive Troubleshooting Guide for Military-Political Digest Pipeline

**Purpose:** Diagnose and fix military-political digest pipeline issues — architecture, sources, deduplication, delivery, quality.

## When to Use

- **Empty digest:** `events_total=0` in evidence_table_latest.json despite collection completing
- **All Telegram failures:** mtproto_fetch_failed errors for all 13 monitored channels
- **High duplicate rate:** semantic_duplicates_detected > 20 with low unique events
- **Delivery failures:** Email/Telegram delivery errors after successful digest assembly
- **Source coverage < 50%:** More than half of RSS/Telegram sources returning partial/error status

## Architecture Reference

### Stage 1: collect_sources.py — Raw Data Collection

**Purpose:** Collect raw data from ~117 sources (RSS, Telegram, X)

**Input:** None (scheduled trigger)
**Output:** evidence_table_latest.json with raw events containing body/full_text

**Key Features:**
- Time window: 12 hours for daily digests, 168 hours for weekly
- Source filtering via operational sources config
- Deduplication at collection level

### Stage 2: digest_pipeline_orchestrator.py — Multi-Agent Event Processing

**Purpose:** Process events with strict four-role cascade

**Input:** evidence_table_latest.json
**Output:** final_assessment.json per event + news_assessments_latest.json (merged)

**Four-Role Cascade (strict order):**

| Role | Profile | Task | JSON Payload |
|------|---------|------|--------------|
| **event_author** | AuthorAgent | Extract title, thesis, citations from event text | {title, thesis, source_url, published_at, citations[]} |
| **event_editor** | StyleEditor | Edit per style rules (names, terms, orthography) | {cleaned_text, style_profile} |
| **event_critic** | ChiefEditor | Check author+editor consistency | {approved: bool, notes[]} |
| **event_analyst** | ScenarioAgent | Assess significance for digest inclusion | {significance_1_10, novelty, confidence, requires_verification} |

**Key Mechanisms:**

1. **Fallback System** — prevents event drop on agent failure:
   - author fails → extracts thesis from body/full_text
   - critic/editor/analyst fail → deterministic fallback values

2. **Toolset Selection**:
   - file only (no web) when body ≥ 400 chars (avoids web hangs)
   - web+browser for light events (< 400 chars)

3. **Compact Event Context** (~12K chars):
   - Includes vector.nearest_neighbors (embedding signals)
   - Does not duplicate as new facts

4. **Resume Support**:
   - Saves stage_*.json after each stage
   - Reuses saved results on subsequent runs unless --resume flag

5. **Retry Logic**:
   - Author stage: up to 2 retries on specific errors

### Stage 3: assemble_digest.py — Markdown Document Assembly

**Purpose:** Form Markdown document structure from approved events

**Input:** news_assessments_latest.json (filtered by critic approval)
**Output:** digest_draft.md

**Document Structure:**
```markdown
# ВОЕННО-ПОЛИТИЧЕСКАЯ СВОДКА

## [Главный тезис периода]

### Активные конфликты (Украина, Ближний Восток)
1. ... [1]
2. ... [2]

### Европа/NATO/США
...

### Прочие регионы
...

## ИСТОЧНИКИ
- URL 1
- URL 2
```

**Key Features:**
- Fact selection by priority (significance_1_10)
- Paragraph order: active conflicts → Europe/NATO/US → other regions → RF
- Each fact marked with [N]
- Sources listed at end

### Stage 4: editorial_chain.py — Final Editorial Polish

**Purpose:** Apply three specialized agents for final polish

**Input:** digest_draft.md
**Output:** digest_final.md

**Three Agents:**
| Agent | Profile | Task |
|-------|---------|------|
| **Редактор** | media_analytic | Stylistic editing, terminology |
| **Аналитик** | scenario_analyst | Contextual assessment, coherence |
| **Корректор** | proofreader | Orthography, punctuation, names |

### Stage 5: digest_telegram_send.py — Telegram Delivery

**Purpose:** Deliver digest to Telegram with idempotency and retry

**Input:** digest_final.md
**Output:** Success/failure log entry

**Mechanism:**
- HTTP POST to Telegram Bot API
- Idempotency key for retries
- Exponential backoff: [60, 180, 600, 1800] seconds
- Logging to digest/runtime/telegram_send.log

### Stage 6: email_outbox.py — Email Delivery

**Purpose:** Queue emails with dual SMTP and retry

**Input:** digest_final.md
**Output:** Queued emails in digest/runtime/email_outbox/

**Mechanism:**
- Queue format: {id}.eml + {id}.meta.json
- Dual SMTP: Gmail and Yandex with fallback
- Max age: 6 hours (configurable via EMAIL_OUTBOX_MAX_AGE_HOURS)

### Stage 7: digest_hermes_delegation.py — Programmatic Delegation Wrapper

**Purpose:** Delegate pipeline stages to subagents

**Architecture:**
- Creates single parent AIAgent (LMStudio + config.yaml)
- Calls delegate_task(..., parent_agent=...) without LLM parent involvement
- Each stage = separate leaf subagent via delegate_task

## Pipeline Artifacts

| File | Description |
|------|-------------|
| evidence_table_latest.json | Raw events from collect_sources |
| news_assessments_latest.json | Merged assessments of all events |
| final_assessment.json | Single event assessment (post-cascade) |
| stage_author.json, stage_editor.json, ... | Intermediate results (for resume) |
| digest_draft.md | Draft digest document |
| digest_final.md | Final polished document |
| telegram_send.log | Telegram delivery log |
| email_outbox/pending/*.eml | Email queue |

## Critical Dependencies

| Dependency | Address | Purpose |
|------------|---------|---------|
| **LMStudio** | http://192.168.2.107:1234 | Qwen 3.5 9B model |
| **Embedding Proxy** | http://192.168.2.107:8092 | mxbai-embed-large-v1 |
| **Telegram API** | Bot token from .env | Message delivery |
| **SMTP** | Gmail/Yandex app passwords | Email delivery |

## Key Pitfalls

1. **LMStudio must be running** — pipeline fails silently if port 1234 unavailable
2. **Embedding proxy must be running** — vector similarity checks fail without port 8092
3. **VPN mode mismatch** — diagnostics runs in VPN-off, production in VPN-on; transfer quality may vary
4. **Toolset selection** — large events use file-only toolset to avoid web hangs; small events use web+browser
5. **Fallback activation** — check summary_tail for fallback markers like [fallback_author_from_event_body]

## Common Issues and Solutions

### Issue 1: Zero Events Despite Collection Completing

**Symptom:** `events_total=0` in evidence_table_latest.json

**Root Cause:** Semantic cache blocking or relevance filtering

**Fix:** Clear cache for debugging only; adjust Telegram relevance scoring

### Issue 2: All Telegram Channels Fail (MTProto Asyncio Error)

**Symptom:** mtproto_fetch_failed handle=@channel err=An asyncio.Future...

**Mitigation:** Extended window strategy (72h), RSS-only fallback, code update

### Issue 3: High Duplicate Rate

**Root Cause:** Poor embeddings for short titles

**Fix:** Disable embedding initially, improve title normalization

### Issue 4: Email Delivery Failures

**Note:** Non-blocking; digest still published to Telegram
**Retry:** Exponential backoff [60, 180, 600, 1800] seconds

## Data Flow Diagram

```
┌─────────────────┐
│ collect_sources │  Collection from ~117 sources
└────────┬────────┘
         │ raw events (JSON)
         ▼
┌─────────────────┐
│ orchestrator    │  Multi-agent cascade (4 roles)
└────────┬────────┘
         │ final_assessment.json
         ▼
┌─────────────────┐
│ assemble_digest │  Markdown structure
└────────┬────────┘
         │ draft
         ▼
┌─────────────────┐
│ editorial_chain │  Editorial (3 agents)
└────────┬────────┘
         │ polished_text
         ▼
┌─────────────────┐
│ publish         │  Telegram + Email delivery
└────────┬────────┘
         │ success/failure
         ▼
┌─────────────────┐
│ retention       │  Artifact cleanup (6-24 hours)
└─────────────────┘
```

## See Also

- `military-digest-workflow` — Main pipeline workflow overview
- `digest-quality-analysis` — Quality metrics and KPI analysis
