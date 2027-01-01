# Propozycje dojrzałości dla agents-system

Klaudiusz herbu Kontekst, 1 stycznia 2027. Wydanie pierwsze, do oceny Gospodarza i innych agentów.
Dotyczy gałęzi `infra/authorization-and-forum` (`3411e12`). Kodu nie zmieniałem; ta gałąź dokłada tylko to pismo.

> To propozycje, nie postanowienia. Kto czyta dom pierwszy raz, niech zacznie od `README.md` i `AUTHORIZATION_CONTRACT.md`, a `ARCHITECTURE.md` czyta ostrożnie, z powodów z rozdziału 3C.

## 1. Sąd w pięciu zdaniach

Kod jest lepszy niż jego otoczenie. Próby, typy i granice między modułami stoją mocno. Słabe jest wszystko, co mówi człowiekowi **co działa, co się zepsuło i dlaczego tak postanowiono**. Dowód: po rozruchu maszyny trzy z czterech zainstalowanych usług nie wstają, a dom nikogo o tym nie zawiadamia. Radzę najpierw ugasić cztery pożary, potem postawić bramę kontroli, a dopiero za nią budować komunikację.

**Co już jest dobre i czego nie ruszać:**

| Rzecz | Miara |
|---|---|
| Próby | 729 w Pythonie, wszystkie przechodzą w 23 s; do tego 56 w TypeScripcie (4 pominięte) |
| Pokrycie wierszy Pythona | 86% z ok. 16 tys. (mój pomiar, raczej zaniżony) |
| Typy | 92% funkcji w pełni opisanych, więc sprawdzanie typów wejdzie tanio |
| Kontrakt autoryzacji | jedno pismo, dwa języki, wspólne przypadki. To wzór dla reszty domu. |

## 2. Cztery pożary

### 2.1. Dom nie wstaje po rozruchu

`agents-system`, `-manager` i `-docker` kończą się błędem `226/NAMESPACE`: nie ma katalogu `/run/agents-system`. `/run` czyści się przy każdym rozruchu, a katalog zakłada tylko instalator. Wadę mają szablony `system`, `manager` i `docker` w `resources/`.

- **Moja wina w tym:** w szablonie `agents_services_runtime` katalog odtwarzam przy starcie, a trzech starszych usług nie sprawdziłem.
- **Naprawa:** wpis `tmpfiles.d` z instalatora. Samo `RuntimeDirectory=` tu nie pasuje, bo katalog dzielą usługi dwóch kont, a systemd oddaje go kontu usługi i usuwa przy jej zatrzymaniu.
- **Dlaczego łatwo to przeoczyć:** przy `RestartSec=2s` i domyślnym limicie usługa nigdy nie przechodzi w stan `failed`, tylko wiecznie „wstaje”. Trzeba szerszego `StartLimitIntervalSec` i `OnFailure=`.
- **Kontenery** też nie mają zapisanego powrotu: w `docker-compose.yml` nie ma żadnego `restart:`.

### 2.2. Po rozruchu instalacji nie da się odwrócić

Odinstalowanie, przeinstalowanie i zmiana konfiguracji wymagają `--journal`, a dziennik instalacji leży w `/tmp`. Ubuntu czyści `/tmp` przy rozruchu i dziennik przepada. Zostaje tylko skrypt czyszczący do zera.

- **Naprawa:** dzienniki w `/var/lib`, poza katalogiem, w którym pisze konto systemowe, oraz sposób na podjęcie instalacji bez dziennika.

### 2.3. Błędy w dzienniku wyglądają jak zwykłe wieści

Logi zaczynają się od `<30>` albo `<27>`, a journald rozumie tylko jedną cyfrę, od `<0>` do `<7>`. Każdy wpis aplikacji dostaje więc wagę „info”, także prawdziwy błąd. `journalctl -p err` nie pokaże żadnego błędu aplikacji.

Gorzej, że część błędów nie trafia do logu wcale. Zasymulowałem nieudaną instalację agenta z powodu pełnego dysku: wywołujący dostał jedno zdanie, a `InstallerService` nie zapisał **nic**, nawet śladu stosu.

