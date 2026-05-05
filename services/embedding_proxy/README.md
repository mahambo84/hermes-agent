# Hermes embedding proxy

Тонкий FastAPI-shim, обеспечивающий Honcho-deriver и Honcho-api
embeddings-эндпоинт OpenAI-формата с гарантированной размерностью
1536 (требование pgvector-схемы Honcho).

## Архитектура

```
Honcho deriver/api
       v
http://host.docker.internal:8092/v1/embeddings
       v
+-----------------------+
| embedding_proxy:8092  |
|   trim 2560 -> 1536    |
|   L2-normalize          |
+----+--------------+---+
     |              |
     v              v (fallback)
LMStudio :1234   OpenRouter
qwen3-emb-4b     text-embed-3-small
```

## Модель

Основная: **`Qwen/Qwen3-Embedding-4B`** в формате GGUF.

* HuggingFace: <https://huggingface.co/bartowski/Qwen_Qwen3-Embedding-4B-GGUF>
* В LMStudio: вкладка Discover -> поиск `Qwen3 Embedding 4B GGUF` ->
  выбрать репозиторий `bartowski/Qwen_Qwen3-Embedding-4B-GGUF`,
  файл `Qwen_Qwen3-Embedding-4B-Q5_K_M.gguf` (~3 GB).
* Активировать в Local Server рядом с qwen3.5-9b (Multi-model load).
* После загрузки имя слота — `qwen3-embedding-4b` (если другое — указать
  через env `LMSTUDIO_EMBEDDING_MODEL`).

## Endpoints

| Метод | Путь | Назначение |
|---|---|---|
| GET  | `/healthz`        | Состояние shim + live-check LMStudio upstream |
| POST | `/v1/embeddings`  | OpenAI-compatible embeddings |

Запрос:

```json
{
  "model": "qwen3-embedding-4b",
  "input": ["текст 1", "текст 2"],
  "dimensions": 1536
}
```

Ответ — стандартный OpenAI-формат с `data[].embedding` ровно 1536 dim.

## Запуск

### Через systemd user-unit

```bash
mkdir -p ~/.config/systemd/user
cp ~/.hermes/services/embedding_proxy/hermes-embedding-proxy.service \
   ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now hermes-embedding-proxy.service
journalctl --user -u hermes-embedding-proxy -f
```

### Вручную

```bash
~/.hermes/services/embedding_proxy/run.sh
```

При первом запуске скрипт создаст venv в `services/embedding_proxy/venv/`
и поставит зависимости из `requirements.txt`.

## Smoke-test

```bash
curl -s http://127.0.0.1:8092/healthz | jq

curl -s http://127.0.0.1:8092/v1/embeddings \
    -H 'Content-Type: application/json' \
    -d '{"model":"qwen3-embedding-4b","input":"военно-политическая сводка"}' \
    | jq '{provider: ._provider, dim: (.data[0].embedding | length)}'

# Ожидаем: provider=lmstudio (или openrouter если LMStudio недоступен), dim=1536
```

Полезная проверка runtime-готовности primary:

```bash
curl -s http://127.0.0.1:8092/healthz \
  | jq '.primary_runtime | {ok, models_ok, embeddings_ok, model_in_catalog, error}'
```

Ожидаем `ok=true`, `embeddings_ok=true`, `model_in_catalog=true`.

## Метрики и диагностика

JSONL-логи: `~/.hermes/digest/runtime/embedding_proxy.log`

```bash
# Последние 20 запросов с указанием провайдера
tail -n 20 ~/.hermes/digest/runtime/embedding_proxy.log | jq

# Доля fallback за последний час
jq -s 'map(select(.ts > (now - 3600 | todate))) | (map(select(.fallback)) | length) / length' \
    ~/.hermes/digest/runtime/embedding_proxy.log
```

Категории ошибок (`error_category`) в логах:
- `connect_timeout`
- `no_models_loaded`
- `bad_model_id`
- `upstream_500`
- `fallback_key_missing`
- `upstream_error`

## Переменные окружения

| Переменная | Default | Назначение |
|---|---|---|
| `LMSTUDIO_BASE_URL` | `http://192.168.2.107:1234/v1` | URL LMStudio |
| `LMSTUDIO_EMBEDDING_MODEL` | `qwen3-embedding-4b` | Имя модели в LMStudio |
| `LMSTUDIO_TIMEOUT_SEC` | `20` | Таймаут запроса |
| `OPENROUTER_API_KEY` | (из .env) | Ключ OpenRouter (fallback) |
| `OPENROUTER_EMBEDDING_MODEL` | `openai/text-embedding-3-small` | Резервная модель |
| `OPENROUTER_TIMEOUT_SEC` | `30` | Таймаут fallback-запроса |
| `EMBEDDING_TARGET_DIM` | `1536` | Финальная размерность |
| `HERMES_EMBEDDING_PROXY_PORT` | `8092` | Порт shim |
| `EMBEDDING_PROXY_LOG` | `~/.hermes/digest/runtime/embedding_proxy.log` | JSONL-метрики |
| `HERMES_EMBEDDING_PROXY_HOST` | `0.0.0.0` | Bind-адрес. По умолчанию слушаем все интерфейсы, чтобы Honcho-контейнеры могли достучаться через `host.docker.internal:8092`. На публичных хостах поменять на `127.0.0.1` и проксировать через docker network alias. |
