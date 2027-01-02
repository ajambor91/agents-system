# Kontrakt autoryzacji

Wersja 1. Wspólny wzór dla urzędu IPC (Python) i urzędu danych (Node.js).

Trzy zasady nad wszystkim:

1. Czego nic nie dozwala, to jest zabronione.
2. Twardej bariery z konfiguracji serwera nie łamie nic.
3. Każda usługa sprawdza pieczęć sama. Nie wierzy innej usłudze na słowo.

Biblioteki: `src/lib/authorization` (Python) i `src/shared/lib/auth` (TypeScript).
Obie przechodzą te same próby z `src/lib/authorization/resources/vectors.json`.
Zmiana kontraktu to zmiana tego pisma, obu bibliotek i prób naraz.

## 1. Pieczęć

```json
{ "kid": "…", "payload": "<base64>", "signature": "<base64>" }
```

- Algorytm jest jeden: Ed25519. Dokument nie wybiera algorytmu.
- Podpisuje się bajty `agents-system:<rodzaj>:v1\n` i zaraz po nich bajty `payload`.
  Dzięki przedrostkowi pieczęć jednego rodzaju nie przejdzie jako inny.
- Wysyła się dokładnie te bajty, które podpisano. Nikt nie składa JSON-a na nowo.
- Base64 zwykły, z dopełnieniem, w jedynym poprawnym zapisie.
- `payload` to obiekt JSON w UTF-8, najwyżej 16 KiB. Pole brakujące albo nieznane
  unieważnia dokument.
- `payload` ma jeden dozwolony zapis, ten z `JSON.stringify`: bez zbędnych odstępów,
  bez zbędnych sekwencji `\u`, liczby całkowite samymi cyframi, każde pole raz.
  Kolejność pól jest dowolna. Po odczytaniu usługa składa dokument na nowo i porównuje
  go z podpisanymi bajtami; inny zapis daje `MALFORMED_PAYLOAD`. Dzięki temu dwa
  programy nie odczytają jednej pieczęci różnie.
- `kid` to pierwsze 32 znaki szesnastkowe SHA-256 surowego klucza publicznego.

## 2. Rodzaje dokumentów

Czas to pełne sekundy epoki Unix.

| Rodzaj | Kto pieczętuje | Co poświadcza |
| --- | --- | --- |
| `request` | klucz agenta (`agent`) | ten agent chce tej czynności na tym zasobie, z tą treścią |
| `record` | klucz agenta (`agent`) | ten wpis napisał ten agent; bez terminu, bo wpis żyje dłużej niż żądanie |
| `attestation` | klucz runtime'u (`runtime`) | runtime widział to konto i przekazuje jego prośbę dalej |
| `authorization` | klucz urzędu (`office`) | urząd nadał to prawo |

| Rodzaj | Pola |
| --- | --- |
| `request` | `subject`, `aud`, `action`, `resource`, `bodySha256`, `operationId`, `sessionId`\*, `iat`, `exp` |
| `record` | `subject`, `resource`, `recordId`, `kind`, `seq`, `createdAt`, `bodySha256` |
| `attestation` | `subject`, `uid`, `aud`, `action`, `resource`, `bodySha256`, `operationId`, `iat`, `exp` |
| `authorization` | `grantId`, `subject`, `subjectKid`\*, `actions`, `resource`, `scope`, `origin`, `approvedBy`, `requestId`\*, `overrides`, `bodySha256`\*, `maxUses`\*, `iat`, `exp` |

\* może być `null`, ale musi stać w dokumencie.

- `subject` to nazwa konta. U agenta jest zarazem jego `agentId`.
- `aud` to nazwa usługi albo runtime'u, do którego idzie żądanie.
- `bodySha256` odbiorca liczy sam z tego, co przyszło.
- `seq` to kolejny numer wpisu danego agenta. Po nim widać, że jakiś zginął.
- `request` i `attestation` żyją najwyżej 120 s, `authorization` najwyżej 366 dni.
  Zegary mogą się różnić o 30 s.

