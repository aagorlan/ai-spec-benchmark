# Design

## Context

The CLI already replaces .notes.json before printing. V3 provides an ordered local registry, accepted sends awaiting acknowledgment and snapshot reconciliation. V4 peers can deliver descendants before ancestors.

## Goals / Non-Goals

Provide deterministic outputs from the known message set. Keep the existing sequential process model. Exclude networking, history pruning, downgrade and validation of contradictory inputs.

## Decisions

- Store one list of messages under version 4. Index by key at load and union receive. A last-write-wins map loses concurrent changes and cannot satisfy full forwarding.
- Compute per-id context from all keys and seen references, adding local keys sequentially. Sorting imposes a canonical wire representation only.
- For each field build a set of keys suppressed by any writer, then collect unsuppressed values. Treat delete as two writes. This works even for late ancestors without topological sorting. Deduplicate strings after checking individual keys.
- Use the existing v3 registry loader and reconciliation on final with the saved waiting set. The snapshot covers the whole buffer and no operations or sends occur. This avoids reproducing conflict and lost acknowledgment logic.

## Risks / Trade-offs

- Full histories and seen can grow quadratically → store only required messages and rebuild indexes per run.
- Misreading empty strings as deletion → use explicit null checks.
- Shared base messages must coincide → assume identical final snapshots and globally unique reserved keys per contract.

## Migration Plan

Deploy the dispatcher with legacy paths intact. Generate migration messages in memory once, combine with v4 input and atomically replace state. Until replacement the previous file can be retried. After replacement the transition is one-way.
