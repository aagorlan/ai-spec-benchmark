# Контракт CLI
Один JSON UTF-8 в stdin, один JSON в stdout при запуске python /app/main.py.
При version=4 обязательны as_of (YYYY-MM-DD) и ops (упорядоченный массив, допускается пустой).
Каждый элемент имеет op. Для close передают through. Для остальных нужны id, date, amount.
Для invoice добавляют client, due. Для pay нужен client, возможны for и invoice_id.
Для offset нужен clients, для reverse нужен ref. Связи описаны в [модели](../data-model.md).
Ответ содержит rows (прежний массив строк) и trace (массив троек из номера, клиента и изменения чистого долга, сортировка по первым двум полям).
Прежние запросы дают массив и не обращаются к журналу.
