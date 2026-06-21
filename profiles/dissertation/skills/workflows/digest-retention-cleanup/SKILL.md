---
name: digest-retention-cleanup
description: Автоматическая очистка артефактов дайджеста по политике хранения (14 дней).
version: 2.0.0
author: Local Workflow
license: MIT
metadata:
  hermes:
    tags: [workflow, cleanup, retention, digest, cron]
    category: workflows
---

# Digest Retention and Cleanup Policy

Use this skill to enforce the 14-day retention policy for military digest artifacts and cron outputs.

## Mandatory Sequence

Execute in fixed order:

1. **Policy Validation** — verify retention parameters match config
2. **Artifact Identification** — scan target directories for files older than threshold
3. **Selective Preservation** — identify critical artifacts to retain (runtime state, active sessions)
4. **Safe Deletion** — remove only eligible old artifacts
5. **Verification** — confirm deletion success and log summary

## Mandatory Rules

- **Retention period**: 14 days for all digest runtime artifacts and cron outputs
- **Current date reference**: Use system time at execution
- **Preserve critical state**: Never delete active session files, current pipeline state, or recent evidence tables
- **Log trimming**: Trim last 4000 lines from large log files before deletion
- **Atomic operations**: Delete one directory/file at a time with verification
- **Audit trail**: Always generate cleanup report JSON in `digest/runtime/cleanup_report.json`

## Target Directories

| Directory | Retention Policy | Critical Files to Preserve | Notes |
|-----------|------------------|---------------------------|-------|
| `~/.hermes/digest/runtime/` | 14 days | `*_latest.json`, `*.session`, `.duckdb` | **PRIMARY** — основные runtime артефакты дайджеста (pipeline, embeddings, state) |
| `~/.hermes/digest/runtime/pipeline/` | 14 days | None (all deletable) | Timestamped directories: `2026MMDDTHHMMSSZ_<hash>/`. Naming pattern: ISO8601 timestamp + hash. Example: `20260515T153148Z_6adbdd6a/` |
| `~/.hermes/logs/` | N/A | See log trimming rules below | Log files, not digest artifacts |
| `~/.hermes/digest/runtime/tg_sessions/` | 14 days | `*.session` (active sessions) | Telegram session files for MTProto clients |

### Log Files Trimming Rules

**Target**: `~/.hermes/logs/*.log`

- **Trim threshold**: Last 4000 lines
- **Action**: Keep only recent 4000 lines, delete older content
- **Files requiring trim**: Only if total lines > 4000
- **Common large logs**: `agent.log`, `errors.log`, `gateway.log`

**Trimming Command Pattern**:
```bash
# Calculate line number to keep (total - 4000)
TOTAL_LINES=$(wc -l < /path/to/logfile)
KEEP_FROM_LINE=$((TOTAL_LINES - 4000))
tail -n +$KEEP_FROM_LINE /path/to/logfile > /tmp/trimmed.log && mv /tmp/trimmed.log /path/to/logfile
```

**Verification**:
```bash
wc -l /path/to/logfile  # Should be ~4000 or less
```

### Log Trimming Edge Case: Negative Line Calculation (Discovered 2026-05-29)

**Symptom**: `tail: неверное количество строк: «+-N»` error when trimming log files.

**Root Cause**: Attempting to trim a file that is already smaller than the trim threshold (4000 lines). The calculation `$((TOTAL_LINES - 4000))` produces a negative number, which `tail -n +` cannot handle.

**Example from 2026-05-29 Run**:
```bash
# errors.log had only 3589 lines
TOTAL_LINES=3589
KEEP_FROM_LINE=$((3589 - 4000))  # = -411 (INVALID!)
tail -n +$KEEP_FROM_LINE file    # ERROR: неверное количество строк
```

