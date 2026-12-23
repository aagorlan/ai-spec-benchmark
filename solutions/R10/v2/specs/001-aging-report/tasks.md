# Tasks: Долги и авансы клиентов

Основа — [план](plan.md), [спецификация](spec.md), [контракт](contracts/cli.md), [исследование](research.md). Пути от корня проекта.

## Phase 1 — Setup

- [X] T001 Настроить .gitignore для Python и записать допущения в NOTES.md.

## Phase 2 — Foundational

- [X] T002 Создать в main.py точку входа по contracts/cli.md для [data-model.md](data-model.md) Request.as_of, Request.invoices, Request.payments и общий отбор документов.

## Phase 3 — US1 Возраст долга (P1, MVP)

Цель — увидеть долг без оплат. Контроль через семь дат, в том числе високосный февраль.

- [X] T003 [P] [US1] Проверить в test_aging.py сроки, отбор счетов и границы интервалов.
- [X] T004 [US1] Сгруппировать счета в main.py и рассчитать остатки по [data-model.md](data-model.md) Invoice.issued, Invoice.client, Invoice.amount, Invoice.due, Row.current, Row.d1_30, Row.d31_60, Row.d61_plus.

## Phase 4 — US2 Зачёт денег (P1)

Цель — получить остатки после всех оплат. Контроль через пример задания, аванс, частичное погашение и переплату.

- [X] T005 [P] [US2] Добавить в test_payments.py проверки авансов, очередности погашения, точности и границы отчёта.
- [X] T006 [US2] В main.py суммировать платежи, зачесть их в порядке срока и номера и вывести остаток денег по [data-model.md](data-model.md) Payment.client, Payment.amount, Payment.date, Invoice.id, Invoice.due, Row.advance.

## Phase 5 — US3 Состав отчёта (P2)

Цель — однозначные строки для всех клиентов. Контроль через пустой ввод документов, повторы и перестановки из пустой папки.

- [X] T007 [P] [US3] В test_report.py проверить единственный JSON, повторы, сортировку, изоляцию и нулевой баланс.
- [X] T008 [US3] В main.py устранить повторы отдельно по видам и упорядочить объединение клиентов по [data-model.md](data-model.md) Invoice.id, Payment.id, Row.client.

## Phase 6 — Polish

- [X] T009 Выполнить все тесты и specs/001-aging-report/quickstart.md, записать сверку SC-001–003 в specs/001-aging-report/acceptance.md.

## Dependencies & Execution Order

T001 → T002 → US1 → US2 → US3 → T009. Изменения main.py последовательны. Тестовые файлы независимы.

## Parallel Opportunities

После T002 для US1 можно писать T003 одновременно с T005, для US2 — T005 вместе с T007, для US3 — T007 вместе с T003. Все тесты проверять до соответствующей реализации и повторять после неё.

## Implementation Strategy

Сначала проверить MVP на неоплаченных счетах, затем зачёт и сверку итогового списка. Запускать каждый набор отдельно и в конце вместе.
