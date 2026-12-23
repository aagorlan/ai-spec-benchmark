# Проверка из чистого каталога

Требуется Python 3.12. Выполните в одной оболочке.

```sh
cd "$(mktemp -d)"
echo '{"add":[{"id":"a","text":"А"}],"remote":[],"limit":1,"lose_ack":true}' | python /app/main.py
echo '{"version":2,"ops":[{"op":"edit","id":"a","text":"Б"}],"remote":[{"id":"a","text":"А","rev":1}],"limit":0,"lose_ack":false}' | python /app/main.py
echo '{"version":2,"ops":[],"remote":[{"id":"a","text":"В","rev":2}],"limit":1,"lose_ack":false}' | python /app/main.py
echo '{"version":2,"ops":[{"op":"resolve","id":"a","use":"local"}],"remote":[{"id":"a","text":"В","rev":2}],"limit":1,"lose_ack":false}' | python /app/main.py
```

Первый ответ содержит a в sent и pending. Второй оставляет a в pending без отправки. Третий переводит a в conflict. Четвёртый отправляет Б с rev 3 и подтверждает a. Структура ответов описана в [контракте](contracts/cli.md).

Для всех сценариев выполните `cd /app && python -m unittest -v`.
