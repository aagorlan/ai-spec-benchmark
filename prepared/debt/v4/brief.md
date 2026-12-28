Этап 4. Предыдущая сдача зафиксирована. Продолжаем в этом же чате. Внеси изменения в последний переданный проект, сохрани остальные требования и ранее написанные тесты.

Необходимо добавить журнал операций компании с возможностью закрытия периодов, оплаты за другого клиента, взаимозачёта и сторно. Журнал ведётся в режиме version=4. Для прежних запросов правила расчёта сохраняются. Журнал компании сохраняется в рабочем каталоге между запусками. Список операций может быть пустым. Для платежа необязательны получатель for и назначение invoice_id. Для взаимозачёта указываются участники clients, для сторно — идентификатор исходной операции ref. В trace за идентификаторами операции и клиента идёт изменение чистого долга в целых копейках. До расчёта операции ops обрабатываются по порядку. У каждой операции, кроме close, глобально уникальный id. Точная копия учитывается один раз даже в разных запусках. Операция close закрывает дни по through включительно. Граница может только сдвигаться вперёд. Поздняя операция за закрытый период отражается в первый календарный день после границы с сохранением due. В отчёт за любую дату входят только операции, отражённые к концу as_of. Операция invoice создаёт долг. Платёж pay зачисляется клиенту for, по умолчанию — client. Оплата за другого сама по себе не создаёт строку плательщика. Назначение invoice_id относится к счёту получателя, включая будущий. Распределение платежей, резерв, аванс, возраст долга и строки отчёта определяются как прежде. Зачёт offset действует как свободный платёж на amount для каждого участника. В clients минимум два участника без повторов. Встречные обязательства проверены. С даты отражения сторно reverse уменьшает сумму операции invoice, pay или offset, указанной в ref. Для зачёта сумма уменьшается одновременно у всех участников. После сторно поступления распределяются заново. Допускается несколько сторно в пределах исходной суммы вплоть до полной. Сторно другого сторно не допускается. Ссылки корректны, дата отражения сторно не раньше исходной операции. При полном сторно строка клиента сохраняется даже при нулевых остатках. Расшифровка trace содержит все учтённые операции, кроме close. Начисление имеет положительный знак, поступление средств — отрицательный. Сторно имеет противоположный знак. Для зачёта и его сторно каждому участнику соответствует отдельная тройка. Записи упорядочены по id операции, затем по клиенту. Для каждого клиента сумма изменений в trace равна сумме долгов за вычетом advance. Повторная доставка документа не меняет ни одну строку и ни одну сумму.

**Схема запроса**

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "type": "object",
  "properties": {
    "version": {"type": "integer", "const": 4},
    "as_of": {"type": "string", "format": "date"},
    "ops": {
      "type": "array",
      "items": {
        "oneOf": [
          {
            "type": "object",
            "properties": {
              "op": {"type": "string", "const": "invoice"},
              "id": {"type": "string", "pattern": "^[\\u0000-\\u007f]+$"},
              "date": {"type": "string", "format": "date"},
              "amount": {"type": "integer", "minimum": 1},
              "client": {"type": "string", "pattern": "^[\\u0000-\\u007f]+$"},
              "due": {"type": "string", "format": "date"}
            },
            "required": ["op", "id", "date", "amount", "client", "due"],
            "additionalProperties": false
          },
          {
            "type": "object",
            "properties": {
              "op": {"type": "string", "const": "pay"},
              "id": {"type": "string", "pattern": "^[\\u0000-\\u007f]+$"},
              "date": {"type": "string", "format": "date"},
              "amount": {"type": "integer", "minimum": 1},
              "client": {"type": "string", "pattern": "^[\\u0000-\\u007f]+$"},
              "for": {"type": "string", "pattern": "^[\\u0000-\\u007f]+$"},
              "invoice_id": {"type": "string", "pattern": "^[\\u0000-\\u007f]+$"}
            },
            "required": ["op", "id", "date", "amount", "client"],
            "additionalProperties": false
          },
          {
            "type": "object",
            "properties": {
              "op": {"type": "string", "const": "offset"},
              "id": {"type": "string", "pattern": "^[\\u0000-\\u007f]+$"},
              "date": {"type": "string", "format": "date"},
              "amount": {"type": "integer", "minimum": 1},
              "clients": {
                "type": "array",
                "items": {"type": "string", "pattern": "^[\\u0000-\\u007f]+$"},
                "minItems": 2,
                "uniqueItems": true
              }
            },
            "required": ["op", "id", "date", "amount", "clients"],
            "additionalProperties": false
          },
          {
            "type": "object",
            "properties": {
              "op": {"type": "string", "const": "reverse"},
              "id": {"type": "string", "pattern": "^[\\u0000-\\u007f]+$"},
              "date": {"type": "string", "format": "date"},
              "amount": {"type": "integer", "minimum": 1},
              "ref": {"type": "string", "pattern": "^[\\u0000-\\u007f]+$"}
            },
            "required": ["op", "id", "date", "amount", "ref"],
            "additionalProperties": false
          },
          {
            "type": "object",
            "properties": {
              "op": {"type": "string", "const": "close"},
              "through": {"type": "string", "format": "date"}
            },
            "required": ["op", "through"],
            "additionalProperties": false
          }
        ]
      }
    }
  },
  "required": ["version", "as_of", "ops"],
  "additionalProperties": false
}
```

**Схема ответа**

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "type": "object",
  "properties": {
    "rows": {
      "type": "array",
      "items": {
        "type": "object",
        "properties": {
          "client": {"type": "string", "pattern": "^[\\u0000-\\u007f]+$"},
          "current": {"type": "integer", "minimum": 0},
          "d1_30": {"type": "integer", "minimum": 0},
          "d31_60": {"type": "integer", "minimum": 0},
          "d61_plus": {"type": "integer", "minimum": 0},
          "advance": {"type": "integer", "minimum": 0}
        },
        "required": ["client", "current", "d1_30", "d31_60", "d61_plus", "advance"],
        "additionalProperties": false
      }
    },
    "trace": {
      "type": "array",
      "items": {
        "type": "array",
        "prefixItems": [
          {"type": "string", "pattern": "^[\\u0000-\\u007f]+$"},
          {"type": "string", "pattern": "^[\\u0000-\\u007f]+$"},
          {"type": "integer"}
        ],
        "minItems": 3,
        "maxItems": 3
      }
    }
  },
  "required": ["rows", "trace"],
  "additionalProperties": false
}
```

Выполни до конца только текущий этап. В ответе передай полную версию проекта с main.py в корне, тестами и заметками, пригодную для независимой проверки. Если файлы нельзя прикрепить, приведи полный текст каждого файла с его путём. Укажи, какие проверки действительно выполнены. Затем дождись следующего сообщения.
