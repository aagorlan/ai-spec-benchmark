# Implementation Plan: Жизненный цикл заявки

**Branch**: 004-ticket-lifecycle (каталог функции на main) | **Date**: 2026-12-23 | **Spec**: [spec.md](spec.md)

## Summary

Записывать открытие и весь пакет событий в журнал. Воспроизводить только префикс до as_of. Для каждого промежутка между событиями один раз считать рабочее время и добавлять всем активным счётчикам.

## Technical Context

Python 3.12, стандартные datetime, sqlite3, json и unittest. Linux CLI, stdin/stdout UTF-8. История в tickets.sqlite3 текущего каталога. Один запрос на процесс. Работа по сменам, без перебора минут. История читается только для нужной заявки до указанного времени, число центров не фиксировано.

## Constitution Check

До и после проектирования пройдено. Конституция содержит незаполненный шаблон. Сохраняем CLI, старые сценарии, исходные задания и тесты. Новых зависимостей нет.

## Project Structure

### Documentation (this feature)
В specs/004-ticket-lifecycle/ находятся spec.md, plan.md, research.md, data-model.md, contracts/cli.md, quickstart.md и последующие tasks.md, acceptance.md.

### Source Code (repository root)
main.py маршрутизирует вызов, schedule.py и centers.py предоставляют общие интервалы, tickets.py хранит журнал и воспроизводит переходы, test_tickets.py проверяет CLI в отдельных процессах. Плоская структура сохраняет прежний запуск.
