# 🤖 Управление Hermes через Gmail

## 📋 Описание

Система управления агентом Hermes через почтовые сообщения. Вы можете отправлять команды письмами и получать ответы на email.

## 🚀 Быстрый старт

### 1. Установка

```bash
cd /home/maksim/.hermes/scripts
chmod +x hermes-gmail.sh
```

### 2. Использование

#### Отправка команды через email:

**Вариант 1: Простой текст**

```
Тема письма: COMMAND: test
Тело письма: Пожалуйста, проверьте подключение к системе.
```

**Вариант 2: JSON формат**

```
Тема письма: COMMAND: status
Тело письма: 
```json
{
  "command": "status",
  "message": "Проверка статуса системы"
}
```

#### Доступные команды:

| Команда | Описание |
|---------|----------|
| `test` | Проверить подключение к Gmail |
| `status` | Показать статус системы |
| `help` | Показать эту справку |
| `news` | Получить новости (военно-политический дайджест) |
| `weather` | Получение погоды |

### 3. Локальное использование

```bash
# Отправить команду себе
./hermes-gmail.sh send hramof@gmail.com

Введите команду: test

# Обработать входящее письмо
./hermes-gmail.sh process <ID_ПИСЬМА>
```

## 📧 Примеры использования

### Получение статуса системы

**Отправка:**
- Тема: `COMMAND: status`
- Тело: (пусто)

**Ответ вы получите:**
```json
{
  "email": "hramof@gmail.com",
  "timestamp": "2025-04-25T22:10:30.123456",
  "system": "Hermes Agent via Gmail",
  "python": "3.x.x"
}
```

### Проверка подключения

**Отправка:**
- Тема: `COMMAND: test`
- Тело: (любой текст)

**Ответ:**
```
✅ Подключение к Gmail работает!
```

## 🔧 Конфигурация

Настройки хранятся в `/home/maksim/.hermes/.env`:

```bash
EMAIL_ADDRESS=hramof@gmail.com
GMAIL_APP_PASSWORD=gdmetzprshnsspyj
GMAIL_SMTP_HOST=smtp.gmail.com
GMAIL_SMTP_PORT=587
EMAIL_IMAP_HOST=imap.gmail.com
EMAIL_IMAP_PORT=993
```

## 🌐 Интеграция с Telegram

Для получения уведомлений о командах через Telegram, создайте бота:

### 1. Создайте бота у @BotFather

```
1. Напишите @BotFather
2. /newbot
3. Введите имя и юзернейм бота
4. Сохраните токен (например: 1234567890:ABCdefGHIjklMNOpqrsTUVwxyz)
```

### 2. Добавьте настройки в `.env`

```bash
TELEGRAM_BOT_TOKEN=ваш_токен_от_botfather
TELEGRAM_CHAT_ID=ваш_chat_id
```

### 3. Получите chat_id

**Вариант 1: Через бота**
- Создайте нового бота у @UserBotInfo
- Запустите его и получите chat_id из `/getme`

**Вариант 2: Через @myidbot**
- Напишите @myidbot
- Получите свой chat_id

## 📁 Структура файлов

```
/home/maksim/.hermes/scripts/
├── hermes_gmail_manager.py    # Основной скрипт управления
├── hermes-gmail.sh            # Удобная обёртка (bash)
├── gmail_connector.py         # Подключение к Gmail
├── gmail-mail.sh              # Обёртка для gmail_connector
└── yandex_mail.py             # Скрипт для Yandex Mail
```

## 🔐 Безопасность

1. **Пароли хранятся в `.env`** - не передавайте этот файл другим
2. **Используйте пароли приложений** - не обычный пароль от аккаунта
3. **Ограничьте доступ к email** - только для доверенных устройств

## 🐛 Отладка

### Проверка подключения

```bash
cd /home/maksim/.hermes
source .venv/bin/activate
python scripts/hermes_gmail_manager.py --command test
```

### Просмотр логов

Логи выводятся в консоль. Для сохранения используйте:

```bash
./hermes-gmail.sh send email@example.com 2>&1 | tee hermes_log.txt
```

## 📞 Поддержка

Если возникли проблемы:

1. Проверьте настройки в `.env`
2. Убедитесь, что пароль приложения Gmail активен
3. Проверьте доступность SMTP сервера (порт 587)
4. Посмотрите логи на наличие ошибок

## 🎯 Примеры сценариев

### Автоматический мониторинг

```bash
# Каждую минуту проверяем статус системы
while true; do
    ./hermes-gmail.sh send hramof@gmail.com <<< "status"
    sleep 60
done
```

### Получение новостей по расписанию

```bash
# Каждые 2 часа получаем дайджест новостей
while true; do
    ./hermes-gmail.sh send hramof@gmail.com <<< "news"
    sleep 7200
done
```

## 📝 Примечания

- Система работает в асинхронном режиме - ответ приходит через несколько секунд
- Для обработки входящих писем нужно запускать скрипт в фоновом режиме
- Поддерживаются Unicode и кириллица в письмах

---

**Автор:** Hermes Agent  
**Версия:** 1.0.0  
**Лицензия:** MIT
