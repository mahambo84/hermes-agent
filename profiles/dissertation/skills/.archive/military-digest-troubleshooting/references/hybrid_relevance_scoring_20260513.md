---
name: military-digest-event-analysis
description: Analyze why events pass/fail hybrid filter, debug relevance scoring, and manage mandatory topics configuration
version: 1.0.0
author: Local Workflow
license: MIT
metadata:
  hermes:
    tags: [digest, event-analysis, hybrid-filter, relevance-scoring]
    category: mlops
---

# Military Digest Event Analysis

Use this skill to analyze why events pass or fail the hybrid filter, debug relevance scoring issues, and manage mandatory topic configuration.

## When to Use

Trigger this skill when:
- **Events rejected despite collection**: `events_total > 0` but digest contains only low-significance items (e.g., McDonald's trademark registration)
- **Hybrid score too low**: Events with `hybrid_relevance_score < 4.0` not entering pipeline
- **Dynamic keywords outdated**: Keywords from 7+ days ago or missing current trending topics
- **Need to expand mandatory topics**: Current static/dynamic keywords not capturing relevant events

## Hybrid Filter Scoring Breakdown

### Scoring Components (Total: 0-10 points)

| Component | Max Points | Description |
|-----------|------------|-------------|
| Static keyword score | 2.0 | Hard-coded prompt keywords (regions, themes) |
| Dynamic keyword score | 3.0 | Auto-generated trending terms from newsnow/tass |
| Context bonus | 3.0 | Predefined context pair matches |
| Embedding boost | 1.0 | Vector similarity bonus |
| Noise penalty | -1.0 | Deduplication penalty (subtracted) |

### Formula
```
hybrid_relevance_score = static + dynamic + context + embedding - noise_penalty
```

### Thresholds
- **>= 6.0**: High relevance → auto-approve if `relevance_for_rf = "high"`
- **4.0 - 5.9**: Medium relevance → include for editorial review
- **< 4.0**: Low relevance → exclude from pipeline

## Dynamic Keywords Management

### Location
`/home/maksim/.hermes/digest/runtime/dynamic_keywords_latest.json`

### Lifecycle
- **Generated from**: newsnow.co.uk frontpage + tass.ru frontpage
- **TTL**: 7 days
- **Max new per day**: 80 keywords
- **Auto-expiry**: Removed after 2 missed digest cycles

### Current Structure
```json
{
  "generated_at_utc": "2026-05-12T02:17:47.188733+00:00",
  "expires_at_utc": "2026-05-19T02:17:47.188747+00:00",
  "keywords_total": 25,
  "keywords": [
    {"keyword": "трамп", "weight": 0.95, "lang": "ru", "support_count": 4},
    {"keyword": "иран", "weight": 0.95, "lang": "ru", "support_count": 3},
    ...
  ]
}
```

### Manual Override
Edit `dynamic_keywords_latest.json` directly to:
- Increase weights for underrepresented topics
- Add missing trending keywords
- Force expiry of stale keywords

## Mandatory Topics Configuration

### Static Topics (Prompt-based)
Defined in `/home/maksim/.hermes/digest/prompts/military_digest_prompt.txt`:
- Region blocks: Ближний Восток, Европа/НАТО, США, Польша, Украина, Приднестровье, Закавказье
- Theme categories: конфликты, санкции, дипломатия, ОМП, разведка, военные учения

### Dynamic Topics (Auto-generated)
Generated from newsnow.co.uk and tass.ru frontpages every ~24 hours.

### Expansion Strategy

**Option 1: Add static topics to prompt**
```yaml
# Edit military_digest_prompt.txt
mandatory_topics:
  - "ядерное сдерживание"
  - "развёртывание ракетных систем"
  - "подводные силы"
  - "кибервойска"
  - "космическая безопасность"
```

**Option 2: Increase dynamic keyword weights**
```json
// Edit dynamic_keywords_latest.json
{"keyword": "ракетные системы", "weight": 0.9, "lang": "ru", "support_count": 1}
```

**Option 3: Create topic-specific adjustments**
```yaml
# New config file for weight adjustments
topic_weights.yaml:
  nuclear_weapons: 0.95
  cyber_warfare: 0.90
  space_military: 0.85
```

## Event Rejection Analysis

### Common Rejection Reasons

1. **Low hybrid score** (< 4.0)
   - Insufficient keyword/context matches
   - Fix: Add relevant keywords to dynamic list or expand static topics

2. **No RF interest link** (`relevance_for_rf: "needs_analysis"`)
   - Event lacks explicit Russia-interest framing
   - Fix: Add interest markers during collection or accept fallback mode

3. **Duplicate event** (already in 48h cache)
   - Same semantic fingerprint detected
   - Fix: Extend novelty window to 72h for debugging only

4. **Low significance** (`significance_1_10 < 6`)
   - Event deemed not important enough
   - Example: McDonald's trademark registration scored 6 but rejected for non-military topic
   - Fix: Adjust significance thresholds or add business-security context

### Debug Workflow

```bash
# Step 1: Check event hybrid score
cat /home/maksim/.hermes/digest/runtime/pipeline/*/items/ev_cluster_*/event_in.json | python3 -c "
import json, sys
for line in sys.stdin:
    d = json.loads(line)
    print(f\"{d.get('news_id')}: score={d.get('hybrid_relevance_score')}, rf={d.get('relevance_for_rf')}, sig={d.get('significance_1_10')}\")
"

# Step 2: View dynamic keywords
cat /home/maksim/.hermes/digest/runtime/dynamic_keywords_latest.json | python3 -m json.tool

# Step 3: Check which keywords matched
grep "dynamic_matched_keywords" /home/maksim/.hermes/digest/runtime/pipeline/*/items/ev_cluster_*/event_in.json

# Step 4: View full event details
cat /home/maksim/.hermes/digest/runtime/pipeline/*/items/ev_cluster_*/event_in.json | python3 -m json.tool
```

## References

- references/hybrid_filter_scoring.md — Detailed scoring breakdown and examples
- references/dynamic_keywords_management.md — How dynamic keywords are generated and managed
- references/event_rejection_analysis.md — Why events get rejected and how to fix relevance issues

## Related Skills

- `military-digest-workflow` — Full pipeline workflow
- `military-digest-troubleshooting` — Source availability and delivery issues