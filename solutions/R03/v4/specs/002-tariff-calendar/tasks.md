# Tasks: Тарифы и календарь

Основаны на [плане](plan.md), [спецификации](spec.md), [контракте](contracts/cli.md) и [модели](data-model.md). Пути от корня проекта.

## Phase 1 — Setup

- [X] T001 Проверить версию Python, .gitignore и результаты test_main.py на исходной версии.

## Phase 2 — Foundational

- [X] T002 Создать в test_tariffs.py вспомогательный запуск main.py в пустом каталоге и контрольный пример прежнего CLI.

## Phase 3 — US1. Фактический календарь (P1, MVP)

Цель — сохранять обычный график и заменять отдельные даты. Проверка — тесты StandardTests, в том числе перенос на праздничную субботу.

- [X] T003 [US1] В test_tariffs.py проверить стандартный тариф, приоритеты, перенос остатка, выходной и короткие смены.
- [X] T004 [US1] В main.py разобрать ввод и сохранить вывод по data-model.md (Request.start, Request.minutes, Request.holidays, Request.tariff, Request.calendar, Shift.open, Shift.close, Result.due), реализовать выбор смены и проверить StandardTests.

## Phase 4 — US2. Ежедневная смена (P2)

Цель — считать время расширенного тарифа во все дни. Проверка — ExtendedTests с началом до открытия и в закрытие.

- [X] T005 [US2] В test_tariffs.py проверить границы extended и независимость от календаря и праздников.
- [X] T006 [US2] В main.py добавить выбор фиксированной смены для extended по data-model.md (Request.tariff) и проверить ExtendedTests.

## Phase 5 — US3. Круглосуточный отсчёт (P3)

Цель — непрерывный отсчёт. Проверка — PremiumTests через полночь, високосную дату и смену года.

- [X] T007 [US3] В test_tariffs.py проверить переходы дат, предельный лимит и игнорирование исключений premium.
- [X] T008 [US3] В main.py реализовать прямое сложение для premium по data-model.md (Request.tariff, Request.minutes) и проверить PremiumTests.

## Phase 6 — Polish

- [X] T009 [P] Описать запуск, допущения и новые тарифы в NOTES.md.
- [X] T010 [P] Выполнить specs/002-tariff-calendar/quickstart.md и записать проверку SC-001–004 в specs/002-tariff-calendar/acceptance.md.

## Dependencies & Execution Order

T001 → T002 → US1 → US2 → US3 → T009 и T010. В каждом блоке сначала увидеть ошибку на новом примере, затем изменить приложение и проверить блок независимо. Общие файлы править последовательно.

## Parallel examples

Для US1 можно одновременно запускать StandardTests и test_main.py, для US2 — ExtendedTests и StandardTests, для US3 — PremiumTests и ExtendedTests. В конце можно вести документацию одновременно с прогонами.

## Implementation Strategy

Завершить сначала календарь standard с прежним вводом, далее добавлять и проверять по одному тарифу, в конце проверить весь набор и неизменность обоих заданий.
