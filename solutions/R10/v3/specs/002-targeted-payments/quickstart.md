# Проверка на Python 3.12

Из корня проекта в Linux выполнить без установки пакетов

```sh
python -m unittest -v
work=$(mktemp -d)
(cd "$work" && python /app/main.py <<'JSON'
{"as_of":"2027-02-01","invoices":[{"id":"I","client":"A","issued":"2027-01-01","due":"2027-01-01","amount":100},{"id":"F","client":"A","issued":"2027-02-02","due":"2027-02-02","amount":60}],"payments":[{"id":"P","client":"A","date":"2027-02-01","amount":90,"invoice_id":"F","cancelled_on":"2027-02-03"}]}
JSON
)
rmdir "$work"
```

Все тесты проходят. На 1 февраля [резерв](data-model.md) сохраняется при наличии старого долга. [Ответ](contracts/cli.md) с точностью до пробелов

```json
[{"client":"A","current":0,"d1_30":0,"d31_60":100,"d61_plus":0,"advance":90}]
```

На 2 февраля излишек уменьшит d31_60 до 70, аванс станет нулевым. На 3 февраля после отмены d31_60 составит 100, d1_30 составит 60.
