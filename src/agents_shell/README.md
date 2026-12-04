# agents_shell

Wspólna powłoka w osobnym root runtime. Przyjmuje polecenie przez Unix socket
i wykonuje je przez `/bin/bash` **jako użytkownik, który je wysłał**.
Tożsamość pochodzi z `SO_PEERCRED`, czyli od jądra, a nie z treści żądania.
Wersja startowa jest celowo prosta: brak parsowania polecenia i domyślna
polityka „wszystko dozwolone”. Jest za to punkt rozbudowy o sprawdzanie, czy
polecenie wolno wykonać.

Agenci korzystają z niej przez klienta `agents-shell`, który jest ich login
shellem (sekcja [Klient](#klient-agents-shell)).

## Uruchamianie

Układ jak w [agents_data_backend](../agents_data_backend/README.md):

- [`__main__.py`](__main__.py): `get_main_app(configuration)` buduje
  `ShellApplication` z manifestu modułu; `python3 -m agents_shell` wypisuje
  opis modułu w JSON;
- [`runtime/__main__.py`](runtime/__main__.py): composition root root runtime:
  `get_config()` → `get_main_app(config)` → `Runtime(config, app).run()`;
- [`runtime/runtime.py`](runtime/runtime.py): składa `lib.runtime.Runtime`:
  runtime `agents_shell`, socket `SYSTEM_SHELL_RUNTIME_SOCKET` z trybem `0666`,
  `max_workers=8` (polecenia nie czekają na siebie), `runtime_context=True`
  (tożsamość wywołującego jako `_runtime`).

Unit systemd `agents-system-shell.service` (szablon
[`resources/shell.template.service`](../../resources/shell.template.service),
`User=root`) instaluje instalator w trybie system, po unicie Dockera. Przed
startem unit tworzy katalog socketu `SYSTEM_SHELL_RUNTIME_DIR`
(`${APP_RUNTIME_DIR}-shell`, np. `/run/agents-system-shell`, `0755`). Jest on
poza `APP_RUNTIME_DIR` (`2770`), więc konta agentów mogą się połączyć.

W katalogu modułów moduł ma `"is_runtime": true` i
`"runtime": ["agents_shell"]`, więc `asystem` wysyła do niego `execute` i
`help` prosto na socket. Gdy socketu nie ma, CLI wykonuje moduł lokalnie,
jako bieżący użytkownik.

## Komenda

| Komenda | Działanie |
| --- | --- |
| `shell_exec -c COMMAND [--cwd DIR] [--timeout SECONDS]` | Wykonuje `bash -c COMMAND` jako wywołujący i zwraca wynik. |

```bash
asystem agents_shell shell_exec -c 'id; pwd' --timeout 30
```

Wynik (JSON):

```json
{
  "status": "completed",
  "user": "adam",
  "cwd": "/home/adam",
  "decision": {"allowed": true, "rule": "allow-all", "reason": null},
  "returncode": 0,
  "stdout": "...",
  "stderr": "",
  "stdout_truncated": false,
  "stderr_truncated": false,
  "timed_out": false,
  "duration_ms": 12
}
```

Możliwe statusy:
- `status: "timeout"`: przekroczony limit czasu;
- `status: "denied"`: odmowa polityki (polecenie nie zostało uruchomione), z
  `decision.rule` i `decision.reason`;
- `{"status": "failed", "action", "error", "details"}`: błędne flagi albo
  nieznany wywołujący.

## Klient `agents-shell`

[`client/agents_shell.py`](client/agents_shell.py) to login shell kont
agentów. Ma tylko stdlib, bo instalator kopiuje go poza katalog aplikacji, do
którego agenci nie mają dostępu.

Instalacja (tryb system):
- instalator renderuje w kliencie `{{SYSTEM_SHELL_RUNTIME_SOCKET}}`;
- zapisuje go jako `AGENTS_SHELL_PATH` (`/usr/local/bin/agents-shell`,
  `root:root 0755`) i dopisuje do `/etc/shells`;
- obie zmiany idą przez dziennik (rollback). `asystem-reconfigure` renderuje
  klienta ponownie, a `asystem-uninstall` usuwa go razem z wpisem i ostrzega o
  kontach, które nadal mają tę powłokę.

Kontu agenta ustawia go `agents_manager_runtime` (`ShellService`, `usermod`):
przy instalacji agenta osobnym krokiem przed `apply_identity` albo na żądanie
komendą `asystem agents_manager apply-shell -n NAME`. Jawne `"shell"` w
`config.json` agenta ma pierwszeństwo.

```bash
agents-shell -c 'id; pwd'           # jedno polecenie
agents-shell -lc 'echo "$1"' _ arg  # -l/-i ignorowane, argumenty jako $1...
agents-shell                         # pętla: każda linia ze stdin to osobne polecenie
```

- Każde polecenie to osobne `shell_exec`: wykonuje się w świeżym bashu w
  runtime, z `cwd` klienta. Stan między poleceniami nie jest zachowywany. W
  pętli wyjątkiem są `cd` i `exit`, obsługiwane przez klienta.
- stdin nie jest przekazywany, a env jest minimalne (patrz niżej).
- `-e`, `-u`, `-x`, `-v` są przekazywane jako `set -…`. Inne opcje (`-o`,
  `--rcfile`) dają błąd użycia.
- Limit czasu ustawia `AGENTS_SHELL_TIMEOUT` (1..3600 s, domyślnie 300).
- `AGENTS_SHELL_SOCKET` nadpisuje ścieżkę socketu (testy, tryb dev). Nie daje
  to żadnych uprawnień, bo tożsamość pochodzi z `SO_PEERCRED`.
- Kod wyjścia:
  - kod polecenia;
  - `124`: przekroczony czas;
  - `126`: odmowa polityki;
  - `2`: błąd użycia;
  - `1`: runtime niedostępny lub błąd.

## Jak wykonywane jest polecenie

[`ExecutionService`](app/services/execution_service.py):

1. **Tożsamość**: [`CallerService`](app/services/caller_service.py) bierze
   `pid`, `uid` i `gid` z `_runtime.peer`, a nazwę, home i grupy dodatkowe z
   `/etc/passwd` i `/etc/group`. Bez runtime (lokalnie) wywołującym jest
   bieżący proces.
2. **Przełączenie użytkownika**: proces potomny dostaje `uid`, `gid` i grupy
   dodatkowe wywołującego przed `exec`. Bez roota można wykonać polecenie tylko
   jako własny użytkownik.
3. **Katalog roboczy**: `env --chdir=DIR` już po przełączeniu, więc nie da się
   wejść do katalogu, do którego wywołujący nie ma dostępu. Domyślnie jest to
   home wywołującego.
4. **Środowisko**: `bash --noprofile --norc`. Env jest minimalne: `HOME`,
   `USER`, `LOGNAME`, `SHELL`, `PATH`, `LANG`, `TERM=dumb`, `AGENTS_SHELL=1`.
   `umask 077`, stdin to `/dev/null`.
5. **Limit czasu**: domyślnie 300 s, maksymalnie 3600 s. Po przekroczeniu
   cała grupa procesów (osobna sesja) dostaje `SIGTERM`, a po 2 s `SIGKILL`.
6. **Wyjście**: stdout i stderr mają limit po 256 KiB; nadmiar jest odrzucany
   (`*_truncated: true`).
7. **Audyt**: każde żądanie trafia do logu (w runtime: journal unitu) z
   użytkownikiem, `uid`, `pid`, decyzją i fragmentem polecenia, a po wykonaniu
   z kodem wyjścia i czasem.

Sandbox unitu dziedziczy każde polecenie: `NoNewPrivileges` (bez sudo i
binarek setuid), `RestrictSUIDSGID`, `ProtectSystem=full` (`/usr`, `/boot` i
`/etc` tylko do odczytu), `PrivateTmp`. Home pozostaje dostępny.

## Rozbudowa: sprawdzanie poleceń

Polityka to klasa [`CommandPolicy`](app/policies/command_policy.py) z jedną
metodą:

```python
class CommandPolicy(ABC):
    def check(self, request: ShellRequest) -> PolicyDecision: ...
```

- `ShellRequest` zawiera `caller` (uid, user, home, grupy), `command`, `cwd`
  i `timeout_seconds`.
- Zwróć `PolicyDecision.allow(rule)` albo `PolicyDecision.deny(rule, reason)`.
- Wyjątek w polityce oznacza odmowę (`rule: "policy-error"`, fail closed).
- Domyślna jest [`AllowAllPolicy`](app/policies/allow_all_policy.py).
  Inną politykę przekazuje się w `ShellApplication(configuration, manifests,
  policy=...)`.

## Bezpieczeństwo

- Root runtime nigdy nie wykonuje polecenia z większymi uprawnieniami niż ma
  wywołujący; polityka „allow-all” nie daje nic ponad to, co wywołujący i tak
  może zrobić sam.
- `_runtime` wysłane przez klienta jest odrzucane przez `lib.runtime`.
  Liczy się wyłącznie wartość z `SO_PEERCRED`.
- Socket ma tryb 0666, więc może się połączyć każde lokalne konto (także
  agenci). Jest to bezpieczne, bo polecenie zawsze wykonuje się z prawami
  wywołującego. Ograniczenie do wybranych kont można dodać w `CommandPolicy`.
- Powłoka to warstwa kontroli i audytu, a nie twarda granica: proces
  uruchomiony przez bash może robić wszystko, na co pozwala konto i sandbox
  unitu.

## Testy

```bash
cd src && python3 -m unittest agents_shell.tests.test_application agents_shell.tests.test_runtime agents_shell.tests.test_client
```

Testy uruchamiają prawdziwego basha jako bieżący użytkownik, bez roota. Nie
sprawdzają przełączania na innego użytkownika, bo wymaga roota.
