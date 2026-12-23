# Проверка с нуля

Нужны Python 3.12, проект в /app и доступный для записи временный каталог.

```sh
cd "$(mktemp -d)"
echo '{"add":[{"id":"a","text":"А"},{"id":"b","text":"Б"}],"remote":[],"limit":1,"lose_ack":true}' | python /app/main.py
echo '{"add":[],"remote":[{"id":"a","text":"А"}],"limit":2,"lose_ack":false}' | python /app/main.py
```

Ожидаемые ответы по [контракту](contracts/cli.md)

```json
{"sent":["a"],"confirmed":[],"pending":["a","b"],"conflict":[]}
{"sent":["b"],"confirmed":["a","b"],"pending":[],"conflict":[]}
```

Для проверки остальных переходов [модели](data-model.md) выполнить `cd /app && python -m unittest -v`. Ожидается OK.
