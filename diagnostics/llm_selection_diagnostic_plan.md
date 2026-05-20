# 📋 План диагностики и оптимизации LLM Selection Stage

## 🎯 Цель
Устранить проблемы с `empty_decisions` ошибками, снизить latency, улучшить обработку данных из источников для Military Digest pipeline.

---

## 🖥️ Аппаратная конфигурация

| Компонент | Характеристики |
|-----------|----------------|
| **GPU** | NVIDIA GeForce RTX 3090 (24 GB VRAM) |
| **RAM** | 64 GB system RAM |
| **Model** | qwen/qwen3.5-9b (9B параметров) |
| **Server** | LMStudio @ http://192.168.2.107:1234 |
| **Quantization** | GGUF Q4_K_M (рекомендуется) |

### 💡 Производительность qwen3.5-9b на RTX 3090

**Ожидаемые метрики:**
- **Generation speed**: 25-40 tokens/sec (Q4_K_M)
- **Context window**: до 128K токенов
- **Batch processing**: 8-16 параллельных запросов
- **VRAM usage**: ~7-8 GB для Q4_K_M

**Оптимизация:**
- ✅ Использовать `num_gpu_layers: 99` (все слои на GPU)
- ✅ `flash_attention: true` (для ускорения inference)
- ✅ `threads: 8` (оптимально для Ryzen/Intel)

---

## 🔍 Часть 1: Детальный план диагностики LLM Selection Stage

### Этап 1.1: Проверка health LMStudio

**Команды:**
```bash
# Проверка доступности и версии модели
curl -s http://192.168.2.107:1234/v1/models | jq '.data[0]'

# Проверка capabilities
curl -s http://192.168.2.107:1234/v1/capabilities

# Тестовый запрос (benchmark)
curl -s http://192.168.2.107:1234/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "qwen/qwen3.5-9b",
    "messages": [{"role": "user", "content": "Hello"}],
    "temperature": 0,
    "max_tokens": 10
  }' | jq '.choices[0].message.content'
```

**Ожидаемый результат:**
- Response time < 2 сек
- Tokens/sec > 25

### Этап 1.2: Анализ event_cache.json

**Проверка структуры событий:**
```python
import json

with open('/home/maksim/.hermes/digest/runtime/event_cache.json', 'r') as f:
    events = json.load(f)

# Проверить полноту полей
for key in list(events.keys())[:5]:
    event = events[key]
    print(f"Key: {key}")
    print(f"  Has full_text: {'full_text' in event}")
    print(f"  Has title: {'title' in event}")
    print(f"  Length of full_text: {len(event.get('full_text', ''))}")
```

**Критерии качества события:**
- ✅ `full_text` > 50 токенов
- ✅ `title` не пустой
- ✅ `source` указан
- ✅ `timestamp` валидный

### Этап 1.3: Проверка llm_selection_state

**Метрики для анализа:**
```bash
cat ~/.hermes/digest/runtime/llm_selection_state.json | jq '{
  status,
  enabled,
  candidates_total,
  processed,
  llm_included,
  llm_excluded,
  llm_needs_review,
  llm_errors,
  retries_total,
  queue_lag_sec,
  fallback_used
}'
```

**Критические пороги:**
- `llm_errors > 100` → ⚠️ Критично
- `queue_lag_sec > 30` → ⚠️ Высокая задержка
- `fallback_used: true` → ⚠️ Основная модель недоступна

### Этап 1.4: Анализ ошибок empty_decisions

**Локализация проблемы:**
```bash
# Проверить llm_selection_errors_latest.json
cat ~/.hermes/digest/runtime/llm_selection_errors_latest.json | jq '.errors[] | {
  batch_size,
  error,
  status
}'
```

**Возможные причины:**
1. **Timeout** (> 30 сек) — модель не ответила вовремя
2. **Invalid prompt** — формат запроса не соответствует ожиданиям
3. **Model overload** — LMStudio перегружена
4. **Network issues** — проблемы с подключением к LMStudio

### Этап 1.5: Проверка pipeline_diagnostics

