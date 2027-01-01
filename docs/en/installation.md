# Installation

The installer creates services, accounts and directories, and records every change so that it can be undone. It downloads nothing from the network.

> The installer changes system accounts and services. Run it in a virtual machine the first time.

## Requirements

| For what | What |
| --- | --- |
| Always | Linux with systemd, Python 3.12 or newer, the `python3-cryptography` package, root access |
| Containers with data | Docker Engine, the `python3-docker` and `python3-yaml` packages |
| Agents | OpenClaw, installed and configured |
| Tests of the data services | Node.js 23 or newer |

Installation has been checked with systemd 255 and Python 3.12.

## First installation

```bash
git clone https://github.com/ajambor91/agents-system.git
cd agents-system
sudo ./install/install.sh --yes --mode system
```

It takes a few seconds. Success means that all five services have answered. The installer also adds the person who called it to the `user-system` group. Membership takes effect after you log in again.

To check:

```bash
asystem system modules --running
systemctl status 'agents-system*'
```

Leftovers of an earlier installation do no harm and do not need `--force`. An existing, complete installation stops the installer: use reinstallation to refresh it.

## Starting the containers

Letters and the data office need the containers. The installer has already created the passwords and keys.

```bash
sudo asystem agents_data_backend docker_up --run
sudo asystem agents_data_backend docker_status --show
```

The first time, Docker downloads and builds images, which may take a few minutes. Run `docker_up` again after every boot of the computer.

## Updating

```bash
cd agents-system
git pull
sudo ./install/reinstall.sh --yes
```

Reinstallation replaces the code and keeps settings, rights, keys and data. If the new version does not start, the previous one returns.

After a change in the code of the data services, recreate the containers too:

```bash
sudo asystem agents_data_backend docker_up --run --recreate
```

## Changing settings

1. Copy `/etc/agents-system/app_env.json` and change the copy.
2. Apply it:

```bash
sudo asystem-reconfigure --yes --envs /path/to/the/new/app_env.json
```

The file is checked before anything changes. The paths of the installation and data, and the accounts, cannot be changed this way. The settings are described in [Configuration](configuration.md).

## Removing

```bash
sudo asystem-uninstall --yes
```

The data, both offices and the accounts stay, so the next installation picks up where the previous one left off.

```bash
sudo asystem-uninstall --yes --purge-data
```

> `--purge-data` also deletes the data, keys, rights and the installer's journals. This cannot be undone.

Remove agents first with `asystem agents delete`. The containers and their volumes stay; `docker_remove` removes the containers.

## Undoing

After an error the installer undoes its changes by itself. A successful operation is undone from the repository directory, giving the journal named in its result:

```bash
sudo ./install/rollback.sh --yes --journal /var/lib/agents-system-installer/agents-system-install_...
```

The five newest journals are kept. An operation interrupted halfway, for example by a power cut, must be undone first: the next one refuses and gives the ready command.

## Developer mode

```bash
sudo ./install/install.sh --yes --mode dev
```

The `dev` mode copies no code and creates no systemd services; it only links the current directory. The code stays writable, and the offices are created by hand:

```bash
sudo asystem office init --run
sudo asystem data-office init --run
```

Details for people changing the installer itself are in [install/README.md](../../install/README.md).

## File permissions

| What | Owner | The `user-system` group |
| --- | --- | --- |
| code and settings | root | reads |
| both offices | root | reads what is public |
| data | `user-system` | reads and changes |

Whoever belongs to the `user-system` group can change agents' definitions, including the grant of a shell. Do not add agents' accounts to it.
