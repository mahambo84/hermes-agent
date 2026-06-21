# NewsNow Reader

## Overview
This skill parses the NewsNow (https://www.newsnow.co.uk) aggregator to extract military-political news relevant for a doajnik (military-political digest).

## Files
- `SKILL.md` — skill metadata and description
- `scripts/read.py` — main script that fetches and filters news
- `references/config.yaml` — configuration with URLs and filter keywords

## Usage
Run the skill via: `hermes run skill:newsnow_reader`

The script will:
1. Fetch HTML from configured NewsNow URLs
2. Extract article links, titles, and sources
3. Filter by military-political keywords
4. Output formatted list suitable for digest inclusion

## Output Format
```
[Источник] Заголовок (Время) - Ссылка
```

## Notes
- NewsNow may require JavaScript; this script uses curl and simple regex parsing, which works for static HTML parts.
- If dynamic content blocking is encountered, consider using a headless browser (playwright/puppeteer) in a future update.