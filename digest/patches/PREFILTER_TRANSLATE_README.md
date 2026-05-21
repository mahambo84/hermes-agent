# Патч: перевод до hybrid (без латиницы / без кириллицы)

## Назначение

Для кандидатов, у которых в `title`/`body` **нет кириллицы** и **нет латиницы** (арабский, китайский и т.п.):

1. Батч-перевод заголовка и короткого фрагмента body на русский (LMStudio).
2. Повторный hybrid и vector по полям `title_for_match` / `body_for_match`.
3. В evidence сохраняются `title_original`, `title_translated`, `translation_status`.

В боевом контуре **включено** (`config.yaml`: `prefilter_translate.enabled: true`). Отключение: `false` или `HERMES_PREFILTER_TRANSLATE=0`.

## Файлы

| Файл | Действие |
|------|----------|
| `digest/scripts/prefilter_translate.py` | новый модуль |
| `digest/tests/test_prefilter_translate.py` | тесты |
| `digest/scripts/collect_sources.py` | врезка в evidence pipeline |
| `digest/scripts/digest_collect_env.py` | проброс env из config |
| `config.yaml` | секция `prefilter_translate` |

## Применение (после утверждения)

```bash
cd /home/maksim/.hermes
git apply digest/patches/prefilter_translate_no_latin.patch
# включить на один прогон:
export HERMES_PREFILTER_TRANSLATE=1
```

Или в `config.yaml`:

```yaml
digest_pipeline:
  relevance:
    prefilter_translate:
      enabled: true
```

## Откат

```bash
cd /home/maksim/.hermes
git apply -R digest/patches/prefilter_translate_no_latin.patch
```

## Переменные окружения

| Переменная | По умолчанию | Смысл |
|------------|--------------|--------|
| `HERMES_PREFILTER_TRANSLATE` | `0` | Включить перевод |
| `HERMES_PREFILTER_TRANSLATE_MAX_ITEMS` | `80` | Потолок переводов за прогон |
| `HERMES_PREFILTER_TRANSLATE_BODY_CHARS` | `600` | Длина body для LLM |
| `HERMES_PREFILTER_TRANSLATE_BATCH_SIZE` | `8` | Размер батча |
| `HERMES_PREFILTER_TRANSLATE_TIMEOUT_SEC` | `90` | Таймаут запроса |
| `HERMES_PREFILTER_TRANSLATE_WORKERS` | `2` | Параллельные батчи |

## Проверка

```bash
hermes-agent/venv/bin/python -m pytest digest/tests/test_prefilter_translate.py -q
```

Тестовый прогон collect с флагом `HERMES_PREFILTER_TRANSLATE=1` — смотреть `evidence_table_latest.json` → `hybrid_filter.prefilter_translate`.
