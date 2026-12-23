# Tasks — История отчёта

Основа — [план](plan.md), [спецификация](spec.md), [решения](research.md), [модель](data-model.md), [контракт](contracts/cli.md) и [пример](quickstart.md). Пути от корня проекта.

## Phase 1 — Setup

- [X] T001 Проверить версию Python, .gitignore и запустить старые тесты test_aging.py, test_payments.py, test_report.py, test_targeted.py.

## Phase 2 — Foundational

- [X] T002 Создать общие фикстуры и ожидаемые строки в test_history.py, проверить их на прежнем режиме main.py.

## Phase 3 — US1, P1, отбор документов (MVP)

Цель — раздельный учёт дат с пустой историей. Критерий VisibilityTests — резерв 90 переходит в оплату 60 и уменьшение прочего долга на 30.

- [X] T003 [US1] В test_history.py воспроизвести ошибки отбора по двум датам и резерва в CLI и report.
- [X] T004 [US1] В main.py передать параметры из CLI в report и расширить eligible согласно data-model.md (Request.as_of, Request.known_at, Request.history, Document.id, Document.client, Document.registered, Invoice.issued, Payment.date). Проверить VisibilityTests.

## Phase 4 — US2, P2, исправления

Цель — восстановление изменённых полей. Критерий CorrectionTests — изменение группы просрочки и переход от 70 к 100, перераспределение платежей после снятия ограничений.

- [X] T005 [US2] В test_history.py добавить и запустить проверки порядка, границ, совпадений номеров, замены и очистки полей.
- [X] T006 [US2] В main.py собрать замены в порядке истории по data-model.md (Entry.id, Entry.registered, Entry.effective, Change.kind, Change.doc, Change.set).
- [X] T007 [US2] В main.py применить замены перед проверкой отмены и расчётом согласно data-model.md (Invoice.amount, Invoice.due, Payment.amount, Payment.invoice_id, Payment.cancelled_on). Проверить CorrectionTests.

## Phase 5 — US3, P3, отзывы

Цель — воспроизводимость после отзыва. Критерий UndoTests — возврат прежнего срока с сохранением суммы 90, независимость запросов.

- [X] T008 [US3] В test_history.py проверить границы отзыва, независимость, копии, порядок и сохранение последующих полей.
- [X] T009 [US3] В main.py исключить отозванные исправления до объединения полей по data-model.md (Undo.undo). Проверить UndoTests.

## Phase 6 — Polish

- [X] T010 [P] Описать изменения, прежние правила и допущения в NOTES.md.
- [X] T011 [P] Запустить все test_*.py и сценарии specs/003-report-history/quickstart.md из пустого каталога для main.py.
- [X] T012 Проверить неизменность заданий, старых тестов и записать соответствие критериям в specs/003-report-history/acceptance.md.

## Dependencies & Execution Order

T001 → T002 → US1 → US2 → US3 → (T010 и T011) → T012. Все изменения в main.py последовательны. Примеры независимых запусков после каждой реализации — VisibilityTests и test_targeted.py для US1, CorrectionTests и test_aging.py для US2, UndoTests и test_report.py для US3.

## Implementation Strategy

После проверки исходной версии выполнять каждую историю по шагам. Сначала воспроизвести расхождение тестами, затем реализовать и повторить проверку. Первый работоспособный вариант охватывает пустую историю, следующие добавляют исправления и отзывы. В конце сверить все критерии.
