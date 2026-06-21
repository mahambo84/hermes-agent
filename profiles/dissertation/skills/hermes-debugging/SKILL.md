---
name: hermes-debugging
description: Complete debugging methodology and tooling for Hermes Agent including systematic root cause analysis, TUI command troubleshooting, tool handler resilience, and language-specific debuggers
version: 1.0.0
author: Local Workflow
license: MIT
metadata:
  hermes:
    tags: [debugging, troubleshooting, hermes, development]
    category: software-development
---

# Hermes Debugging

## Overview

Complete debugging framework for Hermes Agent covering systematic root cause analysis, TUI slash command troubleshooting, tool handler resilience patterns, and language-specific debugger integration.

**Three Main Components**:
1. Systematic Debugging Methodology — 4-phase root cause investigation protocol
2. TUI Command Debugging — Slash command architecture and troubleshooting
3. Tool Handler Resilience — Error handling patterns for tool execution

## Architecture

Systematic Methodology (4-Phase Root Cause Analysis) -> TUI Command Debugging -> Tool Handler Resilience

```
┌─────────────────────────────────────────────────────────────┐
│                    Hermes Debugging Framework                │
├─────────────────────────────────────────────────────────────┤
│  Systematic Methodology (4-Phase Root Cause Analysis)        │
│  ├── Phase 1: Root Cause Identification                      │
│  ├── Phase 2: Hypothesis Formulation                         │
│  ├── Phase 3: Evidence Collection                            │
│  └── Phase 4: Fix Proposal & Verification                    │
├─────────────────────────────────────────────────────────────┤
│  TUI Command Debugging                                       │
│  ├── Python Gateway Layer                                    │
│  ├── TypeScript Ink UI Layer                                 │
│  └── Command Registry (hermes_cli/commands.py)               │
├─────────────────────────────────────────────────────────────┤
│  Tool Handler Resilience                                     │
│  ├── Error Pattern Recognition                               │
│  ├── Retry Strategies                                        │
│  └── Graceful Degradation                                    │
└─────────────────────────────────────────────────────────────┘
```

## When to Use

Use this skill when:
- Debugging Hermes TUI slash commands that fail or behave unexpectedly
- Investigating tool handler errors and resilience issues
- Applying systematic root cause analysis to complex failures
- Troubleshooting Python gateway or TypeScript UI layer issues
- Setting up language-specific debuggers (Python pdb, Node.js inspect)

## Labeled Subsections

### Systematic Methodology (systematic-debugging)

4-phase root cause investigation protocol for deterministic problem-solving.

**Phase 1: Root Cause Identification**
- Identify the actual failure point (not symptoms)
- Distinguish between correlation and causation
- Document initial observations with timestamps

**Phase 2: Hypothesis Formulation**
- Generate multiple potential root causes
- Prioritize by likelihood and impact
- Define testable predictions for each hypothesis

**Phase 3: Evidence Collection**
- Gather logs, error messages, stack traces
- Reproduce the failure in controlled conditions
- Collect baseline metrics (performance, resource usage)

**Phase 4: Fix Proposal & Verification**
- Propose targeted fixes based on evidence
- Implement minimal changes to validate hypothesis
- Verify fix resolves root cause (not just symptoms)

### TUI Command Debugging (debugging-hermes-tui-commands)

Slash command debugging with 3-layer architecture understanding.

**Architecture Layers**:
1. Python Gateway Layer — Handles command logic, tool orchestration
2. TypeScript Ink UI Layer — Renders output, handles user interaction
3. Command Registry — hermes_cli/commands.py defines all slash commands

**Common Issues**:
- Command not found: Check registry in commands.py
- Gateway timeout: Increase timeout or optimize tool execution
- UI rendering issues: Check Ink UI logs and console output
- Tool handler errors: Review error patterns in tool resilience section

**Debug Commands**:
hermes --help — List all registered commands
HERMES_DEBUG=1 hermes /command args... — Run command with verbose logging
python3 -c "from hermes_cli import commands; print(dir(commands))" — Inspect command registry

### Tool Handler Resilience (hermes-tool-debugging)

Error handling patterns for tool execution and handler resilience.

**Key Patterns**:
- Error pattern recognition (categorize by type)
- Retry with exponential backoff
- Graceful degradation (fallback modes)
- Circuit breaker patterns for repeated failures

**Error Categories**:
1. Timeout Errors — Increase timeout or optimize execution
2. Authentication Errors — Check credentials, tokens, API keys
3. Resource Exhaustion — Monitor memory, disk, network usage
4. Network Failures — Check connectivity, proxy settings, VPN status

**Resilience Strategies**:
Retry pattern with exponential backoff:
max_retries = 3
for attempt in range(max_retries):
    try:
        result = execute_tool()
        break
    except ToolTimeout as e:
        wait_time = 2 ** attempt
        time.sleep(wait_time)
else:
    raise MaxRetriesExceeded(e)

Graceful degradation:
try:
    primary_result = use_primary_method()
except PrimaryMethodFailed:
    log_warning("Primary method failed, using fallback")
    fallback_result = use_fallback_method()

## Language-Specific Debuggers

### Python Debugging (python-debugpy)

Debug with debugpy:
python3 -m debugpy --listen 5678 script.py

Connect from IDE or browser debugger at http://localhost:5678/debugger

**pdb REPL**:
python3 -m pdb script.py
Commands: break, continue, step, next, return, quit

### Node.js Debugging (node-inspect-debugger)

Debug with --inspect:
node --inspect=9229 app.js

Connect from Chrome DevTools or node-inspect CLI

**Chrome DevTools Protocol**:
- Use node-inspect CLI to connect
- Access full Chrome DevTools UI remotely
- Set breakpoints, inspect variables, step through code

### execute_code Pitfalls

When debugging `execute_code` scripts: `hermes_tools.read_file()` returns a diff-shaped dict from the standalone `read_file` tool — accessing `result["content"]` raises `KeyError`. Workaround: read files outside execute_code and pass text as strings, or use `terminal()` inside the script. See references/execute_code_pitfalls.md for patterns and detection.

## References

- references/systematic_methodology.md — Detailed 4-phase protocol (from systematic-debugging)
- references/tui_architecture.md — TUI command architecture details (from debugging-hermes-tui-commands)
- references/tool_resilience_patterns.md — Tool handler resilience patterns (from hermes-tool-debugging)
- references/execute_code_pitfalls.md — Known pitfalls when using execute_code (read_file KeyError, assembly patterns)

## Related Skills

- military-digest-workflow — Uses debugging methodology for pipeline troubleshooting
- github-workflow-automation — CI/CD debugging integration
- model-provider-switch — Model connectivity diagnostics

## Best Practices

1. Always identify root cause before fixing — Do not patch symptoms
2. Document evidence systematically — Logs, timestamps, metrics
3. Use minimal changes for verification — Validate hypothesis without over-engineering
4. Consider graceful degradation — Plan fallbacks for critical failures
5. Leverage language-specific tools — Use pdb for Python, node-inspect for Node.js

## Common Scenarios

### Command Not Found

Symptom: hermes /command returns "Command not found"

Root Cause: Command not registered in hermes_cli/commands.py

Fix: Add command handler to registry or check spelling

### Tool Handler Timeout

Symptom: Tool execution exceeds timeout threshold

Root Cause: Slow external service, large data processing, network latency

Fix: Increase timeout or optimize tool implementation

### FloodWait in Telegram Operations

Symptom: Pyrogram returns FloodWait error (420)

Root Cause: Too rapid API requests to Telegram

Fix: Implement exponential backoff; do not reinitialize client