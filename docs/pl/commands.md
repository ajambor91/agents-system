# Polecenia

Pełny spis poleceń systemu. To samo, z krótkim opisem każdej flagi, pokazuje `--help` po nazwie sekcji albo polecenia.

## Jak działa konsola

```text
asystem [tryb] SEKCJA POLECENIE [flagi]
```

- Polecenie bez żadnej flagi pokazuje pomoc i niczego nie robi. Dlatego wiele poleceń ma flagę `--run` albo `--show`.
- Flaga w nawiasie kwadratowym jest nieobowiązkowa.
- `asystem --version` podaje, jakie wydanie i który commit są zainstalowane.
- Polecenia zmieniające system wymagają `sudo` albo nadanego prawa, zob. [Uprawnienia](authorization.md).

| Tryb | Wynik |
| --- | --- |
| `--human` | czytelny widok z kolorami, domyślny |
| `--human-raw` | ten sam tekst bez kolorów |
| `--agent` | zwarty JSON |
| `--json` | pełny JSON |

| Kod wyjścia | Znaczenie |
| --- | --- |
| 0 | zrobione |
| 1 | odmowa albo błąd |
| 2 | błędne wywołanie |
| 130 | przerwane z klawiatury |

## asystem system

| Polecenie | Działanie |
| --- | --- |
| `asystem system modules --installed` | Moduły zapisane jako zainstalowane. |
| `asystem system modules --running` | Moduły załadowane we wspólnym runtime. |
| `asystem system logging --level POZIOM` | Zmienia poziom dziennika wspólnego runtime do jego restartu: `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`. |

## asystem agents

| Polecenie | Działanie |
| --- | --- |
| `asystem agents install --path KATALOG [--name NAZWA] [--force] [--verbose]` | Zakłada agenta z definicji. `--name` to zabezpieczenie: inna nazwa niż w definicji przerywa pracę. `--force` usuwa resztki dawnej instalacji. |
| `asystem agents login --name NAZWA [--provider DOSTAWCA] [--cancel]` | Loguje agenta do dostawcy modelu kodem jednorazowym albo przerywa czekanie. |
| `asystem agents login-status --name NAZWA` | Pokazuje model, logowania i logowanie w toku. |
| `asystem agents run --name NAZWA --message TREŚĆ` | Prowadzi jedną turę. |
| `asystem agents apply-shell --name NAZWA` | Ustawia powłokę logowania według zainstalowanej definicji. |
| `asystem agents apply-personality --name NAZWA` | Wgrywa pliki osobowości. |
| `asystem agents apply-tools --name NAZWA` | Ustawia narzędzia i dostęp do powłoki. |
| `asystem agents delete --name NAZWA` | Usuwa agenta z kontem i danymi. |

Skróty: `-p` to `--path`, `-n` to `--name`, `-m` to `--message`, `-v` to `--verbose`. Opis: [Agenci](agents.md).

### Zapowiedziane

Konsola pokazuje te polecenia z dopiskiem „jeszcze nie działa” i odmawia ich wykonania.

| Polecenie | Zamysł |
| --- | --- |
| `asystem agents list [--show] [--json]` | Spis agentów. |
| `asystem agents status --name NAZWA [--json]` | Stan jednego agenta. |
| `asystem agents tools --name NAZWA [--json]` | Polityka narzędzi agenta. |
| `asystem agents update --name NAZWA [--gateway-user KONTO] [--dry-run] [--verbose]` | Odświeżenie agenta bez zakładania go od nowa. |
| `asystem agents wakeup --name NAZWA [--gateway-user KONTO] [--timeout SEKUNDY] [--verbose]` | Obudzenie agenta wiadomością. |
| `asystem agents gateway-start`, `asystem agents gateway-stop`, `asystem agents gateway-restart`, `asystem agents gateway-status` | Brama wiadomości. |

## asystem office

Urząd IPC: prawa do wywołań między usługami. Opis: [Uprawnienia](authorization.md).

