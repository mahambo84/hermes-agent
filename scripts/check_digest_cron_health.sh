#!/bin/bash
# Мониторинг статуса cron задач для Military Digest
# Запускается каждые 15 минут (через cron: */15 * * * *)

CRON_FILE="$HOME/.crontab"
DIGEST_JOBS=(
    "30 5.*run_digest_pipeline.sh daily"
    "30 18.*run_digest_pipeline.sh daily"
    "0 7.*run_digest_pipeline.sh weekly"
)

echo "=== Проверка cron задач Military Digest ($HOSTNAME) ==="
echo "Время: $(date '+%Y-%m-%d %H:%M:%S')"
echo ""

# Проверка, что задачи активны в crontab (не закомментированы)
for job in "${DIGEST_JOBS[@]}"; do
    pattern=$(echo "$job" | cut -d'.' -f1)
    echo "🔍 Ищем: $pattern"
    
    if grep -q "^$pattern" "$CRON_FILE"; then
        echo "   ✅ Активна"
    elif grep -q "^#.*$pattern" "$CRON_FILE"; then
        echo "   ⚠️  ЗАКОММЕНТИРОВАНА!"
        echo "   📝 Требуется активация!"
    else
        echo "   ❌ НЕ НАЙДЕНА"
    fi
done

echo ""
echo "=== Статус cron службы ==="
systemctl is-active cron 2>/dev/null || echo "cron.service не найден"

echo ""
echo "=== Последние события в syslog (cron) ==="
grep -E "CRON.*digest|run_digest_pipeline" /var/log/syslog 2>/dev/null | tail -5 || echo "Нет событий"
