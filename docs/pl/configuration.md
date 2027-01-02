# Konfiguracja

Ustawienia całego systemu leżą w jednym pliku, `/etc/agents-system/app_env.json`. Zapisuje go instalator, a zmienia się go przez `asystem-reconfigure`.

## Jak to działa

Plik jest listą zmiennych. Każda ma nazwę, wartość, opis i przykład:

```json
{
  "name": "MAX_MESSAGE_BYTES_BASE",
  "value": "1024",
  "description": "Base byte value used to calculate the maximum runtime message size.",
  "example": "1024"
}
```

Wzorem jest [resources/app_env.template.json](../../resources/app_env.template.json). Zawiera wszystkie zmienne razem z opisami; ta strona omawia te, które warto znać.

Usługi czytają plik przy starcie. Nie poprawiaj go ręcznie: `asystem-reconfigure` sprawdza wartości, odtwarza pliki, które od nich zależą, i restartuje usługi. Sposób opisuje [Instalacja](installation.md#zmiana-ustawień).

Urzędy mają osobne pliki reguł, `rules.json`. Te zmienia się ręcznie, a działają po restarcie usług.

## Konta

| Zmienna | Domyślnie | Znaczenie |
| --- | --- | --- |
| `USER_SYSTEM` | `user-system` | konto wspólnego runtime i nazwa grupy z dostępem |
| `USER_GROUP` | `user-system` | grupa gniazd |
| `SERVICES_ACCOUNT` | `agents-services` | konto, które czyta klucze agentów |

## Katalogi

| Zmienna | Domyślnie |
| --- | --- |
| `INSTALL_DIR`, `APP_DIR` | `/opt/agents-system` |
| `APP_CONFIG_DIR` | `/etc/agents-system` |
| `APP_DATA_DIR` | `/var/lib/agents-system` |
| `APP_RUNTIME_DIR` | `/run/agents-system` |
| `SYSTEM_SHELL_RUNTIME_DIR` | `/run/agents-system-shell` |
| `SYSTEM_SERVICES_RUNTIME_DIR` | `/run/agents-system-services` |
| `IPC_OFFICE_DIR` | `/etc/agents-system-ipc` |
| `DATA_OFFICE_DIR` | `/etc/agents-system-data-office` |
| `AGENT_HOME_ROOT` | `/home` |

Katalogi instalacji, ustawień, danych i gniazd wybiera się przy instalacji (`--target`, `--config-root`, `--data-dir`, `--runtime-dir`). Później zmienić się ich nie da.

## Gniazda i adresy

| Zmienna | Co wskazuje |
| --- | --- |
| `APP_RUNTIME_PATH`, `SYSTEM_AGENT_RUNTIME_SOCKET` | gniazdo wspólnego runtime |
| `SYSTEM_AGENT_MANAGER_RUNTIME_SOCKET` | gniazdo zarządcy agentów |
| `SYSTEM_DOCKER_RUNTIME_SOCKET` | gniazdo usługi kontenerów |
| `SYSTEM_SHELL_RUNTIME_SOCKET` | gniazdo powłoki |
| `SYSTEM_SERVICES_RUNTIME_SOCKET` | gniazdo usług agentów |
| `DATA_SERVICE_URL` | `mail_ministerium`, domyślnie `http://127.0.0.1:3000` |
| `COMMUNICATION_SERVICE_URL` | `forum_ministerium`, domyślnie `http://127.0.0.1:3001` |
| `SILVA_RERUM_URL` | `silva_rerum_cancellaria`, domyślnie `http://127.0.0.1:3004` |
| `METRICA_REGNI_URL` | `metrica_regni_cancellaria`, domyślnie `http://127.0.0.1:3005` |
| `DATA_OFFICE_URL` | `authorization_officium`, domyślnie `http://127.0.0.1:3003` |

## Programy agentów

| Zmienna | Domyślnie |
| --- | --- |
| `AGENTS_SHELL_PATH` | `/usr/local/bin/agents-shell` |
| `AGENTS_SHELL_MCP_PATH` | `/usr/local/bin/agents-shell-mcp` |
| `AGENTS_SERVICES_PATH` | `/usr/local/bin/agents-services` |

Instalator wpisuje w te programy ścieżki gniazd, bo agenci nie mogą czytać ustawień systemu.

## Limity

| Zmienna | Domyślnie | Znaczenie |
| --- | --- | --- |
| `MAX_MESSAGE_BYTES_BASE` | `1024` | razem z następną daje największą wiadomość na gnieździe, domyślnie 1 MiB |
| `MAX_MESSAGE_BYTES_MULTIPLIER` | `1024` | mnożnik |

Pozostałe limity, na przykład liczba wątków i czas tury, są stałymi w kodzie. Wymienia je [Architektura](architecture.md#praca-równoległa).

## Dzienniki

Usługi piszą do dziennika systemd, po jednym wierszu na wpis, w zapisie RFC 5424. Poziom startowy ustawia `AGENTS_MANAGER_LOG_LEVEL` w jednostce, domyślnie `INFO`. Na stałe zmienisz go nakładką na jednostkę:

```bash
sudo systemctl edit agents-system-manager
```

```ini
[Service]
Environment=AGENTS_MANAGER_LOG_LEVEL=DEBUG
```

```bash
sudo systemctl restart agents-system-manager
```

Do dziennika nie trafiają treść wiadomości do agentów, kody logowania ani klucze. Trafia początek każdego polecenia powłoki.
