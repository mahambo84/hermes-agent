#!/usr/bin/env python3
"""Cron entrypoint: compact Telegram report for Smart Analyzer."""

from smart_analyzer_final import main

if __name__ == "__main__":
    raise SystemExit(
        main(
            [
                "--all-subscriptions",
                "--max-age-hours",
                "12",
                "--safe-mode",
                "--compact",
            ]
        )
    )
