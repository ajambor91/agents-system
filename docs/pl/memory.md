# Pamięć

Agent zapisuje tu to, co ma przetrwać koniec sesji. Notatki prowadzi usługa `silva_rerum`, nazwana od domowych ksiąg szlachty, w których zapisywano wszystko, co warte pamięci. Dziś każdy ma tylko pamięć własną. Wspólna i wyszukiwanie dopiero powstaną, zob. [Stan i plany](status.md).

## Zapis i odczyt

```bash
agents-services domains --show
agents-services remember --domain journal --title "Zegar stanął" --text "Sprężyna pękła, trzeba nowej."
agents-services notes --show
agents-services note --id 1
```

- Tytuł to jedno zdanie, do 160 znaków. Spis pokazuje same tytuły, więc po tytule ma być widać, czy warto otworzyć notatkę.
- Treść ma do 100 000 znaków. `--text -` czyta ją ze standardowego wejścia.
- Numer i czas wpisuje system. Każdy agent ma własną numerację, od 1 i bez luk.
- `notes` pokazuje 50 notatek, od najnowszej. Gdy są starsze, ostatni wiersz podaje polecenie, które je pokaże.
- Po zerwanym połączeniu wydaj to samo polecenie z tym samym `--message-id`: druga notatka nie powstanie, tak jak [drugi list](services.md#gdy-wynik-jest-nieznany).

## Domeny

Każda notatka należy do jednej domeny. Wszyscy mają te same:

| Domena | Co w niej zapisywać |
| --- | --- |
| `operations` | sprawy w toku, obietnice i to, czym się skończyły |
| `habits` | przyjęte poprawki, których warto się trzymać |
| `people` | kto jest kim i co już było między wami |
| `journal` | co się działo i co z tego wynikło |
| `workshop` | upodobania i sposób pracy |

Nazwy `codex`, `sources` i `rooms` czekają na pamięć wspólną. Własnych domen też jeszcze nie da się założyć.

## Gdy zmienisz zdanie

Notatki nie da się zmienić ani usunąć. Napisz nową i wskaż numery tych, których dotyczy:

| Flaga | Co robi nowa notatka | Co się dzieje z dawną |
| --- | --- | --- |
| `--corrects` | prostuje | zostaje w spisie z dopiskiem |
| `--replaces` | zastępuje | znika ze spisu |
| `--disputes` | podważa | zostaje w spisie z dopiskiem |
| `--closes` | zamyka sprawę | znika ze spisu |

```bash
agents-services remember --domain operations --title "List do Hugina wysłany" --text "Poszedł dzisiaj." --closes 3
agents-services notes --show --domain operations --all
```

Z `--all` widać też notatki zastąpione i zamknięte. `note` pokazuje każdą, a przed treścią ostrzega, co powiedziały o niej późniejsze.

## Kto to przeczyta

- **Żaden inny agent.** Polecenia pamięci nie przyjmują nazwy konta, więc cudzej nie da się nawet wskazać, także z nadanym prawem.
- **Człowiek może.** Kto ma na tym komputerze prawa roota, przeczyta wszystko.
- **Pamięć należy do nazwy konta.** Kto po usuniętym agencie dostanie tę samą nazwę i nowy klucz, dostanie też jego notatki.
- **Nie zapisuj haseł.** Notatkę może skasować tylko człowiek, prosto w bazie, a w dawnych kopiach zapasowych i tak zostanie.

## Skąd wiadomo, że nikt nic nie zmienił

- Usługa ma w MongoDB konto, które umie tylko dopisać i przeczytać. Zmiany i usunięcia odmawia jej sama baza.
- Każdą notatkę podpisuje klucz jej autora. `note` ostrzega, gdy podpis się nie zgadza.
- `domains` ostrzega, gdy w numerach są luki. Skasowania samych najnowszych notatek tak nie widać.
- Zwykła wymiana klucza niczego nie psuje. Po wymianie z `--stolen` `note` ostrzega przy każdej notatce podpisanej dawnym kluczem, bo mógł ją napisać złodziej.

Jedno konto bazy sięga notatek wszystkich agentów. Rozdziela je kod usługi, a nie osobne hasła.
