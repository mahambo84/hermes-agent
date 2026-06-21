# Dynamic Keywords Management

## Overview

Dynamic keywords are auto-generated trending terms extracted from newsnow.co.uk and tass.ru frontpages every ~24 hours. They supplement static keywords in the hybrid filter scoring system.

## Generation Process

### Sources
1. **newsnow.co.uk** — Frontpage headlines (English)
2. **tass.ru** — Frontpage headlines (Russian)

### Pipeline
```
Frontpage scraping → Translation (if needed) → Keyword extraction → Weight calculation → Storage
```

### Timing
- **Generated at**: ~02:00 UTC daily (before 06:30 digest)
- **TTL**: 7 days
- **Max new keywords per day**: 80
- **Auto-expiry**: Removed after 2 missed digest cycles

## File Structure

**Location**: `/home/maksim/.hermes/digest/runtime/dynamic_keywords_latest.json`

```json
{
  "generated_at_utc": "2026-05-12T02:17:47.188733+00:00",
  "expires_at_utc": "2026-05-19T02:17:47.188747+00:00",
  "keywords_total": 25,
  "keywords": [
    {
      "keyword": "трамп",
      "weight": 0.95,
      "lang": "ru",
      "support_count": 4
    },
    {
      "keyword": "иран",
      "weight": 0.95,
      "lang": "ru",
      "support_count": 3
    }
  ]
}
```

### Fields Explained

| Field | Description |
|-------|-------------|
| `generated_at_utc` | Timestamp of keyword generation |
| `expires_at_utc` | Expiry timestamp (7 days later) |
| `keywords_total` | Total number of keywords in this batch |
| `keyword` | The trending term |
| `weight` | Scoring weight (0.5-1.0) based on source support |
| `lang` | Language: "ru" or "en" (translated if needed) |
| `support_count` | Number of sources mentioning this keyword |

## Weight Calculation

**Formula**: `weight = min(1.0, support_count / max_support_count)`

- **High weight (0.95)**: 4+ source mentions (e.g., "трамп")
- **Medium-high (0.80-0.85)**: 2-3 source mentions
- **Medium (0.60-0.75)**: 1-2 source mentions
- **Low (0.50-0.55)**: Single source mention

## Manual Override

### Increase Weights
Edit `dynamic_keywords_latest.json` directly:
```json
{"keyword": "ракетные системы", "weight": 0.9, "lang": "ru", "support_count": 1}
```

### Add Missing Keywords
```json
{"keyword": "новое оружие", "weight": 0.75, "lang": "ru", "support_count": 1}
```

### Force Expiry (Stale Keywords)
Delete the file to trigger regeneration at next digest cycle:
```bash
rm /home/maksim/.hermes/digest/runtime/dynamic_keywords_latest.json
```

## Integration with Hybrid Filter

**Scoring Component**: Dynamic keyword score (0-3 points)

**Calculation**: `sum(dynamic_keyword_weight * match_count)` capped at 3.0

**Example**: Event mentions "трамп" and "перемирие"
- "трамп": weight 0.95 × 1 match = 0.95
- "перемирие": weight 0.85 × 1 match = 0.85
- **Dynamic score**: 1.80 / 3.0

## Debug Commands

```bash
# View current dynamic keywords
cat /home/maksim/.hermes/digest/runtime/dynamic_keywords_latest.json | python3 -m json.tool

# Check expiry status
python3 -c "
import json, datetime
with open('/home/maksim/.hermes/digest/runtime/dynamic_keywords_latest.json') as f:
    d = json.load(f)
now = datetime.datetime.utcnow()
expires = datetime.datetime.fromisoformat(d['expires_at_utc'].replace('+00:00', ''))
days_left = (expires - now).days
print(f'Generated: {d[\"generated_at_utc\"]}')
print(f'Expires: {d[\"expires_at_utc\"]}')
print(f'Days remaining: {days_left}')
print(f'Total keywords: {d[\"keywords_total\"]}')
"

# Check which keywords matched an event
grep "dynamic_matched_keywords" /home/maksim/.hermes/digest/runtime/pipeline/*/items/ev_cluster_*/event_in.json
```

## Pitfalls

1. **Stale keywords**: Keywords older than 7 days may not match current events
   - **Fix**: Delete file to trigger regeneration

2. **Missing trending topics**: Important terms not in frontpages won't be captured
   - **Fix**: Manual override with higher weights

3. **Language mismatch**: English keywords may not match Russian event text
   - **Fix**: Translation pipeline handles this, but verify support_count > 0

4. **Weight inflation**: Over-weighting single-source keywords reduces filter precision
   - **Fix**: Keep weight ≤ 0.85 for support_count = 1

## References

- `hybrid_filter_scoring.md` — How dynamic keywords contribute to hybrid score
- `event_rejection_analysis.md` — Why events get rejected despite keyword matches