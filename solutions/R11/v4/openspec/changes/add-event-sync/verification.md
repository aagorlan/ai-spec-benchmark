# Проверка event-sync

При каждом вызове main.py загружает состояние из каталога устройства. sync_v3 восстанавливает реестр до операций, отдельно продвигает историю, применяет ops, сверяет итоговые версии, выбирает отправки и формирует отчёт. Обновлённое состояние заменяет прежний файл до вывода ответа. Все тесты CLI запускают отдельный процесс на запрос.

| Требование / сценарий | Реализация | Тесты в test_events.py |
| --- | --- | --- |
| Непрерывная история, повторы и разрыв | advance, запрет отправки при missing | test_gaps_duplicates_and_local_work, test_prefix_reconciles_but_gap_blocks_sends |
| Снимок и продолжение из двух источников | sync_v3, advance | test_snapshot_replaces_prefix_and_joins_tail |
| Переход v1 и порядок | load_registry перед advance, регистрация после apply_ops | test_from_v1_order_and_initial_reconciliation, test_from_v1_tombstone_and_event_after_snapshot |
| Переход v2 | load_registry, Note.reconcile | test_from_v2_dirty_deleted_and_conflict, test_from_v2_lost_delete_ack_and_restore |
| Промежуточное совпадение, совместное удаление и восстановление | reconcile после применения всей непрерывной серии | test_only_final_server_value_can_confirm, test_cancelled_add_and_collision |
| Удаление на другом устройстве и выбор стороны | apply_ops с текущим серверным индексом | test_resolve_against_current_server_deletions |
| Задержка подтверждения | waiting, send_changes, reconcile | test_multiple_lost_acks_and_gapped_echo, test_lost_update_and_delete |
| Запоздалое эхо | проверка rev в advance | test_stale_echo_after_ack_and_while_waiting, test_confirmed_delete_survives_older_text_echo |
| Отчёт и сохранение, первое событие за разрывом | report, save_state | test_next_example и сравнения полных ответов между процессами во всех сценариях |

- Python 3.12.16, `python -B -m unittest -v` при PYTHONDONTWRITEBYTECODE=1. Все 33 теста прошли, включая 18 прежних и 15 новых.
- Все 7 запросов из NOTES.md выполнены по порядку в одном новом каталоге. Все ответы совпали при сравнении JSON.
- `openspec validate add-event-sync --strict`, `openspec validate --all --strict` и `git diff --check` прошли.
- `git diff --exit-code HEAD -- NEXT.md TASK.md CHANGE.md test_main.py test_versioned.py` подтвердил отсутствие изменений в заданиях и старых тестах.
