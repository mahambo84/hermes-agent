# Cascade Fallback Patterns and Toolset Selection

Condensed knowledge from military digest architecture study session (2026-05-21).

## Cascade Fallback System

### Purpose
Prevents event drop when any agent in the 4-stage cascade fails. Ensures pipeline resilience.

### Fallback Triggers

#### Author Stage Fallback
**Trigger:** `event_author` delegate returns invalid or empty payload

**Fallback Logic:**
```python
def _fallback_author_payload_from_event(event: dict) -> dict | None:
    url = event.get("source_url")
    if not url:
        return None
    
    body = event.get("full_text") or event.get("body") or ""
    title = event.get("title") or url
    
    # Only fallback if body has sufficient content
    if len(body) < 40:
        return None
    
    return {
        "title": title[:400],
        "thesis": body[:2000],  # First 2000 chars of body as thesis
        "source_url": url,
        "published_at": event.get("published_at") or "",
        "citations": [{"source_url": url}],
    }
```

**Fallback Marker:** `[fallback_author_from_event_body]` in `summary_tail`

#### Editor Stage Fallback
**Trigger:** `event_editor` delegate returns invalid payload

**Fallback Logic:**
```python
def _fallback_editor_payload(editor: dict, author_payload: dict) -> dict:
    thesis = author_payload.get("thesis") or ""
    
    if not thesis:
        return {}  # Empty payload
    
    return {
        "cleaned_text": thesis,
        "style_profile": "media_analytic",
    }
```

#### Critic Stage Fallback
**Trigger:** `event_critic` delegate returns invalid payload

**Fallback Logic:**
```python
def _fallback_critic_payload(critic: dict, event: dict, author_payload: dict) -> dict:
    if "approved" in critic.get("payload", {}):
        return critic["payload"]  # Valid fallback already present
    
    thesis = author_payload.get("thesis") or event.get("title") or ""
    
    if thesis:
        return {
            "approved": True,
            "notes": [
                "fallback_critic: delegate payload missing approved; thesis present",
                "requires_verification" if event.get("requires_verification") else "ok_for_digest",
            ],
        }
    
    return {"approved": False, "notes": ["fallback_critic: empty thesis"]}
```

#### Analyst Stage Fallback
**Trigger:** `event_analyst` delegate returns invalid payload

**Fallback Logic:**
```python
def _fallback_analyst_payload(analyst: dict, event: dict) -> dict:
    sig = max(1, min(10, int(event.get("significance_1_10") or 5)))
    conf = max(0.0, min(1.0, float(event.get("confidence") or 0.5)))
    
    return {
        "significance_1_10": sig,
        "novelty": event.get("novelty") or "new_event",
        "confidence": conf,
        "requires_verification": bool(event.get("requires_verification")),
    }
```

### Fallback Activation Detection

Check `summary_tail` in stage output for markers:
- `[fallback_author_from_event_body]` — author fallback triggered
- `[fallback_critic: delegate payload missing approved]` — critic fallback triggered
- etc.

## Toolset Selection Logic

### Purpose
Optimize agent performance by choosing appropriate toolsets based on event content size.

### Decision Rule

```python
_MIN_BODY_CHARS_FOR_FILE_TOOLSET = 400

def _pipeline_toolsets_for_event(event: dict) -> list[str]:
    title = str(event.get("title") or "")
    body = str(event.get("body") or event.get("full_text") or "")
    
    if len(f"{title} {body}".strip()) >= _MIN_BODY_CHARS_FOR_FILE_TOOLSET:
        return ["file"]  # Large events: file-only (avoids web hangs)
    else:
        return ["web", "browser"]  # Small events: can use web tools
```

### Rationale

**Large Events (≥400 chars):**
- Use `["file"]` only toolset
- Reason: Agent already has full text in payload
- Benefit: Avoids web hangs and unnecessary network calls
- Risk: Agent cannot fetch additional context from URLs

