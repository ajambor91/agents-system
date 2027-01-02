# Agents System installer

Ta aplikacja jest implementacją nadrzędnego kontraktu
[`src/resources/installer.json`](src/resources/installer.json). Nie jest komendą control plane z
`src/agents_system`; ma własny entrypoint `src/__main__.py`, klasę `Installer` oraz
rollback sterowany dziennikiem.

## Uruchomienie

Instalacja wymaga roota. Bez `--mode` wybierany jest `system`:

```bash
sudo ./install/install.sh --yes --mode dev --invoker "$USER"
sudo ./install/install.sh --yes --mode system --invoker "$USER"
```

Przy zwykłym `sudo` opcję `--invoker` można pominąć, ponieważ instalator użyje
`SUDO_USER`. W trybie `dev` bezpośrednie uruchomienie z konta root bez `SUDO_USER` wymaga
`--invoker`; tryb `system` wybiera wtedy użytkownika wywołującego.

`dev` bez `--clone-repo` nie kopiuje repozytorium: tworzy dowiązanie instalacyjne do bieżącego checkoutu i używa konta wywołującego. `dev --clone-repo` tworzy lub wykorzystuje dedykowane konto `USER_SYSTEM` i kopiuje pełne repozytorium wyłącznie do katalogu domowego `USER_SYSTEM` (`USER_SYSTEM_HOME/agents-system`); nie kopiuje go do katalogu invokera.
Tryb `system` ma fallbacki `/opt`, `/etc/<APP_NAME>`, `/var/lib/<APP_NAME>`
i `/run/<APP_NAME>`. Wartości są rozwiązywane kolejno: jawna flaga CLI,
`resources/default_install.json` (jeśli istnieje), `install/src/resources/default_install.json`,
a na końcu fallback trybu.

Istniejąca aplikacja, konfiguracja lub jednostka zatrzymuje instalację. Żeby ją
odświeżyć i zachować konfigurację, użyj `reinstall.sh`; `--force` zastępuje ją nową,
z konfiguracją z szablonu. Obce katalogi, jednostki i komendy są zawsze odrzucane.

Resztki nie przeszkadzają i nie wymagają `--force`: dane zachowane przez dezinstalator,
dowiązania komend po usuniętej aplikacji, katalogi w `/run`, a nawet usługa, która działa
mimo skasowanego pliku jednostki. Instalator sprawdza tylko, czy należą do tej instalacji.

Po przygotowaniu katalogów danych instalator kopiuje `resources/agents-system.json`
do `INSTALLED_MODULES_DIR/agents-system.json`. Ścieżkę odczytuje z wyrenderowanego
`app_env.json`. Plik ma uprawnienia `0660` i właściciela aplikacji; zapis jest atomowy
i objęty rollbackiem. Istniejący plik wymaga `--force`.

Po pozostałych zmianach plików, przed uruchomieniem runtime, instalator zapisuje
`APP_DIR/src/.env`. Plik zawiera dokładnie jedną zmienną:

```dotenv
ABSOLUTE_CONFIG_PATH=<wyrenderowany APP_ENV_PATH>
```

Zmiana jest rejestrowana w dzienniku i podlega rollbackowi.

## Dziennik i rollback

Każda operacja tworzy katalog `0700` należący do root:

```text
/var/lib/agents-system-installer/agents-system-install_<UTC>_<losowy-sufiks>/
```

Dzienniki przeżywają rozruch i leżą poza katalogiem danych, do którego pisze konto
systemowe. Zostaje pięć najnowszych; starsze zakończone znikają po udanej operacji.
`reinstall`, `reconfigure` i `uninstall` same znajdują ostatnią operację, która nie
została cofnięta; `--journal` wskazuje inną.

Po błędzie rollback wykonuje się automatycznie. Po sukcesie ścieżka dziennika
jest zwracana w wyniku i można użyć jej ręcznie:

```bash
sudo ./install/rollback.sh --yes --journal /var/lib/agents-system-installer/agents-system-install_...
```

Operację przerwaną w połowie (np. brakiem prądu) trzeba najpierw cofnąć: następna
odmówi i poda gotowe polecenie. Gdy dzienniki przepadły, instaluj z `--force`.

