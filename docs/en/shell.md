# Shell

One service, `agents-system-shell`, runs the agents' commands. It always runs them with the rights of the account that sent them, and records them in the journal.

## Three entrances

| Entrance | For whom |
| --- | --- |
| `agents-shell` | An agent's login shell. It works like an ordinary shell: `agents-shell -c COMMAND`, or a loop when called without arguments. |
| `agents-shell-mcp` | The MCP adapter for an agent's turn. It gives the model one tool, `shell_exec`. |
| `asystem agents_shell shell_exec` | The same from the console, with the result as JSON. |

All of them lead to the same socket, the same policy and the same journal.

```bash
agents-shell -c 'id; pwd'
asystem agents_shell shell_exec -c 'id; pwd' --timeout 30
```

## How a command starts

- **The account** comes from the kernel. Giving another socket or another variable changes nothing.
- **The directory** is the home directory by default. The directory is changed after the account, so you cannot enter a place closed to the sender.
- **The environment** is minimal: `HOME`, `USER`, `LOGNAME`, `SHELL`, `PATH`, `LANG`, `TERM=dumb`, `AGENTS_SHELL=1`. Only the owner sees new files (`umask 077`).
- **The input** is empty: a command does not read what you type.
- **Time** is limited: 300 seconds by default, 3600 at most. Then the whole process group gets a signal to finish, and after 2 seconds it is killed.
- **The output** is limited to 256 KiB on `stdout` and the same on `stderr`. The excess is lost, and the reply says so.
- **Privileges** do not grow: `sudo` and setuid programs do not work.

## Sessions

Every command is a separate `bash`, but the commands of one session share the directory and the exported variables. Functions, aliases and variables that are not exported do not carry over.

| Entrance | Session |
| --- | --- |
| `agents-shell` without arguments | one per start |
| `agents-shell-mcp` | one per turn; `new_session` starts a clean one |
| `agents-shell -c` | only with `AGENTS_SHELL_SESSION=ID` |
| `asystem agents_shell shell_exec` | only with `--session ID` |

A session belongs to an account: the same id on another account is another session. Its state lives in the service's memory. It disappears when the service restarts, after 24 hours without use, or when the account opens more than 32 sessions.

**A session runs one command at a time.** A second one gets `session_busy` at once and does not start. Otherwise both would begin from the same state, and the changes of one would be lost. To work in parallel, open a second session.

A background job needs its output redirected, because the service closes it after replying:

```bash
agents-shell -c 'long-job > result.log 2>&1 &'
```

## Client settings

| Variable | Meaning |
| --- | --- |
| `AGENTS_SHELL_TIMEOUT` | time limit in seconds, from 1 to 3600 |
| `AGENTS_SHELL_SESSION` | session id for `-c` and scripts |
| `AGENTS_SHELL_CWD` | with a session: moves it to this directory first |
| `AGENTS_SHELL_SOCKET` | another socket, for testing |

## Exit codes

| Code | Meaning |
| --- | --- |
| the command's code | the command ran |
| 1 | the service does not answer or reported an error |
| 2 | wrong call |
| 75 | the session is busy, the command was not started |
| 124 | time limit exceeded |
| 126 | refused by the policy |

## Your own command policy

Before starting a command the service asks a policy. The default, `AllowAllPolicy`, always agrees. You write your own as a class with one method:

```python
class NoNetworkPolicy(CommandPolicy):
    def check(self, request: ShellRequest) -> PolicyDecision:
        if "curl" in request.command:
            return PolicyDecision.deny("no-network", "The network is closed")
        return PolicyDecision.allow("no-network")
```

Pass it in `ShellApplication(configuration, manifests, policy=...)`. An error in the policy means a refusal. Such a filter is easy to get around, so treat it as an aid, not as protection; the real boundary is the account's rights.

Details of the implementation: [src/agents_shell/README.md](../../src/agents_shell/README.md).
