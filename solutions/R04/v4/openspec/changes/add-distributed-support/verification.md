# Проверка реализации

На Python 3.12.16 команда `python -m unittest -v` успешно выполнила 38 проверок. Все 25 прежних тестов сохранены. Из 13 новых тестов пять запускают CLI из пустого каталога и проверяют единственный объект JSON и пустой stderr.

| Сценарий изменения | Тест |
| --- | --- |
| Остаток переходит на понедельник | test_example |
| Явные значения по умолчанию | test_explicit_defaults |
| До открытия | test_before_open |
| В момент закрытия | test_closed_then_weekend_and_holidays |
| Праздник внутри недели | test_holiday_start |
| Смена в праздничную субботу | test_shift_overrides_weekend_and_holiday |
| Выходной вместо рабочего дня | test_closed_weekday |
| Полная смена в выходной | test_extended_full_shift |
| Заявка в 22 часа | test_extended_start_at_close |
| Полночь в праздник | test_premium_midnight |
| Перерыв в московском центре | test_example_with_break |
| Ограниченная доступность premium | test_premium_uses_selected_centers |
| Выбор по умолчанию и общие исключения | test_standard_default_ignores_global_calendar |
| Замена смены на местный праздник | test_local_holiday_replaced |
| Последовательные закрытия | test_consecutive_closures |
| Смены в произвольном порядке | test_overlap_nesting_and_touching |
| Местные даты на разных сторонах полуночи | test_opposite_offsets |

Дополнительные проверки охватывают extended ночью, пустой массив центров, локальную границу года, отсутствие регулярных смен, прибытие при закрытии, частичное перекрытие при дробных часовых сдвигах и 10 000 минут в високосном году при 41 центре.

Пример из NOTES.md совпадает с NEXT.md и при запуске `python /app/main.py` из пустого каталога вернул `{"due":"2027-01-08T10:15"}`. Дополнительно выполнена разовая проверка по независимому поминутному алгоритму. Для каждой минуты он вычислял местную дату и сравнивал местное время с границами смен каждого подходящего центра. Все 150 результатов совпали (Random(3403), 50 примеров на тариф, 1–6 центров, 1–600 рабочих минут, случайные сдвиги, смены, праздники и исключения).

`git diff --exit-code -- TASK.md CHANGE.md NEXT.md test_main.py test_tariffs.py` подтвердил сохранность исходных заданий и тестов. `git diff --check` и `openspec validate --all --strict` прошли. В OpenSpec 2.4.2 выполнены этапы proposal, specs, design, tasks и apply. Перед планированием завершённое изменение add-tariff-calendars перенесено в архив с синхронизацией базовой спецификации.
