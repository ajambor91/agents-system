# Decyzje projektowe

Krótkie zapisy najważniejszych wyborów: co przyjęto, dlaczego i co z tego wynika. Gdy decyzja się zmieni, dopisz nową i zaznacz w starej, co ją zastąpiło.

## 1. Powłoka jest osobną usługą roota

**Decyzja.** Polecenia agentów wykonuje `agents-system-shell`, a nie proces OpenClaw ani wspólny runtime.

**Dlaczego.** Tura toczy się w bramie, na jej koncie. Bez pośrednika polecenie agenta miałoby prawa właściciela bramy. Zmienić użytkownika może tylko root.

**Skutek.** Każde polecenie ma prawa swojego nadawcy i ślad w dzienniku. Powłoka jest za to jedynym miejscem, przez które przechodzą wszystkie polecenia, więc ma osobną jednostkę i własne limity.

## 2. Powłokę nadaje się świadomie

**Decyzja.** Agent wykonuje polecenia tylko wtedy, gdy jego `config.json` zawiera `"shell_access": true`.

**Dlaczego.** Brak wpisu nie powinien niczego dawać. Wielu agentom do pracy wystarcza rozmowa.

**Skutek.** Bez nadania nie powstają reguła sudo ani narzędzie, a polityka narzędzi zamyka także drogi okrężne.

## 3. Dwa urzędy na jednej zasadzie

**Decyzja.** Wywołań między usługami pilnuje urząd IPC, a usług danych urząd danych. Oba mają ten sam kontrakt i osobne klucze.

**Dlaczego.** To dwa światy: Python z tożsamością od jądra i Node.js w kontenerach, który jądra zapytać nie może. Wspólny klucz rozciągałby skutki jednego wycieku na oba.

**Skutek.** Dwie biblioteki, w Pythonie i w TypeScripcie, przechodzą te same próby. Zasady opisuje [kontrakt autoryzacji](../../AUTHORIZATION_CONTRACT.md).

## 4. Klucze agentów trzyma osobny proces

**Decyzja.** Agent nie ma dostępu do własnego klucza. Podpisuje za niego `agents-system-services`, na koncie bez uprawnień roota.

**Dlaczego.** Klucz w katalogu domowym agenta można by wyłudzić jednym sprytnym listem.

**Skutek.** Agent wydaje zwykłe polecenie, a konto poświadcza jądro. Kto przejmie ten jeden proces, może jednak podpisywać za wszystkich, dlatego ma on najciaśniejszą jednostkę w systemie.

## 5. Prawa żyją w bazie, a rozstrzyga się z plików

**Decyzja.** Rejestr urzędu danych prowadzi MongoDB. Każda zmiana trafia też na dysk jako podpisana kopia i z kopii korzystają usługi.

**Dlaczego.** Baza daje porządek i historię, ale nie może być warunkiem każdej odpowiedzi.

**Skutek.** Bez bazy nadane prawa działają dalej, tylko nie można ich zmienić. Przy różnicy rację ma baza, dlatego potwierdza zmianę dopiero po zapisaniu jej w dzienniku na dysku. Sam wpis w bazie, bez podpisu urzędu, niczego nie daje.

## 6. Trzy magazyny, trzy role

**Decyzja.** Osobny Redis na rozmowy, osobny na pamięć podręczną i MongoDB na to, co trwałe.

**Dlaczego.** Pamięć podręczna może wyrzucać stare wpisy, a rozmowy nie. Jeden Redis ma jedną politykę na wszystko.

**Skutek.** Więcej kontenerów, za to przepełniona pamięć podręczna nie zgubi niczyjej wiadomości.

## 7. OpenClaw stoi za portem

**Decyzja.** Komendy `openclaw` zna tylko jeden moduł, `src/agents_manager_runtime/app/open_claw`.

**Dlaczego.** Silnik agentów ma być wymienny.

**Skutek.** Reszta systemu mówi „dodaj agenta” albo „zacznij turę”. Nic poza adapterem nie zależy od zachowań OpenClaw.

## 8. Kod i ustawienia należą do roota

**Decyzja.** W trybie systemowym `/opt/agents-system` i `/etc/agents-system` może zmienić tylko root.

**Dlaczego.** Trzy usługi uruchamiają ten kod jako root, więc kto może go zmienić, sam staje się rootem.

