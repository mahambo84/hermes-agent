---
name: military-digest
description: Полный конвейер военно-политической сводки 06:30 и 18:30 с разделением ролей агентов.
version: 1.0.0
author: Local Workflow
license: MIT
metadata:
  hermes:
    tags: [workflow, digest, military, geopolitics, russian]
    category: workflows
---

# Military Digest Workflow

Use this skill to run the end-to-end military-political digest pipeline.

## Mandatory Sequence

Execute stages in fixed order without skipping:

1. SourceCollectors
2. Normalizer
3. TranslatorRu
4. Embedder
5. EventClusterer
6. NoveltyChecker
7. SignificanceRanker
8. ScenarioAgent
9. AuthorAgent
10. TerminologyEditor
11. StyleEditor
12. ChiefEditor
13. PublisherTelegramEmail
14. FeedbackCollector

## Mandatory Rules

- Language: Russian only.
- Daily releases: 06:30 and 18:30.
- Weekly release: Monday 06:30.
- Max report length: 10000 characters.
- Keep one connected analytical brief, not a plain list.
- Do not republish duplicates without novelty.
- Novelty/freshness window must follow `run_context.source_window_hours`.
- Scenario publication threshold: probability >= 50%.
- Significance range: 1..10, baseline threshold >= 6 (lower allowed only if space remains and event adds value).
- Every key conclusion must include explicit relevance for Russian interests.
- Apply `/home/maksim/.hermes/digest_style_rules.yaml` as a hard editorial policy.
- Do not block publication on source class tier (C1–C5) or on global fetch coverage percentage; all catalog sources are treated as equally valid inputs for each cycle.
- Mandatory topical coverage (if present in collected data): Ukraine conflict; US-Israel-Iran-Middle East; other crisis areas (including Cuba and Venezuela when relevant); elections/summits/major political meetings.
- Source transparency is mandatory: never claim "all sources verified" if any source snapshot is partial/failed.
- Diagnostic mode policy: for audit/recalibration runs use VPN off to keep defect reproduction stable.
- Production mode policy: for scheduled publication runs use VPN on to maximize source availability.
- Mode transfer check is mandatory: validate that key quality metrics stay within tolerance between VPN-off and VPN-on runs.
- If sources are blocked, switch to autonomous fallback through alternative primary sources without requiring manual intervention.
- Website acquisition policy: for anti-bot/WAF/JS-heavy pages prioritize browser tools (`browser_navigate`, `browser_snapshot`, `browser_extract`) before plain fetch.
- If source data is insufficient, provide constrained output with explicit data gaps; use `[SILENT]` only when there is truly no novelty.
- For scheduled cron runs, do not return `[SILENT]` on collector timeout; return degraded fallback digest with explicit limitation notes.
- Scenario format is mandatory: `trigger_conditions`, `probability_percent`, `horizon`, `indicators_to_watch`, `impact_for_rf`.
- Main digest must be tactical and factual; avoid motivational or advisory language.
- Do not output service/meta phrases about internal stages/agents (for example "AuthorAgent already formed summary").
- Do not include recommendations/countermeasures in the main digest body unless user explicitly requested them.
- Do not print numbered section headers (`1.`, `2.` and similar) in user-facing digest body.
- Use connective transitions between blocks (`в частности`, `при этом`, `одновременно`, `таким образом`).
- Event ordering: key conflict events -> Europe/NATO/US -> other regions -> Russia-internal events affecting international context.
- Direct quotes must be italicized.
- Foreign persons format: `И.Фамилия`, foreign titles in lowercase.
- Russian officials format: full title and initials.
- Treat NewsNow and dahab.pro as aggregator signals; promote only after primary-source confirmation.

## Provider and Model Policy

- Primary provider: LMStudio (`http://192.168.2.107:1234/v1`)
- Fallback chain: OpenRouter -> GigaChat
- If local provider is unavailable for >20 minutes or error burst detected, switch down the chain.
- Keep probing local provider in background and return to it when healthy.
- Stage-aware routing:
  - Per-news массовые этапы (`SourceCollectors`, `Normalizer`, базовая классификация): local model first.
  - Quality-critical этапы (`StyleEditor`, `ChiefEditor`, weekly scenarios, main thesis): local model first, then OpenRouter as preferred fallback.

## Subject Taxonomy and Stance Mapping

