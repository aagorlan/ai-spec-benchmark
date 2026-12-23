# Контракт запуска

Команда `python /app/main.py` из пустого рабочего каталога принимает через stdin ровно один корректный объект JSON в UTF-8.
Поля start (строка YYYY-MM-DDTHH:MM), minutes (целое), holidays (массив строк YYYY-MM-DD) обязательны. Ограничения описаны в [модели](../data-model.md).

На stdout один объект JSON в UTF-8 с единственным полем due (строка YYYY-MM-DDTHH:MM). Код завершения 0. Пример приведён в [инструкции](../quickstart.md).
