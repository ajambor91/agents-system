# agents_data_backend

Generyczny menedżer stacka Docker. Utrzymuje Dockera w stanie opisanym przez
[`docker/docker_files/docker-compose.yml`](docker/docker_files/docker-compose.yml)
i monitoruje jego stan. Usługa nie wie, co uruchamia: trwałość danych, polityki
pamięci czy healthchecki są treścią pliku compose, a nie kodu.

Plan migracji usług danych: [COMMUNICATION_STACK_MERGE.md](../../COMMUNICATION_STACK_MERGE.md).

## Uruchamianie

- Runtime ładuje `DataBackendApplication` z [`meta.json`](meta.json)
  (`app.application`); moduł ma `"runtime": ["main"]` w katalogu modułów.
- Gdy runtime jest niedostępny, `agents_system_cli` ładuje
  `get_main_app(configuration)` z [`__main__.py`](__main__.py).
- `python3 -m agents_data_backend` wypisuje opis modułu w JSON.

### Root runtime Dockera

Docker wymaga roota, a wspólny runtime działa jako użytkownik systemowy. Układ
jest taki sam jak `agents_manager` + `agents_manager_runtime`:

- `app/` (wspólny runtime, `"runtime": ["main"]`): `execute`/`help` i komendy.
  `DockerService` wysyła operacje przez [`app/socket`](app/socket/socket.py) na
  `SYSTEM_DOCKER_RUNTIME_SOCKET`; nie buduje Dockera sam.
- [`runtime/`](runtime/) (`python -m agents_data_backend.runtime`, unit
  `agents-system-docker.service`, `User=root`):
  - `__main__.py` — composition root: `get_config()` → `Application(config)` →
    `Runtime(config, app).run()`;
  - `app/` — `Application` z `DockerService`, który buduje fasadę
    `DockerManager()` z [`docker/`](docker/); publiczne metody `refresh`,
    `status`, `run`, `stop`, `remove` są API procesu;
  - `runtime/` — składa `lib.runtime.Runtime` z konfiguracji (grupa
    `USER_GROUP`, tryb `0660`). Po związaniu socketu łączy się z wspólnym
    runtime i woła `agents_data_backend.connect_docker_runtime`, jak
    `agents_manager_runtime`.

Gdy root runtime nie działa, komenda zwraca błąd „Docker runtime is not
running”. Klient Dockera powstaje przy pierwszej operacji, więc wyłączony
daemon psuje komendę, a nie start runtime.

## Komendy

| Komenda | Działanie |
| --- | --- |
| `docker_status --show` | Brakujące, obce i zmienione zasoby oraz stan zdrowia: `healthy` / `degraded` / `down`. |
| `docker_refresh --run` | Ponownie wczytuje compose, skanuje Dockera i zwraca status. |
| `docker_up --run [--recreate] [--health-timeout S]` | Tworzy brakujące zasoby, uruchamia zatrzymane kontenery; `--recreate` odtwarza zmienione. Można wołać wielokrotnie. |
| `docker_stop --run [--timeout S]` | Zatrzymuje kontenery stacka w odwrotnej kolejności zależności. |
| `docker_remove --force [--timeout S]` | Usuwa kontenery i sieci stacka. Wolumeny i obrazy zostają. |

`asystem` kieruje komendę bez flag do pomocy, dlatego każda komenda ma
wymaganą flagę wyzwalającą (`--show`, `--run`, `--force`), jak `agents_manager list --show`.

Każda komenda ma osobną klasę w [`app/commands/`](app/commands/), a
`AppService` wybiera ją po nazwie. Wynik jest zawsze obiektem JSON; błąd ma
postać `{"status": "failed", "action", "error", "details"}`.

## Własność zasobów

Każdy utworzony zasób dostaje etykiety `com.agents-system.{app_name, kind,
service_name, hashkey, created_at, updated_at}`. `hashkey` jest liczony
wyłącznie z definicji w compose, bez dat. Status zasobu:

- `managed` — etykieta stacka i zgodny hash;
- `drifted` — etykieta stacka, ale definicja się zmieniła; odtworzenie tylko z `--recreate`;
- `foreign` — brak etykiety albo cudza. Zasób jest raportowany jako konflikt
  i nigdy nie jest zatrzymywany, uruchamiany, odtwarzany ani usuwany.

Wolumeny nigdy nie są odtwarzane ani usuwane. Obrazy pobierane z rejestru (bez
`build:`) są współdzielone i liczą się jako `managed`, jeśli istnieją.

## Architektura `docker/`

`DockerManager()` zwraca `DockerFacade` złożoną przez `ModuleCreator` →
`ClassBuilder`. Serwisy mają interfejsy publiczne (`*Api`) i wewnętrzne
(`*Internal` z `Initializer.initialize`). Każda operacja przechodzi tę samą drogę:

1. `CandidatesService` szuka w Dockerze zasobów o nazwach z compose.
2. `ComposeService.check_current_state()` zwraca `StatePlan`: listy `to_create` i
   `to_check` ze statusem z `LabelsService`. Porównanie robią `VolumesService`,
   `NetworksService` i `ContainersService`.
3. `DeployService` wykonuje plan przez strategie z `strategies/`. Kolejność to
   wolumeny → sieci → obrazy → kontenery, kontenery według `depends_on`, z
   czekaniem na `service_healthy`.
4. `MonitorService` czyta stan kontenerów: status, healthcheck, kod wyjścia,
   liczbę restartów.

Z klientem Dockera rozmawia wyłącznie `DockerUnitsService`.

## Testy

```bash
cd src && python3 -m unittest agents_data_backend.tests.test_docker_stack agents_data_backend.tests.test_application agents_data_backend.tests.test_docker_runtime
```

Testy używają generycznego compose (`alpha`/`beta`) i atrapy Dockera w pamięci
([`tests/fake_docker.py`](tests/fake_docker.py)). Niczego nie uruchamiają na
prawdziwym Dockerze.
