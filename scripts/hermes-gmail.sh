#!/bin/bash
# Hermes Agent Manager via Gmail - Удобная обёртка

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONNECTOR="$SCRIPT_DIR/hermes_gmail_manager.py"

echo "🤖 Hermes Agent Manager via Gmail"
echo "=================================="
echo ""
echo "Доступные команды:"
echo "  send <email>      - Отправить команду через email"
echo "  process <id>      - Обработать входящее письмо с командой"
echo "  test              - Проверить подключение"
echo ""

# Команда из аргумента
COMMAND="$1"
shift || true

case "$COMMAND" in
    send)
        if [ -z "$1" ]; then
            echo "❌ Требуется email получателя"
            exit 1
        fi
        python3 "$CONNECTOR" --command send --email "$1"
        ;;
    process)
        if [ -z "$1" ]; then
            echo "❌ Требуется ID письма"
            exit 1
        fi
        python3 "$CONNECTOR" --command process --id "$1"
        ;;
    test)
        python3 "$CONNECTOR" --help
        ;;
    *)
        echo "Неизвестная команда: $COMMAND"
        echo ""
        echo "Используйте: $0 <command> [args]"
        exit 1
        ;;
esac
