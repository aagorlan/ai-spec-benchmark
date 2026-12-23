# Tasks: Распределённая поддержка

Основание — [план](plan.md), [истории](spec.md), [модель](data-model.md), [контракт](contracts/cli.md), [исследование](research.md) и [запуск](quickstart.md).

## Phase 1: Setup

- [X] T001 Проверить версию Python, .gitignore и исходный прогон test_main.py и test_tariffs.py.

## Phase 2: Foundational

- [X] T002 Создать в test_centers.py общую проверку запуска main.py из пустого каталога с одним ответом UTF-8.

## Phase 3: User Story 1 (P1, MVP)

Цель — посчитать единый срок по обычной неделе. Отдельная проверка — NetworkTests, включая 10:15 из NEXT.md.

- [X] T003 [US1] В test_centers.py проверить перерыв, перестановки, вложенные и смежные смены, границы закрытия, все тарифы и приоритет сети над общими исключениями.
- [X] T004 [US1] В centers.py получить упорядоченные интервалы UTC по data-model.md для Center.offset, Center.week, Shift.start, Shift.end.
- [X] T005 [US1] В centers.py отобрать центры и реализовать слияние по data-model.md для Center.id, Center.tariffs, Request.tariff, Request.minutes и Response.due.
- [X] T006 [US1] В main.py выбрать режим до общих исключений по data-model.md для Request.start и Request.centers, проверить NetworkTests.

## Phase 4: User Story 2 (P2)

Цель — применять исключения по местной дате. Отдельная проверка — LocalDateTests и сверка сетевого результата с независимым подсчётом.

- [X] T007 [US2] Добавить в test_centers.py проверки крайних сдвигов, 24:00, разовых открытий, пустых и отменённых смен, праздников.
- [X] T008 [US2] В centers.py реализовать замены, праздники и конечную последовательность при пустой неделе по data-model.md для Center.holidays и Center.calendar. Запустить LocalDateTests.
- [X] T009 [US2] Сравнить в test_centers.py сроки смешанной сети с поминутным эталоном, включая 10 000 минут.

## Phase 5: User Story 3 (P3)

Цель — сохранить поведение без сети. Отдельная проверка — старые тесты и сравнение с пустым списком центров.

- [X] T010 [P] [US3] В test_centers.py проверить прежние сценарии с пустым списком центров и без него.
- [X] T011 [P] [US3] Проверить неизменность старой функции deadline в main.py и запустить test_main.py и test_tariffs.py без правок.

## Phase 6: Polish

- [X] T012 Записать сохранённые и пересмотренные правила, примеры и допущения в NOTES.md.
- [X] T013 Выполнить весь набор тестов и specs/003-distributed-support/quickstart.md, проверить сохранность заданий, записать итоги по SC-001…004 в specs/003-distributed-support/acceptance.md.

## Dependencies & Execution Order

T001 → T002 → US1 → US2 → приёмка. US3 можно проверять после US1 независимо от US2. Внутри истории сначала запускаются тесты, потом вносятся необходимые изменения. Изменения одного файла последовательны.

## Parallel Examples

Независимые прогоны — пример NEXT.md и перестановки (US1), крайние сдвиги и високосная дата (US2), T010 и T011 (US3).

## Implementation Strategy

После базового расчёта US1 отдельно проверить обычные недели. Добавить замены US2, сверить совместимость US3 и выполнить финальную приёмку.
