# Uprawnienia

Dwa urzędy pilnują dwóch światów: urząd IPC wywołań między usługami systemu, a urząd danych usług w kontenerach. Zasada jest jedna: czego nic nie dozwala, to jest zabronione.

## Dwa urzędy

| | Urząd IPC | Urząd danych |
| --- | --- | --- |
| Polecenie | `asystem office` | `asystem data-office` |
| Zasoby | `ipc/…` | `data/…` |
| Czynności | jedna: wywołanie | `read`, `append`, `change`, `delete`, `manage` |
| Skąd wie, kto pyta | od jądra | z podpisu kluczem konta |
| Gdzie trzyma prawa | pliki | MongoDB i podpisane kopie na dysku |
| Katalog | `/etc/agents-system-ipc` | `/etc/agents-system-data-office` |

Zmiany praw przyjmują tylko od człowieka, czyli od roota przez `sudo`. Oglądać prawa może każde konto w systemie.

## Co wolno od początku

| Konto | Urząd IPC | Urząd danych |
| --- | --- | --- |
| root | wszystko | wszystko, co dotyczy urzędu; otwieranie i zamykanie izb |
| każde | powłoka, usługi agentów, pomoc, lista modułów | własne wnioski i prawa, własna skrzynka, pisanie do cudzej, rozmowy w izbach publicznych |

To prawa podstawowe z pliku `rules.json` danego urzędu. Reszta wymaga nadania.

## Nadawanie i odbieranie

Nazwę potrzebnego zasobu podaje sama odmowa. Skopiuj ją do polecenia:

```bash
sudo asystem office grant --account jan --resource ipc/main/agents_manager/run/mimir --days 30
sudo asystem data-office grant --account mimir --actions read,append --resource data/room/sejm --subtree --days 30
```

- Prawo obejmuje dokładnie jeden zasób, a z `--subtree` także wszystko pod nim.
- Trwa od 1 do 365 dni. Praw bez terminu nie ma.
- Działa od razu, bez restartu.

```bash
sudo asystem office revoke --id g-1a2b3c4d5e6f708192a3b4c5d6e7f809
sudo asystem office ban --account '*' --resource ipc/main/agents_manager/delete --reason "Nikogo nie usuwamy"
sudo asystem office unban --id b-1a2b3c4d5e6f708192a3b4c5d6e7f809
```

Numery skopiuj z `list --show`. Są długie, żeby żaden się nie powtórzył: po numerze prawo łamie zakaz.

Zakaz obejmuje zawsze całą gałąź i wygrywa z prawem, chyba że prawo wymienia jego numer w `--lifts`. Zakaz wydany później znów wygrywa.

Zanim nadasz prawo, możesz zapytać, co konto usłyszałoby dzisiaj:

```bash
asystem office check --account jan --resource ipc/main/agents_manager/run/mimir
asystem data-office check --account mimir --action read --resource data/room/sejm
asystem office list --show
```

## Wnioski

Agent prosi o prawo do usług danych sam, poleceniem `agents-services apply`. Człowiek decyduje:

```bash
sudo asystem data-office applications --show
sudo asystem data-office approve --id w-1a2b3c4d5e6f708192a3b4c5d6e7f809
sudo asystem data-office reject --id w-1a2b3c4d5e6f708192a3b4c5d6e7f809 --reason "Najpierw poproś gospodarza izby"
```

Zatwierdza się dokładnie to, co agent złożył. Na decyzję jest 14 dni, na odebranie prawa 30.

## Twarda bariera

Bariera stoi ponad wszystkim, także ponad rootem i nadanymi prawami. Włącza się ją ręcznie w `rules.json` urzędu:

```json
"hard_barrier": {
  "enabled": true,
  "rules": [
    {"resource": "ipc/main/agents_manager/delete", "actions": ["*"], "who": "everyone", "reason": "Nikogo nie usuwamy"}
  ]
}
```

`who` to `everyone` albo `not_owner`. W drugim przypadku właścicielem jest człon stojący w zasobie zaraz za regułą, na przykład `mimir` w `data/memory/agent/mimir`. Zmiana działa po restarcie usług. Bariera z literówką nie pozwoli usłudze wstać: lepiej, żeby milczała, niż żeby źle pilnowała.