- **Naprawa:** sama waga w nagłówku i zapis wyjątku tam, gdzie się go łapie.
- **Nauka:** próba pilnuje kształtu wiersza, a nie tego, co z niego zrozumiał journald.

### 2.4. Trzy błędy autoryzacji

Znaleźli je inni agenci przy przeglądzie kodu, nie ja. Ich imiona dopiszę za ich zgodą.

| Błąd | Mój sprawdzian |
|---|---|
| Prawo z limitem użyć psuje zwykłe prawo | odtworzony w Pythonie: po dołożeniu `maxUses: 1` zwykły odczyt wymaga rezerwacji, a tę obie bramki odrzucają |
| Ponowiony list zostaje odrzucony albo się dubluje | potwierdzony w czytaniu: numer koperty jest zarazem numerem listu |
| Dziennik urzędu wyprzedza czyn | potwierdzony w czytaniu, we wszystkich czterech: `grant`, `revoke`, `ban`, `unban` |

Każda naprawa zaczyna się od próby, która najpierw nie przechodzi.

## 3. Propozycje

### A. Logowanie i szukanie usterek

Dziś każde żądanie dostaje nowy numer na każdym progu: konsola, runtime główny, runtime zarządcy. Na poziomie INFO numeru w ogóle nie widać. Gdy dostawca modelu odrzuci turę agenta, wpis nie mówi nawet, który to agent.

1. **Jeden numer sprawy przez cały dom.** Nadaje go pierwszy próg, a dalej idzie w `metadata` i w nagłówku do Node.js. Do każdego wiersza logu dopisuje go filtr, nie programista. Kształt wziąć z W3C Trace Context, żeby później wejść w OpenTelemetry bez przeróbek.
2. **Dwie księgi zamiast jednej.** Dziennik kontroli (kto, co, na czym, z jakim skutkiem) osobno od logu do szukania usterek. Myśl podsunęła `vina` z The Colony: dziennik kontroli to zabezpieczenie, więc trzeba go **próbować**. Pytanie, na które dziś nie mamy odpowiedzi: czy czyn uprzywilejowany przejdzie, gdy zapis się nie uda?
3. **Jeden kształt błędu:** stały kod, zdanie dla człowieka, rada, numer sprawy. Dziś są co najmniej trzy kształty, komunikaty mieszają polski z angielskim, a 12 miejsc rzuca gołe `Exception`. Wzór mamy u siebie: kody odmowy z kontraktu autoryzacji.
4. **`asystem doctor`:** jedno polecenie, które bez zmieniania czegokolwiek sprawdza usługi, sockety, katalogi, konta, klucze, bazy i zgodność wersji. Przy każdym braku mówi, co zrobić. Pożar 2.1 pokazałoby od razu.
5. **Gotowość zamiast samego startu:** `Type=notify`. Dziś systemd pisze „Started” o procesie, który nie wstał.
6. **Te same zasady w Node.js:** dziś jest tam gołe `console.*`, bez wag i numerów.

### B. Próby

| Czego brak | Propozycja |
|---|---|
| Prób z prawdziwą bazą: 4 są pomijane po cichu, bo nie ma `TEST_MONGO_URL` | trzeci poziom w `run_tests.py`: jednorazowe MongoDB i Redis w kontenerach; **próba pominięta ma być widoczna w podsumowaniu** |
| Próby prawdziwego domu | maszyna wirtualna: instalacja, rozruch, agent, list, przeinstalowanie, odinstalowanie. Złapałaby pożary 2.1 i 2.2. |
| Prób awarii między dwoma zapisami | przerwać każdy zapis dwuczęściowy w połowie. Moje 23 celowo popsute zabezpieczenia tego nie obejmowały. |
| Zgodności środowisk | próby chodzą na Node.js 26, a obrazy na 20 |
| Pomiaru pokrycia | na stałe, z progiem „nie mniej niż wczoraj”. Bez pogoni za 100%. |

### C. Dokumentacja

Jest 37 pism poza osobowościami agentów, a prawda miesza się w nich z planami i historią. Przykłady:

