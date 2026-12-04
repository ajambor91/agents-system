# agents_manager_runtime

Osobny runtime transportu danych agentów. Utrzymuje połączenia odbiorców,
subskrybuje strumienie wiadomości i dostarcza zdarzenia do lokalnych aplikacji
`agents_data`. `__main__.py` jest wyłącznie composition rootem, a implementacja
brokera znajduje się w `service.py`.


## Powłoka agenta i osobowość

Instalacja agenta (`InstallerService.install`) zakłada konto z
`/usr/sbin/nologin`. Powłoka nie jest dodawana razem z użytkownikiem, tylko
osobnym krokiem przed `apply_identity`:

1. `link_agent_files(personality)`: status `installing_link_agent_personality_files`;
2. `ShellService.apply_shell`: status `installing_applied_shell`;
3. `apply_identity` (port `AgentRuntimeApplyPersonality`): status `installing_applied_personality`.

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
| `asystem agents_manager apply-personality -n NAME` | `apply_personality(agent_name)` | `PersonalityService.apply_personality` → port `AgentRuntimeApplyPersonality` → `OpenClawRuntime` → `OpenClawFacade` |

Wynik to `{"status", "details"}` ze statusem `configuring_applied_shell`,
`configuring_applied_personality` albo `configuring_failed` (z `break_status`).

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

Testy: `cd src && python3 -m unittest discover -s agents_manager_runtime/tests -t .`
