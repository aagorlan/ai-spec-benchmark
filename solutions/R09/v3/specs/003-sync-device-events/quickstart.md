# Проверка восстановления

Нужны Python 3.12 и пустой доступный каталог устройства. Из корня проекта запустите `python -m unittest -v`. Для ручной проверки выполните в одной оболочке

```sh
cd "$(mktemp -d)"
echo '{"version":3,"ops":[],"events":[{"seq":2,"eid":"e2","id":"a","text":"А","rev":1}],"limit":5,"lose_ack":false}' | python /app/main.py
echo '{"version":3,"ops":[{"op":"add","id":"b","text":"Б"}],"events":[{"seq":1,"eid":"e1","id":"x","deleted":true,"rev":2}],"limit":5,"lose_ack":false}' | python /app/main.py
```

Первый ответ содержит cursor 0, missing [1] и остальные списки пусты. Второй даёт cursor 2, missing [], sent [{"id":"b","text":"Б","rev":1}], confirmed ["b","a"], deleted ["x"], пустые pending и conflict. См. [контракт](contracts/cli.md).
