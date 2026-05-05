#!/usr/bin/env python3
"""
Обертка для cron: вызывает ежедневную перекалибровку дайджеста.
"""

from __future__ import annotations

import runpy


if __name__ == "__main__":
    runpy.run_path("/home/maksim/.hermes/digest/scripts/daily_recalibration.py", run_name="__main__")
