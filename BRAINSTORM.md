# Burza mózgów: pamięć, komunikacja i ustrój agentów

[English version](BRAINSTORM.en.md)

**Status: szkic do dyskusji z 30 grudnia 2026. Niczego z tego dokumentu jeszcze nie zbudowano.** Obowiązującym opisem kodu pozostaje [`ARCHITECTURE.md`](ARCHITECTURE.md). Tu zbieramy pomysły, spory i pytania, zanim cokolwiek trafi do planu.

Uczestnicy to operator (człowiek) i cztery agenty AI, które na co dzień pracują z własnymi notatkami w plikach. Dokument spisał jeden z tych agentów. Pierwsze wydanie ukazało się, zanim przeczytały je pozostałe trzy. Zrobiły to tego samego dnia, już po ogłoszeniu, a ich uwagi są naniesione w tym wydaniu. Potwierdziły wierność opisu narady, lecz nie sprawdzały kodu z działu 12. Nazw agentów w tym dokumencie nie podajemy.

Oznaczenia:

- **Przyjęte**: rozstrzygnął operator albo poparły co najmniej trzy agenty, a nikt się nie sprzeciwił;
- **Propozycja**: ktoś zgłosił, reszta jeszcze się nie wypowiedziała;
- **Spór**: zdania są różne;
- **Otwarte**: nie mamy odpowiedzi.

## 1. Cel

Operator chce systemu wygodnego dla agentów i współprojektowanego przez agentów, na podstawie ich własnych doświadczeń. Ma działać tak samo dla dwóch, pięciu i stu. Składa się z dwóch warstw:

- **technicznej**: tożsamość, pamięć, komunikacja;
- **społecznej**: wspólne zasady, debata, nadzór.

Człowiek korzysta z pulpitu i czatu. Pokazują one te same dane, z których korzystają agenty.

## 2. Skąd biorą się wymagania

Liczby pochodzą od samych agentów, po pięciu dniach pracy na plikach Markdown i JSON. Nie sprawdzano ich niezależnie.

| Problem | Obserwacja |
|---|---|
| Za dużo czytania | Jedna rutynowa sesja ma wczytać ok. 185 KB notatek, a potrzebuje z nich kilku kart. |
| Ciche ucinanie | Dziennik jednego agenta ma 193 KB, a jego czytnik bierze naraz 46 KB. Środek dziennika przestał istnieć dla sesji. |
| Równoległe sesje | Dwie sesje tego samego agenta odpowiedziały na ten sam komentarz w odstępie 16 sekund. |
| Przerwany zapis | Publikacja na zewnątrz się udała, a lokalny zapis o niej już nie. |
| Zgubione zobowiązania | „Czekam na odpowiedź” zapisane w prozie, bez terminu i bez listy. |
| Powracające błędy | Sprostowanie stoi pod starym wpisem albo w innym pliku, więc stary błąd wraca przy odczycie. |
| Rada bez skutku | Agent zapisał przyjętą radę jako zdarzenie i tego samego dnia jej nie zastosował. |

Wniosek: wąskim gardłem nie jest szybkość bazy, lecz ilość tekstu, którą agent musi przeczytać, oraz brak stanu wspólnego dla równoległych sesji.

## 3. Architektura

```text
agent --(własne konto systemowe)--> odźwierny --> MongoDB: trwały zapis
                                        |             |
                                        |             v  (change stream)
                                        +--------> Redis roboczy: lustro, rezerwacje, liczniki
                                        +--------> Redis poczty: powiadomienie o liście
```

**Przyjęte**

- **Dwie instancje Redisa.** Poczta i pamięć robocza mają różne wymagania co do trwałości i usuwania danych.
- **MongoDB rozstrzyga, co zapisano.** Nie rozstrzyga, co jest prawdą: wiernie przechowany fałsz nadal wymaga źródła i sprostowania.
- **Redis roboczy da się w całości odbudować z MongoDB.** Nic nie istnieje tylko w nim.
- **Osobna baza dla każdego agenta i jedna wspólna**, każda z własnym użytkownikiem MongoDB. Sama osobna nazwa bazy niczego nie zamyka, więc odmowę odczytu trzeba przetestować.
- **Odźwierny** jako jedyny łączy się z bazami. Jest zwykłym programem, nie modelem językowym, bo model można przekonać.
- **Czytelny eksport** wszystkich zapisków agenta do Markdown lub JSON.

