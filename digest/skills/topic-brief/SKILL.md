---
id: topic-brief
name: Topic Brief
version: 2.0
inputs:
  - topic: string (required)
  - time_window: 24h | 48h | 72h | 7d (default 72h)
  - geographic_focus: global | africa | middle_east | eastern_europe (default global)
  - depth: light | normal | full (default full)
  - recipients: telegram chat_id + email list
outputs:
  - runtime/topic_brief/<slug>/<run_id>/{manifest.json, filtered_evidence.json, perspectives.json, reaction.md, reaction_meta.json}
  - runtime/topic_brief/<slug>_latest.json
  - Telegram + email доставка (опционально)
required_tools:
  - web (web_render, mtproto_fetch)
  - messaging (send_message)
required_services:
  - services/web_render :8090
  - LMStudio :1234
  - Honcho :8000 (опционально, reuse по теме)
---

# Skill: Topic Brief (v2)

Тематическая сводка и **международная реакция на событие** по запросу пользователя.
Полный режим (`depth: full`) использует **весь каталог** [`sources.yaml`](/home/maksim/.hermes/digest/sources.yaml)
(~268 источников: RSS, websites, Telegram, X) и правила военно-политического дайджеста.

## When to Use

- Пользователь просит **реакцию международного сообщества** на событие X
- `/topic_brief <событие>` или `/topic_brief_full <событие>`
- Перед написанием аналитической реакции — **обязательный** сбор фактов через этот skill

## Depth Modes

| depth | Поведение | Время (ориентир) |
|-------|-----------|------------------|
| `full` | Полный collect → topic filter → orchestrator → perspectives → reaction | 30–90 мин |
| `normal` | Урезанный DigestPipeline (legacy) | 10–25 мин |
| `light` | DigestPipeline, минимальные стадии | &lt;10 мин |

**По умолчанию для «реакции на событие» — `full`.**

## Mandatory Sequence (depth=full)

1. **SourceCollect** — `collect_sources.py` с профилем `topic_brief_full` ([`digest_collect_env.py`](/home/maksim/.hermes/digest/scripts/digest_collect_env.py))
2. **TopicFilter** — `topic_event_filter.py` по запросу пользователя
3. **MultiAgent** — `digest_pipeline_orchestrator.py` (`--backend hermes_delegate`)
4. **Perspectives** — `perspective_subagent.py` (official / opposition / international / analytical / regional)
5. **Assemble** — `assemble_topic_reaction.py` → заголовок **«Международная реакция на событие: …»**
6. **Editorial** — `editorial_gate.py` (не блокирует по C-tier; gaps в `[EDITORIAL_NOTES]`)

## Canonical Command

```bash
python3 /home/maksim/.hermes/digest/scripts/topic_brief_run.py \
  --depth full \
  --topic "атаки на объекты в Иране" \
  --time-window 72h
```

Или из строки чата:

```bash
python3 /home/maksim/.hermes/digest/scripts/topic_brief_run.py \
  --command "/topic_brief --window 72h событие X"
```

## Editorial Rules (обязательно)

Применять [`digest_style_rules.yaml`](/home/maksim/.hermes/digest_style_rules.yaml) и
[`skills/workflows/military-digest/SKILL.md`](/home/maksim/.hermes/skills/workflows/military-digest/SKILL.md):

- Русский язык, атрибуция `[N]`, RF-interest в заключении
- Без @username в теле, без выдуманных фактов
- `requires_verification` при partial sources
- Production: VPN **on** для максимального охвата источников

## X (social_browser)

- Все 39 аккаунтов X в каталоге — стадия **включена** в `full`
- Требуется `web_render :8090` и `digest/runtime/x_com_storage_state.json`
- При сбое X — degraded note, продолжать по RSS/TG/websites

## Progress Messages (чат)

«1/6 сбор каталога | 2/6 фильтр по теме | 3/6 оркестратор | 4/6 перспективы | 5/6 текст реакции | 6/6 готово»

## Smoke Test (ручной)

```bash
# Dry-run (без collect)
python3 /home/maksim/.hermes/digest/scripts/topic_brief_run.py \
  --depth full --topic "smoke test" --dry-run

# Полный прогон (долго)
python3 /home/maksim/.hermes/digest/scripts/topic_brief_run.py \
  --depth full --topic "YOUR_EVENT" --time-window 72h
```

Проверить: `digest/runtime/topic_brief/<slug>/<run_id>/reaction.md`, `manifest.json`.

## Honcho Reuse

Сессия `topic-brief-<slug>` — повторный запрос по той же теме за 6 ч может использовать seed из Honcho.
