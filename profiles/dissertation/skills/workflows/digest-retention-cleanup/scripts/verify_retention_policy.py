#!/usr/bin/env python3
"""
verify_retention_policy.py — Validation script for retention policy compliance

Usage: python verify_retention_policy.py [--config]

This script validates that the cleanup operation followed the retention policy correctly.
"""

import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path


def load_config():
    """Load retention policy from config.yaml."""
    config_path = Path.home() / ".hermes" / "config.yaml"
    
    if not config_path.exists():
        print(f"Warning: Config file not found at {config_path}")
        return {
            "cron_output_retention_days": 14,
            "digest_runtime_retention_days": 14,
            "logs_trim_last_lines": 4000
        }
    
    # Simple YAML parsing (no external dependencies)
    config = {}
    with open(config_path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            if ':' in line and not line.startswith(' '):
                key, value = line.split(':', 1)
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                try:
                    config[key] = int(value)
                except ValueError:
                    config[key] = value
    
    return {
        "cron_output_retention_days": config.get("cron_output_retention_days", 14),
        "digest_runtime_retention_days": config.get("digest_runtime_retention_days", 14),
        "logs_trim_last_lines": config.get("logs_trim_last_lines", 4000)
    }


def check_critical_files_preserved():
    """Verify that critical state files were not deleted."""
    critical_files = [
        Path.home() / ".hermes" / "digest" / "runtime" / "agent_registry_latest.json",
        Path.home() / ".hermes" / "digest" / "runtime" / "source_inventory_latest.json",
        Path.home() / ".hermes" / "digest" / "runtime" / "evidence_table_latest.json",
    ]
    
    issues = []
    for file_path in critical_files:
        if not file_path.exists():
            issues.append(f"CRITICAL: Missing state file: {file_path}")
    
    return issues


def check_cleanup_report_exists():
    """Verify cleanup report was generated."""
    report_path = Path.home() / ".hermes" / "digest" / "runtime" / "cleanup_report.json"
    
    if not report_path.exists():
        return ["ERROR: Cleanup report not found"]
    
    try:
        with open(report_path) as f:
            report = json.load(f)
        
        # Validate report structure
        required_keys = ["generated_at", "policy", "actions"]
        for key in required_keys:
            if key not in report:
                return [f"ERROR: Cleanup report missing '{key}' field"]
        
        # Validate policy fields
        policy_fields = ["cron_output_retention_days", "digest_runtime_retention_days", "logs_trim_last_lines"]
        for field in policy_fields:
            if field not in report.get("policy", {}):
                return [f"ERROR: Policy missing '{field}' field"]
        
        # Validate actions fields
        action_fields = ["removed_cron_output_md", "removed_digest_runtime_json", "trimmed_files"]
        for field in action_fields:
            if field not in report.get("actions", {}):
                return [f"ERROR: Actions missing '{field}' field"]
        
        return []
    
    except json.JSONDecodeError as e:
        return [f"ERROR: Invalid JSON in cleanup report: {e}"]


def check_old_artifacts_removed():
    """Verify that old artifacts were actually removed."""
    retention_days = 14
    cutoff_date = datetime.now() - timedelta(days=retention_days)
    
    issues = []
    
    # Check cron output directory
    cron_dir = Path.home() / ".hermes" / "cron" / "output"
    if cron_dir.exists():
        old_dirs = list(cron_dir.glob(f"*.{cutoff_date.strftime('%Y%m%d')}*"))
        if old_dirs:
            issues.append(f"WARNING: Old cron output directories still exist: {len(old_dirs)} found")
    
    # Check digest runs directory
    digest_runs_dir = Path.home() / ".hermes" / "digest" / "runtime" / "digest_runs"
    if digest_runs_dir.exists():
        old_logs = list(digest_runs_dir.glob(f"*.{cutoff_date.strftime('%Y%m%d')}*.log"))
        if old_logs:
            issues.append(f"WARNING: Old digest run logs still exist: {len(old_logs)} found")
    
    return issues


def main():
    """Main validation routine."""
    print("=" * 60)
    print("Digest Retention Policy Validation")
    print("=" * 60)
    
    config = load_config()
    print(f"\nPolicy Configuration:")
    print(f"  - Cron output retention: {config['cron_output_retention_days']} days")
    print(f"  - Digest runtime retention: {config['digest_runtime_retention_days']} days")
    print(f"  - Log trimming: last {config['logs_trim_last_lines']} lines")
    
    all_issues = []
    
    # Check 1: Critical files preserved
    print("\n[1] Checking critical files preservation...")
    issues = check_critical_files_preserved()
    for issue in issues:
        print(f"  {issue}")
        all_issues.append(issue)
    if not issues:
        print("  ✓ All critical files preserved")
    
    # Check 2: Cleanup report exists
    print("\n[2] Checking cleanup report...")
    issues = check_cleanup_report_exists()
    for issue in issues:
        print(f"  {issue}")
        all_issues.append(issue)
    if not issues:
        print("  ✓ Cleanup report valid")
    
    # Check 3: Old artifacts removed
    print("\n[3] Checking old artifact removal...")
    issues = check_old_artifacts_removed()
    for issue in issues:
        print(f"  {issue}")
        all_issues.append(issue)
    if not issues:
        print("  ✓ No old artifacts found")
    
    # Summary
    print("\n" + "=" * 60)
    if all_issues:
        print(f"VALIDATION FAILED: {len(all_issues)} issue(s) found")
        sys.exit(1)
    else:
        print("VALIDATION PASSED: All checks successful")
        sys.exit(0)


if __name__ == "__main__":
    main()