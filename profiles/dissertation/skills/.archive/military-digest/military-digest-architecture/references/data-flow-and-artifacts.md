# Data Flow and Artifact Structure

Condensed knowledge from military digest architecture study session (2026-05-21).

## Complete Data Flow

### Stage 1: Collection → Evidence Table

**Input:** Scheduled trigger (cron)
**Output:** `evidence_table_latest.json`

```json
[
  {
    "event_id": "uuid-v4",
    "title": "Заголовок события",
    "source_url": "https://example.com/article",
    "source_feed": "telegram_channel_name",
    "body": "Полный текст статьи...",
    "full_text": "Альтернативный полный текст",
    "published_at": "2026-05-21T10:30:00Z",
    "significance_1_10": null,  // Not assessed yet
    "confidence": null,
    "novelty": null,
    "requires_verification": false,
    "cluster_domains": ["ukraine"],
    "vector": {
      "nearest_neighbors": [],  // Will be populated by embedding stage
      "ok": true
    }
  }
]
```

**Key Fields:**
- `event_id`: Unique UUID for tracking
- `body` / `full_text`: Raw text from source (may differ)
- `source_feed`: Identifier of source channel/feed
- `cluster_domains`: Pre-assigned topic tags

### Stage 2: Evidence → Final Assessments

**Input:** `evidence_table_latest.json`
**Output:** `final_assessment.json` (per event) + `news_assessments_latest.json` (merged)

#### Single Event Assessment Structure

```json
{
  "event_id": "uuid-v4",
  "pipeline_meta": {
    "run_id": "digest-run-20260521-0530",
    "mode": "daily_full",
    "started_at": "2026-05-21T05:30:00Z",
    "completed_at": "2026-05-21T05:35:00Z"
  },
  "title": "Отредактированный заголовок",
  "thesis": "Основной тезис события...",
  "source_url": "https://example.com/article",
  "published_at": "2026-05-21T10:30:00Z",
  "citations": [
    {"source_url": "https://example.com/article"},
    {"source_url": "https://telegram.example/post"}
  ],
  "significance_1_10": 7,
  "novelty": "new_event",
  "confidence": 0.85,
  "requires_verification": false,
  "pipeline_stages": {
    "event_author": {
      "stage": "event_author",
      "status": "ok",
      "profile": "AuthorAgent",
      "payload": {...}
    },
    "event_editor": {
      "stage": "event_editor",
      "status": "ok",
      "profile": "StyleEditor",
      "payload": {"cleaned_text": "...", "style_profile": "media_analytic"}
    },
    "event_critic": {
      "stage": "event_critic",
      "status": "ok",
      "profile": "ChiefEditor",
      "payload": {"approved": true, "notes": []}
    },
    "event_analyst": {
      "stage": "event_analyst",
      "status": "ok",
      "profile": "ScenarioAgent",
      "payload": {...}
    }
  }
}
```

#### Merged Assessments Structure (`news_assessments_latest.json`)

```json
{
  "run_id": "digest-run-20260521-0530",
  "mode": "daily_full",
  "assessments": [
    { /* event assessment object */ },
    { /* event assessment object */ }
  ],
  "metadata": {
    "total_events": 150,
    "approved_count": 45,
    "rejected_count": 105
  }
}
```

### Stage 3: Assessments → Draft Markdown

**Input:** `news_assessments_latest.json` (filtered by critic approval)
**Output:** `digest_draft.md`

**Draft Structure:**
```markdown
# ВОЕННО-ПОЛИТИЧЕСКАЯ СВОДКА

## [Главный тезис периода]

### Активные конфликты (Украина, Ближний Восток)
1. Тезис события 1 [1]
2. Тезис события 2 [2]

### Европа/NATO/США
3. Тезис события 3 [3]

## ИСТОЧНИКИ
- https://example.com/article
- https://telegram.example/post
```

**Key Features:**
- `[N]` markers reference event order in document
- Sources listed at end with URLs
- Paragraphs ordered by significance and region

### Stage 4: Draft → Final Markdown

**Input:** `digest_draft.md`
**Output:** `digest_final.md`

**Final Structure:** Same as draft, but polished per editorial rules.

### Stage 5: Final → Telegram Message

**Input:** `digest_final.md`
**Output:** Telegram message in chat `-1002470465572`

**Delivery Log Entry:**
```json
{
  "ts_utc": "2026-05-21T05:36:00Z",
  "status": "sent",
  "idempotency_key": "digest-20260521-0530",
  "attempt": 1,
  "message_id": 123456789
}
```

### Stage 6: Final → Email Queue

**Input:** `digest_final.md`
**Output:** Queued in `email_outbox/pending/`

**Email Format:**
- `{id}.eml`: MIME email with digest content
- `{id}.meta.json`: Metadata about delivery attempt

## Artifact Directory Structure

