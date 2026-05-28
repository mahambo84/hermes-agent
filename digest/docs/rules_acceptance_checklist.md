# Чеклист приёмки выпуска (правила v11)

Перед публикацией daily/weekly:

1. **Версия правил** — в `digest_blocks_latest.json`: `composition_rules_version` = v11, `rules_hash` совпадает с текущим YAML.
2. **Assessments** — в `news_assessments_latest.json` у всех items есть `content_mode`; `rules_applied` присутствует.
3. **Терминология** — выборочно 5 пар из `terminology_guidelines` (БПЛА/БЛА→БпЛА, администрация США, ОМП).
4. **Режимы** — минимум 1 thesis в стиле СМИ (`media_analytics`) и 1 в стиле заявления (`official_statements`), если есть такие источники.
5. **Forbid prose** — нет «Событие связано с», «требует дополнительной верификации» в финальном тексте.
6. **editorial_gate** — `python digest/scripts/editorial_gate.py --input-file <текст> --assessments-file digest/runtime/news_assessments_latest.json` → `"approved": true`.
7. **lint_style_rules** — `python digest/scripts/lint_style_rules.py` → exit 0.
8. **Диагностика** — `python digest/scripts/digest_rules_diagnostics.py --stage all` без критичных REC.
9. **Корпус** — нет срабатываний `matches_bad_corpus` на пилотных блоках (или задокументированы).
10. **РФ-заключение** — содержательное, без шаблонной «высокой турбулентности» без нитей выпуска.

Фиксация: путь к `rules_diagnostics_*.json` и отметка в `digest_runs/<ts>.log`.
