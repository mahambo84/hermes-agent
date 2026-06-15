---
name: military-digest
description: Полный конвейер военно-политической сводки 05:30 и 17:30 с разделением ролей агентов.
version: 2.0.0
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
- Daily releases: 05:30 and 17:30.
- Weekly release: Monday 07:00.
- Max report length: 10000 characters.
- Keep one connected analytical brief, not a plain list; start a **new paragraph** when the regional or major thematic block changes (see `paragraph_and_region_policy` in `digest_style_rules.yaml`); do not merge facts from different regional blocks into one paragraph.
- Do not republish duplicates without novelty.
- Novelty/freshness window must follow `run_context.source_window_hours`.
- Scenario publication threshold: probability >= 50%.
- Significance range: 1..10, baseline threshold >= 6 (lower allowed only if space remains and event adds value).
- Every key conclusion must include explicit relevance for Russian interests.
- Apply `/home/maksim/.hermes/digest_style_rules.yaml` as a hard editorial policy.
- Apply consolidated editorial rules from `references/russian-editorial-rules.md` — names, terminology, numbers/dates, orthography, attribution, transitions, and proofreading methodology. This file is the single source of truth for ALL Russian-language editorial rules (digest + academic).
- Do not block publication on source class tier (C1–C5) or on global fetch coverage percentage; all catalog sources are treated as equally valid inputs for each cycle.
- Mandatory topical coverage (if present in collected data): Ukraine conflict; US-Israel-Iran-Middle East; other crisis areas (including Cuba and Venezuela when relevant); elections/summits/major political meetings.
- Source transparency is mandatory: never claim "all sources verified" if any source snapshot is partial/failed.
- Diagnostic mode policy: for audit/recalibration runs use VPN off to keep defect reproduction stable.
- Production mode policy: for scheduled publication runs use VPN on to maximize source availability.
- Mode transfer check is mandatory: validate that key quality metrics stay within tolerance between VPN-off and VPN-on runs.
- If sources are blocked, switch to autonomous fallback through alternative primary sources without requiring manual intervention.
- **Website acquisition policy**: for anti-bot/WAF/JS-heavy pages prioritize browser tools (`browser_navigate`, `browser_snapshot`, `browser_extract`) before plain fetch.
- If source data is insufficient, provide constrained output with explicit data gaps; use `[SILENT]` only when there is truly no novelty.
- For scheduled cron runs, do not return `[SILENT]` on collector timeout; return degraded fallback digest with explicit limitation notes.
- Scenario format is mandatory: `trigger_conditions`, `probability_percent`, `horizon`, `indicators_to_watch`, `impact_for_rf`.
- Main digest must be tactical and factual; avoid motivational or advisory language.
- Do not output service/meta phrases about internal stages/agents (for example "AuthorAgent already formed summary").
- Do not include recommendations/countermeasures in the main digest body unless user explicitly requested them.
- Do not print numbered section headers (`1.`, `2.` and similar) in user-facing digest body.
- Use connective transitions between sentences and blocks; vary connectives (`в частности`, `при этом`, `в то же время`, `вместе с тем`, `одновременно`, `таким образом`) — do not repeat the same connector in adjacent sentences; prefer a full stop and a new sentence instead of long semicolon chains for independent facts.
- Event ordering: key conflict events -> Europe/NATO/US -> other regions -> Russia-internal events affecting international context. Within the US/NATO slice, keep **one coherent block** (e.g. administration statements and force posture moves such as naval deployments), not scattered by feed origin.
- Publication date line: **Europe/Moscow only** — calendar date and time in `ЧЧ.ММ (мск)` per `digest_style_rules.yaml` (`header_and_time_policy`, `numeric_and_time_rules`); **no UTC duplicate** in that header line.
- Direct quotes must be italicized.
- Foreign persons format: `И.Фамилия`, foreign titles in lowercase; **exceptions** in `digest_style_rules.yaml` `naming_policy`: PRC leader full name (e.g. Си Цзиньпин), not initial+surname; every mention of Zelensky as **глава киевского режима В.Зеленский**; first mention of a foreign head of state: **office + `И.Фамилия`** (e.g. президент Азербайджана И.Алиев).
- Russian officials format: full title and initials.
- Body attribution: **do not** print Telegram `@username` or phrasing like "в канале @…"; use neutral wording ("по данным мониторинга", "по сообщениям в соцсетях") or a **recognized media/agency name** from metadata when applicable. Do **not** put `[N]` indexes in the digest body; URLs go in a separate `ИСТОЧНИКИ:` delivery message (outside the 10000-char body limit).
- Fact specificity: avoid bare "новый документ" — give act type, parties, and one–two material points when sources allow; for demands on allies (budgets, defence funding), state object, instrument, and scale per sources; for migration figures, state origin geography per sources and mark causal interpretation as hypothesis unless sourced.
- Soft news (concerts, prizes): include only with **one explicit line** of political/institutional relevance for this digest; otherwise omit.
- Closing RF-interest paragraph: summarize **3–5 concrete threads of this issue** (regions, actors, risks, instruments), then one link to Russian national interests — **not** a generic turbulence-only boilerplate.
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
- Publication date line: Moscow time only (`ЧЧ.ММ (мск)`), no UTC in the header line
- Main digest body without numbered section headers; **paragraph breaks** on regional/thematic block change per `digest_style_rules.yaml`
- `[EDITORIAL_NOTES]` block at the end (if needed)

