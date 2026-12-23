# Proposal

## Why

Independent devices need to exchange notes without a shared server or delivery order. Concurrent writes must survive until a user has seen and resolved them.

## What Changes

- Accept opt-in v4 requests and forward the full persistent message history.
- Track causality per note and present independent sets of concurrent field values, including deletions.
- Convert a v3 device once using its final server snapshot, preserving outstanding intentions.
- Preserve all v1 through v3 requests and responses before transition.

## Capabilities

### New Capabilities
- `peer-sync` covers exchange, projection and migration of notes on one persistent node.

### Modified Capabilities

None.

## Impact

Extend the main CLI dispatcher and .notes.json format with v4, reuse v3 reconciliation, add Python standard library tests and update NOTES.md. No network service or new dependency is required.
