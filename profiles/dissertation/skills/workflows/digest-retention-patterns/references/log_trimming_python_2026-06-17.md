# Python-Based Log Trimming Methodology (2026-06-17)

## Overview

This document describes the Python-based approach to trimming log files, discovered during the 2026-06-17 cleanup run. This method is more reliable than bash alternatives for handling edge cases.

## Problem Statement

**Symptom**: Bash log trimming can fail with:
- Negative line calculation errors when file < trim threshold
- Permission issues on large files
- Complex logic hard to maintain

**Example Bash Failure**:
```bash
# WRONG: Can produce negative numbers
TOTAL_LINES=$(wc -l < /path/to/logfile)
KEEP_FROM_LINE=$((TOTAL_LINES - 4000))  # May be negative!
tail -n +$KEEP_FROM_LINE /path/to/logfile  # ERROR if negative
```

## Python Solution

### Implementation Pattern

```python
import os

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
            # Keep only last 4000 lines
            new_content = ''.join(lines[-lines_to_keep:])
            with open(path, 'w') as f:
                f.write(new_content)
            removed = current_lines - lines_to_keep
            print(f"{log_file}: {current_lines} -> {lines_to_keep} строк (удалено {removed})")
        else:
            print(f"{log_file}: уже не превышает лимит ({current_lines} строк)")

print("\nОчистка логов завершена!")
```

### Advantages Over Bash

| Aspect | Bash | Python |
|--------|------|--------|
| Edge cases (< 4000 lines) | ❌ Fails with negative numbers | ✅ Handles gracefully |
| Error handling | ❌ Limited try/except | ✅ Rich exception handling |
| Logging | ❌ Basic echo/print | ✅ Structured logging options |
| Readability for complex logic | ⚠️ Moderate | ✅ Excellent |
| Portability | ⚠️ Shell-dependent | ✅ Cross-platform Python |

### Usage in Cleanup Workflow

**Step 1**: Check pre-run script results first
```python
import json

with open('/home/maksim/.hermes/digest/runtime/cleanup_report.json') as f:
    report = json.load(f)

if report['actions']['trimmed_files']:
    # Logs were already trimmed by pre-run script
    print("Logs already trimmed by pre-run script")
else:
    # Execute Python trimming
    run_python_trimmer()
```

**Step 2**: Run Python trimmer if needed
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

### Integration with Cleanup Report

Update cleanup report after trimming:
```python
import json

report_path = "/home/maksim/.hermes/digest/runtime/cleanup_report.json"

with open(report_path, 'r') as f:
    report = json.load(f)

# Add trimmed files to report
trimmed_files = ["errors.log", "cron_health.log"]
report['actions']['trimmed_files'] = trimmed_files

with open(report_path, 'w') as f:
    json.dump(report, f, indent=2)
```

## Verification

After trimming, verify the result:
```bash
wc -l /home/maksim/.hermes/logs/errors.log
# Should show ~4000 or less lines
```

## Related Patterns

- `references/json_cleanup_pattern_2026-06-17.md` — Optimized JSON file deletion
- `references/empty_dir_cleanup_2026-06-17.md` — Empty directory cleanup after file deletion
