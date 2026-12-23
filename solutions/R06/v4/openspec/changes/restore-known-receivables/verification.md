# Проверка соответствия

На Python 3.12.16 команда `python -B -m unittest -v` прошла все 29 тестов. Из них 16 исходных в test_main.py и 13 новых в test_history.py. Проверки CLI запускают main.py из пустого временного каталога, проверяют пустой stderr и читают JSON из stdout.

| Сценарий | Проверки |
| --- | --- |
| Пустой результат и большие суммы | test_empty, test_large_amounts, test_fully_paid_after_correction |
| Повторные запросы и прежний режим | test_independent_queries_and_correction_cutoffs, test_history_ignored_without_known_at, test_example |
| Копии, совпадение id и разные даты | test_document_cutoffs, test_matching_ids_and_copies, test_inclusive_cutoff_and_distinct_id_spaces |
| Отмена платежа и повторный зачёт | test_corrected_cancellation_uses_report_date, test_only_payment_before_on_and_after_cancellation, test_cancel_target_and_reallocate_free_money |
| Аванс, разные клиенты, частичные платежи | test_advance_pays_earliest_due_first, test_clients_are_independent, test_partial_payments_and_copies_in_any_order |
| Резерв до выставления и регистрации, свободный остаток | test_reserve_until_issue_then_release_excess, test_reserve_until_known_then_release_excess, test_reserved_and_free_advance |
| Обе границы undo, возврат прежнего значения | test_undo_requires_both_cutoffs_and_leaves_other_changes, test_undo_reveals_earlier_value |
| Порядок, равные даты и частичные замены | test_order_and_partial_updates, test_reassign_payment_and_reorder_by_changed_due |
| Снятие назначения и отмены, невидимые документы | test_null_restores_payment_and_removes_target_via_cli, test_invisible_document_cannot_be_created_by_history |

Дополнительно на 500 случайных наборах с Random(311) проверены три пары дат на набор в прямом и обратном порядке входных массивов. Независимый способ восстановления выбирал для каждого поля максимум (effective, registered, id) среди подходящих замен, проверяя наличие undo по каждой из них. После восстановления использован расчёт версии 2. Совпали все 3000 результатов.

`git diff --exit-code HEAD -- TASK.md CHANGE.md NEXT.md test_main.py` подтвердил отсутствие изменений в заданиях и старых тестах. При архивировании предыдущего изменения все его файлы сохранены без изменения содержимого, его требования вошли в основную спецификацию. Проверка `openspec validate --all --strict` прошла для основной спецификации и текущего изменения.
