# Digest Retention Policy Documentation

## Overview

This document defines the retention and cleanup policy for military digest artifacts and cron outputs in the Hermes system.

## Retention Periods

| Artifact Type | Retention Period | Location |
|---------------|------------------|----------|
| Cron output files | 14 days | `~/.hermes/cron/output/` |
| Digest runtime logs | 14 days | `~/.hermes/digest/runtime/digest_runs/` |
| Pipeline intermediate data | 14 days | `~/.hermes/digest/runtime/pipeline/` |
| Digest output files | 14 days | `~/.hermes/digest/output/` |

## Cleanup Triggers

### Automatic (Scheduled)
- Daily at 06:30 UTC
- Daily at 18:30 UTC

### Manual
- User request for storage optimization
- Disk space warnings (>80% usage)
- Audit requirement for compliance

## Critical Files to Preserve

**Never delete these files regardless of age:**

```
~/.hermes/digest/runtime/agent_registry_latest.json
~/.hermes/digest/runtime/source_inventory_latest.json
~/.hermes/digest/runtime/evidence_table_latest.json
~/.hermes/digest/runtime/tg_sessions/*.session
```

## Log Trimming Policy

Large log files (>10MB) should be trimmed to retain only the last 4000 lines before deletion. This preserves recent debugging information while reducing storage footprint.

### Trimming Command

```bash
# Trim last 4000 lines from a log file
LOG_FILE="~/.hermes/digest/runtime/embedding_proxy.log"
LINES_TO_KEEP=4000
TOTAL_LINES=$(wc -l < "$LOG_FILE")
LINES_TO_REMOVE=$((TOTAL_LINES - LINES_TO_KEEP))

if [ $LINES_TO_REMOVE -gt 0 ]; then
    head -n $LINES_TO_KEEP "$LOG_FILE" > "${LOG_FILE}.trimmed"
    mv "${LOG_FILE}.trimmed" "$LOG_FILE"
fi
```

## Audit Trail

All cleanup operations must generate a JSON report at:
`~/.hermes/digest/runtime/cleanup_report.json`

### Report Schema

```json
{
  "generated_at": "2026-05-08T04:19:00Z",
  "policy": {
    "cron_output_retention_days": 14,
    "digest_runtime_retention_days": 14,
    "logs_trim_last_lines": 4000
  },
  "actions": {
    "removed_cron_output_md": 0,
    "removed_digest_runtime_json": 0,
    "trimmed_files": []
  }
}
```

## Compliance Checklist

- [ ] Retention period matches `config.yaml` values
- [ ] Critical state files preserved
- [ ] Cleanup report generated
- [ ] No permission errors during deletion
- [ ] Old artifacts verified as removed

## Related Documentation

- [`military-digest`](../military-digest/SKILL.md) — Main digest workflow
- `digest/scripts/run_digest_pipeline.py` — Pipeline execution