Rollback akceptuje wyłącznie dokładny, zweryfikowany katalog dziennika i
odwraca operacje w kolejności odwrotnej. Nie usuwa zasobów, których pochodzenia
nie potwierdza dziennik.

## Aktualny entrypoint i operacje lifecycle

Wszystkie wrappery są w `install/` i uruchamiają wspólny entrypoint
`install/src/__main__.py` przez bezpośrednie wywołanie Pythona.
Każdy use-case (`Installer`, `Uninstaller`, `Reinstaller`, `Reconfigure`,
`InstallationRollback`, `Deployment`, `Backup`, `Restore`) dziedziczy po `InstallerParent`. Wspólne operacje
plikowe, parsowanie, walidacja pochodzenia i transakcje należą do `shared/`,
a stałe do `consts/`.

```bash
sudo ./install/install.sh --yes --mode system
sudo ./install/deploy.sh --yes --release 0.1.0
sudo ./install/reinstall.sh --yes
sudo ./install/reinstall.sh --yes --source /path/to/checkout
sudo ./install/reconfigure.sh --yes --envs /path/to/new/app_env.json
sudo ./install/uninstall.sh --yes
sudo ./install/uninstall.sh --yes --purge-data
sudo ./install/rollback.sh --yes --journal /var/lib/agents-system-installer/agents-system-install_...
sudo asystem-backup --yes
sudo asystem-restore --yes --backup /var/backups/agents-system/agents-system-backup_...
```

Reinstalacja jest
transakcyjnym zastąpieniem aplikacji z zachowaniem aktywnego `app_env.json`
i danych. Odinstalowanie usuwa sprawdzone wrappery, jednostkę systemd,
konfigurację, katalog runtime oraz aplikację. W trybie dev bez klonowania
usuwa dowiązanie instalacyjne, wskaźnik `src/.env` i wygenerowaną paczkę `src/install`; checkout pozostaje.
Dane i konta są zachowane. `--purge-data` usuwa także oznaczony katalog danych, oba urzędy
i dzienniki instalatora, bo trzymają kopie danych, kluczy i haseł. Tego nie da się cofnąć.

`--envs` wskazuje pełny, wyrenderowany dokument `kind:
"agents-system-environment"`, `schema_version: 1`. Jest odczytywany i walidowany
przed otwarciem dziennika, zatrzymaniem usługi i utworzeniem kopii zapasowych.
Wymagane są zmienne kontraktu, ich opisy i przykłady, prawidłowe typy, nazwy,
bezpieczne ścieżki oraz zgodność powiązanych ścieżek. Model odrzuca duplikaty,
niepoprawne wartości i nierozwiązane placeholdery; `{{agent_name}}` pozostaje
obsługiwanym placeholderem szablonów agenta.

Reconfigure zmienia konfigurację, odtwarza klasę `Configuration` i manifest
listy modułów oraz aktualizuje jednostkę systemd. Ścieżki instalacji, danych,
runtime, aktywnego JSON i konta nie mogą się zmienić; taka zmiana wymaga
osobnej migracji zasobów. Usługa systemowa jest zatrzymywana przed zmianami
i ponownie uruchamiana po ich zastosowaniu. W dev runtime musi być zatrzymany,
a jego sockety usunięte przed operacją lifecycle. Kontrola obejmuje również
`SYSTEM_AGENT_MANAGER_RUNTIME_SOCKET`. Ścieżki socketu i pliku PID Managera
(`SYSTEM_AGENT_MANAGER_RUNTIME_PID`) są renderowane z szablonu środowiska
i udostępniane przez generowaną klasę `Configuration`.

Każda operacja mutująca tworzy własny dziennik. Błąd powoduje próbę rollbacku,
obejmującą konfigurację, wygenerowane pliki, dowiązania i wcześniejszy stan
usługi. Odinstalowanie bez `--purge-data` także można cofnąć przez jego dziennik. Operacje nie
pobierają niczego z sieci; `--source` wybiera istniejący lokalny checkout.
Kontrakty i manifesty API poszczególnych wrapperów znajdują się w `install/`.

