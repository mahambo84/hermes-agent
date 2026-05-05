#!/bin/bash
# Gmail Mail Manager - Удобная обёртка для gmail_connector.py

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONNECTOR="$SCRIPT_DIR/gmail_connector.py"

# Проверка наличия скрипта
if [ ! -f "$CONNECTOR" ]; then
    echo "❌ Скрипт не найден: $CONNECTOR"
    exit 1
fi

# Активируем окружение
ACTIVATE="$SCRIPT_DIR/../.venv/bin/activate"
if [ -f "$ACTIVATE" ]; then
    source "$ACTIVATE"
fi

echo "📧 Gmail Mail Manager"
echo "===================="
echo ""
echo "Доступные команды:"
echo "  test              - Проверить подключение"
echo "  list-folders      - Список папок"
echo "  list-emails       - Список писем (INBOX)"
echo "  read <id>         - Читать письмо по ID"
echo "  send --to <email> --subject <subj> --body <text>"
echo ""

# Команда из аргумента
COMMAND="$1"
shift || true

case "$COMMAND" in
    test)
        python "$CONNECTOR" --command test
        ;;
    list-folders)
        python "$CONNECTOR" --command list-folders
        ;;
    list-emails)
        python "$CONNECTOR" --command list-emails
        ;;
    read)
        if [ -z "$1" ]; then
            echo "❌ Требуется ID письма"
            exit 1
        fi
        python "$CONNECTOR" --command read --id "$1"
        ;;
    send)
        python "$CONNECTOR" --command send "$@"
        ;;
    *)
        echo "Неизвестная команда: $COMMAND"
        echo ""
        echo "Используйте: $0 <command> [args]"
        exit 1
        ;;
esac
