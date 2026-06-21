---
name: telegram-delivery-targets-configuration
description: Configure Telegram channels as delivery targets for military-political digest publication — Chat ID format, MTProto API integration, troubleshooting.
version: 1.0.1
author: Local Workflow
license: MIT
metadata:
  hermes:
    tags: [telegram, delivery, configuration, chat-id, mtproto]
    category: mlops
---

# Telegram Delivery Targets Configuration

Use this skill to add and configure Telegram channels as recipients of the military-political digest.

## Critical Distinction: Sources vs Targets

The system has **two completely separate configurations**:

| Purpose | File | Direction | Example |
|---------|------|-----------|---------|
| **Collect news FROM** | `sources.yaml` | INBOUND | `@rybar`, `https://rss.url` |
| **Send digest TO** | `jobs.json` | OUTBOUND | `telegram:-1002470465572` |

**Common Mistake**: Adding a channel to `sources.yaml` when you want it as a delivery target. These are opposite directions!

## When to Use This Skill

Trigger this skill when:
- You want to add a new Telegram channel as digest recipient
- You need to update delivery targets (add/remove platforms)
- Digest is not appearing in expected channels
- Bot posting fails in target channels
- Chat ID format errors occur (`invalid literal for int()`)

## Quick Start: Add Telegram Channel

### CRITICAL: Chat ID Format Required (NOT URL)

**ROOT CAUSE OF DELIVERY FAILURES**: The `jobs.json` delivery field requires **numeric Chat ID**, NOT URL string.

**Error Pattern**:
```
delivery error: Telegram send failed: invalid literal for int() with base 10: 't.me/TumanChannel'
```

This occurs when using URL format (`telegram:t.me/username`) instead of numeric Chat ID.

### Step 1: Obtain Chat ID via MTProto API (CRITICAL FIRST STEP)

**Method A — Using Pre-built Script**:
```bash
python3 /home/maksim/.hermes/digest/scripts/get_tuman_chat_id_simple.py
# Output: Chat ID: -1002470465572
```

**Method B — Using Python Directly**:
```python
from telegram_mtproto_client import TelegramMTProtoClient

client = TelegramMTProtoClient()
chat_info = client.get_chat_meta("TumanChannel")  # username without @

if chat_info:
    print(f"Chat ID: {chat_info['id']}")  # e.g., -1002470465572
```

### Step 2: Edit jobs.json with Numeric Chat ID

```python
import json

# Load configuration
with open('/home/maksim/.hermes/cron/jobs.json', 'r') as f:
    jobs = json.load(f)

# Get Chat ID from previous step (replace with actual ID)
chat_id = "-1002470465572"  # e.g., -1002470465572 for @TumanChannel

# Update all Military Digest jobs
for job in jobs['jobs']:
    if 'Military Digest' in job.get('name', '') and 'Dynamic Keywords' not in job.get('name', ''):
        old_deliver = job.get('deliver', 'telegram')
        new_deliver = f"{old_deliver},telegram:{chat_id}"  # Use numeric ID!
        job['deliver'] = new_deliver

# Save changes
with open('/home/maksim/.hermes/cron/jobs.json', 'w') as f:
    json.dump(jobs, f, indent=2)

print("Delivery targets updated successfully")
```

### Step 3: Format Rules (CRITICAL)

| Rule | Correct Format | Incorrect Format | Why |
|------|---------------|------------------|-----|
| Public channel | `telegram:-1002470465572` | `telegram:t.me/TumanChannel` | System expects int, not string |
| Username format | N/A (not supported) | `telegram:@TumanChannel` | Not supported for delivery |
| Multiple targets | `telegram,telegram:-100XXXX,email:user@example.com` | `telegram,t.me/ch1,email:...` | Must use numeric IDs |
| Case sensitivity | lowercase Chat ID format | `Telegram:`, `TELEGRAM:` | Use lowercase `telegram:` prefix |

### Step 4: Apply to All Jobs

Update these jobs:
- ✅ `Military Digest 05:30` (daily morning)
- ✅ `Military Digest 18:30` (daily evening)  
- ✅ `Military Digest Weekly 7:00` (weekly Monday)
- ✅ `Military Digest OnDemand` (manual requests)

### Step 5: Verification

