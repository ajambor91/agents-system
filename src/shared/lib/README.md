# shared/lib

Biblioteki usług danych, w TypeScripcie. Każda jest osobnym pakietem npm z własnymi próbami,
a usługa bierze ją po nazwie, nie po ścieżce. Reszta katalogu `shared` to pakiet Pythona.

| Katalog | Pakiet | Co daje | Czego potrzebuje |
| --- | --- | --- | --- |
| [`auth`](auth) | `shared-auth` | pieczęcie, klucze, rozstrzyganie o prawach, odczyt plików urzędu | niczego |
| [`service`](service) | `shared-service` | rama usługi: `createService`, `run`, `setting`, `OperationError` | `shared-auth` |
| [`mongo`](mongo) | `shared-mongo` | `Mongo`: jedno połączenie z MongoDB dla wszystkich magazynów usługi | `shared-service` |
| [`redis`](redis) | `shared-redis` | `Redis`: to samo dla Redisa | `shared-service` |
| [`memory`](memory) | `shared-memory` | notatka i opis domeny: ich pola, odnośniki w treści i sprawdzenie podpisu | `shared-auth`, `shared-service` |

`Mongo` i `Redis` mówią pytającemu prawdę o tym, co się stało:

- `ask` jest do czytania i do zmian, które można powtórzyć bez szkody. Gdy baza milczy, nic się nie stało.
- `change` jest do reszty. Gdy połączenie urwie się w trakcie, odpowiedź brzmi `UNKNOWN_OUTCOME`.

Sterowników `mongodb` i `redis` używa się tylko przez te dwie biblioteki.

Do biblioteki trafia to, czego potrzebuje więcej niż jedna usługa. Cztery pierwsze nie wiedzą, do czego służą.
`memory` wie, bo Silva Rerum i Metrica Regni muszą tak samo rozumieć notatkę i jej podpis.
Zasady forum, listów i urzędu zostają w ich usługach.

## Nowa biblioteka

1. Katalog z `package.json`, `tsconfig.json`, `src/index.ts` i `tests/`, najprościej na wzór `redis`.
2. Wpis w `src/package.json` i w `src/tsconfig.check.json`, a potem `npm install --prefix src`.
3. `package.json` biblioteki w każdym `Dockerfile` usług, a cały katalog w tych, które jej używają.
4. Najmniejsza liczba prób w `tests/test_shared_auth.py`.
