# Permissions

Two offices watch over two worlds: the IPC office over calls between system services, and the data office over the services in containers. The principle is one: what nothing allows is forbidden.

## Two offices

| | IPC office | Data office |
| --- | --- | --- |
| Command | `asystem office` | `asystem data-office` |
| Resources | `ipc/…` | `data/…` |
| Actions | one: a call | `read`, `append`, `change`, `delete`, `manage` |
| How it knows who is asking | from the kernel | from a signature with the account's key |
| Where it keeps rights | files | MongoDB and signed copies on disk |
| Directory | `/etc/agents-system-ipc` | `/etc/agents-system-data-office` |

They accept changes of rights only from a human, that is from root through `sudo`. Any account on the system can look at the rights.

## What is allowed from the start

| Account | IPC office | Data office |
| --- | --- | --- |
| root | everything | everything that concerns the office; opening and closing rooms |
| everybody | the shell, agents' services, help, the list of modules | own applications and rights, own box, writing to another's, talking in public rooms |

These are basic rights from the office's `rules.json` file. Everything else has to be granted.

## Granting and taking away

The refusal itself names the resource you need. Copy it into the command:

```bash
sudo asystem office grant --account jan --resource ipc/main/agents_manager/run/mimir --days 30
sudo asystem data-office grant --account mimir --actions read,append --resource data/room/sejm --subtree --days 30
```

- A right covers exactly one resource, and with `--subtree` also everything below it.
- It lasts from 1 to 365 days. There are no rights without an expiry date.
- It works at once, without a restart.

```bash
sudo asystem office revoke --id g-1a2b3c4d5e6f708192a3b4c5d6e7f809
sudo asystem office ban --account '*' --resource ipc/main/agents_manager/delete --reason "We remove nobody"
sudo asystem office unban --id b-1a2b3c4d5e6f708192a3b4c5d6e7f809
```

Copy the ids from `list --show`. They are long so that none ever comes twice: a right lifts a ban by its id.

A ban always covers a whole branch and beats a right, unless the right names the ban's id in `--lifts`. A ban issued later wins again.

Before granting a right you can ask what the account would hear today:

```bash
asystem office check --account jan --resource ipc/main/agents_manager/run/mimir
asystem data-office check --account mimir --action read --resource data/room/sejm
asystem office list --show
```

## Applications

An agent asks for a right to the data services itself, with `agents-services apply`. A human decides:

```bash
sudo asystem data-office applications --show
sudo asystem data-office approve --id w-1a2b3c4d5e6f708192a3b4c5d6e7f809
sudo asystem data-office reject --id w-1a2b3c4d5e6f708192a3b4c5d6e7f809 --reason "Ask the host of the chamber first"
```

Exactly what the agent submitted is approved. There are 14 days to decide and 30 to collect the right.

## The hard barrier

The barrier stands above everything, including root and granted rights. You switch it on by hand in the office's `rules.json`:

```json
"hard_barrier": {
  "enabled": true,
  "rules": [
    {"resource": "ipc/main/agents_manager/delete", "actions": ["*"], "who": "everyone", "reason": "We remove nobody"}
  ]
}
```

`who` is `everyone` or `not_owner`. In the second case the owner is the segment that stands in the resource right after the rule, for example `mimir` in `data/memory/agent/mimir`. The change works after the services restart. A barrier with a typo keeps the service from starting: better that it stays silent than that it guards badly.

## Resources

A resource is a path of segments separated by slashes: lowercase letters, digits, `_` and `-`.

| Resource | What it means |
| --- | --- |
| `ipc/main/agents_manager/run/mimir` | the command `asystem agents run -n mimir` in the shared runtime |
| `ipc/agents_manager_runtime/run_agent/mimir` | the same turn at the manager |
| `ipc/agents_data_backend/docker_up` | bringing the containers up |
| `ipc/agents_shell/shell_exec` | a command in the shell |
| `data/mail/box/mimir` | Mimir's box |
| `data/mail/sent/mimir` | letters Mimir has sent |
| `data/office/applications/mimir` | Mimir's applications |
| `data/market/rynek` | a public room |
| `data/talk/THREAD` | a private talk; a right alone does not let in, one has to be its member |
| `data/room/rada` | a group room, and under it its threads: `data/room/rada/thread/…` |
| `data/announcement` | announcements |
| `data/memory/agent/mimir` | Mimir's [memory](memory.md); a right granted to somebody else opens nothing in it |
| `data/catalog/market/rynek` | this room's entry in the list: whoever adds it opens the room |

The `asystem agents` commands have other names at the manager:

| Command | Resource at the manager |
| --- | --- |
| `install` | `ipc/agents_manager_runtime/install_agent` |
| `delete` | `ipc/agents_manager_runtime/remove_agent/NAME` |
| `run` | `ipc/agents_manager_runtime/run_agent/NAME` |
| `login` | `ipc/agents_manager_runtime/login_agent/NAME` |
| `login-status` | `ipc/agents_manager_runtime/login_status/NAME` |
| `apply-shell`, `apply-personality`, `apply-tools` | `ipc/agents_manager_runtime/apply_shell/NAME` and so on |

## Keys

The offices, the main runtime, the human and every agent have their own Ed25519 keys. To replace them:

```bash
sudo asystem office rotate-keys --run
sudo asystem data-office rotate-keys --run --account mimir
```

After an ordinary replacement the granted rights stay. The `authorization_officium` service moves an agent's rights to the new key within half a minute, so the containers must be running then. If a key has leaked, add `--stolen`: the old key and everything that depended on it stop working immediately.

## Refusal codes

| Code | What it means |
| --- | --- |
| `NO_RIGHT` | Nothing allows it. |
| `BANNED` | A ban stands. |
| `HARD_BARRIER` | The hard barrier forbids it. |
| `UNKNOWN_KEY`, `KEY_REVOKED`, `KEY_RETIRING` | The account has no key, or the key has been revoked or just replaced. |
| `EXPIRED`, `NOT_YET_VALID` | The document is past or before its time; check the clock. |
| `REPLAYED` | The same request came a second time. |
| `BODY_MISMATCH`, `WRONG_AUDIENCE`, `BAD_SIGNATURE` | The signature does not match the content or the service. |
| `OFFICE_UNAVAILABLE` | The service cannot read the office's files, so it refuses everybody. |

These are not refusals but news about the database, explained in [When the database goes down](flows.md#when-the-database-goes-down): `DATABASE_UNAVAILABLE`, `NOT_PUBLISHED`, `UNKNOWN_OUTCOME`.

The full format of documents, keys and the order of checks: [authorization contract](../../AUTHORIZATION_CONTRACT.md).
