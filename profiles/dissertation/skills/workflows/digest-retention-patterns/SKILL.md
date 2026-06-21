---
name: digest-retention-patterns
description: Документация паттернов очистки артефактов дайджеста и логов по политике хранения (14 дней).
version: 1.0.0
author: Local Workflow
license: MIT
metadata:
  hermes:
    tags: [workflow, cleanup, retention, digest, cron, patterns]
    category: workflows
---

# Digest Retention Cleanup Patterns Documentation

Use this skill to access documented cleanup patterns and methodologies for enforcing the 14-day retention policy on military digest artifacts and logs.

## Overview

This skill provides reference documentation for proven cleanup patterns discovered during production runs. Each pattern is tested and validated in real-world scenarios.

## Available Pattern Documentation

### Core Patterns

| Pattern | Description | Reference File |
|---------|-------------|----------------|
| Python Log Trimming | Reliable log file trimming using Python (handles edge cases) | `references/log_trimming_python_2026-06-17.md` |
| JSON File Deletion | Optimized batch deletion of old JSON files with `find -delete` | `references/json_cleanup_pattern_2026-06-17.md` |
| Empty Directory Cleanup | Recursive cleanup of empty directories after file deletion | `references/empty_dir_cleanup_2026-06-17.md` |

### Production Pitfalls Documentation

| Pitfall | Description | Reference File |
|---------|-------------|----------------|
| Pre-run Script Effectiveness | Layered cleanup architecture with pre-run + validation | `references/cleanup_execution_2026-05-16.md` |
| Compliance Verification | When no files exceed threshold, validate system health | `references/cleanup_compliance_2026-05-24.md` |
| Correct Storage Paths | Actual directory structure and critical file patterns | `references/cleanup_paths_2026-05-14.md` |

### Historical Documentation

| Date | Topic | Reference File |
|------|-------|----------------|
| 2026-05-10 | Cron output UUID pattern, pipeline ISO8601 pattern | `references/cleanup_commands_2026-05-10.md` |
| 2026-05-12 | Analysis-only scenario (no cleanup needed) | `references/cleanup_analysis_2026-05-12.md` |

## Usage Patterns

### Accessing Specific Pattern

```bash
# Read a specific pattern documentation
cat ~/.hermes/skills/workflows/digest-retention-patterns/references/log_trimming_python_2026-06-17.md
```

### Applying Patterns in Cleanup Script

**Step 1**: Check pre-run results first
```python
import json

with open('/home/maksim/.hermes/digest/runtime/cleanup_report.json') as f:
    report = json.load(f)

if not report['actions']['trimmed_files']:
    # Execute Python trimming
    run_python_trimmer()
```

**Step 2**: Run Python trimmer
```python
def run_python_trimmer():
    logs_dir = "/home/maksim/.hermes/logs"
    target_files = ["errors.log", "cron_health.log", "agent.log"]
    lines_to_keep = 4000
    
    for log_file in target_files:
        path = os.path.join(logs_dir, log_file)
        if os.path.exists(path):
            with open(path, 'r') as f:
                lines = f.readlines()
            
            current_lines = len(lines)
            if current_lines > lines_to_keep:
                new_content = ''.join(lines[-lines_to_keep:])
                with open(path, 'w') as f:
                    f.write(new_content)
                print(f"{log_file}: {current_lines} -> {lines_to_keep} строк")
```

**Step 3**: Delete old JSON files (atomic operation)
```bash
find ~/.hermes/digest/runtime -type f -name "*.json" -mtime +14 -delete && echo "Удалено файлов старше 14 дней"
```

**Step 4**: Clean up empty directories
```bash
find ~/.hermes/digest/runtime -type d -empty -delete && echo "Удалено пустых директорий"
```

## Related Skills

- [`digest-retention-cleanup`](../digest-retention-cleanup/SKILL.md) — Main cleanup skill with policy enforcement
- [`military-digest`](../military-digest/SKILL.md) — Main digest workflow

## Critical Rules

1. **Always check pre-run script results first** — May avoid unnecessary work
2. **Preserve critical state files** — Files with "_latest" suffix, session files, duckdb databases
3. **Use atomic operations** — `find -delete` instead of xargs pipelines
4. **Generate cleanup report** — Always create `cleanup_report.json` with accurate counts
5. **Verify after cleanup** — Confirm no old files remain and system is healthy

## Output Contract

Return format for cron delivery:

```
[PATTERNS DOCUMENTATION]
================
Available patterns: 12
- Python log trimming (handles edge cases)
- JSON file deletion (atomic find -delete)
- Empty directory cleanup
- Pre-run script effectiveness
- Compliance verification
...
```

**For scheduled cron runs**: Put primary content directly in response.

**For manual runs**: Include detailed breakdown of available patterns and how to apply them.