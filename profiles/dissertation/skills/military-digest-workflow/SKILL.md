---
name: military-digest-workflow
description: Complete military-political news digest pipeline from source collection to delivery
version: 1.0.0
author: Local Workflow
license: MIT
metadata:
  hermes:
    tags: [digest, military, geopolitics, workflow, pipeline]
    category: mlops
---

# Military-Political Digest Workflow

## Overview

Complete end-to-end pipeline for aggregating, analyzing, and delivering military-political news from RSS feeds and Telegram channels. Produces structured digests at 06:30 and 18:30 UTC with Russian language output.

**Pipeline Stages**:
1. Source Collection (RSS + Telegram)
2. NLP Analysis & Entity Extraction
3. Semantic Deduplication
4. Editorial Review & Interest Filtering
5. Visualization Generation
6. Multi-Channel Delivery (Telegram, Email)

## Architecture

Source Collection -> NLP Analysis & Scoring -> Deduplication -> Editorial Review

```
┌─────────────┐    ┌──────────────┐    ┌─────────────┐    ┌──────────────┐
│  Source     │ →  │  NLP Analysis│ →  │ Deduplication│ →  │ Editorial    │
│ Collection  │    │ & Scoring    │    │             │    │ Review       │
└─────────────┘    └──────────────┘    └─────────────┘    └──────────────┘
         ↓               ↓                    ↓                   ↓
   RSS/Telegram     Embeddings          Semantic Keys        RF Interest Check
   (15+ sources)    (vector DB)         (clustering)         (approval gate)
```

## When to Use

Use this skill when:
- Setting up or troubleshooting the full digest pipeline
- Running scheduled digests at 06:30/18:30 UTC
- Manual immediate digest requests (/digest command)
- Source availability issues or degraded mode handling
- Editorial gate blocking events

## Pipeline Configuration

### Sources (Default)

**RSS Feeds (15 sources)**:
- Al Jazeera, RT, Japan Times, Syria Direct, Tirana Times
- Civil Georgia, EU Parliament, Astanatimes, Moldpres, RAND.org
- Ukrinform, Le Monde, Gov.uk, BMAS, Aksalser

**Telegram Channels (24 channels)**:
- BBC Russia, Iranist, Oleg_Blokhin, SOF_NEWS24, anna_news
- arabiasocialism, bbbreaking, directorate4, kief_point, poisk_mil
- protest_syria, radioazadi1, semenovkirill, trtnarusskom, vpoanalytics
- Azivator, Africa expert, Voice of Israel, InoSMI, Rybar
- TASS, Comrade AI, Turan expert

### Retention Policy

