---
name: military-digest-publish
description: Финальная публикация дайджеста из runtime-артефактов после сбора.
version: 1.2.0
author: Local Workflow
license: MIT
metadata:
  hermes:
    tags: [workflow, digest, military, publish]
    category: workflows
---

# Military Digest Publish

Use after the prerun script has finished collect, orchestrator, assemble, and optional editorial chain.

## Steps

1. Read `digest_style_rules.yaml` and `digest/prompts/military_digest_prompt.txt`.
2. Read `digest/runtime/digest_draft_latest.json` and `digest/runtime/evidence_table_latest.json` for facts.
3. `editorial_chain_latest.json` is **not** the digest body: `final_text` may be a service report from StyleEditor. Use it only as a hint for terminology/style fixes.
4. Produce the user-facing digest in **Russian only**.
5. Do not re-run the full 14-stage collection pipeline.

## Output contract (mandatory)

- The delivered message must start with the header line `ВОЕННО-ПОЛИТИЧЕСКАЯ СВОДКА` (or the weekly variant from the prompt), then the Moscow date line.
- **Forbidden** in the delivered text: English sentences, chain-of-thought, planning phrases (`Based on`, `Let me`, `I'll now`, `I will create`), tool narration, or references to reading files.
- If you draft reasoning internally, **strip it** before finishing; only the digest remains.
- Each factual sentence ends with a citation index `[N]` using **sequential numbering 1, 2, 3…** in order of first appearance in the digest body.
- Hermes post-processing renumbers citations and sends a **second message** `ИСТОЧНИКИ:` with `[N] URL` lines — you may still include `[N]` in the body; do not use random high numbers like `[49]` or `[58]`.
- Include `[EDITORIAL_NOTES]` when source availability report or vector fallback requires it (use exact RSS error breakdown from `source_availability_report.note` when present).

## Cronjob restart pitfall (CRITICAL)

**When restarting a cron job manually after failure:**
1. Check file freshness in `digest/runtime/`:
   - `evidence_table_latest.json` — should be recent (within 24h)
   - `editorial_chain_latest.json` — **MUST match evidence_table date**
   - `digest_assembled_latest.json` — must exist and be recent
   
2. If `editorial_chain_latest.json` is stale (e.g., from previous day):
   - The publish agent will skip with error: "Digest pipeline incomplete and editorial_chain is missing or stale"
   - **Do NOT retry cronjob** — it only runs collection, not full pipeline
   
3. **Correct workflow for on-demand publish:**
   ```bash
   # Option A: Run full pipeline (recommended)
   python3 /home/maksim/.hermes/digest/scripts/run_digest_pipeline.py --mode daily
   
   # Option B: Use OnDemand cron job (f9218185064a) for immediate publish
   ```

## Timeout fallback workflow (when collection script fails)

When `/home/maksim/.hermes/scripts/digest_collect_sources_*.py` times out (>5400s):
1. Do NOT retry the full 14-stage pipeline — that will also timeout.
2. Read runtime artifacts from `digest/runtime/`:
   - `digest_draft_latest.json` — contains all collected facts and topics
   - `evidence_table_latest.json` — evidence metadata if available
   - `hybrid_canary_latest.json` — canary analysis results
3. Generate digest directly from these artifacts using Python script (see `references/generate_digest.py`).
4. The generated text will be written to `digest/output/digest_publish_YYYY-MM-DD.txt`.

**Additional fallback for stale editorial_chain:**
- If `editorial_chain_latest.json` is missing or older than 12 hours, run:
  ```bash
  DIGEST_EDITORIAL_CHAIN_MULTI_LLM=1 python3 /home/maksim/.hermes/digest/scripts/editorial_chain.py
  ```
- This regenerates editorial chain from current `digest_assembled_latest.json`

## Email delivery troubleshooting

**Common error:** "delivery error: Email send failed: Connection unexpectedly closed"

**Diagnosis steps:**
1. Check email outbox for pending messages:
   ```bash
   python3 /home/maksim/.hermes/digest/scripts/email_outbox.py --days 7
   ```
2. Run repro test on multiple addresses:
   ```bash
   python3 /home/maksim/.hermes/digest/scripts/email_repro.py --addresses mail.ru,gmail.com,yandex.ru
   ```
3. **Pattern recognition:**
   - `mail.ru` fails + `gmail.com` succeeds → spam-filter issue (check spam folder)
   - All addresses fail → SMTP server or network connectivity problem

**Network troubleshooting:**
- If connection closes consistently, check firewall rules and SMTP port availability
- Verify SMTP credentials in cron job configuration (`cron/jobs.json`)
- Consider using Telegram-only delivery as fallback during email outages

## Translation approach (critical pitfall)

Simple string replacement is insufficient. Use this pattern:
1. Build comprehensive `replacements` dict with ALL English→Russian mappings upfront.
2. Process each sentence individually, not whole paragraphs.
3. After initial translation, do a SECOND pass over the result to catch missed terms.
4. Region-based grouping uses keyword matching — ensure keywords are in the text AFTER first translation pass.

Common missed translations: "has confirmed" → "подтвердил", "air strike" → "воздушный удар", "US" → "США", "UK" → "Великобритания".

## File reading rate limit (pitfall)

Do NOT call `read_file` on the same output file more than 3 times. After that, use the cached content from earlier reads. Repeated reads trigger blocking. Instead:
- Read once with full context
- Use that content for all subsequent operations
- If you need to verify, read a DIFFERENT file or use `terminal` to check file size/lines

## Generation script location

The working Python generator is at `/home/maksim/.hermes/digest/output/generate_digest.py`. It implements:
- Full translation dictionary (150+ terms)
- Region-based grouping (Ближний Восток, Европа и евроатлантические институты, Постсоветское пространство, Северная Америка, Разное)
- Header generation with date and main thesis
- RF interests conclusion extraction

## See Also

- `references/translation_dictionary.md` — condensed translation knowledge bank
- `references/generate_digest.py` — full working implementation
- `references/email_failure_matrix.md` — email delivery troubleshooting guide
