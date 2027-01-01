# agents_ipc_office

Urząd IPC: prawa i zakazy wywołań między runtime'ami. Domyślnie nikt nie ma
niczego poza prawami podstawowymi z `rules.json`.

```bash
sudo asystem office init --run
sudo asystem office grant --account mimir --resource ipc/main/agents_manager/list --days 30
sudo asystem office ban --account '*' --resource ipc/main/agents_manager/delete --reason "Nikogo nie kasujemy"
sudo asystem office revoke --id g-1a2b3c4d5e6f708192a3b4c5d6e7f809
sudo asystem office unban --id b-1a2b3c4d5e6f708192a3b4c5d6e7f809
sudo asystem office rotate-keys --run
asystem office list --show
asystem office check --account mimir --resource ipc/main/agents_manager/list
```

- **Zmienia tylko root.** Moduł działa w procesie konsoli (runtime `local`),
  z prawami tego, kto wpisał polecenie. Żaden runtime nie robi tego za nikogo.
- `grant` obejmuje dokładnie jeden zasób, a z `--subtree` także wszystko pod nim.
  Trwa od 1 do 365 dni. Zakaz obejmuje zawsze całą gałąź.
- Zakaz wygrywa z prawem, chyba że prawo wymienia jego numer w `--lifts`.
  Zakaz wydany później znów wygrywa.
- Nazwę potrzebnego zasobu podaje odmowa oraz log runtime'u.
- `rotate-keys --stolen` od razu unieważnia stare klucze i wszystkie nimi nadane prawa.

## Pliki

`IPC_OFFICE_DIR`, domyślnie `/etc/agents-system-ipc`, root:root 0755. Leży poza
`APP_CONFIG_DIR`, bo ma przetrwać odinstalowanie, a jego reguły może czytać każde konto.

| Plik | Treść |
| --- | --- |
| `rules.json` | twarda bariera i prawa podstawowe; zmienia się ręcznie, działa po restarcie runtime'ów |
| `bans.json` | zakazy |
| `grants/<konto>/<numer>.json` | podpisane prawa |
| `keys.json` | klucze publiczne i ich stan |
| `keys/office.key`, `keys/main.key` | klucze prywatne, 0400; drugi należy do konta głównego runtime'u |
| `journal.jsonl` | dziennik zmian, 0600 |

Twarda bariera stoi ponad wszystkim, także ponad rootem i nadanymi prawami:

```json
"hard_barrier": {
  "enabled": true,
  "rules": [
    {"resource": "ipc/main/agents_manager/delete", "actions": ["*"], "who": "everyone", "reason": "Nikogo nie kasujemy"}
  ]
}
```

Instalator zakłada urząd przed startem usług i nie nadpisuje istniejących
plików. Dezinstalator zostawia go, chyba że podano `--purge-data`.
