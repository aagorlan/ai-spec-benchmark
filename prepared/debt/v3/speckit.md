Этап 3. Предыдущая сдача зафиксирована. Продолжаем в этом же чате. Внеси изменения в последний переданный проект, сохрани остальные требования и ранее написанные тесты.

# Feature Specification: Какие данные были известны на дату

**Feature Branch**: `003-historical-report`

Необходимо добавить возможность формировать отчёт об остатках на конец дня as_of по сведениям, известным на конец дня known_at. Формат ответа сохраняется.

## User Scenarios & Testing

### User Story 1 — Дата отчёта и дата регистрации (Priority: P1)

Руководитель хочет воспроизвести цифры, которые видел на момент подготовки отчёта.

**Independent Test** — Поздняя регистрация. Ожидаемый результат определяет требование FR-001.

1. **Поздняя регистрация**. **Given** счёт выставили 28 января, зарегистрировали 3 февраля, **When** отчёт за 31 января запрашивают по сведениям на 2 и 3 февраля, **Then** счёт появляется только во втором расчёте.
2. **Обе даты на границе**. **Given** у счёта на 200 копеек есть правка суммы до 180 с датой действия 7 мая и регистрацией 9 мая, **When** отчёт запрошен за 7 мая по сведениям на 9 мая, **Then** учитывается сумма 180 копеек.

### User Story 2 — Порядок применения корректировок (Priority: P2)

Бухгалтеру нужно пересчитать остатки с учётом отмены отдельной корректировки.

**Independent Test** — Отмена одного изменения. Ожидаемый результат определяет требование FR-002.

1. **Отмена одного изменения**. **Given** сумму счёта изменили с 500 до 600, затем независимо перенесли срок, **When** отменили только корректировку суммы, все события видимы, **Then** в расчёте участвуют 500 копеек с перенесённым сроком.

### User Story 3 — Пересчёт остатков (Priority: P3)

Финансист хочет вернуть отменённый платёж в расчёт.

**Independent Test** — Возврат платежа. Ожидаемый результат определяет требование FR-003.

1. **Возврат платежа**. **Given** единственный платёж клиента на 75 копеек был отменён, **When** в видимой корректировке cancelled_on заменено на null и платёж уже поступил к дате отчёта, **Then** в отчёте появляется аванс 75 копеек.

### Edge Cases

Неупорядоченная история, совпадение дат, видимая отмена и ещё неизвестный счёт.

## Requirements

### Functional Requirements

- **FR-001** (DEBT-03.1) — Без known_at действуют прежние правила. В новом режиме в расчёт входят документы, зарегистрированные не позже known_at и датированные не позже as_of по issued для счёта и date для платежа. Для записей истории одновременно должны выполняться условия registered ≤ known_at и effective ≤ as_of. Точные копии документов и записей истории учитываются один раз по id в пределах вида. У счёта и платежа может быть общий id. Целевой платёж остаётся в резерве до выставления и регистрации счёта.
- **FR-002** (DEBT-03.2) — Из расчёта исключаются все корректировки, на которые ссылаются отобранные записи undo. Отмена действует только на указанную корректировку целиком. Отмена самой записи undo не допускается. Остальные изменения отобранных документов применяются по возрастанию (effective, registered, id). Для каждого поля действует последнее значение.
- **FR-003** (DEBT-03.3) — Корректировка set меняет только переданные поля. У счёта могут измениться amount и due, у платежа — amount, invoice_id и cancelled_on. Значение null снимает назначение или отмену платежа. Дата отмены самого платежа сравнивается с as_of. Все ссылки корректны. Корректировки учитываются только для документов, попавших в расчёт на обе даты. После корректировок отчёт пересчитывается по действующим правилам распределения, назначения и отмены платежей.

### Ограничения

Каждый запрос самодостаточен. При наличии known_at обязательны дата регистрации каждого документа и история изменений, которая может быть пустой. У каждой записи истории есть id, дата регистрации и дата действия. Для корректировки указываются вид документа (invoice или payment), его id в doc и изменения в set. Для отмены вместо них указывается id корректировки в undo.

## Success Criteria

- **SC-001** — Порядок поступления истории и точные копии записей не влияют на итог. Изменения за пределами любой из двух дат в расчёт не входят.

