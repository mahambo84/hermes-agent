# Quality rollout v12 — runbook и откат

## Перед включением rollout

1. Снимок env (опционально):
   ```bash
   python3 digest/scripts/quality_rollout_env.py --snapshot
   ```
2. Git-тег рабочей версии (рекомендуется):
   ```bash
   git tag digest-quality-baseline-$(date +%Y%m%d)
   ```

## Откат к рабочей версии (без отката кода)

### Быстрый откат env

```bash
bash digest/scripts/quality_rollout_rollback.sh
```

или:

```bash
set -a && source digest/config/quality_rollout_baseline.env && set +a
```

### Что откатывается

| Переменная | Baseline |
|------------|----------|
| `DIGEST_QUALITY_ROLLOUT_ACTIVE` | `0` |
| `DIGEST_QUALITY_RAG_SEVERITY` | `warn` |
| `DIGEST_QUALITY_STYLE_REFERENCE_VALIDATE` | `0` |
| `DIGEST_RULES_DIAGNOSTICS` | `0` |
| `DIGEST_PUBLISH_GATE_STRICT` | `0` |

Код v12 остаётся в репозитории, но **поведение** совпадает с v11.

### Включение фазы 1 (опционально)

```bash
export DIGEST_QUALITY_ROLLOUT_ACTIVE=1
source digest/config/quality_rollout_v12_phase1.env
# полный прогон collect — только после пилота
```

### Включение фазы 2 (LLM + RAG prompting + regen)

```bash
python3 digest/scripts/quality_rollout_env.py --snapshot digest/runtime/quality_env_snapshot_pre_phase2.env
python3 digest/scripts/quality_rollout_env.py --apply-phase 2
# или: export DIGEST_QUALITY_ROLLOUT_ACTIVE=1 && source digest/config/quality_rollout_v12_phase2.env
```

Ключевые флаги фазы 2:
- `DIGEST_BLOCKS_ASSEMBLY_MODE=llm`
- `DIGEST_BLOCKS_STYLE_EXAMPLES=1` (gold + TASS few-shot)
- `DIGEST_BLOCKS_EDITORIAL_CRITIC_ALL_REGIONS=1`
- `DIGEST_PRE_PUBLISH_CHECK=1` + `DIGEST_BLOCK_REGEN=1`
- `DIGEST_RF_GROUNDING_STRICT=1`

### Включение фазы 3 (источники ↔ текст, strict pre-publish)

```bash
python3 digest/scripts/quality_rollout_env.py --snapshot digest/runtime/quality_env_snapshot_pre_phase3.env
python3 digest/scripts/quality_rollout_env.py --apply-phase 3
# в digest/.env: DIGEST_QUALITY_ROLLOUT_ACTIVE=1 DIGEST_QUALITY_ROLLOUT_PHASE=3
python3 digest/scripts/run_phase3_full_collect.py
python3 scripts/digest_telegram_publish_direct.py   # без --force
```

Ключевые флаги фазы 3 (дельта поверх phase 2):

- `DIGEST_EVENTS_USED_REQUIRE_URL=1` — в `events_used` только события с URL
- `DIGEST_SOURCES_RELEVANCE_CHECK=1` + `DIGEST_PRE_PUBLISH_REQUIRE_SOURCES=1`
- `DIGEST_SOURCES_RELEVANCE_ORDER=1` — сортировка ИСТОЧНИКОВ по релевантности к тексту
- `DIGEST_BLOCK_REGEN_KEEP_ON_CRITIC_ONLY=1` — не удалять блок при единственном `critic_rejected`
- `DIGEST_RF_INTRO_COVERAGE_STRICT=1` — заключение покрывает линии запевки

Kill-switch phase 3:

| Симптом | Действие |
|---------|----------|
| Слишком много `block_no_sources` / пустые регионы | `DIGEST_PRE_PUBLISH_REQUIRE_SOURCES=0` или `DIGEST_EVENTS_USED_REQUIRE_URL=0` |
| Relevance ложно блокирует | `DIGEST_SOURCES_RELEVANCE_WARN_ONLY=1` (не смягчает `block_no_sources`) |
| Publish rc=5, `block_too_short` | расширить блок в assembly или `DIGEST_PUBLISH_GATE_STRICT=0` (временно) |
| `rf_conclusion_template_blocked` | пересобрать RF без шаблона fallback |

## Диагностика после прогона

```bash
python3 digest/scripts/quality_rollout_report.py \
  --assessments digest/runtime/news_assessments_latest.json \
  --blocks digest/runtime/digest_blocks_latest.json
```

С отчётом: `digest/runtime/quality_rollout_latest.json`

## Offline: корпус TASS

```bash
# dry-run
python3 digest/scripts/build_hf_style_corpus.py --dry-run --max 50

# с локальным parquet
python3 digest/scripts/build_hf_style_corpus.py --parquet /tmp/tass0.parquet --max 400

python3 digest/scripts/digest_quality_index.py --rebuild
python3 digest/scripts/calibrate_quality_rag.py
```

## Kill-switch

| Симптом | Действие |
|---------|----------|
| Много `rag_alerts` / ложные block | `DIGEST_QUALITY_RAG_VALIDATE=0` или rollback.sh |
| style_reference шумит | `DIGEST_QUALITY_STYLE_REFERENCE_VALIDATE=0` |
| Не уходит в Telegram | `DIGEST_PUBLISH_GATE_STRICT=0` |
| Пустые регионы после topic gate | `DIGEST_TOPIC_CLASSIFIER=0` |
| LLM-сборка тормозит | `DIGEST_BLOCKS_ASSEMBLY_MODE=deterministic` или rollback.sh |
| Regen зациклился | `DIGEST_BLOCK_REGEN=0` или `DIGEST_BLOCK_REGEN_MAX=0` |

## Smoke (конвейер не сломан)

```bash
python3 -m pytest digest/tests/test_quality_rollout.py digest/tests/test_digest_quality_restore.py -q
python3 digest/scripts/lint_style_rules.py
```

При наличии assessments:

```bash
python3 digest/scripts/rebuild_blocks_from_assessments.py
python3 digest/scripts/quality_rollout_report.py --no-fail
```