- Mandatory subject groups:
  - Opponents: collective West, US, NATO, EU, Europe states.
  - Partners: CSTO, BRICS, SCO, Belarus, DPRK, China, India, Global South.
  - Neutral: UN, World Majority countries.
- Every event thesis must follow:
  `thesis -> subject -> stance_type -> actor -> citation -> source`.
- Standard stance labels:
  - Opponents: accusation, condemnation, criticism, concern.
  - Partners: support, approval, hope.
- Thesis without subject mapping and attribution must not reach final digest.

## Style Profiles

- Official statement profile:
  - high formality;
  - standardized diplomatic expressions;
  - full titles and institutions;
  - sentence length target: 15-25 words.
- Media-analytic profile:
  - fact -> context -> implications;
  - neutral lexicon with attribution markers;
  - sentence length target: 20-35 words.
- In one paragraph, avoid mixing profiles without explicit transition.

## Source Availability and Degradation

- Core source stack:
  - RSS feeds (may be partial),
  - direct web sources via browser tools,
  - monitored Telegram channels.
- Known limitations must be surfaced:
  - NewsNow unavailable (e.g. missing `beautifulsoup4` in the `hermes-agent` venv — install per `hermes-agent/pyproject.toml`),
  - Reuters/BBC access limitations (HTTP 401/404),
  - region coverage via alternative channels with reduced confidence.
- When source status is partial/error:
  - continue release in degraded mode,
  - mark uncertain events as `requires_verification`,
  - include explicit note about potential incompleteness.

## Output Contract

Return format:

- Header: `ВОЕННО-ПОЛИТИЧЕСКАЯ СВОДКА`
- Publication date line
- Main digest body without numbered section headers
- `[EDITORIAL_NOTES]` block at the end (if needed)

Weekly-only additions:
- Global trends
- Scenarios (>=50%)
- Significance for Russian interests

## Pipeline artifacts (оркестратор)

Когда email-пайплайн запускается через [`run_digest_pipeline.py`](digest/scripts/run_digest_pipeline.py) **без** `--no-multi-agent-pipeline` (режим по умолчанию), либо через [`run_digest_pipeline.sh`](digest/scripts/run_digest_pipeline.sh) при `DIGEST_ENABLE_MULTI_AGENT` не равном `0`, после `collect_sources` выполняется [`digest_pipeline_orchestrator.py`](digest/scripts/digest_pipeline_orchestrator.py):

- Артефакты: `digest/runtime/pipeline/<run_id>/` — см. [`digest/runtime/pipeline/README.md`](digest/runtime/pipeline/README.md) (`manifest.json`, `queue.jsonl`, `items/<event_id>/stage_*.json`, `critique_history.jsonl`, `final_assessment.json`).
- Режим `backend=stub` (по умолчанию): детерминированные стадии без LLM; поля профилей (`infocollector`, `infoanalyst`, `infovalidator`) фиксируются в JSON как подсказка для аудита и будущего LLM-backend.
- Итог оркестратора перезаписывает `news_assessments_latest.json` (с сохранением `source_availability_report` при наличии), затем обычный шаг `assemble_digest` строит черновик.

## Subagent Execution Policy

Use this policy inside SourceCollectors/Normalizer stages when data is partial, conflicting, or lacks required geopolitical coverage.

### Vector Subagent (Embedding)

- Enable `VectorSubagentEmbedder` when `HERMES_DIGEST_ENABLE_EMBEDDING` is not `0` (cron wrappers default it to `1`; set `HERMES_DIGEST_ENABLE_EMBEDDING=0` to disable).
- Embedding model: `text-embedding-mxbai-embed-large-v1` via local LMStudio endpoint.
- Storage backend: DuckDB + Parquet snapshots in runtime.
- If embeddings are unavailable, fallback to semantic-key clustering without blocking release.

### Activation Conditions

Run subagents when at least one condition is true:
1) `source_snapshots.rss.status != "ok"` or `source_snapshots.newsnow.status != "ok"`.
2) Mandatory topics are missing after initial collection:
   - Ukraine crisis
   - US-Israel-Iran / Middle East
   - Other crisis zones (including Cuba, Venezuela when relevant)
   - Elections/summits/key political meetings
3) There are unresolved conflicts between sources or weak cross-verification.

### Parallel Subagent Batch (Primary Pattern)

Launch exactly 3 leaf subagents in parallel:

