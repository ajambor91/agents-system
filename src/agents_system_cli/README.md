# Agents System CLI

Instalowalny moduł Pythona udostępniający konsolę i API `agents_system_cli` wraz z
zależnością od lokalnej biblioteki `unix-socket-client`.

## Instalacja z repozytorium

Lokalne projekty należy przekazać do jednego wywołania `pip`. Dzięki temu
resolver użyje lokalnego źródła biblioteki i nie będzie szukał jej w indeksie:

```bash
python -m pip install \
  ./agents-system/src/lib/json_loader \
  ./agents-system/src/lib/manifests_loader \
  ./agents-system/src/lib/modules_catalog \
  ./agents-system/src/manifests \
  ./agents-system/src/lib/unix_socket \
  ./agents-system/src/agents_system_cli
```

W trybie developerskim:

```bash
python -m pip install --editable ./agents-system/src/lib/json_loader --editable ./agents-system/src/lib/manifests_loader --editable ./agents-system/src/lib/modules_catalog --editable ./agents-system/src/manifests --editable ./agents-system/src/lib/unix_socket
python -m pip install --editable ./agents-system/src/agents_system_cli
```

## Import

```python
from agents_system_cli import AgentsSystemCLI
from agents_system_cli.__main__ import execute
from shared import get_config

application = AgentsSystemCLI(get_config())
result = execute(["--agent"], application=application)
```

`AgentsSystemCLI` przyjmuje wyłącznie zainicjalizowany obiekt `Configuration`.
Entrypoint `python -m agents_system_cli` deleguje start do `app/console.py`. Konsola tworzy
`Configuration` z aktywnego `app_env.json` przed wyborem runtime lub wykonania
lokalnego. `ModuleDispatcher` korzysta z tej samej konfiguracji i klienta
`SocketClientBuilder().create(SocketConfiguration(...)).get()`.

`AgentsSystemCLI` udostępnia `run()` i `runtime_available()`.
Menu i komendy pochodzą z aktywnego manifestu modułów. Ogólna pomoc
(`asystem`, `asystem --help`) jest renderowana lokalnie. Wywołania przez socket
przechodzą przez moduł `agents_system`:

- komenda z flagami: `execute(module_name, method_name, flags)`;
- sama sekcja, komenda bez flag lub `--help`: `help(module_name, method_name, flags)`.

Dla samej sekcji `method_name` jest nazwą sekcji; dla komendy jest to
`method` z manifestu lub jej `name`. `flags` jest słownikiem `{nazwa_flagi: wartość}` bez metadanych.
Flagi bez wartości mają wartości boolowskie, np.
`{"installed": true, "running": false}`. Parser zachowuje typy i wartości
domyślne z manifestu.
Brak flag komendy kieruje do `help`, także gdy manifest definiuje flagi
wymagane lub domyślne. Flagi trybu wyjścia, np. `--json`, nie uruchamiają `execute`.

`asystem --version` podaje wydanie i commit z pliku `release.json`, który zapisuje instalator.
Działa także bez ustawień i bez runtime.

Komenda z `"implementation_status": "not-implemented"` ma w pomocy dopisek
„(jeszcze nie działa)”, a jej wywołanie kończy się błędem, zanim cokolwiek
zostanie wysłane. Flaga typu `path` staje się ścieżką bezwzględną względem
katalogu użytkownika, bo komenda działa w usłudze o innym katalogu roboczym.
Flagę wymaganą trzeba podać, także gdy ma wartość domyślną. Konsola pilnuje też
`exclusive_groups`: ile flag z grupy wolno podać naraz.

Kody wyjścia: `0` – zrobione; `1` – komenda się nie powiodła, czyli runtime
odpowiedział błędem albo `status` wyniku to `false`, `failed`, `denied` lub
`timeout`; `2` – błędne wywołanie; `130` – przerwane przez użytkownika. W trybie
dla człowieka niepowodzenie idzie na stderr, w `--json` i `--agent` wynik
zostaje na stdout.

Konsola czeka na odpowiedź runtime domyślnie 30 s. Komenda w `*.module.json`
może to zmienić opcjonalnym `timeout_seconds` (dodatnia liczba całkowita), np.
`docker_up` ma 1800 s. Dotyczy tylko `execute`; `help` zostaje przy 30 s.

Runtime otrzymuje te argumenty w polu `kwargs` koperty socketu,
a metoda docelowa przyjmuje je przez `**kwargs`. Przy braku runtime lokalny
loader ładuje wybrany moduł z manifestu i wywołuje jego
`execute(method_name, flags)` albo `help(method_name, flags)`, bez argumentu
`module_name`, przez `**kwargs`. W obu trybach `flags` ma taki sam format
słownika; przez socket jest serializowany do JSON.
Błąd po wysłaniu żądania nie powoduje ponownego wykonania lokalnego.
Moduł `agents_system` musi udostępniać metody `execute` oraz `help`.
