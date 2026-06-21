# Архитектура системы Hermes Agent для оценки и прогнозирования ВПО

## 1. Общая характеристика

**Hermes Agent** — самообучающийся AI-агент (форк Nous Research Hermes Agent), доработанный для автоматического сбора, анализа и публикации военно-политической информации из открытых источников с доставкой в Telegram и email.

### Ключевые компоненты:

| Компонент | Путь | Назначение |
|-----------|------|------------|
| **Core** | `~/.hermes` | Основная установка — конфиг, агент, дайджест, профили, сессии |
| **CLI/TUI** | `hermes-agent/cli.py`, `hermes_cli/` | Терминальный чат и управление |
| **Gateway** | `gateway/` | Мост к Telegram, Discord, Slack и др. (systemd service, ~280MB RAM) |
| **Tools** | `tools/` | Терминал, браузер, файлы, MCP, cron, делегирование субагентам |
| **Memory** | `memory/`, `state.db` | Honcho, FTS5-поиск по сессиям, навыки (skills) |
| **LLM Provider** | LM Studio | Локальная LLM: qwen/qwen3.5-9b на 192.168.2.107:1234 |

## 2. Конфигурация

### `config.yaml` (~19 КБ)
Центральный файл конфигурации с ключевыми параметрами:

```yaml
# Основные настройки
model: LM Studio (qwen/qwen3.5-9b)
agent_limits:
  max_steps: 90
  gateway_timeout: 30min

# Telegram-бот и быстрые команды
telegram_bot: enabled
quick_commands:
  /digest → military-digest workflow
  /topic_brief → тематическая сводка

# Профили личности
profiles:
  display: kawaii

# Параметры конвейера digest_pipeline
digest_pipeline:
  sources_path: digest/sources_operational_full.yaml
  style_rules: digest_style_rules.yaml (v6)
  contracts: contracts.yaml
```

## 3. Военно-политический конвейер (Digest Pipeline)

### `digest/` — кастомная разработка для ВПО мониторинга

| Файл/папка | Назначение |
|------------|------------|
| `sources_operational_full.yaml` | Каталог источников: RSS, Telegram, X, сайты |
| `contracts.yaml` | Схемы данных: RawItem → EventCandidate → EventCluster → блоки сводки |
| `digest_style_rules.yaml` (~69 КБ) | Редакционные правила v6 (лексика, порядок блоков, мостики) |
| `ontology.yaml` | Онтология тем и регионов |
| `engine/`, `scripts/` | Сбор, оценка новостей, сборка блоков, публикация |
| `runtime/` | Артефакты последнего прогона (draft, blocks, diagnostics) |

### Потоки данных:

```
Сбор источников (cron) → Сырые материалы → Профили (collector→analyst→validator) 
→ digestassembler+digiteditor формируют блоки → Публикация через gateway
```

## 4. Мультиагентные профили

### Шесть специализированных агентов:

| Профиль | Роль в конвейере |
|---------|------------------|
| **infocollector** | Сбор сырых материалов из источников |
| **infoanalyst** | Анализ и кластеризация событий |
| **infovalidator** | Проверка фактов и достоверности |
| **digestassembler** | Сборка блоков сводки по правилам |
| **digiteditor** | Редактура текста и стилизация |
| **infobrief** | Краткие брифинги по событиям |

### Режим работы:
- **Cascade mode**: event_author → event_editor → event_critic → event_analyst (строгий каскад)
- **Fallbacks**: автоматическое извлечение тезисов при ошибках LLM
- **Parallel workers**: 4 (макс. 16)

## 5. Навыки и скрипты

### `skills/` (~44 workflow-навыка)

| Навык | Назначение |
|-------|------------|
| `military-digest` | Запуск сводки по команде /digest |
| `topic-brief` | Тематическая сводка /topic_brief <событие> |
| `hermes-debugging` | Отладка системы Hermes |
| `autonomous-ai-agents` | Управление субагентами |

### `scripts/` — операционные скрипты:
- Cron-раннеры сбора (`digest_collect_sources_*.py`)
- Пайплайн (`run_digest_pipeline.sh`)
- KPI-отчёты и публикация (Telegram, Gmail)

## 6. Состояние и данные

| Файл | Назначение | Размер |
|------|------------|--------|
| `state.db` | Сессии, история, метаданные | ~318 МБ |
| `sessions/` | Файлы сессий | — |
| `memories/` | Долговременная память | — |
| `cron/` | Задачи планировщика Hermes | — |
| `checkpoints/` | Снапшоты для отката | — |
| `kanban.db` | Канбан-доска задач | — |

## 7. Интерфейсы управления

### `hermes-control-interface/` (v3.5.0)
Self-hosted панель:
- Чат через Gateway API
- RBAC, аналитика токенов/стоимости
- Управление агентами, cron, файлы, логи
- Используется в 7-дневном пилоте учёта затрат

### `hermes-webui/` (v0.51.x)
Браузерный аналог CLI:
- Чат, сессии, workspace, skills, cron, onboarding
- Без bundler — чистый Python + vanilla JS
- ~7150 тестов

## 8. Типичный сценарий работы

```bash
# По расписанию (cron Hermes или системный)
1. Сбор из digest/sources_*.yaml
2. Сырые материалы → профили: collector → analyst → validator
3. digestassembler + digiteditor формируют блоки по digest_style_rules.yaml (v6)
4. Публикация в Telegram и на email через gateway

# Вручную
/digest 72                    # Ежедневная сводка
/topic_brief <событие>        # Тематическая сводка

# Управление
hermes-cli                    # CLI интерфейс
hermes-webui                  # Веб-интерфейс
```

## 9. Текущее состояние (на 15.06.2026)

- ✅ Gateway активен 6+ дней
- ✅ Локальная LLM через LM Studio в LAN
- ✅ Большая база сессий (state.db 318 МБ)
- ✅ Активные артефакты дайджеста в `digest/runtime/`
- ✅ Много черновиков сводок по регионам (Украина, Африка, Азия, Ближний Восток) в корне `~/.hermes`

## 10. Материалы для исследования

### `~/hermes/materials/` — учебные и исследовательские материалы:
- `kursovaya_materialy_final.md` — курсовая по угрозам информационной безопасности РФ
- `bookmarks_digest_audit.md` — аудит закладок для дайджеста
- `bookmarks_15.05.2026.html` — экспорт закладок

**Связь с диссертацией:** тематика информационной безопасности пересекается с задачей мониторинга информационной сферы ВПО.

## 11. Значимость для диссертации

### Как пример AI-based VPO assessment system:

1. **Методология сбора данных**: автоматизированный сбор из открытых источников (RSS, TG, X, web)
2. **Обработка неструктурированных данных**: NLP-анализ текстов новостей и отчётов
3. **Кластеризация событий**: группировка по темам и регионам
4. **Оценка значимости**: scoring system для приоритизации событий
5. **Публикация результатов**: автоматическая доставка в Telegram/email

### Практическая ценность:
- Реализованный прототип системы мониторинга ВПО
- Интеграция с реальными источниками данных
- Автоматизация аналитических процессов
- Масштабируемость на другие типы событий

---

## 12. Ссылки на документы

- `~/.hermes/digest/operational_commands.md` — операционная документация
- `~/hermes/materials/bookmarks_digest_audit.md` — аудит источников
- `digest/runtime/pipeline/<run_id>/` — артефакты последнего прогона