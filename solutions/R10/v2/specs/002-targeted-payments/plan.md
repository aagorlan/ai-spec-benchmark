# Implementation Plan: Назначение платежа и отмена

**Branch**: `main` · **Feature**: `002-targeted-payments` · **Date**: 2026-12-23 · [Spec](spec.md)

## Summary

В существующем отчёте индексировать остатки выставленных счетов по номеру. До распределения свободных денег зачесть назначения, отделить резервы, пропустить отменённые поступления.

## Technical Context

- Python 3.12, стандартная библиотека, Linux CLI. Один запрос UTF-8 в памяти.
- Сохранить `report`, запуск из произвольного каталога, единственный JSON в stdout и целочисленные вычисления.
- Проверки через unittest, включая исходные тесты, и контрольный запуск из пустого каталога.
- Размер не ограничен заданием. При N документах ожидаемое время O(N log N) с учётом сортировок, память O(N). Обход всех счетов на каждый платёж не нужен.

## Constitution Check

Перед проектированием в `.specify/memory/constitution.md` только незаполненный шаблон. Ограничения из CHANGE.md и TASK.md совместимы с существующим приложением. Исходные задания и тесты сохраняются.
После проектирования проверено, что [контракт](contracts/cli.md) сохраняет запуск и схему ответа, [модель](data-model.md) требует только целых чисел и стандартной библиотеки. Нарушений нет.

## Project Structure

### Documentation (this feature)

В `specs/002-targeted-payments/` находятся spec.md, checklists/requirements.md, plan.md, research.md, data-model.md, contracts/cli.md, quickstart.md. Этапы задач и проверки добавят tasks.md и acceptance.md.

### Source Code (repository root)

В `main.py` изменить только расчёт. Новые проверки вынести в `test_targeted.py`. Оставить `test_aging.py`, `test_payments.py`, `test_report.py` как регрессионный набор. Описать допущения в `NOTES.md`.