| Directory | Retention | Critical Files to Preserve |
|-----------|-----------|---------------------------|
| ~/.hermes/cron/output/ | 14 days | None |
| ~/.hermes/digest/runtime/digest_runs/ | 14 days | None |
| ~/.hermes/digest/runtime/pipeline/ | 14 days | None |
| ~/.hermes/digest/output/ | 14 days | None |
| ~/.hermes/digest/runtime/*.json | 14 days | agent_registry_latest.json, source_inventory_latest.json, evidence_table_latest.json |

## Labeled Subsections

### Source Configuration Updates (source-config-update)

**Adding Telegram Channels**: Requires updating 3 files in sequence:

1. **Primary config** (`/home/maksim/.hermes/digest/sources.yaml`):
   - Add new source entry with id, name, url, telegram_handle
   - Set class (C1-C5), region, access_profile (open/auth_required)
   - Set fetch_profile (mtproto for Telegram, static_http/rss for others)
   - Update metadata: total_sources, by_class, by_type counts

2. **Production scripts** (both must be updated):
   - `/home/maksim/scripts/news_digest_comprehensive.py` — Full version
   - `/home/maksim/scripts/news_digest_simple.py` — Lightweight version
   
3. **Verification**: Run test digest to confirm channel is included

**Template Entry Format**:
```yaml
- id: tg_<handle>
  name: 'Display Name'
  url: https://t.me/<handle>
  telegram_handle: '@<handle>'
  type: telegram
  region: <Region/Category>
  direction: telegram_channel
  class: C1|C2|C3|C4|C5
  access_profile: open|auth_required
  collection_mode: telegram
  fallback_mode: vpn_first|tme_static
  fetch_profile: mtproto
  geo_profile: none
  early_signal: false
  historical_usage: 0.5
  verification_success: 0.5
  description: 'Brief description'
```

**Pitfalls**:
- Must update BOTH news_digest scripts (not just sources.yaml)
- Use execute_code with yaml library for atomic updates (avoid manual YAML editing)
- Update metadata counts after adding source
- Verify channel exists via MTProto before adding

**See references/source_config_update_guide.md for detailed examples.**

### NewsNow Parser (newsnow_reader)

Parses NewsNow for military-political news.

**Endpoints**:
- Main: https://www.newsnow.co.uk/h/
- World News: /h/World+News
- Military (World): /h/World+News/War+and+Terrorism/Military+%28World%29
- Hot Topics: /h/Hot+Topics

**Filter Keywords**: war, military, defense, security, conflict, troops, drone, missile, sanctions, iran, ukraine, russia, nato, israel, hamas, hezbollah, taliban, army, navy, air force, siege, strike, attack, invasion, occupation, president, minister, diplomacy, treaty, agreement, peace, ceasefire, shooting, bombing, raid, operation, campaign

### NLP Analysis (nlp-advanced-analysis)

Deep semantic analysis with entity recognition and sentiment scoring.

**Capabilities**:
- Semantic clustering for deduplication
- Entity extraction (persons, organizations, locations)
- Sentiment analysis (positive/neutral/negative)
- Topic classification

### Trend Forecasting (trend-forecasting)

Time-series models and ML prediction for event forecasting.

**Features**:
- Historical data analysis
- Current trend identification
- Risk assessment scoring
- Predictive event modeling

### Enhanced Translation (enhanced-translation)

Military-political domain expertise translation with 50k+ term vocabulary.

**Quality**: Context-aware processing with domain-specific terminology

### Deduplication Pipeline

**Methods**:
1. URL-based exact deduplication
2. Semantic fingerprinting (embeddings)
3. Time-window clustering (48h default)

**Output**: evidence_table_latest.json with event counts and duplicate metrics

### Editorial Review (military-digest-troubleshooting)

Interest filtering and approval gate for Russia-relevant events.

**Gate Logic**:
- Requires explicit RF interest framing
- Daily mode: Soft filter (warnings for missing markers)
- Weekly mode: Strict filter (blocks without markers)

**Blockers**: "Нет явной привязки к интересам РФ"

### Visualization Output (data-visualization-output)

Timeline diagrams, heat maps, structured JSON/CSV export.

**Formats**:
- Event timelines
- Regional heat maps
- Trend charts
- Structured data export

## Scheduling (news_digest_scheduler)

**Scheduled Runs**:
- 06:30 UTC — Morning digest
- 18:30 UTC — Evening digest

**Manual Trigger**: /digest command with optional time window (/digest 72 for 72h)

## Troubleshooting (military-digest-troubleshooting)

See references/troubleshooting_guide.md for detailed diagnostics.

### Common Issues

1. **Zero Events Despite Collection**
   - Root cause: Semantic cache blocking or relevance filtering
   - Fix: Clear cache for debugging only; adjust Telegram relevance scoring

2. **All Telegram Channels Fail (MTProto Asyncio Error)**
   - Symptom: mtproto_fetch_failed handle=@channel err=An asyncio.Future...
   - Mitigation: Extended window strategy (72h), RSS-only fallback, code update

3. **High Duplicate Rate**
   - Root cause: Poor embeddings for short titles
   - Fix: Disable embedding initially, improve title normalization

4. **Email Delivery Failures**
   - Non-blocking; digest still published to Telegram
   - Retry with exponential backoff

## Labeled Subsections

### Quality Analysis & Diagnostics (digest-quality-analysis)

**Purpose:** Analyze digest quality KPIs, diagnose degradation causes, generate reports on missed events.

**When to Use:**
- When receiving `quality_flag: degraded` alert in Telegram
- After publishing digest with low KPI (blocks < 8, latin < 0.1, dupes > 0)
- For analyzing causes of block skipping (europe, other_world, asia_pacific, etc.)
- For debugging pipeline digest_hermes_delegation

**Key Quality Metrics (KPI):**

| Metric | Value | Interpretation | Alert Threshold |
|--------|-------|----------------|-----------------|
| `blocks` | 6-8+ | Number of assembled blocks | < 8 = degraded |
| `latin` | 0.1-0.5 | Latin script proportion (normal for RU) | < 0.1 = encoding issue |
| `dupes` | 0 | Duplicate events | > 0 = check deduplication |
| `verif_prefix` | 0-5 | Events with verifiable prefix | Low = source issues |
| `intro_chars` | 800-1200 | Intro paragraph length | < 600 = too short |

**Typical Degradation Causes:**

1. **Blocks Skipped (block_skipped_empty:*)**
   - Problem: Insufficient events for block formation
   - Solution: Check evidence_table_latest.json for region events; MIN_BLOCK_EVENTS = 2 (~line 731 in digest_blocks_assembly.py); increase to 1 for low-activity regions

2. **Events Failed Filtering**
   - Problem: event_critic or event_analyst scored events below threshold
   - Solution: Check final_assessment.json evaluations; increase significance threshold; add fallback events from less significant sources

3. **Incorrect Regional Grouping**
   - Problem: Events with different themes not combined into block
   - Solution: Check region_id in news_assessments_latest.json; improve digest_region_classifier.py algorithm; add country/region context to event_analyst

4. **Stale Artifacts (cronjob issue)**
   - Problem: editorial_chain_latest.json stale, evidence_table_latest.json fresh
   - Solution: Run run_digest_pipeline.py --mode daily OR OnDemand job f9218185064a; verify cronjob 80e6e9a1e0ba correctness

**Analysis Workflow:**

**Step 1:** Check artifact freshness
```bash
stat /home/maksim/.hermes/digest/runtime/evidence_table_latest.json | grep Modify
stat /home/maksim/.hermes/digest/runtime/editorial_chain_latest.json | grep Modify
```

**Step 2:** Analyze KPI metrics
```python
import json
from pathlib import Path

data = json.loads(Path("/home/maksim/.hermes/digest/runtime/news_assessments_latest.json").read_text())
assessments = data.get("news_assessments", [])

print(f"Total events: {len(assessments)}")
regions = {}
for a in assessments:
    r = a.get('primary_region', 'unknown')
    regions[r] = regions.get(r, 0) + 1
print("Regional distribution:")
for r, c in sorted(regions.items()):
    print(f"  {r}: {c}")
```

**Step 3:** Generate table of missed events
```python
MIN_BLOCK_EVENTS = 2
for region_id in ['europe', 'other_world']:
    if region_id in groups:
        events_in_region = groups[region_id]
        count = len(events_in_region)
        
        print(f"\n📍 REGION: {region_id.upper()}")
        print(f"⚠️  BLOCK STATUS: {'✓ FORMED' if count >= MIN_BLOCK_EVENTS else '❌ SKIPPED'}")
        print(f"📊 EVENT COUNT: {count} items")
```

**Step 4:** Correction recommendations
- **Short-term:** Increase MIN_BLOCK_EVENTS to 1
- **Long-term:** Add news sources for low-activity regions; improve event grouping algorithm by theme; introduce fallback blocks mechanism

**Files for Analysis:**
| File | Location | Purpose |
|------|----------|---------|
| `evidence_table_latest.json` | `/home/maksim/.hermes/digest/runtime/` | Raw events from sources |
| `news_assessments_latest.json` | `/home/maksim/.hermes/digest/runtime/` | Evaluated events with region_id |
| `final_assessment.json` | `/home/maksim/.hermes/digest/runtime/pipeline/<run_id>/` | Per-event detailed evaluation |
| `news_digest.txt` | `/home/maksim/.hermes/cron/output/` | Final digest for verification |

**See references/digest_quality_analysis.md for complete analysis procedures and examples.**

### Troubleshooting & Debugging (military-digest-troubleshooting)

**Purpose:** Diagnose and fix military-political digest pipeline issues — architecture, sources, deduplication, delivery, quality.

**When to Use:**
- **Empty digest:** `events_total=0` in evidence_table_latest.json despite collection completing
- **All Telegram failures:** mtproto_fetch_failed errors for all 13 monitored channels
- **High duplicate rate:** semantic_duplicates_detected > 20 with low unique events
- **Delivery failures:** Email/Telegram delivery errors after successful digest assembly
- **Source coverage < 50%:** More than half of RSS/Telegram sources returning partial/error status

**Architecture Reference:**

**Stage 1: collect_sources.py** — Raw data collection from ~117 sources (RSS, Telegram, X)
- Input: None (scheduled trigger)
- Output: evidence_table_latest.json with raw events containing body/full_text
- Time window: 12 hours for daily digests, 168 hours for weekly
- Source filtering via operational sources config
- Deduplication at collection level

**Stage 2: digest_pipeline_orchestrator.py** — Multi-agent event processing with strict cascade
- Input: evidence_table_latest.json
- Output: final_assessment.json per event + news_assessments_latest.json (merged)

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

**Stage 3: assemble_digest.py** — Form Markdown document structure from approved events
- Input: news_assessments_latest.json (filtered by critic approval)
- Output: digest_draft.md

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

**Stage 4: editorial_chain.py** — Final editorial polish with three specialized agents
- Input: digest_draft.md
- Output: digest_final.md

**Three Agents:**
| Agent | Profile | Task |
|-------|---------|------|
| **Редактор** | media_analytic | Stylistic editing, terminology |
| **Аналитик** | scenario_analyst | Contextual assessment, coherence |
| **Корректор** | proofreader | Orthography, punctuation, names |

**Stage 5: digest_telegram_send.py** — Telegram delivery with idempotency and retry
- Input: digest_final.md
- Output: Success/failure log entry
- HTTP POST to Telegram Bot API
- Idempotency key for retries
- Exponential backoff: [60, 180, 600, 1800] seconds

**Stage 6: email_outbox.py** — Email delivery with dual SMTP and retry queue
- Input: digest_final.md
- Output: Queued emails in digest/runtime/email_outbox/
- Queue format: {id}.eml + {id}.meta.json
- Dual SMTP: Gmail and Yandex with fallback
- Max age: 6 hours (configurable via EMAIL_OUTBOX_MAX_AGE_HOURS)

**Stage 7: digest_hermes_delegation.py** — Programmatic delegate_task wrapper for pipeline
- Creates single parent AIAgent (LMStudio + config.yaml)
- Calls delegate_task(..., parent_agent=...) without LLM parent involvement
- Each stage = separate leaf subagent via delegate_task

**Pipeline Artifacts:**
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

**Critical Dependencies:**
| Dependency | Address | Purpose |
|------------|---------|---------|
| **LMStudio** | http://192.168.2.107:1234 | Qwen 3.5 9B model |
| **Embedding Proxy** | http://192.168.2.107:8092 | mxbai-embed-large-v1 |
| **Telegram API** | Bot token from .env | Message delivery |
| **SMTP** | Gmail/Yandex app passwords | Email delivery |

**Key Pitfalls:**
1. LMStudio must be running — pipeline fails silently if port 1234 unavailable
2. Embedding proxy must be running — vector similarity checks fail without port 8092
3. VPN mode mismatch — diagnostics runs in VPN-off, production in VPN-on; transfer quality may vary
4. Toolset selection — large events use file-only toolset to avoid web hangs; small events use web+browser
5. Fallback activation — check summary_tail for fallback markers like [fallback_author_from_event_body]

**See references/troubleshooting_comprehensive.md for complete troubleshooting procedures.**

## References

- references/source_config_management.md — Source configuration and RSS management (from news-digest-management)
- references/v2_improvements_log.md — Non-trivial improvements record (from news-digest-v2-improvements)
- references/scheduling_policy.md — Scheduling and delivery policy (from news_digest_scheduler)
- references/newsnow_parser_guide.md — NewsNow parsing details (from newsnow_reader)
- source-config-management — Source configuration management skill (NEW!)

## Related Skills

- source-config-management — Source configuration management (NEW!)
- digest-retention-cleanup — 14-day retention enforcement
- advanced-web-scraping — Cloudflare bypass for blocked sources
- multi-provider-model-switching — Embedding model selection

## Execution Modes

### Scheduled (Cron)

Add to crontab (edit with crontab -e):
0 6,18 * * * python3 /home/maksim/.hermes/scripts/digest_pipeline_orchestrator.py >> ~/.hermes/logs/digest_cron.log 2>&1

### Manual Immediate Digest

Set time window (optional):
export HERMES_DIGEST_WINDOW_HOURS=72

Run collection:
python3 /home/maksim/.hermes/scripts/digest_collect_sources.py

Run pipeline:
python3 /home/maksim/.hermes/scripts/digest_pipeline_orchestrator.py --mode daily

### Debug Mode

HERMES_DIGEST_DEBUG=1 python3 /home/maksim/.hermes/scripts/digest_pipeline_orchestrator.py

## Output Contract

**Evidence Table** (evidence_table_latest.json):
{
  "events_total": <count>,
  "duplicates_detected": <count>,
  "semantic_duplicates_detected": <count>,
  "unique_events": <count>
}

**Digest Report**: Structured JSON + Russian text summary delivered to Telegram home channel.

## Validation Contract

Before delivery:
- Confirm events_total >= 5 for meaningful digest
- Confirm at least 3-4 sources with status=ok
- Confirm no editorial gate blockers (or accept fallback mode)
- Confirm cache timestamps within source_window_hours (default 48h)