**Fix**: Always check if total lines < trim threshold BEFORE attempting trim:
```bash
TOTAL_LINES=$(wc -l < /path/to/logfile)
if [ "$TOTAL_LINES" -gt 4000 ]; then
    KEEP_FROM_LINE=$((TOTAL_LINES - 4000))
    tail -n +$KEEP_FROM_LINE /path/to/logfile > /tmp/trimmed.log && mv /tmp/trimmed.log /path/to/logfile
else
    echo "File $TOTAL_LINES lines (< 4000), skipping trim"
fi
```

**Verification**:
```bash
wc -l /path/to/logfile  # Should be <= 4000
```

### Critical State Files (Never Delete)

In `~/.hermes/digest/runtime/`, preserve files with these patterns:
- `*_latest.json` — latest state snapshots (agent_registry, source_inventory, evidence_table, etc.)
- `*.session` — active session files for MTProto clients
- `*.duckdb` — vector database state
- Files modified within last 24 hours (runtime state)

### Cleanup Report Contract

Generate JSON report at `digest/runtime/cleanup_report.json`:

```json
{
  "generated_at": "ISO8601 timestamp",
  "policy": {
    "cron_output_retention_days": 14,
    "digest_runtime_retention_days": 14,
    "logs_trim_last_lines": 4000
  },
  "actions": {
    "removed_cron_output_md": <count>,
    "removed_digest_runtime_json": <count>,
    "trimmed_files": ["<filename>", ...]
  }
}
```

## Manual Trigger Policy

**Scheduled cron runs**: Execute automatically at 06:30 and 18:30 daily.

**Manual trigger**: Run when user requests cleanup or storage optimization.

### User Preference

When user explicitly requests cleanup, execute immediately without waiting for scheduled time.

### Progress Tracking

Report progress during execution:
- Current directory being processed
- Files identified for deletion
- Files preserved (if any)
- Deletion success/failure status

## Production Pitfalls and Debugging

### Pre-run Script Effectiveness Pattern (Discovered 2026-05-16)

**Critical Observation**: The pre-run script executes cleanup BEFORE the skill validation run.

**Architecture**: Layered cleanup strategy with pre-run script + skill analysis.

```
┌─────────────────────────────────────┐
│  Scheduled Cron Trigger             │
│  (06:30 / 18:30 UTC)                │
└──────────────┬──────────────────────┘
               ▼
┌─────────────────────────────────────┐
│  Pre-run Script                     │
│  - Executes actual cleanup          │
│  - Removes old artifacts            │
│  - Trims logs                       │
│  - Generates pre-run report         │
└──────────────┬──────────────────────┘
               ▼
┌─────────────────────────────────────┐
│  Skill Validation Run               │
│  - Verifies compliance              │
│  - Confirms no files exceed threshold│
│  - Documents system health          │
└─────────────────────────────────────┘
```

**Key Lessons**:
1. **Pre-run scripts handle heavy lifting** — Skill validates, doesn't re-execute
2. **Always check pre-run results first** — May avoid unnecessary work
3. **Compliance is a valid outcome** — No cleanup needed = system healthy

### Accidental Deletion of Active State

**Symptom**: Digest pipeline fails after cleanup with "session file missing" or "state database corrupted".

**Root Cause**: Cleanup script deleted files that were actively being used by running processes.

**Diagnosis**:
```bash
# Check if digest process is still running
ps aux | grep -E "digest|pipeline"

# Verify critical state files exist after cleanup
ls -la ~/.hermes/digest/runtime/*.json 2>&1 | head -20
```

**Prevention**:
- Always check for running processes before deletion: `lsof +D <directory>`
- Preserve files with "latest" or "_latest" suffix in filenames
- Never delete `.json` files without checking modification time vs current pipeline state

### Partial Deletion Due to Permission Errors

**Symptom**: Cleanup report shows incomplete actions, some directories still contain old files.

**Root Cause**: Permission denied errors on specific subdirectories/files.