Generator wywołany przez instalator otrzymuje kontrolowane środowisko procesu
z wcześniej rozwiązaną tożsamością instalacji i systemowym `PATH`. Nie odczytuje
konfiguracji poprzedniej instalacji przez hostowy `get_var`. Reguły pierwszeństwa
konfiguracji aplikacji i samodzielnie wywoływanego renderera pozostają opisane
w kontrakcie środowiska.

Instalator kopiuje `install/src` do `MODULES_DIR/install`, czyli `APP_DIR/src/install`
według aktywnego `app_env.json`, również w trybie dev. W `/usr/local/bin`
publikuje dowiązania `asystem-uninstall`, `asystem-reinstall`, `asystem-reconfigure`,
`asystem-backup` i `asystem-restore` do wrapperów aplikacji. Tryb dev pozwala jawnie wybrać
inny katalog przez `--commands-dir`.

Każda operacja wymaga `--yes`. `--help` i `-h` działają bez potwierdzenia
i bez roota. Metoda `InstallerParent.help()` wybiera JSON w `resources/`
paczki: `installer.json`, `uninstaller.json`, `reinstaller.json`,
`reconfigure.json`, `rollback.json`, `deployment.json`, `backup.json` albo `restore.json`. Pomoc przedstawia użycie i opcje
konkretnej komendy. Przykład: `asystem-reconfigure --help`.

### Wydanie i źródło plików

Instalator zapisuje w `APP_DIR/release.json` numer z pliku `VERSION`, commit i to, czy źródło
jest dokładnie oznaczonym wydaniem. Czyta to `asystem --version`.

`deploy.sh` bierze pliki znacznika przez `git archive` do
`/var/lib/agents-system-installer/releases/<numer>-<commit>` i uruchamia instalator z tego
katalogu: `install`, gdy systemu nie ma, a `reinstall`, gdy jest. Katalog wydania zostaje, dopóki
wskazuje go któryś dziennik.

`reinstall.sh` instaluje katalog, w którym leży. `asystem-reinstall` leży w zainstalowanym
systemie, więc bierze źródło z ostatniego dziennika.

### Kopie zapasowe

Kopia to katalog `0700` z czterema plikami i sumami kontrolnymi w `backup.json`: oba urzędy jako
`tar` i bazy `office` oraz `appdb` z `mongodump`. Na czas kopii trzymane są blokady obu urzędów,
a kontenery `authorization_officium` i `mail_ministerium` są wstrzymane (`docker pause`), więc pliki i baza opisują
tę samą chwilę. Kontenery instalator rozpoznaje po etykiecie `com.agents-system.app_name`.

Odtwarzanie sprawdza sumy, zapisuje bieżący stan jako nową kopię, zatrzymuje usługi i kontenery,
podmienia katalogi urzędów oraz zawartość baz i wszystko uruchamia. MongoDB przy starcie bierze
hasła z plików urzędu, więc hasła z kopii też działają. Po błędzie ta sama droga przywraca stan
sprzed polecenia.

### Urzędy i konto usług

W trybie system, zanim wstaną usługi, instalator:

- zakłada konto systemowe `SERVICES_ACCOUNT` (domyślnie `agents-services`) bez logowania
  i bez katalogu domowego; istniejące konto z powłoką logowania odrzuca;
- zakłada urząd IPC w `IPC_OFFICE_DIR` i urząd danych w `DATA_OFFICE_DIR`
  (domyślnie `/etc/agents-system-ipc` i `/etc/agents-system-data-office`, root:root).
  Istniejących praw, zakazów, kluczy i haseł nie rusza. Dezinstalator usuwa je tylko
  z `--purge-data`.

Potrzebny jest pakiet `python3-cryptography`; jego brak instalator zgłasza przed
pierwszą zmianą. W trybie dev urzędy zakłada się ręcznie:

```bash
sudo asystem office init --run
```

```bash
sudo asystem data-office init --run
```

### Czyszczenie do zera (tylko dla deweloperów)

`internal_scripts/agents-system-wipe.sh` usuwa instalację bez dziennika i bez
rollbacku. Skrypt jest wewnętrzny: instalator go nie publikuje.

```bash
sudo internal_scripts/agents-system-wipe.sh --yes --dry-run          # tylko pokazuje kroki
sudo internal_scripts/agents-system-wipe.sh --yes --install --agent mimir -v
```

