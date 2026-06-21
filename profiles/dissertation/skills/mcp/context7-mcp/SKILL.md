---
name: context7-mcp
description: Wrap Upstash Context7 MCP server as a local tool.
version: 1.0.2
category: mcp
skill:
  name: context7-mcp
  description: Wrap Upstash Context7 MCP server as a local tool.
  version: 1.0.2
  category: mcp
---

## Overview
This skill wraps the Upstash Context7 MCP server as a local tool for the Hermes agent.
It provides documentation lookup and code context features via the Model Context Protocol.

## Configuration
- `apiKey` (optional): Context7 API key. If omitted, the skill will use the key stored
  in memory during this session (provided earlier by the user).

## Usage
The skill exposes one primary tool:
- `resolve_context(query: string, language?: string, scope?: string)`
  Resolves documentation/context for the given query.

## Implementation
- The skill starts the `@upstash/context7-mcp` server as a subprocess on first request.
- Communication happens over stdio using JSON-RPC.
- The handler script is a Python 3 program (`scripts/context7_mcp.py`) that manages
  the subprocess lifecycle and forwards requests.
- If the server dies, the handler attempts to restart it before the next request.

## Files
- `scripts/context7_mcp.py` — main handler (preferred)
- `scripts/context7_handler.sh` — legacy shell handler (kept for compatibility)

## Environment
- `CONTEXT7_API_KEY` — API key for the MCP server (recommended)
- `HERMES_SKILL_CONTEXT7_DEBUG` — set to any value to enable debug logging

## Security
The API key is passed via environment variable to the subprocess and never logged.

## Health Checks
- First request triggers server startup; subsequent requests reuse the subprocess.
- SIGTERM/SIGINT triggers graceful shutdown: close stdin, SIGKILL, wait.

## Examples
```yaml
tools:
  - skill: context7-mcp
    apiKey: ${CONTEXT7_API_KEY}
```