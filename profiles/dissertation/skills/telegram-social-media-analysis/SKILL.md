---
name: telegram-social-media-analysis
description: Complete Telegram channel operations from raw data access via Pyrogram to smart analysis with scoring and interest filtering
version: 1.0.0
author: Local Workflow
license: MIT
metadata:
  hermes:
    tags: [telegram, social-media, monitoring, analysis]
    category: social-media
---

# Telegram Social Media Analysis

## Overview

Complete workflow for Telegram channel operations including raw data access (Pyrogram client) and smart analysis with scoring algorithms. Supports both manual exploration and automated cron-based monitoring.

**Two Main Components**:
1. Telegram Channels Manager — Raw data access, post retrieval, search operations
2. Telegram Channels Monitor — Smart analysis with interest scoring, trend detection

## Architecture

Telegram Channels Manager (Raw Data Access) -> Telegram Channels Monitor (Smart Analysis)

```
┌─────────────────────────────┐    ┌─────────────────────────────┐
│  Telegram Channels Manager  │    │  Telegram Channels Monitor  │
│  (Raw Data Access)          │    │  (Smart Analysis)           │
└─────────────────────────────┘    └─────────────────────────────┘
         ↓                                ↓
   Pyrogram Client              Scoring Algorithm + Filters
   - Channel subscriptions      - Freshness factor
   - Post retrieval             - Media presence
   - Keyword search             - Text structure analysis
   - Real-time monitoring       - Referred content bonus
```

## When to Use

Use this skill when:
- Accessing raw Telegram channel data programmatically
- Running smart analysis of channel posts with interest scoring
- Setting up cron-based monitoring for specific channels
- Troubleshooting Pyrogram session issues or FloodWait errors
- Exporting channel data to JSON/CSV formats

## Labeled Subsections

### Raw Data Access (telegram-channels-manager)

Pyrogram-based client operations for reading posts, monitoring channels, and analyzing content.

**Key Features**:
- Channel subscription management
- Post retrieval with pagination
- Keyword search across channels
- Real-time monitoring with rate limiting
- Content analysis (topics, sentiment)
- Data export to JSON/CSV

**Configuration**:
Session file location: /home/maksim/.hermes/digest/runtime/tg_sessions/digest_user.session

API credentials (from .env):
TELEGRAM_API_ID=24280306
TELEGRAM_API_HASH=<your_hash>

**User Channels**: 58 subscriptions across technology, automotive, military/OSINT, finance, and transport topics.

### Smart Analysis (telegram-channels-monitor)

Interest-based scoring algorithm for identifying most interesting posts during user absence.

**Scoring Factors v3**:
- Post freshness (age in hours)
- Media presence (photos/videos bonus)
- Activity structure (text complexity)
- Mentions and references
- View counts (optional)
- Referred/reposted content bonus
- Noise penalty (single-reaction spam, emoji spam)

**CLI Parameters**:
--channels — Comma-separated channel list
--all-subscriptions — Analyze all available subscriptions
--limit — Messages to fetch per channel
--top — Top posts to display per channel
--min-score — Active post threshold
--safe-mode — Continue on individual channel errors
--include-views — Include view counts in scoring
--with-entities — Extract entities
--with-trend — Calculate topic trends vs previous run
--max-age-hours — Filter posts by age

## Session Management

### Production Setup

Session file: /home/maksim/.hermes/digest/runtime/tg_sessions/telegram_channels_monitor.session

**Critical Pattern**:
client = Client(
    name="channels_monitor",
    api_id=int(API_ID),
    api_hash=API_HASH,
    session_string=str(SESSION_FILE),  # Not bytes!
    in_memory=False
)

### Common Session Issues

1. Session file not found: Verify path exists before initialization
2. FloodWait (420): Use async sleep between requests; do not reinitialize client
3. Async sorting pitfall: Use synchronous wrapper for scoring in async context

## Rate Limiting Best Practices

**Telegram API Limits**:
- GetFullChannel/GetHistory: ~25-30 seconds per channel
- Search posts: ~10-15 seconds
- FloodWait handling: Exponential backoff

**Recommended Settings**:
--base-delay-sec 2.0    # Base delay between requests
--global-rpm 30         # Global rate limit (requests/minute)
--max-retries-per-chat 3  # Retry count for FloodWait

## Cron Automation

### Operational Monitoring (Every 12 hours)
0 */12 * * * cd /home/maksim/.hermes/scripts && python3 smart_analyzer_final.py --safe-mode --max-age-hours 12 >> ~/.hermes/logs/tg_analyzer.log 2>&1

### Daily Digest (Every day at 6 AM)
0 6 * * * cd /home/maksim/.hermes/scripts && python3 smart_analyzer_final.py --safe-mode --max-age-hours 24 >> ~/.hermes/logs/tg_analyzer.log 2>&1

### Full Analysis (Weekly, Sunday 9 AM)
0 9 * * 0 cd /home/maksim/.hermes/scripts && python3 smart_analyzer_final.py --safe-mode --with-trend >> ~/.hermes/logs/tg_analyzer.log 2>&1

## References

- references/session_production_setup.md — Production configuration details
- references/session_max_completeness.md — Maximum completeness mode settings
- references/session_analysis.md — Analysis workflow patterns

## Related Skills

- military-digest-workflow — Military-political digest pipeline (uses Telegram sources)
- advanced-web-scraping — Alternative source collection for blocked channels
- nlp-advanced-analysis — Enhanced content analysis integration

## Troubleshooting

### FloodWait Exhaustion (>5 consecutive errors)

Symptom: All channels returning FloodWait errors

Mitigation: Switch to web render fallback (t.me/s/ URLs) without reinitializing client.

### Zero Posts from Channels

Possible Causes:
- Channel deleted or renamed (username not occupied)
- Private channel without authorization
- Empty channel (increase --limit)
- All posts filtered by age (decrease --max-age-hours)

### Session Corruption

Symptoms: Login prompts on every run, authentication errors

Fix: Delete session file and re-authenticate:
rm ~/.hermes/digest/runtime/tg_sessions/*.session
# Re-run with Pyrogram client (will create fresh session)

## Output Formats

### Text Report (Default)
- Channel name only
- Top posts with score, date, truncated text
- Direct links to posts (if available)

### JSON Export
{
  "export_date": "2026-05-10T06:30:00Z",
  "total_channels": 42,
  "channels": [
    {
      "id": -1001887972142,
      "title": "Channel Name",
      "username": "@channel",
      "type": "channel",
      "posts_analyzed": 50
    }
  ]
}

### Full Report with Links
Run with --with-links flag to include direct post URLs in output.