Weekly-only additions:
- Global trends
- Scenarios (>=50%)
- Significance for Russian interests

## Rules-first prose (region blocks v7)

**Граница LLM:** нейросеть на этапах ingest/assess (thesis, significance, subject/stance). Текст региональных блоков, запевки, заключения РФ и публикация в Telegram — **без block-level LLM** по умолчанию.

| Слой | Механизм | Env / артефакт |
|------|----------|----------------|
| Оценки | `digest_pipeline_orchestrator` + delegate | `news_assessments_latest.json` (`topic_class`, `geo_tags`, `primary_region` после pre-route) |
| Правила | [`digest_style_rules.yaml`](digest_style_rules.yaml) + [`digest_rules_registry.py`](digest/scripts/digest_rules_registry.py) | `composition_rules_version: v11`, `digest_assessment_rules`, `digest_rules_diagnostics`, quality-RAG, `lint_style_rules` |
| Сборка prose | [`digest_blocks_assembly.py`](digest/scripts/digest_blocks_assembly.py) deterministic / [`rebuild_blocks_from_assessments.py`](digest/scripts/rebuild_blocks_from_assessments.py) | `DIGEST_BLOCKS_ASSEMBLY_MODE=deterministic` (default) |
| Полировка | [`digest_content_quality.py`](digest/scripts/digest_content_quality.py) | regex + registry hooks |
| RAG-контроль | [`digest_quality_index.py`](digest/scripts/digest_quality_index.py) + `digest/quality_corpus/` | `DIGEST_QUALITY_RAG_VALIDATE=1` — validate, не переписывание |
| Gate | [`digest_publish_gate.py`](digest/scripts/digest_publish_gate.py) | `DIGEST_PUBLISH_GATE=1` перед Bot API |
| Тесты | `digest/tests/test_digest_quality_contract.py`, `test_digest_region_routing.py` | fixture-driven corpus |

- **Не включать** `DIGEST_BLOCKS_EDITORIAL=1` в cron без A/B — дублирует правила и ломает идемпотентность.
- Промпты [`digest/prompts/blocks/*.txt`](digest/prompts/blocks/) — legacy LLM assembly; для prose не использовать в проде.
- LLM assembly только для экспериментов: `DIGEST_BLOCKS_ASSEMBLY_MODE=llm`.

## Pipeline artifacts (оркестратор)

Когда email-pайплайн запускается через [`run_digest_pipeline.py`](digest/scripts/run_digest_pipeline.py) **без** `--no-multi-agent-pipeline` (режим по умолчанию), либо через [`run_digest_pipeline.sh`](digest/scripts/run_digest_pipeline.sh) при `DIGEST_ENABLE_MULTI_AGENT` не равном `0`, после `collect_sources` выполняется [`digest_pipeline_orchestrator.py`](digest/scripts/digest_pipeline_orchestrator.py):

