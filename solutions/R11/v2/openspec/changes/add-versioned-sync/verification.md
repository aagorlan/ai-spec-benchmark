# Проверка versioned-sync

Обработчик v1 остался в main.py. Миграция в load_registry запускается до применения ops. Затем sync_v2 сверяет весь реестр независимо от лимита, вызывает send_changes и формирует группы в порядке регистрации. Состояние заменяется до записи в stdout.

| Требование | Проверки в test_versioned.py |
| --- | --- |
| Совместимость и переход | test_upgrade_v1_after_lost_ack, test_upgrade_original_file_with_distinct_keys и прежний test_main.py |
| Локальные операции | test_change_example, test_offline_edits_cancelled_creations_and_duplicates |
| Сверка и конфликты | test_reconcile_clean_and_concurrent_delete, test_matching_local_and_remote_edits_and_collision, test_pending_delete_conflicts_on_revision_change_even_with_same_text |
| Разрешение конфликта | test_resolve_against_current_snapshot, test_local_resolution_expires_on_another_external_edit |
| Отправка и потеря подтверждения | test_order_and_lost_create_update_delete |
| Отчёт v2 | test_mixed_groups_and_cancelled_collision |

- `python -B -m unittest -v` — прошли 7 прежних и 11 новых тестов.
- Четыре запуска из NOTES.md в новом каталоге — все ответы совпали с примерами при сравнении JSON.
- `openspec validate add-versioned-sync --strict` и `git diff --check` завершились успешно.
- TASK.md, CHANGE.md и test_main.py остались неизменными.