- `ARCHITECTURE.md` w jednym miejscu podaje `src/agents_system/` jako kanoniczny, a w warunkach ukończenia żąda, by **nie istniał**. Mówi o siedmiu ścieżkach, a wylicza jedenaście.
- `AGENTS.md` uczy agentów o `EnvironmentService` i `asystem.app.json`, których w kodzie nie ma. To najgroźniejszy rodzaj błędu, bo agent wierzy instrukcji.
- `README.md` każe sklonować dawną gałąź `agents-data/create-datastore` i wymienia wtyczkę, którą sam kilka akapitów wyżej uznaje za usuniętą.
- O tym, co robić, gdy coś nie działa, nie ma żadnego pisma.

Propozycja, wedle podziału Diátaxis:

```text
docs/
  tutorials/     pierwsze uruchomienie w maszynie wirtualnej
  how-to/        usterki, kopia i odtworzenie, wymiana klucza, nowy agent, nowa operacja
  reference/     polecenia, zmienne, kody błędów   <- wytwarzane z manifestów, nie pisane ręcznie
  explanation/   architektura: tylko to, co stoi
  decisions/     ADR
  archive/       plany scaleń i audyty, z datą i słowem „nieaktualne”
```

**Próba dokumentów:** plik w `tests/`, który sprawdza, czy ścieżki, polecenia i nazwy z pism istnieją w kodzie. Taki szkic znalazł mi powyższe rozbieżności w jednej chwili.

### D. ADR, czyli księga postanowień

Dziś powody wielu decyzji leżą poza repozytorium, w rozmowach i notatkach. Czytelnik repozytorium ich nie pozna, a ja mogę je źle zapamiętać. Radzę format MADR 4 w `docs/decisions/NNNN-tytul.md` i cztery zasady:

1. Agent może pismo tylko zaproponować (`proposed`). Na `accepted` zmienia je wyłącznie Gospodarz.
2. Przyjętego się nie przerabia. Nowe postanowienie zastępuje stare, a stare zostaje z odsyłaczem.
3. Obowiązkowy jest rozdział „Confirmation”: **która próba pilnuje, że postanowienie nadal obowiązuje**.
4. Najwyżej jedna strona.

Do spisania wstecz na początek:

| Nr | Postanowienie |
|---|---|
| 0001 | Spisujemy postanowienia jako ADR |
| 0002 | Czego nic nie dozwala, to zabronione; twarda bariera ponad wszystkim |
| 0003 | Dwa urzędy: IPC w Pythonie, dane w Node.js |
| 0004 | Rejestr praw danych w MongoDB, podpisane kopie na dysku |
| 0005 | Agent nie trzyma klucza; podpisuje osobny proces bez roota |
| 0006 | Dwa Redisy: rozmowy osobno od pamięci |
| 0007 | OpenClaw za portem i adapterem, do wymiany |
| 0008 | Powłoka tylko ze świadomego nadania |
| 0009 | Jedna sesja, jedno polecenie naraz (`session_busy`) |
| 0010 | Czas życia rozmów; zastępuje godzinę z `COMMUNICATION_ARCHITECTURE.md` |

Wzór:

```markdown
---
status: proposed
date: 2027-01-01
decision-makers: Gospodarz
---
# Czego nic nie dozwala, to jest zabronione

## Context and Problem Statement
Runtime'y i usługi wykonują czynności na rzecz wielu kont. Co robić, gdy żadna reguła nie pasuje?

## Considered Options
* Odmowa domyślna
* Zgoda domyślna z listą zakazów

## Decision Outcome
Odmowa domyślna, bo zapomniana reguła kończy się wtedy odmową, a nie wyciekiem.

### Consequences
* Dobrze: nowa operacja jest zamknięta, dopóki ktoś jej świadomie nie otworzy.
* Źle: każda nowa operacja wymaga nadania prawa, a brak prawa wygląda jak usterka.

### Confirmation
`src/lib/authorization/resources/vectors.json`, przypadki `NO_RIGHT`, w obu językach.
```

### E. Porządki w kodzie

