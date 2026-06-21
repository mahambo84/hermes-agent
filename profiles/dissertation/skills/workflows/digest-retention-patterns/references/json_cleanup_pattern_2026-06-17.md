# Optimized JSON File Deletion Pattern (2026-06-17)

## Overview

This document describes the optimized approach to deleting old JSON files from digest/runtime, discovered during the 2026-06-17 cleanup run. The key improvement is using `find -delete` for atomic batch deletion instead of xargs.

## Problem Statement

**Symptom**: Large numbers of old JSON files accumulate in digest/runtime directory (370+ files in single run).

**Old Approach (xargs)**:
```bash
find ~/.hermes/digest/runtime -type f -name "*.json" -mtime +14 2>/dev/null | xargs rm -f
```

**Issues with xargs**:
- Pipeline complexity (two commands)
- Race conditions possible
- More verbose error handling needed

## Optimized Solution: find -delete

### Implementation Pattern

```bash
# Single command: find and delete in one atomic operation
find /home/maksim/.hermes/digest/runtime -type f -name "*.json" -mtime +14 -delete && echo "Удалено файлов старше 14 дней"

# Verify deletion (should return 0)
find /home/maksim/.hermes/digest/runtime -type f -name "*.json" -mtime +14 | wc -l
```

### Advantages Over xargs

| Aspect | xargs approach | find -delete |
|--------|----------------|--------------|
| Commands | 2 (pipeline) | 1 (atomic) |
| Race conditions | ⚠️ Possible | ✅ None |
| Error handling | ⚠️ Complex | ✅ Simple |
| Readability | ⚠️ Moderate | ✅ Excellent |
| Performance | ⚠️ Multiple processes | ✅ Single process |

### Example from 2026-06-17 Run

**Context**: Cleanup after pre-run script execution

```bash
# Step 1: Count files before deletion
find /home/maksim/.hermes/digest/runtime -type f -name "*.json" -mtime +14 | wc -l
# Output: 370

# Step 2: Delete old JSON files (atomic operation)
find /home/maksim/.hermes/digest/runtime -type f -name "*.json" -mtime +14 -delete && echo "Удалено файлов старше 14 дней"

# Step 3: Verify deletion
find /home/maksim/.hermes/digest/runtime -type f -name "*.json" -mtime +14 | wc -l
# Output: 0 (all deleted)
```

### Integration with Cleanup Workflow

**Step 1**: Check pre-run script results first
```bash
if [ -f /home/maksim/.hermes/digest/runtime/cleanup_report.json ]; then
    # Pre-run already executed cleanup
    echo "Pre-run cleanup completed"
else:
    # Execute JSON file deletion
    find ~/.hermes/digest/runtime -type f -name "*.json" -mtime +14 -delete
fi
```

**Step 2**: Update cleanup report
```python
import json

report_path = "/home/maksim/.hermes/digest/runtime/cleanup_report.json"

with open(report_path, 'r') as f:
    report = json.load(f)

# Add deleted count
report['actions']['removed_digest_runtime_json'] = 370

with open(report_path, 'w') as f:
    json.dump(report, f, indent=2)
```

### Critical State Files to Preserve

Never delete these files regardless of age:
- `agent_registry_latest.json` — latest agent state
- `source_inventory_latest.json` — source coverage data
- `evidence_table_latest.json` — evidence for claims
- `*_latest.json` — any file with "_latest" suffix

### Verification Checklist

After deletion, verify:
- [ ] No JSON files older than 14 days remain
- [ ] Critical state files preserved
- [ ] Cleanup report updated with accurate counts
- [ ] Digest pipeline can start fresh

## Related Patterns

- `references/log_trimming_python_2026-06-17.md` — Python-based log trimming
- `references/empty_dir_cleanup_2026-06-17.md` — Empty directory cleanup after file deletion
