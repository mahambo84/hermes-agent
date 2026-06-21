---
name: review-stage
description: Стандартизированный этап проверки качества, регрессий и безопасности.
version: 1.0.0
author: Local Workflow
license: MIT
metadata:
  hermes:
    tags: [workflow, review, qa, security, stage]
    category: workflows
---

# Review Stage

Use this skill when you run the review phase in the multi-agent flow.

## Goals

- Validate correctness, safety, and maintainability.
- Detect regressions and missing tests.
- Produce a release recommendation with conditions.

## Rules

- Prioritize findings by severity.
- Tie findings to evidence and concrete remediation.
- Distinguish defects from suggestions.
- Do not approve release with unresolved critical issues.

## Output Contract

Return exactly four sections:

1. Critical findings
2. Medium/low findings
3. Test coverage and verification gaps
4. Release recommendation
