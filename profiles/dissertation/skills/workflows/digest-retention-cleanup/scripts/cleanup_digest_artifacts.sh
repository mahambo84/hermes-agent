#!/bin/bash
# digest-retention-cleanup.sh — Автоматическая очистка артефактов дайджеста по политике хранения (14 дней)
# 
# Usage: ./cleanup_digest_artifacts.sh [--dry-run]
#
# This script enforces the 14-day retention policy for military digest artifacts.

set -euo pipefail

# Configuration
RETENTION_DAYS=14
LOGS_TO_KEEP_LINES=4000
REPORT_FILE="$HOME/.hermes/digest/runtime/cleanup_report.json"
DRY_RUN=false

# Parse arguments
while [[ $# -gt 0 ]]; do
    case $1 in
        --dry-run)
            DRY_RUN=true
            shift
            ;;
        *)
            echo "Unknown option: $1"
            exit 1
            ;;
    esac
done

# Get current timestamp
CURRENT_TIMESTAMP=$(date -u +"%Y-%m-%dT%H:%M:%SZ")

# Initialize counters
CRON_OUTPUT_REMOVED=0
DIGEST_RUNTIME_REMOVED=0
TRIMMED_FILES=()

log() {
    echo "[$(date '+%H:%M:%S')] $1"
}

trim_large_file() {
    local file="$1"
    local size=$(stat -c%s "$file" 2>/dev/null || echo 0)
    
    if [ "$size" -gt 10485760 ]; then  # >10MB
        local line_count=$(wc -l < "$file")
        local lines_to_keep=$LOGS_TO_KEEP_LINES
        local lines_to_remove=$((line_count - lines_to_keep))
        
        if [ $lines_to_remove -gt 0 ]; then
            log "Trimming $file: removing $lines_to_remove lines"
            
            if [ "$DRY_RUN" = true ]; then
                TRIMMED_FILES+=("$(basename "$file") [dry-run]")
            else
                head -n $lines_to_keep "$file" > "${file}.trimmed.tmp"
                mv "${file}.trimmed.tmp" "$file"
                TRIMMED_FILES+=("$(basename "$file")")
            fi
        fi
    fi
}

cleanup_cron_output() {
    log "Cleaning cron output directory..."
    
    local dir="$HOME/.hermes/cron/output"
    
    if [ ! -d "$dir" ]; then
        log "Directory not found: $dir"
        return 0
    fi
    
    # Find and remove directories older than retention period
    while IFS= read -r old_dir; do
        log "Removing old cron output: $old_dir"
        
        if [ "$DRY_RUN" = true ]; then
            echo "[dry-run] Would remove: $old_dir"
            ((CRON_OUTPUT_REMOVED++)) || true
        else
            rm -rf "$old_dir"
            ((CRON_OUTPUT_REMOVED++)) || true
        fi
    done < <(find "$dir" -mindepth 1 -maxdepth 1 -type d -mtime +$RETENTION_DAYS 2>/dev/null | sort)
}

cleanup_digest_runs() {
    log "Cleaning digest runs directory..."
    
    local dir="$HOME/.hermes/digest/runtime/digest_runs"
    
    if [ ! -d "$dir" ]; then
        log "Directory not found: $dir"
        return 0
    fi
    
    # Find and remove log files older than retention period
    while IFS= read -r old_file; do
        log "Removing old digest run log: $old_file"
        
        if [ "$DRY_RUN" = true ]; then
            echo "[dry-run] Would remove: $old_file"
            ((DIGEST_RUNTIME_REMOVED++)) || true
        else
            rm -f "$old_file"
            ((DIGEST_RUNTIME_REMOVED++)) || true
        fi
    done < <(find "$dir" -maxdepth 1 -type f -name "*.log" -mtime +$RETENTION_DAYS 2>/dev/null | sort)
}

