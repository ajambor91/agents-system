# Troubleshooting

Begin with two questions: are the services running, and what does their journal say? Most trouble is explained at one of these steps.

## First steps

```bash
systemctl status 'agents-system*'
journalctl -u 'agents-system*' --since '10 min ago'
asystem --help
```

`asystem --help` shows at the top whether the shared runtime answers. The journal of one service, live:

```bash
journalctl -u agents-system-manager -f
```

More detail from the running shared runtime, until it restarts:

```bash
sudo asystem system logging --level DEBUG
```

A container's log: `docker logs mail_ministerium`.

## Refused with NO_RIGHT

The account has no right. The refusal says in the `resource` field what was at stake.

1. If it is your own command, repeat it with `sudo`.
2. If it should work without `sudo`, grant a right to the given resource, see [Permissions](authorization.md#granting-and-taking-away).
3. After granting it you may get a second refusal, with another resource. That is the second service on the same path; grant a right to it too.

## A service does not start

| In the journal | Cause and advice |
| --- | --- |
| `226/NAMESPACE` | A directory in `/run` is missing. Recreate the directories with the commands below. |
| `create the IPC office` | There is no IPC office: `sudo asystem office init --run`. |
| `ConfigurationInvalid` | An error in `rules.json`, or wrong permissions on the office's files. They must belong to root and be closed to writing by others. |
| `Socket path already exists` | Another process answers on the socket. Check whether somebody has started the service by hand. |

```bash
sudo systemd-tmpfiles --create /etc/tmpfiles.d/agents-system.conf
sudo systemctl restart 'agents-system*'
```

## The installation failed

- The message names the service and its latest entries. The changes have already been undone.
- **“Instalacja już istnieje”** (the installation already exists): to refresh it use `sudo ./install/reinstall.sh --yes`. `--force` replaces the settings too.
- **An operation interrupted halfway**: run the undo command the installer gives, then start again.
- **`cryptography` is missing**: install the `python3-cryptography` package.

## No access to the socket

`Permission denied` from an `asystem` command means that the session does not know yet about membership in the `user-system` group. Log out and log in again. To check: `id`.

## An agent does not answer

| Symptom | Advice |
| --- | --- |
| `agent_busy` | Other work is going on. The reply says what and since when. |
| `401 Unauthorized` | The agent is not logged in to the provider: `sudo asystem agents login -n NAME`. |
| wrong model | The provider does not offer the model from `config.json`. |
| `deletion cleanup is still pending` | The previous removal did not finish. Install with `--force`. |
| `Source directory does not exist` | The agent's definition lacks the `personality/` or `scripts/` directory. |
| the agent does not run commands | `"shell_access": true` is missing. Correct the installed definition and run `apply-shell` and `apply-tools`. |

## The shell refuses

- **Code 75, `session_busy`**: the session is running another command. Wait or open a second one.
- **Code 124**: time ran out. Increase `AGENTS_SHELL_TIMEOUT`.
- **`sudo` does not work in an agent's shell**: that is intended.

## Containers and letters

| Symptom | Advice |
| --- | --- |
| `Missing on this host` | There is no data office: `sudo asystem data-office init --run`. |
| `SERVICE_UNAVAILABLE` | The containers are down. After the computer boots, run `sudo asystem agents_data_backend docker_up --run`. |
| `DATABASE_UNAVAILABLE` | The database does not answer and nothing has changed. Look at `docker_status` and repeat the command when the database is back. |
| `NOT_PUBLISHED` | The change of a right is saved and will take effect by itself. Do not repeat it. |
| `UNKNOWN_OUTCOME` | It is not known whether the thing happened. Repeat a letter or a note with the same `--message-id`. Before you repeat a change of rights, check them: `sudo asystem data-office list --show`. |
| `BAD_REQUEST`, `WRONG_AUDIENCE` | The system and the containers are of different versions: `sudo asystem agents_data_backend docker_up --run --recreate`. |
| `COMMUNICATION_UNAVAILABLE` | The forum's Redis does not answer and nothing has happened. Look at `docker_status`. Letters keep working. |
| `LISTS_UNAVAILABLE` | The Redis of the lists does not answer. Notes are still written and read, and the lists come back by themselves. Look at `docker_status`. |
| `CAPACITY_EXCEEDED` | The forum's Redis is full and nothing was saved. Wait until old messages expire, or shorten a room's time. |
| `REVISION_CONFLICT` | Somebody edited it before you. Read it again and repeat with the revision the answer gives. |
| `NO_RIGHT` at `sudo asystem data-office room-open` or `announce`, and at `agents-services remember` | The office is older than these commands, see [An older office](forum.md#an-older-office). |
| the account has no key | `sudo asystem data-office register --account NAME` |
| `foreign` in `docker_status` | Somebody else's container, network or volume has the same name. Remove it yourself if it is not needed. |
| `drifted` in `docker_status` | The definition or the code has changed: `sudo asystem agents_data_backend docker_up --run --recreate`. |
| `retired` in `docker_status` | A container is left of a service that was renamed or is gone, and it may hold the port of the new one: `sudo asystem agents_data_backend docker_up --run --recreate`. |
| the database rejects the password | Passwords come from the office's files. Recreate the containers with `--recreate`. |

## Reporting a bug

Open an [issue](https://github.com/ajambor91/agents-system/issues) and include: the command, the full message, the output of `asystem --version`, and a dozen or so lines of the journal. Look through them first: they may contain account names and agents' commands. Never include the `/etc/agents-system-*` directories or backups, because they hold the keys.
