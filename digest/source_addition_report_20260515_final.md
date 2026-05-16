# Отчёт по источникам дайджеста — 2026-05-15 08:30

## 📊 Итоговое количество источников

| Показатель | Значение |
|------------|----------|
| **total_sources** | **71** |
| RSS-каналы | 26 |
| Веб-источники | 15 |
| Telegram-каналы | 26 (из legacy) |
| Ручные источники | 3 (из legacy) |

## 🆕 Новые источники (15 добавлено)

### Африканские источники (Того и Западная Африка) — 11 источников

**RSS-каналы (7):**
1. `lenouveaureporter_politique` — Le Nouveau Reporter (Politique) — политические новости Того
2. `ecofinagency_main` — Ecofin Agency — финансово-экономические новости Того
3. `icilome_main` — Icilome — информационный портал Того
4. `africacdc_main` — Africa CDC — Африканский центр по контролю заболеваний (C2, early_signal)
5. `impulsradioafrica_main` — Impuls Radio Africa — пан-африканская радио-медиа платформа
6. `imnews_main` — ImNews — новостной сервис Impuls Radio Africa
7. `republiquetogolaise_official` — République Togolaise (Official) — официальный государственный портал Того (C1, early_signal)

**Веб-источники (4):**
8. `togobreakingnews_main` — Togo Breaking News — новостной портал Того (требует browser-fallback)
9. `republiquetogo_main` — République Togolaise — информационный портал Того (требует browser-fallback)
10. `togofirst_main` — Togo First — новостной портал Того (требует browser-fallback)
11. `newsnow_us` — NewsNow US — агрегатор новостей (требует ручного выбора под-источников)

### Ближний Восток — 1 источник

12. `arabnews_main` — Arab News — арабская газета (Middle East, требует browser-fallback через playwright_stealth)

## 📝 История изменений

| Дата | Действие | Добавлено |
|------|----------|-----------|
| 2026-05-15 | added_african_sources_togo | 11 источников из Того и Африки |
| 2026-05-15 | added_arab_news | 1 источник (Arab News) |

## 🎯 Географическое покрытие

- **Африка/Западная Африка**: +11 источников (Того, pan-Africa)
- **Ближний Восток**: +1 источник (Arab News)
- **Глобальные аналитические центры**: Africa CDC (C2)

## 🔧 Технические детали

- **fetch_profile**: Большинство новых источников используют `static_http` или `playwright_stealth`
- **browser-fallback**: 4 веб-источника требуют browser-first режим для обхода защиты от ботов
- **early_signal**: Africa CDC и République Togolaise (C1) включены в раннее оповещение

## ✅ Статус

Все источники успешно добавлены и интегрированы в дайджест.
