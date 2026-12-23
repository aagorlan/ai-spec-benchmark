# Проверка соответствия

На Python 3.12.16 команда `python -B -m unittest -v` прошла 16 тестов, включая все 8 исходных. В тестах CLI запуск выполняется из пустого временного каталога. Строгая проверка `openspec validate --all --strict` успешно проверила основную спецификацию и изменение.

| Сценарий изменения | Проверки в test_main.py |
| --- | --- |
| Копии, совпадение идентификаторов и будущие документы | test_inclusive_cutoff_and_distinct_id_spaces, test_partial_payments_and_copies_in_any_order |
| Отмена единственного документа | test_only_payment_before_on_and_after_cancellation, test_same_day_cancellation_keeps_only_invoiced_client |
| Повторный зачёт свободных денег | test_cancel_target_and_reallocate_free_money |
| Аванс покрывает несколько счетов | test_advance_pays_earliest_due_first |
| Деньги остаются у своего клиента | test_clients_are_independent, test_reserved_and_free_advance |
| Несколько частичных платежей | test_partial_payments_and_copies_in_any_order, test_multiple_targets_excess_pays_oldest_first |
| Резерв и день выставления | test_reserve_until_issue_then_release_excess, test_cancel_reserve_before_issue |
| Резерв с остатком свободных денег | test_reserved_and_free_advance |

Дополнительно выполнено сравнение на 1000 случайных наборах (Random(1701), дата 2024-03-01). Независимый расчёт последовательно зачёл целевые платежи, сгруппировал долги по возрасту и распределил свободную сумму от старшей группы к младшей. Результат совпал с отчётом при перемешанном и обратном порядке документов. Для каждого клиента сумма долгов за вычетом аванса совпала с суммой выставленных счетов за вычетом активных платежей.

Проверка кода подтвердила сортировку счетов по `(due, id)`. В отчёте суммы с одинаковым сроком попадают в одну группу, поэтому отдельно наблюдать порядок по id нельзя. Задания TASK.md и CHANGE.md остались без изменений.