```bash
cat ~/.hermes/digest/runtime/pipeline_diagnostics_latest.json | jq '{
  status_label,
  events_done,
  events_error,
  events_total,
  alerts
}'
```

---

## 🛠 Часть 2: Решения для empty_decisions ошибок

### Решение 2.1: Увеличение timeout (безопасное)

**Изменить в `vector_subagent.py`:**
```python
# Было:
timeout = 30  # секунд

# Стало:
timeout = 60  # секунд для больших batch'ей
if len(batch) > 16:
    timeout = 90  # для больших батчей
```

### Решение 2.2: Добавление retry logic

**В `vector_subagent.py` lines 65-71:**
```python
# Добавить retry с экспоненциальной задержкой
import time
from tenacity import retry, stop_after_attempt, wait_exponential

@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=4, max=10)
)
def select_events(batch: List[Dict]) -> List[Dict]:
    """Выбор событий для дайджеста с retry logic"""
    response = llm_call(prompt, batch=batch, timeout=60)
    
    if not response.choices or len(response.choices) == 0:
        raise EmptyDecisionsError("LLM не вернул решения")
    
    return parse_decisions(response)

def select_events_with_fallback(batch: List[Dict]) -> List[Dict]:
    """Fallback к альтернативной модели при ошибках"""
    try:
        return select_events(batch)
    except (EmptyDecisionsError, TimeoutError) as e:
        logger.warning(f"Primary model failed: {e}, trying fallback")
        return select_with_fallback_model(batch)
```

### Решение 2.3: Улучшение prompt для LLM

**Оптимизированный prompt:**
```python
PROMPT_SELECTION = """
You are a news selection expert for military-political digest.

TASK: Select the most important events from the provided list for inclusion in the daily digest.

INPUT FORMAT:
- Each event has: title, full_text, source, timestamp
- Events may be duplicates or related

SELECTION CRITERIA:
1. **Significance**: High geopolitical impact, military developments, diplomatic shifts
2. **Novelty**: New information not covered in previous digests
3. **Urgency**: Breaking news, developing situations
4. **Balance**: Cover multiple regions/actors if possible

OUTPUT FORMAT (JSON):
{
  "selected_events": [
    {
      "original_index": <number>,
      "reason": "<brief explanation why selected>",
      "priority": "<high|medium|low>"
    }
  ],
  "excluded_events": [
    {
      "original_index": <number>,
      "reason": "<brief explanation why excluded>"
    }
  ]
}

CONSTRAINTS:
- Return ALL events with selection decision (no empty arrays)
- Maximum 15 events per digest
- Prioritize conflicts: Ukraine, Middle East, Asia-Pacific

RULES:
- NEVER return empty "selected_events" or "excluded_events" arrays
- ALWAYS provide at least one event in each array if input has events
- Be decisive: every event must be included OR excluded
"""
```

### Решение 2.4: Fallback к альтернативной модели

**Настроить в `model_dispatcher_state.json`:**
```json
{
  "stage_provider_order": [
    "custom:lmstudio",      // Primary (qwen3.5-9b)
    "openrouter:qwen/qwen2.5-7b-instruct",  // Fallback
    "groq:llama3.1-8b"       // Secondary fallback
  ],
  "fallback_threshold_seconds": 45,
  "auto_switch_enabled": true
}
```

### Решение 2.5: Батчинг и параллелизация

**Оптимизация batch processing:**
```python
# Параллельная обработка батчей
from concurrent.futures import ThreadPoolExecutor

def process_batches_parallel(batches, max_workers=4):
    """Обработка батчей параллельно с контролем нагрузки"""
    results = []
    
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = [
            executor.submit(select_events_with_fallback, batch) 
            for batch in batches
        ]
        
        for future in futures:
            try:
                result = future.result(timeout=90)
                results.append(result)
            except Exception as e:
                logger.error(f"Batch failed: {e}")
                # Добавить в retry queue
                results.append({"error": str(e), "batch": batch})
    
    return results
```

---

## 📊 Часть 3: План оптимизации обработки данных из источников

### Этап 3.1: Оптимизация сбора событий (ingestion stage)

