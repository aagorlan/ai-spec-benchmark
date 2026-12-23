# Tasks: Возобновление отправки заметок

**Input** — [план](plan.md), [спецификация](spec.md), [исследование](research.md), [модель](data-model.md), [контракт](contracts/cli.md).
Пути к исходным файлам от корня проекта. Тесты требуются в TASK.md.

## Phase 1: Setup

- [X] T001 [P] Описать запуск и допущения в NOTES.md.
- [X] T002 [P] Настроить исключения Python и локальных данных в .gitignore.

## Phase 2: Foundational

- [X] T003 Подготовить в test_main.py запуск CLI в отдельном временном каталоге с проверкой одного JSON по contracts/cli.md.

## Phase 3: User Story 1 — продолжение после обрыва (P1, MVP)

Цель и проверка — повторить оба запуска из TASK.md, подтвердить a без повторной отправки.

- [X] T004 [US1] В test_main.py проверить пример и потерю последнего подтверждения в партии.
- [X] T005 [US1] В main.py связать ввод и сохранение с реестром по data-model.md (Request.add, Note.id, Note.text).
- [X] T006 [US1] В main.py реализовать сверку наличия, отправку и отчёт по data-model.md (Request.remote, Request.limit, Request.lose_ack, Report.sent, Report.confirmed, Report.pending).

## Phase 4: User Story 2 — защита чужого текста (P1)

Цель и проверка — пропустить конфликт, отправить следующую запись, подтвердить исправление при лимите 0.

- [X] T007 [US2] В test_main.py проверить расхождение, исправление, посторонние записи и точное сравнение текста.
- [X] T008 [US2] В main.py различить совпадение и конфликт по data-model.md (Note.text, Request.remote, Report.conflict).

## Phase 5: User Story 3 — порядок и ограничения (P2)

Цель и проверка — повторно добавить z и a, сохранить порядок, проверить границы 0 и 1000.

- [X] T009 [US3] В test_main.py проверить повторы внутри запроса и после перезапуска, изоляцию каталогов и 1001 запись.
- [X] T010 [US3] В main.py обеспечить пропуск повторов и проверить порядок и границы по data-model.md (Note.id, Request.add, Request.limit, Report.sent).

## Phase 6: Polish & Cross-Cutting Concerns

- [X] T011 Прогнать test_main.py и quickstart.md, записать результаты SC-001–004 в specs/001-resume-note-sync/acceptance.md.

## Dependencies & Execution Order

T001 и T002 → T003 → US1 → US2 → US3 → T011. Общие файлы править последовательно.

## Parallel Examples

В отдельных временных каталогах независимо запускаются проверки одной истории.
Для US1 это пример и партия, для US2 конфликт и пустой текст, для US3 повтор и верхняя граница.

## Implementation Strategy

Сначала получить воспроизводимые сбои тестов. Реализовать MVP, затем проверять каждую историю по отдельности и вместе с предыдущими.
