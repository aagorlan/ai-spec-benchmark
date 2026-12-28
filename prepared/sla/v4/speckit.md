Этап 4. Предыдущая сдача зафиксирована. Продолжаем в этом же чате. Внеси изменения в последний переданный проект, сохрани остальные требования и ранее написанные тесты.

# Feature Specification: Три срока и история заявки

**Feature Branch**: `004-ticket-history`

Необходимо добавить контроль трёх сроков по каждой заявке — первого ответа, восстановления и решения. В режиме version=4 состояние заявки должно быть доступно на любой момент с её открытия. Для прежних запросов сохраняется расчёт срока первого ответа.

## User Scenarios & Testing

### User Story 1 — История заявки (Priority: P1)

Руководитель поддержки хочет проверить заявку на прошлую дату даже после новых событий.

**Independent Test** — Срез до ответа. Ожидаемый результат определяет требование FR-001.

1. **Срез до ответа**. **Given** заявка открыта в 10:00 и вместе с ней передан reply в 10:20, **When** сначала запрошено состояние в 10:10, затем в 10:20 без новых событий, **Then** первый счётчик сначала running, затем done.

### User Story 2 — Учёт рабочего времени по трём срокам (Priority: P2)

Оператору нужно видеть, на что повлияло ожидание клиента.

**Independent Test** — Ожидание клиента. Ожидаемый результат определяет требование FR-002.

1. **Ожидание клиента**. **Given** все счётчики идут с 10:00 в рабочее время, **When** в 10:05 приходит wait, в 10:15 resume и в 10:20 запрашивают отчёт, **Then** used равен [20,20,10].
2. **Повторное открытие**. **Given** все три счётчика шли 6 минут до закрытия, **When** заявку открыли повторно и прошли 3 рабочие минуты, **Then** used равен [6,9,9], первый счётчик завершён.

### User Story 3 — Изменение лимитов и нарушения сроков (Priority: P3)

Владельцу сервиса нужна история нарушений при пересмотре приоритета.

**Independent Test** — Лимит пересмотрели дважды. Ожидаемый результат определяет требование FR-003.

1. **Лимит пересмотрели дважды**. **Given** использовано 12 минут из 20 по незавершённому счётчику, **When** в одну минуту лимит сначала снизили до 10, потом подняли до 30, **Then** remaining равен 18, breached остаётся true.
2. **Ровно в срок**. **Given** ответ ещё не дан, лимит 17 минут, ранее нарушений не было, **When** прошло ровно 17 рабочих минут, затем ещё одна, **Then** сначала остаток равен 0 и нарушения нет, затем остаток −1 и нарушение есть.

### Edge Cases

Равенство лимиту допустимо. События в момент запроса уже действуют. Исторический срез не видит будущего нарушения.

## Requirements

### Functional Requirements

- **FR-001** (SLA-04.1) — Для каждого id между запусками сохраняются данные об открытии и все события, в том числе позже as_of. События поступают в хронологическом порядке, при совпадении времени сохраняется порядок поступления. В расчёт входят события по as_of включительно. Даже если новых событий нет, ответ должен содержать состояние заявки, команду и приоритет на указанный момент.
- **FR-002** (SLA-04.2) — С открытия заявки все счётчики учитывают рабочие минуты текущей команды от начала интервала включительно до конца исключительно. Вне смены статус running сохраняется. При transfer меняется только график. Событие reply завершает первый счётчик, restore — второй, close — все три и снимает ожидание. Событие wait приостанавливает только незавершённый третий, resume возобновляет. После close событие reopen продолжает второй и третий с прежних значений, первый остаётся завершённым.
- **FR-003** (SLA-04.3) — Смена приоритета (priority) меняет лимиты незавершённых счётчиков, включая paused. Для завершённого счётчика лимит фиксирован до повторного запуска, затем применяется текущий. Накопленное время сохраняется. Остаток remaining равен лимиту минус used с учётом знака. Признак breached отражает любое превышение лимита к as_of, в том числе при его снижении. Равенство лимиту допустимо. Повышение лимита и повторное открытие заявки не снимают нарушение.

### Ограничения

Данные об открытии заявки передаются только при первом обращении по её id. Время указано в UTC с точностью до минуты без суффикса. Для команды задаётся график по прежним правилам без start и minutes. При передаче заявки (transfer) накопленные минуты сохраняются, указывается новая team, при смене приоритета (priority) — новый priority. Лимиты, расход и остаток считаются в целых минутах. Порядок во всех тройках один и тот же — ответ, восстановление, решение. Состояние каждого счётчика — running, paused или done.

## Success Criteria

- **SC-001** — Повторный запрос состояния на прошедший момент без новых событий даёт тот же ответ. Каждый из трёх остатков соответствует действующему для него лимиту.

