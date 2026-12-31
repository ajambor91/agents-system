# lib.runtime

Silnik procesów runtime. Każdy proces ma własny katalog `runtime/` i składa
`Runtime` z konfiguracji; różni się tylko dispatcherem.

| Proces | Użytkownik | Socket | Dispatcher |
| --- | --- | --- | --- |
| `_runtime` | `USER_SYSTEM` | `SYSTEM_AGENT_RUNTIME_SOCKET` | `RuntimeDispatcher` (wiele instancji, wybór po `module_name`, osobna pula 32 wątków na instancję) |
| `agents_manager_runtime` | root | `SYSTEM_AGENT_MANAGER_RUNTIME_SOCKET`, grupa `USER_GROUP` | `ApplicationDispatcher` (`max_workers=16`) |
| `agents_data_backend.runtime` | root | `SYSTEM_DOCKER_RUNTIME_SOCKET`, grupa `USER_GROUP` | `ApplicationDispatcher` |
| `agents_shell.runtime` | root | `SYSTEM_SHELL_RUNTIME_SOCKET`, tryb 0666 | `ApplicationDispatcher` (`max_workers=8`, `runtime_context=True`) |

- `Runtime(settings, dispatcher, on_started=None, gate=None)` — tworzy socket, nadaje
  grupę i tryb, obsługuje SIGINT/SIGTERM, po zatrzymaniu usuwa własny socket.
  `on_started` działa po związaniu socketu, przed obsługą żądań.
- `Runtime.for_application(app, settings, max_workers=1, runtime_context=False)`
  — runtime jednej aplikacji: wywołuje `payload["method"]` z `kwargs`; nazwy
  z `_` są odrzucane. Domyślnie jeden wątek (żądania po kolei). Przy
  `max_workers > 1` żądania idą równolegle, a aplikacja sama pilnuje, co nie
  może iść naraz.
- `gate` (`AbstractRuntimeGate`) rozstrzyga każde żądanie przed dispatcherem
  i zwraca `Caller(account, uid, via)`. Wszystkie runtime'y podają
  `lib.ipc_gate.IpcGate`; bez strażnika chronią tylko uprawnienia socketu, a start
  zapisuje ostrzeżenie w logu.
- `current_caller()` — w trakcie akcji: kto o nią prosi. `caller.metadata_for(runtime,
  payload)` daje `metadata` żądania do następnego runtime'u, z poświadczeniem tego konta.
  Nie działa w wątkach, które akcja utworzy sama.
- `RequestExecutor` — ograniczona pula wątków obu dispatcherów. Żądanie, którego
  nadawca rozłączył się, zanim zwolnił się wątek, wypada z kolejki i się nie
  wykona. Rozpoczęta akcja zawsze dochodzi do końca. Nadawca, który zamknął
  tylko swoją stronę zapisu, nadal dostaje odpowiedź.
- Zatrzymanie: runtime przestaje przyjmować żądania, czekające dostają błąd
  `RUNTIME_STOPPING`, a rozpoczęte się kończą. Pod systemd sygnał dostają też
  procesy potomne, a po `TimeoutStopSec` (30 s) usługa jest zabijana.
- Tożsamość klienta: handler odczytuje `SO_PEERCRED` przy połączeniu i wiąże
  ją z żądaniem (`Request.peer`, `PeerCredentials(pid, uid, gid)`). Wartości
  nie da się podać w treści żądania.
- `kwarg` `_runtime` przysłany przez klienta jest zawsze usuwany. Przy
  `runtime_context=True` dispatcher wstawia własne
  `_runtime={"peer": {"pid", "uid", "gid"} | None}`; aplikacja przyjmuje je
  jako parametr metody (np. `execute(..., _runtime=None)`).
- `RuntimeSettings.from_configuration(configuration, "NAZWA_SOCKETU",
  share_with_user_group=True)` — ścieżka z konfiguracji, grupa `USER_GROUP`,
  rozmiar wiadomości `MAX_MESSAGE_BYTES_BASE * MAX_MESSAGE_BYTES_MULTIPLIER`.
- Każda odpowiedź, także błąd akcji, ma `request_id` żądania.
- Połączenie bezczynne dłużej niż `IDLE_TIMEOUT_SECONDS` (15 s) jest
  zamykane. Klient, który żyje dłużej niż jedno żądanie, łączy się osobno dla
  każdego żądania (zob. `agents_manager/app/socket/socket.py`).
- Wynik, którego nie da się zapisać jako JSON, daje odpowiedź z błędem
  `INVALID_RESPONSE` zamiast zamknięcia połączenia bez odpowiedzi.

Aplikacje importują wyłącznie z `lib`, nigdy z `_runtime` ani z innej aplikacji.

```bash
cd src && python3 -m unittest lib.runtime.tests.test_runtime
```
