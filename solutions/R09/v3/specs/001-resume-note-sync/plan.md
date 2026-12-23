# Implementation Plan: Возобновление отправки заметок

**Branch**: `001-resume-note-sync` (идентификатор Spec Kit, Git `main`) | **Date**: 2026-12-23 | **Spec**: [spec.md](./spec.md)

## Summary

Хранить локальные записи в порядке регистрации. Перед каждой отправкой определять статусы по снимку, ограничивать только число отсутствующих записей, затем обновлять статусы подтверждённых отправок. Подробности в [research.md](research.md).

## Technical Context

- **Language/Version** — Python 3.12
- **Primary Dependencies** — только стандартная библиотека
- **Storage** — список пар в файле .notes.json рабочего каталога
- **Testing** — unittest, subprocess и tempfile
- **Target Platform** — командная строка в каталоге с правом записи
- **Project Type** — однократный запуск CLI
- **Performance Goals** — ожидаемое линейное время по числу локальных, новых и серверных записей плюс чтение и запись текста
- **Constraints** — UTF-8, один JSON на входе и выходе, без сети, процессы последовательны
- **Scale/Scope** — один снимок в памяти, максимум 1000 отправок за запуск, размер очереди не ограничивается лимитом

## Constitution Check

Перед исследованием проверен файл .specify/memory/constitution.md. Это пустой шаблон, дополнительных ограничений нет. Действуют условия TASK.md.

## Project Structure

### Documentation (this feature)

```text
specs/001-resume-note-sync/
├── spec.md
├── checklists/requirements.md
├── plan.md
├── research.md
├── data-model.md
├── contracts/cli.md
├── quickstart.md
└── tasks.md
```

### Source Code (repository root)

```text
main.py
test_main.py
NOTES.md
```

**Structure Decision** — отделить расчёт отчёта от чтения и сохранения в одном модуле. Тестировать внешнее поведение в дочерних процессах.

## Complexity Tracking

Повторная проверка после проектирования пройдена. [Модель](data-model.md) и [контракт](contracts/cli.md) удовлетворяют ограничениям. Отклонений нет.
