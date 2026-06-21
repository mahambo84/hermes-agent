---
name: hermes-tool-debugging
description: "Debug Hermes agent tools: diagnose errors, fix handlers, add resilience patterns."
version: 1.0.0
author: Hermes Agent
license: MIT
metadata:
  hermes:
    tags: [debugging, tools, resilience, error-handling]
    related_skills: [systematic-debugging, debugging-hermes-tui-commands]
---

# Hermes Tool Debugging & Resilience

## Overview

Tools are the hands of Hermes agents. When tools fail, agents can't act. This skill provides a systematic approach to diagnosing and fixing tool errors, with emphasis on **resilience patterns** that prevent future failures.

**Core principle:** Tools must be DEFENSIVE by design. Assume callers may send incomplete/invalid data.

## When to Use

Use for ANY Hermes tool issue:
- `KeyError` in handler functions
- Missing required arguments
- Invalid argument types
- Tool crashes causing agent failures
- Intermittent tool errors
- Schema validation failures

**Use this ESPECIALLY when:**
- Agent can't use a tool it should be able to
- Tools crash with cryptic errors
- Same error happens repeatedly
- You need to make tools more robust

## Common Tool Error Patterns

### Pattern 1: `KeyError` in Handler Functions

**Symptom:**
```python
File ".../tools/tool_name.py", line X, in <lambda>
    value=args["key"],
KeyError: 'key'
```

**Root Cause:** Handler uses direct bracket access `args["key"]` instead of safe `.get()`.

**Fix Pattern:**

1. **Safe argument access in lambda:**
```python
# ❌ BEFORE (crashes on missing key)
handler=lambda args, **kw: my_function(args["url"]),

# ✅ AFTER (graceful degradation)
handler=lambda args, **kw: my_function(args.get("url", "")),
```

2. **Early validation inside function:**
```python
def my_tool(url: str, ...) -> dict[str, Any]:
    # Early validation: reject empty/invalid inputs
    if not url or not str(url).strip():
        return {
            "ok": False,
            "status": "skipped",
            "reason": "empty_url",  # Clear error code
            "url": url if url else "",
        }
    
    # ... rest of the function
```

**Why this works:**
- Lambda uses `.get()` → no `KeyError` even if key missing
- Function validates early → returns graceful error instead of crashing
- Agent receives structured error → can handle or fallback

### Pattern 2: Missing Required Arguments in Schema

**Symptom:** Tool schema says `"required": ["url"]` but agent calls without it.

**Root Cause:** Schema doesn't match actual usage patterns, OR agent logic is flawed.

**Fix Strategy:**

1. **Make handler tolerant** (defense-in-depth):
```python
handler=lambda args, **kw: my_function(
    url=args.get("url", ""),  # Default if missing
    mode=args.get("mode", "text"),
)
```

2. **Add fallback logic in calling agent:**
```python
# In the agent that calls the tool
if not payload.get("url"):
    logger.warning("No URL provided, skipping web_render")
    return {"status": "skipped"}
```

### Pattern 3: Tool Crashes on Edge Cases

**Symptom:** Tool works for normal inputs but crashes on edge cases (empty strings, None, special chars).

**Fix Pattern:**

1. **Validate at entry point:**
```python
def my_tool(**kwargs) -> dict[str, Any]:
    # Validate all inputs immediately
    if not kwargs.get("url"):
        return {"ok": False, "status": "invalid_input", "reason": "missing_url"}
    
    if not isinstance(kwargs.get("limit"), int):
        return {"ok": False, "status": "invalid_input", "reason": "limit_not_integer"}
```

2. **Use try-except for external calls:**
```python
try:
    result = external_api_call(...)
except Exception as e:
    return {
        "ok": False,
        "status": "external_error",
        "error": str(e),
        "retryable": True,  # Agent can retry
    }
```

## The Resilience Checklist

Before considering a tool "fixed," verify:

