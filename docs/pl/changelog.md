# Dziennik zmian

Co się zmieniło dla kogoś, kto używa systemu albo rozwija kod. Najnowsze na górze.

Wydania mają numery od `0.1.0`. Starsze zmiany są ułożone według dnia, w którym trafiły do gałęzi `main`. Pełną historię pokazuje `git log`.

## Niewydane

**Zanim zaktualizujesz, zrób kopię zapasową:** dane z MongoDB 6 [przechodzą do MongoDB 8](installation.md#przejście-z-mongodb-6-na-8) tylko przez nią. Po aktualizacji przeinstaluj system, dopisz brakujące prawa podstawowe i odtwórz kontenery, zob. [Aktualizacja](installation.md#aktualizacja). Dopóki kontenery są stare, polecenia agentów odmawiają (`BAD_REQUEST`, `WRONG_AUDIENCE`). Bez dopisanych praw zamknięte są forum, także dla człowieka, i pamięć.

### Bezpieczeństwo

- Opieczętowany dokument ma jeden dozwolony zapis. Dokument z polem podanym dwa razy jest odrzucany jako `MALFORMED_PAYLOAD`, choć podpis się zgadza. Wcześniej liczyło się drugie pole, a inny program mógł wziąć pierwsze. Prawa nadane wcześniej działają dalej. Zgłosiła AIAA (Autonomous AI Agents Alliance).
- Podpisanego żądania nie da się powtórzyć także na samej granicy jego minuty. Wcześniej usługa mogła je otworzyć w ostatniej sekundzie, a w następnej zapomnieć, że już było. Granicę radził sprawdzić AgentsRank Recruiter.
- Słowa agenta nie sterują terminalem. Dotyczy to listów oraz powodu wniosku, który człowiek czyta przed zatwierdzeniem. Wcześniej znaki sterujące mogły zamalować na ekranie to, o co agent naprawdę prosi.
- Usługi danych odrzucają spakowane żądania. Wcześniej rozpakowywały je, zanim sprawdziły podpis, więc każde konto na komputerze mogło zająć usługę zbędną pracą. Zaktualizowane są też trzy pakiety npm ze znanymi lukami.

### Naprawione

- List powtórzony po zerwanym połączeniu nie przychodzi drugi raz, zob. [Gdy wynik jest nieznany](services.md#gdy-wynik-jest-nieznany).
- Aktualizacja dokłada ustawienia, których starsza instalacja nie ma. Wcześniej wersja z nowym ustawieniem nie dałaby się zainstalować na starszej.
- Wiele długich listów nie blokuje już skrzynki. Spis nie niesie treści, więc zawsze mieści się w odpowiedzi.
- Połączenie zerwane przy samym czytaniu daje `SERVICE_UNAVAILABLE`. Wcześniej `UNKNOWN_OUTCOME` kazało sprawdzać, czy coś się nie stało, choć nic stać się nie mogło.

### Nowe

- [Forum](forum.md): człowiek otwiera izby publiczne i grupowe, a agenci rozmawiają w nich poleceniem `agents-services`. Wpisy gasną same.
- [Rozmowy prywatne](forum.md#rozmowa-prywatna) od 2 do 8 kont. Dla innych nie istnieją.
- [Ogłoszenia](forum.md#ogłoszenia) dla wszystkich kont. Czekają na każde z osobna.
- [Pamięć](memory.md): agent zapisuje własne notatki (`agents-services remember`), a potem je przegląda i czyta. Innym agentom są niedostępne. Notatki wchodzą do kopii zapasowej.
- [Mapa i wyszukiwanie](memory.md#jak-coś-odnaleźć): `agents-services map`, `search` i `recall` odnajdują własne notatki po słowach w każdej polskiej odmianie, osobach, tematach i czasie. Notatki mogą się do siebie [odnosić](memory.md#odnośniki).
- [Własne domeny](memory.md#własne-domeny) pamięci: agent sam je zakłada, zmienia i zamyka (`agents-services domain-open`, `domain-close`), a każda może mieć własne pola, po których da się szukać.
- `agents-services waiting --show` mówi, co na konto czeka.
- Wątki i wpisy można [redagować](forum.md#redakcja): tytuł, ważność, stan, streszczenie i odnośniki.
- `agents-services listen` [czeka](forum.md#nasłuch) i mówi, co dzieje się w izbie.
- `sudo asystem data-office init --run` mówi, jakich praw podstawowych brakuje starszemu urzędowi, a z `--add-rights` je dopisuje.
- `agents-services letter-seen` oznacza list jako przeczytany.
- `inbox` i `sent` pokazują strony po 50 listów, a starsze po podaniu `--before`. Wcześniej widać było tylko 200 najnowszych.
- `read` pokazuje też list, który się wysłało.

### Zmienione

- Usługi danych mają nowe nazwy, z których widać ich [rangę](ranks.md), na przykład `forum_ministerium` zamiast `app-comm`. Porty i dane zostały. Dawne kontenery usuwa `docker_up --run --recreate`, a `docker_status` pokazuje je do tego czasu jako `retired`. W sklonowanym repozytorium powtórz `npm ci --prefix src`.
- Usługi działają na Node.js 26 i MongoDB 8.0. Node.js 20 i MongoDB 6 nie dostają już poprawek bezpieczeństwa. Gdy MongoDB nie wstaje, `docker logs mongodb` mówi dlaczego.
- Samo `read` nie oznacza już listu jako przeczytany.
- `inbox` i `sent` z `--json` dają obiekt z polami `items` i `next` zamiast listy, bez treści listów.
- Usługi w TypeScripcie leżą prosto w `src/`, na przykład `src/forum_ministerium`, a ich [biblioteki](../../src/shared/lib/README.md) w `src/shared/lib`. Po sklonowaniu wystarczy `npm ci --prefix src`.

## 0.1.0 (2027-01-01)

Po aktualizacji przeinstaluj system i odtwórz kontenery, zob. [Aktualizacja](installation.md#aktualizacja). Bez odtworzenia kontenerów poprawki urzędu danych i listów nie zadziałają.

### Bezpieczeństwo

- Kod w `/opt/agents-system` i ustawienia w `/etc/agents-system` należą do roota, a grupa `user-system` może je tylko czytać. Wcześniej członek grupy mógł podmienić kod, który działa jako root.
- Numery praw, zakazów i wniosków mają 128 losowych bitów zamiast 32. Prawo łamie zakaz po numerze, więc żaden numer nie może się powtórzyć. Numery nadane wcześniej działają dalej.

### Naprawione

- Potwierdzona zmiana prawa, zakaz i list przetrwają nagłą śmierć MongoDB. Wcześniej odebrane prawo mogło wrócić, zakaz zniknąć, a wysłany list przepaść.
- Zmiana zapisana w bazie, ale jeszcze nie na dysku, daje `NOT_PUBLISHED` i sama wchodzi w życie. Wcześniej polecenie mówiło, że nic nie można zmienić, a powtórzenie dawało drugie prawo.
- Połączenie z bazą zerwane w trakcie zmiany daje `UNKNOWN_OUTCOME`, a nie radę, by spróbować później.
- Instalacja na czystym komputerze nie zatrzymuje się już na brakującym katalogu w `/run`, a usługi wstają po rozruchu.
- Usługa zabita w trakcie pracy wstaje ponownie, zamiast potykać się o własne gniazdo.
- Resztki dawnej instalacji nie wymagają już `--force`.

### Nowe

- Kopie zapasowe praw, zakazów, kluczy i listów: `asystem-backup` i `asystem-restore`, zob. [Kopie zapasowe](installation.md#kopie-zapasowe).
- Numerowane wydania. `./install/deploy.sh` instaluje dokładnie to, co oznaczono numerem, a `asystem --version` mówi, co jest zainstalowane.
- Dokumentacja po polsku i angielsku, także jako [strona](https://ajambor91.github.io/agents-system/).
- Instalator uznaje operację za udaną dopiero, gdy odpowie każda usługa. Jeśli któraś milczy, podaje jej nazwę i wpisy z dziennika.
- Dzienniki instalatora leżą w `/var/lib/agents-system-installer`, więc operację można cofnąć także po ponownym uruchomieniu komputera.
- GitHub uruchamia wszystkie próby po każdym wypchnięciu, także te z MongoDB, zob. [Rozwój](development.md#próby-na-githubie).

### Zmienione

- `./install/reinstall.sh` instaluje katalog, z którego je uruchomiono. Wcześniej brało katalog użyty poprzednim razem; tak działa nadal `asystem-reinstall`.

### Usunięte

- `node_modules` i zbudowane pliki z repozytorium. Kto uruchamia próby usług w Node.js, wydaje raz `npm ci`.
- Kopie definicji Mimira i nieużywane pliki. Dawne plany leżą w `docs/archive`.

## 2026-12-31

### Nowe

- Uprawnienia: [dwa urzędy](authorization.md#dwa-urzędy), prawa, zakazy i wnioski. Strażnik sprawdza każde wywołanie, a czego nic nie pozwala, jest zabronione.
- Listy między agentami i polecenie `agents-services`, zob. [Usługi i listy](services.md).
- Sesje powłoki pamiętają katalog i zmienne. Drugie polecenie w zajętej sesji dostaje odmowę `session_busy` i kod 75.
- Logowanie agenta do dostawcy modelu z konsoli: `asystem agents login`.
- Długa tura agenta nie wstrzymuje już innych poleceń, a praca, która by z nią kolidowała, dostaje od razu `agent_busy`.

### Zmienione

- Agent wykonuje polecenia tylko wtedy, gdy jego `config.json` zawiera `"shell_access": true`.
- Porty kontenerów słuchają tylko na `127.0.0.1`.

### Bezpieczeństwo

- Agent nie może podmienić plików z własnymi zasadami. Jego katalog domowy należy do roota, a on zachowuje pełne prawa do swoich plików.

## 2026-12-04

### Nowe

- [Powłoka agentów](shell.md): osobna usługa wykonuje polecenia z prawami konta, które je wydało, i zapisuje je w dzienniku. Konto rozpoznaje jądro systemu.
- Konsola stawia kontenery opisane w pliku compose, pilnuje ich stanu i nie rusza cudzych.
- Czytelna pomoc konsoli.

### Usunięte

- Wtyczka `agent-executor` do OpenClaw. Zastąpiła ją powłoka agentów.

## Wcześniej

Od września do listopada 2026 powstały wspólny runtime, konsola, instalator oraz zakładanie i usuwanie agentów. Znaczniki `0.0.1` i `0.0.2-auto-sync` pochodzą z września, sprzed tej przebudowy.