```bash
# Check updated deliver field
cat /home/maksim/.hermes/cron/jobs.json | python3 -c "
import json,sys; d=json.load(sys.stdin); 
for j in d['jobs']:
    if 'Military Digest' in j.get('name','') and 'Dynamic Keywords' not in j.get('name',''):
        print(f'{j[\"name\"]}: {j[\"deliver\"]}')
"

# Check for old URL format (should be null after fix)
grep "t.me/TumanChannel" /home/maksim/.hermes/cron/jobs.json && \
    echo "⚠️ Old URL format still present!" || echo "✅ All formats corrected to numeric Chat ID"
```

## Production Patterns

### Multiple Targets

```json
{
  "deliver": "telegram,telegram:-1002470465572,telegram:-100XXXXXXXX,email:user@example.com"
}
```

**Benefits**:
- Redundancy: If one target fails, others still receive digest
- Distribution: Send to multiple channels for wider reach
- Mixed platforms: Telegram + email simultaneously

### Bot Permissions Checklist

Before expecting successful posts:
- [ ] Bot is admin in target channel
- [ ] Bot can post messages (not muted)
- [ ] Channel allows bot posting settings are enabled
- [ ] Test manual post from bot first

## Troubleshooting

### Digest Not Appearing in Target Channel — Chat ID Format Error

**Symptom**: 
```
delivery error: Telegram send failed: invalid literal for int() with base 10: 't.me/TumanChannel'
```

**Root Cause**: Using URL format (`telegram:t.me/username`) instead of numeric Chat ID.

**Diagnosis**:
```bash
# Check if deliver field uses URL format (WRONG) or numeric ID (CORRECT)
grep "deliver" /home/maksim/.hermes/cron/jobs.json | grep -E "t\.me/|@.*Channel" && \
    echo "❌ ERROR: Using URL/username format instead of numeric Chat ID!" || \
    echo "✅ Format appears correct (uses numeric IDs)"

# Verify all Military Digest jobs use numeric Chat IDs
cat /home/maksim/.hermes/cron/jobs.json | python3 -c "
import json,sys; d=json.load(sys.stdin); 
for j in d['jobs']:
    if 'Military Digest' in j.get('name','') and 'Dynamic Keywords' not in j.get('name',''):
        deliver = j.get('deliver', '')
        if 't.me/' in deliver or '@' in deliver:
            print(f'{j[\"name\"]}: ❌ WRONG FORMAT — {deliver}')
        else:
            print(f'{j[\"name\"]}: ✅ CORRECT — {deliver}')
"
```

**Fix**:
1. Get numeric Chat ID via MTProto API (see Step 1 above)
2. Replace URL format with numeric Chat ID in all jobs
3. Verify with grep command above

### Delivery Field Not Updating

**Symptom**: Changes to jobs.json not taking effect

**Diagnosis**:
```bash
# Check file timestamp
ls -la /home/maksim/.hermes/cron/jobs.json

# Check cron schedule
crontab -l | grep digest
```

**Fixes**:
1. Ensure cron has read permissions on jobs.json
2. Restart cron service if needed
3. Verify JSON is valid: `python3 -m json.tool /home/maksim/.hermes/cron/jobs.json`

## Common Mistakes to Avoid (CRITICAL)

❌ **CRITICAL WRONG**: Using `telegram:t.me/TumanChannel` (URL format)  
✅ **CORRECT**: Use `telegram:-1002470465572` (numeric Chat ID)

**Why this matters**: The system tries to convert the deliver field value to an integer. URL strings fail this conversion, causing complete delivery failure.

❌ **WRONG**: Adding channel to `sources.yaml` when you want it as recipient  
✅ **CORRECT**: Add channel to `jobs.json` deliver field

❌ **WRONG**: Using `telegram:@username` for public channels  
✅ **CORRECT**: Use numeric Chat ID (URL/username formats not supported)

❌ **WRONG**: Assuming bot can post without admin rights  
✅ **CORRECT**: Verify bot is admin in target channel before expecting posts

## References

- [Telegram Chat ID vs URL Format Issue](./references/telegram_chat_id_vs_url_format_20260514.md) — CRITICAL: numeric Chat ID required, not URL. Error patterns, how to get Chat ID via MTProto API, verification commands
- [Telegram Delivery Targets Pattern](./references/telegram_delivery_targets_pattern_20260514.md) — Step-by-step guide for adding channels as recipients (jobs.json vs sources.yaml)

## Related Skills

- `military-digest-troubleshooting`: Full digest pipeline troubleshooting
- `source-config-management`: Source configuration and RSS management
- `military-digest`: Full digest pipeline workflow

---

**Session Date**: 2026-05-14  
**Issue Severity**: CRITICAL (causes complete delivery failure)  
**Resolution Status**: ✅ Resolved with numeric Chat ID format