**Small Events (<400 chars):**
- Use `["web", "browser"]` toolsets
- Reason: Agent may need to fetch full content from source URL
- Benefit: Can enrich thin events with full text
- Risk: Potential for web hangs (mitigated by timeout limits)

## Resume Support Mechanism

### Purpose
Enable partial run resumption without reprocessing all events.

### Saved Stage Files

After each stage completes, saves to:
```
digest/runtime/pipeline/<run_id>/item_<event_id>/stage_<role>.json
```

**File Format:**
```json
{
  "stage": "event_author",
  "status": "ok",
  "profile": "AuthorAgent",
  "delegate_status": "completed",
  "payload": {
    "title": "...",
    "thesis": "...",
    ...
  },
  "summary_tail": "..."
}
```

### Resume Logic

```python
def _load_saved_stage(item_dir: Path, role: str) -> dict | None:
    path = item_dir / f"stage_{role}.json"
    if not path.is_file():
        return None
    
    data = json.loads(path.read_text(encoding="utf-8"))
    
    # Validate stage type
    if data.get("stage") != role:
        return None
    
    # Validate payload structure
    if not _validate_role_payload(role, data.get("payload", {})):
        return None
    
    return data
```

### Usage

**Resume partial run:**
```bash
python digest_pipeline_orchestrator.py --resume
```

**Force reprocess all events:**
```bash
python digest_pipeline_orchestrator.py --no-resume
```

## Retry Logic

### Author Stage Retries

**Configuration:** Up to 2 retries on specific errors

**Retry Conditions:**
- Delegate timeout
- Invalid JSON response
- Empty payload after fallback check

**Implementation:**
```python
if author_status != "ok" and attempt < 2:
    # Retry with same goal, fresh delegate invocation
    author = _run_single_delegate(...)
```

## Compact Event Context

### Purpose
Provide agent with essential event information without overwhelming context window.

### Structure

```json
{
  "event_id": "...",
  "title": "...",
  "source_url": "...",
  "source_feed": "...",
  "published_at": "...",
  "significance_1_10": 7,
  "confidence": 0.85,
  "novelty": "new_event",
  "requires_verification": false,
  "cluster_domains": ["ukraine", "russia"],
  "vector": {
    "nearest_neighbors": [
      {"event_id": "...", "distance": 0.12},
      ...
    ],
    "ok": true
  }
}
```

### Size Limit
~12,000 characters maximum for context string

### Vector Neighbors Usage

**Purpose:** Signal similarity to other events (embedding-based)

**Agent Instruction:**
> "Поле vector.nearest_neighbors — сигналы похожести (embedding), не дублируй как новые факты."

## Key Configuration Values

| Parameter | Default | Purpose |
|-----------|---------|---------|
| `_MIN_BODY_CHARS_FOR_FILE_TOOLSET` | 400 | Threshold for file-only toolset |
| `DIGEST_PROFILE_DELEGATE_TIMEOUT_SEC` | 1200 | Max delegate timeout (seconds) |
| `EMAIL_OUTBOX_MAX_AGE_HOURS` | 6 | Email queue max age |
| `RETRY_BACKOFF` | [60, 180, 600, 1800] | Exponential backoff seconds |
| `author_retry_max_attempts` | 2 | Author stage retry count |

## Debugging Checklist

### When Event Drops:
1. Check `final_assessment.json` for `status: "error"`
2. Look for `error_reason` field
3. Check `summary_tail` for fallback markers
4. Verify delegate logs in `digest/runtime/telegram_send.log`

### When Fallback Triggers:
1. Confirm source event has sufficient body content
2. Check if URL is valid and accessible
3. Verify fallback payload structure matches expected schema

### When Toolset Selection Seems Wrong:
1. Check event body length calculation
2. Verify no truncation in collection stage
3. Confirm toolset list in delegate task call

## Related Files

- `digest/scripts/digest_hermes_delegation.py` — Fallback implementations
- `digest/scripts/digest_pipeline_orchestrator.py` — Cascade orchestration
- `military-digest/references/russian-editorial-rules.md` — Style rules applied by editor stage