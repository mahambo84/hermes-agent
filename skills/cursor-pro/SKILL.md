---
name: cursor-pro
description: Delegate heavy coding to Cursor Pro models via ACP or headless CLI.
version: 1.0.0
author: Local Workflow
license: MIT
metadata:
  hermes:
    tags: [coding, cursor, acp, delegation, pro-models]
    category: devops
---

# Cursor Pro Coder

Use the local `cursor-agent` CLI (authenticated with a Cursor Pro subscription)
to offload coding work to frontier models (Claude Opus, GPT-5.x, Codex,
Composer). The local Hermes brain stays the orchestrator; Cursor Pro does the
heavy reasoning and the file/terminal edits.

This skill does NOT replace normal local edits for small changes — reach for it
only when a task benefits from a frontier model or full agentic coding.

> [!IMPORTANT]
> The default local orchestrator (`qwen/qwen3.5-9b`) is too weak to reliably
> drive Cursor: it tends to call `delegate_task` WITHOUT `acp_command` (so the
> subagent runs on qwen again) and may fabricate a "done, tests passed" answer
> WITHOUT calling any tool. Always confirm real work happened (files on disk,
> git diff, test output) — never trust a success message at face value. The
> most reliable way to use Cursor from a chat session is Path 0 below.

## Path 0 (recommended for Web/Telegram): make Cursor Pro the session brain

Instead of asking the weak orchestrator to delegate, switch the whole session's
model to Cursor Pro. Then the strong Cursor model itself reasons and calls
Hermes' tools, so it actually writes files / runs tests (verified end-to-end).

In the chat (Web GUI or Telegram), send:

```text
/model copilot-acp --provider copilot-acp
```

