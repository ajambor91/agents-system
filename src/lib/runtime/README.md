# lib.runtime

Silnik procesów runtime. Każdy proces ma własny katalog `runtime/` i składa
`Runtime` z konfiguracji; różni się tylko dispatcherem.

| Proces | Użytkownik | Socket | Dispatcher |
| --- | --- | --- | --- |
| `_runtime` | `USER_SYSTEM` | `SYSTEM_AGENT_RUNTIME_SOCKET` | `RuntimeDispatcher` (wiele instancji, wybór po `module_name`) |
| `agents_manager_runtime` | root | `SYSTEM_AGENT_MANAGER_RUNTIME_SOCKET`, grupa `USER_GROUP` | `ApplicationDispatcher` |
| `agents_data_backend.runtime` | root | `SYSTEM_DOCKER_RUNTIME_SOCKET`, grupa `USER_GROUP` | `ApplicationDispatcher` |

- `Runtime(settings, dispatcher, on_started=None)` — tworzy socket, nadaje
  grupę i tryb, obsługuje SIGINT/SIGTERM, po zatrzymaniu usuwa własny socket.
  `on_started` działa po związaniu socketu, przed obsługą żądań.
- `Runtime.for_application(app, settings)` — runtime jednej aplikacji: wywołuje
  `payload["method"]` z `kwargs` w jednym wątku; nazwy z `_` są odrzucane.
- `RuntimeSettings.from_configuration(configuration, "NAZWA_SOCKETU",
  share_with_user_group=True)` — ścieżka z konfiguracji, grupa `USER_GROUP`,
  rozmiar wiadomości `MAX_MESSAGE_BYTES_BASE * MAX_MESSAGE_BYTES_MULTIPLIER`.
- Każda odpowiedź, także błąd akcji, ma `request_id` żądania.

Aplikacje importują wyłącznie z `lib`, nigdy z `_runtime` ani z innej aplikacji.

```bash
cd src && python3 -m unittest lib.runtime.tests.test_runtime
```
