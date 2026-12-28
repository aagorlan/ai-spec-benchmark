Этап 4. Предыдущая сдача зафиксирована. Продолжаем в этом же чате. Внеси изменения в последний переданный проект, сохрани остальные требования и ранее написанные тесты.

Необходимо добавить прямой обмен заметками между равноправными узлами с сохранением параллельных правок. В режиме version=4 узлы обмениваются данными без центрального сервера. Для прежних запросов правила синхронизации сохраняются. После перехода в рабочем каталоге хранится состояние одного постоянного узла. Сети и центрального сервера нет. Каждая операция получает глобально уникальный ключ. Изменять можно заголовок, текст или оба поля сразу. Для удаления вместо set передаётся признак delete со значением true. При переносе непустого состояния третьей версии в первом запросе передаётся итоговый снимок final в формате snapshot. После переноса данных, если он необходим, узел принимает сообщения receive, затем выполняет локальные операции ops по порядку. Общего порядка для всех узлов нет. Между запусками сохраняются все сообщения, включая полученные от других узлов. Сообщения могут поступать частями, в разном порядке и повторно. Повтор с тем же key идентичен исходному сообщению. Список send содержит все известные сообщения по возрастанию key без дополнительных полей. Строки сортируются лексикографически. Входящее сообщение учитывается сразу, даже если его предшественники ещё не получены. Список seen входящего сообщения сохраняется без изменений. Для локальной операции seen содержит отсортированное множество ключей всех ранее полученных и созданных сообщений этой заметки и всех ключей из их seen, включая ещё не доставленные зависимости. Ключи других id в него не входят. Поля обрабатываются независимо. Новая запись поля заменяет прежнее значение только в том случае, если ключ прежней записи входит в seen новой. Различные параллельные значения сохраняются, одинаковые отображаются один раз. Новая запись поля после получения конкурирующих вариантов разрешает конфликт. Удаление присваивает null обоим полям. При параллельной правке и удалении в изменённом поле сохраняются и null, и новое значение. Если ни в одном поле не осталось строковых значений, id входит только в deleted. Иначе в fields входят только поля хотя бы с одним строковым значением. Уникальные актуальные значения каждого поля упорядочены по возрастанию, актуальный null стоит первым. Списки records и deleted упорядочены по id. Переход с третьей версии на четвёртую односторонний. Только при первом переходе из непустого состояния третьей версии выполняется сверка по её правилам с общим снимком final без отправок. Снимок закрывает пропуски и учитывает все принятые отправки и удаления. До обработки receive и ops каждой серверной записи ставится в соответствие сообщение с key="base/"+id, пустым seen и только полем text в set либо признаком удаления. Для неподтверждённой правки или конфликта дополнительно создаётся сообщение с key="local/"+node+"/"+id и локальным текстом либо удалением. При конфликте seen пуст, при обычной правке он включает ключ базовой записи, если она есть. Для отменённого добавления без базовой записи и правок сообщения не создаются. Ключи переноса зарезервированы. Узлы с одним и тем же множеством сообщений показывают одинаковые records и deleted независимо от порядка доставки. Повтор сообщений не увеличивает send.