**Diagnosis**:
```bash
# Check cleanup report for failures
cat ~/.hermes/digest/runtime/cleanup_report.json | jq '.actions'

# Verify old files still exist
ls -la ~/.hermes/cron/output/ | grep "2026-04"  # Example: April 2026
```

**Fix**:
```bash
# Retry with explicit permissions
sudo chown -R maksim:maxim ~/.hermes/digest/runtime/
sudo chmod -R 755 ~/.hermes/digest/runtime/
```

### Incorrect Retention Calculation

**Symptom**: Files from 10 days ago deleted, files from 20 days ago retained.

**Root Cause**: Timezone mismatch or incorrect date parsing in cleanup script.

**Diagnosis**:
```bash
# Check system timezone
date

# Verify file timestamps match expected retention window
stat ~/.hermes/cron/output/20260501T* 2>/dev/null | grep -E "Modify|Access"
```

**Fix**: Ensure all date calculations use UTC consistently:
```bash
# Use date command with explicit UTC reference
find /path/to/directory -type f -mtime +14 -print
```

### Date Comparison Methodology (Discovered 2026-05-16)

**Symptom**: Inconsistent retention enforcement due to datetime vs date comparison.

**Root Cause**: Using `datetime` objects instead of `date.date()` objects for comparison.

**Diagnosis**:
```python
# WRONG: datetime comparison (includes time component)
now = datetime(2026, 5, 16, 4, 10, 16)
cutoff = now - timedelta(days=14)
if dt < cutoff:  # May fail if dt.time() > cutoff.time()

# CORRECT: date comparison (ignores time component)
now = datetime(2026, 5, 16)
cutoff = now - timedelta(days=14)
if dt.date() < cutoff.date():  # Always accurate
    delete_file()
```

**Example from 2026-05-16 Run**:
- Current date: `2026-05-16`
- Cutoff (14 days ago): `2026-05-02`
- Oldest pipeline dir: `2026-05-03T153204Z_b77905a8` (13 days old)
- Result: **NO DELETION NEEDED** (compliant)

**Fix**: Always use `.date()` comparison for retention calculations.

### Large Log Files Causing Slow Cleanup

**Symptom**: Cleanup takes >30 minutes due to processing large log files.

**Root Cause**: Not trimming logs before deletion, causing unnecessary I/O.

**Fix**: Always trim large files first:
```bash
# Trim last 4000 lines from large logs
tail -c +$(( $(wc -c < file) - 4000*1024 )) file > /tmp/trimmed.log && mv /tmp/trimmed.log file
```

### Cron Output Directory Cleanup Pattern (Discovered 2026-05-10)

**Symptom**: Old cron output directories accumulate over time, consuming significant disk space (~13MB+).

**Root Cause**: Directories are created per execution but never cleaned up by retention policy.

**Correct Workflow**:
```bash
# Step 1: Find directories older than 7 days (cron outputs)
find ~/.hermes/cron/output -type d -mtime +7 ! -path "*/.git/*" 2>/dev/null | wc -l

# Step 2: Delete old cron output directories
rm -rf ~/.hermes/cron/output/<directory_id>  # Replace with actual IDs found

# Verify cleanup
find ~/.hermes/cron/output -type d -mtime +7 ! -path "*/.git/*" 2>/dev/null | wc -l
```

**Key Finding**: Cron output directories use UUID-like names (e.g., `b4d0f3130956`), not date-based naming. Must find by modification time, then delete each individually or use xargs.

### Pipeline Directory Cleanup Pattern (Discovered 2026-05-10)

**Symptom**: Digest pipeline intermediate directories from older runs accumulate (~72KB+ per directory).

**Root Cause**: Pipeline stages create timestamped directories but old ones are not cleaned up.

