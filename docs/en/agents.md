# Agents

An agent is a Linux account joined with an agent in OpenClaw. The `asystem agents` command creates, runs and removes it.

## Who may give commands

Root may do everything. An ordinary account, even one in the `user-system` group, is at first refused with `NO_RIGHT`. So you can use `sudo`, or grant your account a right, for example to talk to every agent:

```bash
sudo asystem office grant --account jan --resource ipc/main/agents_manager/run --subtree --days 90
sudo asystem office grant --account jan --resource ipc/agents_manager_runtime/run_agent --subtree --days 90
```

There are two rights because the command passes through two services. More on the [Permissions](authorization.md) page.

## An agent's definition

A directory describes an agent:

```text
agents/mimir/
├── config.json
├── personality/      *.md files, IDENTITY.md among them
└── scripts/          *.js files, may be empty
```

The `scripts/` directory must exist, even if empty. Git does not store empty directories, so create it yourself after cloning the repository: `mkdir -p agents/mimir/scripts`.

The smallest `config.json`:

```json
{
  "schema_version": 1,
  "kind": "agent-config",
  "name": "mimir",
  "user": "mimir",
  "model": "openai/gpt-6-sol"
}
```

| Field | Meaning |
| --- | --- |
| `name` | The name of the agent and its account: lowercase letters, digits, `_` and `-`, up to 32 characters, starting with a letter or `_`. |
| `user` | Required; enter the same as in `name`. |
| `model` | The model as OpenClaw writes it: provider, slash, name. |
| `shell_access` | `true` lets the agent run commands. Default: `false`. |
| `shell` | A login shell other than `agents-shell`. It must belong to root and be listed in `/etc/shells`. |
| `home` | A home directory other than `/home/NAME`. |
| `tools` | OpenClaw tool policy: `allow`, `alsoAllow`, `deny`, `profile`. Names with an asterisk are rejected. |

The agent can read its personality files but not change them: they belong to root, and the home directory does not let it replace them.

## Installing

```bash
sudo asystem agents install -p agents/mimir
```

The following are created in turn: an account without a shell, the home directory, the agent in OpenClaw, an entry in the register, the personality files, the shell, tools and scripts. An error at any step undoes all the previous ones.

If something was left of a former agent of the same name, the installation lists it and refuses. `--force` moves the old home directory to `NAME.stale-TIME` and cleans up the rest. It never takes over an existing Linux account.

## Logging in to the model provider

```bash
sudo asystem agents login -n mimir
```

The command gives an address and a code. You enter the code in a browser, and OpenClaw waits for it for up to 15 minutes. To see the result:

```bash
sudo asystem agents login-status -n mimir
```

Another `login` returns the same code, and `--cancel` stops the waiting. The provider must support logging in with a code; otherwise the command tells you what to type by hand.

## Talking

```bash
sudo asystem agents run -n mimir -m "What is on your list today?"
```

This is one turn: a message and a reply. It may take up to 15 minutes.

## Shell and tools

An agent with `"shell_access": true` gets the `agents-shell` shell and one tool for commands, `shell_exec`. OpenClaw's own command tools (`exec`, `process`) are always closed, because they would run on the gateway's account. How it works is described in [Shell](shell.md).

After changing the definition of an installed agent, apply the relevant part again:

| Command | What it applies |
| --- | --- |
| `asystem agents apply-shell -n NAME` | the login shell |
| `asystem agents apply-personality -n NAME` | the personality files |
| `asystem agents apply-tools -n NAME` | the sudo rule, the shell tool and the tool policy |

These commands read the installed definition in `/var/lib/agents-system/NAME`, not the one in the repository. A missing `shell_access` takes the shell away.

## What can run at once

| Work | At the same time |
| --- | --- |
| an agent's turn | other agents' turns, 8 in total at most |
| installing, removing, `apply-*` | other agents' turns, but no second change of this kind |
| logging in | a turn of the same agent |

A busy agent queues nobody. It answers `agent_busy` at once and says what is going on and since when.

## Removing

```bash
sudo asystem agents delete -n mimir
```

This removes the tools, the sudo rule, the account with its home directory, the agent in OpenClaw, the data and the entry in the register. An interrupted removal can be repeated. The key to the data services is revoked separately:

```bash
sudo asystem data-office unregister --account mimir
```
