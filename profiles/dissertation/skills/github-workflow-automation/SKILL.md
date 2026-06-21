---
name: github-workflow-automation
description: Complete GitHub workflow automation including PR review, issue management, repository operations, code inspection, and CI/CD integration
version: 1.0.0
author: Local Workflow
license: MIT
metadata:
  hermes:
    tags: [github, ci-cd, automation, development]
    category: software-development
---

# GitHub Workflow Automation

## Overview

Complete workflow for GitHub operations including pull request review, issue management, repository operations, code inspection, and CI/CD pipeline integration.

**Five Main Components**:
1. PR Review — Pull request code review and approval workflow
2. Issue Management — Issue creation, triage, labeling, assignment
3. Repository Operations — Clone, fork, remote management, releases
4. Code Inspection — Codebase analysis, language distribution, metrics
5. CI/CD Integration — Automated testing, deployment pipelines

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│              GitHub Workflow Automation                       │
├─────────────────────────────────────────────────────────────┤
│  PR Lifecycle Management                                      │
│  ├── Branch creation                                         │
│  ├── Code review (inline comments via gh or REST)            │
│  ├── CI checks (required before merge)                       │
│  └── Merge approval                                          │
├─────────────────────────────────────────────────────────────┤
│  Issue Management                                             │
│  ├── Creation                                                │
│  ├── Triage (labeling, assignment)                           │
│  └── Status tracking                                         │
├─────────────────────────────────────────────────────────────┤
│  Repository Operations                                        │
│  ├── Clone/fork                                              │
│  ├── Remote management                                       │
│  └── Releases                                                │
├─────────────────────────────────────────────────────────────┤
│  Code Inspection                                              │
│  ├── Language distribution                                   │
│  ├── LOC analysis (pygount)                                  │
│  └── Ratio metrics                                           │
└─────────────────────────────────────────────────────────────┘
```

## When to Use

Use this skill when:
- Reviewing pull requests with inline comments
- Managing GitHub issues (creation, triage, labeling)
- Setting up repository operations (clone, fork, remotes)
- Analyzing codebase structure and metrics
- Configuring CI/CD pipelines for automated testing

## Labeled Subsections

### PR Review (github-code-review)

Pull request review workflow with inline comments via gh CLI or REST API.

**Workflow**:
1. Fetch PR: `gh pr view <number>`
2. Review diff: `gh pr diff <number>`
3. Add comment: `gh pr comment <number> --body "<comment>"`
4. Add inline comment: `gh pr comment <number> --body "<comment>" -F <file>:<line>`
5. Approve: `gh pr review <number> --approve`

**Review Checklist**:
- Code style consistency
- Test coverage
- Security implications
- Performance impact
- Documentation updates

### Issue Management (github-issues)

Issue creation, triage, labeling, and assignment via gh CLI or REST API.

**Commands**:
```bash
# Create issue
gh issue create --title "<title>" --body "<description>"

# List issues with labels
gh issue list --label "<label>"

# Assign to user
gh issue edit <number> --assignee "<username>"

# Add label
gh issue edit <number> --add-label "<label>"
```

**Triage Workflow**:
1. New issues -> triage label
2. Review description and reproduction steps
3. Assign to appropriate team member
4. Add labels (bug, feature, enhancement)
5. Close if duplicate or invalid

### Repository Management (github-repo-management)

Repository operations: clone/create/fork; manage remotes, releases.

**Commands**:
```bash
# Clone repository
gh repo clone <owner>/<repo>

# Fork repository
gh repo fork

# List remotes
git remote -v

# Add remote
git remote add origin <url>

# Create release
gh release create <tag> --title "<title>"
```

### Code Inspection (codebase-inspection)

Codebase analysis with pygount: LOC, languages, ratios.

**Usage**:
```bash
# Full codebase analysis
pyan -a .

# Language distribution
pyan -l .

# LOC by file
pyan -f .
```

**Metrics Provided**:
- Total lines of code (LOC)
- Lines by language
- Comment-to-code ratios
- Blank line percentages
- File-by-file breakdown

### CI/CD Integration (github-pr-workflow)

GitHub PR lifecycle: branch, commit, open, CI, merge.

**CI Pipeline Requirements**:
1. Required checks must pass before merge
2. Automated tests run on every PR
3. Security scanning integrated
4. Build verification before deployment

**Workflow Example**:
```yaml
name: CI
on: [pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v3
      - name: Run tests
        run: pytest
      - name: Lint
        run: flake8
```

## gh CLI Setup

**Authentication**:
```bash
# GitHub authentication setup
gh auth login

# SSH key authentication
gh auth setup-git
```

**Common Commands**:
```bash
# List repositories
gh repo list

# View PR
gh pr view <number>

# Create branch from PR
gh pr checkout <number>
```

## References

- references/pr_review_guide.md — PR review best practices (from github-code-review)
- references/issue_triage.md — Issue triage workflow (from github-issues)
- references/repo_operations.md — Repository operations guide (from github-repo-management)
- references/code_inspection.md — Code inspection with pygount (from codebase-inspection)
- references/ci_cd_integration.md — CI/CD pipeline setup (from github-pr-workflow)

## Related Skills

- hermes-debugging — Debugging methodology for CI/CD failures
- military-digest-workflow — Uses GitHub for workflow automation
- github-auth — SSH key and token setup

## Best Practices

1. **Code review before merge** — Never skip PR reviews
2. **Automate testing** — CI should catch issues early
3. **Clear issue labels** — Use consistent labeling for triage
4. **Document workflows** — Keep READMEs updated with contribution guidelines
5. **Security scanning** — Integrate security checks in CI

## Common Scenarios

### PR Stuck in Review

Symptom: PR waiting for approval for extended period

Root Cause: Missing required checks or pending review

Fix: Run required CI checks, request review from approvers

### Issue Not Being Addressed

Symptom: Issue open with no activity

Root Cause: Unclear description or missing reproduction steps

Fix: Add labels, assign to appropriate owner, request clarification