Usuwa:
- unity `agents-system*`;
- agentów z rejestru, konta z powłoką `agents-shell` i agentów podanych przez
  `--agent`: każdego najpierw z kontem i katalogiem domowym, potem w
  OpenClaw;
- katalogi instalacji, konfiguracji, obu urzędów (prawa, zakazy, klucze, hasła), danych i runtime,
  regułę `tmpfiles.d` i dzienniki instalatora;
- konto `SERVICES_ACCOUNT`, jeśli założył je instalator;
- wrappery w `/usr/local/bin`, `agents-shell` z wpisem w `/etc/shells`,
  adapter `agents-shell-mcp` i `agents-services`.

Konto `USER_SYSTEM`, użytkownik gatewaya, obcy agenci OpenClaw, dane Dockera i kopie
zapasowe w `/var/backups` zostają. Z `--install` skrypt od razu instaluje system z bieżącego checkoutu, a
potem agentów z `agents/NAME`, jako użytkownik wywołujący przez `asystem`.

## Dostęp grupowy

Instalator przygotowuje `APP_DATA_DIR` i `APP_RUNTIME_DIR`; aplikacja nie
przygotowuje katalogu danych podczas listowania. Katalogi współdzielone mają
tryb `2770` (dziedziczenie grupy), pliki `0660`, a pliki wykonywalne `0770`.

W trybie system kod (`APP_DIR`) i ustawienia (`APP_CONFIG_DIR`) należą do roota, a
grupa może je tylko czytać: katalogi `2750`, pliki `0640`, wykonywalne `0750`. Usługi
działające jako root uruchamiają ten kod i słuchają tych ustawień, więc kto mógłby je
zmienić, byłby rootem. Zmienia się je przez `sudo asystem-reconfigure` i
`sudo asystem-reinstall`; obie operacje przywracają też właściciela i prawa. W trybie
dev kod i ustawienia pozostają zapisywalne dla właściciela i grupy.

Grupa dostępu ma nazwę rozwiązanego `USER_SYSTEM`, również gdy pierwotna grupa
konta `USER_GROUP` ma inną nazwę. Konto aplikacji należy do grupy dostępu.

Na końcu instalacji użytkownik z `--invoker`, następnie `SUDO_USER`, a w trybie
system bez sudo użytkownik wywołujący, zostaje dodany do tej grupy bez usuwania
pozostałych członkostw. Nowe członkostwo zacznie działać po ponownym logowaniu.
W trybie dev bez klonowania uprawnienia obejmują bieżący checkout. Zmiany jego
metadanych, istniejących katalogów stanu i członkostwa można cofnąć rollbackiem.

## Usługi systemd

W trybie `system` instalator renderuje pięć jednostek z `resources/*.template.service`:

| Jednostka | Konto | Rola |
| --- | --- | --- |
| `agents-system` | `USER_SYSTEM` | wspólny runtime |
| `agents-system-manager` | root | zarządca agentów |
| `agents-system-docker` | root | stack Dockera |
| `agents-system-shell` | root | powłoka agentów |
| `agents-system-services` | `SERVICES_ACCOUNT` | podpisuje polecenia do usług Node.js |

Są weryfikowane, publikowane i uruchamiane po zapisaniu `src/.env`. Operacja kończy się
sukcesem dopiero, gdy każda odpowiada na swoim gnieździe; inaczej błąd podaje nazwę usługi
i jej ostatnie wpisy, a zmiany są cofane. W trybie `dev` jednostki nie są instalowane.

### Katalogi gniazd i rozruch

`/run` jest puste po każdym rozruchu, a jednostka bez katalogu z `ReadWritePaths` nie startuje
(`226/NAMESPACE`). Dlatego instalator zapisuje regułę `/etc/tmpfiles.d/agents-system.conf`.
Według niej `systemd-tmpfiles` zakłada `/run/agents-system`, `-shell` i `-services`, przy
instalacji i przy każdym rozruchu, przed usługami. W `/run` nie ma znacznika instalacji:
o przynależności katalogu mówi jego właściciel.

Gdy ktoś skasuje te katalogi w działającym systemie:

```bash
sudo systemd-tmpfiles --create /etc/tmpfiles.d/agents-system.conf
```

```bash
sudo systemctl restart 'agents-system*'
```