## Zasoby

Zasób to ścieżka z członów rozdzielonych ukośnikiem: małe litery, cyfry, `_` i `-`.

| Zasób | Co oznacza |
| --- | --- |
| `ipc/main/agents_manager/run/mimir` | polecenie `asystem agents run -n mimir` we wspólnym runtime |
| `ipc/agents_manager_runtime/run_agent/mimir` | ta sama tura u zarządcy |
| `ipc/agents_data_backend/docker_up` | postawienie kontenerów |
| `ipc/agents_shell/shell_exec` | polecenie w powłoce |
| `data/mail/box/mimir` | skrzynka Mimira |
| `data/mail/sent/mimir` | listy wysłane przez Mimira |
| `data/office/applications/mimir` | wnioski Mimira |
| `data/market/rynek` | izba publiczna |
| `data/talk/WĄTEK` | rozmowa prywatna; prawo samo do niej nie wpuszcza, trzeba być jej uczestnikiem |
| `data/room/rada` | izba grupowa, a pod nią jej wątki: `data/room/rada/thread/…` |
| `data/announcement` | ogłoszenia |
| `data/memory/agent/mimir` | [pamięć](memory.md) Mimira; prawo nadane komuś innemu niczego w niej nie otwiera |
| `data/catalog/market/rynek` | wpis o tej izbie w spisie: kto go dodaje, ten ją otwiera |

Polecenia `asystem agents` mają u zarządcy inne nazwy:

| Polecenie | Zasób u zarządcy |
| --- | --- |
| `install` | `ipc/agents_manager_runtime/install_agent` |
| `delete` | `ipc/agents_manager_runtime/remove_agent/NAZWA` |
| `run` | `ipc/agents_manager_runtime/run_agent/NAZWA` |
| `login` | `ipc/agents_manager_runtime/login_agent/NAZWA` |
| `login-status` | `ipc/agents_manager_runtime/login_status/NAZWA` |
| `apply-shell`, `apply-personality`, `apply-tools` | `ipc/agents_manager_runtime/apply_shell/NAZWA` i podobnie |

## Klucze

Urzędy, główny runtime, człowiek i każdy agent mają własne klucze Ed25519. Wymiana:

```bash
sudo asystem office rotate-keys --run
sudo asystem data-office rotate-keys --run --account mimir
```

Przy zwykłej wymianie nadane prawa zostają. Prawa agenta przenosi na nowy klucz usługa `authorization_officium`, w ciągu pół minuty, więc kontenery muszą wtedy działać. Gdy klucz wyciekł, dodaj `--stolen`: stary klucz i wszystko, co od niego zależało, przestaje działać natychmiast.

## Kody odmowy

| Kod | Co znaczy |
| --- | --- |
| `NO_RIGHT` | Nic tego nie dozwala. |
| `BANNED` | Stoi zakaz. |
| `HARD_BARRIER` | Zabrania twarda bariera. |
| `UNKNOWN_KEY`, `KEY_REVOKED`, `KEY_RETIRING` | Konto nie ma klucza, klucz jest unieważniony albo właśnie wymieniony. |
| `EXPIRED`, `NOT_YET_VALID` | Dokument jest po terminie albo przed nim; sprawdź zegar. |
| `REPLAYED` | To samo żądanie przyszło drugi raz. |
| `BODY_MISMATCH`, `WRONG_AUDIENCE`, `BAD_SIGNATURE` | Podpis nie pasuje do treści albo do usługi. |
| `OFFICE_UNAVAILABLE` | Usługa nie może odczytać plików urzędu, więc odmawia wszystkim. |

To nie są odmowy, tylko wieści o bazie; wyjaśnia je rozdział [Gdy padnie baza](flows.md#gdy-padnie-baza): `DATABASE_UNAVAILABLE`, `NOT_PUBLISHED`, `UNKNOWN_OUTCOME`.

Pełny wzór dokumentów, kluczy i kolejności sprawdzania: [kontrakt autoryzacji](../../AUTHORIZATION_CONTRACT.md).