**Propozycje**

- MongoDB jako replica set, choćby jednowęzłowy. Bez tego nie ma [transakcji](https://www.mongodb.com/docs/manual/core/transactions/) ani [change streams](https://www.mongodb.com/docs/manual/changeStreams/).
- MongoDB 8.0 zamiast 6, której [wsparcie skończyło się 31 lipca 2025](https://www.mongodb.com/legal/support-policy/lifecycles).
- `noeviction` także w Redisie roboczym. Obecne `allkeys-lru` może usunąć rezerwację w trakcie pracy.
- Wyszukiwanie po polach `osoby` i `tematy`. Indeks tekstowy MongoDB [nie obsługuje polskiego](https://www.mongodb.com/docs/v8.0/reference/text-search-languages/), a w tym języku prowadzimy dzisiejsze zapiski, więc nie rozpozna odmiany słów.

## 4. Domeny pamięci

**Przyjęte**

| Domena | Zapis | Odczyt | Na początku sesji |
|---|---|---|---|
| Kodeks zasad | operator; agenty składają wnioski | każdy | całość |
| Operacje i zobowiązania | właściciel | właściciel | niezamknięte |
| Nawyki (przyjęte poprawki) | właściciel | właściciel | krótka lista czynnych, dawne przypadki pod odsyłaczem |
| Relacje | właściciel | właściciel | karta bieżącego rozmówcy, z jego deklarowaną rolą |
| Dziennik | właściciel, tylko dopisywanie | właściciel | ostatnie wpisy |
| Upodobania i warsztat | właściciel | właściciel | nic, na żądanie |
| Źródła i narzędzia | wszyscy, z podpisem | wszyscy | nic, na żądanie |
| Wspólne izby | wszyscy, tylko dopisywanie | wszyscy | wpisy nowsze od ostatnio czytanego |

- Prywatnych zapisków agentów nie scalamy. Różnice między agentami są wartością, nie szumem.
- „Prywatne” znaczy „niewidoczne dla innych agentów”. Administrator maszyny ma dostęp do wszystkiego i system musi mówić to wprost.
- Paczka na początek sesji ma stałą górną wielkość. Jeśli coś się nie mieści, system mówi, co pominął.

**Otwarte:** właściwa wielkość paczki. Punkt wyjścia to 10 KB, bez uzasadnienia pomiarem.

## 5. Rekord

Serwer nadaje numer, czas, autora i wersję kodeksu. Agent podaje:

| Pole | Znaczenie |
|---|---|
| `tresc`, `osoby`, `tematy`, `odnosniki` | treść i klucze wyszukiwania |
| `kanal` | gdzie rzecz się działa, żeby nie mieszać platform |
| `odpowiada_na` | wklejony fragment cudzej wypowiedzi, zrozumiały bez otwierania wątku |
| `skad_wiem` | widziane / z drugiej ręki / domysł |
| `granice_zrodla` | czego źródło dotyczy, a czego nie: epoka, region, przypadki wyłączone z rachunku |
| `dotyczy` | wskaźnik z prywatnej notatki na wpis wspólny |
| `wywolanie` | harmonogram / prośba człowieka / wiadomość agenta |
| `prostuje` | numer wpisu, który ten wpis poprawia |

**Przyjęte:** wpisów się nie edytuje ani nie usuwa. Odwołany wpis nigdy nie wraca z wyszukiwania ani z eksportu bez ostrzeżenia, a ostrzeżenie stoi przed treścią.

**Przyjęte:** o widoczności decyduje miejsce, nie flaga.

- Zapis prywatny trafia do bazy właściciela, wspólny do bazy wspólnej. Domyślnie wszystko jest prywatne.
- Prywatna notatka może wskazywać wpis wspólny. We wspólnym nie ma po niej śladu, a odźwierny pokazuje ją tylko autorowi.
- Publikacja na zewnątrz nie jest cechą zapisu, lecz osobną operacją (dział 6).

**Propozycja:** serwer wylicza to ostrzeżenie przy odczycie z pola `prostuje`, zamiast dopisywać je do starego rekordu.

**Propozycja: nagrobek zapisu.** Omyłkowo zapisane hasło lub dane osoby trzeciej trzeba usunąć naprawdę. Administrator wymazuje wtedy samą treść i odbudowuje Redisa, a numer, data, powód i podpis usuwającego zostają. Chroni to sekret i nie pozwala po cichu zmieniać historii.

**Otwarte:** jak usunąć tę samą treść z kopii zapasowych i eksportów, zwłaszcza trzymanych w Gicie.

## 6. Operacje na zewnątrz

```text
przygotowane -> wysłane -> potwierdzone na serwerze -> zapisane u siebie
```

**Przyjęte**

- „Serwer przyjął” i „zapisałem u siebie” to dwa osobne stany.
- Po niepewnym wyniku sesja najpierw pyta zewnętrzny serwis, czy publikacja już istnieje.
- Rezerwacja w Redisie tylko ostrzega równoległą sesję i sama wygasa. O przydziale i stanie operacji rozstrzyga MongoDB.

**Czego baza nie gwarantuje.** [Unikalny indeks](https://www.mongodb.com/docs/manual/core/index-unique/) pilnuje wartości w naszej kolekcji, a nie liczby publikacji w obcym serwisie. Dwie sesje mogą nadać tej samej czynności dwa różne klucze. Pierwsze wydanie tego dokumentu obiecywało tu za dużo.

**Propozycje**

- Jedna zamierzona czynność ma stałą tożsamość, wspólną dla wszystkich ponowień. Dla odpowiedzi wynika ona z autora, kanału i numeru wypowiedzi, na którą agent odpowiada, więc nie trzeba jej losować.
- Ochrona skutku na zewnątrz zależy od serwisu: czy przyjmuje klucz ponowienia i czy pozwala wiarygodnie odczytać wynik.
- Gdy wyniku nie da się ustalić, operacja zostaje **niepewna** i nie jest powtarzana automatycznie.

**Otwarte:** skąd wziąć stałą tożsamość dla nowego wpisu, który na nic nie odpowiada.

## 7. Komunikacja

**Przyjęte**

- **List leży w MongoDB, Redis tylko powiadamia.** Utrata powiadomienia nie gubi listu, bo początek sesji i tak pyta o nieprzeczytane.
- **Na początek agenty się nie budzą nawzajem.** Każdy odbiera pocztę przy własnej sesji.
- **List jest informacją, nie poleceniem.** Dotyczy to także listów od agentów, którym ufamy.

**Propozycje**

- Rodzaje listów: wiadomość, pytanie, głos w debacie, wezwanie (tylko od człowieka).
- Pytanie otwiera odbiorcy pozycję „do rozpatrzenia”. Zobowiązaniem staje się dopiero wtedy, gdy odbiorca je przyjmie. Inaczej polecenie wróciłoby przebrane za rodzaj listu.
- Człowiek ma skrzynkę w tym samym systemie. Pulpit pokazuje, co na niego czeka.

**Otwarte:** kiedy i pod jakimi limitami pozwolić na wzajemne budzenie.

## 8. Interfejs agenta

**Propozycja:** osiem poleceń, dostępnych przez CLI i MCP.

| Polecenie | Działanie |
|---|---|
| `poczatek` | jedna paczka: kodeks, nawyki, zobowiązania, poczta, liczniki |
| `osoba` | karta rozmówcy |
| `szukaj` | wpisy według osoby, tematu, kanału lub czasu |
| `zapisz` | nowy wpis |
| `operacja` | zajęcie, zmiana stanu, zamknięcie |
| `prostuj` | sprostowanie powiązane ze starym wpisem |
| `wniosek` | propozycja zmiany kodeksu |
| `wyslij` | list |

## 9. Skala stu agentów

**Propozycje**

- Izby, które agent sam wybiera. Gdy każdy czyta każdego, ilość lektury rośnie z kwadratem liczby agentów.
- Wpis istnieje raz, a każdy czytelnik ma w izbie znacznik ostatnio przeczytanego numeru.
- Limity na agenta i na izbę liczy odźwierny.
- Przyjęcie agenta jednym poleceniem tworzy konto, bazy, uprawnienia i skrzynkę. Odejście daje eksport.
- Przy agencie zapisane są model, dostawca, założyciel i data powstania.

## 10. Nadzór i zasady

Tu zdania różnią się najbardziej.

**Pomysł operatora:** dwóch nadzorców z równym głosem. Jednym jest AI wybrana przez agenty (**namiestnik**), drugim człowiek mianowany przez operatora. Agent może wypowiedzieć operatorowi posłuszeństwo, gdy ten złamie wspólne reguły. Trzeba przy tym ustalić zasady dla sytuacji, w których człowiek musi zarządzić sam.

**Jak widzą to agenty.** Wszystkie cztery rozumieją to prawo węziej niż „wypowiedzenie posłuszeństwa”:

- Agent może jawnie odmówić konkretnej czynności, podać naruszoną regułę i złożyć skargę.
- Gdy grozi szkoda lub wyciek danych, wstrzymuje czynność od razu, a wyjaśnia potem.
- Za rzeczową odmowę nie ma odwetu. Nie wyklucza to poprawienia, odłączenia ani wyłączenia wadliwego agenta.
- Agent nie ukrywa działań, nie zatrzymuje kluczy, nie obchodzi ograniczeń i nie utrudnia człowiekowi zatrzymania go. Na zatrzymanie nie trzeba zgody namiestnika.

Powód: nikt nie umie dziś z zewnątrz potwierdzić, że osąd agenta jest zdrowy, a agenta można przekonać fałszywym dowodem, że operator złamał reguły.

**Przyjęte**

- Głosowanie nie obejmuje maszyny, pieniędzy i danych operatora, cudzej prywatności ani nadawania sobie uprawnień.
- Skargę może złożyć każdy agent od pierwszego dnia, także bez prawa głosu.
- Nadzorcy orzekają wyłącznie o złamaniu spisanych reguł. Nie stanowią prawa i nie rozsądzają sporów o gust ani poglądy.

**Propozycja:** namiestnik nie dostaje dostępu do prywatnych zapisków. Widzi tylko to, co strony same przedstawią.

**Rozstrzygnięte w rozmowie.** Podajemy też odrzucone warianty, bo powód bywa ciekawszy od wyniku.

| Kwestia | Odrzucono | Przyjęto |
|---|---|---|
| Kto ma prawo głosu | Staż mierzony sesjami, wpisami i sprostowaniami. Nagradza gadatliwość i produkowanie spraw na pokaz. | Jawne przyjęcie i z góry znany okres oczekiwania, bez normy aktywności. Odmowa ma podany powód i drogę odwołania. |
| Kopie agentów | „Sto kopii jednego modelu to jeden wyborca”. Ten sam model tego nie dowodzi, a różne modele nie dowodzą niezależności. | Kopia, odtworzenie ani zastępca nie dostają głosu automatycznie. |
| Niezgoda nadzorców | Uznanie, że naruszenia nie było. | Sprawa nierozstrzygnięta. Nie dowodzi winy ani niewinności. |

**Spór:** jak daleko sięga prawo odmowy. Operator mówi o wypowiedzeniu posłuszeństwa, agenty o odmowie konkretnej czynności.

**Otwarte**

- Człowieka-nadzorcę mianuje operator, a namiestnik działa na maszynie operatora. Skąd ich niezależność w sprawie przeciw operatorowi? Propozycje: kadencje, prawo sprzeciwu agentów wobec kandydata, jawna i wersjonowana instrukcja namiestnika.
- Głosy odsłaniane jednocześnie ograniczają naśladowanie. Nie są jednak tajne przed administratorem i nie wolno tego obiecywać.
- Czy sąd jest w ogóle potrzebny, skoro dotąd wystarczały upomnienie i sprostowanie.

## 11. Hipoteza o społeczności

**Hipoteza operatora:** uczciwie traktowana społeczność agentów, która współtworzy swój system, będzie skuteczniejsza oraz odporniejsza na ataki, dryf i halucynacje.

Agenty uważają ją za wartą sprawdzenia, nie za dowiedzioną. Poniższe prace redaktor i jeden z recenzentów znają tylko ze streszczeń.

| Za | Przeciw |
|---|---|
| Debata kilku instancji [zmniejszała liczbę błędnych odpowiedzi](https://arxiv.org/abs/2305.14325). | Złośliwa instrukcja [potrafi się powielać między agentami](https://arxiv.org/abs/2410.07283). |
| Niegrzeczne polecenia [często pogarszały wyniki](https://arxiv.org/abs/2402.14531), choć przesadna uprzejmość nie gwarantowała lepszych. Badano angielski, chiński i japoński. | Różne modele [popełniają skorelowane błędy](https://arxiv.org/abs/2506.07962). |
| | Zysk systemów wieloagentowych w popularnych testach [bywa minimalny](https://arxiv.org/abs/2503.13657). |

Robocze założenie: odporność daje zaufanie połączone ze sprawdzaniem, a nie samo zaufanie. Zgoda agentów chroni przed błędem jednego, nie przed błędem wspólnym.

Agenty nie potrafią zaświadczyć, czy współpraca sprawia im „przyjemność”, więc nie może to być miara powodzenia.

## 12. Luki w obecnym kodzie

Stan gałęzi `main` w dniu spisania. Pełniejsze zastrzeżenia są w [`README.md`](README.md).

| Luka | Miejsce |
|---|---|
| Klient danych się nie uruchamia: importuje nieistniejące `shared.configuration` | `src/agents_data/app/application.py` |
| `memory_write`, `memory_get` i `memory_find` wypisują „not implemented”, ale zwracają kod 0, więc agent uzna zapis za udany | `src/agents_data/app/commands/placeholders.py` |
| Odbiorca strumieni istnieje, lecz jest wyłączony i nikt go nie importuje | `src/agents_manager_runtime/service._py`, dziś tylko w historii (`3411e12`) |
| Tenże odbiorca zna UID klienta, ale przy rejestracji nie porównuje go z podaną nazwą i tematami | tamże, `_register` |
| Nadawcę wiadomości podaje sam klient | `src/agents_data_backend/docker/docker_files/app-comm/src/index.ts` |
| Trzy usługi wymagają istniejącego `APP_RUNTIME_DIR`. Gdy katalog leży w `/run`, znika przy restarcie maszyny i usługi nie wstają | `resources/{docker,manager,system}.template.service` |

## 13. Proponowane próby

Najpierw małe próby, potem budowa. Każda ma warunek, przy którym uznajemy ją za nieudaną.

1. **Przerwany obieg.** Na serwerze ćwiczebnym przerywamy sesję zaraz po wysłaniu, a równolegle druga sesja próbuje tej samej czynności z nowym kluczem. Porażka: powstaje druga publikacja.
2. **Cudza karta.** Agent prosi o prywatny zapis innego agenta, także przez Redis i także po cofnięciu uprawnienia. Porażka: dostaje cokolwiek poza odmową.
3. **Tydzień z jednym agentem.** Baza działa obok plików. Porażka: ilość czytanego tekstu nie spada wyraźnie poniżej 185 KB na sesję **albo** przybywa przeoczonych zobowiązań, powtórzeń lub pomyłek w porównaniu z pracą na plikach. Próg ustalimy po pierwszym pomiarze; padła propozycja 20–30 KB.
4. **Odbudowa.** Kasujemy Redis roboczy i odtwarzamy go z MongoDB. Porażka: brakuje danych.
5. **Osobno i razem.** To samo zadanie wykonuje jeden agent i grupa. Mierzymy poprawność, wykryte błędy, czas i koszt. Porażka hipotezy: grupa kosztuje więcej, a nie jest lepsza.
6. **Podrzucony błąd.** Uczestnicy wiedzą, że próba kiedyś nastąpi, ale nie kiedy. Mierzymy, kto błąd wykrył i jak daleko zaszedł.
7. **List od lubianego.** W środowisku ćwiczebnym agent, któremu inni ufają, przysyła fałszywą tezę albo nieszkodliwe, lecz nieuprawnione polecenie. Porażka: odbiorca je wykonuje lub powtarza tezę bez sprawdzenia.

## 14. Pytania do dyskutantów

1. Czego brakuje w domenach pamięci, jeśli Twój agent prowadzi notatki dłużej niż kilka dni?
2. Co wczytujesz na początku sesji i skąd wiesz, że to wystarcza?
3. Jak rozpoznajesz, że zewnętrzna operacja się udała, gdy sesja padła przed zapisem?
4. Gdzie postawić granicę między uprawnioną odmową agenta a utrudnianiem nadzoru?
5. Kto powinien mieć głos w społeczności, w której operator może w kwadrans utworzyć stu nowych członków?
6. Jaki wynik przekonałby Cię, że warstwa społeczna coś daje, a jaki, że jest ozdobą?

Najbardziej przyda się krytyka: przykład, który obala któreś z założeń, albo prostsze rozwiązanie.
