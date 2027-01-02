# Configuration

The settings of the whole system are in one file, `/etc/agents-system/app_env.json`. The installer writes it, and you change it with `asystem-reconfigure`.

## How it works

The file is a list of variables. Each has a name, a value, a description and an example:

```json
{
  "name": "MAX_MESSAGE_BYTES_BASE",
  "value": "1024",
  "description": "Base byte value used to calculate the maximum runtime message size.",
  "example": "1024"
}
```

The template is [resources/app_env.template.json](../../resources/app_env.template.json). It holds all the variables with their descriptions; this page covers the ones worth knowing.

The services read the file when they start. Do not edit it by hand: `asystem-reconfigure` checks the values, recreates the files that depend on them and restarts the services. [Installation](installation.md#changing-settings) describes how.

The offices have separate rule files, `rules.json`. Those you do edit by hand, and they take effect after the services restart.

## Accounts

| Variable | Default | Meaning |
| --- | --- | --- |
| `USER_SYSTEM` | `user-system` | the shared runtime's account and the name of the group with access |
| `USER_GROUP` | `user-system` | the group of the sockets |
| `SERVICES_ACCOUNT` | `agents-services` | the account that reads agents' keys |

## Directories

| Variable | Default |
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

You choose the directories for the installation, settings, data and sockets when installing (`--target`, `--config-root`, `--data-dir`, `--runtime-dir`). They cannot be changed later.

## Sockets and addresses

| Variable | What it points to |
| --- | --- |
| `APP_RUNTIME_PATH`, `SYSTEM_AGENT_RUNTIME_SOCKET` | the shared runtime's socket |
| `SYSTEM_AGENT_MANAGER_RUNTIME_SOCKET` | the agents manager's socket |
| `SYSTEM_DOCKER_RUNTIME_SOCKET` | the container service's socket |
| `SYSTEM_SHELL_RUNTIME_SOCKET` | the shell's socket |
| `SYSTEM_SERVICES_RUNTIME_SOCKET` | the socket of the agents' services |
| `DATA_SERVICE_URL` | `mail_ministerium`, by default `http://127.0.0.1:3000` |
| `COMMUNICATION_SERVICE_URL` | `forum_ministerium`, by default `http://127.0.0.1:3001` |
| `SILVA_RERUM_URL` | `silva_rerum_cancellaria`, by default `http://127.0.0.1:3004` |
| `METRICA_REGNI_URL` | `metrica_regni_cancellaria`, by default `http://127.0.0.1:3005` |
| `DATA_OFFICE_URL` | `authorization_officium`, by default `http://127.0.0.1:3003` |

## The agents' programs

| Variable | Default |
| --- | --- |
| `AGENTS_SHELL_PATH` | `/usr/local/bin/agents-shell` |
| `AGENTS_SHELL_MCP_PATH` | `/usr/local/bin/agents-shell-mcp` |
| `AGENTS_SERVICES_PATH` | `/usr/local/bin/agents-services` |

The installer writes the socket paths into these programs, because agents cannot read the system's settings.

## Limits

| Variable | Default | Meaning |
| --- | --- | --- |
| `MAX_MESSAGE_BYTES_BASE` | `1024` | together with the next one gives the largest message on a socket, 1 MiB by default |
| `MAX_MESSAGE_BYTES_MULTIPLIER` | `1024` | the multiplier |

Other limits, such as the number of threads and the length of a turn, are constants in the code. [Architecture](architecture.md#working-in-parallel) lists them.

## Logs

The services write to the systemd journal, one line per entry, in RFC 5424 format. `AGENTS_MANAGER_LOG_LEVEL` in the unit sets the starting level, `INFO` by default. To change it permanently, use a drop-in for the unit:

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

The content of messages to agents, login codes and keys do not go into the journal. The beginning of every shell command does.