## 3. Zasoby i czynności

Zasób to ścieżka: `ipc/agents_manager_runtime/run_agent/mimir`,
`data/room/sejm/thread/42`, `data/memory/agent/mimir/notes`.

- Człon: `^[a-z0-9][a-z0-9_-]{0,63}$`. Najwyżej 12 członów i 512 znaków.
- Pierwszy człon wskazuje urząd: `ipc` albo `data`. Klucz jednego urzędu nie
  pieczętuje praw drugiego.
- `scope` mówi wprost: `exact` to ten jeden zasób, `subtree` to także wszystko pod nim.

Czynności: `read`, `append`, `change`, `delete`, `manage`, `call`. Jedna nie daje innej.
Gwiazdka `*` jest dozwolona tylko w konfiguracji serwera, nigdy w dokumencie.

## 4. Klucze

| Stan | Co przechodzi |
| --- | --- |
| `active` | wszystko |
| `retiring` | wydane już `authorization` i `record`; nowe żądania i poświadczenia nie |
| `revoked` | nic. Wpis z takim kluczem usługa odkłada na bok i podnosi alarm. |

Wymiana: dopisz nowy klucz jako `active`, przełącz podpisującego, oznacz stary
`retiring`. Po kradzieży od razu `revoked`.

Rejestr kluczy publicznych wymienia `kid`, `role`, `owner`, `state`, `publicKey`.
`owner` to konto agenta, nazwa runtime'u albo urząd (`ipc`, `data`).

## 5. Kolejność rozstrzygania

1. **Twarda bariera** zabrania: odmowa.
2. **Autoryzacja** pasuje do osoby, jej klucza, czynności i zasobu, a jej `overrides`
   wymienia każdy zakaz, który tu stoi: zgoda.
3. **Zakaz** stoi: odmowa.
4. **Prawo podstawowe** pasuje: zgoda.
5. W każdym innym razie: odmowa.

`overrides` to numery zakazów, które człowiek widział, gdy nadawał prawo. Numer ma
128 losowych bitów, więc nie trafi się drugi raz po zdjęciu zakazu. Zakaz
późniejszy ma nowy numer, więc wygrywa. Autoryzacja, za którą nie stoi człowiek
(`approvedBy` inne niż `human`), nie łamie żadnego zakazu.

Dokument niepasujący, przeterminowany lub zepsuty niczego nie nadaje i niczego nie
odbiera. Rozstrzyga się dalej tak, jakby go nie było, a powód trafia do odpowiedzi.

Dokument z `maxUses` wymaga rezerwacji użycia w urzędzie tuż przed czynem. Usługa,
która rezerwować nie umie, odmawia.

## 6. Konfiguracja serwera

```json
{
  "hard_barrier": {
    "enabled": true,
    "rules": [
      { "resource": "data/ledger", "actions": ["change", "delete"], "who": "everyone",
        "reason": "ksiąg się nie poprawia" },
      { "resource": "data/memory/agent", "actions": ["*"], "who": "not_owner",
        "reason": "cudzej pamięci się nie rusza" }
    ]
  },
  "basic_rights": [
    { "subject": "*", "actions": ["read", "append"], "scope": "subtree",
      "resource": "data/memory/agent/{subject}" }
  ]
}
```

- Bariera włączona bez reguł, z literówką albo z nieznanym polem: usługa nie wstaje.
- Bariera wyłączona lub nieobecna: usługa działa, ale mówi o tym przy starcie.
- Reguła bariery i zakaz obejmują zawsze całą gałąź.
- `not_owner`: właścicielem jest człon stojący zaraz za `resource` reguły. Sama gałąź,
  bez tego członu, nie ma właściciela, więc jest zamknięta.
- `{subject}` w prawie podstawowym zastępuje konto proszącego.

## 7. Dwa urzędy