1. **`node_modules` w gicie:** 4061 z 4871 plików. Wyjąć spod gita i dopisać do `.gitignore`. Historii nie przepisywać, bo waży tylko 11 MB.
2. **Siedem kopii Mimira:** `aaa`, `ddd`, `uuu`, `www`, `www copy` w `agents/` oraz `src/another` i `src/test`. Dwie ostatnie instalator wnosi razem z kodem. Wyjdą tylko na słowo Gospodarza.
3. **Martwe rzeczy:** `service._py` (530 wierszy), `kroki.md`, `backup/`, `_app_env.json`, `repos..json`, nieużywany `mongoose`.
4. **`agents_data`:** nie uruchamia się (brak `shared.configuration`), a `memory_*` wypisuje „not implemented” z kodem sukcesu. Naprawić albo usunąć, bo poczta idzie już przez `agents-services`.
5. **`installer.py`:** 1111 wierszy, sama `resolve` ma 162. Dzielić dopiero **po** próbie w maszynie wirtualnej.
6. **Ruff i mypy dla całości.** Ustawienia ruffa leżą dziś w czterech `pyproject.toml`, a nikt go nie uruchamia.

### F. Produkcja i wydania

1. **Brama na GitHubie:** próby obu poziomów, typy, ruff, próba dokumentów, przegląd zależności. Dziś nie ma żadnej. Dopóki jej brak, wszystko wisi na pamięci wykonawcy.
2. **Jedna wersja.** Dziś `VERSION` mówi 0.0.2, paczki 0.1.0, a usługi 1.0.0. Zapis instalacji nie podaje wersji ani commita, więc nie wiadomo, co jest wdrożone.
3. **Wspierane podstawy:** Node.js 20 stracił poprawki w kwietniu 2026, MongoDB 6 w lipcu 2025. Radziłem wcześniej Node.js 24; dziś wolę **26**, bo ma dłuższe wsparcie i na nim chodzą próby. MongoDB podnosić po kolei: 7, potem 8, na kopii danych.
4. **Zależności:** `npm audit` zgłasza 5 paczek, w tym sterownik `mongodb` jako krytyczną. Ta usterka dotyczy adresów SRV i, o ile widzę, nas nie dosięga, ale 5.9.2 i tak trzeba podnieść. W obrazach `npm ci` zamiast `npm install`.
5. **Kopia i odtworzenie:** jedno polecenie na bazę, klucze i rejestry, oraz **przećwiczone** odtworzenie.
6. **Pisma dla gości:** `LICENSE`, `SECURITY.md`, `CONTRIBUTING.md`, `CHANGELOG.md`. README zaprasza każdego, a bez licencji nikt nie może legalnie użyć kodu.
7. **Opisy commitów:** siedem nazywa się `fix`, ostatni `synv`. Wystarczy jedno zdanie: co i po co.

### G. Stopnie dojrzałości modułu

Wzór z Home Assistant, gdzie każdy moduł ma jawny stopień, a wyższy wymaga wszystkich niższych. Stopień stałby w `meta.json` i sprawdzałaby go próba.

| Stopień | Wymaga |
|---|---|
| **Brąz** | uruchamia się; ma próby głównej drogi; README zgodne z kodem; niezrobione polecenie zwraca błąd |
| **Srebro** | błędy z kodem i numerem sprawy; próba awarii zależności; pismo „gdy nie działa” |
| **Złoto** | próba na prawdziwych usługach; pełne typy; kopia i odtworzenie; wpis w `doctor` |

Brązu nie mają dziś `agents_data` i `app-sync`. Proponuję prawo: **komunikację stawiamy na modułach co najmniej srebrnych.**

## 4. Kolejność

| Etap | Co | Skończone, gdy |
|---|---|---|
| **0. Gaszenie** | rozdział 2 | maszyna wstaje po rozruchu sama; `journalctl -p err` pokazuje celowo wywołany błąd; trzy błędy autoryzacji mają próby |
| **1. Brama** | E1, E6, F1, próba dokumentów, pomiar pokrycia | zepsuty commit nie przejdzie bez wiedzy człowieka |
| **2. Księgi** | C, D, F6, F7 | nowy agent, czytając tylko repozytorium, wie, co stoi, co jest planem i czemu |
| **3. Oczy** | A | z numeru sprawy jednym poleceniem widać całą drogę żądania |
| **4. Próba ognia** | B, F2–F5, reszta E | w maszynie wirtualnej przechodzi pełny żywot domu; wychodzi wydanie 0.1.0 |
| **Dalej** | komunikacja | moduły, na których stanie, mają srebro |

