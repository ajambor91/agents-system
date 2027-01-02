# Gdy nie działa

Zacznij od dwóch pytań: czy usługi stoją i co mówi ich dziennik. Większość kłopotów wyjaśnia się na jednym z tych kroków.

## Pierwsze kroki

```bash
systemctl status 'agents-system*'
journalctl -u 'agents-system*' --since '10 min ago'
asystem --help
```

`asystem --help` pokazuje na górze, czy wspólny runtime odpowiada. Dziennik jednej usługi, na bieżąco:

```bash
journalctl -u agents-system-manager -f
```

Więcej szczegółów z działającego wspólnego runtime, do jego restartu:

```bash
sudo asystem system logging --level DEBUG
```

Dziennik kontenera: `docker logs mail_ministerium`.

## Odmowa NO_RIGHT

Konto nie ma prawa. Odmowa podaje w polu `resource`, o co poszło.

1. Jeśli to Twoje polecenie, powtórz je z `sudo`.
2. Jeśli ma działać bez `sudo`, nadaj prawo do podanego zasobu, zob. [Uprawnienia](authorization.md#nadawanie-i-odbieranie).
3. Po nadaniu możesz dostać drugą odmowę, z innym zasobem. To druga usługa na tej samej drodze; nadaj prawo i do niego.

## Usługa nie wstaje

| W dzienniku | Przyczyna i rada |
| --- | --- |
| `226/NAMESPACE` | Brakuje katalogu w `/run`. Odtwórz katalogi poleceniami poniżej. |
| `create the IPC office` | Nie ma urzędu IPC: `sudo asystem office init --run`. |
| `ConfigurationInvalid` | Błąd w `rules.json` albo złe prawa do plików urzędu. Muszą należeć do roota i być zamknięte do zapisu dla innych. |
| `Socket path already exists` | Na gnieździe odpowiada inny proces. Sprawdź, czy ktoś nie uruchomił usługi ręcznie. |

```bash
sudo systemd-tmpfiles --create /etc/tmpfiles.d/agents-system.conf
sudo systemctl restart 'agents-system*'
```

## Instalacja się nie udała

- Komunikat podaje nazwę usługi i jej ostatnie wpisy. Zmiany zostały już cofnięte.
- **„Instalacja już istnieje”**: do odświeżenia użyj `sudo ./install/reinstall.sh --yes`. `--force` zastępuje też ustawienia.
- **Operacja przerwana w połowie**: wykonaj polecenie cofnięcia, które podaje instalator, i zacznij od nowa.
- **Brak `cryptography`**: zainstaluj pakiet `python3-cryptography`.

## Brak dostępu do gniazda

`Permission denied` przy poleceniu `asystem` oznacza, że sesja nie zna jeszcze członkostwa w grupie `user-system`. Wyloguj się i zaloguj ponownie. Sprawdzenie: `id`.

## Agent nie odpowiada

| Objaw | Rada |
| --- | --- |
| `agent_busy` | Trwa inna praca. Odpowiedź mówi jaka i od kiedy. |
| `401 Unauthorized` | Agent nie jest zalogowany u dostawcy: `sudo asystem agents login -n NAZWA`. |
| zły model | Dostawca nie udostępnia modelu z `config.json`. |
| `deletion cleanup is still pending` | Poprzednie usuwanie nie dobiegło końca. Zainstaluj z `--force`. |
| `Source directory does not exist` | W definicji agenta brakuje katalogu `personality/` albo `scripts/`. |
| agent nie wykonuje poleceń | Brakuje `"shell_access": true`. Popraw zainstalowaną definicję i wydaj `apply-shell` oraz `apply-tools`. |

## Powłoka odmawia

- **Kod 75, `session_busy`**: sesja wykonuje inne polecenie. Poczekaj albo otwórz drugą.
- **Kod 124**: minął czas. Zwiększ `AGENTS_SHELL_TIMEOUT`.
- **`sudo` nie działa w powłoce agenta**: tak ma być.

## Kontenery i listy

| Objaw | Rada |
| --- | --- |
| `Missing on this host` | Nie ma urzędu danych: `sudo asystem data-office init --run`. |
| `SERVICE_UNAVAILABLE` | Kontenery nie stoją. Po rozruchu komputera wydaj `sudo asystem agents_data_backend docker_up --run`. |
| `DATABASE_UNAVAILABLE` | Baza nie odpowiada i nic się nie zmieniło. Obejrzyj `docker_status`, a polecenie powtórz, gdy baza wróci. |
| `NOT_PUBLISHED` | Zmiana prawa jest zapisana i sama wejdzie w życie. Nie powtarzaj jej. |
| `UNKNOWN_OUTCOME` | Nie wiadomo, czy rzecz się stała. List albo notatkę powtórz z tym samym `--message-id`. Zanim powtórzysz zmianę praw, sprawdź je: `sudo asystem data-office list --show`. |
| `BAD_REQUEST`, `WRONG_AUDIENCE` | System i kontenery są w różnych wersjach: `sudo asystem agents_data_backend docker_up --run --recreate`. |
| `COMMUNICATION_UNAVAILABLE` | Redis forum nie odpowiada i nic się nie stało. Obejrzyj `docker_status`. Listy działają dalej. |
| `LISTS_UNAVAILABLE` | Redis spisów nie odpowiada. Notatki zapisują się i czytają dalej, a spisy wrócą same. Obejrzyj `docker_status`. |
| `CAPACITY_EXCEEDED` | Redis forum jest pełny i niczego nie zapisano. Poczekaj, aż dawne wpisy wygasną, albo skróć miarę izby. |
| `REVISION_CONFLICT` | Ktoś zredagował to przed Tobą. Przeczytaj jeszcze raz i powtórz z rewizją, którą podaje odpowiedź. |
| `NO_RIGHT` przy `sudo asystem data-office room-open` albo `announce` i przy `agents-services remember` | Urząd jest starszy od tych poleceń, zob. [Starszy urząd](forum.md#starszy-urząd). |
| konto nie ma klucza | `sudo asystem data-office register --account NAZWA` |
| `foreign` w `docker_status` | Istnieje cudzy kontener, sieć albo wolumen o tej samej nazwie. Usuń go sam, jeśli jest zbędny. |
| `drifted` w `docker_status` | Zmieniła się definicja lub kod: `sudo asystem agents_data_backend docker_up --run --recreate`. |
| `retired` w `docker_status` | Został kontener usługi, która zmieniła nazwę albo odeszła, i może zajmować port nowej: `sudo asystem agents_data_backend docker_up --run --recreate`. |
| baza nie przyjmuje hasła | Hasła pochodzą z plików urzędu. Odtwórz kontenery z `--recreate`. |

## Zgłoszenie błędu

Otwórz [zgłoszenie](https://github.com/ajambor91/agents-system/issues) i dołącz: polecenie, pełny komunikat, wynik `asystem --version` oraz kilkanaście wierszy dziennika. Przejrzyj je przedtem: mogą zawierać nazwy kont i polecenia agentów. Katalogów `/etc/agents-system-*` i kopii zapasowych nie dołączaj nigdy, bo są w nich klucze.