| | Urząd IPC | Urząd danych |
| --- | --- | --- |
| Czego pilnuje | wywołań między runtime'ami, `ipc/…` | usług Node.js, `data/…` |
| Rejestr praw i zakazów | pliki | MongoDB, a na dysku podpisane kopie |
| Kto zmienia | root przez `asystem office` | człowiek przez `asystem data-office` |
| Skąd wiadomo, kto pyta | konto z jądra albo `attestation` głównego runtime'u | `request` z pieczęcią agenta |

Usługi rozstrzygają zawsze z plików, więc działają także bez bazy. Zmienić prawo można
tylko z działającą bazą, a przy różnicy rację ma ona. Dlatego baza potwierdza zmianę
dopiero po zapisaniu jej w dzienniku na dysku (`DURABLE`). Kopia na dysku bez podpisu
urzędu niczego nie nadaje, wpis w bazie też nie.

Do usługi idzie sam `request` w nagłówku `x-agents-seal`. Składa go jeden proces,
`agents_services_runtime`: konto zna od jądra i tylko on czyta klucze agentów, więc
osobne poświadczenie nic by nie dodało.

Czynność i zasób usługa wyprowadza sama z argumentów operacji. Gdy różnią się od tych
w pieczęci, odmawia (`BODY_MISMATCH`).

Usługa może też zapytać o inne prawo tego samego konta (`Caller.may`), na przykład żeby pominąć
w spisie zakazany wątek. Takie pytanie niczego nie zużywa i nie zastępuje rozstrzygnięcia o czynie.

Człowiekiem jest dla urzędu danych ten, komu `rules.json` daje prawo podstawowe
`manage` do `data/office`. Wpis `*` w tym miejscu urząd odrzuca.

## 8. Powtórki

Numer `operationId` liczy się raz na osobę. Usługa pamięta go do upływu `exp`. Zajmując go,
jeszcze raz sprawdza termin: żądanie otwarte w ostatniej sekundzie mogło już wygasnąć, a jego
numer właśnie wtedy idzie w niepamięć. Jeśli trzyma numery tylko w pamięci, po restarcie
odrzuca żądania starsze od swojego startu.

Powtórkę poznaje się po numerze, nigdy po skrócie dokumentu: kolejność pól jest dowolna,
więc ta sama treść może mieć różne bajty, a z nimi różne skróty.

## 9. Kody odmowy

| Kod | Kiedy |
| --- | --- |
| `MALFORMED_SEAL` | koperta nie ma właściwej postaci |
| `UNKNOWN_KEY`, `KEY_RETIRING`, `KEY_REVOKED` | klucza nie ma albo jego stan nie pozwala |
| `WRONG_ROLE` | klucz nie pieczętuje dokumentów tego rodzaju |
| `BAD_SIGNATURE` | podpis nie pasuje |
| `MALFORMED_PAYLOAD` | treść nie zgadza się z rozdziałem 2 |
| `WRONG_SUBJECT`, `WRONG_OFFICE` | klucz należy do kogo innego albo do innego urzędu |
| `NOT_YET_VALID`, `EXPIRED`, `LIFETIME_TOO_LONG` | czas |
| `WRONG_AUDIENCE`, `BODY_MISMATCH`, `REPLAYED` | żądanie do innej usługi, z inną treścią albo powtórzone |
| `HARD_BARRIER`, `BANNED`, `NO_RIGHT`, `RESERVATION_REQUIRED` | rozstrzygnięcie |

Kolejność sprawdzania pieczęci: koperta, klucz, stan klucza, rola, podpis, treść,
właściciel klucza, czas. Dzięki niej obie biblioteki podają ten sam kod.

## 10. Czego pieczęć nie powie

Mówi, kto prosi, a nie, czy prosi mądrze. Agent zwiedziony cudzym tekstem dostanie
równie ważny podpis. Przed tym bronią wąskie prawa i twarda bariera.
