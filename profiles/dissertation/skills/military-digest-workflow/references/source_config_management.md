---
name: news-digest-management
category: news
description: News digest management for military-political content aggregation
priority: high
---

## Overview
Handles military-political news aggregation from multiple RSS and Telegram sources with filtering and regional categorization.

## Key Findings

### Working Solution: news_digest.py
- **Status**: Fully functional and actively producing results
- **Sources**: 11 RSS feeds + Telegram channels
- **Output**: 47 relevant articles daily, saved to `~/.hermes/cache/digest/`
- **Features**: Regional grouping, keyword filtering, timestamp logging

### Broken Solution: news_digest_final.py  
- **Issues**: 
  - Uses outdated `newsnow.co.uk` URLs returning 404 errors
  - Contains typo: `newnews.co.uk` instead of `newsnow.co.uk`
  - Returns garbled HTML from error pages
- **Not suitable for production use**

## Configuration
- **Keywords**: Military, political, defense terms in Russian and English (50+ terms)
- **Excluded**: Sports, entertainment, music content
- **Delivery**: Telegram integration configured
- **Schedule**: 06:30 and 18:30 daily

## File Locations
- Working: `/home/maksim/scripts/news_digest.py`
- Broken: `/home/maksim/scripts/news_digest_final.py`
- Backups: `/home/maksim/scripts/news_digest_final.py.bak`
- Output: `~/.hermes/cache/digest/digest_YYYYMMDD_HHMM.txt`

## Usage
```bash
cd /home/maksim/scripts && python3 news_digest.py
```

## Notes
- Always prefer `news_digest.py` over `news_digest_final.py`
- The backup file contains older code and should not be used
- System automatically filters irrelevant content and categorizes by region