- **infocollector**
  Goal: collect missing facts/events by required regions and topics.
  Toolsets: `["web","browser"]`
  Rules: prefer browser tools on WAF/anti-bot/JS-heavy pages.

- **infoanalyst**
  Goal: assess significance (1..10), novelty (48h), and global trends.
  Toolsets: `["file","web"]`
  Rules: scenarios only if probability >= 50%.

- **infovalidator**
  Goal: verify facts, detect duplicates/conflicts, mark data gaps.
  Toolsets: `["file","web"]`
  Rules: never overstate confidence when sources are partial.

### Delegate Task Template

```python
delegate_task(
  tasks=[
    {
      "goal": "Собрать недостающие факты по обязательным направлениям: Украина; США-Израиль-Иран; Куба/Венесуэла; выборы/саммиты.",
      "context": "Используй Script Output как baseline. Для антибота и JS-heavy сайтов применяй browser tools. Фиксируй недоступные источники и причины.",
      "toolsets": ["web", "browser"],
      "role": "leaf"
    },
    {
      "goal": "Оценить значимость событий, развитие за 48 часов и выделить глобальные тренды.",
      "context": "Не добавляй неподтвержденные факты. Сценарии оставляй только при вероятности >=50%.",
      "toolsets": ["file", "web"],
      "role": "leaf"
    },
    {
      "goal": "Провести валидацию: дубли, конфликтующие факты, пробелы покрытия, уровень уверенности.",
      "context": "При partial/error источников явно отражай ограничения и риски неполноты.",
      "toolsets": ["file", "web"],
      "role": "leaf"
    }
  ]
)
```

### Merge and Finalization Rules

After subagents return:
1) Merge outputs into a single evidence table: event -> sources -> confidence -> novelty.
2) Drop duplicates without meaningful updates.
3) If evidence is insufficient for a required topic, explicitly write: "недостаточно проверенных данных".
4) Keep final structure strict for report mode from `run_context.report_type` and append `[EDITORIAL_NOTES]` block separately from the main body.

### Browser-First Rule

For website collection:
- If anti-bot/WAF/JS dynamic content is suspected, use browser tools first:
  `browser_navigate` -> `browser_snapshot` -> `browser_extract`.
- Use plain fetch/extract only for simple static pages.
- Do not brute-force captchas or prohibited bypass flows.

### Chromium Fallback Execution Contract

- Runtime command source:
  - `HERMES_BROWSER_FALLBACK_CMD` env var (primary),
  - fallback default: `python3 /home/maksim/.hermes/scripts/hermes_browser_fallback.py`.
- Invocation format (strict):
  - pass only one URL argument;
  - URL must include scheme (`https://...`);
  - timeout budget per site: up to 20 seconds.
- Activation triggers:
  - HTTP 403/429,
  - challenge/WAF markers,
  - empty/partially rendered JS-heavy page from plain fetch.
- Success criteria:
  - return code `0`,
  - JSON payload with `ok=true`,
  - non-empty `title` or valid HTTP `status_code`.
- Mandatory logging in runtime artifacts:
  - attempted URL list,
  - return code / stderr preview,
  - elapsed milliseconds,
  - fallback status (`not_needed`/`partial`/`error`).
- Safety constraints:
  - no captcha brute force,
  - no auth/session theft techniques,
  - no repeated retries above queue retry limits.

### Availability and Fallback Rule

- If sources are blocked/unreachable, record:
  - resource name/url
  - observed reason (timeout, 401, SSL, WAF, etc.)
- Use autonomous fallback through alternative primary sources and mark unresolved items with lower confidence.

### Prohibited Claims

Never output statements like:
- "Все источники проверены"
- "Полное покрытие подтверждено"
when any source snapshot is `partial` or `error`.

## Validation Contract

Before finalizing:

- Confirm char_count <= 10000.
- Confirm no critical terminology violations.
- Confirm at least one explicit global trend for weekly report mode.
- Confirm no duplicated event without novelty.
- Confirm delivery targets (Telegram + HTML email).
- Confirm required crisis/political topics are either covered or explicitly marked as "not enough verified data".
- Confirm blocked-resource status is recorded with reason and autonomous fallback note.
- Confirm every scenario follows the standard template (`trigger_conditions`, `probability_percent`, `horizon`, `indicators_to_watch`, `impact_for_rf`).
- Enforce hard rule: do not publish scenarios with probability below 50%.
- Confirm main text is bulletin-style: concise, factual, and free of service/meta wording.
- Confirm digest includes explicit uncertainty markers when source coverage is partial/error.

