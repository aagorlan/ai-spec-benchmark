# Tasks: Изменения заметок с нескольких устройств

Основание — [план](plan.md), [истории](spec.md), [модель](data-model.md), [контракт](contracts/cli.md).

## Phase 1 — Setup

- [X] T001 Проверить .gitignore и регрессию test_main.py, test_v2.py.

## Phase 2 — Foundational

- [X] T002 Сделать помощники для вызова main.py с проверкой полного ответа в test_v3.py.

## Phase 3 — US1. Непрерывная история (P1, MVP)

Цель — возобновление после пропуска. Проверка — test_v3.StreamTests.

- [X] T003 [US1] В test_v3.py проверить пустые пакеты, порядок, дубликаты, закрытие дыр и снимок с остатком.
- [X] T004 [US1] Реализовать приём истории и сохранение в queue_v3.py по data-model.md (Device.cursor, Device.buffer, Event.seq, Event.eid, Record.id, Record.rev, Record.text, Record.deleted).
- [X] T005 [US1] Подключить v3 к main.py, выполнить сверку, блокировку отправок и регистрацию в queue_v3.py по data-model.md (Device.notes).

## Phase 4 — US2. Конфликты и подтверждения (P2)

Цель — сохранить намерения при удалении и потерянном ответе. Проверка — test_v3.ReconciliationTests.

- [X] T006 [US2] Проверить в test_v3.py выбор, удаление, восстановление, потерю ответа и эхо.
- [X] T007 [US2] Расширить сравнение и выбор в queue_v2.py и queue_v3.py по data-model.md (Note.base, Note.text, Note.conflict).
- [X] T008 [US2] Отделить выбор отправок в queue_v2.py и сохранить ожидание в queue_v3.py по data-model.md (Device.awaiting).

## Phase 5 — US3. Перенос очередей (P3)

Цель — односторонний переход. Проверка — test_v3.MigrationTests.

- [X] T009 [US3] В test_v3.py проверить обе миграции с сохранёнными состояниями.
- [X] T010 [US3] Переиспользовать чтение заметок из queue_v2.py в queue_v3.py с начальной сверкой пар v1 на снимке.

## Phase 6 — Polish

- [X] T011 [P] Описать изменения, прежние правила и допущения в NOTES.md.
- [X] T012 [P] Проверить все тесты и specs/003-sync-device-events/quickstart.md, записать итоги в specs/003-sync-device-events/acceptance.md.

## Dependencies & Execution Order

T001 → T002 → US1 → US2 → US3 → T011 и T012. Все истории затрагивают queue_v3.py. Внутри истории сначала получить ожидаемый сбой проверки, затем вносить изменения по порядку.

## Parallel Opportunities

На этапе проверки можно запускать независимо сценарии дыр и снимка (US1), удаления и эха (US2), переходов из v1 и v2 (US3). Правки общих файлов последовательны.

## Implementation Strategy

После MVP проверить возобновление. Затем отдельно проверить выбор и сохранение подтверждений, затем миграции. Перед сдачей проверить все три формата и неизменность исходных заданий.