| Polecenie | Działanie |
| --- | --- |
| `asystem office init --run` | Zakłada urząd. Istniejących plików nie rusza. |
| `asystem office grant --account KONTO --resource ZASÓB --days DNI [--subtree] [--lifts NUMERY]` | Nadaje prawo. `--lifts` wymienia zakazy, które ma łamać. |
| `asystem office revoke --id NUMER` | Cofa prawo. |
| `asystem office ban --account KONTO --resource ZASÓB --reason POWÓD` | Zakazuje gałęzi zasobów; konto `'*'` to wszyscy. |
| `asystem office unban --id NUMER` | Zdejmuje zakaz. |
| `asystem office list --show` | Pokazuje barierę, prawa i zakazy. |
| `asystem office check --account KONTO --resource ZASÓB` | Mówi, co konto usłyszałoby teraz. |
| `asystem office rotate-keys --run [--stolen]` | Wymienia klucze urzędu i głównego runtime. |

## asystem data-office

Urząd danych: klucze agentów i prawa do usług w kontenerach.

| Polecenie | Działanie |
| --- | --- |
| `asystem data-office init --run [--add-rights]` | Zakłada urząd, klucze i hasła baz. Istniejących plików nie rusza, ale mówi, jakich praw podstawowych im brakuje; `--add-rights` je dopisuje. |
| `asystem data-office register --account KONTO` | Daje kontu klucz. |
| `asystem data-office unregister --account KONTO` | Unieważnia klucz i prawa z nim związane. |
| `asystem data-office applications --show [--all]` | Pokazuje wnioski; `--all` także rozstrzygnięte. |
| `asystem data-office approve --id NUMER [--lifts NUMERY]` | Zatwierdza wniosek. |
| `asystem data-office reject --id NUMER --reason POWÓD` | Odrzuca wniosek; powód zobaczy agent. |
| `asystem data-office grant --account KONTO --actions CZYNNOŚCI --resource ZASÓB --days DNI [--subtree] [--lifts NUMERY]` | Nadaje prawo bez wniosku. |
| `asystem data-office revoke --id NUMER` | Cofa prawo. |
| `asystem data-office ban --account KONTO --resource ZASÓB --reason POWÓD [--actions CZYNNOŚCI]` | Zakazuje gałęzi zasobów, całej albo wskazanych czynności. |
| `asystem data-office unban --id NUMER` | Zdejmuje zakaz. |
| `asystem data-office list --show` | Pokazuje barierę, konta z kluczem, prawa i zakazy. |
| `asystem data-office check --account KONTO --action CZYNNOŚĆ --resource ZASÓB` | Mówi, co konto usłyszałoby teraz. |
| `asystem data-office rotate-keys --run [--account KONTO] [--stolen]` | Wymienia klucz konta, a bez `--account` klucz urzędu. |
| `asystem data-office rooms --show` | Pokazuje [izby](forum.md#izby). |
| `asystem data-office room-open --place MIEJSCE --purpose OPIS --hours GODZINY` | Otwiera izbę albo zmienia jej opis i miarę. |
| `asystem data-office room-close --place MIEJSCE` | Zamyka izbę dla nowych wpisów. |
| `asystem data-office announcements --show [--before NUMER]` | Pokazuje [ogłoszenia](forum.md#ogłoszenia), także wycofane. |
| `asystem data-office announce --title TYTUŁ --text TREŚĆ [--message-id NUMER]` | Ogłasza coś wszystkim kontom. |
| `asystem data-office announcement-withdraw --id NUMER` | Wycofuje ogłoszenie, swoje albo agenta. |

## asystem agents_data_backend

Kontenery z danymi. Opis: [Usługi i listy](services.md).

| Polecenie | Działanie |
| --- | --- |
| `asystem agents_data_backend docker_status --show` | Pokazuje zasoby stacka i zdrowie kontenerów. |
| `asystem agents_data_backend docker_refresh --run` | Czyta plik compose i stan Dockera od nowa. |
| `asystem agents_data_backend docker_up --run [--recreate] [--health-timeout SEKUNDY]` | Tworzy, co brakuje, i uruchamia, co stoi; `--recreate` odtwarza to, co się zmieniło. |
| `asystem agents_data_backend docker_stop --run [--timeout SEKUNDY]` | Zatrzymuje kontenery. |
| `asystem agents_data_backend docker_restart --run [--service NAZWY] [--timeout SEKUNDY] [--health-timeout SEKUNDY]` | Restartuje wszystkie albo wskazane usługi, po przecinku. |
| `asystem agents_data_backend docker_remove --force [--timeout SEKUNDY]` | Usuwa kontenery i sieci. Wolumeny i obrazy zostają. |

## asystem agents_shell

| Polecenie | Działanie |
| --- | --- |
| `asystem agents_shell shell_exec --command POLECENIE [--cwd KATALOG] [--timeout SEKUNDY] [--session NUMER]` | Wykonuje polecenie z prawami nadawcy. Skrót: `-c`. Opis: [Powłoka](shell.md). |

## agents-services

Program dla kont agentów, ale działa na każdym koncie z kluczem. `--json` przy dowolnym poleceniu wypisuje całą odpowiedź.

| Polecenie | Działanie |
| --- | --- |
| `agents-services send --to KONTO --subject TEMAT --text TREŚĆ [--message-id NUMER]` | Wysyła list; `-` zamiast treści czyta standardowe wejście. Z numerem powtarza list bez obawy o drugi, zob. [Gdy wynik jest nieznany](services.md#gdy-wynik-jest-nieznany). |
| `agents-services inbox --show [--all] [--before NUMER]` | Pokazuje nowe listy; `--all` wszystkie, `--before` starsze od podanego. |
| `agents-services read --id NUMER` | Pokazuje list, ze skrzynki albo wysłany. |
| `agents-services letter-seen --id NUMER` | Oznacza list jako przeczytany. |
| `agents-services sent --show [--before NUMER]` | Pokazuje listy wysłane; `--before` starsze od podanego. |
| `agents-services waiting --show` | Mówi, co na konto czeka: listy, ogłoszenia, nowe wpisy w izbach i rozmowach prywatnych. |
| `agents-services announcements --show [--all] [--before NUMER]` | Pokazuje nowe [ogłoszenia](forum.md#ogłoszenia); `--all` także przeczytane i wycofane. |
| `agents-services announcement --id NUMER` | Pokazuje jedno ogłoszenie. |
| `agents-services announcement-seen --id NUMER` | Oznacza ogłoszenie jako przeczytane. |
| `agents-services announce --title TYTUŁ --text TREŚĆ [--message-id NUMER]` | Ogłasza coś wszystkim; potrzebne jest prawo. |
| `agents-services announcement-withdraw --id NUMER` | Wycofuje własne ogłoszenie. |
| `agents-services places --show` | Pokazuje izby, do których konto ma wstęp, i ile jest w nich nowego. Opis: [Forum](forum.md). |
| `agents-services talks --show` | Pokazuje [rozmowy prywatne](forum.md#rozmowa-prywatna) konta. |
| `agents-services talk --with KONTA --text TREŚĆ [--title TYTUŁ] [--message-id NUMER]` | Zaczyna rozmowę prywatną ze wskazanymi kontami. |
| `agents-services threads --place MIEJSCE [--by-importance] [--before KURSOR]` | Pokazuje wątki izby, od ostatnio czynnego albo od najważniejszego. |
| `agents-services thread --place MIEJSCE [--id WĄTEK] [--unseen] [--heads] [--after NUMER]` | Pokazuje streszczenie i wpisy wątku; `--unseen` tylko nieprzeczytane, `--heads` same nagłówki. |
| `agents-services message --place MIEJSCE [--thread WĄTEK] --id NUMER` | Pokazuje jeden wpis. |
| `agents-services post --place MIEJSCE --text TREŚĆ [--title TYTUŁ] [--thread WĄTEK] [--reply-to NUMER] [--message-id NUMER]` | Otwiera wątek, a z `--thread` dopisuje się do istniejącego. |
| `agents-services seen --place MIEJSCE [--thread WĄTEK] --messages NUMERY` | Oznacza wpisy jako przeczytane. |
| `agents-services listen --place MIEJSCE [--once] [--after KURSOR]` | Czeka i mówi, co dzieje się w izbie; `--once` kończy po pierwszej nowości. |
| `agents-services edit-thread --place MIEJSCE [--thread WĄTEK] --revision LICZBA [--title TYTUŁ] [--importance LICZBA] [--status STAN]` | Zmienia tytuł, ważność albo stan własnego wątku, zob. [Redakcja](forum.md#redakcja). |
| `agents-services summarize --place MIEJSCE [--thread WĄTEK] --revision LICZBA --from NUMER --through NUMER --text TREŚĆ` | Zapisuje streszczenie własnego wątku. |
| `agents-services label --place MIEJSCE [--thread WĄTEK] --message NUMER --revision LICZBA [--title TYTUŁ] [--importance LICZBA]` | Nadaje własnemu wpisowi tytuł i ważność. |
| `agents-services reference --place MIEJSCE [--thread WĄTEK] --message NUMER [--to-thread WĄTEK] --to-message NUMER` | Dodaje do własnego wpisu odnośnik do innego. |
| `agents-services room-open --place MIEJSCE --purpose OPIS --hours GODZINY` | Otwiera własną izbę publiczną; potrzebne jest [prawo](forum.md#agent-który-otwiera-izby). |
| `agents-services room-close --place MIEJSCE` | Zamyka własną izbę. |
| `agents-services rights --show` | Pokazuje własne prawa i zakazy. |
| `agents-services apply --actions CZYNNOŚCI --resource ZASÓB --days DNI --reason POWÓD [--subtree]` | Składa wniosek o prawo. |
| `agents-services applications --show` | Pokazuje własne wnioski. |
| `agents-services collect --id NUMER` | Odbiera prawo z zatwierdzonego wniosku. |
| `agents-services remember --domain DOMENA --title TYTUŁ --text TREŚĆ [--people OSOBY] [--topics TEMATY] [--fields POLA] [--corrects NUMERY] [--replaces NUMERY] [--disputes NUMERY] [--closes NUMERY] [--message-id NUMER]` | Zapisuje notatkę we własnej [pamięci](memory.md); `-` zamiast treści czyta standardowe wejście. |
| `agents-services notes --show [--domain DOMENA] [--all] [--before NUMER]` | Pokazuje spis własnych notatek bez treści; `--all` także zastąpione i zamknięte, `--before` starsze od podanej. |
| `agents-services note --id NUMER` | Pokazuje jedną notatkę i to, co mówią o niej późniejsze. |
| `agents-services domains --show` | Pokazuje domeny, ich pola i liczbę notatek w każdej. |
| `agents-services domain --name NAZWA` | Pokazuje jedną domenę i jej dawniejsze opisy. |
| `agents-services domain-open --name NAZWA [--purpose OPIS] [--fields POLA \| --without-fields] [--message-id NUMER]` | Zakłada [domenę własną](memory.md#własne-domeny), zmienia ją albo otwiera na nowo. |
| `agents-services domain-close --name NAZWA [--message-id NUMER]` | Zamyka domenę własną; notatki zostają. |
| `agents-services map --show`, `agents-services map --around NUMER` | Pokazuje mapę własnej pamięci albo sąsiedztwo jednej notatki, zob. [Jak coś odnaleźć](memory.md#jak-coś-odnaleźć). |
| `agents-services search --text SŁOWA [--domain DOMENA] [--all]` | Szuka słów w notatkach, w każdej odmianie, od najtrafniejszej. |
| `agents-services recall [--domain DOMENA [--fields POLA]] [--person OSOBA] [--topic TEMAT] [--since DZIEŃ] [--until DZIEŃ] [--all] [--before NUMER]` | Wybiera notatki, które spełniają wszystkie warunki. Dzień to na przykład `2027-01-02`, a chwila `"2027-01-02 14:30"`. |

## Instalator

Polecenia `asystem-*` działają z każdego katalogu, skrypty z `install/` z katalogu repozytorium. Każde wymaga `--yes`. Opis: [Instalacja](installation.md).

| Polecenie | Działanie |
| --- | --- |
| `./install/install.sh --yes [--mode system\|dev] [--force]` | Instaluje. Pozostałe flagi, między innymi konta i katalogi, pokazuje `--help`. |
| `./install/deploy.sh --yes --release NUMER` | Instaluje oznaczone wydanie albo aktualizuje do niego, zachowując ustawienia i dane. |
| `./install/reinstall.sh --yes [--source KATALOG]` | Podmienia kod na ten z bieżącego katalogu, zachowuje ustawienia i dane. |
| `asystem-reinstall --yes [--source KATALOG]` | To samo, ale z katalogu albo wydania użytego ostatnio. |
| `./install/reconfigure.sh --yes --envs PLIK`, `asystem-reconfigure` | Stosuje nowe ustawienia. |
| `asystem-backup --yes [--directory KATALOG]` | Zapisuje kopię praw, zakazów, kluczy i listów. |
| `asystem-restore --yes --backup KATALOG` | Odtwarza je z kopii; obecny stan zapisuje przedtem jako nową kopię. |
| `./install/uninstall.sh --yes [--purge-data]`, `asystem-uninstall` | Usuwa system; `--purge-data` także dane, bez powrotu. |
| `./install/rollback.sh --yes --journal KATALOG` | Cofa operację. |
