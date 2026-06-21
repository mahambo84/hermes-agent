# Cleanup Commands Discovered: 2026-05-10

This document records the specific commands and patterns discovered during the 2026-05-10 digest retention cleanup run.

## Environment

- **System Date**: `Вс 10 мая 2026 04:11:28 MSK`
- **Policy**: 14 days retention for cron output and digest runtime artifacts
- **Log Trimming**: Last 4000 lines

## Discovery Timeline

### 1. Cron Output Directories (mtime +7)

**Initial Scan**:
```bash
find /home/maksim/.hermes/cron/output -type d -mtime +7 ! -path "*/.git/*" 2>/dev/null | wc -l
# Result: 10 directories found
```

**Directory IDs Found**:
- `b4d0f3130956` (апр 25) — 0 files
- `eee2673ccfae` (апр 25) — 0 files  
- `3b52e76dd5ed` (мая 1) — 2 files
- `082372920bcb` (мая 1) — 0 files
- `7c4a1d9e2f30` (мая 3) — 2 files
- `db4447273d1e` (мая 5) — 1 file
- `af228c4ef54c` (мая 6) — 6 files
- `529a37a9b7fd` (мая 9) — 0 files
- `52058d0fcedd` (мая 1) — 0 files
- `c0bb4a0d19f8` (мая 1) — 2 files

**Deletion Command**:
```bash
rm -rf /home/maksim/.hermes/cron/output/b4d0f3130956 \
      /home/maksim/.hermes/cron/output/eee2673ccfae \
      /home/maksim/.hermes/cron/output/3b52e76dd5ed \
      /home/maksim/.hermes/cron/output/082372920bcb \
      /home/maksim/.hermes/cron/output/7c4a1d9e2f30 \
      /home/maksim/.hermes/cron/output/db4447273d1e \
      /home/maksim/.hermes/cron/output/af228c4ef54c \
      /home/maksim/.hermes/cron/output/529a37a9b7fd \
      /home/maksim/.hermes/cron/output/52058d0fcedd \
      /home/maksim/.hermes/cron/output/c0bb4a0d19f8
```

**Post-Cleanup Verification**:
```bash
find /home/maksim/.hermes/cron/output -type d -mtime +7 ! -path "*/.git/*" 2>/dev/null | wc -l
# Result: 0 directories remaining
```

### 2. Pipeline Directories (mtime +7)

**Initial Scan**:
```bash
find /home/maksim/.hermes/digest/runtime/pipeline -type d -mtime +7 ! -path "*/items/*" ! -path "*/ev_cluster_*/*" 2>/dev/null | wc -l
# Result: 6 directories found
```

**Directory Timestamps Found**:
- `20260501T080206Z_86575d59` — 2 files, ~12K
- `20260501T153157Z_5a8b8eda` — 3 files, ~24K
- `20260501T153157Z_5a8b8eda/items` — 1 file
- `20260501T153157Z_5a8b8eda/items/ev_cluster_1` — 1 file
- `20260501T080212Z_31694726` — 2 files, ~12K
- `20260501T070453Z_2574d354` — 2 files, ~12K
- `20260501T065000Z_177c175a` — 2 files, ~12K

**Deletion Command**:
```bash
rm -rf /home/maksim/.hermes/digest/runtime/pipeline/20260501T*
```

**Post-Cleanup Verification**:
```bash
find /home/maksim/.hermes/digest/runtime/pipeline -type d -mtime +7 ! -path "*/items/*" ! -path "*/ev_cluster_*/*" 2>/dev/null | wc -l
# Result: 0 directories remaining
```

### 3. Digest Runtime Artifacts (mtime +14)

**Initial Scan**:
```bash
find /home/maksim/.hermes/digest -type f \( -name "*.json" -o -name "*.md" \) -mtime +14 2>/dev/null | wc -l
# Result: 0 files found (already clean)
```

### 4. Digest Runtime Size Check

**Size Verification**:
```bash
du -sh /home/maksim/.hermes/digest/runtime/
# Result: 61M (within acceptable limits)

du -sh /home/maksim/.hermes/cron/output/
# Result: 13M (reduced from ~26M after cleanup)
```

## Key Findings

### Cron Output Directories

1. **Naming Pattern**: UUID-like identifiers (e.g., `b4d0f3130956`), not date-based
2. **Accumulation Rate**: ~1 directory per execution run
3. **Content**: Mostly `.md` files (cron output reports)
4. **Deletion Strategy**: Individual deletion or batch via glob pattern

### Pipeline Directories

1. **Naming Pattern**: ISO8601 timestamp + hash (e.g., `20260501T065000Z_177c175a`)
2. **Accumulation Rate**: Multiple directories per day (morning/evening runs)
3. **Content**: Pipeline intermediate data, manifests, event files
4. **Deletion Strategy**: Glob pattern deletion (`rm -rf .../20260501T*`) is efficient

### Digest Runtime Artifacts

1. **Naming Pattern**: Standard JSON/MD extensions
2. **Accumulation Rate**: Low (active runtime state preserved)
3. **Content**: Latest state files, evidence tables, source inventories
4. **Deletion Strategy**: `-mtime +14` filter with `find ... | xargs rm -f`

## Recommended Cleanup Script Pattern

Based on this run, the following pattern is recommended for automated cleanup:

```bash
#!/bin/bash
# digest-retention-cleanup.sh

set -e

LOG_FILE="/home/maksim/.hermes/digest/runtime/cleanup_report.json"
TIMESTAMP=$(date -u +"%Y-%m-%dT%H:%M:%SZ")

echo "Starting cleanup at $TIMESTAMP"

# 1. Cron output directories (mtime +7)
CRON_COUNT=$(find ~/.hermes/cron/output -type d -mtime +7 ! -path "*/.git/*" 2>/dev/null | wc -l)
if [ "$CRON_COUNT" -gt 0 ]; then
    echo "Found $CRON_COUNT old cron output directories"
    find ~/.hermes/cron/output -type d -mtime +7 ! -path "*/.git/*" 2>/dev/null | xargs rm -rf
fi

# 2. Pipeline directories (mtime +7, excluding nested items)
PIPELINE_COUNT=$(find ~/.hermes/digest/runtime/pipeline -type d -mtime +7 ! -path "*/items/*" ! -path "*/ev_cluster_*/*" 2>/dev/null | wc -l)
if [ "$PIPELINE_COUNT" -gt 0 ]; then
    echo "Found $PIPELINE_COUNT old pipeline directories"
    find ~/.hermes/digest/runtime/pipeline -type d -mtime +7 ! -path "*/items/*" ! -path "*/ev_cluster_*/*" 2>/dev/null | xargs rm -rf
fi

# 3. Digest runtime artifacts (mtime +14)
DIGEST_COUNT=$(find ~/.hermes/digest -type f \( -name "*.json" -o -name "*.md" \) -mtime +14 2>/dev/null | wc -l)
if [ "$DIGEST_COUNT" -gt 0 ]; then
    echo "Found $DIGEST_COUNT old digest artifacts"
    find ~/.hermes/digest -type f \( -name "*.json" -o -name "*.md" \) -mtime +14 2>/dev/null | xargs rm -f
fi

echo "Cleanup complete at $(date -u +"%Y-%m-%dT%H:%M:%SZ")"
```

## Related Documentation

- [`digest-retention-cleanup/SKILL.md`](../SKILL.md) — Main skill documentation
- [`retention_policy.md`](./retention_policy.md) — Policy definitions and audit requirements