- [ ] **Safe argument access:** All `args["key"]` replaced with `args.get("key", default)`
- [ ] **Early validation:** Function returns early for invalid inputs
- [ ] **Structured errors:** Returns dict with `"status"` and `"reason"` fields
- [ ] **Graceful degradation:** Tool fails gracefully, doesn't crash the agent
- [ ] **Clear error codes:** Status values like `"skipped"`, `"invalid_input"`, `"external_error"`
- [ ] **Logging:** Errors are logged for debugging

## Testing Tool Fixes

### 1. Test with Missing Arguments

```python
# Simulate what happens when agent sends incomplete payload
handler = registry._tools['tool_name'].handler

# Empty payload (like event_author bug)
result = handler({})
assert result.get('status') == 'skipped'

# Missing specific key
result = handler({"other_key": "value"})  # No required key
assert result.get('status') == 'skipped'
```

### 2. Test with Invalid Values

```python
# Empty string
result = handler({"url": ""})
assert result.get('status') == 'skipped'

# None value
result = handler({"url": None})
assert result.get('status') == 'skipped'

# Whitespace only
result = handler({"url": "   "})
assert result.get('status') == 'skipped'
```

### 3. Test Normal Operation Still Works

```python
# Valid input should still work
result = handler({"url": "https://example.com"})
assert result.get('ok') == True  # Or appropriate success status
```

## Integration with Systematic Debugging

This skill complements `systematic-debugging`:

| Phase | Action |
|-------|--------|
| **Phase 1: Root Cause** | Use `search_files` to find the error in tool code |
| **Phase 2: Pattern** | Find other tools with similar handler patterns |
| **Phase 3: Hypothesis** | "Handler needs safe argument access + early validation" |
| **Phase 4: Implementation** | Apply resilience patterns, test all edge cases |

## Hermes Tool Registry Structure

Tools are registered via `registry.register()`:

```python
registry.register(
    name="tool_name",
    toolset="web",  # or "terminal", "file", etc.
    schema=TOOL_SCHEMA,  # JSON Schema defining inputs
    handler=lambda args, **kw: my_function(**args),  # The actual handler
    check_fn=check_requirements,  # Optional pre-flight check
    emoji="🛠️",
)
```

**Key fields:**
- `schema`: Defines what arguments the tool expects
- `handler`: Function that processes args (MUST be resilient)
- `check_fn`: Validates prerequisites before allowing use

## Common Toolsets

| Toolset | Purpose | Example Tools |
|---------|---------|---------------|
| `web` | Web scraping, rendering | `web_render`, `mtproto_fetch` |
| `terminal` | Shell commands | `run_command`, `file_operations` |
| `file` | File operations | `read_file`, `write_file`, `search_files` |
| `code` | Code analysis | `code_inspection`, `linting` |

## Pitfalls to Avoid

### ❌ Don't: Patch symptoms without fixing root cause

```python
# Bad: Catching errors but not fixing the handler
try:
    result = my_function(args["url"])
except KeyError:
    return {"ok": False, "error": "missing_url"}
```

**Better:** Fix the handler to use `.get()` and validate early.

### ❌ Don't: Hide errors with broad except clauses

```python
# Bad: Swallowing all exceptions
try:
    result = external_call()
except Exception:  # Too broad!
    return {"ok": False}
```

**Better:** Catch specific exceptions, log them, return structured error.

### ❌ Don't: Assume callers are correct

Tools must handle **malformed input gracefully**. Never assume `args` is complete or valid.

## Quick Reference

| Problem | Fix Pattern |
|---------|-------------|
| `KeyError: 'key'` | Use `args.get("key", default)` in lambda |
| Empty string crashes | Add early validation with `if not value:` return |
| None value crashes | Validate with `isinstance()` or check for None |
| External API fails | Wrap in try-except, return structured error |
| Tool crashes agent | Ensure handler returns dict, never raises uncaught exception |

## References

- See `references/tool-handler-patterns.md` for code examples and patterns
- See `references/web-render-fix-case.md` for real-world debugging case study (2026-05-10)
- See `scripts/test_tool_resilience.py` for automated resilience testing
