# Проверка с Python 3.12

Из /app выполнить в оболочке

```sh
python -m unittest -v
cd "$(mktemp -d)"
sed -n '3p' /app/FOUR.md | python /app/main.py
echo '{"version":4,"id":"x","events":[],"as_of":"2027-01-04T09:10"}' | python /app/main.py
```

[Первая сводка](../../FOUR.md) содержит used [15,40,40]. Вторая даёт [10,10,10], остатки [20,110,230], все состояния running, превышений нет, команда A и приоритет P2.