Then give the coding task normally ("создай в <repo> файл … и тесты, прогони
их"). To return to the local default afterwards:

```text
/model qwen/qwen3.5-9b --provider custom
```
(or `/new` to start a fresh session on the config default).

Requirements (already configured here):
- `~/.hermes/.env` sets `HERMES_COPILOT_ACP_COMMAND=/home/maksim/.local/bin/cursor-agent`
  and `HERMES_COPILOT_ACP_ARGS=acp` (selecting provider `copilot-acp` spawns
  `cursor-agent acp`).
- The gateway must be restarted after editing `.env` so the vars load.
- Cursor uses its CLI default model (`auto`) over ACP.

## When to Use

- Large refactors, multi-file features, complex bug hunts.
- Tasks that need a frontier coding model (Opus 4.8, GPT-5.5, Codex 5.3).
- "Implement this in the repo and run the tests" — full autonomous coding.
- The user explicitly asks to use Cursor / Cursor Pro / a specific Pro model.

## Prerequisites

- `cursor-agent` installed at `/home/maksim/.local/bin/cursor-agent` (also on PATH).
- Logged in with the Pro subscription. Verify with `terminal`:
  `/home/maksim/.local/bin/cursor-agent status` -> must show `Logged in as ...`.
- List available models: `/home/maksim/.local/bin/cursor-agent --list-models`.

## Two Execution Paths

### Path 1 (preferred for real coding): headless full-agent via `terminal`

Cursor runs as a complete autonomous coder with its own tools (edits files,
runs shell, uses codebase context) using Pro models. Run inside the target
repo directory.

```bash
/home/maksim/.local/bin/cursor-agent -p "<clear coding goal>" \
  --output-format text \
  --model auto \
  --trust
```

- Default to `--model auto` (included/unlimited on Pro). Pass a named model
  (e.g. `gpt-5.3-codex`, `claude-opus-4-8-thinking-high`) ONLY when the user
  explicitly wants it — named frontier models consume Pro usage limits.
- Always pass `--trust` so the headless run does not stop on the
  workspace-trust prompt.
- Add `--force` (alias `--yolo`) ONLY when full command autonomy is desired;
  prefer omitting it and let Hermes approvals gate risky shell commands.
- Always set the working directory to the project (a git repo is ideal); never
  run it from `$HOME` or a system path.
- For long tasks, launch via `terminal(background=true, notify_on_complete=true)`
  so it can outlive the current turn.
- Use `--output-format json` when you need to parse the result programmatically.

#### Cursor execution modes (headless only)

`cursor-agent` supports exactly three modes; pass them in Path 1:

- `agent` — default; edits files and runs commands.
- `plan` — `--mode plan` (or `--plan`): read-only, analyzes and proposes a plan,
  makes NO edits.
- `ask` — `--mode ask`: read-only Q&A / explanations.

`debug` and `multitask` are NOT `cursor-agent` modes (they are Cursor IDE /
assistant features) — do not pass them to the CLI. Mode selection works in the
headless `-p` path; the ACP path (Path 2) always runs in `agent` mode.

Plan-mode example (use `--output-format json` — `plan` mode prints nothing
with `text`; the plan is in the JSON `result` field):

```bash
/home/maksim/.local/bin/cursor-agent -p "Propose a refactor plan for <area>" \
  --output-format json --model auto --mode plan --trust
```

`ask` mode works with plain `--output-format text`. `agent` mode also works
with `text` (default).

### Path 2: ACP delegation via `delegate_task` (Pro model as the sub-agent brain)

Spawns a Hermes subagent whose model backend is Cursor Pro over ACP. Hermes
drives its own toolset; each turn is one ACP `session/new` + `session/prompt`
(short-lived sessions sidestep the known Cursor `session/load` bug).

```text
delegate_task(
    goal="<clear coding goal with full context>",
    toolsets=["terminal", "file", "search"],
    acp_command="/home/maksim/.local/bin/cursor-agent",
    acp_args=["acp"],
)
```

- Use this when you want Hermes' own tools/loop but a Pro model doing the
  thinking, or to run several coding sub-agents in parallel via the batch
  `tasks=[...]` form.
- Bump `delegation.child_timeout_seconds` in `config.yaml` for long sessions.
- Model/mode are NOT controllable per-call here: the ACP path uses the Cursor
  CLI default model (currently `auto`) and always runs in `agent` mode. For an
  explicit model or `plan`/`ask` mode, use Path 1.
- RELIABILITY CAVEAT: when the orchestrator is the weak local qwen, this path
  is fragile — qwen often omits `acp_command` (delegating back to qwen) or
  hallucinates success. Prefer Path 0 (switch the session model) for chat-driven
  coding; use Path 2 only from a stronger orchestrator or when you can verify.

## Manual invocation (Telegram / Web / CLI)

The user can trigger this skill on demand:

- BEST (chat): `/model copilot-acp --provider copilot-acp` then state the task —
  see Path 0. This is the only path that does not depend on the weak qwen
  orchestrator choosing to delegate correctly.
- `/cursor <task>` — quick alias for `/cursor-pro` (configured in `config.yaml`).
- Natural language: "через Cursor …", "use Cursor Pro to …", "поручи Cursor …".

When invoked, prefer Path 0 for chat-driven coding; use Path 1 (headless
`--model auto`) for real coding in a specific repo when you control the
`terminal` directly; use Path 2 for a Pro-brained sub-agent or parallel
batches from a strong orchestrator.

## Model Selection

Default is `auto` (included/unlimited on Pro; Cursor routes to a model).
Override with `--model` (Path 1 only) when the user explicitly asks — named
models below consume Pro usage limits:

| Goal | Model |
|---|---|
| Default — let Cursor route (no limit cost) | `auto` |
| Cheap/fast | `composer-2.5-fast` |
| General coding | `gpt-5.3-codex` |
| Hard coding / high effort | `gpt-5.3-codex-high` |
| Deep reasoning / architecture | `claude-opus-4-8-thinking-high` |
| Long-context big repo | `gpt-5.5-high` |

## Pitfalls

- Headless `-p` without `--trust` stops at the workspace-trust gate (exit 1).
- Do not put secrets/tokens in the goal text.
- Cursor edits files on disk directly in Path 1 — confirm the cwd is correct
  and ideally version-controlled before launching.
- `--force`/`--yolo` removes command confirmations inside Cursor; use sparingly.

## Verification

- `/home/maksim/.local/bin/cursor-agent status` confirms the Pro session.
- After a run, inspect the git diff in the project to review Cursor's edits.
