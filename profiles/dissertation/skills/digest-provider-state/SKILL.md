---
name: digest-provider-state
description: Track and manage state of active digest provider
category: mlops
---

# Digest Provider State Tracker

## Current State

**Active Provider:** `custom:lmstudio`  
**Status:** `primary_healthy`  
**Last Local Healthy At:** `2026-04-29T13:53:51.565933+00:00`  \\n**Last Switch At:** 2026-04-29T11:22:49.892115+00:00 (reason: auto_return_to_primary)

## Purpose

Track and manage state of active digest provider for news aggregation system.

## State Fields

| Field | Description |
|-------|-------------|
| `active_provider` | Currently active provider identifier (e.g., 'custom:lmstudio') |
| `status` | Health status ('primary_healthy', 'degraded', 'unavailable', etc.) |
| `last_local_healthy_at` | Timestamp when last local provider was confirmed healthy |
| `last_switch_at` | Timestamp of most recent provider switch |
| `switch_reason` | Reason for the last switch (e.g., 'auto_return_to_primary') |

## Usage

This state is automatically updated by the digest provider system when:
- Provider health checks complete
- Automatic failover occurs
- Auto-return to primary succeeds
- Manual switches are performed