# agents_data_backend

Generyczny menedżer stacka Docker. Utrzymuje Dockera w stanie opisanym przez
[`docker/docker_files/docker-compose.yml`](docker/docker_files/docker-compose.yml)
i monitoruje jego stan. Usługa nie wie, co uruchamia: trwałość danych, polityki
pamięci czy healthchecki są treścią pliku compose, a nie kodu.

Porty są publikowane tylko na `127.0.0.1`: Redis nie ma hasła, a Docker omija
zaporę hosta. Usługi, na które czekają inne, mają healthcheck i warunek
`service_healthy`.

Plan migracji usług danych: [COMMUNICATION_STACK_MERGE.md](../../COMMUNICATION_STACK_MERGE.md).

## Uruchamianie

- Runtime ładuje `DataBackendApplication` z [`meta.json`](meta.json)
  (`app.application`) we własnym runtime roota (niżej).
- Gdy runtime jest niedostępny, `agents_system_cli` ładuje
  `get_main_app(configuration)` z [`__main__.py`](__main__.py).
- `python3 -m agents_data_backend` wypisuje opis modułu w JSON.

### Root runtime Dockera

Docker wymaga roota, dlatego cała aplikacja działa w osobnym procesie, jak
`agents_manager_runtime`: unit `agents-system-docker.service` (`User=root`,
szablon `resources/docker.template.service`) uruchamia
`python -m agents_data_backend.runtime`.

- [`runtime/__main__.py`](runtime/__main__.py) — composition root:
  `get_config()` → `get_main_app(config)` (to samo `DataBackendApplication`) →
  `Runtime(config, app).run()`;
- [`runtime/runtime.py`](runtime/runtime.py) — składa
  `lib.runtime.Runtime` z konfiguracji: runtime `agents_data_backend`,
  socket `SYSTEM_DOCKER_RUNTIME_SOCKET`, grupa `USER_GROUP`, tryb `0660`.
  Metody z `_` nie są dostępne przez socket.

W manifeście modułów moduł ma `"is_runtime": true` i
`"runtime": ["agents_data_backend"]`: jest własnym runtime, więc wspólny
runtime (`main`) go nie ładuje. `asystem` wysyła `execute`/`help`
prosto na socket root runtime. Gdy socketu nie ma, CLI uruchamia moduł lokalnie
przez `get_main_app`.

Klient Dockera powstaje przy pierwszej komendzie. Jeśli daemon Dockera nie
działa, komenda zwraca błąd, ale runtime startuje normalnie.

## Komendy

| Komenda | Działanie |
| --- | --- |
| `docker_status --show` | Brakujące, obce i zmienione zasoby oraz stan zdrowia: `healthy` / `degraded` / `down`. |
| `docker_refresh --run` | Ponownie wczytuje compose, skanuje Dockera i zwraca status. |
| `docker_up --run [--recreate] [--health-timeout S]` | Tworzy brakujące zasoby, uruchamia zatrzymane kontenery; `--recreate` odtwarza zmienione. Można wołać wielokrotnie. |
| `docker_stop --run [--timeout S]` | Zatrzymuje kontenery stacka w odwrotnej kolejności zależności. |
| `docker_restart --run [--service NAZWA[,NAZWA]] [--timeout S] [--health-timeout S]` | Restartuje kontenery stacka albo wskazane usługi compose: zależne zatrzymuje pierwsze, zależności uruchamia pierwsze. Zatrzymane uruchamia, niczego nie tworzy. |
| `docker_remove --force [--timeout S]` | Usuwa kontenery i sieci stacka. Wolumeny i obrazy zostają. |

`asystem` kieruje komendę bez flag do pomocy, dlatego każda komenda ma
wymaganą flagę wyzwalającą (`--show`, `--run`, `--force`), jak `agents_manager list --show`.

Wynik `docker_restart` to `restarted`, `started` (były zatrzymane), `failed`
z powodem i `health`. Nieznana, obca albo nieutworzona usługa przerywa komendę,
zanim cokolwiek stanie; tak samo usługa, której zależność nie działa i nie jest
na liście. Kontener, którego nie da się zatrzymać, nie blokuje ponownego
uruchomienia pozostałych.

Każda komenda ma osobną klasę w [`app/commands/`](app/commands/), a
`AppService` wybiera ją po nazwie. Wynik jest zawsze obiektem JSON; błąd ma
postać `{"status": "failed", "action", "error", "details"}`. Status `failed` ma też
wynik, w którym któryś kontener nie wstał (lista `failed`); pozostałe mają
`completed`. Komendy tego modułu idą po kolei.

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
python3 internal_scripts/run_tests.py --level all agents_data_backend
```

Testy używają generycznego compose (`alpha`/`beta`) i atrapy Dockera w pamięci
([`tests/fake_docker.py`](tests/fake_docker.py)). Niczego nie uruchamiają na
prawdziwym Dockerze.