**Текущая нагрузка:**
- `events_total`: 150 событий/цикл
- `events_done`: 91 (60%)
- `events_error`: 59 (39% ошибок!)

**Цель: снизить errors до < 10%**

#### Оптимизация 3.1.1: Фильтрация на входе

```python
# Добавить pre-filter в ingest_stage
def filter_events_by_quality(events):
    """Фильтр событий по качеству данных"""
    quality_thresholds = {
        'min_text_length': 50,           # Минимум 50 токенов
        'max_text_length': 5000,         # Максимум 5000 токенов
        'required_fields': ['title', 'source'],
        'valid_sources': set(SOURCES_LIST)  # Только доверенные источники
    }
    
    filtered = []
    for event in events:
        if len(event.get('full_text', '')) < quality_thresholds['min_text_length']:
            continue  # Слишком короткий текст
        
        if not all(field in event for field in quality_thresholds['required_fields']):
            continue  # Отсутствуют обязательные поля
        
        if event.get('source') not in quality_thresholds['valid_sources']:
            continue  # Недоверенный источник
        
        filtered.append(event)
    
    return filtered
```

#### Оптимизация 3.1.2: Асинхронный сбор

```python
# Использовать asyncio для параллельного сбора
import asyncio

async def collect_events_parallel(sources):
    """Асинхронный сбор событий из всех источников"""
    tasks = [
        collect_from_source(source) 
        for source in sources
    ]
    
    results = await asyncio.gather(*tasks, return_exceptions=True)
    
    # Обработка исключений
    events = []
    for i, result in enumerate(results):
        if isinstance(result, Exception):
            logger.error(f"Source {sources[i]} failed: {result}")
            continue  # Пропустить неудачный источник
        
        events.extend(result)
    
    return events
```

### Этап 3.2: Оптимизация pre-filter stage

**Текущие метрики (hybrid_canary_latest.json):**
- `include`: 178 событий
- `review`: 295 событий (требуют LLM review)
- `exclude`: 213 событий

**Цель: снизить review queue до < 100 событий**

#### Оптимизация 3.2.1: Умная фильтрация

```python
def smart_pre_filter(events):
    """Двухэтапная фильтрация"""
    
    # Этап 1: Быстрая фильтрация (без LLM)
    fast_filters = [
        'duplicate_detection',      # Удалить дубликаты
        'source_blacklist',         # Исключить ненадежные источники
        'language_check',           # Только русский/английский
        'date_validation',          # Только события за последние 24-48ч
        'length_threshold'          # Минимум 100 токенов
    ]
    
    filtered = events
    for filter_fn in fast_filters:
        filtered = filter_fn(filtered)
        logger.info(f"After {filter_fn}: {len(filtered)} events")
    
    # Этап 2: LLM review только для спорных случаев
    llm_review_candidates = []
    for event in filtered:
        if is_controversial(event):  # Только спорные события
            llm_review_candidates.append(event)
    
    return llm_review_candidates
```

### Этап 3.3: Оптимизация LLM review stage

**Текущая нагрузка:**
- `llm_review_candidates`: 295 событий
- `llm_errors`: 203 (68% ошибок!)

**Цель: снизить errors до < 10%**

#### Оптимизация 3.3.1: Батчинг с умным распределением

```python
def batch_events_smart(events, max_batch_size=8):
    """Умный батчинг по тематикам"""
    # Группировка по регионам/темам
    groups = {
        'Ukraine': [],
        'MiddleEast': [],
        'AsiaPacific': [],
        'Europe': [],
        'Other': []
    }
    
    for event in events:
        region = classify_event_region(event)
        groups[region].append(event)
    
    # Формирование батчей (не смешивать регионы в одном батче)
    batches = []
    for region, region_events in groups.items():
        for i in range(0, len(region_events), max_batch_size):
            batches.append(region_events[i:i+max_batch_size])
    
    return batches
```

#### Оптимизация 3.3.2: Параллельная обработка батчей

