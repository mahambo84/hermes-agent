---
name: source-config-management
description: Managing Telegram channels and RSS sources for military-political digest system
version: 2.0.0
author: Local Workflow (Updated 2026-05-14)
license: MIT
metadata:
  hermes:
    tags: [sources, configuration, telegram, rss, management]
    category: mlops
---

# Source Configuration Management

## Overview

Complete workflow for adding, updating, and removing Telegram channels and RSS sources in the military-political digest system.

**Last Updated**: 2026-05-14

**Current State**: System contains **55 total sources** (15 RSS feeds, 9 websites, **29 Telegram channels**, 3 manual).

## When to Use

Use this skill when:
- Adding new Telegram channels to source list
- Removing inactive/dead channels
- Updating source metadata (class, region, access_profile)
- Troubleshooting source availability issues
- Verifying channel handles exist via MTProto

## Current Architecture (2026-05-14)

The digest system now uses a **delegated pipeline architecture**:

| Component | Path | Purpose |
|-----------|------|---------|
| Main collector | `/home/maksim/.hermes/scripts/collect_sources.py` | Source collection and evidence gathering |
| Pipeline orchestrator | `/home/maksim/.hermes/digest/scripts/digest_pipeline_orchestrator.py` | Multi-stage processing |
| Hermes delegation | `DIGEST_PIPELINE_BACKEND=hermes_delegate` | Delegates to Hermes agent for analysis |
| MTProto client | `/home/maksim/.hermes/digest/scripts/telegram_mtproto_client.py` | Telegram API access via Pyrogram |

**Old scripts removed (refactored)**:
- ❌ `news_digest_comprehensive.py` (replaced by collect_sources.py)
- ❌ `news_digest_simple.py` (replaced by collect_sources.py)
- ❌ `news_digest_final_v5_ru.py` (replaced by delegation pattern)

**Use current workflow**:
```bash
# Manual test run
python3 /home/maksim/.hermes/scripts/collect_sources.py --mode daily

# Check results
cat /home/maksim/.hermes/digest/runtime/evidence_table_latest.json | python3 -m json.tool
```

## Workflow Steps

### Step 1: Verify Source Exists

For Telegram channels, verify handle exists before adding:

```python
# Check if channel exists via MTProto
from mtproto_client import check_channel_exists

result = check_channel_exists('@handle')
if result['exists']:
    print(f"✅ Channel @handle is valid")
else:
    print(f"❌ Channel @handle not found or private")
```

### Step 2: Update Primary Config (sources.yaml)

Use Python yaml library for atomic updates:

```python
import yaml
from datetime import datetime

with open('/home/maksim/.hermes/digest/sources.yaml', 'r') as f:
    data = yaml.safe_load(f)

new_source = {
    'id': 'tg_<handle>',
    'name': 'Display Name',
    'url': 'https://t.me/<handle>',
    'telegram_handle': '@<handle>',
    'type': 'telegram',
    'region': '<Region/Category>',
    'direction': 'telegram_channel',
    'class': 'C1|C2|C3|C4|C5',
    'access_profile': 'open|auth_required',
    'collection_mode': 'telegram',
    'fallback_mode': 'vpn_first|tme_static',
    'fetch_profile': 'mtproto',
    'geo_profile': 'none',
    'early_signal': False,
    'historical_usage': 0.5,
    'verification_success': 0.5,
    'description': 'Brief description'
}

data['source_catalog'].append(new_source)

# Update metadata
data['metadata']['last_updated'] = datetime.now()
data['metadata']['total_sources'] = len(data['source_catalog'])

by_class = {}
by_type = {}
for source in data['source_catalog']:
    by_class[source['class']] = by_class.get(source['class'], 0) + 1
    by_type[source['type']] = by_type.get(source['type'], 0) + 1

data['metadata']['by_class'] = by_class
data['metadata']['by_type'] = by_type

with open('/home/maksim/.hermes/digest/sources.yaml', 'w') as f:
    yaml.dump(data, f, allow_unicode=True, default_flow_style=False, sort_keys=False)
```

### Step 3: Verify Update

Run test digest:
```bash
python3 /home/maksim/.hermes/scripts/collect_sources.py --mode daily
grep <source_id> ~/.hermes/digest/output.json
```
| open | Public access, no auth needed | Most public channels |
| auth_required | Requires login/session | Private channels, groups |

### Fetch Profiles

| Profile | Method | Best For |
|---------|--------|----------|
| mtproto | Telegram MTProto API | Telegram channels |
| static_http | Simple HTTP requests | RSS feeds, static pages |
| playwright_stealth | Headless browser | Cloudflare-protected sites |
| flaresolverr | Proxy service | Captcha-heavy sites |

## Common Pitfalls

### ❌ Don't:
1. Edit sources.yaml manually (YAML is sensitive to formatting)
2. Update only one of the two news_digest scripts (scripts removed in refactoring)
3. Add source without verifying channel exists via MTProto
4. Forget to update metadata counts
5. Use wrong class rating (C1 for personal blogs, etc.)
6. Assume old scripts exist (news_digest_comprehensive.py/news_digest_simple.py removed)