## Manual Trigger Policy

**Manual/unscheduled runs are supported and encouraged when user requests immediate digest.**

### Он-деманд и паритет с Hermes-cron (канон операций)

- **Канон «как cron-сбор + оркестратор + assemble»** (тот же порядок стадий, что в обёртке [`scripts/digest_collect_sources.py`](/home/maksim/.hermes/scripts/digest_collect_sources.py)):
  ```bash
  python3 /home/maksim/.hermes/scripts/digest_collect_sources.py
  ```
  Переменные: `HERMES_DIGEST_MODE` (`daily` по умолчанию), `DIGEST_PIPELINE_BACKEND` и `HERMES_DIGEST_ENABLE_EMBEDDING` в обёртке по умолчанию **`hermes_delegate`** и **`1`**. После `assemble_digest` тройная редакция **включена по умолчанию** (`DIGEST_EDITORIAL_CHAIN_MULTI_LLM` по умолчанию `1` в обёртке; выключить: `0`/`false`/`no`/`off`) — [`digest/scripts/editorial_chain.py`](/home/maksim/.hermes/digest/scripts/editorial_chain.py); в stdout блок **`## EDITORIAL_CHAIN_MULTI_LLM`**, артефакт: `digest/runtime/editorial_chain_latest.json`.

- **Email-only конвейер** (системный cron / ручной прогон MIME + outbox):
  ```bash
  /home/maksim/.hermes/digest/scripts/run_digest_pipeline.sh daily
  # или напрямую:
  python3 /home/maksim/.hermes/digest/scripts/run_digest_pipeline.py --mode daily
  ```
  Оркестратор включён **по умолчанию**; чтобы повторить старое поведение без шага evidence→assessments, добавьте **`--no-multi-agent-pipeline`** или в sh выставьте **`DIGEST_ENABLE_MULTI_AGENT=0`**.

- **Изолированные Hermes-профили** для leaf-делегирования (enrich / analyze / validate / critique): **`DIGEST_DELEGATE_PROFILE_HOMES=1`** — subprocess с `HERMES_HOME` = `profiles/infocollector`, `infoanalyst`, `infovalidator`; таймаут: **`DIGEST_PROFILE_DELEGATE_TIMEOUT_SEC`** (сек). При сбое — автоматический откат на in-process `delegate_task`.

- **Опционально Telegram после ручного прогона** (не заменяет `deliver` в Hermes-cron): [`digest/scripts/digest_telegram_send.py`](/home/maksim/.hermes/digest/scripts/digest_telegram_send.py) + env `DIGEST_TELEGRAM_BOT_TOKEN`, `DIGEST_TELEGRAM_CHAT_ID`.

- **NewsNow**: скрипт [`skills/news/newsnow_reader/scripts/read.py`](/home/maksim/.hermes/skills/news/newsnow_reader/scripts/read.py); зависимость **`beautifulsoup4`** должна быть установлена в venv агента.

### Telegram `/digest` alias and user-instruction contract

In Hermes Telegram/gateway, `config.yaml` maps **`/digest`** and **`/digest-now`** to this skill via `quick_commands` (alias → `/military-digest`). Arguments after the command become the *user instruction* block below.

When the user instruction implies a **time window** or **weekly** mode, you MUST apply env vars in the **same shell** before running the canonical cron script:

1. If the instruction is a **positive integer** (e.g. `72` from `/digest 72`), run `export HERMES_DIGEST_WINDOW_HOURS=<that_integer>` (daily window for evidence).
2. If the instruction contains **`weekly`** (case-insensitive, e.g. `/digest weekly`), run `export HERMES_DIGEST_MODE=weekly`.
3. Then run exactly: `python3 /home/maksim/.hermes/scripts/digest_collect_sources.py` (same shell so exports apply). Use the agent terminal tool from `HERMES_HOME` (default `~/.hermes`) working directory unless the user specifies otherwise.
4. Base the digest on script stdout JSON plus existing runtime artifacts under `digest/runtime/` as needed. Do not invent facts beyond collected evidence.

**User preference**: When user requests manual digest, run immediately without waiting for scheduled time (06:30/18:30).

**Progress tracking**: User expects real-time progress updates during pipeline execution. Acknowledge launch and provide estimated completion window (typically 5-10 minutes for full cycle).