```python
def process_batches_parallel_optimized(batches):
    """Параллельная обработка с контролем нагрузки"""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    
    results = []
    errors = []
    
    with ThreadPoolExecutor(max_workers=4) as executor:  # 4 параллельных запроса
        futures = {
            executor.submit(select_events_with_fallback, batch): i 
            for i, batch in enumerate(batches)
        }
        
        for future in as_completed(futures):
            try:
                result = future.result(timeout=60)  # timeout=60 сек
                results.append(result)
                logger.info(f"Batch {futures[future]} completed successfully")
            except TimeoutError:
                errors.append((futures[future], "timeout"))
                logger.warning(f"Batch {futures[future]} timed out, retrying...")
                # Retry logic здесь
            except Exception as e:
                errors.append((futures[future], str(e)))
                logger.error(f"Batch {futures[future]} failed: {e}")
    
    return results, errors
```

### Этап 3.4: Кэширование и оптимизация

#### Оптимизация 3.4.1: Кэширование результатов LLM

```python
import hashlib
from functools import lru_cache

@lru_cache(maxsize=128)
def cached_llm_selection(prompt_hash: str, batch_data: bytes) -> Dict:
    """Кэширование результатов LLM selection"""
    # Реальный LLM call здесь
    return llm_select_events(batch_data)

def select_with_caching(batch):
    """Выбор с кэшированием"""
    prompt_hash = hashlib.md5(PROMPT_SELECTION.encode()).hexdigest()
    batch_data = json.dumps(batch, sort_keys=True).encode()
    
    result = cached_llm_selection(prompt_hash, batch_data)
    
    if not result.get('selected_events'):
        # Fallback если кэш пустой
        return select_with_fallback_model(batch)
    
    return result
```

---

## 🚀 Часть 4: Рекомендации по улучшению pipeline

### 4.1: Архитектурные улучшения

#### Улучшение 4.1.1: Микросервисная архитектура

**Разделить pipeline на независимые сервисы:**
```
┌─────────────┐    ┌─────────────┐    ┌─────────────┐    ┌─────────────┐
│ Ingestion   │───▶│ Pre-filter  │───▶│ LLM Review  │───▶│ Editorial   │
│ Service     │    │ Service     │    │ Service     │    │ Chain       │
└─────────────┘    └─────────────┘    └─────────────┘    └─────────────┘
     ↑                    ↑                    ↑                   ↑
  Async I/O           FastAPI              FastAPI            Sync/Async
```

**Преимущества:**
- ✅ Независимые деплои и обновления
- ✅ Горизонтальное масштабирование
- ✅ Изоляция ошибок (один сервис не ломает весь pipeline)

#### Улучшение 4.1.2: Message Queue для асинхронности

**Использовать Redis/RabbitMQ:**
```python
# Producer: сбор событий
def ingest_events_to_queue(events):
    redis.publish('events_queue', json.dumps(events))

# Consumer: обработка событий
def consume_events_from_queue():
    while True:
        message = redis.brpop('events_queue')
        events = json.loads(message[1])
        process_events_batch(events)
```

### 4.2: Оптимизация ресурсов

#### Улучшение 4.2.1: VRAM management для RTX 3090

**Конфигурация LMStudio:**
```yaml
# ~/.hermes/profiles/infoanalyst/config.yaml
model: qwen/qwen3.5-9b
quantization: Q4_K_M  # ~7 GB VRAM
num_gpu_layers: 99    # Все слои на GPU
flash_attention: true # Ускорение inference
threads: 8            # Оптимизация для CPU

# Параллельные запросы
max_concurrent_requests: 4
request_timeout: 60   # секунд
```

**Мониторинг VRAM:**
```bash
watch -n 1 nvidia-smi --query-gpu=memory.used,memory.total --format=csv
```

#### Улучшение 4.2.2: Batch size tuning

**Оптимальные значения для qwen3.5-9b на RTX 3090:**
- `batch_size`: 8-16 событий/запрос
- `max_tokens`: 512-1024 токена (достаточно для decisions)
- `temperature`: 0.0-0.2 (детерминированный вывод)

### 4.3: Мониторинг и алертинг

#### Улучшение 4.3.1: Dashboard метрик