### ✅ Do:
1. Use Python yaml library for all YAML edits
2. Update sources.yaml with atomic updates via execute_code
3. Verify channel handle exists before adding (MTProto check)
4. Always update total_sources and by_class/by_type counts
5. Test with a small digest run first
6. Use current architecture: collect_sources.py + hermes_delegation

## Common Pitfalls

### ❌ Don't:
1. Edit sources.yaml manually (YAML is sensitive to formatting)
2. Reference old scripts (news_digest_comprehensive.py/news_digest_simple.py removed in 2026-05-14 refactoring)
3. Add source without verifying channel exists via MTProto
4. Forget to update metadata counts
5. Use wrong class rating (C1 for personal blogs, etc.)
6. Assume static HTTP works for Cloudflare-protected sites (Arab News, Dahab Pro require playwright_stealth)

### ✅ Do:
1. Use Python yaml library for all YAML edits
2. Update sources.yaml with atomic updates via execute_code
3. Verify channel handle exists before adding (MTProto check)
4. Always update total_sources and by_class/by_type counts
5. Test with a small digest run first
6. Use current architecture: collect_sources.py + hermes_delegation
7. For web-sources blocking direct RSS/HTTP, use `playwright_stealth` fetch profile with `browser_first` fallback

## Web-Sources with Browser-Fallback Pattern

Some websites block direct HTTP/RSS requests (403 Forbidden) but work with browser rendering:

### Arab News Example (2026-05-15)

**Problem**: Direct RSS request returns 403 Forbidden, page requires JS rendering.

**Solution**: Use `playwright_stealth` fetch profile with `browser_first` fallback:

```python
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
    "fallback_mode": "browser_first",  # Fallback to browser if HTTP fails
    "fetch_profile": "playwright_stealth",  # Requires JS rendering
    "geo_profile": "none",
    "early_signal": False,
    "historical_usage": 0.5,
    "verification_success": 0.5,
    "notes": "Leading English-language news organization based in Saudi Arabia. Covers Middle East, world politics, and business."
}
```

**Fetch Profile Decision Tree**:
- `static_http`: RSS feeds, static pages (no JS)
- `playwright_stealth`: Cloudflare-protected sites, JS-heavy pages
- `flaresolverr`: Captcha-heavy sites, complex anti-bot

## sources.yaml v5 Structure and Pitfalls

### Correct Structure (v5)

```yaml
version: 5
description: '...'
metadata:
  last_updated: '2026-05-14 22:08:48+03:00'
  schema_version: 5
  total_sources: 70
  by_class:
    C2: 18
    C1: 14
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
      reason: '...'
  cleanup_history:
    - date: '2026-05-01'
      action: removed_dead_telegram_handles
      added_ids: [...]
      removed_ids: [...]
      reason: '...'
priorities:
  language:
    ru: 1.1
    en: 1.1
quality:
  minimum_sources_per_event: 2
source_catalog:
  - id: <source_id>
    name: ...
    type: ...
```

### Common YAML Structure Errors

**Error**: `yaml.scanner.ScannerError: mapping values are not allowed here`

**Cause**: Incorrect indentation in metadata_changes or cleanup_history sections. The `- date:` line must be indented under the parent list item.

**Fix**: Use execute_code pattern with yaml library only. Never edit manually. If YAML corruption occurs, restore from git:
```bash
cd /home/maksim/.hermes/digest && git checkout sources.yaml
```

**Error**: `yaml.parser.ParserError: expected <block end>, but found '-'`

**Cause**: Source catalog items not properly nested under `source_catalog:` block. The `- id:` line must be indented (2 spaces) under the parent key.

**Fix**: Ensure all source entries are properly indented within source_catalog section.

## Example: Adding @yurasumy (2026-05-12)

**Step 1**: Verify channel exists
```python
result = check_channel_exists('@yurasumy')
# Result: {'exists': True, 'type': 'channel', 'subscribers': 1234}
```

**Step 2**: Add to sources.yaml (via execute_code with yaml)

**Step 3**: Verify
```bash
python3 /home/maksim/.hermes/scripts/collect_sources.py --mode daily
# Result: total_sources: 55, telegram_channels: 29
```

## References

- `references/arabnews_web_source_pattern_20260515.md` — Web-source with browser-fallback pattern (playwright_stealth for Cloudflare-protected sites)
- `references/sources_yaml_v5_structure_20260515.md` — YAML v5 structure and common pitfalls
- `references/atomic_source_update_pattern_20260513.md` — Atomic update pattern documentation
- `military-digest-workflow` — Main digest pipeline skill
- `telegram-social-media-analysis` — Telegram channel operations
- `digest-provider-state` — State tracking for active providers
- `sources.yaml` — Current source catalog (v5 format)
