# sources.yaml v5 Structure and Common Pitfalls (2026-05-15)

## Overview

This document describes the **sources.yaml v5 structure** and common formatting pitfalls encountered during source configuration updates. The structure was validated during the Arab News web-source addition session.

## Complete YAML v5 Schema

```yaml
version: 5
description: 'Military-political digest sources catalog'
metadata:
  last_updated: '2026-05-15 08:30:00+03:00'
  schema_version: 5
  total_sources: 70
  by_class:
    C1: 14
    C2: 18
    C3: 21
    C4: 1
  by_type:
    rss: 15
    website: 9
    telegram: 44
    manual: 3
  aggregators_count: 2
  metadata_changes:
    - date: '2026-05-15'
      action: added_arabnews_web_source
      added_ids:
        - arabnews_main
      reason: 'Added Arab News as web-source with playwright_stealth'
  cleanup_history:
    - date: '2026-05-01'
      action: removed_dead_telegram_handles
      added_ids: []
      removed_ids:
        - tg_dead_channel_1
        - tg_dead_channel_2
      reason: 'Removed inactive channels'
priorities:
  language:
    ru: 1.1
    en: 1.1
quality:
  minimum_sources_per_event: 2
source_catalog:
  - id: tass_main
    name: TASS
    url: https://tass.ru/
    type: website
    region: Russia/RU
    direction: media
    class: C1
    access_profile: open
    collection_mode: http
    fallback_mode: static_http
    fetch_profile: static_http
    geo_profile: none
    early_signal: false
    historical_usage: 0.8
    verification_success: 0.95
    notes: 'Russian state news agency'
  - id: tg_cyber_mipz
    name: cyber_MipZ
    url: https://t.me/cyber_MipZ
    type: telegram
    region: Global/Cybersecurity
    direction: media
    class: C4
    access_profile: open
    collection_mode: mtproto
    fallback_mode: tme_static
    fetch_profile: mtproto
    geo_profile: none
    early_signal: false
    historical_usage: 0.5
    verification_success: 0.6
    notes: 'Telegram channel on cybersecurity'
```

## Critical Structure Rules

### Rule 1: Metadata Section Must Be Complete

The `metadata` section must include ALL required fields:

**Required Fields:**
- `last_updated`: ISO timestamp of last modification
- `schema_version`: Must be `5` for v5 format
- `total_sources`: Count of sources in source_catalog
- `by_class`: Dictionary with C1-C5 counts
- `by_type`: Dictionary with rss/website/telegram/manual counts

**Common Error**: Missing `by_class` or `by_type` keys causes pipeline failures.

### Rule 2: metadata_changes Must Use Proper Indentation

```yaml
# ✅ CORRECT:
metadata_changes:
  - date: '2026-05-15'
    action: added_arabnews_web_source
    added_ids:
      - arabnews_main
    reason: '...'

# ❌ WRONG: Missing indentation on list items
metadata_changes:
- date: '2026-05-15'  # Error: must be indented under metadata_changes
  action: ...

# ❌ WRONG: Incorrect nesting
metadata_changes:
  - date: '2026-05-15'
    action: added_arabnews_web_source
      added_ids:  # Error: wrong indentation (3 spaces instead of 4)
        - arabnews_main
```

### Rule 3: source_catalog Items Must Be Properly Nested

```yaml
# ✅ CORRECT:
source_catalog:
  - id: source_1
    name: Source One
    type: website
    # ... more fields

# ❌ WRONG: Missing indentation under source_catalog
source_catalog:
- id: source_1  # Error: must be indented (2 spaces)
  name: Source One
```

## Common YAML Errors and Fixes

### Error 1: ScannerError - Mapping Values Not Allowed

**Symptom**: `yaml.scanner.ScannerError: mapping values are not allowed here`

**Cause**: Extra content after a list item's key-value pair, or incorrect indentation.

**Example of cause**:
```yaml
metadata_changes:
  - date: '2026-05-15'
    action: added_source
    added_ids: [source_1]
      reason: 'Test'  # Error: extra content after list item
```

**Fix**: Remove trailing content or ensure proper structure.

### Error 2: ParserError - Expected Block End

**Symptom**: `yaml.parser.ParserError: expected <block end>, but found '-'`

**Cause**: List item (`-`) appears at wrong indentation level.

**Example of cause**:
```yaml
metadata_changes:
- date: '2026-05-15'  # Error: should be indented under metadata_changes
  action: ...
```

**Fix**: Add 2-space indentation:
```yaml
metadata_changes:
  - date: '2026-05-15'  # Correct: properly indented
    action: ...
```

### Error 3: Metadata Counts Out of Sync

**Symptom**: `total_sources` in metadata doesn't match actual source_catalog length.

