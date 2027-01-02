# lib.service_client

Podpisane żądania do usług Node.js.

```python
client = ServiceClient({"mail_ministerium": "http://127.0.0.1:3000"})
letters = client.send(mail_requests.box("mimir"), subject="mimir", key=key)
```

- `office_requests`, `mail_requests`, `announcement_requests`, `forum_requests`: wszystkie zapytania GraphQL, które dom wysyła.
  Każde niesie nazwę usługi, czynność i zasób; usługa liczy je jeszcze raz z argumentów
  i odmawia, gdy się różnią.
- `send` niczego samo nie powtarza. `SERVICE_UNAVAILABLE` znaczy, że żądanie nie wyszło,
  `UNKNOWN_OUTCOME`, że wyszło i nie wiadomo, czy się wykonało.
- `explain(error)`: odmowa po polsku.
