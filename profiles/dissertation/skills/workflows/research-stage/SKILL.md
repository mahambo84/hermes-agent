---
name: research-stage
description: Стандартизированный этап сбора контекста и ограничений перед реализацией.
version: 1.0.0
author: Local Workflow
license: MIT
metadata:
  hermes:
    tags: [workflow, research, analysis, stage]
    category: workflows
---

# Research Stage

Use this skill when you run the research phase in the multi-agent flow.

## Goals

- Clarify objective and acceptance criteria.
- Gather concrete evidence from repo, config, logs, and docs.
- Identify constraints, risks, and unknowns before implementation.

## Rules

- Prefer direct evidence over assumptions.
- Separate facts from hypotheses.
- Escalate blockers early.
- Keep output concise and implementation-oriented.

## Output Contract

Return exactly four sections:

1. Scope and objective
2. Verified facts
3. Risks and constraints
4. Actionable handoff to build stage
