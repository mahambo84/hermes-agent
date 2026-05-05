# Отчет приемки контура источников (2026-05-05T15:32:10.604407+00:00)

## Сводка
- Каталог источников: 53
- RSS: ok=13 failed=3 status=partial
- Websites: checked=6 failed=0 status=ok
- Telegram: checked=11 failed=0 status=ok
- NewsNow: status=ok fallback_activated=False
- Доступность: unavailable=True reasons=['rss_failed=3']
- Coverage: total=106 attempted_ratio=1.0 missing_runtime_traces=0

## Очередь источников (top-8)
- US Department of Defense | class=C1 | score=0.84 | mode=http
- United Nations | class=C1 | score=0.834 | mode=http
- The White House | class=C1 | score=0.828 | mode=http
- US Central Command (CENTCOM) | class=C1 | score=0.822 | mode=http
- North Atlantic Treaty Organization | class=C1 | score=0.816 | mode=http
- The New York Times — International | class=C1 | score=0.81 | mode=http
- CNN World | class=C1 | score=0.798 | mode=http
- OSCE Organization | class=C2 | score=0.792 | mode=http

## GPU деградация и единообразие профилей
- Runtime state: normal
- Queue p95(ms): 0
- VRAM pressure(%): 0.0
- Consistency: True

## Качество и ограничения
- Для high/critical источников quality gates не ослабляются даже в режиме degraded.
- Ранние сигналы из агрегаторов требуют подтверждения первоисточником.
- Неподтвержденные события и дубликаты без новизны в сводку не включаются.