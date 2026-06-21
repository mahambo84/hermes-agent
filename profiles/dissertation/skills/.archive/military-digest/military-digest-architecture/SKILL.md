---
name: military-digest-architecture
description: Complete reference for the military-political digest pipeline architecture — from source collection through multi-agent processing to final publication.
version: "1.0"
created: "2026-05-21"
last_updated: "2026-05-21"
category: military-digest
trigger_conditions:
  - User asks for deep understanding of digest pipeline architecture
  - Debugging stage failures or cascade issues
  - Understanding data flow between stages
  - Learning how fallbacks and resume work
---

# Military Digest Architecture

Complete reference for the military-political digest pipeline architecture — from source collection through multi-agent processing to final publication.

## Purpose

This skill provides comprehensive documentation of the digest pipeline's internal architecture, enabling agents to understand data flow, agent roles, fallback mechanisms, and operational patterns without needing to read source code repeatedly.

## Pipeline Stages Overview

### Stage 1: collect_sources.py
**Purpose:** Raw data collection from ~117 sources (RSS, Telegram, X)

**Input:** None (scheduled trigger)
**Output:** `evidence_table_latest.json` with raw events containing body/full_text

**Key Features:**
- Time window: 12 hours for daily digests, 168 hours for weekly
- Source filtering via operational sources config
- Deduplication at collection level

### Stage 2: digest_pipeline_orchestrator.py
**Purpose:** Multi-agent event processing with strict cascade

**Input:** `evidence_table_latest.json`
**Output:** `final_assessment.json` per event + `news_assessments_latest.json` (merged)

**Four-Role Cascade (strict order):**

| Role | Profile | Task | JSON Payload |
|------|---------|------|--------------|
| **event_author** | AuthorAgent | Extract title, thesis, citations from event text | `{title, thesis, source_url, published_at, citations[]}` |
| **event_editor** | StyleEditor | Edit per style rules (names, terms, orthography) | `{cleaned_text, style_profile}` |
| **event_critic** | ChiefEditor | Check author+editor consistency | `{approved: bool, notes[]}` |
| **event_analyst** | ScenarioAgent | Assess significance for digest inclusion | `{significance_1_10, novelty, confidence, requires_verification}` |

**Key Mechanisms:**

1. **Fallback System** — prevents event drop on agent failure:
   - author fails → extracts thesis from body/full_text
   - critic/editor/analyst fail → deterministic fallback values
   
2. **Toolset Selection**:
   - `file` only (no web) when body ≥ 400 chars (avoids web hangs)
   - `web+browser` for light events (< 400 chars)

3. **Compact Event Context** (~12K chars):
   - Includes vector.nearest_neighbors (embedding signals)
   - Does not duplicate as new facts

4. **Resume Support**:
   - Saves stage_*.json after each stage
   - Reuses saved results on subsequent runs unless `--resume` flag

5. **Retry Logic**:
   - Author stage: up to 2 retries on specific errors

### Stage 3: assemble_digest.py
**Purpose:** Form Markdown document structure from approved events

**Input:** `news_assessments_latest.json` (filtered by critic approval)
**Output:** `digest_draft.md`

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

### Stage 4: editorial_chain.py
**Purpose:** Final editorial polish with three specialized agents

**Input:** `digest_draft.md`
**Output:** `digest_final.md`

**Three Agents:**

| Agent | Profile | Task |
|-------|---------|------|
| **Редактор** | media_analytic | Stylistic editing, terminology |
| **Аналитик** | scenario_analyst | Contextual assessment, coherence |
| **Корректор** | proofreader | Orthography, punctuation, names |

**Applies:** Rules from `military-digest/references/russian-editorial-rules.md`

### Stage 5: digest_telegram_send.py
**Purpose:** Telegram delivery with idempotency and retry

**Input:** `digest_final.md`
**Output:** Success/failure log entry

**Mechanism:**
- HTTP POST to Telegram Bot API
- Idempotency key for retries
- Exponential backoff: [60, 180, 600, 1800] seconds
- Logging to `digest/runtime/telegram_send.log`

**Channels:**
- Home DM: `-1002470465572`
- Admin channel (optional)

### Stage 6: email_outbox.py
**Purpose:** Email delivery with dual SMTP and retry queue

**Input:** `digest_final.md`
**Output:** Queued emails in `digest/runtime/email_outbox/`

**Mechanism:**
- Queue format: `{id}.eml` + `{id}.meta.json`
- Dual SMTP: Gmail and Yandex with fallback
- Max age: 6 hours (configurable via `EMAIL_OUTBOX_MAX_AGE_HOURS`)

