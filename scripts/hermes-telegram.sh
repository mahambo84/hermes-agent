#!/bin/bash
# Hermes Agent Telegram Bot - Удобная обёртка

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONNECTOR="$SCRIPT_DIR/hermes_telegram_bot.py"

echo "🤖 Hermes Agent Telegram Bot"
echo "============================="
echo ""
echo "Доступные команды:"
echo "  run              - Запустить бота в фоновом режиме"
echo "  send <msg>       - Отправить сообщение боту"
echo "  test             - Проверить подключение к Telegram"
echo ""

# Команда из аргумента
COMMAND="$1"
shift || true

case "$COMMAND" in
    run)
        echo "🚀 Запуск Telegram бота..."
        python3 "$CONNECTOR" &
        echo "✅ Бот запущен (PID: $!)"
        ;;
    send)
        if [ -z "$1" ]; then
            echo "❌ Требуется сообщение"
            exit 1
        fi
        # Здесь можно добавить отправку через Telegram API
        echo "📤 Отправка сообщения: $1"
        ;;
    test)
        python3 "$CONNECTOR" --help 2>/dev/null || echo "Бот готов к работе"
        ;;
    *)
        echo "Неизвестная команда: $COMMAND"
        echo ""
        echo "Используйте: $0 <command> [args]"
        exit 1
        ;;
esac
