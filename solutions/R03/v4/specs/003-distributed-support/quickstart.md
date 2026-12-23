# Проверка с Python 3.12

Зависимости устанавливать не требуется. Запустить примеры из пустого каталога.

```sh
cd "$(mktemp -d)"
echo '{"start":"2027-01-08T08:45","minutes":30,"centers":[{"id":"msk","offset":180,"tariffs":["standard"],"week":{"5":[["09:00","12:00"],["13:00","18:00"]]}}]}' | python /app/main.py
echo '{"start":"2028-02-28T23:59","minutes":1,"tariff":"premium","centers":[{"id":"east","offset":60,"tariffs":["premium"],"week":{},"holidays":["2028-02-29"],"calendar":{"2028-02-29":[["01:00","01:01"]]}}]}' | python /app/main.py
echo '{"start":"2027-01-08T17:45","minutes":30,"holidays":[]}' | python /app/main.py
```

Ожидается по одному объекту [контракта](contracts/cli.md) на запуск. Сроки по порядку — 2027-01-08T10:15, 2028-02-29T00:01, 2027-01-11T09:15.

Для проверки всех сценариев выполнить `cd /app && python -m unittest -v`. Ожидается OK.
