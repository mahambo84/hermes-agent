---
name: news_digest_in_chat
version: "1.0"
description: Запуска дайджест без графики в ответ на слэш-команду /newsnow в Telegram
---
usage:
  - Установите для news_digest_scheduler: output_mode: chat_reply или target: chat_id
  - Слэш-команда /newsnow должна вызывать:
    run_conversation(user_message="start news_digest_scheduler", task_id="tg_cmd_newsnow", extra={"target": "chat_id"})

notes:
  - Требуется, чтобы в конфигурации навыка news_digest_scheduler был указан target=chat_id (chat_id_from_user)
  - Используются улучшенные навыки: advanced-web-scraping, nlp-advanced-analysis, trend-forecasting, enhanced-translation, data-visualization-output
  - При нообходимости замените chat_id_from_user на конкретный chat_id, чтобы ответ всегжжда шёл в нужный чат.
  - Логируйте изапросы и статус отпралки для аудитка.