**Создать Prometheus + Grafana:**
```python
# Метрики для отслеживания
METRICS_TO_TRACK = {
    'llm_selection_latency': 'time_to_select_events',
    'llm_error_rate': 'errors / total_requests',
    'queue_lag': 'events waiting in queue',
    'vram_usage': 'GPU memory utilization',
    'throughput': 'events processed per hour'
}
```

#### Улучшение 4.3.2: Алерты для критических состояний

```python
def check_pipeline_health():
    diagnostics = load_pipeline_diagnostics()
    
    alerts = []
    
    if diagnostics['status_label'] == 'DEGRADED':
        alerts.append("Pipeline in degraded mode")
    
    if diagnostics['events_error'] > 50:
        alerts.append(f"High error rate: {diagnostics['events_error']} errors")
    
    if diagnostics['queue_lag_sec'] > 60:
        alerts.append(f"Queue lag: {diagnostics['queue_lag_sec']} sec")
    
    return alerts
```

---

## 📋 Часть 5: План внедрения (roadmap)

### Неделя 1: Диагностика и базовые исправления

**Задачи:**
- [ ] Выполнить все этапы диагностики (Часть 1)
- [ ] Увеличить timeout с 30 до 60 сек
- [ ] Добавить retry logic для empty_decisions
- [ ] Настроить мониторинг метрик

**Ожидаемый результат:**
- Снижение `llm_errors` с 203 до < 50
- Снижение `queue_lag_sec` с 58 до < 30 сек

### Неделя 2: Оптимизация обработки данных

**Задачи:**
- [ ] Реализовать smart_pre_filter (Часть 3.1)
- [ ] Добавить асинхронный сбор событий
- [ ] Настроить батчинг по темам
- [ ] Внедрить кэширование LLM

**Ожидаемый результат:**
- Снижение `review_queue` с 295 до < 100 событий
- Увеличение `events_done` с 91 до > 130 из 150

### Неделя 3: Архитектурные улучшения

**Задачи:**
- [ ] Разделить pipeline на микросервисы
- [ ] Настроить message queue (Redis)
- [ ] Внедрить мониторинг и алертинг
- [ ] Настроить горизонтальное масштабирование

**Ожидаемый результат:**
- Увеличение throughput в 2-3 раза
- Снижение latency на 40-50%

### Неделя 4: Тестирование и стабилизация

**Задачи:**
- [ ] Провести нагрузочное тестирование
- [ ] Отрегулировать параметры (batch size, timeout)
- [ ] Настроить auto-scaling
- [ ] Документировать best practices

---

## 📊 Критерии успеха

| Метрика | Текущее значение | Целевое значение | Срок |
|---------|------------------|------------------|------|
| `llm_errors` | 203 | < 50 | Неделя 1 |
| `queue_lag_sec` | 58.2 | < 30 | Неделя 1 |
| `events_done/total` | 91/150 (60%) | > 130/150 (87%) | Неделя 2 |
| `review_queue` | 295 | < 100 | Неделя 2 |
| `throughput` | baseline | +50% | Неделя 3 |

---

## 🛡️ Риски и mitigations

| Риск | Вероятность | Влияние | Mitigation |
|------|-------------|---------|------------|
| LMStudio перегрузка | Высокая | Критично | Фоллбэк к OpenRouter, rate limiting |
| Timeout ошибок | Средняя | Высокое | Увеличение timeout, retry logic |
| VRAM exhaustion | Средняя | Высокое | Оптимизация batch size, quantization |
| Network issues | Низкая | Критично | Fallback модели, local caching |

---

## 📝 Заключение

**Рекомендуемый порядок внедрения:**

1. **Неделя 1**: Базовые исправления (timeout, retry, monitoring)
2. **Неделя 2**: Оптимизация обработки данных (filtering, batching, caching)
3. **Неделя 3**: Архитектурные улучшения (микросервисы, message queue)
4. **Неделя 4**: Тестирование и стабилизация

**Ожидаемый итог:**
- ✅ Снижение ошибок с 203 до < 50 (75% improvement)
- ✅ Увеличение throughput на 50-100%
- ✅ Стабильная работа без degradation

---

*Документ создан: 2026-05-20*
*Версия: 1.0*
*Статус: Draft (требует вашего одобрения для внедрения)*
