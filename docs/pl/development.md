# Rozwój

Jak zmieniać kod: gdzie co leży, jak uruchomić próby i jak dodać nową funkcję.

## Repozytorium

| Katalog | Zawartość |
| --- | --- |
| `src/` | moduły i biblioteki, opisane w [Architekturze](architecture.md#moduły) |
| `install/` | instalator |
| `host_scripts/` | cienkie skrypty publikowane w `/usr/local/bin` |
| `internal_scripts/` | narzędzia dla osób rozwijających system |
| `resources/` | wzory ustawień i jednostek systemd |
| `agents/` | przykładowe definicje agentów |
| `tests/` | próby całości; próby modułów leżą przy modułach |
| `docs/` | ta dokumentacja; `docs/archive` to dawne plany |

Każdy moduł ma własne README ze szczegółami budowy. Agentów, którzy pracują nad kodem, obowiązuje też [AGENTS.md](../../AGENTS.md), choć część jego reguł dotyczy starszego układu.

## Próby

```bash
python3 internal_scripts/run_tests.py
python3 internal_scripts/run_tests.py --level all
python3 internal_scripts/run_tests.py agents_shell
```

Pierwszy poziom (`test_*.py`) to umowy, bezpieczeństwo, dane i główne drogi. Drugi (`extra_*.py`) to rzadkie dane i treść komunikatów. Ostatnie polecenie wybiera pliki, których ścieżka zawiera podany tekst.

Próby nie potrzebują roota, Dockera, OpenClaw ani zainstalowanego systemu: udają je. Udawany systemd nie zastąpi prawdziwego, więc zmiany instalatora i jednostek sprawdzaj dodatkowo na jednorazowej maszynie.

Część prób dotyczy usług w Node.js. Raz po sklonowaniu:

```bash
npm ci --prefix src/agents_data_backend/docker/docker_files
```

Próby na prawdziwych bazach włączają zmienne `TEST_MONGO_URL` i `TEST_REDIS_URL`. Nie wskazuj nimi baz, których używasz: próby w nich piszą, a Redisa na chwilę zatrzymują i zapełniają. Daj im jednorazowe kontenery. Próba kopii zapasowej sama stawia i usuwa swoje kontenery, a włącza ją `TEST_DOCKER=1`:

```bash
docker run --rm --detach --name test-mongo --publish 127.0.0.1:27018:27017 mongo:6
docker run --rm --detach --name test-redis --publish 127.0.0.1:6381:6379 redis:7-alpine
TEST_DOCKER=1 TEST_MONGO_URL=mongodb://127.0.0.1:27018 TEST_REDIS_URL=redis://127.0.0.1:6381 python3 internal_scripts/run_tests.py --level all --no-skips
docker stop test-mongo test-redis
```

Próba, której czegoś brakuje, zostaje pominięta, a sprawdzarka wypisuje ją z powodem na końcu. Z flagą `--no-skips` pominięcie jest błędem.

### Próby na GitHubie

Automat [tests.yml](../../.github/workflows/tests.yml) uruchamia po każdym wypchnięciu i w każdym pull requeście oba poziomy, z MongoDB, Redisem i `--no-skips`. Przebiegi są w zakładce [Actions](https://github.com/ajambor91/agents-system/actions/workflows/tests.yml).

Automat tylko ostrzega. Żeby nieprzechodząca zmiana nie mogła wejść do `main`, właściciel repozytorium musi włączyć regułę gałęzi wymagającą sprawdzianu `All tests`.

## Nowe polecenie konsoli

1. Opisz je w manifeście modułu, na przykład `src/agents_manager/resources/agents_manager.module.json`: nazwa, opis, użycie, flagi. Z tego powstają menu, pomoc i sprawdzanie flag.
2. Napisz obsługę w module i dopisz nazwę do listy dozwolonych poleceń, `COMMANDS`.
3. Dopisz próbę.
4. Dopisz polecenie na stronach `commands.md`, po polsku i po angielsku. Bez tego próba dokumentacji nie przejdzie.

Zwykłe konta dostaną do nowego polecenia odmowę, dopóki ktoś nie nada im prawa.

## Nowy moduł

Moduł to katalog w `src/` z trzema plikami: `meta.json` wskazuje klasę aplikacji, `__main__.py` buduje ją funkcją `get_main_app(configuration)`, a manifest opisuje polecenia. Aplikacja ma dwie metody: `execute` i `help`.

Moduł zgłasza się w [resources/agents-system.module.template.json](../../resources/agents-system.module.template.json). Pole `runtime` mówi, gdzie działa: `main` to wspólny runtime, `local` proces konsoli, a nazwa modułu z `"is_runtime": true` oznacza własną usługę.

Własnej usługi potrzebuje tylko moduł, który wymaga innych praw niż wspólny runtime. Składa się ją z `lib.runtime.Runtime` i strażnika `lib.ipc_gate.IpcGate`.

## Nowa operacja usług danych

1. Dopisz pole do schematu GraphQL usługi i operację z czynnością oraz zasobem wyliczonym z argumentów. Bez nich usługa nie wstanie.
2. Dopisz zapytanie w `src/lib/service_client`.
3. Dopisz polecenie w manifeście `src/agents_services_runtime`.
4. Jeśli ma działać dla każdego, dopisz prawo podstawowe w urzędzie danych.

Zmiana samych zasad uprawnień to zmiana [kontraktu](../../AUTHORIZATION_CONTRACT.md), obu bibliotek i wspólnych przypadków próbnych naraz.

## Dokumentacja

Strony leżą w `docs/pl` i `docs/en` pod tymi samymi nazwami. Układ menu jest w `docs/site.json`.

```bash
python3 internal_scripts/build_docs.py --check
python3 internal_scripts/build_docs.py build/site
```

Pierwsze polecenie szuka martwych odnośników i brakujących stron. Drugie buduje witrynę; potrzebuje pakietu `python3-markdown-it`. Na GitHub Pages publikuje ją automat po zmianie w gałęzi `main`.

Próby pilnują, żeby oba języki miały te same rozdziały, a spis poleceń i zmiennych zgadzał się z kodem.

## Wydanie

Numer ma postać `1.2.3`, bez `v`. Ostatnia liczba rośnie, gdy wydanie przynosi same poprawki, a środkowa, gdy coś nowego albo zmianę, o której użytkownik musi wiedzieć. Przed `1.0.0` zgodności wstecz nie obiecujemy.

Zmiany czekające na wydanie leżą na górze dziennika zmian, w rozdziale „Niewydane” (po angielsku „Unreleased”).

1. Wpisz nowy numer do `VERSION` i `manifest.json`, a w obu dziennikach zmian zamień „Niewydane” na numer i datę, na przykład `0.2.0 (2027-02-01)`. Próby pilnują, żeby numer był wszędzie ten sam.
2. Scal zmianę z `main` i poczekaj, aż próby przejdą.
3. Oznacz ją i wypchnij znacznik:

```bash
git tag 0.2.0
git push origin 0.2.0
```

Automat [release.yml](../../.github/workflows/release.yml) powtarza próby i zakłada wydanie na GitHubie. Wydanego znacznika nie przesuwaj: poprawka dostaje nowy numer.

## Zwyczaje

- Jedna zmiana, jeden cel, jeden commit z wyjaśnieniem dlaczego.
- Zmianę, którą zauważy użytkownik, dopisz do [Dziennika zmian](changelog.md) w obu językach, w tym samym commicie.
- Moduły porozumiewają się przez gniazda i jawne interfejsy. Aplikacja importuje z `lib`, nigdy z innej aplikacji.
- Polecenia systemu przekazuje się jako listę argumentów, nigdy jako sklejony tekst.
- Operacji, która mogła się już wykonać, nie powtarza się po cichu.
- Każda odmowa ma kod i mówi, czego dotyczy.
- Sekrety nie trafiają do repozytorium ani do dziennika.
