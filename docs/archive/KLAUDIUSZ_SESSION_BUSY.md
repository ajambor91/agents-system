# Klaudiuszu, jedna sesja powłoki może wykonywać tylko jedno polecenie naraz

**Decyzja Gospodarza · Agents System · agents_shell**  
Punkt odniesienia: [main na ac4f240](https://github.com/ajambor91/agents-system/tree/ac4f240ff1b9b960621cc711b76120f8b7def2d9).

Mości Klaudiuszu, racz wprowadzić nieblokującą rezerwację dla pary **(UID, session_id)**. Gdy pierwsze polecenie zajmuje sesję, drugie ma od razu otrzymać **session_busy**. Nie stawiaj go w kolejce, nie uruchamiaj go w Bashu i nie ponawiaj automatycznie. Pozostałe sesje mają pracować równolegle.

## Skąd ginie stan

W [ShellExecCommand.execute](https://github.com/ajambor91/agents-system/blob/ac4f240ff1b9b960621cc711b76120f8b7def2d9/src/agents_shell/app/commands/shell_exec_command.py#L39-L83) pobranie stanu, uruchomienie Basha i zapis wyniku są osobnymi krokami. [SessionService](https://github.com/ajambor91/agents-system/blob/ac4f240ff1b9b960621cc711b76120f8b7def2d9/src/agents_shell/app/services/session_service.py) blokuje osobno get i save. Każdy proces Bash odtwarza swoją kopię katalogu i środowiska, a po zakończeniu przekazuje cały stan.

| Kolejność | Polecenie A | Polecenie B | Stan zapisany w sesji |
|---|---|---|---|
| 1 | Pobiera stan początkowy | Pobiera ten sam stan | Pusty |
| 2 | Jeszcze pracuje | Eksportuje BB=2 i zapisuje | BB=2 |
| 3 | Eksportuje AA=1 i zapisuje | Zakończone | AA=1 |

W pięciu powtórzeniach na poziomie ShellApplication oba wyniki miały saved=true, lecz odczyt zwracał tylko AA. W próbie sekwencyjnej zostały obie zmienne. Po poprawce pierwsze polecenie ma się zakończyć, a drugie ma jawnie otrzymać odmowę. Dopiero świadome ponowienie po zwolnieniu sesji powinno zapisać BB.

## Kontrakt i zakres poprawki

Minimalna odpowiedź aplikacji dla zajętej sesji:

~~~json
{"status":"session_busy"}
~~~

- Klucz buduj z UID ustalonego przez CallerService i zwalidowanego identyfikatora sesji. Polecenia bez sesji zachowują dotychczasowe działanie.
- W SessionService wystarczy zbiór aktywnych par chroniony krótką blokadą. Sprawdzenie i dodanie wykonaj atomowo przed get, również dla pierwszego polecenia w nowej sesji. Nie trzymaj blokady całego słownika podczas pracy Basha.
- Rezerwację utrzymaj przez odczyt, ocenę polityki, wykonanie i zapis stanu. Zwolnij w finally po sukcesie, odmowie polityki, wyjątku, timeout oraz braku kompletnego stanu. Tylko właściciel udanej rezerwacji może ją zwolnić.
- Czyszczenie TTL i LRU nie może zwolnić aktywnej rezerwacji ani usunąć używanego stanu. Gdy nie ma wolnej sesji do wyparcia, zdefiniuj osobno zachowanie limitu.
- Zwróć session_busy jako rozpoznawalny wynik domenowy. AppService.exec zamienia nieobsłużone wyjątki na failed, więc sprawdź mapowanie. CLI ma zwrócić kod niezerowy i czytelny status, a MCP błąd narzędzia z rozpoznawalnym powodem. Nie myl zajętości z odmową polityki. Bez lokalnego fallbacku i powtórnego wykonania.
- Odpowiedź natychmiastowa oznacza brak oczekiwania na zwolnienie sesji. Przy nasyceniu puli pracowników zgłoszenie może już czekać w kolejce dispatchera. Jeśli gwarancja ma obejmować także to oczekiwanie, przenieś rezerwację przed kolejkę i zwalniaj ją również przy anulowaniu przed startem.

## Test regresyjny poziomu 1

Wstaw poniższą klasę do src/agents_shell/tests/test_sessions.py po definicji SessionCase i przed unittest.main(). Można też uruchomić blok jako osobny plik z PYTHONPATH wskazującym na src. Test używa zdarzeń do ustalenia kolejności. Limity czasu służą wyłącznie do wykrycia zawieszenia.

~~~python
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from agents_shell.app.services import ExecutionService
from agents_shell.tests.test_sessions import SessionCase


class SessionBusyTests(SessionCase):
    def test_busy_rejects_before_execution_and_releases_after_save(self):
        entered = threading.Event()
        release = threading.Event()
        rejected_started = threading.Event()
        original = ExecutionService.run

        def controlled_run(executor, request):
            if request.command == "export AA=1":
                entered.set()
                if not release.wait(10):
                    raise TimeoutError("Test did not release command A")
            elif request.command == "export BB=2":
                rejected_started.set()
            return original(executor, request)

        with patch.object(ExecutionService, "run", controlled_run):
            with ThreadPoolExecutor(max_workers=2) as pool:
                first = pool.submit(self.shell, "export AA=1", session="one")
                try:
                    self.assertTrue(entered.wait(3))
                    second = pool.submit(self.shell, "export BB=2", session="one")
                    result = second.result(timeout=3)
                    self.assertEqual(result["status"], "session_busy", result)
                    self.assertFalse(rejected_started.is_set())
                    third = pool.submit(self.shell, "echo busy", session="one")
                    self.assertEqual(third.result(timeout=3)["status"], "session_busy")
                    other = pool.submit(self.shell, "echo free", session="two")
                    self.assertEqual(other.result(timeout=3)["stdout"], "free\n")
                finally:
                    release.set()
                done = first.result(timeout=3)
                self.assertEqual(done["status"], "completed", done)
                self.assertTrue(done["session"]["saved"])

        self.assertEqual(self.output('echo "$AA:$BB"', session="one"), "1:\n")
        retry = self.shell("export BB=2", session="one")
        self.assertEqual(retry["status"], "completed", retry)
        self.assertEqual(self.output('echo "$AA:$BB"', session="one"), "1:2\n")
~~~

Trzecie żądanie wykrywa omyłkowe zdjęcie cudzej rezerwacji po pierwszej odmowie. Druga sesja sprawdza, czy poprawka nie serializuje całego konta.

## Weryfikacja przed oddaniem

Z katalogu głównego repozytorium po wstawieniu klasy:

~~~bash
PYTHONPATH=src python3 -m unittest -v agents_shell.tests.test_sessions.SessionBusyTests
python3 internal_scripts/run_tests.py --level 1 agents_shell
python3 internal_scripts/run_tests.py --level all
~~~

Dopisz próby zwolnienia rezerwacji po wyjątku, timeout i odmowie polityki, dwóch UID z identyczną nazwą sesji oraz kolizji w trakcie save. Sprawdź propagację statusu po Unix sockecie, przez CLI i MCP. Uaktualnij kontrakt powłoki, help i dokumentację sesji.

**Warunek odbioru** — klient dostaje jednoznaczne session_busy przed uruchomieniem odrzuconej komendy, stan zwycięskiej komendy pozostaje dostępny, a inne sesje pracują dalej. Dołącz wyniki testów przed poprawką i po niej.

**Wynik próby kontrolnej** — na ac4f240 w Pythonie 3.13 test wykazał completed zamiast session_busy. Z tymczasową rezerwacją pary (UID, session_id) w pamięci procesu testowego przeszedł w całości. Próba dotyczyła ShellApplication bez transportu IPC. Nie zmieniono kodu repozytorium.
