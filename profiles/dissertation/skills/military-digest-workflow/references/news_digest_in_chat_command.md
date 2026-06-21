# News Digest in Chat (Telegram Command)

## Overview

Russian-language Telegram command wrapper for the military-political digest workflow. Executes /newsnow slash command to trigger digest generation without graphics mode.

## Usage

Command: /newsnow in Telegram

Configuration Requirements:
- Set output_mode: chat_reply or target: chat_id in news_digest_scheduler skill config
- Slash command /newsnow must call:
  run_conversation(
      user_message="start news_digest_scheduler",
      task_id="tg_cmd_newsnow",
      extra={"target": "chat_id"}
  )

## Technical Notes

Target Configuration:
- Requires news_digest_scheduler skill to have target=chat_id (chat_id_from_user)
- Can be overridden with specific chat_id for guaranteed delivery destination

Enhanced Skills Used:
- advanced-web-scraping — Source collection from blocked websites
- nlp-advanced-analysis — Deep content analysis, sentiment detection
- trend-forecasting — Predictive analytics for military-political events
- enhanced-translation — Military-political domain expertise translation
- data-visualization-output — Timeline diagrams, heat maps

Logging: All requests and delivery status must be logged for audit purposes.

## Related Skills

- military-digest-workflow — Full military-political digest pipeline (this is a command wrapper)
- news_digest_scheduler — Scheduling configuration (must have chat_id target set)

## References

- See military-digest-workflow for full pipeline documentation
- Russian language support: All output in Russian per military-political digest style rules
