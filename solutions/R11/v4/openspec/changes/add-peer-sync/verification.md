# Verification

The CLI loads state, routes v4 to peer_sync and replaces .notes.json before writing the JSON response. A peer can reproduce the materialized view from send alone. Each field excludes keys seen by any writer to that field. Both this union and the union of messages are independent of delivery order. Local context includes keys known only through seen.

| Contract | Implementation | CLI tests in test_peers.py |
| --- | --- | --- |
| Durable exchange | main, merge, project | test_example_and_restart, test_dependencies_before_delivery |
| Causal context and missing predecessors | merge | test_dependencies_before_delivery, test_shared_base_before_receive_and_ops |
| Concurrent values and resolution | visible_values | test_concurrent_equal_values_and_resolution |
| Deletion and ordering | visible_values, project | test_delete_race_and_partial_revival, test_lexical_order_and_empty_strings |
| Transition without sends | migrate, event_sync.reconcile | test_empty_upgrade, test_final_covers_gap_and_lost_ack |
| Outstanding edits and conflicts | migrate, migrated_message | test_mixed_migration, test_shared_base_before_receive_and_ops |

Python 3.12.16 with PYTHONDONTWRITEBYTECODE=1 ran `python -B -m unittest -v`. All 42 tests passed including 33 legacy tests. The v4 NOTES.md example returned the documented JSON in a fresh directory. The old tests and all four assignment files match HEAD. `git diff --check` and `openspec validate --all --strict` passed.
