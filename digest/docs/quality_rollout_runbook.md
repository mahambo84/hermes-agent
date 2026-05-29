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

## Smoke (конвейер не сломан)

```bash
python3 -m pytest digest/tests/test_quality_rollout.py digest/tests/test_digest_quality_index.py -q
python3 digest/scripts/lint_style_rules.py
```

При наличии assessments:

```bash
python3 digest/scripts/rebuild_blocks_from_assessments.py
python3 digest/scripts/quality_rollout_report.py --no-fail
```
