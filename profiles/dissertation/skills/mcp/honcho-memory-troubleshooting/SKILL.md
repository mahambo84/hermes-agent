---
name: honcho-memory-troubleshooting
description: Диагностика и отладка проблем с памятью Honcho v3 API (conclusions, search, embeddings)
version: 1.0
author: Hermes Agent
tags: [honcho, memory, troubleshooting, debugging, api]
trigger_conditions:
  - Ошибки 500 при сохранении/чтении conclusions
  - Ошибки 401 при эмбеддингах (local embedding endpoints)
  - Search возвращает ошибки или пустые результаты
  - Peer card не заполняется или не сохраняется
  - Векторное хранилище не переключается с JSON-fallback
---

# honcho-memory-troubleshooting

**Назначение**: Диагностика и отладка проблем с памятью Honcho v3 API (conclusions, search, embeddings).

## Когда использовать
- Ошибки 500 при сохранении/чтении conclusions
- Ошибки 401 при эмбеддингах (local embedding endpoints)
- Search возвращает ошибки или пустые результаты
- Peer card не заполняется или не сохраняется
- Векторное хранилище не переключается с JSON-fallback

## Шаги диагностики

### 1. Проверка базовой доступности
```bash
# Health endpoint
curl -s http://localhost:8000/health | python3 -m json.tool

# OpenAPI schema
curl -s http://localhost:8000/openapi.json | python3 -c "import sys,json; d=json.load(sys.stdin); print('Version:', d['info']['version'])"
```

### 2. Проверка workspace и peers
```bash
# Список workspaces
curl -s http://localhost:8000/v3/workspaces | python3 -m json.tool

# Проверка peer по ID
curl -s http://localhost:8000/v3/workspaces/hermes/peers/607040221 | python3 -m json.tool
```

### 3. Диагностика embeddings (критический шаг!)
**Проблема**: Honcho v3 требует API key для всех embedding запросов, даже локальных.

```bash
# Проверка текущей конфигурации в контейнере
docker exec honcho-api-1 env | grep -i embed

# Проверка логов на ошибки 401/500
docker logs --tail 100 honcho-api-1 | grep -i "error\|authentication"
```

**Решение для локальных endpoint'ов**:
```bash
# Добавить dummy key (многие локальные модели не проверяют ключ)
docker exec honcho-api-1 sh -c "echo 'LLM_EMBEDDING_API_KEY=sk-fake-local-key' > /app/.env"

# Установить локальный endpoint LMStudio
docker exec honcho-api-1 sh -c "echo 'LLM_EMBEDDING_BASE_URL=http://192.168.2.107:1234/v1' >> /app/.env"

# Перезапуск контейнера
docker restart honcho-api-1
sleep 5
```

### 4. Проверка API schema для conclusions
```python
import requests

response = requests.get("http://localhost:8000/openapi.json", timeout=30)
if response.status_code == 200:
    data = response.json()
    # Найти эндпоинт conclusions
    for path, methods in data.get("paths", {}).items():
        if "conclusion" in path.lower():
            print(f"\n=== {path} ===")
            for method, details in methods.items():
                print(f"{method.upper()}: {details.get('summary', '')}")
```

### 5. Создание conclusion через API
```python
import requests
import json

workspace_id = "hermes"
payload = {
    "conclusions": [
        {
            "content": "Тестовый вывод",
            "observer_id": "607040221",
            "observed_id": "607040221",
            "session_id": None
        }
    ]
}

response = requests.post(
    f"http://localhost:8000/v3/workspaces/{workspace_id}/conclusions",
    json=payload,
    timeout=30
)
print(f"Status: {response.status_code}")
```

## Пиллфоллы (частые ошибки)

### ❌ Ошибка 422 при создании conclusion
**Причина**: Неправильный формат body. Нужно использовать `conclusions` (массив), а не отдельные поля.

**Правильно**:
```json
{
    "conclusions": [
        {
            "content": "...",
            "observer_id": "...",
            "observed_id": "..."
        }
    ]
}
```

### ❌ Ошибка 500 при embeddings
**Причина**: Отсутствует или невалидный API key для embedding provider.

**Решение**: Добавить `LLM_EMBEDDING_API_KEY` в `.env` контейнера (даже dummy key).

### ❌ Ошибка 500 при создании conclusions
**Причина**: Конфликт конфигурации — `config.toml` переопределяет `.env`. Если в `config.toml` указано `EMBEDDING_PROVIDER = "openrouter"`, локальные настройки из `.env` игнорируются.

**Решение**: 
1. Изменить `config.toml`: `EMBEDDING_PROVIDER = "lmstudio"`
2. Или добавить ключ-заглушку в `.env` контейнера:
   ```bash
   LLM_EMBEDDING_API_KEY=sk-fake-local-key
   LLM_EMBEDDING_BASE_URL=http://192.168.2.107:1234/v1
   LLM_EMBEDDING_MODEL=text-embedding-mxbai-embed-large-v1
   ```
3. Перезапустить контейнер: `docker restart honcho-api-1`

### ❌ Ошибка 500 при сохранении conclusions (после смены модели)
**Причина**: Honcho по-прежнему использует логику OpenAI-транспорта, которая конфликтует с локальным endpoint или размерностью векторов.

**Решение**: Проверить логи контейнера на наличие ошибок в `embedding_client.py` — возможно, требуется патч кода для поддержки локальных моделей с нестандартной размерностью (1024 вместо 768).

### ❌ Search возвращает 405 Method Not Allowed
**Причина**: Неправильный HTTP метод. Для peer search нужен POST, а не GET.

**Правильно**: `POST /v3/workspaces/{workspace_id}/peers/{peer_id}/search`

### ❌ Ошибка при использовании python SDK (honcho_conclude)
**Причина**: Python SDK использует упрощённый формат, который не соответствует v3 API.

**Решение**: Использовать прямые HTTP запросы к API вместо SDK методов.

## Проверка успешной работы

```bash
# Health check
curl -s http://localhost:8000/health

# Проверка peer card
curl -s http://localhost:8000/v3/workspaces/hermes/peers/607040221 | python3 -m json.tool

# Проверка conclusions
curl -s http://localhost:8000/v3/workspaces/hermes/conclusions/list | python3 -m json.tool
```

## Конфигурация для локальных endpoint'ов

### LMStudio (рекомендуется)
```bash
LLM_EMBEDDING_BASE_URL=http://192.168.2.107:1234/v1
LLM_EMBEDDING_MODEL=nomic-embed-text
LLM_EMBEDDING_API_KEY=sk-fake-local-key
```

### OpenRouter (cloud)
```bash
LLM_EMBEDDING_BASE_URL=https://openrouter.ai/api/v1
LLM_EMBEDDING_MODEL=text-embedding-mxbai-embed-large-v1
LLM_EMBEDDING_API_KEY=<your-openrouter-key>
```

## Ссылки на поддержку

- `references/honcho-v3-lmstudio-debug-session.md` — сессия отладки 05.05.2026: локальные embeddings через LMStudio
- `references/verify_honcho_lmstudio.py` — скрипт проверки настройки Honcho + LMStudio
