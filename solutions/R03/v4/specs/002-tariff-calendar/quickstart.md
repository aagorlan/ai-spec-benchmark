# Проверка Python 3.12

Выполнить из /app. Кроме стандартной библиотеки ничего не требуется.

```sh
python -m unittest -v
workdir=$(mktemp -d)
(
  cd "$workdir"
  echo '{"start":"2027-01-08T17:45","minutes":30,"holidays":[]}' | python /app/main.py
  echo '{"start":"2027-01-08T17:45","minutes":30,"holidays":["2027-01-09"],"calendar":{"2027-01-09":["10:17","10:32"]}}' | python /app/main.py
  echo '{"start":"2027-01-09T22:00","minutes":1,"holidays":["2027-01-10"],"tariff":"extended"}' | python /app/main.py
  echo '{"start":"2028-02-28T23:59","minutes":2,"holidays":[],"tariff":"premium","calendar":{"2028-02-29":null}}' | python /app/main.py
)
rmdir "$workdir"
```

Ожидаются успешные тесты и четыре ответа согласно [контракту](contracts/cli.md).

```json
{"due":"2027-01-11T09:15"}
{"due":"2027-01-09T10:32"}
{"due":"2027-01-10T08:01"}
{"due":"2028-02-29T00:01"}
```
