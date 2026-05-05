# Матрица этапов и агентов Hermes

## Сквозной поток
`SourceCollectors -> Normalizer -> TranslatorRu -> Embedder -> EventClusterer -> NoveltyChecker -> SignificanceRanker -> ScenarioAgent -> AuthorAgent -> TerminologyEditor -> StyleEditor -> ChiefEditor -> PublisherTelegramEmail -> FeedbackCollector`

## Матрица ответственности
| Этап | Основной артефакт | Профиль/роль | Критерии контроля |
|---|---|---|---|
| SourceCollectors | `source_inventory_latest.json`, `source_queue_latest.json` | `infocollector` | Доступность источников, полнота покрытия тем, фиксация причин недоступности |
| Normalizer/TranslatorRu | унифицированные факты | `infocollector` + pipeline | Отделение фактов от интерпретаций, нормализация имен и атрибуции |
| Embedder/EventClusterer | `vector_metrics_latest.json`, кластеры | vector-слой | Консистентность порогов дублей/обновлений, устойчивость к деградации |
| NoveltyChecker | `evidence_table_latest.json` | `infovalidator` | 48ч окно новизны, отсутствие дублей без развития |
| SignificanceRanker/ScenarioAgent | `news_assessments_latest.json` | `infoanalyst` | Значимость 1..10, сценарии только >=50%, признаки неопределенности |
| AuthorAgent | `digest_draft_latest.json` | `infobrief` | Единый связный текст, <=10000 символов, фокус на интересах РФ |
| TerminologyEditor/StyleEditor | редакционная версия | `infovalidator` + `infobrief` | Терминология, формальный стиль, запрет абсолютных утверждений при degraded |
| ChiefEditor | финальный выпуск | review/gate | Полный чек-лист качества, отсутствие критических блокеров |
| PublisherTelegramEmail | доставка | delivery | Telegram+Email статус, трассировка ошибок доставки |
| FeedbackCollector | feedback store | feedback | Кнопки оценки + обязательный комментарий для проблемных оценок |

## Карта входов/выходов качества
- Вход quality-gates:
  - `contracts.yaml`
  - `digest_style_rules.yaml`
  - `acceptance_checklist.md`
- Выход quality-gates:
  - допуск/блокировка публикации,
  - список блокеров и предупреждений,
  - обоснование degraded-режима.

## Режимы выполнения
- Диагностический режим: `VPN off`, цель — воспроизводимый поиск дефектов.
- Боевой режим: `VPN on`, цель — максимальная доступность источников и стабильная публикация.
- Обязательная проверка переносимости: сверка качества между `VPN off` и `VPN on`.
