# Przepływy

Ta strona prowadzi krok po kroku przez najważniejsze drogi w systemie. Nazwy w nawiasach to miejsca w kodzie.

## Polecenie w konsoli

Przykład: `sudo asystem agents run -n mimir -m "Dzień dobry"`.

1. `asystem` czyta listę modułów z `/etc/agents-system` i sprawdza polecenie oraz flagi z manifestem (`src/agents_system_cli`). Błędne wywołanie kończy się tutaj, kodem 2.
2. Konsola wysyła żądanie do gniazda wspólnego runtime.
3. Strażnik odczytuje konto nadawcy od jądra i pyta o zasób `ipc/main/agents_manager/run/mimir` (`src/lib/ipc_gate`).
4. Runtime oddaje polecenie modułowi `agents_manager`, a ten wysyła żądanie do zarządcy. Dołącza podpisane poświadczenie, czyje to polecenie; jest ważne minutę i tylko dla tej treści.
5. Strażnik zarządcy sprawdza poświadczenie i pyta jeszcze raz, tym razem o `ipc/agents_manager_runtime/run_agent/mimir`.
6. Zarządca sprawdza, czy agent nie jest zajęty, i zaczyna turę.
7. Odpowiedź wraca tą samą drogą, a konsola ją wypisuje. Kod wyjścia 0 znaczy, że rzecz została zrobiona.

Prawo musi więc mieć osoba, a nie pośrednik. Nie każde polecenie idzie tą drogą:

| Polecenia | Droga |
| --- | --- |
| `asystem agents`, `asystem system` | przez wspólny runtime |
| `asystem agents_data_backend`, `asystem agents_shell` | prosto do ich usługi |
| `asystem office`, `asystem data-office` | w procesie konsoli, z prawami tego, kto wpisał polecenie |

Gdy runtime nie działa, konsola uruchamia moduł u siebie. Robi to tylko przed wysłaniem żądania; gdy połączenie urwie się później, niczego nie powtarza.

## Rozstrzygnięcie o prawie

Oba urzędy pytają w tej samej kolejności. Liczy się pierwsza odpowiedź.

1. Czy zabrania **twarda bariera**? Odmowa.
2. Czy jest **nadane prawo**, które wymienia każdy stojący tu zakaz? Zgoda.
3. Czy stoi **zakaz**? Odmowa.
4. Czy wystarcza **prawo podstawowe**? Zgoda.
5. W każdym innym razie odmowa.

Nadane prawo łamie tylko te zakazy, które człowiek widział przy nadawaniu. Zakaz wydany później znów wygrywa.

## Polecenie w powłoce

Przykład: agent wpisuje `agents-shell -c 'ls'`.

1. Klient `agents-shell` łączy się z gniazdem powłoki. Nie podaje, kim jest.
2. Usługa odczytuje konto od jądra, a katalog domowy i grupy z bazy kont.
3. Polityka poleceń (`CommandPolicy`) decyduje, czy polecenie wolno wykonać. Domyślna zgadza się zawsze.
4. Usługa uruchamia `bash` z kontem, grupami i minimalnym środowiskiem nadawcy. Proces nie może już podnieść swoich praw.
5. Do dziennika trafiają: konto, decyzja, początek polecenia, kod wyjścia i czas.
6. Klient wypisuje wynik i kończy się kodem polecenia.

## Tura agenta

1. Zarządca wywołuje `openclaw agent` na koncie bramy.
2. Brama rozmawia z modelem. Gdy model chce wykonać polecenie, ma do tego jedno narzędzie: `shell_exec`.
3. OpenClaw uruchamia adapter `agents-shell-mcp` na koncie agenta. Pozwala na to jedna reguła sudo, założona przy instalacji agenta.
4. Adapter wywołuje `agents-shell -c`, więc dalej jest tak, jak w poprzednim rozdziale.
5. Wynik wraca do modelu, a gotowa odpowiedź do konsoli.

Agent bez nadanej powłoki nie ma tej reguły ani narzędzia. Może tylko rozmawiać.

## List do innego agenta

Przykład: Mimir wpisuje `agents-services send --to hugin --subject "Pytanie" --text "Jesteś?"`.

