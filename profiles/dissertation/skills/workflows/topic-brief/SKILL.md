---
name: topic-brief
description: >-
  Use when the user asks for international reaction to an event, thematic military-political
  brief, or /topic_brief. Runs full source catalog collect, topic filter, and assembles
  «Международная реакция на событие» per digest_style_rules and military-digest rules.
version: 2.0.0
author: Hermes Agent
license: MIT
metadata:
  hermes:
    tags: [workflow, digest, topic-brief, reaction, geopolitics, russian]
    related_skills: [military-digest, military-digest-troubleshooting]
---

# Topic Brief Workflow

## Overview

Ad-hoc **international reaction** brief for a user-specified event. Unlike scheduled
`military-digest`, this skill runs **full catalog collection** (~268 sources), filters by
topic, then produces analytical text titled **«Международная реакция на событие: …»**.

Time is not constrained; **maximum source coverage and editorial quality** are the goals.

## When to Use

- User: «собери реакцию на …», «международная реакция на событие …», `/topic_brief …`
- Parent task (e.g. writing a reaction): **run this skill first** at the research stage
- Do **not** use for scheduled 06:30/18:30 digests — use `military-digest` instead

## When NOT to Use

- Generic daily digest without a single event focus
- Quick answer without source collection (use web search only if user explicitly wants speed over coverage)

## Mandatory Invocation

```bash
python3 /home/maksim/.hermes/digest/scripts/topic_brief_run.py \
  --depth full \
  --topic "EVENT_DESCRIPTION" \
  --time-window 72h
```

Optional flags: `--focus middle_east`, `--recipients user@example.com`, `--dry-run`.

From chat command string:

```bash
python3 /home/maksim/.hermes/digest/scripts/topic_brief_run.py \
  --command "/topic_brief --window 72h EVENT_DESCRIPTION"
```

## Pipeline (depth=full)

| Step | Script | Output |
|------|--------|--------|
| Env | `digest_collect_env.apply_collect_env("topic_brief_full")` | `HERMES_DIGEST_SOURCES_FILE` |
| Collect | `collect_sources.py` | `evidence_table_latest.json` |
| Filter | `topic_event_filter.py` | `filtered_evidence.json` |
| Orchestrate | `digest_pipeline_orchestrator.py` | `news_assessments_latest.json` |
| Perspectives | `perspective_subagent.py` | `perspectives.json` |
| Assemble | `assemble_topic_reaction.py` | `reaction.md` |

Artifacts: `digest/runtime/topic_brief/<slug>/<run_id>/`

## Editorial Contract

- Apply [`/home/maksim/.hermes/digest_style_rules.yaml`](/home/maksim/.hermes/digest_style_rules.yaml)
- Follow mandatory rules in [`military-digest`](/home/maksim/.hermes/skills/workflows/military-digest/SKILL.md)
  (RF interest, stance mapping, no fabricated facts, Moscow time header line)
- Output header: **Международная реакция на событие: {topic}**
- `[EDITORIAL_NOTES]` if sources partial or X unavailable

## Environment

| Variable | Purpose |
|----------|---------|
| `HERMES_DIGEST_WINDOW_HOURS` | Set from `--time-window` (default 72) |
| `HERMES_DIGEST_TOPIC_QUERY` | User event text |
| `DIGEST_PIPELINE_BACKEND` | `hermes_delegate` (default in topic_brief_full) |

## Dependencies

- `web_render` on port **8090**
- LMStudio (see military-digest provider policy)
- `digest/runtime/x_com_storage_state.json` for X coverage

## Verification Checklist

- [ ] `manifest.json` in run_dir shows `ok: true` (or explicit degraded stages)
- [ ] `reaction.md` starts with «Международная реакция на событие»
- [ ] `filtered_evidence.json` has `events_total` > 0 or `[EDITORIAL_NOTES]` explains gaps
- [ ] No claim «all sources verified» if coverage partial

## Common Pitfalls

1. **Using `DigestPipeline` only** — misses full catalog budgets; always `--depth full` for reaction tasks.
2. **Skipping topic filter** — digest becomes unfocused; filter stage is mandatory after collect.
3. **Missing X session** — note in editorial block; do not silently omit X from limitations.
