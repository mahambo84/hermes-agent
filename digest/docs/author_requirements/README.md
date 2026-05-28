# Наброски автора (источники правил v11)

Копии исходных материалов, интегрированных в [`digest_style_rules.yaml`](../../../digest_style_rules.yaml) (`composition_rules_version: v11`).

| Файл | Секции YAML |
|------|-------------|
| `Требования.docx` | `meta.quality_requirements`, `document_quality_policy`, `content_modes.digest_brief` |
| `Всё о синонимах и оборотах речи.docx` | `lexicon`, `replace_rules`, `phrase_equivalences`, `stable_templates.diplomatic_reporting` |
| `Устойчивые выражения .docx` | `stable_templates`, `preferred_expressions` |
| `растоновка стран.doc` | `foreign_reaction_layout_policy` |
| `6.2 Анализ стиля текста СМИ.docx` | `content_modes.media_analytics`, `syria_topic_style_policy.modes.media_analytics` |
| `6.3 Анализ стиля текста заявлений.docx` | `content_modes.official_statements`, `syria_topic_style_policy.modes.official_statements` |
| `Рекомендации по устранению терминологических ошибок.docx` | `terminology_guidelines` |
| `terminology_recommendations.md` | указатель категорий |

Промпты: `digest/docs/Промпт СМИ*.txt`, `Промпт ЗАЯВЛЕНИЯ*.txt` → `llm_authoring_policy`, `digest/prompts/author/*_hints.txt`.

Overrides: `topic_style_overrides` (syria, africa, ukraine_line, foreign_reaction).

Конвейер v11: [`digest_assessment_rules.py`](../../scripts/digest_assessment_rules.py), [`digest_rules_diagnostics.py`](../../scripts/digest_rules_diagnostics.py), [`rules_acceptance_checklist.md`](../rules_acceptance_checklist.md).

Черновик терминологии: `terminology_draft.yaml` (`python digest/scripts/sync_terminology_from_docx.py`, ручной merge).

Автозамены: `replace_rules` и `terminology_guidelines.replacement_pairs` в `normalize_publication_lexicon()`.
