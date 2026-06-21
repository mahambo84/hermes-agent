---
name: orchestrate-rbr
description: Оркестрация полного цикла research -> build -> review с единым итоговым отчётом.
version: 1.0.0
author: Local Workflow
license: MIT
metadata:
  hermes:
    tags: [workflow, orchestrator, research, build, review]
    category: workflows
---

# Orchestrate RBR

Use this skill to run the full workflow: research -> build -> review.

## Workflow Contract

Always execute stages in fixed order:

1. Research stage
2. Build stage
3. Review stage
4. Final synthesis

## Gating Rules

- Do not skip stages.
- If critical blocker appears, stop and escalate.
- Preserve outputs from each stage without silent rewriting.
- Final recommendation must reflect review findings.

## Final Output Contract

Return exactly five sections:

1. Goal and scope
2. Research summary
3. Build summary
4. Review summary
5. Final recommendation and next steps
