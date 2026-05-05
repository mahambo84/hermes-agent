# Архив вспомогательных digest-навыков

Каталог зарезервирован под перенос устаревших news-навыков и дубликатов, если они появятся в дереве.

**Текущее состояние (2026-05):** отдельных пакетов `news-digest-*` / `news_digest_scheduler` в репозитории не найдено; боевой путь Military Digest — `skills/workflows/military-digest/SKILL.md` и скрипты в `digest/scripts/`.

**Не переносить сюда без согласования:** `skills/news/newsnow_reader/` — на него ссылается `digest/scripts/collect_sources.py` (`NEWSNOW_SCRIPT`).

## Снимок промпта навыков

Файл `~/.hermes/.skills_prompt_snapshot.json` (в git не коммитится) кэширует метаданные навыков. Manifest — пары `[mtime_ns, size]` по файлам под `skills/`. После правок `SKILL.md` Hermes сам пересобирает снимок при несоответствии; при странных кэшах можно удалить файл вручную. Реализация: `hermes-agent/agent/prompt_builder.py` (`_build_skills_manifest`, `_load_skills_snapshot`).
