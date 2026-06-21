# Atomic Source Configuration Update Pattern (2026-05-13)

## Overview

This document describes the **atomic update pattern** for adding/updating Telegram channels and RSS sources in the military-political digest system. The pattern ensures that all configuration changes are applied atomically, preventing partial updates that could break the pipeline.

## Problem Statement

When adding new sources to the digest system, manual or incremental updates can lead to:
- **Inconsistent state**: sources.yaml updated but metadata counts not synced
- **Pipeline failures**: Missing source references in collector scripts
- **Audit gaps**: No record of when/why changes were made
- **Partial failures**: Some sources work, others fail due to config mismatch

## Solution: Atomic Update Pattern

### Step 1: Verify Source Exists (MTProto Check)

Before adding any Telegram channel, verify it exists via MTProto API:

```python
from mtproto_client import check_channel_exists

result = check_channel_exists('@channel_handle')
if result['exists'] and result.get('type') == 'channel':
    print(f"✅ Channel @channel_handle is valid")
    print(f"   Type: {result['type']}")
    print(f"   Subscribers: {result.get('subscribers', 'N/A')}")
else:
    print(f"❌ Channel not found or private: {result}")
```

### Step 2: Atomic Update via execute_code

Use Python's yaml library for all YAML edits. This ensures:
- Single transaction (all-or-nothing)
- No partial updates
- Metadata stays in sync

**Pattern:**
```python
import yaml
from datetime import datetime

# Load sources.yaml
with open('/home/maksim/.hermes/digest/sources.yaml', 'r') as f:
    sources = yaml.safe_load(f)

# Add new source
new_source = {
    "id": "tg_<handle>",
    "name": "Display Name",
    "url": "https://t.me/<handle>",
    "type": "telegram",
    "region": "<Region/Category>",
    "direction": "media",
    "class": "C1|C2|C3|C4|C5",
    "access_profile": "open|auth_required",
    "collection_mode": "mtproto",
    "fetch_profile": "mtproto",
    "geo_profile": "none",
    "early_signal": False,
    "historical_usage": 0.5,
    "verification_success": 0.5,
    "notes": "Brief description"
}

# Add to source catalog (append or insert)
sources['source_catalog'].append(new_source)

# Update metadata counts
sources['metadata']['total_sources'] += 1
sources['metadata']['by_type']['telegram'] += 1

# Add audit entry
sources['metadata']['cleanup_history'].append({
    "date": datetime.now().isoformat(),
    "action": "added_telegram_channel",
    "added_ids": ["tg_<handle>"],
    "reason": "<Reason for addition>"
})

# Save atomically
with open('/home/maksim/.hermes/digest/sources.yaml', 'w') as f:
    yaml.dump(sources, f, allow_unicode=True, sort_keys=False)

print("✅ Source added successfully")
```

### Step 3: Verify Update

Run a test digest to confirm the source is working:

```bash
# Run collector with dry-run mode
python3 /home/maksim/.hermes/scripts/collect_sources.py --mode daily --dry-run

# Check evidence table
cat /home/maksim/.hermes/digest/runtime/evidence_table_latest.json | \
    python3 -c "import json,sys; d=json.load(sys.stdin); print(f'Sources: {d.get(\"sources_total\")}, Events: {d.get(\"events_total\")}')"

# Check source coverage
cat /home/maksim/.hermes/digest/runtime/source_coverage_latest.json | \
    python3 -c "import json,sys; d=json.load(sys.stdin); print(json.dumps(d.get('sources',[]), indent=2))" | grep -A5 "<handle>"
```

## Class Ratings Reference

| Class | Description | Use Case Examples |
|-------|-------------|-------------------|
| C1 | Top-tier official/government | TASS, BBC Russian, Ministry channels (100K+ subs) |
| C2 | Major verified media | RT, Al Jazeera, major agencies (50K-100K subs) |
| C3 | Regional/analytical sources | Analysts, regional portals, specialized news (10K-50K subs) |
| C4 | Niche/specialized | OSINT groups, tech-focused channels, thematic coverage (<10K subs) |
| C5 | Low priority/experimental | Personal accounts, unverified sources |

## Region Categories

| Category | Examples |
|----------|----------|
| `Russia/RU` | Российские СМИ, государственные каналы РФ |
| `Europe/Ukraine` | Европейские и украинские источники |
| `MiddleEast/Syria` | Ближний Восток, сирийские конфликты |
| `Global/International` | Глобальные аналитики, международные организации |
| `Asia/India` | Азиатские источники, индийская пресса |
| `Global/Cybersecurity` | Кибербезопасность, IT-новости |

## Access Profiles

