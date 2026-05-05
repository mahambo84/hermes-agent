# 🎯 Управление Hermes Agent через Gmail и Telegram

## 📋 Резюме настройки

Почтовый ящик **hramof@gmail.com** успешно настроен для управления агентом Hermes. Вы можете отправлять команды письмами и получать ответы на email или через Telegram.

---

## 🚀 Быстрый старт

### 1. Отправка команды через Gmail

#### Вариант А: Простой текст

```
Тема письма: COMMAND: test
Тело письма: Пожалуйста, проверьте подключение к системе.
```

#### Вариант Б: JSON формат

```
Тема письма: COMMAND: status
Тело письма: 
```json
{
  "command": "status",
  "message": "Проверка статуса системы"
}
```

### 2. Локальное использование

```bash
cd /home/maksim/.hermes/scripts

# Отправить команду себе
./hermes-gmail.sh send hramof@gmail.com

Введите команду: test

# Обработать входящее письмо
./hermes-gmail.sh process <ID_ПИСЬМА>
```

---

## 📧 Доступные команды

| Команда | Описание | Пример |
|---------|----------|--------|
| `test` | Проверить подключение к Gmail | `COMMAND: test` |
| `status` | Показать статус системы | `COMMAND: status` |
| `help` | Показать эту справку | `COMMAND: help` |
| `news` | Получить новости (военно-политический дайджест) | `COMMAND: news` |
| `weather` | Получение погоды | `COMMAND: weather` |

---

## 🌐 Интеграция с Telegram

### Шаг 1: Создайте бота

1. Напишите **@BotFather** в Telegram
2. Введите `/newbot`
3. Введите имя и юзернейм бота (например: `hermes-agent-bot`)
4. Сохраните токен (например: `1234567890:ABCdefGHIjklMNOpqrsTUVwxyz`)

### Шаг 2: Добавьте настройки в `.env`

```bash
cd /home/maksim/.hermes
nano .env
```

Добавьте:
```bash
TELEGRAM_BOT_TOKEN=ваш_токен_от_botfather
TELEGRAM_CHAT_ID=ваш_chat_id
```

### Шаг 3: Получите chat_id

**Вариант 1: Через @myidbot**
- Напишите **@myidbot** в Telegram
- Получите свой `chat_id` (например: `-1001234567890`)

**Вариант 2: Через бота**
- Создайте нового бота у **@UserBotInfo**
- Запустите его и получите `chat_id` из команды `/getme`

### Шаг 4: Запустите Telegram бот

```bash
cd /home/maksim/.hermes/scripts
./hermes-telegram.sh run
```

---

## 📁 Структура файлов

```
/home/maksim/.hermes/scripts/
├── hermes_gmail_manager.py    # Основной скрипт управления через Gmail
├── hermes-gmail.sh            # Удобная обёртка для Gmail (bash)
├── hermes_telegram_bot.py     # Бот для Telegram
├── hermes-telegram.sh         # Удобная обёртка для Telegram (bash)
├── gmail_connector.py         # Подключение к Gmail (IMAP/SMTP)
├── gmail-mail.sh              # Обёртка для работы с почтой
├── yandex_mail.py             # Скрипт для Yandex Mail (недоступен из-за DNS)
└── README.md                  # Документация
```

---

## 🔧 Конфигурация

### Файл `.env`

Расположение: `/home/maksim/.hermes/.env`

**Активные настройки:**
```bash
EMAIL_ADDRESS=hramof@gmail.com
GMAIL_APP_PASSWORD=gdmetzprshnsspyj
GMAIL_SMTP_HOST=smtp.gmail.com
GMAIL_SMTP_PORT=587
EMAIL_IMAP_HOST=imap.gmail.com
EMAIL_IMAP_PORT=993
```

**Для Telegram (добавьте после создания бота):**
```bash
TELEGRAM_BOT_TOKEN=ваш_токен
TELEGRAM_CHAT_ID=ваш_chat_id
```

---

## 📝 Примеры использования

### 1. Получение статуса системы

**Отправка через Gmail:**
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

### 2. Проверка подключения

**Отправка:**
- Тема: `COMMAND: test`
- Тело: (любой текст)

**Ответ:**
```
✅ Подключение к Gmail работает!
```

### 3. Автоматический мониторинг

```bash
# Каждую минуту проверяем статус системы
while true; do
    ./hermes-gmail.sh send hramof@gmail.com <<< "test"
    sleep 60
done
```

---

## 🐛 Отладка

### Проверка подключения к Gmail

```bash
cd /home/maksim/.hermes
source .venv/bin/activate
python scripts/hermes_gmail_manager.py --command test
```

Ожидаемый вывод:
```
✅ SMTP подключён: hramof@gmail.com
✅ IMAP подключён: hramof@gmail.com

Результат: ✅ УСПЕШНО
```

### Проверка подключения к Telegram

```bash
cd /home/maksim/.hermes/scripts
./hermes-telegram.sh test
```

---

## 🔐 Безопасность

1. **Пароли хранятся в `.env`** - не передавайте этот файл другим
2. **Используйте пароли приложений Gmail** - не обычный пароль от аккаунта
3. **Ограничьте доступ к email** - только для доверенных устройств
4. **Не публикуйте `.env`** в репозиториях (добавьте в `.gitignore`)

---

## 📞 Поддержка

### Частые проблемы

**Проблема:** "Username and Password not accepted"
- **Решение:** Проверьте пароль приложения Gmail. Он должен быть создан в настройках Google: https://myaccount.google.com/security

**Проблема:** "DNS не работает для Yandex"
- **Решение:** Используйте Gmail вместо Yandex (Yandex Mail недоступен из-за блокировки DNS)

**Проблема:** Telegram бот не отвечает
- **Решение:** Проверьте токен и chat_id. Убедитесь, что бот добавлен в чат.

---

## 🎯 Сценарии использования

### 1. Автоматический мониторинг системы

```bash
# Запуск в фоновом режиме
nohup ./hermes-gmail.sh send hramof@gmail.com <<< "status" > /tmp/hermes.log 2>&1 &
```

### 2. Получение новостей по расписанию

```bash
# Каждые 2 часа получаем дайджест новостей
while true; do
    ./hermes-gmail.sh send hramof@gmail.com <<< "news"
    sleep 7200
done
```

### 3. Удалённое управление через email

Отправляйте команды с любого устройства, где есть доступ к почте:
- Мобильное приложение Gmail
- Веб-интерфейс Gmail
- Другой почтовый клиент (Outlook, Thunderbird)

---

## 📚 Дополнительная документация

Полная документация доступна в файле `/home/maksim/.hermes/scripts/README.md`

---

**Автор:** Hermes Agent  
**Версия:** 1.0.0  
**Дата настройки:** 25 апреля 2025
