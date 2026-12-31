# lib.authorization

Sprawdzanie podpisów i praw według [AUTHORIZATION_CONTRACT.md](../../../AUTHORIZATION_CONTRACT.md).
Bliźniak w TypeScripcie: `src/agents_data_backend/docker/docker_files/shared-auth/`.
Obie biblioteki rozstrzygają te same przypadki z `resources/vectors.json`.

| Funkcja | Co robi |
| --- | --- |
| `seal(type, document, key)` | podpisuje dokument (`request`, `record`, `attestation`, `authorization`) |
| `open_seal(type, sealed, keys, now)` | sprawdza kopertę, klucz, podpis, pola i termin; zwraca `Opened(document, key)` |
| `check_delivery(document, aud=…, body_sha256=…)` | sprawdza, czy dokument jest do tego odbiorcy i do tej treści |
| `ReplayGuard.claim(document, now)` | nie wpuszcza tego samego dokumentu drugi raz |
| `decide(question, barrier=…, basic_rights=…, bans=…, authorizations=…)` | twarda bariera, autoryzacja, zakaz, prawo podstawowe, odmowa |

- Odmowa to wyjątek `Refused` z polem `code`. Zła konfiguracja to
  `ConfigurationInvalid`: usługa, która jej nie rozumie, nie wstaje.
- Biblioteka niczego nie czyta z dysku ani z sieci. Klucze, zakazy i czas
  podaje wywołujący (dla IPC robi to `lib.ipc_gate`).
- `ReplayGuard` pamięta tylko w swoim procesie. Dokumentów wydanych przed jego
  startem nie przyjmuje.
- Wymaga pakietu systemowego `python3-cryptography`.

Po zmianie kontraktu: popraw obie biblioteki, wygeneruj przypadki i uruchom próby.

```bash
cd src && python3 -m lib.authorization.tests.build_vectors
python3 internal_scripts/run_tests.py authorization   # Python
python3 internal_scripts/run_tests.py shared_auth     # TypeScript; wymaga node
```