**Correct Workflow**:
```bash
# Step 1: Find pipeline directories older than 7 days (excluding nested items/ev_cluster_* subdirs)
find ~/.hermes/digest/runtime/pipeline -type d -mtime +7 ! -path "*/items/*" ! -path "*/ev_cluster_*/*" 2>/dev/null | wc -l

# Step 2: Delete old pipeline directories (batch operation)
rm -rf ~/.hermes/digest/runtime/pipeline/20260501T*  # Replace with actual timestamps found

# Verify cleanup
find ~/.hermes/digest/runtime/pipeline -type d -mtime +7 ! -path "*/items/*" ! -path "*/ev_cluster_*/*" 2>/dev/null | wc -l
```

**Key Finding**: Pipeline directories use ISO8601 timestamp naming (e.g., `20260501T065000Z_177c175a`). Direct deletion by pattern is more efficient than individual xargs.

### Digest Runtime Artifacts Cleanup Pattern (Discovered 2026-05-10)

**Symptom**: Digest runtime JSON/MD files older than 14 days accumulate in digest directory.

**Correct Workflow**:
```bash
# Step 1: Count artifacts older than 14 days
find ~/.hermes/digest -type f \( -name "*.json" -o -name "*.md" \) -mtime +14 2>/dev/null | wc -l

# Step 2: Delete old artifacts (if count > 0)
find ~/.hermes/digest -type f \( -name "*.json" -o -name "*.md" \) -mtime +14 2>/dev/null | xargs rm -f

# Verify cleanup
find ~/.hermes/digest -type f \( -name "*.json" -o -name "*.md" \) -mtime +14 2>/dev/null | wc -l
```

**Key Finding**: Digest runtime artifacts use standard JSON/MD extensions with `-mtime +14` filter. No special naming patterns to match.

### Optimized JSON File Deletion Pattern (Discovered 2026-06-17)

**Symptom**: Large numbers of old JSON files in digest/runtime directory (370+ files in single run).

**Optimized Approach**: Use `find -delete` for atomic batch deletion instead of xargs.

**Correct Workflow**:
```bash
# Single command: find and delete in one atomic operation
find /home/maksim/.hermes/digest/runtime -type f -name "*.json" -mtime +14 -delete && echo "Удалено файлов старше 14 дней"

# Verify deletion (should return 0)
find /home/maksim/.hermes/digest/runtime -type f -name "*.json" -mtime +14 | wc -l
```

**Advantages over xargs**:
- Atomic operation (no race conditions)
- Simpler syntax (one command vs pipeline)
- Better error handling (single exit code)
- Faster execution for large file counts

**Example from 2026-06-17 Run**:
- Found: 370 JSON files older than 14 days in `digest/runtime/`
- Deleted: All 370 files in single command
- Verification: 0 files remaining with `-mtime +14` filter

### Python-Based Log Trimming (Discovered 2026-06-17)

**Symptom**: Bash log trimming can fail with edge cases (negative line calculations, permission issues).

**Optimized Approach**: Use Python for reliable log file trimming.

