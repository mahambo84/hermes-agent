# RUNBOOK: Self-hosted Honcho memory layer

Документ описывает, как развёрнут Honcho под Hermes и что с ним делать
при типичных ситуациях.

## 1. Архитектура

```
+---------------------+        +---------------------+
| Hermes (memory L4)  |        | digest cron jobs    |
|  HonchoMemoryProvider |      |  honcho_observations |
+----------+----------+        +----------+----------+
           |  HTTP                          |
           v                                v
+--------------------------------------------------+
|        Honcho API (FastAPI)  :8000               |
+----+--------------------+--------------+---------+
     |                    |              |
+----v----+        +------v-----+   +----v-----+
| Postgres |       | Redis       |  | Deriver  |
| pgvector |       | (queues)    |  | (LLM)    |
+----------+        +-------------+  +----+-----+
                                          |
                                          v
                          +---------------+----------------+
                          | LMStudio :1234  qwen3.5-9b (LLM) |
                          +---------------+----------------+
                                          |
                                          v
                          +---------------+----------------+
                          | embedding_proxy :8092           |
                          |   primary  -> LMStudio Qwen3-Emb-4B |
                          |   fallback -> OpenRouter text-3-sm  |
                          |   trim 2560 -> 1536 + L2 norm        |
                          +---------------------------------+
```

## 2. Файлы и пути

- Стек: `~/honcho/` (docker-compose, config, .env).
- Клиентский конфиг Hermes: `~/.honcho/config.json`.
- Hermes plugin: `hermes-agent/plugins/memory/honcho/`.
- Provider: `config.yaml::memory.provider = honcho`.
- Скрипт-наблюдатель: `digest/scripts/honcho_observations.py`.

## 3. Запуск/остановка стека

```bash
cd ~/honcho
docker compose up -d
docker compose ps
docker compose logs -f honcho-api
docker compose down
```

Healthcheck:

```bash
curl -s http://localhost:8000/openapi.json | head -c 200
```

## 4. Провайдеры моделей

В `~/honcho/.env` и `~/honcho/config.toml`:

| Назначение | Провайдер | Модель |
|---|---|---|
| LLM (deriver, dialectic, summary, dream) | `vllm` (LMStudio shim) | `qwen/qwen3.5-9b` |
| Backup LLM | `openai_compatible` (OpenRouter) | `z-ai/glm-4.6:free` |
| Embeddings (через Hermes shim) | `openai_compatible` (`http://host.docker.internal:8092/v1`) | `text-embedding-mxbai-embed-large-v1` (LMStudio native 1024) |
| Embeddings fallback (внутри shim) | OpenRouter | `openai/text-embedding-3-small` (native 1536) |

**Важно:** после миграции `pgvector` в Honcho работает в 1024 dim.
Hermes embedding-proxy выдаёт 1024-dim вектора (для OpenRouter делает
trim 1536→1024), затем L2-нормализует.

### 4.1. Установка модели в LMStudio

* В LMStudio: вкладка Discover → поиск `mxbai embed large` →
  загрузить embedding-модель и добавить в Local Server.
* Имя слота должно быть `text-embedding-mxbai-embed-large-v1` (или меняем переменную
  `LMSTUDIO_EMBEDDING_MODEL` в `~/.hermes/.env`).

### 4.2. Hermes embedding-proxy

См. `services/embedding_proxy/README.md`.

```bash
systemctl --user is-active hermes-embedding-proxy.service  # ожидаем "active"
curl -sf http://127.0.0.1:8092/healthz | jq
```

Проверка runtime-готовности primary (не только конфиг):

```bash
curl -s http://127.0.0.1:8092/healthz \
  | jq '.primary_runtime | {ok, models_ok, embeddings_ok, model_in_catalog, error}'
```

Ожидаем `ok=true`, `embeddings_ok=true`, `model_in_catalog=true`.

## 5. Smoke-тест памяти

```bash
hermes-agent/venv/bin/python digest/scripts/honcho_observations.py --dry-run
hermes-agent/venv/bin/python digest/scripts/honcho_observations.py
```

Реальный запуск пишет messages в session `digest-source-observations` от
peer `hermes` workspace `hermes`. Проверить:

```bash
curl -s http://localhost:8000/v3/workspaces/hermes/sessions \
  -H 'Authorization: Bearer honcho_local_dev' | head -c 500
```

## 6. Hermes-side проверка

```bash
hermes-agent/venv/bin/python -c "
from plugins.memory.honcho.client import HonchoClientConfig, get_honcho_client
cfg = HonchoClientConfig.from_global_config()
print('enabled:', cfg.enabled, 'base_url:', cfg.base_url)
client = get_honcho_client(cfg)
print('client:', type(client).__name__)
"
```

Должно вывести `enabled: True base_url: http://localhost:8000` и тип
`Honcho`.

## 7. on_session_end и observations

Hermes plugin автоматически вызывает `on_session_end` для пуша pending
сообщений в Honcho. Дополнительно, после KPI-job (`scripts/digest_kpi_report.py`)
запускается `digest/scripts/honcho_observations.py`, который пишет
агрегированные observations о состоянии источников и недавних degradation-ах.

## 8. Диагностика

| Симптом | Решение |
|---|---|
| `connect ECONNREFUSED 127.0.0.1:8000` | `docker compose up -d` в `~/honcho` |
| Несоответствие размерности embeddings | Проверить `curl http://127.0.0.1:8092/healthz` и что `target_dim=1024`, а также `LLM_EMBEDDING_BASE_URL=http://host.docker.internal:8092/v1` |
| Deriver очередь растёт | `docker compose logs honcho-deriver`; LLM-провайдер недоступен → проверить LMStudio и shim |
| `embedding_proxy.log` показывает `fallback: true` чаще 5% | LMStudio off или mxbai не загружен — поднять (см. 4.1) |
| `Unauthorized` | API-key в `~/.honcho/config.json` должен совпасть с `HONCHO_API_KEY` контейнера |
| Из контейнера shim не достижим (`Connection refused`) | Bind shim на `0.0.0.0` (default), убедиться что `extra_hosts: ["host.docker.internal:host-gateway"]` есть в `docker-compose.yml` |

### 8.1. Восстановление primary после деградации

```bash
# 1) Убедиться, что embedding-модель есть в LMStudio
curl -s http://192.168.2.107:1234/v1/models | jq '.data[].id'

# 2) Warmup (пробный запрос в LMStudio)
curl -s http://192.168.2.107:1234/v1/embeddings \
  -H 'Content-Type: application/json' \
  -d '{"model":"text-embedding-mxbai-embed-large-v1","input":"warmup"}' | jq '.data[0].embedding | length'

# 3) Перезапуск прокси и проверка runtime-готовности
systemctl --user restart hermes-embedding-proxy.service
curl -s http://127.0.0.1:8092/healthz \
  | jq '.primary_runtime | {ok, models_ok, embeddings_ok, model_in_catalog, error}'
```

### 8.2. E2E-проверка стабильности (10 запросов)

```bash
for i in $(seq 1 10); do
  curl -s http://127.0.0.1:8092/v1/embeddings \
    -H 'Content-Type: application/json' \
    -d "{\"model\":\"text-embedding-mxbai-embed-large-v1\",\"input\":\"probe-$i\"}" \
    | jq -r '._provider + " " + ((.data[0].embedding | length) | tostring)'
done
```

Ожидаем 10 строк `lmstudio 1024`.

## 9. Резервное копирование

Постгрес-том: `docker volume ls | grep honcho`. Бэкап:

```bash
docker exec honcho-postgres pg_dumpall -U honcho > ~/honcho-backup-$(date +%F).sql
```
