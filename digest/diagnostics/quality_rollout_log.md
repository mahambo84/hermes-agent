# Quality rollout v12 — журнал инцидентов

| Дата (UTC) | Фаза | Симптом | Root cause | Fix | Env |
|------------|------|---------|------------|-----|-----|
| 2026-05-28 | 0 | — | baseline | initial rollout tooling | `DIGEST_QUALITY_ROLLOUT_ACTIVE=0` |
| 2026-05-29 | 2 | degraded, source mismatch | events_used без URL; pre_publish passing при дефектах | phase 2 pilot | `PHASE=2` |
| 2026-05-29 | 3 | publish rc=5; 4/8 блоков после regen | `block_too_short:asia`; `rf_conclusion_template_blocked`; suppress удалил ukraine/middle_east/russia/europe при failing pre-publish | phase 3 pilot; gate сработал | `PHASE=3` |
