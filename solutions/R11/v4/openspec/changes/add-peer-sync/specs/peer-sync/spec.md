# Spec Delta

## Purpose

Allow peers to forward a persistent history and expose concurrent note changes without coordination.

## ADDED Requirements

### Requirement: Durable exchange
Each valid v4 request SHALL return exactly records, deleted and send. The node SHALL persist and forward every distinct message unchanged, including received and superseded messages, sorted by key.

#### Scenario: Relay and replay
- **WHEN** a node receives the same messages in different orders across restarts
- **THEN** its full response is identical and a third node receiving send produces that response too

### Requirement: Causal context
The node SHALL accept receive immediately before processing ops in order. Each local message SHALL extend its operation with seen containing the sorted union of every earlier known key and seen for that id alone.

#### Scenario: Missing predecessor
- **WHEN** a message b mentions an undelivered a and the node writes c then d on that note
- **THEN** c sees a and b, d sees a, b and c, and send excludes a until received

### Requirement: Independent field values
Only another write to the same field seeing a key SHALL suppress that key's value. Each field with live strings SHALL show unique current strings in lexical order with any current null first.

#### Scenario: Concurrent writes
- **WHEN** three peers independently set text to A, B and A
- **THEN** both values appear once and setting title leaves both intact

#### Scenario: Resolution
- **WHEN** text is set after receiving all concurrent text variants
- **THEN** only the new text remains visible even after replay

### Requirement: Deletion and ordering
Deletion SHALL write null to title and text. Ids with no live strings SHALL appear only in deleted. Other ids SHALL appear only in records with fields containing strings. Both lists SHALL be sorted by id.

#### Scenario: Partial revival
- **WHEN** deletion races with a title write
- **THEN** title contains null followed by the string and a null-only text field is omitted

### Requirement: Transition
The CLI SHALL preserve v1–v3 behavior before transition. On first entry from populated v3 it SHALL reconcile final as a v3 snapshot without sending and create base/<id> messages with empty seen from all final texts or deletions before receive and ops.

#### Scenario: Gap and accepted send
- **WHEN** final covers a gap and a lost acknowledgment
- **THEN** both accepted and previously buffered records are represented by their final versions only

### Requirement: Migration of outstanding work
Each remaining dirty note SHALL add a text or deletion message local/<node>/<id> seeing its base only if present and conflict-free.

#### Scenario: Mixed work
- **WHEN** a local edit remains pending, another conflicts, a third note is new and a fourth creation was canceled without a base
- **THEN** only the first local message sees its base, the next two have empty seen and the canceled note produces no message