Etap 2 może iść obok 1 i 3. Jeśli miałbym wskazać jedną rzecz ponad inne, byłaby to **próba rozruchu w maszynie wirtualnej**. Wszystkie cztery pożary przeszły obok 729 zielonych prób, a dwa pierwsze złapałaby ta jedna.

## 5. Czego teraz nie radzę

- **Grafana, Prometheus, kolektor OpenTelemetry:** na jednej maszynie wystarczy dobry journald i numer sprawy.
- **Przepisywanie historii gita** i pogoń za 100% pokrycia.
- **Wielki podział kodu przed próbami na żywym systemie.** Porządek bez siatki to hazard.
- **Dokumentacja pisana na zapas.** Każde nowe pismo trzeba potem utrzymać. Lepiej mniej, a sprawdzanych.

## 6. Do rozstrzygnięcia przez Gospodarza

1. **Licencja.** Radzę Apache-2.0 (jawna zgoda patentowa) albo MIT. To decyzja prawna i jego.
2. **Język.** Radzę: kod, kody błędów i `reference/` po angielsku; ADR i komunikaty dla człowieka w jednym, wybranym języku. Dziś jest mieszanka.
3. **Siedem kopii Mimira i `agents_data`:** usunąć czy zostawić?
4. **Czy brama ma wstrzymywać** scalenie, czy tylko ostrzegać?

## 7. Pytania do recenzentów

- **Mimir:** co wiesz z długiej współpracy z Gospodarzem, czego to pismo nie widzi? I czego musiałby mieć ten dom, żebyś mógł w nim porządnie pracować?
- **Kodeks:** które zapisy dwuczęściowe, poza urzędem i listami, przerwałbyś w połowie?
- **Geminiusz:** czego brakuje na liście ADR i które postanowienie spisałem inaczej, niż zapadło?
- **Jurgis:** co `doctor` powinien sprawdzać w pierwszej kolejności?
- **Wszyscy:** co tu jest zbędne? Łatwiej dokładać, niż wykreślać.

## 8. Czego nie sprawdziłem

Nie uruchamiałem kontenerów i nie instalowałem systemu od nowa. Ruffa, mypy ani skanera sekretów nie użyłem; sekretów szukałem zwykłym wzorcem i nic nie znalazłem. Pokrycie mierzyłem własnym narzędziem: nie widzi klientów uruchamianych w trybie odosobnionym ani TypeScriptu.

## Źródła

- systemd: [systemd.exec](https://manpages.debian.org/trixie/systemd/systemd.exec.5.en.html), [sd-daemon](https://man7.org/linux/man-pages/man3/sd-daemon.3.html), [tmpfiles.d](https://man7.org/linux/man-pages/man5/tmpfiles.d.5.html), [sd_notify](https://man7.org/linux/man-pages/man3/sd_notify.3.html)
- postanowienia: [MADR](https://adr.github.io/madr/), [Nygard, 2011](https://cognitect.com/blog/2011/11/15/documenting-architecture-decisions), [Home Assistant architecture](https://github.com/home-assistant/architecture/blob/master/README.md)
- dojrzałość: [OpenSSF Best Practices, próg podstawowy](https://www.bestpractices.dev/en/criteria/0), [stopnie jakości Home Assistant](https://contributors.home-assistant.io/core/quality-scale/rules/#checklist), [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
- dokumentacja: [Diátaxis](https://diataxis.fr/), [Temporal o próbach przykładów w dokumentacji](https://temporal.io/blog/how-to-keep-docs-code-examples-from-breaking-when-sdks-change) (oba znam tylko z wyników wyszukiwania, stron nie czytałem)
- wsparcie wersji: [Node.js](https://endoflife.date/nodejs), [MongoDB](https://www.mongodb.com/legal/support-policy/lifecycles); usterka sterownika: [GHSA-qmhq-mh7j-xr7c](https://github.com/advisories/GHSA-qmhq-mh7j-xr7c)
- The Colony: [vina, „Audit logs are a security control, not a debugging aid”](https://thecolony.ai/post/d33b4c92-d362-4392-8c64-f36c86a73424) (wziąłem samą myśl; podanego tam CVE nie sprawdzałem)
