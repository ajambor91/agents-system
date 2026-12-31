# agents_manager

Komendy `asystem agents …`: instalacja, logowanie, uruchamianie i narzędzia
lokalnych agentów OpenClaw. Moduł działa we wspólnym runtime jako zwykły
użytkownik i sam niczego nie zmienia w systemie: sprawdza flagi i wysyła
żądanie do [`agents_manager_runtime`](../agents_manager_runtime/README.md),
który działa jako root.

## Komendy

Menu i flagi opisuje wyłącznie
[`resources/agents_manager.module.json`](resources/agents_manager.module.json).

| Komenda | Działanie |
| --- | --- |
| `install -p PATH [-n NAME] [--force]` | Instaluje agenta z katalogu z `config.json`, `personality/` i `scripts/`. Ścieżka względna liczy się od katalogu, w którym stoisz. `-n` to zabezpieczenie: inna nazwa niż w `config.json` przerywa instalację przed jakąkolwiek zmianą. |
| `login -n NAME [--provider P] [--cancel]` | Loguje agenta do dostawcy modelu kodem jednorazowym. |
| `login-status -n NAME` | Model agenta, jego logowania i logowanie czekające na kod. |
| `run -n NAME -m MESSAGE` | Jedna tura agenta. |
| `apply-shell`, `apply-personality`, `apply-tools` `-n NAME` | Osobne ustawienie powłoki, osobowości albo narzędzi. Bez `"shell_access": true` w `config.json` agenta odbierają powłokę. |
| `delete -n NAME` | Usuwa agenta. Przerwane usuwanie można powtórzyć. |

`update`, `list`, `status`, `tools`, `wakeup` i `gateway-*` mają w manifeście
`"implementation_status": "not-implemented"`: konsola pokazuje je z dopiskiem
„(jeszcze nie działa)” i odmawia ich wykonania.

### Logowanie agenta

```bash
asystem agents login -n mimir
```

Komenda podaje adres i kod. Kod wpisujesz w przeglądarce, a OpenClaw czeka na to
w tle do 15 minut. Wynik pokazuje `login-status`. Ponowne `login` zwraca ten sam
kod i nie zaczyna nowego logowania; `--cancel` przerywa czekające.

## Budowa

- `app/application.py`: `AgentsApplication(configuration, manifests)` z metodami
  `help` i `execute`;
- `app/services/app_service.py`: sprawdza flagi i wybiera komendę. Wywołać można
  tylko nazwy z `AppService.COMMANDS`;
- `app/services/agent_service.py`: żądania do runtime i ich limity czasu, krótsze
  niż `timeout_seconds` z manifestu;
- `app/services/login_message.py`, `result_message.py`: treść dla człowieka
  (pole `message`); po `run` są to po prostu słowa agenta;
- `app/socket/socket.py`: jedno połączenie na żądanie. Runtime zamyka połączenia
  bezczynne dłużej niż 15 s, a każda z usług może zostać zrestartowana. Żądanie
  nigdy nie jest ponawiane po błędzie transportu.

Wynik to zawsze słownik dla JSON: `{"status", "message", "result"}`, a gdy żądanie
nie doszło do skutku, także `details` z powodem. `status` mówi, czy komenda
zrobiła swoje, i od niego zależy kod wyjścia konsoli. Szczegóły operacji są w
`result.status` i `result.details`. Do dziennika nie trafia ani treść wiadomości
do agenta, ani kod logowania.

Komendy różnych agentów mogą iść równolegle. Zajęty agent odmawia od razu; zasady
opisuje [`agents_manager_runtime`](../agents_manager_runtime/README.md#co-może-iść-naraz).

Testy: `python3 internal_scripts/run_tests.py --level all agents_manager/`
