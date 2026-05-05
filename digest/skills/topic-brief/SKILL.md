---
id: topic-brief
name: Topic Brief
version: 1.0
inputs:
  - topic: string (required)
  - time_window: 24h | 48h | 7d (default 48h)
  - geographic_focus: global | africa | middle_east | eastern_europe (default global)
  - depth: light | normal | deep (default normal)
  - recipients: telegram chat_id + email list
outputs:
  - runtime/topic_briefs/<run_id>/{collect.json, clusters.json, assessment.json, draft.md, final.md, delivery.json}
  - Telegram + email доставка
required_tools:
  - web (web_render, mtproto_fetch)
  - messaging (send_message)
  - cronjob (для само-планирования при scheduled brief)
required_services:
  - services/web_render :8090
  - LMStudio :1234
  - Honcho :8000 (reuse кеша по теме)
---

# Skill: Topic Brief

Тематическая сводка по запросу: «реакция международного сообщества на
событие X», «обзор санкционной политики за неделю», «события вокруг ...».

Конвейер шире обычного дайджеста — multi-perspective субагенты собирают
заявления по странам/блокам.

## Шаги

1. Парсер темы (`topic_brief_command_parser.py`) → `topic`, `time_window`,
   `focus`, `depth`, `recipients`.
2. Engine (`digest/engine/pipeline.py`) с профилем `topic_brief.yaml`:
   * `time_window: 48h`
   * `topic_filter: from_args`
   * `source_classes: [C1, C2, C3]`
   * `min_perspectives: 5`
3. Collect с фильтром по теме (быстрая модель LMStudio: «relates to topic? yes/no»).
4. Multi-perspective: leaf-субагенты для регионов (US/EU/CN/RU/Global South/ME).
5. Editorial gate (упрощённый — без обязательного C1).
6. Доставка в Telegram + email.

## Прогресс в чат

«1/6 источники собраны (X/Y) | 2/6 кластеризация | 3/6 оценка | 4/6 сборка |
5/6 редактура | 6/6 готово, отправляю»

## Целевое время отклика

* `depth: light` — < 3 минут
* `depth: normal` — < 10 минут
* `depth: deep` — < 25 минут

## Reuse Honcho-памяти

Если по той же теме был запрос за последние 6 часов — берём предыдущие
observations из Honcho как seed-кластеры. Это экономит время на повторном
анализе одного и того же события.