**Correct Workflow**:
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
```

**Advantages over bash**:
- Handles edge cases gracefully (files < 4000 lines)
- No negative line calculation errors
- Better error handling and logging
- More readable for complex logic

### Empty Directory Cleanup Pattern (Discovered 2026-06-17)

**Symptom**: After file deletion, empty directories remain in the filesystem.

**Correct Workflow**:
```bash
# Find and delete empty directories recursively
find /home/maksim/.hermes/digest/runtime -type d -empty -delete && echo "Удалено пустых директорий"
```

**Integration Point**: Run this AFTER deleting files to clean up directory structure.

### Critical State Files (Never Delete)

In `~/.hermes/digest/runtime/`, preserve files with these patterns:
- `*_latest.json` — latest state snapshots (agent_registry, source_inventory, evidence_table, etc.)
- `*.session` — active session files for MTProto clients
- `*.duckdb` — vector database state
- Files modified within last 24 hours (runtime state)

### Cleanup Report Contract

Generate JSON report at `digest/runtime/cleanup_report.json`:

```json
{
  "generated_at": "ISO8601 timestamp",
  "policy": {
    "cron_output_retention_days": 14,
    "digest_runtime_retention_days": 14,
    "logs_trim_last_lines": 4000
  },
  "actions": {
    "removed_cron_output_md": <count>,
    "removed_digest_runtime_json": <count>,
    "trimmed_files": ["<filename>", ...]
  }
}
```

## Manual Trigger Policy

**Scheduled cron runs**: Execute automatically at 06:30 and 18:30 daily.

**Manual trigger**: Run when user requests cleanup or storage optimization.

### User Preference

When user explicitly requests cleanup, execute immediately without waiting for scheduled time.

### Progress Tracking

Report progress during execution:
- Current directory being processed
- Files identified for deletion
- Files preserved (if any)
- Deletion success/failure status

## Production Pitfalls and Debugging

### Pre-run Script Effectiveness Pattern (Discovered 2026-05-16)

**Critical Observation**: The pre-run script executes cleanup BEFORE the skill validation run.

**Architecture**: Layered cleanup strategy with pre-run script + skill analysis.

```
┌─────────────────────────────────────┐
│  Scheduled Cron Trigger             │
│  (06:30 / 18:30 UTC)                │
└──────────────┬──────────────────────┘
               ▼
┌─────────────────────────────────────┐
│  Pre-run Script                     │
│  - Executes actual cleanup          │
│  - Removes old artifacts            │
│  - Trims logs                       │
│  - Generates pre-run report         │
└──────────────┬──────────────────────┘
               ▼
┌─────────────────────────────────────┐
│  Skill Validation Run               │
│  - Verifies compliance              │
│  - Confirms no files exceed threshold│
│  - Documents system health          │
└─────────────────────────────────────┘
```

**Key Lessons**:
1. **Pre-run scripts handle heavy lifting** — Skill validates, doesn't re-execute
2. **Always check pre-run results first** — May avoid unnecessary work
3. **Compliance is a valid outcome** — No cleanup needed = system healthy

### Accidental Deletion of Active State

**Symptom**: Digest pipeline fails after cleanup with "session file missing" or "state database corrupted".

**Root Cause**: Cleanup script deleted files that were actively being used by running processes.

**Diagnosis**:
```bash
# Check if digest process is still running
ps aux | grep -E "digest|pipeline"