```
digest/
├── runtime/
│   ├── pipeline/
│   │   └── <run_id>/
│   │       ├── evidence_table_latest.json      # Stage 1 output
│   │       ├── news_assessments_latest.json    # Stage 2 merged output
│   │       └── item_<event_id>/
│   │           ├── event_in.json               # Raw input event
│   │           ├── final_assessment.json       # Stage 2 per-event output
│   │           ├── stage_author.json           # Intermediate (for resume)
│   │           ├── stage_editor.json           # Intermediate (for resume)
│   │           ├── stage_critic.json           # Intermediate (for resume)
│   │           └── stage_analyst.json          # Intermediate (for resume)
│   │
│   ├── telegram_send.log                       # Stage 5 delivery log
│   ├── email_outbox/
│   │   ├── pending/
│   │   │   ├── <id>.eml                        # Email content
│   │   │   └── <id>.meta.json                  # Metadata
│   │   ├── sent/
│   │   └── failed/
│   │
│   └── locks/
│       └── digest_pipeline_daily_full.lock     # Pipeline lock file
│
├── scripts/
│   ├── collect_sources.py                      # Stage 1
│   ├── digest_pipeline_orchestrator.py         # Stage 2
│   ├── assemble_digest.py                      # Stage 3
│   ├── editorial_chain.py                      # Stage 4
│   ├── digest_telegram_send.py                 # Stage 5
│   └── email_outbox.py                         # Stage 6
│
├── references/
│   └── russian-editorial-rules.md              # Editorial style guide
│
└── operational_commands.md                      # Command reference
```

## File Naming Conventions

### Run IDs
Format: `digest-run-YYYYMMDD-HHMM`
Examples:
- `digest-run-20260521-0530` (morning digest)
- `digest-run-20260521-1730` (evening digest)
- `digest-run-20260521-0700` (weekly digest, Monday)

### Event IDs
UUID v4 format: `a1b2c3d4-e5f6-7890-abcd-ef1234567890`

### Stage Files
Format: `stage_<role>.json`
Examples:
- `stage_event_author.json`
- `stage_event_editor.json`
- `stage_event_critic.json`
- `stage_event_analyst.json`

## Artifact Lifecycle

### Retention Policy

| Artifact | Max Age | Cleanup Trigger |
|----------|---------|-----------------|
| Pipeline run artifacts | 24 hours | Next morning cleanup cron |
| Email outbox pending | 6 hours | Auto-fail after max age |
| Email outbox sent | 7 days | Manual cleanup |
| Email outbox failed | 30 days | Manual review |

### Cleanup Script

**Cron Job:** `04:10 daily`

**Actions:**
1. Remove pipeline runs older than 24 hours
2. Clear email outbox entries older than max age
3. Archive failed emails for review

## Key Validation Points

### Event Input Validation
- `event_id`: Must be valid UUID
- `source_url`: Must be non-empty string
- `body` or `full_text`: At least one must be present
- `published_at`: Valid ISO 8601 timestamp

### Assessment Output Validation
- `title`: Non-empty, ≤400 chars
- `thesis`: Non-empty, meaningful content
- `significance_1_10`: Integer 1-10
- `confidence`: Float 0.0-1.0
- `citations`: Array with at least one entry

### Draft Markdown Validation
- Starts with `# ВОЕННО-ПОЛИТИЧЕСКАЯ СВОДКА`
- Contains `[N]` markers for each fact
- Ends with `## ИСТОЧНИКИ` section

## Debugging by Stage

### Stage 1 Issues (Collection)
**Symptoms:** Missing events, empty evidence table
**Check:** Source feed availability, time window calculation
**Log:** `collect_sources.log`

### Stage 2 Issues (Orchestration)
**Symptoms:** Events dropped, cascade failures
**Check:** `final_assessment.json` for error_reason field
**Log:** Delegate logs in `digest/runtime/pipeline/<run_id>/item_<event_id>/`

### Stage 3 Issues (Assembly)
**Symptoms:** Missing sections, malformed markdown
**Check:** `assemble_digest.py` output, approved events count
**Log:** Assembly run log

### Stage 4 Issues (Editorial)
**Symptoms:** Style violations, terminology errors
**Check:** Editorial rules application, agent responses
**Log:** Editorial chain logs

### Stage 5 Issues (Telegram)
**Symptoms:** Delivery failures, duplicate messages
**Check:** Idempotency key usage, message_id in log
**Log:** `telegram_send.log`

### Stage 6 Issues (Email)
**Symptoms:** Emails not sent, queue buildup
**Check:** Outbox directories, SMTP credentials, max age policy
**Log:** `email_outbox/outbox.log`

## Related Documentation

- `military-digest-architecture/SKILL.md`: Complete architecture reference
- `cascade-fallback-patterns.md`: Fallback mechanisms and toolset selection
- `operational_commands.md`: Command-line interface reference