# agents_manager_runtime

Runtime roota, który zakłada, loguje, uruchamia i usuwa agentów. Przyjmuje
żądania [`agents_manager`](../agents_manager/README.md) przez socket
`SYSTEM_AGENT_MANAGER_RUNTIME_SOCKET` i wykonuje je równolegle
([co z czym może iść naraz](#co-może-iść-naraz)).

`Application` → `AgentsService` → serwisy przypadków użycia (`app/services/`) →
porty (`app/ports/`) → `OpenClawRuntime` → `OpenClawFacade`. Tylko fasada zna
komendy `openclaw`; wykonuje je jako użytkownik gatewaya (`runuser`, `bash -il`).
Zawieszona komenda jest zatrzymywana razem ze swoimi procesami: po 300 s, a tura
agenta po 900 s. `__main__.py` jest wyłącznie composition rootem.

`config.json` agenta musi mieć `schema_version: 1`, `kind: "agent-config"`,
`name`, `user` i `model`. Nazwa staje się kontem Linux, więc pasuje do
`[a-z_][a-z0-9_-]{0,31}`. Rejestr zainstalowanych agentów
(`INSTALLED_AGENTS_LIST_PATH`) jest podmieniany atomowo, a uszkodzony jest
błędem, nie pustą listą.

## Co może iść naraz

Runtime ma 16 wątków (`Runtime.MAX_WORKERS`), a o tym, co wolno zacząć,
rozstrzyga `ActivityService`:

| Praca | W tym samym czasie |
| --- | --- |
| tura agenta (`run`) | tury innych agentów, razem najwyżej 8 (`MAX_TURNS`); ten sam agent ma jedną turę |
| zmiana (`install`, `delete`, `apply-*`) | tury innych agentów; druga zmiana nie, bo wszystkie piszą do kont, rejestru agentów i konfiguracji OpenClaw |
| `login` | tura tego agenta tak, jego zmiana nie; powtórzone `login` dostaje ten sam kod |
| `login-status`, `login --cancel` | zawsze |

Kolidujące żądanie nie czeka w ukrytej kolejce. Od razu dostaje odmowę ze
statusem `agent_busy` i powodem, np. „Agent mimir jest zajęty. Trwa tura agenta
mimir (od 18:04:11)”. Instalacja poznaje nazwę agenta dopiero z `config.json`,
więc zajmuje go po odczytaniu pliku, przed pierwszą zmianą.

Odpowiedź każdej metody to `{"status", "successful", "details"}`; `successful`
mówi, czy zlecona rzecz została zrobiona.

## Logowanie agenta do dostawcy modelu

| Metoda | Use case |
| --- | --- |
| `login_agent(agent_name, provider=None, cancel=False)` | `LoginService.login` / `cancel` |
| `login_status(agent_name)` | `LoginService.status` |

`DeviceLogin` uruchamia na pseudoterminalu `openclaw models auth login
--provider P --agent NAME --device-code --profile-id P:NAME`:

- pseudoterminal, bo OpenClaw bez terminala odmawia logowania;
- `--profile-id`, bo bez niego OpenClaw importuje cudze logowanie (Codex)
  zamiast zacząć nowe;
- proces żyje w runtime między żądaniami, więc kod czeka, aż człowiek go
  potwierdzi. Koniec następuje po potwierdzeniu, `--cancel`, usunięciu agenta
  albo po 16 minutach. Restart runtime też przerywa czekające logowanie.

Na agenta czeka najwyżej jedno logowanie. Domyślny dostawca to początek nazwy
modelu (`openai/…`). Wyjście komendy zawiera kod, dlatego nie trafia do
dziennika. Dostawcy bez kodu jednorazowego nie da się tak zalogować: komenda
podaje wtedy polecenie do wykonania ręcznie.

Statusy: `login_waiting`, `login_completed`, `login_cancelled`,
`login_not_pending`, `login_checked`, `login_failed`.

## Powłoka agenta i osobowość

Instalacja agenta (`InstallerService.install`) zakłada konto z
`/usr/sbin/nologin`. Powłoka nie jest dodawana razem z użytkownikiem, tylko
osobnym krokiem przed `apply_identity`:

1. `copy_agent_files(personality)`: status `installing_link_agent_personality_files`.
   Pliki `*.md` trafiają do home jako zwykłe pliki `root:root 0644`, nie jako
   dowiązania: OpenClaw nie czyta plików workspace, które są dowiązaniami
   (w logu gatewaya: `bootstrap file is unreadable`);
   Agent może czytać swoje zasady, ale nie może ich zmienić, usunąć ani podmienić.
   Sam właściciel pliku tu nie wystarcza: kto pisze w katalogu, ten może w nim
   podmienić każdy plik. Dlatego `SystemService.protect_home` oddaje home rootowi
   i ustawia bit „sticky”, jak w `/tmp`; agent ma pełne prawa do własnych plików
   przez ACL. `apply-personality` robi to samo na zainstalowanym agencie. Przed
   `userdel` tak zabezpieczony home wraca do konta, bo cudzego `userdel` nie usuwa.
   Chronione są tylko pliki, które zawiera osobowość. Skutek uboczny
   (`fs.protected_regular=2`): do pliku, który inne konto położy wprost w home,
   agent nie dopisze przez `>>`; w podkatalogach to ograniczenie nie działa;
2. `ShellService.set_login_shell`: status `installing_applied_shell`;
3. `ShellService.set_shell_access`: status `installing_granted_shell_access`
   (sekcja [Narzędzia agenta](#narzędzia-agenta-agents-shell-w-turach));
4. `apply_identity` (port `AgentRuntimeApplyPersonality`): status `installing_applied_personality`;
5. `ToolsService.apply` (port `AgentRuntimeTools`): status `installing_applied_tools`.

**Powłokę nadaje się świadomie.** Tylko agent z `"shell_access": true` w
`config.json` dostaje powłokę logowania i `agents-shell` w turach. Brak pola znaczy
`false`: konto zostaje z `nologin`, reguła sudoers i serwer MCP nie powstają (a stare
znikają), a polityka narzędzi zabrania każdej drogi do poleceń. Taki agent tylko
rozmawia. `apply-shell` i `apply-tools` stosują bieżącą wartość pola, więc nimi
też odbiera się powłokę zainstalowanemu agentowi.

Szczegóły kroku powłoki:
- domyślna powłoka to `AGENTS_SHELL_PATH` (`/usr/local/bin/agents-shell`,
  instalowana przez instalator agents-system);
- jawne `"shell"` w `config.json` agenta ma pierwszeństwo;
- `ShellService` wymaga, żeby powłoka była bezwzględną ścieżką do pliku
  wykonywalnego root-owned, zapisywalnego tylko przez roota i wpisanego do
  `/etc/shells`. Potem wywołuje `usermod --shell`. To operacja systemowa (root),
  a nie OpenClaw, więc nie stoi za portem ani fasadą.

Cleanup po błędzie instalacji (`RemovingService._cleaning`): od
`installing_applied_shell` cleanup najpierw przywraca `nologin`
(`cleaning_cleaned_shell`), a dopiero potem usuwa konto. Dzięki temu konto bez
powłoki zostaje nawet wtedy, gdy `userdel` się nie powiedzie.

Każdy krok można też wywołać osobno, na zainstalowanym agencie:

| Komenda | Application / AgentsService | Use case |
| --- | --- | --- |
| `asystem agents_manager apply-shell -n NAME` | `apply_shell(agent_name)` | `ShellService.configure` |
| `asystem agents_manager apply-personality -n NAME` | `apply_personality(agent_name)` | `PersonalityService.apply_personality`: `copy_agent_files`, potem port `AgentRuntimeApplyPersonality` → `OpenClawRuntime` → `OpenClawFacade` |
| `asystem agents_manager apply-tools -n NAME` | `apply_tools(agent_name)` | `ToolsService.configure`: `set_shell_access`, potem port `AgentRuntimeTools` → `OpenClawRuntime` → `OpenClawFacade` |

Wynik to `{"status", "details"}` ze statusem `configuring_applied_shell`,
`configuring_applied_personality`, `configuring_applied_tools` albo
`configuring_failed` (z `break_status`).

`run` z odpowiedzią `401 Unauthorized` od dostawcy modelu zwraca
`AgentAuthenticationError` z podpowiedzią `asystem agents login`. Oznacza to brak
ważnego logowania w OpenClaw, a nie błąd powłoki: tura działa w procesie
gatewaya, jako jego użytkownik. Model, którego dostawca nie udostępnia, daje
`AgentModelError`.

## Narzędzia agenta: agents-shell w turach

Agent z nadaną powłoką (`"shell_access": true`) wykonuje polecenia w turze wyłącznie narzędziem MCP
`agents-shell-<agent>__shell_exec`. Narzędzie trafia do runtime
`agents_shell` jako konto agenta (przepływ w
[README agents_shell](../agents_shell/README.md#adapter-mcp-agents-shell-mcp)).
Bez tego OpenClaw (harness Codex) wykonywałby polecenia natywnym shellem w
procesie gatewaya, czyli jako użytkownik gatewaya.

1. **Dostęp** (`ShellService.grant_shell_access`, root, operacja systemowa):
   - plik `/etc/sudoers.d/agents-system-<agent>` (0440) z regułą
     `<gateway> ALL=(<agent>) NOPASSWD: <AGENTS_SHELL_MCP_PATH> ""`, gdzie
     pusty `""` blokuje dodatkowe argumenty;
   - plik jest zapisywany obok jako tymczasowy, sprawdzany przez
     `visudo -c -q -f`, a dopiero potem podmieniany przez `os.replace`;
   - adapter musi być bezwzględną ścieżką do zwykłego pliku wykonywalnego,
     root-owned i niezapisywalnego przez grupę ani innych;
   - nigdy dla roota, a konto gatewaya musi mieć inny `uid` niż agent;
   - `revoke_shell_access` usuwa plik i jest idempotentne.
2. **Serwer MCP** (`openclaw mcp set agents-shell-<agent>`):
   - `command` to `/usr/bin/sudo`, a `args` to `-n -u <agent> -- <AGENTS_SHELL_MCP_PATH>`;
   - `codex.agents: [<agent>]` ogranicza serwer do tego agenta;
   - `codex.defaultToolsApprovalMode: "approve"` znosi pytanie operatora przy każdym wywołaniu.
3. **Polityka narzędzi** (`openclaw config set agents.entries.<agent>.tools … --strict-json`):
   - `allow` to `tools.allow` i `tools.alsoAllow` z `config.json` plus
     narzędzie powłoki. Skończona lista wyłącza natywny shell i narzędzia
     plików Codexa, dlatego nazwy z `*` są odrzucane;
   - `deny` to `tools.deny` plus zawsze `exec` i `process`;
   - pozostałe klucze (np. `profile`) przechodzą bez zmian, a przestarzałe
     `also_allow` jest pomijane.

Bez nadanej powłoki krok 1 usuwa regułę sudoers, krok 2 usuwa serwer MCP, a polityka:
- zamiast narzędzia powłoki dopisuje do `allow` nieszkodliwe `session_status`. Lista
  nie może być pusta, bo pustą OpenClaw czyta jako „wolno wszystko”;
- dopisuje do `deny` to, co jest poleceniem albo do niego prowadzi
  (`ToolsService.DENIED_WITHOUT_SHELL`): `group:runtime`, `group:fs`, zadania z
  harmonogramu, terminal, węzły, sesje innych agentów i cudze `agents-shell-*`.
  Zakaz wygrywa z `tools.allow` z `config.json`.

Użytkownika gatewaya podaje port (`AgentRuntimeTools.gateway_user`). Dziś
`OpenClawFacade` zwraca stałą wartość.

Cofanie:
- cleanup po błędzie instalacji, od `installing_applied_tools`, wywołuje
  `openclaw mcp unset` (brak serwera nie jest błędem);
- od `installing_granted_shell_access` usuwa regułę sudoers, przed `userdel`;
- `remove` robi oba kroki przed usunięciem konta.

## Resztki poprzednich instalacji

Zanim instalacja cokolwiek utworzy (status `installing_checking_agent_exists`),
sprawdza, czy po wcześniejszej instalacji agenta o tej nazwie coś zostało.

Konto Linux o tej nazwie zawsze przerywa instalację, także z `--force`.
Instalacja nie przejmuje istniejących kont.

Pozostałe resztki to:
- katalog domowy;
- agent w OpenClaw (`openclaw agents list --json`);
- katalog `APP_DATA_DIR/<agent>` bez wpisu w rejestrze.

Bez `--force` instalacja kończy się od razu błędem z listą resztek; cleanup
nie jest potrzebny. Z `--force`:
1. stary home zostaje przeniesiony do `<home>.stale-<UTC>`, bez kasowania
   (ścieżka jest w `details.moved_aside`);
2. stary agent jest usuwany przez `openclaw agents delete --force`;
3. katalog danych jest usuwany.

Potem instalacja przebiega normalnie. Katalogi `*.stale-*` trzeba przejrzeć i
usunąć ręcznie.

### Niedokończone usunięcie agenta w OpenClaw

`openclaw agents delete` przenosi workspace agenta do Kosza użytkownika
gatewaya. U nas workspace to katalog domowy agenta, który należy do konta
agenta w `/home` (własność roota). Gdy ten katalog jeszcze istnieje,
przeniesienie się nie udaje i OpenClaw zostawia usuwanie jako niedokończone
(`agent_deletion_journal`). Takiego agenta nie ma w `agents list`, ale
`agents add` odmawia: `deletion cleanup is still pending`.

- Z `--force` preflight, po odsunięciu starego home, wywołuje
  `finish_pending_deletion` (port `AgentRuntimeRemove`), czyli
  `agents delete <id> --force`. Ta komenda wznawia zaległe usuwanie, a gdy
  nic nie zalega, odpowiada „not found”.
- Bez `--force` OpenClaw nie pozwala tego sprawdzić z góry. Błąd przychodzi z
  `add_agent` jako `AgentDeletionPendingError` z podpowiedzią `--force`, a
  cleanup wycofuje wcześniejsze kroki.
- `remove_agent` zgłasza `AgentDeletionIncompleteError`, gdy OpenClaw nie
  usunie którejś ścieżki (`failed` w wyniku), zamiast kończyć się sukcesem.

Cleanup po błędzie instalacji jest best-effort: wykonuje wszystkie kroki
cofania. Błąd jednego kroku nie zatrzymuje pozostałych i trafia do
`exceptions["cleaning:<krok>"]`, a status to wtedy `cleaning_error`. Agent
OpenClaw jest usuwany dopiero po koncie (`userdel -r` usuwa home), żeby
OpenClaw nie musiał niczego przenosić i domknął usuwanie.

## Usuwanie agenta

`RemovingService.remove` cofa kolejno: narzędzia, regułę sudoers, konto z home,
agenta OpenClaw, pliki i na końcu wpis w rejestrze. Błąd zatrzymuje usuwanie, ale
wpis zostaje, więc komendę można powtórzyć: to, czego już nie ma, jest pomijane.

Testy: `python3 internal_scripts/run_tests.py --level all agents_manager_runtime`