cleanup_pipeline_artifacts() {
    log "Cleaning pipeline artifacts directory..."
    
    local dir="$HOME/.hermes/digest/runtime/pipeline"
    
    if [ ! -d "$dir" ]; then
        log "Directory not found: $dir"
        return 0
    fi
    
    # Find and remove directories older than retention period
    while IFS= read -r old_dir; do
        log "Removing old pipeline artifact: $old_dir"
        
        if [ "$DRY_RUN" = true ]; then
            echo "[dry-run] Would remove: $old_dir"
            ((DIGEST_RUNTIME_REMOVED++)) || true
        else
            rm -rf "$old_dir"
            ((DIGEST_RUNTIME_REMOVED++)) || true
        fi
    done < <(find "$dir" -mindepth 1 -maxdepth 1 -type d -mtime +$RETENTION_DAYS 2>/dev/null | sort)
}

cleanup_digest_output() {
    log "Cleaning digest output directory..."
    
    local dir="$HOME/.hermes/digest/output"
    
    if [ ! -d "$dir" ]; then
        log "Directory not found: $dir"
        return 0
    fi
    
    # Find and remove files older than retention period
    while IFS= read -r old_file; do
        log "Removing old digest output: $old_file"
        
        if [ "$DRY_RUN" = true ]; then
            echo "[dry-run] Would remove: $old_file"
            ((DIGEST_RUNTIME_REMOVED++)) || true
        else
            rm -f "$old_file"
            ((DIGEST_RUNTIME_REMOVED++)) || true
        fi
    done < <(find "$dir" -maxdepth 1 -type f -mtime +$RETENTION_DAYS 2>/dev/null | sort)
}

generate_report() {
    log "Generating cleanup report..."
    
    # Build trimmed_files JSON array
    local trimmed_json="[]"
    if [ ${#TRIMMED_FILES[@]} -gt 0 ]; then
        trimmed_json=$(printf '%s\n' "${TRIMMED_FILES[@]}" | jq -R . | jq -s .)
    fi
    
    # Generate report
    cat > "$REPORT_FILE" << EOF
{
  "generated_at": "$CURRENT_TIMESTAMP",
  "policy": {
    "cron_output_retention_days": $RETENTION_DAYS,
    "digest_runtime_retention_days": $RETENTION_DAYS,
    "logs_trim_last_lines": $LOGS_TO_KEEP_LINES
  },
  "actions": {
    "removed_cron_output_md": $CRON_OUTPUT_REMOVED,
    "removed_digest_runtime_json": $DIGEST_RUNTIME_REMOVED,
    "trimmed_files": $trimmed_json
  }
}
EOF
    
    log "Report saved to: $REPORT_FILE"
}

main() {
    log "Starting digest retention cleanup..."
    log "Retention period: $RETENTION_DAYS days"
    log "Dry run mode: $DRY_RUN"
    
    # Check for running processes before deletion
    if ! kill -0 "$(pgrep -f 'digest_pipeline' 2>/dev/null || echo '')" 2>/dev/null; then
        log "Warning: No digest pipeline process detected. Proceeding with caution."
    fi
    
    cleanup_cron_output
    cleanup_digest_runs
    cleanup_pipeline_artifacts
    cleanup_digest_output
    
    # Trim large log files in runtime directory
    log "Checking for large log files to trim..."
    while IFS= read -r large_log; do
        if [ -n "$large_log" ]; then
            trim_large_file "$large_log"
        fi
    done < <(find "$HOME/.hermes/digest/runtime" -maxdepth 1 -type f -name "*.log" -size +10M 2>/dev/null)
    
    generate_report
    
    log "Cleanup complete!"
    log "Summary:"
    log "  - Cron output files removed: $CRON_OUTPUT_REMOVED"
    log "  - Digest runtime files removed: $DIGEST_RUNTIME_REMOVED"
    log "  - Log files trimmed: ${#TRIMMED_FILES[@]}"
}

main "$@"