- Артефакты: `digest/runtime/pipeline/<run_id>/` — см. [`digest/runtime/pipeline/README.md`](digest/runtime/pipeline/README.md) (`manifest.json`, `queue.jsonl`, `items/<event_id>/stage_*.json`, `critique_history.jsonl`, `final_assessment.json`).
- Режим `backend=stub` (по умолчанию): детерминированные стадии без LLM; поля профилей (`infocollector`, `infoanalyst`, `infovalidator`) фиксируются в JSON как подсказка для аудита и будущего LLM-backend.
- Итог оркестратора перезаписывает `news_assessments_latest.json` (с сохранением `source_availability_report` при наличии), затем обычный шаг `assemble_digest` строит черновик.

**Pipeline Items Recovery**: При таймауте или частичном сбое события сохраняются в `items/<event_id>/event_out.json`. Используйте как источник данных для degraded-mode публикации.

**Timeout Recovery**: См. [`references/timeout-recovery.md`](references/timeout-recovery.md) — паттерны работы с таймаутами и частичными данными.

**For diagnostics**: Use skill `military-digest-troubleshooting` for step-by-step instructions on collection errors, deduplication, and delivery issues.

## Manual Trigger Policy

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

## Source Collection Techniques

### Browser-First Rule for Anti-Bot Sources

For website collection with anti-bot/WAF/JS dynamic content:
- **Always use browser tools first**: `browser_navigate` -> `browser_snapshot` -> `browser_extract`
- Use plain fetch/extract only for simple static pages
- Do not brute-force captchas or prohibited bypass flows

**NewsNow JavaScript Extraction (2026-06-11):** When BeautifulSoup returns only geo-filters, extract real topics via browser console:
```bash
browser_navigate https://www.newsnow.co.uk/
browser_console "Array.from(document.querySelectorAll('a[href^=\"/h/\"]')).map(a => ({text: a.textContent.trim(), href: a.href}))"
```

**TASS Error Code 2 (2026-06-11):** Browser fallback returning code 2 indicates WAF blocking, expired session, or anti-bot. Actions: check direct browser access with `browser_navigate https://tass.ru/`, use `browser_snapshot` if page loads, consider RSS/Telegram alternatives for critical sources.

### Manual Extraction Fallback Pattern (2026-06-11)

When automated scripts fail or return empty data:
1. **Navigate** — open source via browser tools
2. **Extract navigation** — get navigation links/topics via browser console  
3. **Construct dictionary** — manually build keyword dictionary from actual topics
4. **Save** — store in `digest/dynamic_keywords.json` with proper structure

**Key Principle:** Dictionary freshness > automated script execution. Manual updates preserve operational continuity when automation fails.