**Retry Backoff:** [60, 180, 600, 1800] seconds

### Stage 7: digest_hermes_delegation.py
**Purpose:** Programmatic delegate_task wrapper for pipeline

**Architecture:**
- Creates **single parent AIAgent** (LMStudio + config.yaml)
- Calls `delegate_task(..., parent_agent=...)` without LLM parent involvement
- Each stage = separate leaf subagent via delegate_task

**Workflow per Event:**
```
1. collect_sources → raw event
2. orchestrator → 4 cascade stages (author/editor/critic/analyst)
3. assemble_digest → Markdown draft
4. editorial_chain → final polish
5. publish → Telegram + Email
```

## Critical Dependencies

| Dependency | Address | Purpose |
|------------|---------|---------|
| **LMStudio** | `http://192.168.2.107:1234` | Qwen 3.5 9B model |
| **Embedding Proxy** | `http://192.168.2.107:8092` | mxbai-embed-large-v1 |
| **Telegram API** | Bot token from `.env` | Message delivery |
| **SMTP** | Gmail/Yandex app passwords | Email delivery |

## Pipeline Artifacts

| File | Description |
|------|-------------|
| `evidence_table_latest.json` | Raw events from collect_sources |
| `news_assessments_latest.json` | Merged assessments of all events |
| `final_assessment.json` | Single event assessment (post-cascade) |
| `stage_author.json`, `stage_editor.json`, ... | Intermediate results (for resume) |
| `digest_draft.md` | Draft digest document |
| `digest_final.md` | Final polished document |
| `telegram_send.log` | Telegram delivery log |
| `email_outbox/pending/*.eml` | Email queue |

## Operational Modes

- **Production (VPN ON)**: Maximum source availability
- **Diagnostics (VPN OFF)**: Reproducibility, debugging
- **Transfer Quality Check**: Verification when switching modes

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

## Key Pitfalls

1. **LMStudio must be running** — pipeline fails silently if port 1234 unavailable
2. **Embedding proxy must be running** — vector similarity checks fail without port 8092
3. **VPN mode mismatch** — diagnostics runs in VPN-off, production in VPN-on; transfer quality may vary
4. **Toolset selection** — large events use file-only toolset to avoid web hangs; small events use web+browser
5. **Fallback activation** — check `summary_tail` for fallback markers like `[fallback_author_from_event_body]`

## Related Skills

- `military-digest-workflow`: Cron job scheduling and execution patterns
- `military-digest-publish`: Final publication mechanics
- `telegram-social-media-analysis`: Telegram source operations
- `research-stage`: Source collection methodology

## References

- `digest/operational_commands.md`: Command reference for pipeline management
- `military-digest/references/russian-editorial-rules.md`: Editorial style rules applied by editorial_chain
- `digest/scripts/digest_hermes_delegation.py`: Delegation wrapper implementation
- `digest/scripts/digest_pipeline_orchestrator.py`: Orchestrator implementation

## Support Files

- `references/cascade-fallback-patterns.md`: Fallback mechanisms and toolset selection logic
- `references/data-flow-and-artifacts.md`: Complete data flow and artifact structure documentation
- `scripts/digest_health_check.py`: Pipeline health verification script

## Usage Patterns

### Understanding Pipeline Flow
```
# Quick overview of stages and their purposes
skill_view(name='military-digest-architecture')
```

### Debugging Stage Failures
```
# Check if fallback was triggered
grep -r "fallback" digest/runtime/pipeline/<run_id>/
```

### Resuming Partial Runs
```
# Orchestrator supports resume via --resume flag
python digest_pipeline_orchestrator.py --resume
```

### Pipeline Health Check
```
# Quick health check of all components
python scripts/digest_health_check.py

# Check specific component
python scripts/digest_health_check.py --check dependencies

# Verbose output
python scripts/digest_health_check.py --verbose
```

### Artifact Inspection
```
# View latest evidence table
cat digest/runtime/evidence_table_latest.json | jq '.[0]'

# View latest assessments
cat digest/runtime/news_assessments_latest.json | jq '.assessments[0]'

# Check email queue status
ls -la digest/runtime/email_outbox/pending/
```

### Fallback Detection
```
# Find events that used fallback author
grep -l "fallback_author" digest/runtime/pipeline/*/item_*/stage_event_author.json
```

## Version History

- **Created**: 2026-05-21
- **Last Updated**: 2026-05-21 (comprehensive architecture documentation)