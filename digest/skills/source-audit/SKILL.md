---
id: source-audit
name: Source Audit
version: 1.0
inputs:
  - apply_recommendations: bool (default false)
  - target_class: C1..C5 | all (default all)
outputs:
  - digest/runtime/source_health_latest.{json,md}
  - sources.yaml.bak.<ts> (backup при apply)
  - Telegram-доклад через send_message
required_tools:
  - web (web_render, mtproto_fetch)
  - messaging (send_message)
---

# Skill: Source Audit

Прогон диагностики каждого источника каталога с генерацией рекомендаций
по маршрутизации (handle_resolve / vpn_first / retry_with_render /
disable_or_replace).

## Шаги

1. `digest/scripts/source_health_check.py` — опрос всех источников через
   соответствующие fetch-профили; генерация health JSON/MD.
2. (опционально) `digest/scripts/apply_source_health_routing.py` —
   автоматическое применение рекомендаций к sources.yaml с бэкапом.
3. Через `send_message` отправить summary в Telegram с разбивкой по
   recommendation-типам.

## Контракт выхода

```json
{
  "generated_at": "...",
  "items": [
    {"id": "rt_russian", "status": "ok", "recommendation": "ok"},
    {"id": "syria_direct", "status": "partial", "recommendation": "retry_with_render"},
    {"id": "rybar", "status": "ok_via_mtproto", "recommendation": "ok"},
    ...
  ]
}
```

## Periodicity

Cron-job `Source audit` рекомендуется ежедневно в 03:30 (после
recalibration). Запускается агентом ad-hoc по запросу пользователя
«проверь источники».

## Связанные скрипты

* `source_health_check.py` — diagnostics
* `apply_source_health_routing.py` — apply recommendations
* `honcho_observations.py` — push observations в L4-память

## Geo-блокировки и Amnezia VPN

Часть источников отвечает 403/451 без VPN из-за geo-fence (BBC RU,
Reuters в части регионов, политические агрегаторы). Если health-чек
показал статус-код 403/451 или таймаут на C1-C2 источниках — переключи
регион через `vpn_switch`:

```
vpn_switch(profile="de_fra_0", action="switch", prefer="auto")
```

Auto-режим сначала пробует XRay (надёжнее против DPI), при неудаче
автоматически переключается на AmneziaWG 2.0. Если DPI глушит XRay
(симптом: SOCKS5-handshake падает в `runtime/xray_<slug>.log`) —
явно указать `prefer="awg"`.

После переключения повторно запустить `source_health_check.py`. Если
источники всё ещё недоступны — это не проблема VPN, а проблема
конкретного источника (закрылся, сменил handle, ввёл премиум-paywall).