**Critical sources requiring browser-first approach:**
- **NewsNow** (https://www.newsnow.co.uk/) — JavaScript-heavy, anti-bot protections
- **TASS** (https://tass.ru/) — WAF blocks direct HTTP fetch; use `hermes_browser_fallback.py`

**TASS URL coverage matrix (browser fallback required for all):**
| URL | Status | Notes |
|-----|--------|-------|
| https://tass.ru/ | ✅ OK | Frontpage, 6-8s fetch time |
| https://tass.ru/mezhdunarodnaya-panorama | ✅ OK | International news |
| https://tass.ru/politika | ✅ OK | Politics section |

**See also:** [`references/dynamic-keywords-failure.md`](references/dynamic-keywords-failure.md) for detailed reproduction and recovery steps.

### Evidence Table > Corrupted Assessments Recovery Pattern

When `news_assessments_latest.json` contains raw RSS/Telegram markup in `thesis` field:
1. **Primary source of truth**: `evidence_table_latest.json` — contains clean event titles from collection stage
2. **Fallback strategy**: Extract event data directly from evidence table, bypass LLM-processed assessments
3. **Manual extraction pattern**:
   ```python
   with open('/home/maksim/.hermes/digest/runtime/evidence_table_latest.json') as f:
       evidence = json.load(f)
   
   for event in evidence.get('events', []):
       title = event.get('title', '')
       clean_title = re.sub(r'\[SILENT\]|Skip links|View @|data-telegram-post', '', title)
   ```

**Key Principle**: Evidence table > LLM assessments. When assessments are corrupted, bypass them entirely.

### Timeout Recovery Pattern

When collection script times out (exit code 124):
1. **Do NOT block publication** — use existing runtime artifacts even if collection incomplete
2. **Fallback to artifacts**: Check `digest/runtime/evidence_table_latest.json`, `news_assessments_latest.json`, `source_availability_report`
3. **Form degraded digest**: Use available evidence (even 30-50% coverage), include `[EDITORIAL_NOTES]` with explicit limitation notes
4. **Do NOT claim** "all sources verified" or "complete coverage"

**Key Principle**: Timeout ≠ No Data. Runtime artifacts survive process termination and can be used for degraded-mode publication.

### Delivery Configuration Distinction (CRITICAL)

The military digest system has **two separate configuration files** that serve different purposes:

| File | Purpose | Key Fields | Location |
|------|---------|------------|----------|
| `sources.yaml` | **Source collection** — where news comes FROM | `source_catalog`, `metadata.total_sources` | `/home/maksim/.hermes/digest/sources.yaml` |
| `jobs.json` | **Delivery targets** — where digest goes TO | `deliver` field per job (telegram,email:...) | `/home/maksim/.hermes/cron/jobs.json` |

**Common Mistake**: Adding a Telegram channel to `sources.yaml` when you want it as a delivery target. These are **opposite directions**:
- **Sources** = where information is collected FROM
- **Delivery targets** = where digest is sent TO

### Dynamic Keywords Update Workflow

**Правильный путь скрипта:** `/home/maksim/.hermes/scripts/digest_update_keywords.py` (в директории `scripts/`, не в `digest/scripts/`).

**Ошибка блокировки пути:**
```
Blocked: script path resolves outside the scripts directory (/home/maksim/.hermes/scripts): '/home/maksim/.hermes/digest/scripts/dynamic_keywords_job.py'
```

**Решение:** Используйте скрипт из корневой директории `scripts/`:
```bash
cd /home/maksim/.hermes && python3 scripts/digest_update_keywords.py
```

**Manual Extraction Fallback (2026-06-11):** When automated scripts fail or return empty data:
1. Navigate to source via browser tools
2. Extract navigation links/topics via browser console
3. Manually construct keyword dictionary from actual topics
4. Save to `digest/dynamic_keywords.json` with proper structure

**Key Principle:** Dictionary freshness > automated script execution. Manual updates preserve operational continuity when automation fails.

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
- **For degraded mode**: Confirm `[EDITORIAL_NOTES]` block includes explicit limitation notes about source availability and partial coverage.
- **For scheduled cron runs**: Put primary content directly in response (system handles delivery).

## Delivery Configuration and Target Management

### Two Distinct Configurations (CRITICAL)

The military digest system has **two separate configuration files** that serve different purposes:

| File | Purpose | Key Fields | Location |
|------|---------|------------|----------|
| `sources.yaml` | **Source collection** — where news comes from | `source_catalog`, `metadata.total_sources` | `/home/maksim/.hermes/digest/sources.yaml` |
| `jobs.json` | **Delivery targets** — where digest goes | `deliver` field per job (telegram,email:...) | `/home/maksim/.hermes/cron/jobs.json` |

**Common Mistake**: Adding a Telegram channel to `sources.yaml` when you want it as a delivery target. These are **opposite directions**:
- **Sources** = where information is collected FROM
- **Delivery targets** = where digest is sent TO

### Adding New Delivery Targets (Telegram Channels)

To add a new Telegram channel as a recipient of the digest:

1. **Edit `/home/maksim/.hermes/cron/jobs.json`**:
   ```python
   # Find job with "Military Digest" in name
   # Update 'deliver' field to include new channel
   ```

2. **Format for Telegram channels**:
   - Use `telegram:t.me/username` format (with leading `t.me/`)
   - Multiple targets separated by commas: `telegram,telegram:t.me/channel1,telegram:t.me/channel2,email:user@example.com`
   - Bot must be admin in target channel

3. **Example update**:
   ```json
   {
      "deliver": "telegram,telegram:-1002470465572,email:hramof@mail.ru"
   }
   ```

4. **Apply to all relevant jobs**:
   - `Military Digest 05:30` (daily morning)
   - `Military Digest 17:30` (daily evening)  
   - `Military Digest Weekly 7:00` (weekly Monday)
   - `Military Digest OnDemand` (manual requests)

### Delivery Target Verification

After adding new targets, verify configuration:

```bash
# Check jobs.json for updated deliver field
cat /home/maksim/.hermes/cron/jobs.json | python3 -c "
import json,sys; d=json.load(sys.stdin); 
for j in d['jobs']:
    if 'Military Digest' in j.get('name','') and 'Dynamic Keywords' not in j.get('name',''):
        print(f'{j[\"name\"]}: {j[\"deliver\"]}')"

# Test delivery with dry-run (if available)
python3 /home/maksim/.hermes/scripts/digest_telegram_send.py --dry-run --file digest/runtime/digest_draft_latest.json
```

### Source vs Target Distinction

| Aspect | Sources (sources.yaml) | Targets (jobs.json deliver) |
|--------|----------------------|---------------------------|
| Direction | INBOUND (collect FROM) | OUTBOUND (send TO) |
| Content type | News feeds, channels, RSS | Telegram usernames, email addresses |
| Example format | `@channelname`, `https://rss.url` | `telegram:@username`, `email:user@example.com` |
| Use case | Where to get news | Where to send digest |

**Remember**: A channel can be BOTH a source AND a target (e.g., collect from @channel and also send digest TO @channel), but these are configured in **different files**.

### Production Patterns

- **Multiple targets**: Comma-separated list in `deliver` field
- **Mixed platforms**: `telegram,email:user@example.com` works
- **Bot permissions**: Bot must be admin to post to target channels
- **Format consistency**: Use `telegram:t.me/username` for public channels, `telegram:@username` for private

## Manual Trigger Policy

Digest artifacts are subject to a 14-day retention policy. After cleanup operations:

- `~/.hermes/cron/output/` — old cron outputs removed
- `~/.hermes/digest/runtime/digest_runs/` — old run logs trimmed/deleted
- `~/.hermes/digest/runtime/pipeline/` — intermediate data cleaned
- Cleanup report saved to `digest/runtime/cleanup_report.json`

**Cleanup execution**: Use skill `digest-retention-cleanup` for automated retention enforcement. Scheduled runs occur at 05:30 and 17:30 (Europe/Moscow) daily.

## Production Pitfalls and Debugging

### Evidence Table Degradation (Zero Events Despite Collection)

**Symptom**: `collect_sources` completes successfully but `evidence_table_latest.json` shows `events_total: 0`.

**Root Causes**:
1. **Semantic duplicate cache blocking** — Previous runs populate `event_cache.json` with semantic keys. If new items share the same semantic key (common for Telegram posts with short/non-formatted titles), they're filtered as duplicates even if genuinely new content.
2. **Relevance score filtering** — Items with `relevance_score < 1` are dropped before clustering. RSS feeds pass, but Telegram posts often fail due to non-standard title formatting.

**Diagnosis**:
```bash
# Check evidence table stats
cat /home/maksim/.hermes/digest/runtime/evidence_table_latest.json | python3 -c "import json,sys; d=json.load(sys.stdin); print(f\"events_total={d['events_total']}, duplicates={d['duplicates_detected']}, semantic_duplicates={d['semantic_duplicates_detected']}\")"

# Check event cache timestamps (last_seen_at should be recent)
grep '"last_seen_at"' /home/maksim/.hermes/digest/runtime/event_cache.json | tail -5

# Check raw collection output for Telegram fetch errors
tail -100 /tmp/digest_run.log | grep -i "mtproto\|telegram"
```

**Fixes**:
1. **Clear semantic cache before re-run** (for debugging only):
   ```bash
   rm /home/maksim/.hermes/digest/runtime/event_cache.json
   python3 /home/maksim/.hermes/digest/scripts/run_digest_pipeline.py --mode daily
   ```

2. **Permanent fix for Telegram relevance scoring**:
   The `relevance_score()` function in `collect_sources.py` must ensure Telegram items (links containing `t.me/`) get minimum score=1:
   ```python
   if "t.me/" in link:
       score = max(score, 1)  # Ensure at least score=1 for Telegram items
   ```

3. **Telegram fetch failures**: Errors like `search_public_chats` indicate MTProto client issues with private channels. For public channels, use direct RSS or browser tools instead.

**Prevention**:
- Never clear cache in production scheduled runs (breaks deduplication across days)
- Only clear for debugging degraded output
- Monitor `semantic_duplicates_detected` metric — spike indicates potential cache collision

### Telegram Stage Budget Exhausted / Partial Coverage

**Symptom**: Editorial notes mention `Telegram: N пропущены по бюджету` or `бюджет стадии исчерпан`; `telegram_stage_budget_exhausted` in script context.

**Diagnosis**:
```bash
cat /home/maksim/.hermes/digest/runtime/telegram_collect_report_latest.json | python3 -c "import json,sys; d=json.load(sys.stdin); print(d.get('summary'), d.get('budget_exhausted'), d.get('cutoff_reason'))"
python3 /home/maksim/.hermes/digest/scripts/source_probe.py --type telegram --telegram-batch --telegram-budget 600
```

**Defaults** (via [`digest_collect_env.py`](/home/maksim/.hermes/digest/scripts/digest_collect_env.py)): `HERMES_DIGEST_STAGE_BUDGET_TELEGRAM_SEC` = 300 (daily_full), 240 (ondemand), 360 (weekly). Channels are deduped by handle, sorted C1→C5, then fetched sequentially when MTProto is active.

**Report fields**: `ok`, `partial`, `error`, `skipped_budget`, `mtproto_fail`, `static_only` per channel in `per_channel[]`.

### Telegram Channel Fetch Issues

**Symptom**: `mtproto_fetch_failed` and `mtproto_resolve_failed` errors in logs.

**Common Causes**:
- Private channels requiring authentication (not supported by current collector)
- Channel username changes or deletion
- MTProto client session invalidation

**Workarounds**:
1. Use RSS feeds for public channel content where available
2. Add channel to `newsnow_reader` sources if NewsNow indexes it
3. For critical channels, implement periodic session refresh via `telegram_mtproto_client.py`

### MTProto Client Asyncio Errors (Session 2026-05-06)

**Symptom**: 
```
mtproto_fetch_failed handle=@channel err=An asyncio.Future, a coroutine or an awaitable is required
RuntimeWarning: coroutine 'TelegramMTProtoClient._fetch_posts' was never awaited
mtproto_resolve_failed q=ChannelName err='Client' object has no attribute 'search_public_chats'
```

**Root Cause**: 
- `telegram_mtproto_client.py` uses legacy async pattern with blocking calls
- Pyrogram client initialization fails when asyncio event loop is not properly managed
- All 13 monitored Telegram channels return empty results silently

**Diagnosis**:
```bash
# Check for asyncio errors in digest logs
tail -200 /tmp/digest_run.log | grep -E "mtproto_fetch_failed|asyncio|coroutine"

# Verify session file exists and is valid
test -f /home/maksim/.hermes/digest/runtime/tg_sessions/digest_user.session && echo "Session exists" || echo "No session found"

# Test Pyrogram client directly
python3 -c "from telegram_mtproto_client import TelegramMTProtoClient; c = TelegramMTProtoClient(); print('Client initialized')" 2>&1 | head -20
```

**Fixes**:
1. **Immediate workaround** — disable Telegram channels, rely on RSS:
   ```bash
   # Temporarily remove broken channels from config
   sed -i '/@rybar/d;/@vpoanalytics/d;/@trtnarusskom/d' /home/maksim/.hermes/digest/sources.yaml
   python3 /home/maksim/.hermes/scripts/digest_collect_sources.py
   ```

2. **Permanent fix** — update `telegram_mtproto_client.py` to use proper async/await:
   ```python
   # Old (broken):
   def _fetch_posts(self, channel):
       return []  # Never awaited
   
   # New (fixed):
   async def _fetch_posts(self, channel):
       async with self.client:
           result = await self.client.search_messages(channel)
           return result
   ```

3. **Session refresh** — if session corrupted:
   ```bash
   rm /home/maksim/.hermes/digest/runtime/tg_sessions/*.session
   python3 /home/maksim/.hermes/scripts/telegram_mtproto_client.py --refresh-session
   ```

**Prevention**:
- Monitor `mtproto_fetch_failed` count in logs — spike indicates session degradation
- Run periodic health check: `python3 /home/maksim/.hermes/scripts/digest_telegram_health_check.py`
- Consider migrating to browser-based Telegram fetch for critical channels (see Browser-First Rule)

**Impact Assessment**:
- When all Telegram sources fail, RSS feeds may still provide 30-50% coverage
- Degraded mode digest still publishes with explicit note: "Telegram источники недоступны"
- Do NOT block publication on partial source failure — continue with available data

### LLM Assessment Corruption (Session 2026-05-10)

**Symptom**: `news_assessments_latest.json` contains raw RSS/Telegram strings in `thesis` field instead of cleaned text:
```json
{
  "thesis": "\"Putin – war criminal\" banner displayed on Narva Castle... [raw RSS markup]",
  "significance_1_10": 6,
  ...
}
```

**Root Cause**: Multi-agent pipeline's LLM assessment stage fails to properly extract/clean text from sources. The `thesis` field contains raw RSS feed titles, Telegram widget scripts, or aggregator navigation strings instead of processed content.

**Diagnosis**:
```bash
# Check for raw markup in assessments
grep -E "Skip links|View @|data-telegram-post" /home/maksim/.hermes/digest/runtime/news_assessments_latest.json || echo "Clean assessments"

# Compare evidence table (clean) vs assessments (corrupted)
echo "=== Evidence (clean) ===" && cat /home/maksim/.hermes/digest/runtime/evidence_table_latest.json | python3 -c "import json,sys; d=json.load(sys.stdin); print(d['events'][0]['title'][:100])" 2>/dev/null || echo "No evidence"
echo "=== Assessments (check thesis) ===" && cat /home/maksim/.hermes/digest/runtime/news_assessments_latest.json | python3 -c "import json,sys; d=json.load(sys.stdin); print(d['news_assessments'][0]['thesis'][:100])" 2>/dev/null || echo "No assessments"
```

**Fallback Strategy**:
1. **Primary source of truth**: `evidence_table_latest.json` — contains clean event titles from collection stage
2. **When assessments corrupted**: Extract event data directly from evidence table, bypass LLM-processed assessments
3. **Manual extraction pattern**:
   ```python
   # Use evidence table instead of corrupted assessments
   with open('/home/maksim/.hermes/digest/runtime/evidence_table_latest.json') as f:
       evidence = json.load(f)
   
   for event in evidence.get('events', []):
       title = event.get('title', '')
       # Clean up title if needed (remove RSS/Telegram artifacts)
       clean_title = re.sub(r'\[SILENT\]|Skip links|View @|data-telegram-post', '', title)
   ```

**Prevention**:
- Monitor `news_assessments_latest.json` for raw markup patterns during pipeline execution
- If corruption detected, fall back to evidence table immediately — do not wait for pipeline completion
- Consider adding validation step in `assemble_digest.py` to detect and skip corrupted assessments

**Key Principle**: Evidence table > LLM assessments. When assessments are corrupted, bypass them entirely.

### Timeout and Partial Data Recovery (Session 2026-05-09)

**Symptom**: `digest_collect_sources_1730.py` or wrapper script times out with exit code 124 after ~600 seconds.

**Root Cause**: 
- Long-running collection stages (web fetch, Telegram channels, NewsNow) exceed timeout budget
- Script may fail partway through but still produce partial artifacts in `digest/runtime/`

**Recovery Pattern**:
1. **Do NOT block publication** — use existing runtime artifacts even if collection incomplete
2. **Canonical entry point**: Always run via `digest_collect_sources.py` (wrapper) with proper env vars:
   ```bash
   HERMES_DIGEST_MODE=daily DIGEST_PIPELINE_BACKEND=hermes_delegate HERMES_DIGEST_ENABLE_EMBEDDING=1 VPN_ON=true timeout 600 python3 /home/maksim/.hermes/scripts/digest_collect_sources.py
   ```
3. **Fallback to artifacts**: If script times out, check:
   - `digest/runtime/evidence_table_latest.json` — may have partial events
   - `digest/runtime/news_assessments_latest.json` — contains LLM-processed assessments
   - `digest/runtime/source_availability_report` — indicates which sources worked

4. **Form degraded digest**: 
   - Use available evidence from artifacts (even if 30-50% coverage)
   - Include explicit `[EDITORIAL_NOTES]` block noting limitations
   - Do NOT claim "all sources verified" or "complete coverage"

**Key Principle**: Timeout ≠ No Data. Runtime artifacts survive process termination and can be used for degraded-mode publication.

### Weekly Script Timeout Workaround (Session 2026-05-11)

**Symptom**: `digest_collect_sources_weekly.py` times out after 600 seconds with exit code 124.

**Root Cause**: Weekly collection runs more intensive queries across 168-hour window, exceeding timeout budget for some sources (NewsNow, web fetches).

**Workaround Pattern**:
```bash
# Instead of running weekly script directly:
# python3 /home/maksim/.hermes/scripts/digest_collect_sources_weekly.py

# Run daily script with weekly mode:
export HERMES_DIGEST_MODE=weekly && timeout 600 python3 /home/maksim/.hermes/scripts/digest_collect_sources.py
```

**Advantages**:
- Uses same canonical wrapper script (`digest_collect_sources.py`)
- Proper env vars set by default (`DIGEST_PIPELINE_BACKEND=hermes_delegate`, `HERMES_DIGEST_ENABLE_EMBEDDING=1`)
- Better error handling and artifact management
- Same timeout recovery patterns apply

**Key Principle**: Weekly mode is a configuration parameter, not a separate script. The daily wrapper supports both modes.

### Hermes cron publish-gate and pipeline lock

**Symptom**: Telegram shows `PIPELINE_INCOMPLETE` / «editorial_chain is missing or stale» instead of a fresh digest.

**Cause**: Prerun failed or was skipped while `editorial_chain_latest.json` is older than ~3 hours. The scheduler does **not** run the publish agent with stale text when `script_ok=false`.

**Mitigation**:
- Ensure LM Studio is up for collect/orchestrator/editorial (see operational runbook).
- Do not start a second full prerun while `## DIGEST_PIPELINE_LOCKED` — wait for the active run or check `digest/runtime/locks/`.
- If prerun failed but editorial is fresh (<3h), cron may still deliver `editorial_chain_latest.json` directly.
- After a successful prerun: `python3 /home/maksim/.hermes/digest/scripts/digest_pipeline_health.py` → `ok_to_publish`.
- Do **not** promise delivery from an old draft when publish-gate blocks; say explicitly that the pipeline is incomplete or locked.

**Optional speedups** (env, off by default except lock/retry): `HERMES_INGRESS_SKIP_SEEN=1`, `HERMES_WEBSITE_PAGE_CACHE=1` — see [`digest/operational_commands.md`](/home/maksim/.hermes/digest/operational_commands.md).

### Email Delivery Failures

**Symptom**: `status: retry` with `Connection unexpectedly closed: timed out` in email drain stage.

**Diagnosis**:
```bash
# Check recent email attempts
python3 /home/maksim/.hermes/digest/scripts/email_outbox.py drain 2>&1 | grep -i "error\|retry"
```

**Mitigation**:
- Email is non-blocking; digest still published to Telegram
- Retry logic handles transient failures with exponential backoff
- If persistent, check SMTP server status and credentials in `~/.hermes/google_token.json`

### Multi-Agent Pipeline Failures

**Symptom**: `strict mode requires backend=hermes_delegate` error.

**Cause**: Manual run without proper backend configuration.

**Fix**: Ensure `DIGEST_PIPELINE_BACKEND=hermes_delegate` is set, or use the canonical script:
```bash
python3 /home/maksim/.hermes/scripts/digest_collect_sources.py
```

### Browser Fallback Activation

When plain fetch fails on anti-bot pages, browser tools activate automatically if:
- HTTP 403/429 received
- Challenge/WAF markers detected
- Empty/partially rendered JS-heavy page returned

**Manual trigger** (if auto-detection fails):
```bash
HERMES_BROWSER_FALLBACK_CMD="python3 /home/maksim/.hermes/scripts/hermes_browser_fallback.py"
```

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

**User preference**: When user requests manual digest, run immediately without waiting for scheduled time (05:30/17:30).

**Progress tracking**: User expects real-time progress updates during pipeline execution. Acknowledge launch and provide estimated completion window (typically 5-10 minutes for full cycle).