**Cause**: Partial update (added source but forgot to increment count).

**Fix**: Always update ALL metadata fields atomically:
```python
import yaml

with open('sources.yaml', 'r') as f:
    sources = yaml.safe_load(f)

# Add source
sources['source_catalog'].append(new_source)

# Update ALL metadata counts
sources['metadata']['total_sources'] += 1
sources['metadata']['by_type']['website'] += 1

# Recalculate by_class
by_class = {}
for source in sources['source_catalog']:
    by_class[source['class']] = by_class.get(source['class'], 0) + 1
sources['metadata']['by_class'] = by_class

with open('sources.yaml', 'w') as f:
    yaml.dump(sources, f, allow_unicode=True, sort_keys=False)
```

### Error 4: Unicode Encoding Issues

**Symptom**: Russian characters display as `Ã¦` or similar.

**Cause**: File not saved with UTF-8 encoding.

**Fix**: Use `yaml.dump()` with `allow_unicode=True`:
```python
yaml.dump(sources, f, allow_unicode=True, sort_keys=False)
```

## Atomic Update Pattern (Recommended)

**NEVER** edit sources.yaml manually. Always use Python yaml library:

```python
# ✅ CORRECT: Atomic update via execute_code
import yaml
from datetime import datetime

with open('/home/maksim/.hermes/digest/sources.yaml', 'r') as f:
    sources = yaml.safe_load(f)

# Add new source
new_source = {
    "id": "arabnews_main",
    "name": "Arab News",
    "url": "https://www.arabnews.com/",
    "type": "website",
    "region": "Global/Middle East",
    "direction": "media",
    "class": "C3",
    "access_profile": "open",
    "collection_mode": "http",
    "fallback_mode": "browser_first",
    "fetch_profile": "playwright_stealth",
    "geo_profile": "none",
    "early_signal": False,
    "historical_usage": 0.5,
    "verification_success": 0.5,
    "notes": "Leading English-language news organization"
}

sources['source_catalog'].append(new_source)
sources['metadata']['total_sources'] += 1
sources['metadata']['by_type']['website'] += 1
sources['metadata']['last_updated'] = datetime.now().isoformat()

# Add audit entry
sources['metadata']['metadata_changes'].append({
    "date": datetime.now().strftime('%Y-%m-%d'),
    "action": "added_web_source",
    "added_ids": ["arabnews_main"],
    "reason": "Added Arab News as web-source with playwright_stealth"
})

with open('/home/maksim/.hermes/digest/sources.yaml', 'w') as f:
    yaml.dump(sources, f, allow_unicode=True, sort_keys=False)

print(f"✅ Updated. Total sources: {sources['metadata']['total_sources']}")
```

## Recovery Procedures

### If YAML Corruption Occurs

1. **Immediate recovery**: Restore from git
```bash
cd /home/maksim/.hermes/digest && git checkout sources.yaml
```

2. **Verify integrity**:
```bash
python3 -c "import yaml; yaml.safe_load(open('sources.yaml'))" && echo "✅ Valid YAML"
```

3. **Check source count**:
```bash
grep -c '"id":' sources.yaml | xargs -I {} echo "Found {} source entries"
```

### If Metadata Counts Are Wrong

1. Recalculate from source_catalog:
```python
import yaml

with open('sources.yaml', 'r') as f:
    sources = yaml.safe_load(f)

# Recalculate by_class
by_class = {}
for source in sources['source_catalog']:
    by_class[source['class']] = by_class.get(source['class'], 0) + 1
sources['metadata']['by_class'] = by_class

# Update total_sources
sources['metadata']['total_sources'] = len(sources['source_catalog'])

with open('sources.yaml', 'w') as f:
    yaml.dump(sources, f, allow_unicode=True, sort_keys=False)
```

## Validation Checklist

Before committing changes to sources.yaml:

- [ ] Run `python3 -c "import yaml; yaml.safe_load(open('sources.yaml'))"` — No errors
- [ ] Verify `total_sources` matches actual source count
- [ ] Check all `by_class` and `by_type` counts are accurate
- [ ] Ensure no trailing whitespace or comments after list items
- [ ] Confirm all required metadata fields present
- [ ] Test with small digest run: `python3 scripts/collect_sources.py --mode daily`

## Related References

- `arabnews_web_source_pattern_20260515.md` — Web-source with browser-fallback pattern
- `atomic_source_update_pattern_20260513.md` — Atomic update pattern documentation
- [Source Config Management Skill](../../SKILL.md) — Main skill documentation

---

**Last Updated**: 2026-05-15  
**Version**: 1.0  
**Author**: Local Workflow  
**Related Session**: sources.yaml v5 structure validation and Arab News addition