# Tool Handler Resilience Patterns

## Pattern 1: Safe Argument Access

### ❌ Unsafe (Crashes on Missing Keys)

```python
# This will crash if "url" is not in args
handler=lambda args, **kw: my_function(args["url"])
```

### ✅ Safe (Graceful Degradation)

```python
# Use .get() with sensible defaults
handler=lambda args, **kw: my_function(
    url=args.get("url", ""),           # Default to empty string
    mode=args.get("mode", "text"),     # Default to text mode
    limit=args.get("limit", 10),       # Default to 10 items
)

# For optional boolean flags, use bool() conversion
simulate_human=bool(args.get("simulate_human", True))
persistent=bool(args.get("persistent", True))
```

## Pattern 2: Early Validation

### ❌ No Validation (Crashes on Bad Input)

```python
def fetch_data(url: str, limit: int) -> dict:
    # Directly calls external API with potentially invalid inputs
    result = api_call(url, limit)
    return {"data": result}
```

### ✅ Early Validation (Defensive Programming)

```python
def fetch_data(url: str, limit: int) -> dict[str, Any]:
    """Fetch data with defensive input validation."""
    
    # Validate URL
    if not url or not str(url).strip():
        return {
            "ok": False,
            "status": "skipped",
            "reason": "empty_url",
            "url": url if url else "",
        }
    
    # Validate limit
    try:
        limit = int(limit)
        if limit < 1 or limit > 100:
            return {
                "ok": False,
                "status": "invalid_input",
                "reason": "limit_out_of_range",
                "url": url,
            }
    except (ValueError, TypeError):
        return {
            "ok": False,
            "status": "invalid_input",
            "reason": "limit_not_integer",
            "url": url,
        }
    
    # Safe to proceed with validated inputs
    result = api_call(url, limit)
    return {"ok": True, "data": result}
```

## Pattern 3: Structured Error Responses

### ❌ Generic Errors (Hard to Debug)

```python
def my_tool(args):
    try:
        result = do_something(args["url"])
        return {"ok": True, "result": result}
    except Exception:
        return {"ok": False}  # Too vague!
```

### ✅ Structured Errors (Actionable)

```python
def my_tool(url: str) -> dict[str, Any]:
    """Returns structured error responses for easy handling."""
    
    # Validation errors
    if not url:
        return {
            "ok": False,
            "status": "invalid_input",
            "reason": "missing_url",
            "url": "",
        }
    
    # External service errors
    try:
        result = external_api(url)
    except ConnectionError as e:
        return {
            "ok": False,
            "status": "external_error",
            "reason": "connection_failed",
            "error": str(e),
            "retryable": True,  # Agent knows it can retry
        }
    except TimeoutError as e:
        return {
            "ok": False,
            "status": "external_error",
            "reason": "timeout",
            "error": str(e),
            "retryable": True,
        }
    
    # Success
    return {"ok": True, "result": result}
```

## Pattern 4: External API Wrapping

### ❌ Unwrapped Calls (Crash on Network Issues)

```python
def fetch_page(url):
    response = requests.get(url)  # Crashes on network error
    return response.text
```

### ✅ Wrapped with Fallback

```python
def fetch_page(url: str) -> dict[str, Any]:
    """Fetch page with fallback handling."""
    
    if not url:
        return {"ok": False, "status": "invalid_input", "reason": "empty_url"}
    
    try:
        response = requests.get(url, timeout=30)
        response.raise_for_status()
        return {
            "ok": True,
            "content": response.text,
            "status_code": response.status_code,
        }
    except requests.exceptions.Timeout:
        return {
            "ok": False,
            "status": "external_error",
            "reason": "timeout",
            "error": "Request timed out after 30 seconds",
            "retryable": True,
        }
    except requests.exceptions.ConnectionError as e:
        return {
            "ok": False,
            "status": "external_error",
            "reason": "connection_failed",
            "error": str(e),
            "retryable": True,
        }
    except requests.exceptions.HTTPError as e:
        return {
            "ok": False,
            "status": "http_error",
            "reason": f"HTTP {e.response.status_code}",
            "error": str(e),
            "retryable": False,  # Won't help to retry
        }
```

## Pattern 5: Complete Tool Example

### Full Resilient Tool Implementation

```python
from typing import Any
import logging

logger = logging.getLogger(__name__)

def my_tool(
    url: str,
    mode: str = "text",
    limit: int = 10,
) -> dict[str, Any]:
    """
    Resilient tool implementation with full error handling.
    
    Returns structured responses that agents can handle gracefully.
    """
    
    # === Early Validation ===
    
    # Check URL
    if not url or not str(url).strip():
        logger.warning(f"Empty URL provided, skipping: {url!r}")
        return {
            "ok": False,
            "status": "skipped",
            "reason": "empty_url",
            "url": url if url else "",
        }
    
    # Validate mode
    valid_modes = ["text", "html", "markdown"]
    if mode not in valid_modes:
        logger.warning(f"Invalid mode {mode!r}, using default 'text'")
        mode = "text"
    
    # Validate limit
    try:
        limit = int(limit)
        limit = max(1, min(limit, 100))  # Clamp to [1, 100]
    except (ValueError, TypeError):
        logger.warning(f"Invalid limit {limit!r}, using default 10")
        limit = 10
    
    # === External Call with Error Handling ===
    
    try:
        result = do_external_work(url, mode=mode, limit=limit)
        
        return {
            "ok": True,
            "status": "success",
            "result": result,
            "url": url,
        }
        
    except Exception as e:
        logger.error(f"External call failed for {url}: {type(e).__name__}: {e}")
        return {
            "ok": False,
            "status": "external_error",
            "reason": f"{type(e).__name__}",
            "error": str(e),
            "url": url,
            "retryable": True,  # Agent can retry this
        }

# === Registration with Safe Lambda ===

from tools.registry import registry

registry.register(
    name="my_tool",
    toolset="web",
    schema={
        "type": "object",
        "properties": {
            "url": {"type": "string", "description": "URL to fetch"},
            "mode": {"type": "string", "enum": ["text", "html", "markdown"]},
            "limit": {"type": "integer", "minimum": 1, "maximum": 100},
        },
        "required": ["url"],
    },
    handler=lambda args, **kw: my_tool(
        url=args.get("url", ""),           # Safe access
        mode=args.get("mode", "text"),     # Safe default
        limit=int(args.get("limit", 10)),  # Safe conversion
    ),
    check_fn=check_requirements,
)
```

## Testing Checklist

When implementing resilient tools, test these scenarios:

```python
# Test 1: Empty payload (most common failure mode)
handler({})
assert result["status"] == "skipped"

# Test 2: Missing required key
handler({"other_key": "value"})
assert result["status"] == "skipped"

# Test 3: Empty string value
handler({"url": ""})
assert result["status"] == "skipped"

# Test 4: None value
handler({"url": None})
assert result["status"] == "skipped"

# Test 5: Whitespace-only value
handler({"url": "   "})
assert result["status"] == "skipped"

# Test 6: Invalid type
handler({"url": 123})
assert result["ok"] == False

# Test 7: Valid input still works
handler({"url": "https://example.com"})
assert result["ok"] == True
```

## Error Status Codes Reference

| Status | Meaning | Action |
|--------|---------|--------|
| `skipped` | Intentionally skipped (e.g., empty input) | Log warning, continue |
| `invalid_input` | Input validation failed | Fix input or use fallback |
| `external_error` | External service issue | Retry if retryable=True |
| `http_error` | HTTP error from server | Check response, don't retry |
| `timeout` | Request timed out | Retry with longer timeout |
| `connection_failed` | Network issue | Retry after backoff |
