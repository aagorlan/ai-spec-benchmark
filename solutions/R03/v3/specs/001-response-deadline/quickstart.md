# Проверка запуска

Нужен Python 3.12. [Контракт](contracts/cli.md) и [модель](data-model.md) описывают данные.

```sh
cd /app
python -m unittest -v
(
  cd "$(mktemp -d)" || exit 1
  echo '{"start":"2027-01-08T17:45","minutes":30,"holidays":[]}' | python /app/main.py
  echo '{"start":"2027-01-08T17:59","minutes":1,"holidays":[]}' | python /app/main.py
)
```

Ожидается OK и по одному объекту на запуск с due, равным 2027-01-11T09:15 и 2027-01-08T18:00 соответственно.
