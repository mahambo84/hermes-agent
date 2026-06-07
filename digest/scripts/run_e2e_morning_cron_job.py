#!/usr/bin/env python3
"""Полный E2E прогон Military Digest 05:30: run_job + доставка как в cron tick."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

HERMES = Path(os.environ.get("HERMES_HOME", "/home/maksim/.hermes"))
AGENT = HERMES / "hermes-agent"
sys.path.insert(0, str(AGENT))
os.chdir(HERMES)

JOB_ID = os.environ.get("DIGEST_E2E_JOB_ID", "80e6e9a1e0ba")


def main() -> int:
    from cron.jobs import load_jobs, mark_job_run
    from cron.scheduler import SILENT_MARKER, _deliver_result, run_job, save_job_output

    jobs = load_jobs()
    job = next((j for j in jobs if j.get("id") == JOB_ID), None)
    if not job:
        print(f"## E2E_FAILED job_not_found id={JOB_ID}", flush=True)
        return 2

    print(f"## E2E_START job={job.get('name')} id={JOB_ID}", flush=True)
    success, output, final_response, error = run_job(job)
    print(f"## E2E_RUN_JOB success={success} error={error!r}", flush=True)
    if final_response == "__HERMES_DIGEST_REGION_BLOCKS__":
        print("## E2E_RUN_JOB delivery_marker=region_blocks", flush=True)
    elif final_response:
        print(f"## E2E_RUN_JOB response_chars={len(final_response)}", flush=True)

    output_file = save_job_output(job["id"], output)
    print(f"## E2E_OUTPUT saved={output_file}", flush=True)

    delivery_error = None
    deliver_content = (
        final_response if success else f"⚠️ Cron job '{job.get('name', job['id'])}' failed:\n{error}"
    )
    should_deliver = bool(deliver_content)
    if should_deliver and success and SILENT_MARKER in (deliver_content or "").strip().upper():
        should_deliver = False

    if should_deliver:
        try:
            from cron.digest_publish import (
                REGION_BLOCKS_DELIVERY_MARKER,
                agent_output_unsafe_for_channel,
                format_delivery_text,
                is_military_digest_publish_job,
                looks_like_digest_text,
                try_deliver_fresh_digest_for_job,
            )

            sources_msg = None
            if success and is_military_digest_publish_job(job):
                delivery_error, delivered = try_deliver_fresh_digest_for_job(job)
                if delivered:
                    print("## E2E_DELIVERED ok=True via try_deliver_fresh_digest", flush=True)
                    should_deliver = False
                elif deliver_content == REGION_BLOCKS_DELIVERY_MARKER:
                    should_deliver = False
                elif looks_like_digest_text(deliver_content):
                    if agent_output_unsafe_for_channel(deliver_content):
                        delivery_error = delivery_error or "agent_output_unsafe_skipped"
                        should_deliver = False
                    else:
                        deliver_content, sources_msg = format_delivery_text(deliver_content)
            if should_deliver:
                delivery_error = _deliver_result(job, deliver_content)
            if sources_msg and not delivery_error:
                src_err = _deliver_result(job, sources_msg)
                if src_err:
                    delivery_error = f"{delivery_error or ''}; sources: {src_err}".strip("; ")
        except Exception as exc:
            delivery_error = str(exc)
            print(f"## E2E_DELIVERY_EXCEPTION {exc}", flush=True)

    if success and not final_response:
        success = False
        error = "Agent completed but produced empty response"

    if success and delivery_error:
        from cron.digest_publish import is_military_digest_publish_job

        if is_military_digest_publish_job(job):
            success = False
            error = delivery_error

    mark_job_run(job["id"], success, error, delivery_error=delivery_error)
    print(
        f"## E2E_COMPLETE success={success} delivery_error={delivery_error!r}",
        flush=True,
    )
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
