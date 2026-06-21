#!/usr/bin/env python3
"""
digest_health_check.py — Quick health check for military digest pipeline.

Usage:
    python digest_health_check.py [--verbose] [--check <stage>]

Stages to check:
    all, collection, orchestration, assembly, editorial, telegram, email, dependencies
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys
from datetime import datetime, timezone
from pathlib import Path


# Configuration
HERMES_HOME = Path(os.environ.get("HERMES_HOME", "/home/maksim/.hermes"))
DIGEST_ROOT = HERMES_HOME / "digest"
RUNTIME_DIR = DIGEST_ROOT / "runtime"

# Dependencies to check
DEPENDENCIES = {
    "lmstudio": {"port": 1234, "host": "192.168.2.107", "description": "LMStudio (Qwen 3.5 9B)"},
    "embedding_proxy": {"port": 8092, "host": "192.168.2.107", "description": "Embedding proxy (mxbai-embed-large-v1)"},
}

# Telegram config
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = "-1002470465572"


def check_port(host: str, port: int) -> bool:
    """Check if TCP port is open."""
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(2)
        result = sock.connect_ex((host, port))
        sock.close()
        return result == 0
    except Exception:
        return False


def check_file_exists(path: Path) -> bool:
    """Check if file exists."""
    return path.exists()


def check_directory_exists(path: Path) -> bool:
    """Check if directory exists."""
    return path.exists() and path.is_dir()


def check_latest_evidence_table() -> dict:
    """Check evidence table from latest collection run."""
    evidence_path = RUNTIME_DIR / "evidence_table_latest.json"
    
    if not check_file_exists(evidence_path):
        return {"status": "missing", "message": "No evidence table found (collection not run yet)"}
    
    try:
        with open(evidence_path, encoding="utf-8") as f:
            data = json.load(f)
        
        if isinstance(data, list):
            count = len(data)
            return {
                "status": "ok",
                "message": f"Found {count} events in evidence table",
                "details": {"event_count": count},
            }
        else:
            return {"status": "error", "message": "Invalid evidence table format"}
    except json.JSONDecodeError as e:
        return {"status": "error", "message": f"JSON parse error: {e}"}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def check_latest_assessments() -> dict:
    """Check latest assessments from orchestrator."""
    assessments_path = RUNTIME_DIR / "news_assessments_latest.json"
    
    if not check_file_exists(assessments_path):
        return {"status": "missing", "message": "No assessments found (orchestrator not run yet)"}
    
    try:
        with open(assessments_path, encoding="utf-8") as f:
            data = json.load(f)
        
        if isinstance(data, dict) and "assessments" in data:
            count = len(data["assessments"])
            return {
                "status": "ok",
                "message": f"Found {count} assessments",
                "details": {"assessment_count": count},
            }
        else:
            return {"status": "error", "message": "Invalid assessments format"}
    except json.JSONDecodeError as e:
        return {"status": "error", "message": f"JSON parse error: {e}"}


def check_telegram_connection() -> dict:
    """Check Telegram bot connection."""
    if not TELEGRAM_BOT_TOKEN:
        return {
            "status": "warning",
            "message": "TELEGRAM_BOT_TOKEN not set in environment",
        }
    
    # Try to get me (basic connectivity test)
    import urllib.request
    
    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/getMe"
        req = urllib.request.Request(url, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as response:
            data = json.loads(response.read().decode("utf-8"))
        
        return {
            "status": "ok",
            "message": f"Telegram bot connected (user_id={data.get('result', {}).get('id')})",
            "details": {"bot_user_id": data.get("result", {}).get("id")},
        }
    except Exception as e:
        return {
            "status": "error",
            "message": f"Telegram connection failed: {e}",
        }


def check_email_outbox() -> dict:
    """Check email outbox queue status."""
    pending_dir = RUNTIME_DIR / "email_outbox" / "pending"
    
    if not check_directory_exists(pending_dir):
        return {"status": "missing", "message": "Email outbox directory not found"}
    
    pending_files = list(pending_dir.glob("*.eml")) + list(pending_dir.glob("*.meta.json"))
    
    if pending_files:
        return {
            "status": "warning",
            "message": f"Email queue has {len(pending_files)} pending items",
            "details": {"pending_count": len(pending_files)},
        }
    
    return {
        "status": "ok",
        "message": "Email outbox is empty (ready for delivery)",
    }


def check_dependencies() -> dict:
    """Check critical dependencies."""
    results = {}
    
    for name, config in DEPENDENCIES.items():
        if check_port(config["host"], config["port"]):
            results[name] = {"status": "ok", "message": f"{config['description']} is running"}
        else:
            results[name] = {
                "status": "error",
                "message": f"{config['description']} not responding on port {config['port']}",
            }
    
    return {"overall": "ok" if all(r["status"] == "ok" for r in results.values()) else "error", "details": results}


def check_pipeline_locks() -> dict:
    """Check for stale pipeline locks."""
    locks_dir = RUNTIME_DIR / "locks"
    
    if not check_directory_exists(locks_dir):
        return {"status": "ok", "message": "No locks directory (no active pipelines)"}
    
    stale_locks = []
    now = datetime.now(timezone.utc)
    
    for lock_file in locks_dir.glob("*.lock"):
        try:
            mtime = datetime.fromtimestamp(lock_file.stat().st_mtime, timezone.utc)
            age_hours = (now - mtime).total_seconds() / 3600
            
            if age_hours > 24:
                stale_locks.append({
                    "file": lock_file.name,
                    "age_hours": round(age_hours, 1),
                })
        except Exception:
            pass
    
    if stale_locks:
        return {
            "status": "warning",
            "message": f"Found {len(stale_locks)} stale lock file(s)",
            "details": stale_locks,
        }
    
    return {"status": "ok", "message": "No stale locks found"}


def run_checks(check_type: str = "all", verbose: bool = False) -> dict:
    """Run health checks."""
    results = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "checks": {},
        "summary": {"total": 0, "ok": 0, "warnings": 0, "errors": 0},
    }
    
    check_functions = {
        "dependencies": check_dependencies,
        "collection": check_latest_evidence_table,
        "orchestration": check_latest_assessments,
        "telegram": check_telegram_connection,
        "email": check_email_outbox,
        "locks": check_pipeline_locks,
    }
    
    if check_type == "all":
        checks_to_run = list(check_functions.keys())
    else:
        checks_to_run = [check_type]
    
    for check_name in checks_to_run:
        if check_name not in check_functions:
            continue
        
        results["checks"][check_name] = check_functions[check_name]()
        results["summary"]["total"] += 1
        
        status = results["checks"][check_name]["status"]
        if status == "ok":
            results["summary"]["ok"] += 1
        elif status == "warning":
            results["summary"]["warnings"] += 1
        else:
            results["summary"]["errors"] += 1
        
        if verbose or status != "ok":
            print(f"[{status.upper()}] {check_name}: {results['checks'][check_name]['message']}")
    
    return results


def print_results(results: dict) -> int:
    """Print results and return exit code."""
    print("\n" + "=" * 60)
    print("MILITARY DIGEST PIPELINE HEALTH CHECK")
    print("=" * 60)
    print(f"Timestamp: {results['timestamp']}")
    print("-" * 60)
    
    summary = results["summary"]
    print(f"\nSummary: {summary['ok']}/{summary['total']} checks passed")
    if summary["warnings"] > 0:
        print(f"Warnings: {summary['warnings']}")
    if summary["errors"] > 0:
        print(f"Errors: {summary['errors']}")
    
    print("\nDetails:")
    for check_name, result in results["checks"].items():
        status_icon = {"ok": "✓", "warning": "⚠", "error": "✗"}.get(result["status"], "?")
        print(f"  {status_icon} {check_name}: {result['message']}")
    
    print("=" * 60)
    
    return 0 if summary["errors"] == 0 else 1


def main():
    parser = argparse.ArgumentParser(description="Military digest pipeline health check")
    parser.add_argument("--verbose", "-v", action="store_true", help="Verbose output")
    parser.add_argument("--check", choices=["all", "dependencies", "collection", "orchestration", "telegram", "email", "locks"], default="all", help="Check type")
    
    args = parser.parse_args()
    
    results = run_checks(check_type=args.check, verbose=args.verbose)
    exit_code = print_results(results)
    
    sys.exit(exit_code)


if __name__ == "__main__":
    main()