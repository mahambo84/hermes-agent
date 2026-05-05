# Артефакты мультиагентного конвейера дайджеста

Каталог: `digest/runtime/pipeline/<run_id>/`

## manifest.json

| Поле | Тип | Описание |
|------|-----|----------|
| `schema_version` | int | Версия схемы (текущая: **1**). |
| `run_id` | string | Уникальный идентификатор прогона. |
| `created_at_utc` | string | ISO-8601. |
| `digest_mode` | string | `daily` \| `weekly`. |
| `window_hours` | int | Окно свежести из evidence. |
| `event_ids` | string[] | Список `event_id` из evidence. |
| `item_status` | object | Карта `event_id` → `pending` \| `enrich` \| `analyze` \| `validate` \| `critique` \| `done` \| `error`. |
| `critique_max_rounds` | int | Максимум раундов критики. |
| `backend` | string | `stub` (по умолчанию) — без LLM; `llm` зарезервировано. |
| `last_error` | string? | Текст ошибки при сбое. |

## queue.jsonl

Каждая строка — JSON-объект:

- `ts_utc` — время записи.
- `event_id` — событие.
- `action` — `enqueue` \| `stage_start` \| `stage_done` \| `critique_round` \| `error` \| `done`.

## items/&lt;event_id&gt;/

| Файл | Описание |
|------|----------|
| `event_in.json` | Копия входного события из evidence (для возобновления). |
| `stage_enrich.json` | Результат стадии enrich. |
| `stage_analyze.json` | Результат стадии analyze. |
| `stage_validate.json` | Результат стадии validate. |
| `critique_history.jsonl` | По одной записи на раунд критики. |
| `final_assessment.json` | Нормализованная оценка для слияния в `news_assessments_latest.json`. |

## Слияние

Оркестратор собирает `news_assessments` из `final_assessment.json` каждого завершённого события и перезаписывает [`../news_assessments_latest.json`](../news_assessments_latest.json), сохраняя при наличии обёртку `source_availability_report` / `style_profiles` из предыдущего файла.

Запуск: [`../../scripts/digest_pipeline_orchestrator.py`](../../scripts/digest_pipeline_orchestrator.py).
