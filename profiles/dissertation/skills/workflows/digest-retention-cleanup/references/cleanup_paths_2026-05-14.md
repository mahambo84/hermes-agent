# Cleanup Paths and Structure Discovery (2026-05-14)

## Critical Finding: Actual Storage Locations

During cleanup operation on 2026-05-14, discovered that digest runtime artifacts are stored in a **different location** than documented in the skill.

### Correct Directory Structure

```
~/.hermes/
├── digest/
│   ├── runtime/                    # ← PRIMARY: All digest runtime artifacts
│   │   ├── pipeline/               # Pipeline execution directories
│   │   │   └── 2026MMDDTHHMMSSZ_<hash>/
│   │   │       ├── manifest.json
│   │   │       ├── queue.jsonl
│   │   │       └── items/ev_cluster_*/
│   │   ├── *_latest.json           # Latest state snapshots
│   │   ├── *.session               # Telegram MTProto sessions
│   │   ├── vector_index.duckdb     # Vector database
│   │   ├── embeddings_latest.parquet
│   │   └── events_latest.parquet
│   ├── prompts/                    # Prompt templates (NOT deleted)
│   └── scripts/                    # Pipeline scripts (NOT deleted)
├── logs/                           # ← SEPARATE: Log files only
│   ├── agent.log                   # Main agent log (trimmed to 4000 lines)
│   ├── errors.log
│   ├── gateway.log
│   └── curator/YYYYMMDD-HHMMSS/    # Curator execution reports
└── ...
```

### Incorrect Paths (DO NOT USE)

The following paths were **incorrectly documented** in the skill and should be removed:

- ❌ `~/.hermes/cron/output/` — Does not exist for digest artifacts
- ❌ `~/.hermes/digest/runtime/digest_runs/` — Does not exist (artifacts directly in `runtime/`)
- ❌ `~/.hermes/digest/output/` — Not used for runtime state

## File Naming Patterns

### Pipeline Directories

```
20260513T204905Z_bfe65684/     # ISO8601 timestamp + hash
20260512T153428Z_6df98eb2/
20260510T040130Z_0422265a/
```

**Pattern**: `YYYYMMDDTHHMMSSZ_<hash>`

### Items Subdirectories

Within each pipeline directory:
```
items/ev_cluster_25/            # Event cluster IDs
items/ev_cluster_22/
items/ev_cluster_1/
```

## Retention Policy Enforcement (14 Days)

### Files to Delete (> 14 days old)

All files in `~/.hermes/digest/runtime/` older than 14 days:
- Pipeline directories and contents
- JSON state files (except `*_latest.json`)
- Parquet embeddings/events
- Log files within pipeline directories

### Files to Preserve (< 14 days old OR critical)

**Always preserve**:
- `*_latest.json` files (agent_registry, source_inventory, evidence_table, etc.)
- `*.session` files in `tg_sessions/`
- `.duckdb` vector database files
- Files modified within last 24 hours

### Log File Trimming

For large log files in `~/.hermes/logs/`:
- **Threshold**: Trim to last 4000 lines
- **Command**: See "Log Files Trimming Rules" in main skill
- **Files affected**: `agent.log`, `errors.log`, `gateway.log` (when > 4000 lines)

## Verification Commands

### Check Current Structure

```bash
# List all directories in runtime
find ~/.hermes/digest/runtime -type d | head -30

# Count pipeline directories
find ~/.hermes/digest/runtime/pipeline -type d | wc -l

# Find files older than 14 days
find ~/.hermes/digest/runtime -type f -mtime +14 | wc -l
```

### Verify Cleanup Compliance

```bash
# Check for files exceeding retention
find ~/.hermes/digest/runtime -type f ! -name "*_latest.json" \
    ! -path "*/tg_sessions/*" ! -name "*.duckdb" \
    -mtime +14 2>/dev/null | wc -l

# Should return 0 if compliant
```

## Lessons Learned

### 1. Always Verify Actual Paths Before Cleanup

**Before**: Assumed paths from documentation
**After**: Verified with `find` and directory listing

**Action**: Add pre-cleanup verification step to always check:
```bash
ls -la ~/.hermes/digest/runtime/
find ~/.hermes/digest/runtime -type d | head -20
```

### 2. Separate Log Files from Digest Artifacts

Logs are stored in `~/.hermes/logs/`, NOT in digest directory.
- Logs: trimmed to 4000 lines, not deleted entirely
- Digest artifacts: deleted if > 14 days old

### 3. Critical State Files Use `_latest` Suffix

Files like `agent_registry_latest.json` are runtime state and must never be deleted.
- Pattern: `*_latest.json` = critical state
- These files should be preserved indefinitely (or at least beyond retention period)

## Related Skills

- `military-digest-workflow` — Main digest pipeline execution
- `orchestrate-rbr` — Full research->build->review cycle orchestration

---

**Discovery Date**: 2026-05-14  
**Verified By**: Cleanup operation execution  
**Status**: ✅ Corrected in skill `digest-retention-cleanup`
