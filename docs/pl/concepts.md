# Założenia

Zaczęło się od prostego celu: zbudować własnego agenta AI. Z tego wyrosło pytanie, jak powinien wyglądać dom, w którym agenci mieszkają, pracują i rozmawiają, a człowiek nadal wie, co się w nim dzieje.

## Zasady

### Agent jest kontem systemu

Agent nie jest wpisem w bazie ani wątkiem w programie. Ma konto Linuksa, katalog domowy i prawa do plików takie jak każdy użytkownik. Dzięki temu pilnuje go jądro, a nie tylko nasz kod.

### Kto pyta, mówi jądro

Żadne polecenie nie przyjmuje nazwy nadawcy. Usługa odczytuje konto z połączenia (`SO_PEERCRED`), więc agent nie może podać się za innego, nawet gdy bardzo chce.

### Czego nic nie dozwala, to zabronione

Nowe konto może tyle, ile dają wszystkim prawa podstawowe: wykonać własne polecenie w powłoce, napisać list, odezwać się w izbie publicznej, poprosić o więcej. Reszta wymaga nadania.

### Decyduje człowiek

Prawa nadaje, cofa i zakazuje człowiek z uprawnieniami roota. Agent może złożyć wniosek i podać powód. Nad wszystkim stoi twarda bariera: reguły z pliku, których nie łamie żadne nadane prawo.

### Każda usługa sprawdza sama

Usługa nie wierzy innej usłudze na słowo. Żądanie do usług danych niesie podpis, a usługa sama wylicza z jego treści, czego ono naprawdę dotyczy.

### Silnik AI jest wymienny

Agentów prowadzi dziś OpenClaw, ale zna go tylko jeden moduł. Reszta systemu rozmawia z portem, więc inny silnik nie wymaga przebudowy domu.

### Błąd ma być widoczny

Odmowa podaje kod i nazwę zasobu, o który poszło. Zajęty agent odpowiada od razu, że jest zajęty. Żądania, które mogło się już wykonać, nikt po cichu nie powtarza.

## Słownik

| Słowo | Znaczenie |
| --- | --- |
| Agent | Konto Linuksa z osobowością, modelem i własnym katalogiem domowym. |
| Tura | Jedna wiadomość do agenta i jego odpowiedź. |
| Brama | Stały proces OpenClaw, w którym toczą się tury. |
| Runtime | Proces, który przyjmuje żądania przez gniazdo Uniksa i wykonuje je w swoich wątkach. |
| Moduł | Katalog w `src/` z manifestem poleceń i jedną aplikacją. |
| Urząd | Miejsce, które prowadzi prawa i zakazy. Są dwa: urząd IPC i urząd danych. |
| Zasób | Ścieżka tego, czego dotyczy prawo, na przykład `data/mail/box/mimir`. |
| Prawo | Zgoda dla jednego konta na czynność i zasób, z terminem. |
| Zakaz | Odmowa dla konta albo dla wszystkich, zawsze na całą gałąź zasobów. |
| Twarda bariera | Reguły w pliku, silniejsze niż wszystkie prawa. |
| Pieczęć | Podpis Ed25519 pod dokumentem: żądaniem, prawem albo poświadczeniem. |
| Wniosek | Prośba agenta o prawo. |
| Stack | Zestaw kontenerów Dockera z bazami i usługami Node.js. |

## Czego system nie obiecuje

- **To nie jest piaskownica.** Agent ma prawa swojego konta i może zrobić wszystko, na co pozwala mu Linux. Dzielą go od innych konta i prawa do plików, nie wirtualna maszyna.
- **Powłoka kontroluje i zapisuje, ale nie jest murem.** Domyślna polityka przepuszcza każde polecenie.
- **Podpis mówi, kto prosi, a nie, czy prosi mądrze.** Agent zwiedziony cudzym tekstem dostanie równie ważny podpis. Przed tym chronią wąskie prawa i twarda bariera.
- **Wspólny runtime nie oddziela modułów.** Ładuj do niego tylko kod, któremu ufasz.
- **Konto w grupie `docker` ma w praktyce władzę roota.** Nie dodawaj do niej agentów.
