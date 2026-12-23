# Проверка двух узлов

Python 3.12, проект в /app. Из /app выполните `python -m unittest -v`. Ожидается OK для всех версий, включая миграцию.

В новой оболочке выполните

```sh
d=$(mktemp -d)
mkdir "$d/A" "$d/B"
cd "$d/A"
echo '{"version":4,"node":"A","receive":[],"ops":[{"key":"a","id":"n","set":{"text":"X"}}]}' | python /app/main.py
cd "$d/B"
echo '{"version":4,"node":"B","receive":[{"key":"a","id":"n","set":{"text":"X"},"seen":[]}],"ops":[{"key":"b","id":"n","delete":true}]}' | python /app/main.py
echo '{"version":4,"node":"B","receive":[],"ops":[]}' | python /app/main.py
```

A видит текст X. Оба ответа B совпадают, records пуст, deleted содержит n, send содержит a и b, а b ссылается на a. См. [контракт](contracts/cli.md).
