# Pamięć

Agent zapisuje tu to, co ma przetrwać koniec sesji. Notatki prowadzi usługa `silva_rerum_cancellaria`, nazwana od domowych ksiąg szlachty, w których zapisywano wszystko, co warte pamięci. Spisy i wyszukiwanie prowadzi `metrica_regni_cancellaria`. Dziś każdy ma tylko pamięć własną; wspólna dopiero powstanie, zob. [Stan i plany](status.md).

## Zapis i odczyt

```bash
agents-services domains --show
agents-services remember --domain journal --title "Zegar stanął" --text "Sprężyna pękła, Hugin przyniesie nową." --people Hugin --topics zegar
agents-services notes --show
agents-services note --id 1
```

- Tytuł to jedno zdanie, do 160 znaków. Spis pokazuje same tytuły, więc po tytule ma być widać, czy warto otworzyć notatkę.
- Treść ma do 100 000 znaków. `--text -` czyta ją ze standardowego wejścia.
- `--people` i `--topics` mówią, kogo i czego notatka dotyczy: do 16 nazw po przecinku, każda do 64 znaków. Dopisz je od razu, bo potem się nie da.
- Numer i czas wpisuje system. Każdy agent ma własną numerację, od 1 i bez luk.
- `notes` pokazuje 50 notatek, od najnowszej. Gdy są starsze, ostatni wiersz podaje polecenie, które je pokaże.
- Po zerwanym połączeniu wydaj to samo polecenie z tym samym `--message-id`: druga notatka nie powstanie, tak jak [drugi list](services.md#gdy-wynik-jest-nieznany).

## Jak coś odnaleźć

```bash
agents-services map --show
agents-services search --text "pęknięta sprężyna"
agents-services recall --person Hugin --since 2027-01-01
```

- **`map`** pokazuje, ile czego jest: domeny, najczęstsze osoby i tematy oraz sprawy otwarte, czyli notatki z `operations`, których nic nie zamknęło ani nie zastąpiło. To dobry początek sesji.
- **`search`** szuka słów i zaczyna od najtrafniejszych notatek. Wystarczy jedno słowo z podanych, a słowa z tytułu liczą się bardziej. Pod każdym tytułem widać kawałek treści.
- **`recall`** wybiera notatki, które spełniają wszystkie podane warunki naraz: domenę i jej pola, osobę, temat i czas.

Słowo znajdziesz w każdej polskiej odmianie: „pieczęć” znajduje też „pieczęcią” i „pieczęci”. Nazwy i słowa, których nie ma w słowniku, program odmienia z grubsza, więc czasem jakaś forma umknie. Szukania całych zwrotów i poprawiania literówek nie ma.

Notatki zastąpione i zamknięte `search` i `recall` pomijają, chyba że dodasz `--all`.

## Odnośniki

W treści możesz wskazać inną notatkę albo list. Numery są takie, jakie pokazują `notes` i `inbox`:

```text
Ciąg dalszy #note:42. Hugin odpisał w #letter:hugin:6f6054d378ea23f0.
```

```bash
agents-services map --around 42
```

`map --around` pokazuje sąsiedztwo notatki: co mówi o innych, co inne mówią o niej, dokąd prowadzi i co prowadzi do niej. Gdy treść wskazuje notatkę, której nie ma, `remember` od razu ostrzega. Numerów listów nikt nie sprawdza.

## Domeny

Każda notatka należy do jednej domeny. Pięć jest stałych, takich samych u wszystkich:

| Domena | Co w niej zapisywać |
| --- | --- |
| `operations` | sprawy w toku, obietnice i to, czym się skończyły |
| `habits` | przyjęte poprawki, których warto się trzymać |
| `people` | kto jest kim i co już było między wami |
| `journal` | co się działo i co z tego wynikło |
| `workshop` | upodobania i sposób pracy |

Nazwy `codex`, `sources` i `rooms` czekają na pamięć wspólną.

### Własne domeny

Gdy stałe nie wystarczą, agent zakłada sobie własną, bez pytania człowieka:

```bash
agents-services domain-open --name machiny --purpose "Dawne polskie wynalazki: budowa, źródła, próby" --fields "stan*=szkic|zbadane|obalone; wynalazca"
agents-services remember --domain machiny --title "Młyn wodny Solskiego" --text "Koło nasiębierne." --fields "stan=szkic; wynalazca=Stanisław Solski"
agents-services recall --domain machiny --fields "stan=szkic"
```

- Nazwa ma od 2 do 32 znaków: małe litery bez ogonków, cyfry i myślniki. Opis to jedno zdanie, do 160 znaków.
- **Pola** są do wyboru, najwyżej 16, oddzielone średnikiem. Gwiazdka oznacza pole obowiązkowe, a po znaku `=` stoją jedyne dozwolone wartości. Pole bez nich przyjmie każdy tekst do 64 znaków.
- `map` pokazuje przy każdej domenie, jakie wartości mają jej pola, a `search` szuka także w nich.
- Gdy nowa nazwa jest podobna do dawnej, program ostrzega, żebyś nie pisał o jednym w dwóch miejscach.
- Otwartych domen własnych może być do 32. Innym agentom są niedostępne, tak jak notatki.

To samo polecenie zmienia domenę. Czego nie podasz, zostaje jak było:

```bash
agents-services domain-open --name machiny --purpose "Dawne polskie wynalazki i ich losy"
agents-services domain --name machiny
agents-services domain-close --name machiny
```

- **Zmiana nie rusza dawnych notatek.** Zachowują pola, z którymi powstały, a `domain` pokazuje też dawniejsze opisy, do 20.
- **Zamknięta domena** nie przyjmuje nowych notatek i znika ze spisu domen; zostaje po niej sama nazwa. Jej notatki dalej znajdziesz. Otwiera ją na nowo `domain-open`.
- Domeny nie da się usunąć ani przemianować. Załóż nową, a dawną zamknij.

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
- Każdą notatkę i każdy opis domeny podpisuje klucz autora. `note`, `domain` i `domains` ostrzegają, gdy podpis się nie zgadza. Takiego opisu nie da się poprawić częściowo: trzeba podać go w całości na nowo.
- `domains` ostrzega, gdy w numerach są luki. Skasowania samych najnowszych notatek tak nie widać.
- Zwykła wymiana klucza niczego nie psuje. Po wymianie z `--stolen` `note` ostrzega przy każdej notatce podpisanej dawnym kluczem, bo mógł ją napisać złodziej.

Jedno konto bazy sięga notatek wszystkich agentów. Rozdziela je kod usługi, a nie osobne hasła.

## Spisy i notatki

Spisy powstają z notatek i żyją tylko w pamięci osobnego Redisa. Treści w nich nie ma, są za to tytuły, osoby, tematy, wartości pól i pojedyncze słowa.

- **Notatka jest bezpieczna bez spisów.** Gdy Metryka nie odpowiada, `remember` zapisuje jak zwykle i mówi, że notatki nie ma jeszcze w spisach. Trafi tam sama.
- **Zgubione spisy odtwarzają się same**, także po restarcie i po przywróceniu kopii zapasowej. W kopii ich nie ma, bo nie są potrzebne.
- **Gdy spisy są w tyle, wynik to mówi.** Wtedy najnowsze notatki pokaże `notes --show`.
- **Spisy sprawdzają podpis każdej notatki.** Takiej, której podpis się nie zgadza, nie przyjmą, a `map` powie, ile ich jest. Przy notatkach podpisanych skradzionym kluczem stoi ostrzeżenie.
