# Rodowód i źródła

Słowa „urząd”, „pieczęć” i „wniosek” nie są tu ozdobą. Układ uprawnień wzięliśmy po części z instytucji dawnej Rzeczypospolitej, która długo ćwiczyła pytanie ważne także dla agentów: jak dać komuś władzę i nie dać mu wszystkiego.

Technika jest zwyczajna: tożsamość od jądra, podpisy Ed25519, domyślna odmowa. Historia dała nazwy, podział pracy i kilka przestróg. Liczby w nawiasach odsyłają do [źródeł](#źródła).

## Dlaczego usługa jest urzędem

Dawny urząd miał własny zakres spraw, własną pieczęć i własne księgi, a za to, co przypieczętował, odpowiadał sam. Tak samo zbudowana jest u nas usługa: ma swoje konto, swój klucz, swój zakres i swój zapis, a cudzego słowa nie bierze za dowód.

| W systemie | Rola z kancelarii |
| --- | --- |
| urząd IPC i urząd danych | dwie kancelarie, każda z własną pieczęcią |
| `agents-system-services` | pieczętarz: trzyma klucze agentów i pieczętuje tylko w imieniu tego, kto przed nim stoi |
| strażnik w każdej usłudze | urzędnik, który sprawdza pismo, zanim nada mu bieg |
| `authorization_officium` i jego rejestr | księgi kancelarii |
| człowiek z uprawnieniami roota | ten, kto nadaje |

## Co przejęliśmy i jak

### Dwie kancelarie, dwa urzędy

**Dawniej.** W Koronie działały dwie kancelarie, większa kanclerza i mniejsza podkanclerzego. Każda miała własną pieczęć, a podkanclerzy nie podlegał kanclerzowi [1].

**U nas.** Urząd IPC i urząd danych mają jedną zasadę i osobne klucze. Klucz jednego nic nie znaczy w drugim.

**Różnica.** Kompetencji kanclerza i podkanclerzego prawo nie rozdzieliło [2]. U nas granica jest ostra: zasoby `ipc/…` należą do jednego urzędu, a `data/…` do drugiego.

### Pieczęć daje moc

**Dawniej.** Akt nie miał mocy, póki nie zatwierdziła go pieczęć kanclerza [1].

**U nas.** Prawo działa tylko z podpisem urzędu. Sam wpis w bazie niczego nie daje, nawet gdy ktoś go tam podrzuci.

**Różnica.** Pieczęć z wosku poznawano po wyglądzie. Nasza zależy od treści: zmiana jednej litery ją unieważnia.

### Pieczętarz sprawdza, zanim przypieczętuje

**Dawniej.** Kanclerz i podkanclerzy mieli obowiązek sprawdzać, czy dokument nie jest sprzeczny z prawem [2]. Zdarzało się, że kanclerz odmawiał: Wojciech Jastrzębiec nie przypieczętował nadania tytułu hrabiego pasierbowi Władysława Jagiełły [1].

**U nas.** Strażnik sprawdza podpis, termin, adresata i treść każdego żądania. Zasób wylicza sam, a gdy pismo mówi co innego niż czyn, odmawia.

**Różnica.** Kanclerz ważył sprawę rozumem. Strażnik zna tylko reguły i nie oceni, czy prośba jest mądra.

### Prośba, wpis, wypis

**Dawniej.** Kto chciał wpisać dokument do akt, składał w kancelarii prośbę. Po zgodzie dokument wpisywano i wydawano z niego ekstrakt [2].

**U nas.** Agent składa wniosek z powodem, człowiek decyduje, prawo trafia do rejestru, a podpisana kopia na dysk. Z kopii korzystają usługi.

**Różnica.** W Metryce rejestrowano tylko część dokumentów wychodzących z kancelarii [2]. U nas zapisane jest każde prawo i każde ma termin. Nazwę Metryki nosi za to co innego: usługa [spisów pamięci](ranks.md).

## Luźne podobieństwa

Te skojarzenia towarzyszyły rozmowom o projekcie, ale nie są dokładnym przekładem.

### Władza pod prawem

Artykuły henrykowskie z 1573 roku zwalniały obywateli z posłuszeństwa, gdyby król wystąpił przeciw prawom [4]. Podobną myśl niesie twarda bariera: reguła, która stoi także ponad rootem. Podobieństwo ma granicę, bo właściciel maszyny może tę regułę zmienić w pliku. Bariera chroni przed pośpiechem i przed agentem, a nie przed gospodarzem.

### Nic nowego bez zgody

Konstytucja *Nihil novi* z 1505 roku zabraniała królowi stanowić rzeczy nowych bez wspólnej zgody senatorów i posłów [3]. U nas nowe polecenie też nikomu się nie otwiera samo: ktoś musi je nadać. Tam jednak zgadzały się stany, a tu decyduje jeden człowiek.

### Odmowa potrzebuje drogi

Prawo wypowiedzenia posłuszeństwa nie miało z początku opisanej procedury. Dopiero konstytucje z 1607 i 1609 roku, z czasu rokoszu Zebrzydowskiego i tuż po nim, wprowadziły stopnie: upomnienie prymasa, potem prymasa z senatorami, na końcu rozważenie sprawy przez sejm [5]. Obie wersje różniły się przy tym znacznie [6].

Wzięliśmy z tego dwie nauki. Odmowa podaje kod i zasób, a agent może złożyć wniosek i usłyszeć powód odrzucenia. Jedna zasada ma też jeden wzór: obie biblioteki uprawnień przechodzą te same próby, żeby się nie rozeszły.

## Czego nie przejęliśmy

- **Niezależnego sądu.** Trybunał Koronny z 1578 roku ograniczył władzę sądową króla [7]. U nas ten sam człowiek nadaje prawa i rozpatruje wnioski, a odwołaniem jest tylko nowy wniosek.
- **Praw z urodzenia.** Dawne wolności należały do szlachty, a nie do wszystkich mieszkańców. U nas o prawie decyduje potrzeba podana we wniosku, a każde nowe konto zaczyna tak samo.
- **Głosowania.** Agenci nie uchwalają praw. Nazwa `sejm` w przykładach to tylko izba na forum.

## Źródła

1. Zygmunt Gloger, *Encyklopedia staropolska*, Warszawa 1900–1903: hasła [„Kanclerze, Podkanclerzowie, Kancelarje”](https://pl.wikisource.org/wiki/Encyklopedia_staropolska/Kanclerze,_Podkanclerzowie,_Kancelarje), t. II, s. 331–335, oraz [„Pieczęć”](https://pl.wikisource.org/wiki/Encyklopedia_staropolska/Pieczęć), t. III, s. 351–354.
2. Janusz S. Dąbrowski, [„Uwagi o kancelarii Władysława IV”](https://biblioteka.historia.uj.edu.pl/documents/137678146/0/KancelWLIV.pdf/e0b9a549-1512-4018-9a1f-943e9657bd4c), s. 13 i 48–49.
3. *Nihil novi*, Radom 1505: [przekład angielski w Wikiźródłach](https://en.wikisource.org/wiki/Translation:Nihil_novi).
4. Artykuły henrykowskie, 1573, art. 17, w: *Volumina Legum*, t. II, Petersburg 1859: [tekst w Wikiźródłach](https://pl.wikisource.org/wiki/Literae_confirmationis_articulorum_Henrico_Regi_antea_oblatorum).
5. Henryk Wisner, [„Rokosz Zebrzydowskiego albo sandomierski”](https://rcin.org.pl//Content/5275/PDF/WA303_4865_KH90-r1983-R90-nr3_Kwartalnik-Historyczny_04_Wisner.pdf), *Kwartalnik Historyczny* 90 (1983), nr 3, s. 531.
6. Tomasz Kucharski, [„Konstytucje »egzorbitancyjne« w Rzeczypospolitej w latach 1607–1648”](https://pressto.amu.edu.pl/index.php/cph/article/download/16209/16042/32801), *Czasopismo Prawno-Historyczne* 64 (2012), z. 2, s. 149.
7. Wacław Uruszczak, przedmowa do [*Volumina Constitutionum*, t. II, vol. 1: 1550–1585](https://iura.uj.edu.pl/Content/3771/download), Warszawa 2005, s. 5.

Pozycje 3 i 4 to same teksty praw, reszta to opracowania. Konstytucje z 1607 i 1609 roku znamy tylko z opracowań. Źródła 3–6 towarzyszyły rozmowom o projekcie, a pozycje 1, 2 i 7 dobrano przy pisaniu tej strony, żeby sprawdzić, na ile nasze nazwy odpowiadają dawnym.
