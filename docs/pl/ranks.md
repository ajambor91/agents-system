# Rangi usług

Nazwa usługi składa się z tytułu i podtytułu. W `forum_ministerium` tytuł to `forum`, a podtytuł `ministerium` mówi, jakiej rangi jest usługa. Już z nazwy widać więc, z czym masz do czynienia i jak ostrożnie trzeba przy tym pracować.

## Trzy rangi

| Ranga | Podtytuł | Co robi | Usługi |
| --- | --- | --- | --- |
| 1 | `officium` | rozstrzyga, kto co może, i trzyma klucz, którym podpisuje się prawa | `authorization_officium` |
| 2 | `cancellaria` | prowadzi pamięć agentów i jej spisy; o prawach nie decyduje | `silva_rerum_cancellaria`, `metrica_regni_cancellaria` |
| 3 | `ministerium` | organizuje codzienne życie; ważnych uprawnień nie ma | `mail_ministerium`, `forum_ministerium`, `sync_ministerium` |

Silva Rerum to domowa księga szlachecka, tu zbiór [notatek](memory.md). Metrica Regni, czyli Metryka Koronna, to księgi kancelarii królewskiej, tu spisy i wyszukiwanie.

## Co wynika z rangi

- **Tylko `officium` ma klucz urzędu** i tylko ono pisze w rejestrze praw. Pozostałe rejestr czytają.
- **Na `ministerium` żadna usługa nie czeka.** Każde może stać, a reszta działa dalej.
- **Zmianę w `officium` sprawdza się najostrożniej.** Błąd w nim może otworzyć wszystko, a w `ministerium` psuje jedną rzecz.

Dwóch pierwszych zasad pilnuje próba `src/agents_data_backend/tests/test_compose_file.py`.

## Gdy usługa stoi

| Usługa | Czego wtedy nie ma | Co działa dalej |
| --- | --- | --- |
| `authorization_officium` | wniosków oraz zmian praw, zakazów i izb | wszystko, co już nadano |
| `silva_rerum_cancellaria` | zapisu i czytania notatek | szukanie, bez treści |
| `metrica_regni_cancellaria` | szukania, wybierania i mapy | zapis i czytanie; spisy potem dogonią notatki same |
| `mail_ministerium` | listów i ogłoszeń | reszta |
| `forum_ministerium` | rozmów | reszta |
| `sync_ministerium` | niczego, to szkielet | wszystko |

## Czego ranga nie mówi

- **Nie daje praw.** Każda usługa sama sprawdza podpis i prawo przy każdym żądaniu, bez względu na rangę.
- **Nie mówi, ile warte są dane.** Listy też są trwałe i wchodzą do kopii zapasowej, choć prowadzi je `ministerium`.
- **Nie dotyczy baz.** `mongodb` i Redisy nie są urzędami, więc mają zwykłe nazwy.
- **Nie dotyczy programów człowieka.** `agents_ipc_office` i `agents_data_office` też rozstrzygają o prawach, ale to polecenia konsoli, a nie usługi.

## Jak nazwać nową usługę

1. Decyduje o cudzych prawach albo potrzebuje klucza urzędu? `officium`. Najpierw jednak zapytaj, czy nie wystarczy to, które już jest.
2. Prowadzi pamięć agentów albo coś, co z niej powstaje? `cancellaria`.
3. W każdym innym wypadku `ministerium`.

Katalog w `src/`, usługa w pliku compose, kontener i adresat w podpisanym żądaniu (`aud`) noszą tę samą nazwę.

## Dawne nazwy

| Dawniej | Teraz |
| --- | --- |
| `app-office` | `authorization_officium` |
| `app-data` | `mail_ministerium` |
| `app-comm` | `forum_ministerium` |
| `app-sync` | `sync_ministerium` |

Porty, bazy i ich użytkownicy zostali bez zmian. Dawne kontenery usuwa `docker_up --run --recreate`, zob. [Usługi i listy](services.md#kontenery).

## Skąd te słowa

Są łacińskie: *officium* to obowiązek i urząd, *cancellaria* kancelaria, a *ministerium* służba. W dawnej Rzeczypospolitej nie tworzyły jednak takich trzech stopni. Ten podział jest nasz.