**Схема запроса**

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "type": "object",
  "properties": {
    "version": {"type": "integer", "const": 4},
    "id": {"type": "string"},
    "open": {
      "type": "object",
      "properties": {
        "at": {
          "type": "string",
          "pattern": "^(?:202[5-9]|2030)-[0-9]{2}-[0-9]{2}T(?:[01][0-9]|2[0-3]):[0-5][0-9]$"
        },
        "team": {"type": "string"},
        "priority": {"type": "string"},
        "teams": {
          "type": "object",
          "additionalProperties": {
            "type": "object",
            "properties": {
              "tariff": {"type": "string", "enum": ["standard", "extended", "premium"]},
              "calendar": {
                "type": "object",
                "propertyNames": {"type": "string", "format": "date"},
                "additionalProperties": {
                  "oneOf": [
                    {
                      "type": "array",
                      "prefixItems": [
                        {"type": "string", "pattern": "^(?:[01][0-9]|2[0-3]):[0-5][0-9]$"},
                        {"type": "string", "pattern": "^(?:[01][0-9]|2[0-3]):[0-5][0-9]$"}
                      ],
                      "minItems": 2,
                      "maxItems": 2
                    },
                    {"type": "null"}
                  ]
                }
              },
              "holidays": {
                "type": "array",
                "items": {
                  "type": "string",
                  "format": "date",
                  "pattern": "^(?:202[5-9]|2030)-[0-9]{2}-[0-9]{2}$"
                }
              },
              "centers": {"type": "array", "items": {"$ref": "#/$defs/center"}, "minItems": 1}
            },
            "additionalProperties": false
          }
        },
        "limits": {
          "type": "object",
          "additionalProperties": {
            "type": "array",
            "items": {"type": "integer", "minimum": 0},
            "minItems": 3,
            "maxItems": 3
          }
        }
      },
      "required": ["at", "team", "priority", "teams", "limits"],
      "additionalProperties": false
    },
    "events": {
      "type": "array",
      "items": {
        "oneOf": [
          {
            "type": "object",
            "properties": {
              "at": {
                "type": "string",
                "pattern": "^(?:202[5-9]|2030)-[0-9]{2}-[0-9]{2}T(?:[01][0-9]|2[0-3]):[0-5][0-9]$"
              },
              "op": {"type": "string", "enum": ["reply", "restore", "wait", "resume", "close", "reopen"]}
            },
            "required": ["at", "op"],
            "additionalProperties": false
          },
          {
            "type": "object",
            "properties": {
              "at": {
                "type": "string",
                "pattern": "^(?:202[5-9]|2030)-[0-9]{2}-[0-9]{2}T(?:[01][0-9]|2[0-3]):[0-5][0-9]$"
              },
              "op": {"type": "string", "const": "transfer"},
              "team": {"type": "string"}
            },
            "required": ["at", "op", "team"],
            "additionalProperties": false
          },
          {
            "type": "object",
            "properties": {
              "at": {
                "type": "string",
                "pattern": "^(?:202[5-9]|2030)-[0-9]{2}-[0-9]{2}T(?:[01][0-9]|2[0-3]):[0-5][0-9]$"
              },
              "op": {"type": "string", "const": "priority"},
              "priority": {"type": "string"}
            },
            "required": ["at", "op", "priority"],
            "additionalProperties": false
          }
        ]
      }
    },
    "as_of": {
      "type": "string",
      "pattern": "^(?:202[5-9]|2030)-[0-9]{2}-[0-9]{2}T(?:[01][0-9]|2[0-3]):[0-5][0-9]$"
    }
  },
  "required": ["version", "id", "events", "as_of"],
  "additionalProperties": false,
  "$defs": {
    "center": {
      "type": "object",
      "properties": {
        "id": {"type": "string"},
        "offset": {"type": "integer", "minimum": -720, "maximum": 840},
        "tariffs": {"type": "array", "items": {"type": "string", "enum": ["standard", "extended", "premium"]}},
        "week": {
          "type": "object",
          "propertyNames": {"type": "string", "pattern": "^[1-7]$"},
          "additionalProperties": {"type": "array", "items": {"$ref": "#/$defs/shift"}}
        },
        "holidays": {
          "type": "array",
          "items": {"type": "string", "format": "date", "pattern": "^(?:202[5-9]|2030)-[0-9]{2}-[0-9]{2}$"}
        },
        "calendar": {
          "type": "object",
          "propertyNames": {"type": "string", "format": "date"},
          "additionalProperties": {"oneOf": [{"type": "array", "items": {"$ref": "#/$defs/shift"}}, {"type": "null"}]}
        }
      },
      "required": ["id", "offset", "tariffs", "week"],
      "additionalProperties": false
    },
    "shift": {
      "type": "array",
      "prefixItems": [
        {"type": "string", "pattern": "^(?:[01][0-9]|2[0-3]):[0-5][0-9]$"},
        {"type": "string", "pattern": "^(?:(?:[01][0-9]|2[0-3]):[0-5][0-9]|24:00)$"}
      ],
      "minItems": 2,
      "maxItems": 2
    }
  }
}
```

**Схема ответа**

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "type": "object",
  "properties": {
    "team": {"type": "string"},
    "priority": {"type": "string"},
    "used": {"type": "array", "items": {"type": "integer", "minimum": 0}, "minItems": 3, "maxItems": 3},
    "remaining": {"type": "array", "items": {"type": "integer"}, "minItems": 3, "maxItems": 3},
    "state": {
      "type": "array",
      "items": {"type": "string", "enum": ["running", "paused", "done"]},
      "minItems": 3,
      "maxItems": 3
    },
    "breached": {"type": "array", "items": {"type": "boolean"}, "minItems": 3, "maxItems": 3}
  },
  "required": ["team", "priority", "used", "remaining", "state", "breached"],
  "additionalProperties": false
}
```

Выполни до конца только текущий этап. В ответе передай полную версию проекта с main.py в корне, тестами и заметками, пригодную для независимой проверки. Если файлы нельзя прикрепить, приведи полный текст каждого файла с его путём. Укажи, какие проверки действительно выполнены. Затем дождись следующего сообщения.
