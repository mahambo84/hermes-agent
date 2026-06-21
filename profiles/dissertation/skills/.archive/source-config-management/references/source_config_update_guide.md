# Source Configuration Update Guide

## Overview

This guide documents the pattern for adding/updating Telegram channels and RSS sources in the military-political digest system.

**Last Updated**: 2026-05-12
**Author**: Local Workflow

---

## Files to Update (3 files)

### 1. Primary Configuration

**Path**: `/home/maksim/.hermes/digest/sources.yaml`

**Method**: Use Python yaml library for atomic updates (avoid manual editing):

```python
import yaml

with open('/home/maksim/.hermes/digest/sources.yaml', 'r') as f:
    data = yaml.safe_load(f)

new_source = {
    'id': 'tg_yurasumy',
    'name': 'Юра Суми',
    'url': 'https://t.me/yurasumy',
    'telegram_handle': '@yurasumy',
    'type': 'telegram',
    'region': 'Global/International',
    'direction': 'telegram_channel',
    'class': 'C3',
    'access_profile': 'open',
    'collection_mode': 'telegram',
    'fallback_mode': 'vpn_first',
    'fetch_profile': 'mtproto',
    'geo_profile': 'none',
    'early_signal': False,
    'historical_usage': 0.5,
    'verification_success': 0.5,
    'description': 'Военно-политический аналитик'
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

### 2. Production Scripts (BOTH required)

**File A**: `/home/maksim/scripts/news_digest_comprehensive.py`
- Full version with all features
- Update telegram_sources list around line 152-158

**File B**: `/home/maksim/scripts/news_digest_simple.py`
- Lightweight version for quick digests
- Update telegram_sources list around line 150-160

**Update Pattern**:
```python
telegram_sources = [
    {"name": "ТАСС", "url": "https://t.me/s/tass_agency", "region": "РФ"},
    # ... existing sources ...
    {"name": "Юра Суми", "url": "https://t.me/yurasumy", "region": "Global"},  # NEW
]
```

### 3. Verification

Run test digest:
```bash
python3 /home/maksim/.hermes/scripts/digest_collect_sources.py --mode daily
```

Check logs for new channel inclusion.

---

## Source Classification Guide

### Class Ratings (C1-C5)

| Class | Description | Examples |
|-------|-------------|----------|
| C1 | Top-tier official/government | TASS, BBC Russian, Ministry channels |
| C2 | Major verified media | RT, Al Jazeera, major agencies |
| C3 | Regional/analytical sources | Analysts, regional portals |
| C4 | Niche/specialized | OSINT groups, tech-focused |
| C5 | Low priority/experimental | Personal accounts, unverified |

### Region Categories

- `Russia/RU` — Российские СМИ и источники
- `Europe/Ukraine` — Европейские и украинские
- `MiddleEast/Syria` — Ближний Восток
- `Global/International` — Глобальные аналитики
- `Asia/India` — Азиатские источники

### Access Profiles

| Profile | Description | Use Case |
|---------|-------------|----------|
| open | Public access, no auth needed | Most public channels |
| auth_required | Requires login/session | Private channels, groups |

### Fetch Profiles

| Profile | Method | Best For |
|---------|--------|----------|
| mtproto | Telegram MTProto API | Telegram channels |
| static_http | Simple HTTP requests | RSS feeds, static pages |
| playwright_stealth | Headless browser | Cloudflare-protected sites |
| flaresolverr | Proxy service | Captcha-heavy sites |

---

## Common Pitfalls

### ❌ Don't:
1. Edit sources.yaml manually (YAML is sensitive to formatting)
2. Update only one of the two news_digest scripts
3. Add source without verifying channel exists via MTProto
4. Forget to update metadata counts
5. Use wrong class rating (C1 for personal blogs, etc.)

### ✅ Do:
1. Use Python yaml library for all YAML edits
2. Update BOTH news_digest_comprehensive.py AND news_digest_simple.py
3. Verify channel handle exists before adding
4. Always update total_sources and by_class/by_type counts
5. Test with a small digest run first

---

## Example: Adding @yurasumy (2026-05-12)

**Step 1**: Add to sources.yaml
```python
new_source = {
    'id': 'tg_yurasumy',
    'name': 'Юра Суми',
    'url': 'https://t.me/yurasumy',
    'telegram_handle': '@yurasumy',
    'type': 'telegram',
    'region': 'Global/International',
    'direction': 'telegram_channel',
    'class': 'C3',
    'access_profile': 'open',
    'collection_mode': 'telegram',
    'fallback_mode': 'vpn_first',
    'fetch_profile': 'mtproto',
    'geo_profile': 'none',
    'early_signal': False,
    'historical_usage': 0.5,
    'verification_success': 0.5,
    'description': 'Военно-политический аналитик'
}
```

**Step 2**: Update both scripts (add to telegram_sources list)

**Step 3**: Verify
```bash
python3 /home/maksim/.hermes/scripts/digest_collect_sources.py --mode daily
grep yurasumy ~/.hermes/digest/output.json
```

**Result**: ✅ Successfully added, total sources: 54 (27 Telegram channels)

---

## Related Documentation

- `source-config-management` — Main source management skill
- `military-digest-workflow` — Main digest pipeline skill
- `telegram-social-media-analysis` — Telegram channel operations
- `digest-provider-state` — State tracking for active providers
