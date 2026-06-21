# Digest Quality Analysis & Diagnostics

**Purpose:** Analyze digest quality KPIs, diagnose degradation causes, generate reports on missed events.

## When to Use

- When receiving `quality_flag: degraded` alert in Telegram
- After publishing digest with low KPI (blocks < 8, latin < 0.1, dupes > 0)
- For analyzing causes of block skipping (europe, other_world, asia_pacific, etc.)
- For debugging pipeline digest_hermes_delegation

## Key Quality Metrics (KPI)

| Metric | Value | Interpretation | Alert Threshold |
|--------|-------|----------------|-----------------|
| `blocks` | 6-8+ | Number of assembled blocks | < 8 = degraded |
| `latin` | 0.1-0.5 | Latin script proportion (normal for RU) | < 0.1 = encoding issue |
| `dupes` | 0 | Duplicate events | > 0 = check deduplication |
| `verif_prefix` | 0-5 | Events with verifiable prefix | Low = source issues |
| `intro_chars` | 800-1200 | Intro paragraph length | < 600 = too short |

## Typical Degradation Causes

### 1. Blocks Skipped (block_skipped_empty:*)
**Problem:** Insufficient events for block formation
**Solution:** Check evidence_table_latest.json for region events; MIN_BLOCK_EVENTS = 2 (~line 731 in digest_blocks_assembly.py); increase to 1 for low-activity regions

### 2. Events Failed Filtering
**Problem:** event_critic or event_analyst scored events below threshold
**Solution:** Check final_assessment.json evaluations; increase significance threshold; add fallback events from less significant sources

### 3. Incorrect Regional Grouping
**Problem:** Events with different themes not combined into block
**Solution:** Check region_id in news_assessments_latest.json; improve digest_region_classifier.py algorithm; add country/region context to event_analyst

### 4. Stale Artifacts (cronjob issue)
**Problem:** editorial_chain_latest.json stale, evidence_table_latest.json fresh
**Solution:** Run run_digest_pipeline.py --mode daily OR OnDemand job f9218185064a; verify cronjob 80e6e9a1e0ba correctness

## Analysis Workflow

### Step 1: Check Artifact Freshness
```bash
stat /home/maksim/.hermes/digest/runtime/evidence_table_latest.json | grep Modify
stat /home/maksim/.hermes/digest/runtime/editorial_chain_latest.json | grep Modify
```

### Step 2: Analyze KPI Metrics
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

### Step 3: Generate Table of Missed Events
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

### Step 4: Correction Recommendations
- **Short-term:** Increase MIN_BLOCK_EVENTS to 1
- **Long-term:** Add news sources for low-activity regions; improve event grouping algorithm by theme; introduce fallback blocks mechanism

## Files for Analysis

| File | Location | Purpose |
|------|----------|---------|
| `evidence_table_latest.json` | `/home/maksim/.hermes/digest/runtime/` | Raw events from sources |
| `news_assessments_latest.json` | `/home/maksim/.hermes/digest/runtime/` | Evaluated events with region_id |
| `final_assessment.json` | `/home/maksim/.hermes/digest/runtime/pipeline/<run_id>/` | Per-event detailed evaluation |
| `news_digest.txt` | `/home/maksim/.hermes/cron/output/` | Final digest for verification |

## Quality Flag Values

| Value | Meaning | When Triggered | Action Required |
|-------|---------|----------------|-----------------|
| **ok** | No critical issues | All blocks assembled successfully, language OK, intro present | None — normal operation |
| **degraded** | Warnings present | Some blocks empty/short, but ≥1 block succeeded | Monitor — check if pattern persists |
| **low** | Critical failure | Zero blocks, all language rejected, or missing intro | Investigate immediately |

## Alert Types Reference

### Block-Level Alerts (in `alerts[]`)

| Alert Pattern | Meaning | Severity |
|---------------|---------|----------|
| `block_skipped_empty:<region>` | Region had < MIN_BLOCK_EVENTS (2) events | ⚠️ LOW |
| `block_language_rejected:<region>` | LLM output failed language quality guard | ❌ HIGH |
| `block_short:<region>` | Block text < MIN_BLOCK_CHARS | ⚠️ LOW |
| `block_failed:<region>:<error>` | Assembly exception occurred | ❌ HIGH |

### Critical Alerts (in `critical[]`)

| Alert | Meaning | Root Cause Check |
|-------|---------|------------------|
| `low_quality_flag` | `quality_flag=low` triggered | Check `_compute_quality_flag()` logic |
| `high_latin_word_ratio` | Latin > 8% of words | Review translation quality |
| `cross_block_duplicates` | Duplicate keys detected | Check event deduplication |
| `verification_prefix_in_body` | Unverified claims present | Check attribution logic |
| `intro_missing_or_short` | Intro < 80 chars | Check intro assembly fallback |

## Root Cause Matrix (From Session Analysis)

| Symptom | Most Likely Cause | Verification Command |
|---------|-------------------|---------------------|
| `block_skipped_empty:europe` + `block_skipped_empty:other_world` | Sources silent in time window | Check `evidence_table_latest.json` event count by region |
| `quality_flag=degraded` + 1 block only | Cascade filtering rejected most events | Check `news_assessments_latest.json` approval rates |
| `latin_word_ratio > 0.08` | Translation quality issue or source language mismatch | Review translated content in blocks |
| `intro_chars < 80` | Intro assembly fallback triggered | Check `_assemble_intro_overture()` delegate result |

## Useful Commands for Debugging

```bash
# Check latest artifact timestamps
ls -la /home/maksim/.hermes/digest/runtime/*.json | tail -5

# Analyze news_assessments_latest.json
python3 << 'EOF'
import json
from pathlib import Path

data = json.loads(Path("/home/maksim/.hermes/digest/runtime/news_assessments_latest.json").read_text())
items = data.get("news_assessments", [])

has_region = any(item.get('primary_region') for item in items)
print(f"region_id present: {has_region}")

# Show unique region_ids
regions = set(item.get('primary_region', 'unknown') for item in items)
print(f"Unique regions: {len(regions)}")
for r in sorted(regions):
    print(f"  - {r}")
EOF

# Check MIN_BLOCK_EVENTS in code
grep -n "MIN_BLOCK_EVENTS" /home/maksim/.hermes/digest/scripts/digest_blocks_assembly.py
```

## See Also

- `military-digest-workflow` — Main pipeline workflow
- `military-digest-troubleshooting` — Architecture and debugging procedures
