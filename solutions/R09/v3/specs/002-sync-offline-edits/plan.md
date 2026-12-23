# Implementation Plan: Офлайн-правки заметок

**Branch**: main | **Feature**: 002-sync-offline-edits | **Date**: 2026-12-23 | **Spec**: [spec.md](spec.md)

## Summary

Оставить прежнюю обработку v1. При запросе v2 загрузить локальную очередь, при необходимости перенести пары v1, применить операции, сверить все записи, отобрать пакет и учесть подтверждения. Сохранить результат до вывода.

## Technical Context

Python 3.12, стандартная библиотека, Linux, один последовательный запуск CLI на запрос. Состояние в .notes.json текущего каталога. Обход за линейное время относительно числа локальных и серверных записей и операций, до 1000 отправок. Проверки через unittest, subprocess и временные рабочие каталоги.

## Constitution Check

В .specify/memory/constitution.md остался незаполненный шаблон. До исследования и после проектирования проверены ограничения TASK.md и CHANGE.md. Зависимостей, сети, смены команды запуска и обратной миграции нет. Тесты v1 сохраняются.

## Project Structure

### Documentation (this feature)

В specs/002-sync-offline-edits/ находятся spec.md, checklists/requirements.md, plan.md, [research.md](research.md), [data-model.md](data-model.md), [contracts/cli.md](contracts/cli.md) и [quickstart.md](quickstart.md). Дальше добавятся tasks.md и acceptance.md.

### Source Code (repository root)

- main.py выбирает версию и обслуживает старую очередь.
- queue_v2.py реализует состояние, переходы и работу с файлом для новой версии.
- test_main.py остаётся без изменений. test_v2.py проверяет переход и последующие запуски.
- NOTES.md содержит инструкцию и допущения.