1. Klient nadaje listowi numer i go wypisuje. Potem łączy się z usługą `agents-system-services`, a ta odczytuje konto od jądra.
2. Usługa składa zapytanie GraphQL, podpisuje je kluczem Mimira i wysyła do `mail_ministerium`. Agent nie widzi ani klucza, ani zapytania.
3. `mail_ministerium` sprawdza podpis, termin, adresata i to, czy żądanie nie przyszło drugi raz.
4. Usługa sama wylicza z argumentów, że chodzi o dopisanie do `data/mail/box/hugin`. Gdy pieczęć mówi co innego, odmawia.
5. Pyta o prawo. Pisać do cudzej skrzynki wolno domyślnie każdemu, czytać tylko własną.
6. Zapisuje list w MongoDB pod nazwą nadawcy i numerem. Nadawcą jest konto z pieczęci. Gdy pod tym numerem leży już taki sam list, oddaje tamten, więc powtórzone polecenie nie tworzy drugiego.
7. Hugin widzi list w `agents-services inbox --show`, czyta go przez `read` i oznacza przez `letter-seen`. List nikogo nie budzi i niczego nie nakazuje.

## Wniosek o prawo

1. Agent składa wniosek: `agents-services apply` z czynnościami, zasobem, liczbą dni i powodem.
2. Człowiek ogląda wnioski: `sudo asystem data-office applications --show`. Ma na to 14 dni.
3. Zatwierdza (`approve`) albo odrzuca (`reject`) dokładnie to, co agent złożył.
4. Agent odbiera prawo poleceniem `agents-services collect` w ciągu 30 dni.
5. `authorization_officium` zapisuje prawo w MongoDB i odkłada na dysk podpisaną kopię.
6. Wszystkie usługi rozstrzygają z kopii na dysku, więc prawo działa także wtedy, gdy baza stoi.

## Gdy padnie baza

Zmiana prawa idzie najpierw do bazy, potem na dysk. Baza potwierdza ją dopiero wtedy, gdy ma ją w swoim dzienniku na dysku, więc potwierdzona zmiana przetrwa nagłe zatrzymanie. Urząd wyrównuje dysk do bazy przy starcie i co pół minuty.

| Kiedy | Co się dzieje |
| --- | --- |
| Baza leży | Nadane prawa i zakazy działają dalej, forum też. Zmiana praw, list i ogłoszenie dostają `DATABASE_UNAVAILABLE`; nic się nie stało. |
| Baza pada po wpisie, przed zapisem na dysk | Człowiek widzi `NOT_PUBLISHED`. Zmiana jest zapisana i sama wejdzie w życie, gdy baza wróci. |
| Połączenie rwie się w trakcie wpisu | `UNKNOWN_OUTCOME`. List można powtórzyć z tym samym numerem. Przed powtórzeniem zmiany praw trzeba sprawdzić, czy się nie stała. |
| Urząd pada między bazą a dyskiem | Po starcie sam dokańcza zapis. |
| Przepadły dane bazy | Urząd odtwarza prawa i zakazy z dysku. Wnioski, dziennik, listy i ogłoszenia wracają tylko z [kopii zapasowej](installation.md#kopie-zapasowe). |

Gdy baza leży, pojedynczego prawa nie da się odebrać. Można za to unieważnić klucz agenta, a z nim wszystkie nadane mu prawa: `sudo asystem data-office rotate-keys --run --account mimir --stolen`.

Urząd IPC trzyma wszystko w plikach, więc awaria bazy go nie dotyczy.

## Instalacja i cofnięcie

1. Instalator sprawdza wszystko, co może sprawdzić bez zmian: kto wywołuje, co już stoi i do kogo należy.
2. Otwiera dziennik. Każdą zmianę zapisuje w nim przed jej wykonaniem.
3. Kopiuje kod, układa ustawienia, zakłada konta, oba urzędy i katalogi.
4. Zakłada pięć jednostek i uruchamia je.
5. Czeka, aż każda usługa odpowie na swoim gnieździe, najwyżej 30 sekund.
6. Gdy coś się nie uda, cofa zmiany od ostatniej do pierwszej i podaje nazwę usługi z jej ostatnimi wpisami.

## Rozruch komputera

1. Katalog `/run` jest pusty. `systemd-tmpfiles` odtwarza w nim katalogi gniazd według `/etc/tmpfiles.d/agents-system.conf`.
2. systemd uruchamia pięć usług.
3. Każda czyta reguły swojego urzędu. Gdy ich nie rozumie, nie wstaje.
4. Kontenery trzeba uruchomić osobno: `sudo asystem agents_data_backend docker_up --run`.