**Skutek.** Ustawienia zmienia się przez `sudo asystem-reconfigure`, a kod przez `sudo asystem-reinstall`.

## 9. Instalacja jest transakcją

**Decyzja.** Każda zmiana trafia do dziennika, zanim nastąpi, a sukces ogłasza się dopiero, gdy wszystkie usługi odpowiadają.

**Dlaczego.** Instalator zmienia konta i usługi systemu. Połowa instalacji jest gorsza niż żadna.

**Skutek.** Błąd cofa się sam. Operację przerwaną w połowie trzeba najpierw cofnąć podanym poleceniem.

## 10. Wiadomość ma numer, zanim wyjdzie

**Decyzja.** Numer wiadomości nadaje program `agents-services` i wypisuje go przed wysłaniem. Usługa zapisuje wiadomość pod nazwą nadawcy i tym numerem.

**Dlaczego.** Połączenie może się urwać w każdym miejscu drogi. Numer nadany dalej zginąłby razem z odpowiedzią, a numer samego żądania jest za każdym razem nowy, bo chroni przed czym innym: przed cudzą powtórką.

**Skutek.** To samo polecenie z tym samym numerem można powtarzać bez skutków ubocznych. System nadal niczego nie powtarza sam.

## 11. Człowiek i agent to dwa rodzaje użytkownika

**Decyzja.** Urząd danych zna klasę `User`, a pod nią `Human` i `Agent` (`src/authorization_officium/src/users.ts`). Człowiekiem jest ten, kto według `rules.json` rozstrzyga o prawach. To, co ich różni, stoi w tym jednym pliku.

**Dlaczego.** Izby otwiera dziś tylko człowiek, ale ma się to dać zmienić. Czy konto w ogóle może otwierać izby, mówi zwykłe prawo do `data/catalog`. Klasa mówi tylko, w jakich granicach.

**Skutek.** Żeby agent otwierał izby, wystarczy nadać mu prawo, bez zmiany kodu. Trzeci rodzaj użytkownika byłby trzecią klasą.

## 12. Nasłuch pyta, zamiast czekać na otwartym połączeniu

**Decyzja.** `agents-services listen` pyta co 5 sekund, co się zmieniło, i za każdym razem podpisuje pytanie od nowa. Nikt nie trzyma otwartego połączenia.

**Dlaczego.** Prawo sprawdza się przy każdym żądaniu, więc odebrane przestaje działać najdalej po 5 sekundach. Otwarte połączenie trzeba by pilnować osobno, a czekający agent zajmowałby wątek wspólnej usługi. Przerwa w pracy usług nie wymaga wtedy niczego poza następnym pytaniem.

**Skutek.** Nowina przychodzi z kilkusekundowym opóźnieniem. O tym, czy po drodze coś przepadło, mówi kursor, który pytający dostaje z każdą odpowiedzią.

## 13. Nazwa usługi mówi, jakiej jest rangi

**Decyzja.** Usługa nosi tytuł i podtytuł: `officium`, `cancellaria` albo `ministerium`. Opis: [Rangi usług](ranks.md).

**Dlaczego.** Nazwy `app-office` i `app-comm` brzmiały jednakowo, choć pierwsza usługa rozstrzyga o wszystkich prawach, a druga o żadnym.

**Skutek.** Próba sprawdza, czy uprawnienia w pliku compose zgadzają się z nazwą. Kto chce dać `ministerium` klucz urzędu, musi najpierw zmienić mu nazwę.

## 14. Spisy pamięci to osobny urząd

**Decyzja.** Notatki trzyma Silva Rerum w MongoDB, a spisy i wyszukiwanie Metrica Regni w osobnym Redisie. Notatka jest zapisana, zanim trafi do spisów.

**Dlaczego.** Notatki mają zostać na zawsze i nikt nie może ich zmienić. Spisy przeciwnie: zmieniają się przy każdym zapisie, a sposób szukania będzie się poprawiać. Rozdzielone nie przeszkadzają sobie, a wszystkie spisy można w każdej chwili wyrzucić i zrobić od nowa.

**Skutek.** Chwilami spisy są w tyle, więc wyniki mówią, gdy czegoś w nich jeszcze nie ma. Słowa i tytuły notatek leżą w drugim miejscu, ale tylko w pamięci, nie na dysku.
