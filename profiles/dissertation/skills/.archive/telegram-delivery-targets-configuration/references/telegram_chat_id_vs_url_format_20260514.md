# Telegram Chat ID vs URL Format Issue — Session 2026-05-14

**CRITICAL LEARNING**: When adding a Telegram channel as a **delivery target** (recipient of digest), the configuration MUST use numeric Chat ID, NOT URL string.

## Problem Description

### Error Pattern
```
delivery error: Telegram send failed: invalid literal for int() with base 10: 't.me/TumanChannel'
```

This error occurs when the system tries to convert a URL string to an integer Chat ID.

### Wrong Configuration (CAUSES ERROR)
```json
{
  "deliver": "telegram,telegram:t.me/TumanChannel,email:hramof@mail.ru" ❌
}
```

The system expects: `telegram:<numeric_chat_id>`
But receives: `telegram:t.me/TumanChannel` (string that can't be converted to int)

### Correct Configuration
```json
{
  "deliver": "telegram,telegram:-1002470465572,email:hramof@mail.ru" ✅
}
```

## Root Cause

The `jobs.json` delivery field expects Telegram Chat IDs in numeric format:
- Public channels: `-100XXXXXXXX` (negative for channels/groups)
- Private chats: positive integers

URL format (`t.me/username`) is **NOT** supported for delivery targets.

## Solution: Get Chat ID via MTProto API

### Method 1: Using Python Script
```python
from telegram_mtproto_client import TelegramMTProtoClient

client = TelegramMTProtoClient()
chat_info = client.get_chat_meta("TumanChannel")  # username without @

if chat_info:
    print(f"Chat ID: {chat_info['id']}")  # e.g., -1002470465572
```

### Method 2: Using Pre-built Script
```bash
python3 /home/maksim/.hermes/digest/scripts/get_tuman_chat_id_simple.py
```

Expected output: `Chat ID: -1002470465572`

## Step-by-Step: Add Channel as Delivery Target

### 1. Obtain Chat ID
```bash
python3 /home/maksim/.hermes/digest/scripts/get_tuman_chat_id_simple.py
# Output: Chat ID: -1002470465572
```

### 2. Update jobs.json
```python
import json

with open('/home/maksim/.hermes/cron/jobs.json', 'r') as f:
    jobs = json.load(f)

# Get Chat ID from previous step
chat_id = "-1002470465572"

# Update all Military Digest jobs (except Dynamic Keywords)
for job in jobs['jobs']:
    if 'Military Digest' in job.get('name', '') and \n       'Dynamic Keywords' not in job.get('name', ''):
        old_deliver = job.get('deliver', 'telegram')
        new_deliver = f"{old_deliver},telegram:{chat_id}"
        job['deliver'] = new_deliver

with open('/home/maksim/.hermes/cron/jobs.json', 'w') as f:
    json.dump(jobs, f, indent=2)
```

### 3. Apply to All Relevant Jobs
- Daily morning: 05:30
- Daily evening: 18:30  
- Weekly: Monday 07:00
- OnDemand: manual requests

## Format Rules (CRITICAL)

| Format | Example | Status | Notes |
|--------|---------|--------|-------|
| Numeric Chat ID | `telegram:-1002470465572` | ✅ CORRECT | Required for delivery |
| URL format | `telegram:t.me/TumanChannel` | ❌ WRONG | Causes int() conversion error |
| Username format | `telegram:@TumanChannel` | ❌ WRONG | Not supported for delivery |
| Multiple targets | `telegram,telegram:-100XXXX,email:user@example.com` | ✅ CORRECT | Comma-separated |

## Verification Commands

```bash
# Check for old URL format (should be null after fix)
grep "t.me/TumanChannel" /home/maksim/.hermes/cron/jobs.json && \
    echo "⚠️ Old URL format still present!" || echo "✅ All formats corrected"

# Verify deliver field updated correctly
cat /home/maksim/.hermes/cron/jobs.json | python3 -c "
import json,sys; d=json.load(sys.stdin); 
for j in d['jobs']:
    if 'Military Digest' in j.get('name','') and 'Dynamic Keywords' not in j.get('name',''):
        print(f'{j[\"name\"]}: {j[\"deliver\"]}')
"

# Test delivery (if script available)
python3 /home/maksim/.hermes/scripts/digest_telegram_send.py --dry-run 2>&1 | head -20
```

## Common Mistakes to Avoid

| Mistake | Correct Approach | Why |
|---------|------------------|-----|
| Using `telegram:t.me/TumanChannel` | Use `telegram:-1002470465572` | System expects int, not string |
| Adding channel to `sources.yaml` when you want delivery target | Add channel to `jobs.json` deliver field | Different configuration purposes |
| Assuming bot can post without admin rights | Verify bot is admin in target channel | Bot must be admin to post successfully |
| Using username format `@channelname` | Use numeric Chat ID `-100XXXXXXXX` | Telegram API requires Chat ID for delivery |

## Related Files

- **Configuration**: `/home/maksim/.hermes/cron/jobs.json` — Contains delivery targets per job
- **Session Script**: `/home/maksim/.hermes/digest/scripts/get_tuman_chat_id_simple.py` — Get Chat ID via MTProto API
- **Client Library**: `/home/maksim/.hermes/digest/scripts/telegram_mtproto_client.py` — TelegramMTProtoClient class with `get_chat_meta()` method

## References

- [Telegram Delivery Targets Pattern](./references/telegram_delivery_targets_pattern_20260514.md) — Complete guide for adding channels as recipients
- [Military Digest Delivery Targets Skill](../SKILL.md) — Main delivery configuration documentation

---

**Session Date**: 2026-05-14  
**Issue Severity**: CRITICAL (causes complete delivery failure)  
**Resolution Status**: ✅ Resolved with numeric Chat ID format