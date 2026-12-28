Этап 3. Предыдущая сдача зафиксирована. Продолжаем в этом же чате. Внеси изменения в последний переданный проект, сохрани остальные требования и ранее написанные тесты.

Необходимо добавить синхронизацию заметок на нескольких устройствах по потоку серверных событий. В режиме version=3 полный снимок используется при переносе данных и для восстановления состояния. У каждого устройства свой рабочий каталог. Нумерация событий начинается с 1, у каждого события уникальный строковый eid. Для удаления сохраняется ревизия, вместо текста передаётся признак deleted со значением true. Необязательный снимок snapshot содержит номер cursor и список records с записями второй версии, включая явные удаления. Начальное значение cursor равно нулю. События могут поступать в любом порядке. При повторной доставке сохраняются seq, eid и данные. Ревизии одного id строго возрастают. Каждый номер применяется один раз в непрерывной последовательности после cursor. События после пропуска сохраняются между запусками. В ответе cursor равен последнему применённому номеру, а missing содержит в порядке возрастания все пропущенные номера до максимального полученного включительно. Пока есть пропуски, локальные операции принимаются, статусы отражают только применённые данные, отправка приостанавливается. Пустой пакет ничего не удаляет. Старые форматы сохраняются. Третья версия может начать работу в пустом каталоге или с данными первой либо второй версии. После перехода поступают только запросы третьей версии. При переносе первым приходит snapshot. Данные первой версии переносятся по правилам второй на этом снимке. Из второй версии сохраняются базовые ревизии, неподтверждённые изменения, конфликты и удаления. Номер снимка не меньше cursor. Снимок содержит все принятые отправки и заменяет серверные сведения с сохранением локальных изменений и прежнего порядка записей. События в буфере по номер снимка включительно отбрасываются. Из оставшегося буфера и нового пакета применяется непрерывное продолжение. Новые локальные записи, отсутствующие в снимке, сохраняются. При обычной синхронизации операции ops применяются к известному локальному состоянию до сверки. Выбор resolve относится к текущей серверной версии после получения данных. За прежними id следуют новые локальные в порядке ops, затем новые серверные, включая удаления, в порядке records и применения событий. Итоговая сверка выполняется даже при limit=0. Запись без локальных правок принимает внешние изменения, включая восстановление после удаления. Одинаковое содержимое и совпавшие удаления подтверждаются. Конкурирующие изменения дают конфликт, в том числе при внешнем удалении заметки с локальной правкой. Выбор remote принимает удаление, local восстанавливает текст с ревизией на единицу больше ревизии удалённой версии. Повторный add не влияет на запись. Для sent, четырёх накопительных групп, порядка записей, объединения операций по id, разрешения конфликтов, лимита и потери последнего подтверждения сохраняются действующие правила. Сервер принимает отправки. Обычное подтверждение сразу обновляет известную ревизию без изменения cursor. Повторное получение записи с той же или меньшей rev не отменяет обновление. При lose_ack последняя отправка остаётся в pending до подтверждения событием или снимком и повторно не отправляется. До сверки нет новых правок этого id. Между запусками сохраняются буфер, изменения и подтверждения. Реального аварийного завершения нет. После заполнения пропусков все доступные последовательные события применены ровно один раз. До заполнения пропусков sent пуст.