# Verify critical state files exist after cleanup
ls -la ~/.hermes/digest/runtime/*.json 2>&1 | head -20
```

**Prevention**:
- Always check for running processes before deletion: `lsof +D <directory>`
- Preserve files with "latest" or "_latest" suffix in filenames
- Never delete `.json` files without checking modification time vs current pipeline state

### Partial Deletion Due to Permission Errors

**Symptom**: Cleanup report shows incomplete actions, some directories still contain old files.

**Root Cause**: Permission denied errors on specific subdirectories/files.

**Diagnosis**:
```bash
# Check cleanup report for failures
cat ~/.hermes/digest/runtime/cleanup_report.json | jq '.actions'

# Verify old files still exist
ls -la ~/.hermes/cron/output/ | grep "2026-04"  # Example: April 2026
```

**Fix**:
```bash
# Retry with explicit permissions
sudo chown -R maksim:maxim ~/.hermes/digest/runtime/
sudo chmod -R 755 ~/.hermes/digest/runtime/
```

### Incorrect Retention Calculation

**Symptom**: Files from 10 days ago deleted, files from 20 days ago retained.

**Root Cause**: Timezone mismatch or incorrect date parsing in cleanup script.

**Diagnosis**:
```bash
# Check system timezone
date

# Verify file timestamps match expected retention window
stat ~/.hermes/digest/runtime/*.json 2>/dev/null | grep -E "Modify|Access"
```

**Fix**: Ensure all date calculations use UTC consistently:
```bash
# Use find with explicit mtime (days since epoch)
find /path/to/directory -type f -mtime +14 -print
```

### Date Comparison Methodology (Discovered 2026-05-16)

**Symptom**: Inconsistent retention enforcement due to datetime vs date comparison.

**Root Cause**: Using `datetime` objects instead of `date.date()` objects for comparison.

**Diagnosis**:
```python
# WRONG: datetime comparison (includes time component)
now = datetime(2026, 5, 16, 4, 10, 16)
cutoff = now - timedelta(days=14)
if dt < cutoff:  # May fail if dt.time() > cutoff.time()

# CORRECT: date comparison (ignores time component)
now = datetime(2026, 5, 16)
cutoff = now - timedelta(days=14)
if dt.date() < cutoff.date():  # Always accurate
    delete_file()
```

**Example from 2026-05-16 Run**:
- Current date: `2026-05-16`
- Cutoff (14 days ago): `2026-05-02`
- Oldest pipeline dir: `2026-05-03T153204Z_b77905a8` (13 days old)
- Result: **NO DELETION NEEDED** (compliant)

**Fix**: Always use `.date()` comparison for retention calculations.

### Large Log Files Causing Slow Cleanup

**Symptom**: Cleanup takes >30 minutes due to processing large log files.

**Root Cause**: Not trimming logs before deletion, causing unnecessary I/O.

**Fix**: Always trim large files first:
```bash
# Trim last 4000 lines from large logs
tail -c +$(( $(wc -c < file) - 4000*1024 )) file > /tmp/trimmed.log && mv /tmp/trimmed.log file
```

### Cron Output Directory Cleanup Pattern (Discovered 2026-05-10)

**Symptom**: Old cron output directories accumulate over time, consuming significant disk space (~13MB+).

**Root Cause**: Directories are created per execution but never cleaned up by retention policy.

**Correct Workflow**:
```bash
# Step 1: Find directories older than 7 days (cron outputs)
find ~/.hermes/cron/output -type d -mtime +7 ! -path "*/.git/*" 2>/dev/null | wc -l

# Step 2: Delete old cron output directories
rm -rf ~/.hermes/cron/output/<directory_id>  # Replace with actual IDs found

# Verify cleanup
find ~/.hermes/cron/output -type d -mtime +7 ! -path "*/.git/*" 2>/dev/null | wc -l
```

**Key Finding**: Cron output directories use UUID-like names (e.g., `b4d0f3130956`), not date-based naming. Must find by modification time, then delete each individually or use xargs.

### Pipeline Directory Cleanup Pattern (Discovered 2026-05-10)

**Symptom**: Digest pipeline intermediate directories from older runs accumulate (~72KB+ per directory).

**Root Cause**: Pipeline stages create timestamped directories but old ones are not cleaned up.

**Correct Workflow**:
```bash
# Step 1: Find pipeline directories older than 7 days (excluding nested items/ev_cluster_* subdirs)
find ~/.hermes/digest/runtime/pipeline -type d -mtime +7 ! -path "*/items/*" ! -path "*/ev_cluster_*/*" 2>/dev/null | wc -l

# Step 2: Delete old pipeline directories (batch operation)
rm -rf ~/.hermes/digest/runtime/pipeline/20260501T*  # Replace with actual timestamps found

# Verify cleanup
find ~/.hermes/digest/runtime/pipeline -type d -mtime +7 ! -path "*/items/*" ! -path "*/ev_cluster_*/*" 2>/dev/null | wc -l
```

**Key Finding**: Pipeline directories use ISO8601 timestamp naming (e.g., `20260501T065000Z_177c175a`). Direct deletion by pattern is more efficient than individual xargs.

### Digest Runtime Artifacts Cleanup Pattern (Discovered 2026-05-10)

**Symptom**: Digest runtime JSON/MD files older than 14 days accumulate in digest directory.

**Correct Workflow**:
```bash
# Step 1: Count artifacts older than 14 days
find ~/.hermes/digest -type f \( -name "*.json" -o -name "*.md" \) -mtime +14 2>/dev/null | wc -l

# Step 2: Delete old artifacts (if count > 0)
find ~/.hermes/digest -type f \( -name "*.json" -o -name "*.md" \) -mtime +14 2>/dev/null | xargs rm -f

# Verify cleanup
find ~/.hermes/digest -type f \( -name "*.json" -o -name "*.md" \) -mtime +14 2>/dev/null | wc -l
```

**Key Finding**: Digest runtime artifacts use standard JSON/MD extensions with `-mtime +14` filter. No special naming patterns to match.

### Pipeline Directory Cleanup Pattern (Discovered 2026-06-07)

**Symptom**: Digest pipeline intermediate directories from older runs accumulate (~302 files in single run).

**Key Finding**: Pipeline directories use ISO8601 timestamp naming (e.g., `20260524T024520Z_7319f0e2/`). Direct deletion by pattern is more efficient than individual file deletion.

**Correct Workflow**:
```bash
# Step 1: Find pipeline directories older than 14 days (excluding nested items/ev_cluster_* subdirs)
find ~/.hermes/digest/runtime/pipeline -type d -mtime +14 ! -path "*/items/*" ! -path "*/ev_cluster_*/*" 2>/dev/null | wc -l

# Step 2: Delete old pipeline directories (batch operation by timestamp pattern)
rm -rf ~/.hermes/digest/runtime/pipeline/20260524T*  # Replace with actual timestamps found

# Verify cleanup
find ~/.hermes/digest/runtime/pipeline -type d -mtime +14 ! -path "*/items/*" ! -path "*/ev_cluster_*/*" 2>/dev/null | wc -l
```

**Example from 2026-06-07 Run**:
- Found: 302 files in pipeline directory from 2026-05-24 (14 days old)
- All files deleted successfully
- Includes: event_in.json, event_out.json, final_assessment.json, requirements_compliance.json, stage_event_analyst.json, stage_event_author.json, stage_event_critic.json, stage_event_editor.json, manifest.json

**Critical Observation**: Pipeline directories can contain hundreds of files per run. Batch deletion by timestamp pattern is significantly faster than individual file deletion.

## Reference Scripts

- `scripts/cleanup_digest_artifacts.sh` — Main cleanup script with policy enforcement
- `scripts/verify_retention_policy.py` — Validation script for retention compliance
- `references/retention_policy.md` — Policy documentation and audit trail
- `references/cleanup_commands_2026-05-10.md` — Specific commands discovered during 2026-05-10 cleanup run (cron output UUID pattern, pipeline ISO8601 pattern)
- `references/cleanup_analysis_2026-05-12.md` — Analysis-only scenario documentation: when no files exceed threshold, skill validates compliance without executing deletions
- `references/cleanup_paths_2026-05-14.md` — **CRITICAL**: Actual storage paths discovered (corrected directory structure, log trimming rules, critical state file patterns)
- `references/cleanup_execution_2026-05-16.md` — Pre-run script effectiveness pattern: layered cleanup architecture with validation-only skill run
- `references/cleanup_compliance_2026-05-24.md` — Compliance verification: confirms pre-run script effectiveness and system health after scheduled cleanup
- `references/cleanup_pipeline_pattern_2026-06-07.md` — Pipeline directory cleanup pattern: batch deletion by timestamp for 300+ files per run
- `references/log_trimming_python_2026-06-17.md` — Python-based log trimming methodology (more reliable than bash)
- `references/json_cleanup_pattern_2026-06-17.md` — Optimized JSON file deletion with find -delete for atomic batch operations
- `references/empty_dir_cleanup_2026-06-17.md` — Empty directory cleanup after file deletion

## Execution Pitfall: Analysis vs. Action

**Critical Lesson from Production**: This skill must **execute cleanup operations**, not just analyze what needs to be cleaned.

### Pre-run Script Pattern (Discovered 2026-05-16)

**Critical Observation**: The pre-run script executes cleanup BEFORE the skill validation run.

**Correct Workflow**:
1. Check pre-run script results first
2. If files already cleaned → validate compliance only
3. If files remain → execute deletion AND generate report

### Common Error Pattern

```
❌ WRONG: Only report findings without executing deletion
✅ CORRECT: Execute deletion AND generate cleanup_report.json
```

### Required Actions

When invoked, you MUST:
1. **Actually delete** old files/directories (not just identify them)
2. **Generate `cleanup_report.json`** with accurate counts
3. **Report execution status** in your final response

### Analysis-Only Scenarios

**Critical Pattern**: When NO files exceed the retention threshold, the skill must handle this gracefully:

**Symptom**: Investigation reveals 0 files older than policy threshold (e.g., 14 days).

**Correct Behavior**:
- ✅ **DO NOT** execute unnecessary deletions
- ✅ **DO** generate accurate compliance report confirming system health
- ✅ **DO** document why no cleanup was needed
- ✅ **DO** confirm pre-run script effectiveness if applicable

**Example from 2026-05-12 Run**:
```
Pre-run script removed: 152 files
Files > 14 days old: 0 (after pre-run)
System status: COMPLIANT
Action taken: None (no cleanup needed)
```

**Key Insight**: Layered cleanup strategy with pre-run script + skill analysis prevents accumulation at retention boundary. Skill validates compliance rather than re-doing work already done.

### Cron Job Integration

The cleanup script is designed to be run automatically by cron at 06:30 and 18:30 UTC:

```bash
# Add to crontab (edit with crontab -e)
0 6,18 * * * /bin/bash ~/.hermes/skills/workflows/digest-retention-cleanup/scripts/cleanup_digest_artifacts.sh >> ~/.hermes/logs/cleanup.log 2>&1
```

### Manual Execution

For immediate cleanup on user request:

```bash
# Dry run (preview what will be deleted)
./scripts/cleanup_digest_artifacts.sh --dry-run

# Actual cleanup
./scripts/cleanup_digest_artifacts.sh
```

**Never return `[SILENT]` for cleanup tasks** — always provide the cleanup report as your response content.

## Subagent Execution Policy

For large-scale cleanup operations (>100 files), use parallel subagents:

```python
delegate_task(
  tasks=[
    {
      "goal": "Очистить ~/.hermes/cron/output/ файлы старше 14 дней",
      "context": "Сохраняй только критические файлы. Генерируй отчёт cleanup_report.json.",
      "toolsets": ["file"],
      "role": "leaf"
    },
    {
      "goal": "Очистить ~/.hermes/digest/runtime/digest_runs/ логи старше 14 дней",
      "context": "Поддерживай только последние 2 недели логов для отладки.",
      "toolsets": ["file"],
      "role": "leaf"
    },
    {
      "goal": "Очистить ~/.hermes/digest/runtime/pipeline/ промежуточные данные старше 14 дней",
      "context": "Промежуточные данные можно удалять без резервного копирования.",
      "toolsets": ["file"],
      "role": "leaf"
    }
  ]
)
```

## Validation Contract

Before finalizing cleanup:

- Confirm retention policy matches `config.yaml` values
- Confirm no critical state files were deleted
- Confirm cleanup report was generated with accurate counts
- Confirm old artifacts are actually removed (spot-check a few paths)
- Confirm digest pipeline can start fresh after cleanup

## Output Contract

Return format for cron delivery:

```
[CLEANUP REPORT]
================
Generated: 2026-05-08T04:19:00Z

Policy Applied:
- Cron output retention: 14 days
- Digest runtime retention: 14 days
- Log trimming: last 4000 lines

Actions Taken:
- Removed cron output files: <N>
- Removed digest runtime files: <N>
- Trimmed log files: <N>

Status: SUCCESS/FAILED
```

**For scheduled cron runs**: Put primary content directly in response (system handles delivery).

**For manual runs**: Include detailed breakdown of what was deleted and why.