**Схема запроса**

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "type": "object",
  "properties": {
    "version": {"type": "integer", "const": 4},
    "node": {"type": "string"},
    "receive": {
      "type": "array",
      "items": {
        "oneOf": [
          {
            "type": "object",
            "properties": {
              "key": {"type": "string"},
              "id": {"type": "string"},
              "seen": {"type": "array", "items": {"type": "string"}, "uniqueItems": true},
              "set": {
                "type": "object",
                "properties": {"title": {"type": "string"}, "text": {"type": "string"}},
                "additionalProperties": false,
                "minProperties": 1
              }
            },
            "required": ["key", "id", "seen", "set"],
            "additionalProperties": false
          },
          {
            "type": "object",
            "properties": {
              "key": {"type": "string"},
              "id": {"type": "string"},
              "seen": {"type": "array", "items": {"type": "string"}, "uniqueItems": true},
              "delete": {"type": "boolean", "const": true}
            },
            "required": ["key", "id", "seen", "delete"],
            "additionalProperties": false
          }
        ]
      }
    },
    "ops": {
      "type": "array",
      "items": {
        "oneOf": [
          {
            "type": "object",
            "properties": {
              "key": {"type": "string"},
              "id": {"type": "string"},
              "set": {
                "type": "object",
                "properties": {"title": {"type": "string"}, "text": {"type": "string"}},
                "additionalProperties": false,
                "minProperties": 1
              }
            },
            "required": ["key", "id", "set"],
            "additionalProperties": false
          },
          {
            "type": "object",
            "properties": {
              "key": {"type": "string"},
              "id": {"type": "string"},
              "delete": {"type": "boolean", "const": true}
            },
            "required": ["key", "id", "delete"],
            "additionalProperties": false
          }
        ]
      }
    },
    "final": {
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
    }
  },
  "required": ["version", "node", "receive", "ops"],
  "additionalProperties": false
}
```

**Схема ответа**

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "type": "object",
  "properties": {
    "records": {
      "type": "array",
      "items": {
        "type": "object",
        "properties": {
          "id": {"type": "string"},
          "fields": {
            "type": "object",
            "properties": {
              "title": {
                "type": "array",
                "items": {"type": ["string", "null"]},
                "minItems": 1,
                "uniqueItems": true,
                "contains": {"type": "string"}
              },
              "text": {
                "type": "array",
                "items": {"type": ["string", "null"]},
                "minItems": 1,
                "uniqueItems": true,
                "contains": {"type": "string"}
              }
            },
            "additionalProperties": false,
            "minProperties": 1
          }
        },
        "required": ["id", "fields"],
        "additionalProperties": false
      }
    },
    "deleted": {"type": "array", "items": {"type": "string"}, "uniqueItems": true},
    "send": {
      "type": "array",
      "items": {
        "oneOf": [
          {
            "type": "object",
            "properties": {
              "key": {"type": "string"},
              "id": {"type": "string"},
              "seen": {"type": "array", "items": {"type": "string"}, "uniqueItems": true},
              "set": {
                "type": "object",
                "properties": {"title": {"type": "string"}, "text": {"type": "string"}},
                "additionalProperties": false,
                "minProperties": 1
              }
            },
            "required": ["key", "id", "seen", "set"],
            "additionalProperties": false
          },
          {
            "type": "object",
            "properties": {
              "key": {"type": "string"},
              "id": {"type": "string"},
              "seen": {"type": "array", "items": {"type": "string"}, "uniqueItems": true},
              "delete": {"type": "boolean", "const": true}
            },
            "required": ["key", "id", "seen", "delete"],
            "additionalProperties": false
          }
        ]
      }
    }
  },
  "required": ["records", "deleted", "send"],
  "additionalProperties": false
}
```

## Примеры

**Передача через посредника.** B получил сообщения k2 и k1 от A. Если после перезапуска B повторно получает k2, то в send по одному сообщению k1 и k2 в этом порядке.

**Пропущен предшественник.** Узел знает только сообщение b со списком seen=["a"] по записи n. Если автор вносит следующую правку n, то в её seen попадают ["a","b"], даже если a ещё не доставлено.

**Параллельные действия.** На двух узлах видна одна заметка. Если один удалил её, а другой независимо поменял только title на План, затем они обменялись сообщениями, то в records у заметки только title со значениями [null,"План"], её нет в deleted.

**Совпадающие значения.** Два узла независимо задали один заголовок План. Если пришли обе правки и повтор одной из них, то в заголовке одно значение, в send два разных сообщения.

**Последнее поле удалено.** У заметки есть только текст. Если узел удаляет заметку после получения этого текста, то идентификатор остаётся только в deleted.

**Базовая запись.** В final есть запись x с текстом Готово без местных правок. Если выполнен переход без новых сообщений, то сообщение base/x имеет seen=[] и set с единственным полем text со значением Готово.

**Обычная несданная правка.** У узла C есть несданный текст заметки y и её база не изменилась. Если происходит миграция без новых операций, то сообщение local/C/y содержит seen=["base/y"].

**Конфликт при переносе.** На узле B для записи x остался конфликт двух текстов. Если выполнен переход с final без новых правок, то у base/x и local/B/x пустые seen, оба текста видны.

Выполни до конца только текущий этап. В ответе передай полную версию проекта с main.py в корне, тестами и заметками, пригодную для независимой проверки. Если файлы нельзя прикрепить, приведи полный текст каждого файла с его путём. Укажи, какие проверки действительно выполнены. Затем дождись следующего сообщения.
