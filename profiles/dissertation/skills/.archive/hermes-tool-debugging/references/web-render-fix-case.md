# Real-World Case: web_render KeyError Fix (2026-05-10)

## Problem Summary

**Date:** 2026-05-10T03:37:36Z  
**Error:** `KeyError: 'url'` in tool handler  
**Impact:** Multi-agent stage crashed, digest pipeline failed with status DEGRADED

## Error Log Excerpt

```
ERROR tools.registry: Tool web_render dispatch error: 'url'
Traceback (most recent call last):
  File "/home/maksim/.hermes/hermes-agent/tools/registry.py", line 361, in dispatch
    return entry.handler(args, **kwargs)
  File "/home/maksim/.hermes/hermes-agent/tools/web_render.py", line 152, in <lambda>
    url=args["url"],
        ~~~~^^^^^^^
KeyError: 'url'
```

## Root Cause Analysis

### What Happened

1. Agent `event_author` sent **empty payload** `{}` to tool `web_render`
2. Lambda handler tried to access `args["url"]` directly
3. Key `"url"` didn't exist → `KeyError` raised
4. Exception propagated up → entire multi-agent stage crashed

### Why It Happened

- Handler used unsafe argument access: `args["url"]` instead of `args.get("url", "")`
- No early validation inside the function to catch empty/missing URLs
- Agent logic sent incomplete payload (likely due to upstream issue)

## The Fix

### Change 1: Safe Argument Access in Lambda

**Before:**
```python
registry.register(
    name="web_render",
    handler=lambda args, **kw: web_render(
        url=args["url"],  # ❌ Crashes if key missing
        ...
    ),
)
```

**After:**
```python
registry.register(
    name="web_render",
    handler=lambda args, **kw: web_render(
        url=args.get("url", ""),  # ✅ Safe with default
        ...
    ),
)
```

### Change 2: Early Validation Inside Function

**Added at function entry:**
```python
def web_render(url: str, ...) -> dict[str, Any]:
    # Early validation: reject empty/invalid URLs
    if not url or not str(url).strip():
        return {
            "ok": False,
            "status": "skipped",
            "reason": "empty_url",  # Clear error code
            "url": url if url else "",
        }
    
    # ... rest of function continues
```

## Test Results

### Before Fix
```python
handler({})  # → KeyError: 'url' 🚫
```

### After Fix
```python
# Empty payload
handler({}) 
→ {"ok": False, "status": "skipped", "reason": "empty_url"} ✅

# Missing key
handler({"mode": "text"})
→ {"ok": False, "status": "skipped", "reason": "empty_url"} ✅

# Empty string
handler({"url": ""})
→ {"ok": False, "status": "skipped", "reason": "empty_url"} ✅

# None value
handler({"url": None})
→ {"ok": False, "status": "skipped", "reason": "empty_url"} ✅
```

## Lessons Learned

1. **Always use `.get()` with defaults** in tool handlers
2. **Validate early** inside functions before processing
3. **Return structured errors** with clear status/reason codes
4. **Test edge cases:** empty strings, None, missing keys, whitespace-only values
5. **Don't assume callers are correct** — tools must be defensive

## Related Skills

- `systematic-debugging` — for the 4-phase debugging approach used here
- `hermes-tool-debugging` — patterns for preventing similar issues
