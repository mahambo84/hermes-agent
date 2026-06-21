---
name: newsnow_reader
description: Parser for NewsNow (https://www.newsnow.co.uk) to extract military-political news for the digest pipeline.
usage: |
  Use this skill as a source collector inside the military digest pipeline.
  It reads key NewsNow sections, filters by relevance, and returns structured items.
endpoints:
  - Main page: https://www.newsnow.co.uk/h/
  - World news: https://www.newsnow.co.uk/h/World+News
  - Hot Topics: https://www.newsnow.co.uk/h/Hot+Topics
  - Military (World): https://www.newsnow.co.uk/h/World+News/War+and+Terrorism/Military+%28World%29
output_format: |
  Each news item: [Источник] Заголовок (Время) - Ссылка
filter_keywords: |
  war, military, defense, security, conflict, troops, drone, missile, sanctions, iran, ukraine, russia, nato, israel, hamas, hezbollah, taliban, army, navy, air force, siege, strike, attack, invasion, occupation, president, minister, diplomacy, treaty, agreement, peace, ceasefire, shooting, bombing, raid, operation, campaign
dependencies:
  - beautifulsoup4
---
# NewsNow Reader Skill

Parses NewsNow (https://www.newsnow.co.uk) to extract military-political news for the digest pipeline.
Uses BeautifulSoup for robust HTML parsing and handles UTF-8 decoding with error tolerance.

## Usage
- Called by digest source collection script:
  `python3 /home/maksim/.hermes/digest/scripts/collect_sources.py`
- Direct script call (service mode):
  `python3 /home/maksim/.hermes/skills/news/newsnow_reader/scripts/read.py`

## Output Format
```
[Источник] Заголовок (Время) - Ссылка
```

## Key Topics Covered
World, Hot Topics, Military (World), Middle East, Business, Technology.

## Filter Keywords
war, military, defense, security, conflict, troops, drone, missile, sanctions, iran, ukraine, russia, nato, israel, hamas, hezbollah, taliban, army, navy, air force, siege, strike, attack, invasion, occupation, president, minister, diplomacy, treaty, agreement, peace, ceasefire, shooting, bombing, raid, operation, campaign.

## Implementation Notes
- Uses `curl` with `Accept-Encoding: identity` and `Accept-Charset: utf-8` to avoid encoding issues.
- Parses `<div class="hl">` and `<div class="item/story">` blocks.
- Extracts title, source, and time from structured spans.
- Limits output to 20 most relevant articles.
- Handles timestamp conversion from Unix epoch to HH:MM.
- Deduplicates URLs to avoid repeats.