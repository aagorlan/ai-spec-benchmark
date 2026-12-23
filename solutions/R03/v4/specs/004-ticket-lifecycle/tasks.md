# Tasks: Жизненный цикл заявки

## Phase 1: Setup
- [X] T001 Проверить Python и исходные test_*.py, добавить tickets.sqlite3 в .gitignore.

## Phase 2: Foundational
- [X] T002 Выделить общие потоки рабочих интервалов в schedule.py и centers.py, сохранить интерфейс main.py и проверить регрессию.

## Phase 3: User Story 1 (P1, MVP)
Цель и проверка — сводка FOUR, два id и просмотр назад.
- [X] T003 [US1] Добавить тесты истории и ответа в test_tickets.py.
- [X] T004 [US1] Сохранить журнал в tickets.py по data-model.md (Ticket.id, Ticket.open, Event.at, Event.sequence).
- [X] T005 [US1] Подключить воспроизведение и reply в tickets.py и main.py по data-model.md (Counter.used, Counter.state, Counter.breached).

## Phase 4: User Story 2 (P2)
Цель и проверка — исключение ожидания и закрытого промежутка в круглосуточном режиме.
- [X] T006 [US2] Проверить остановки и повторные открытия в test_tickets.py.
- [X] T007 [US2] Обработать переходы в tickets.py по data-model.md (Event.op, Counter.state).

## Phase 5: User Story 3 (P3)
Цель и проверка — передача между графиками и кратковременное превышение.
- [X] T008 [US3] Проверить смены команд и приоритетов в test_tickets.py.
- [X] T009 [US3] Реализовать transfer и priority в tickets.py по data-model.md (Counter.limit, Counter.breached).

## Phase 6: Polish
- [X] T010 [P] Описать изменения, допущения и сохранённые правила в NOTES.md.
- [X] T011 [P] Запустить все test_*.py и quickstart.md, записать результаты в specs/004-ticket-lifecycle/acceptance.md.

## Dependencies & Execution Order

T001 → T002 → US1 → US2 → US3 → T010 и T011. Не править один файл одновременно. В каждой истории сначала запустить новый тест и подтвердить ожидаемое падение, затем реализовать и повторить.

## Parallel Examples

В US1 можно одновременно проверять пример и изоляцию, в US2 паузу и повторное открытие, в US3 перенос и превышение. Каждый тест использует собственную временную папку.

## Implementation Strategy

После MVP проверить сохранность истории. Затем добавлять переходы и смену условий, повторяя пройденные сценарии.
