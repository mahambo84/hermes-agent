# Канареечный rollout новой схемы дайджеста

## Цель
Безопасно перевести конвейер на per-news обработку и позднюю сборку финального дайджеста.

## Vector-stage rollout
- Включение по флагу `HERMES_DIGEST_ENABLE_EMBEDDING=1`.
- Модель эмбеддингов: `text-embedding-mxbai-embed-large-v1` (LMStudio).
- Хранилище: DuckDB + Parquet снапшоты.
- При недоступности endpoint обязательный fallback на `semantic_key`.
- Первые 3-5 суток канарейки включен авто-контроль порогов `duplicate/update` по реальной статистике:
  - наблюдается доля дублей и средняя top similarity;
  - пороги корректируются малыми шагами и фиксируются в runtime-state.
- На запуске векторного этапа обязательно проверяется передача `HERMES_DIGEST_STAGE=embedding` в диспетчер модели.

## Этапы запуска
1. Запуск новой схемы на 20% выпусков (`daily_0530`, `daily_1730`, `weekly_monday_0700`).
2. Сравнение KPI со старой схемой за 7 суток.
3. Расширение на 50% выпусков после прохождения порогов.
4. Полный перевод при стабильном прохождении гейтов качества.

## KPI канарейки ingress (3–5 суток)

| Метрика | Где смотреть | Цель |
|---------|--------------|------|
| `attempted_ratio` | `source_coverage_latest.json` | рост к 0.85+ |
| `events_total` | `evidence_table_latest.json` | daily 18–35 при нормальном RSS |
| `embedding_input_fulltext_count / embedding_texts_total` | `vector_metrics_latest.json` | ≥ 0.6 |
| `duplicates_detected` | `evidence_table_latest.json` | weekly: снижение при historical kNN |
| `dropped_by_global_cap` | `rss.ingress_cap_metrics` в collect payload | контроль обрезки |
| `content_gap_count` | `source_coverage_latest.json` | снижение после catalog_gap collect |

## Контрольные KPI
- Доля новостей с валидной субъектной разметкой: >= 95%.
- Доля тезисов с атрибуцией заявителя и источника: >= 95%.
- Доля выпусков с заполненным `SourceAvailabilityReport`: 100%.
- Доля выпусков без критичных блокеров `EditorialGate`: >= 98%.
- `VectorCoverageGate`: >= 0.5 на этапе канарейки.
- `ClusterConsistencyGate`: >= 0.4 на этапе канарейки.
- `AttributionRecoveryGate`: >= 0.4 на этапе канарейки.

## Условия отката
- Три последовательных выпуска с критическими блокерами редакторского гейта.
- Увеличение доли `requires_verification` выше 40% без восстановления источников.
- Рост ошибок доставки относительно базовой линии более чем на 20%.
