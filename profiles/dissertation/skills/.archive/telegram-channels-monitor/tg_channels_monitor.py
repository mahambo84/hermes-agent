#!/usr/bin/env python3
"""
Совместимый entrypoint для cron: делегирует запуск в smart_analyzer_final.py.
"""

from smart_analyzer_final import main


if __name__ == "__main__":
    raise SystemExit(main())
