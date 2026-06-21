---
name: build-stage
description: Стандартизированный этап безопасной реализации с обязательной валидацией.
version: 1.0.0
author: Local Workflow
license: MIT
metadata:
  hermes:
    tags: [workflow, build, implementation, stage]
    category: workflows
---

# Build Stage

Use this skill when you run the implementation phase in the multi-agent flow.

## Goals

- Implement the minimum complete change set.
- Preserve architectural consistency.
- Validate result with project-native checks.

## Rules

- Prefer small deterministic diffs.
- Do not hide errors or skip failing checks.
- Avoid unrelated refactors.
- Explicitly document assumptions and trade-offs.

## Output Contract

Return exactly four sections:

1. Implemented changes
2. Validation results
3. Remaining risks
4. Handoff to review stage