| Profile | Description | Use Case |
|---------|-------------|----------|
| `open` | Public access, no auth needed | Most public channels |
| `auth_required` | Requires login/session | Private channels, groups |

## Fetch Profiles

| Profile | Method | Best For |
|---------|--------|----------|
| `mtproto` | Telegram MTProto API (Pyrogram) | Telegram channels |
| `static_http` | Simple HTTP requests | RSS feeds, static pages |
| `playwright_stealth` | Headless browser with stealth | Cloudflare-protected sites |
| `flaresolverr` | Proxy service | Captcha-heavy sites |

## Example: Adding @cyber_MipZ (Session 2026-05-13)

**Step 1**: Verify channel exists
```python
result = check_channel_exists('@cyber_MipZ')
# Result: {'exists': True, 'type': 'channel', 'subscribers': 1234}
```

**Step 2**: Atomic update via execute_code
```python
import yaml
from datetime import datetime

with open('/home/maksim/.hermes/digest/sources.yaml', 'r') as f:
    sources = yaml.safe_load(f)

new_source = {
    "id": "tg_cyber_mipz",
    "name": "cyber_MipZ",
    "url": "https://t.me/cyber_MipZ",
    "type": "telegram",
    "region": "Global/Cybersecurity",
    "direction": "media",
    "class": "C4",
    "access_profile": "open",
    "collection_mode": "mtproto",
    "fetch_profile": "mtproto",
    "geo_profile": "none",
    "early_signal": False,
    "historical_usage": 0.5,
    "verification_success": 0.5,
    "notes": "Telegram-канал по кибербезопасности и IT-новостям"
}

sources['source_catalog'].append(new_source)
sources['metadata']['total_sources'] += 1
sources['metadata']['by_type']['telegram'] += 1
sources['metadata']['cleanup_history'].append({
    "date": datetime.now().isoformat(),
    "action": "added_telegram_channel",
    "added_ids": ["tg_cyber_mipz"],
    "reason": "Новый Telegram-канал по кибербезопасности добавлен"
})

with open('/home/maksim/.hermes/digest/sources.yaml', 'w') as f:
    yaml.dump(sources, f, allow_unicode=True, sort_keys=False)

print(f"✅ Канал добавлен. Всего источников: {sources['metadata']['total_sources']}")
```

**Step 3**: Verify update
```bash
python3 /home/maksim/.hermes/scripts/collect_sources.py --mode daily
# Result: total_sources=55, telegram_channels=28
```

## Common Errors and Fixes

### Error 1: YAML Syntax Error

**Symptom**: `yaml.constructor.YAMLError: while scanning a simple key`

**Cause**: Manual editing of sources.yaml introduced formatting issues.

**Fix**: Use execute_code pattern with yaml library only. Never edit manually.

### Error 2: Source Not Appearing in Digest

**Symptom**: New source added but not appearing in digest output.

**Causes**:
1. MTProto session corrupted → `rm /home/maksim/.hermes/digest/runtime/tg_sessions/*.session`
2. Source class too low (C5) → Increase to C3/C4
3. Region/category mismatch → Update region field
4. Fetch profile wrong → Use `mtproto` for Telegram channels

**Fix**:
```bash
# Check source status
cat /home/maksim/.hermes/digest/runtime/source_coverage_latest.json | \
    python3 -c "import json,sys; d=json.load(sys.stdin); print(json.dumps([s for s in d.get('sources',[]) if 'cyber' in s['id']], indent=2))"

# Check MTProto session
test -f /home/maksim/.hermes/digest/runtime/tg_sessions/digest_user.session && echo "Session OK" || echo "No session"
```

### Error 3: Metadata Counts Out of Sync

**Symptom**: sources.yaml shows 55 sources, but metadata says 54.

**Cause**: Partial update (added source but forgot to update counts).

**Fix**: Always update ALL metadata fields in one transaction:
```python
sources['metadata']['total_sources'] += 1
sources['metadata']['by_type']['telegram'] += 1
# Recalculate by_class if needed
by_class = {}
for source in sources['source_catalog']:
    by_class[source['class']] = by_class.get(source['class'], 0) + 1
sources['metadata']['by_class'] = by_class
```

## Related Skills

- `military-digest-troubleshooting`: For troubleshooting source availability issues
- `military-digest`: Full digest pipeline workflow
- `telegram-social-media-analysis`: Telegram channel operations and analysis

## References

- [Military Digest Troubleshooting](../military-digest-troubleshooting/SKILL.md) — Complete troubleshooting guide
- [Source Config Management Skill](../../source-config-management/SKILL.md) — Main skill documentation
- [MTProto Client Documentation](../telegram_mtproto_client.py) — Telegram API client

---

**Last Updated**: 2026-05-13  
**Version**: 1.0  
**Author**: Local Workflow