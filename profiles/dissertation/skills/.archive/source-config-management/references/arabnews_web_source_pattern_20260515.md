# Arab News Web-Source Pattern (2026-05-15)

## Overview

This document describes the **web-source with browser-fallback pattern** for adding websites that block direct HTTP/RSS requests but work with browser rendering. The pattern was established during the addition of Arab News to the military-political digest system.

## Problem Statement

Arab News (https://www.arabnews.com/) blocks direct RSS feed requests:

```bash
curl -I https://www.arabnews.com/rss
# HTTP/2 403 Forbidden
```

The website requires JavaScript rendering and browser-level authentication bypass mechanisms. Direct HTTP requests are rejected with 403 Forbidden, even though the content is publicly available when accessed through a real browser.

## Solution: Browser-Fallback Pattern

### Step 1: Verify Site Accessibility via Browser

Before adding a web-source that might require JS rendering, verify accessibility:

```python
from selenium import webdriver
from selenium.webdriver.chrome.options import Options

# Quick browser test
options = Options()
options.add_argument('--headless')
driver = webdriver.Chrome(options=options)
driver.get('https://www.arabnews.com/')

try:
    # Check if RSS endpoint exists and returns content
    driver.get('https://www.arabnews.com/rss')
    rss_content = driver.execute_script("return document.body.innerText")
    if 'Arab News' in rss_content or len(rss_content) > 1000:
        print("✅ Site accessible via browser")
    else:
        print("❌ RSS endpoint empty or blocked")
except Exception as e:
    print(f"❌ Error: {e}")

driver.quit()
```

### Step 2: Configure Source with playwright_stealth

For sites requiring JS rendering, use `playwright_stealth` fetch profile:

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
    "collection_mode": "http",  # Primary: HTTP request
    "fallback_mode": "browser_first",  # Fallback to browser if HTTP fails
    "fetch_profile": "playwright_stealth",  # Requires JS rendering
    "geo_profile": "none",
    "early_signal": False,
    "historical_usage": 0.5,
    "verification_success": 0.5,
    "notes": "Leading English-language news organization based in Saudi Arabia. Covers Middle East, world politics, and business."
}
```

### Step 3: Atomic Update via execute_code

Use the atomic update pattern (see `atomic_source_update_pattern_20260513.md`):

```python
import yaml

with open('/home/maksim/.hermes/digest/sources.yaml', 'r') as f:
    sources = yaml.safe_load(f)

sources['source_catalog'].append(new_source)
sources['metadata']['total_sources'] += 1
sources['metadata']['by_type']['website'] += 1
sources['metadata']['last_updated'] = '2026-05-15 08:30:00+03:00'

with open('/home/maksim/.hermes/digest/sources.yaml', 'w') as f:
    yaml.dump(sources, f, allow_unicode=True, sort_keys=False)

print(f"✅ Arab News added. Total sources: {sources['metadata']['total_sources']}")
```

## Fetch Profile Decision Tree

### When to Use `playwright_stealth`

| Condition | Fetch Profile | Notes |
|-----------|---------------|-------|
| Site returns 403 on direct RSS/HTTP request | `playwright_stealth` | Cloudflare protection, JS rendering required |
| Page requires JavaScript for content loading | `playwright_stealth` | Dynamic content, API calls from client |
| Anti-bot measures present | `playwright_stealth` | Captcha challenges, fingerprinting |

### When to Use `static_http`

| Condition | Fetch Profile | Notes |
|-----------|---------------|-------|
| RSS feed accessible via curl | `static_http` | Standard RSS/XML feeds |
| Static HTML pages | `static_http` | No JS required |
| Simple API endpoints | `static_http` | REST/JSON APIs without auth |

### When to Use `flaresolverr`

| Condition | Fetch Profile | Notes |
|-----------|---------------|-------|
| Captcha challenges | `flaresolverr` | Proxy service handles CAPTCHA |
| Complex anti-bot | `flaresolverr` | Advanced bot detection |
| IP-based rate limiting | `flaresolverr` | Rotates IPs automatically |

## Arab News Specific Notes

### Content Coverage

- **Primary focus**: Middle East, Saudi Arabia, Gulf region
- **Secondary coverage**: World politics, business, technology
- **Language**: English (primary), Arabic (secondary)
- **Update frequency**: Real-time news updates
- **RSS endpoint**: https://www.arabnews.com/rss (requires browser rendering)

### Class Rating Justification

**C3** - Regional/analytical source:
- Major international news organization
- Official presence in Saudi Arabia
- Significant regional influence
- Not top-tier global (C1/C2) but well-established (C3)

### Access Profile

**open** - Public access, no auth needed:
- Content freely accessible to anyone
- No login required for RSS/news content
- Public website with open access policy

## Testing and Verification

### Step 1: Verify Source in sources.yaml

```bash
grep -A 20 "arabnews_main" /home/maksim/.hermes/digest/sources.yaml
```

Expected output should show all fields properly configured.

### Step 2: Run Test Digest

```bash
cd /home/maksim/.hermes
python3 scripts/collect_sources.py --mode daily

# Check results
cat digest/runtime/evidence_table_latest.json | python3 -m json.tool | grep -A 10 "arabnews"
```

### Step 3: Monitor Digest Output

Check that Arab News articles appear in the Telegram digest with proper formatting and attribution.

## Related Patterns

- `atomic_source_update_pattern_20260513.md` — Atomic update pattern for sources.yaml
- `sources_yaml_v5_structure_20260515.md` — YAML v5 structure and common pitfalls
- `military-digest-troubleshooting` — Troubleshooting source availability issues

## References

- [Arab News Official Website](https://www.arabnews.com/)
- [Playwright Stealth Documentation](https://github.com/berlinschorsch/playwright-stealth)
- [Military Digest Troubleshooting Skill](../military-digest-troubleshooting/SKILL.md)

---

**Last Updated**: 2026-05-15  
**Version**: 1.0  
**Author**: Local Workflow  
**Related Session**: Arab News web-source addition (job_id: 80e6e9a1e0ba)