**Схема запроса**

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "type": "object",
  "properties": {
    "as_of": {"type": "string", "format": "date"},
    "invoices": {
      "type": "array",
      "items": {
        "type": "object",
        "properties": {
          "id": {"type": "string", "pattern": "^[\\u0000-\\u007f]+$"},
          "client": {"type": "string", "pattern": "^[\\u0000-\\u007f]+$"},
          "amount": {"type": "integer", "minimum": 1},
          "registered": {"type": "string", "format": "date"},
          "issued": {"type": "string", "format": "date"},
          "due": {"type": "string", "format": "date"}
        },
        "required": ["id", "client", "amount", "registered", "issued", "due"],
        "additionalProperties": false
      }
    },
    "payments": {
      "type": "array",
      "items": {
        "type": "object",
        "properties": {
          "id": {"type": "string", "pattern": "^[\\u0000-\\u007f]+$"},
          "client": {"type": "string", "pattern": "^[\\u0000-\\u007f]+$"},
          "amount": {"type": "integer", "minimum": 1},
          "registered": {"type": "string", "format": "date"},
          "date": {"type": "string", "format": "date"},
          "invoice_id": {"type": "string", "pattern": "^[\\u0000-\\u007f]+$"},
          "cancelled_on": {"type": "string", "format": "date"}
        },
        "required": ["id", "client", "amount", "registered", "date"],
        "additionalProperties": false
      }
    },
    "known_at": {"type": "string", "format": "date"},
    "history": {
      "type": "array",
      "items": {
        "oneOf": [
          {
            "type": "object",
            "properties": {
              "id": {"type": "string", "pattern": "^[\\u0000-\\u007f]+$"},
              "registered": {"type": "string", "format": "date"},
              "effective": {"type": "string", "format": "date"},
              "kind": {"type": "string", "const": "invoice"},
              "doc": {"type": "string", "pattern": "^[\\u0000-\\u007f]+$"},
              "set": {
                "type": "object",
                "properties": {
                  "amount": {"type": "integer", "minimum": 1},
                  "due": {"type": "string", "format": "date"}
                },
                "additionalProperties": false,
                "minProperties": 1
              }
            },
            "required": ["id", "registered", "effective", "kind", "doc", "set"],
            "additionalProperties": false
          },
          {
            "type": "object",
            "properties": {
              "id": {"type": "string", "pattern": "^[\\u0000-\\u007f]+$"},
              "registered": {"type": "string", "format": "date"},
              "effective": {"type": "string", "format": "date"},
              "kind": {"type": "string", "const": "payment"},
              "doc": {"type": "string", "pattern": "^[\\u0000-\\u007f]+$"},
              "set": {
                "type": "object",
                "properties": {
                  "amount": {"type": "integer", "minimum": 1},
                  "invoice_id": {
                    "oneOf": [{"type": "string", "pattern": "^[\\u0000-\\u007f]+$"}, {"type": "null"}]
                  },
                  "cancelled_on": {"oneOf": [{"type": "string", "format": "date"}, {"type": "null"}]}
                },
                "additionalProperties": false,
                "minProperties": 1
              }
            },
            "required": ["id", "registered", "effective", "kind", "doc", "set"],
            "additionalProperties": false
          },
          {
            "type": "object",
            "properties": {
              "id": {"type": "string", "pattern": "^[\\u0000-\\u007f]+$"},
              "registered": {"type": "string", "format": "date"},
              "effective": {"type": "string", "format": "date"},
              "undo": {"type": "string", "pattern": "^[\\u0000-\\u007f]+$"}
            },
            "required": ["id", "registered", "effective", "undo"],
            "additionalProperties": false
          }
        ]
      }
    }
  },
  "required": ["as_of", "invoices", "payments", "known_at", "history"],
  "additionalProperties": false
}
```

**Схема ответа**

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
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
}
```

Выполни до конца только текущий этап. В ответе передай полную версию проекта с main.py в корне, тестами и заметками, пригодную для независимой проверки. Если файлы нельзя прикрепить, приведи полный текст каждого файла с его путём. Укажи, какие проверки действительно выполнены. Затем дождись следующего сообщения.
