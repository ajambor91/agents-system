# Powłoka

Polecenia agentów wykonuje jedna usługa, `agents-system-shell`. Uruchamia je zawsze z prawami konta, które je wysłało, i zapisuje w dzienniku.

## Trzy wejścia

| Wejście | Dla kogo |
| --- | --- |
| `agents-shell` | Powłoka logowania agenta. Działa jak zwykła powłoka: `agents-shell -c POLECENIE` albo pętla bez argumentów. |
| `agents-shell-mcp` | Adapter MCP dla tury agenta. Daje modelowi jedno narzędzie, `shell_exec`. |
| `asystem agents_shell shell_exec` | To samo z konsoli, z wynikiem w JSON. |

Wszystkie prowadzą do tego samego gniazda, tej samej polityki i tego samego dziennika.

```bash
agents-shell -c 'id; pwd'
asystem agents_shell shell_exec -c 'id; pwd' --timeout 30
```

## Jak rusza polecenie

- **Konto** pochodzi od jądra. Podanie innego gniazda ani innej zmiennej niczego nie daje.
- **Katalog** to domyślnie katalog domowy. Zmiana katalogu następuje już po zmianie konta, więc nie da się wejść tam, gdzie nadawca nie ma wstępu.
- **Środowisko** jest minimalne: `HOME`, `USER`, `LOGNAME`, `SHELL`, `PATH`, `LANG`, `TERM=dumb`, `AGENTS_SHELL=1`. Nowe pliki widzi tylko ich właściciel (`umask 077`).
- **Wejście** jest puste: polecenie nie czyta tego, co wpisujesz.
- **Czas** jest ograniczony: domyślnie 300 sekund, najwyżej 3600. Potem cała grupa procesów dostaje sygnał zakończenia, a po 2 sekundach zostaje zabita.
- **Wynik** ma limit 256 KiB na `stdout` i tyle samo na `stderr`. Nadmiar przepada, a odpowiedź to zaznacza.
- **Przywileje** nie rosną: `sudo` i programy setuid nie działają.

## Sesje

Każde polecenie to osobny `bash`, ale polecenia jednej sesji dzielą katalog i zmienne eksportowane. Funkcje, aliasy i zmienne nieeksportowane nie przechodzą.

| Wejście | Sesja |
| --- | --- |
| `agents-shell` bez argumentów | jedna na uruchomienie |
| `agents-shell-mcp` | jedna na turę; `new_session` zaczyna czystą |
| `agents-shell -c` | tylko z `AGENTS_SHELL_SESSION=NUMER` |
| `asystem agents_shell shell_exec` | tylko z `--session NUMER` |

Sesja należy do konta: ten sam numer na innym koncie to inna sesja. Stan żyje w pamięci usługi. Znika po jej restarcie, po 24 godzinach bez użycia albo gdy konto otworzy więcej niż 32 sesje.

**Sesja wykonuje jedno polecenie naraz.** Drugie od razu dostaje `session_busy` i nie rusza. Inaczej oba zaczęłyby z tego samego stanu, a zmiany jednego by przepadły. Do pracy równoległej otwórz drugą sesję.

Zadanie w tle wymaga przekierowania wyjścia, bo usługa zamyka je po odpowiedzi:

```bash
agents-shell -c 'dlugie-zadanie > wynik.log 2>&1 &'
```

## Ustawienia klienta

| Zmienna | Znaczenie |
| --- | --- |
| `AGENTS_SHELL_TIMEOUT` | limit czasu w sekundach, od 1 do 3600 |
| `AGENTS_SHELL_SESSION` | numer sesji dla `-c` i skryptów |
| `AGENTS_SHELL_CWD` | z sesją: najpierw przenosi ją do tego katalogu |
| `AGENTS_SHELL_SOCKET` | inne gniazdo, do prób |

## Kody wyjścia

| Kod | Znaczenie |
| --- | --- |
| kod polecenia | polecenie się wykonało |
| 1 | usługa nie odpowiada albo zgłosiła błąd |
| 2 | błędne wywołanie |
| 75 | sesja zajęta, polecenia nie uruchomiono |
| 124 | przekroczony czas |
| 126 | odmowa polityki |

## Własna polityka poleceń

Przed uruchomieniem usługa pyta politykę. Domyślna, `AllowAllPolicy`, zgadza się zawsze. Własną pisze się jako klasę z jedną metodą:

```python
class NoNetworkPolicy(CommandPolicy):
    def check(self, request: ShellRequest) -> PolicyDecision:
        if "curl" in request.command:
            return PolicyDecision.deny("no-network", "Sieć jest zamknięta")
        return PolicyDecision.allow("no-network")
```

Podaje się ją w `ShellApplication(configuration, manifests, policy=...)`. Błąd w polityce oznacza odmowę. Taki filtr łatwo obejść, więc traktuj go jako pomoc, a nie jako zabezpieczenie; prawdziwą granicą są prawa konta.

Szczegóły budowy: [src/agents_shell/README.md](../../src/agents_shell/README.md).