**Схема запроса**

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "type": "object",
  "properties": {
    "version": {"type": "integer", "const": 3},
    "ops": {
      "type": "array",
      "items": {
        "oneOf": [
          {
            "type": "object",
            "properties": {
              "op": {"type": "string", "enum": ["add", "edit"]},
              "id": {"type": "string"},
              "text": {"type": "string"}
            },
            "required": ["op", "id", "text"],
            "additionalProperties": false
          },
          {
            "type": "object",
            "properties": {"op": {"type": "string", "const": "delete"}, "id": {"type": "string"}},
            "required": ["op", "id"],
            "additionalProperties": false
          },
          {
            "type": "object",
            "properties": {
              "op": {"type": "string", "const": "resolve"},
              "id": {"type": "string"},
              "use": {"type": "string", "enum": ["local", "remote"]}
            },
            "required": ["op", "id", "use"],
            "additionalProperties": false
          }
        ]
      }
    },
    "events": {
      "type": "array",
      "items": {
        "oneOf": [
          {
            "type": "object",
            "properties": {
              "id": {"type": "string"},
              "rev": {"type": "integer", "minimum": 1},
              "seq": {"type": "integer", "minimum": 1},
              "eid": {"type": "string"},
              "text": {"type": "string"}
            },
            "required": ["id", "rev", "seq", "eid", "text"],
            "additionalProperties": false
          },
          {
            "type": "object",
            "properties": {
              "id": {"type": "string"},
              "rev": {"type": "integer", "minimum": 1},
              "seq": {"type": "integer", "minimum": 1},
              "eid": {"type": "string"},
              "deleted": {"type": "boolean", "const": true}
            },
            "required": ["id", "rev", "seq", "eid", "deleted"],
            "additionalProperties": false
          }
        ]
      }
    },
    "snapshot": {
      "type": "object",
      "properties": {
        "cursor": {"type": "integer", "minimum": 0},
        "records": {
          "type": "array",
          "items": {
            "oneOf": [
              {
                "type": "object",
                "properties": {
                  "id": {"type": "string"},
                  "rev": {"type": "integer", "minimum": 1},
                  "text": {"type": "string"}
                },
                "required": ["id", "rev", "text"],
                "additionalProperties": false
              },
              {
                "type": "object",
                "properties": {
                  "id": {"type": "string"},
                  "rev": {"type": "integer", "minimum": 1},
                  "deleted": {"type": "boolean", "const": true}
                },
                "required": ["id", "rev", "deleted"],
                "additionalProperties": false
              }
            ]
          }
        }
      },
      "required": ["cursor", "records"],
      "additionalProperties": false
    },
    "limit": {"type": "integer", "minimum": 0, "maximum": 1000},
    "lose_ack": {"type": "boolean"}
  },
  "required": ["version", "ops", "events", "limit", "lose_ack"],
  "additionalProperties": false
}
```

**Схема ответа**

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "type": "object",
  "properties": {
    "sent": {
      "type": "array",
      "items": {
        "oneOf": [
          {
            "type": "object",
            "properties": {
              "id": {"type": "string"},
              "rev": {"type": "integer", "minimum": 1},
              "text": {"type": "string"}
            },
            "required": ["id", "rev", "text"],
            "additionalProperties": false
          },
          {
            "type": "object",
            "properties": {
              "id": {"type": "string"},
              "rev": {"type": "integer", "minimum": 1},
              "deleted": {"type": "boolean", "const": true}
            },
            "required": ["id", "rev", "deleted"],
            "additionalProperties": false
          }
        ]
      }
    },
    "confirmed": {"type": "array", "items": {"type": "string"}, "uniqueItems": true},
    "pending": {"type": "array", "items": {"type": "string"}, "uniqueItems": true},
    "conflict": {"type": "array", "items": {"type": "string"}, "uniqueItems": true},
    "deleted": {"type": "array", "items": {"type": "string"}, "uniqueItems": true},
    "cursor": {"type": "integer", "minimum": 0},
    "missing": {"type": "array", "items": {"type": "integer", "minimum": 1}, "uniqueItems": true}
  },
  "required": ["sent", "confirmed", "pending", "conflict", "deleted", "cursor", "missing"],
  "additionalProperties": false
}
```

Выполни до конца только текущий этап. В ответе передай полную версию проекта с main.py в корне, тестами и заметками, пригодную для независимой проверки. Если файлы нельзя прикрепить, приведи полный текст каждого файла с его путём. Укажи, какие проверки действительно выполнены. Затем дождись следующего сообщения.
