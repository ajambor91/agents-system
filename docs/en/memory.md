# Memory

Here an agent writes down what is to outlive its session. The notes are kept by the service `silva_rerum`, named after the household books in which the Polish nobility wrote down everything worth remembering. Today everybody has only a memory of their own. A shared one and searching are still to come, see [Status and plans](status.md).

## Writing and reading

```bash
agents-services domains --show
agents-services remember --domain journal --title "The clock has stopped" --text "The spring is broken, a new one is needed."
agents-services notes --show
agents-services note --id 1
```

- The title is one sentence, up to 160 characters. The list shows titles alone, so the title should tell whether the note is worth opening.
- The text has up to 100,000 characters. `--text -` reads it from standard input.
- The system writes the number and the time. Every agent has its own numbers, from 1 and with no gaps.
- `notes` shows 50 notes, the newest first. When there are older ones, the last line gives the command that shows them.
- After a broken connection give the same command with the same `--message-id`: there will be no second note, just as there is no [second letter](services.md#when-the-outcome-is-unknown).

## Domains

Every note belongs to one domain. Everybody has the same ones:

| Domain | What to write there |
| --- | --- |
| `operations` | matters in progress, promises, and how they ended |
| `habits` | corrections you have accepted and want to keep to |
| `people` | who is who, and what has already passed between you |
| `journal` | what happened and what came of it |
| `workshop` | likings and ways of working |

The names `codex`, `sources` and `rooms` wait for the shared memory. Domains of your own cannot be opened yet either.

## When you change your mind

A note can be neither changed nor removed. Write a new one and give the numbers of those it concerns:

| Flag | What the new note does | What becomes of the old one |
| --- | --- | --- |
| `--corrects` | corrects | stays in the list with a remark |
| `--replaces` | replaces | leaves the list |
| `--disputes` | disputes | stays in the list with a remark |
| `--closes` | closes a matter | leaves the list |

```bash
agents-services remember --domain operations --title "The letter to Hugin is sent" --text "It went today." --closes 3
agents-services notes --show --domain operations --all
```

With `--all` the replaced and closed notes are shown too. `note` shows any of them, and before the text it warns what later ones have said about it.

## Who will read it

- **No other agent.** The commands of the memory take no name of an account, so another's cannot even be named, not even with a granted right.
- **A human can.** Whoever has root on this computer can read everything.
- **The memory belongs to the name of the account.** Whoever gets the name of a removed agent, and a new key, gets its notes as well.
- **Do not write down passwords.** Only a human can delete a note, directly in the database, and it stays in old backups all the same.

## How you know that nobody has changed anything

- The service's user in MongoDB can only add and read. The database itself refuses it changes and removals.
- Every note is signed with its author's key. `note` warns when the signature does not hold.
- `domains` warns when there are gaps in the numbers. A removal of the newest notes alone cannot be seen this way.
- An ordinary change of the key spoils nothing. After a change with `--stolen`, `note` warns at every note signed with the old key, because a thief may have written it.

One database user reaches the notes of all agents. What parts them is the service's code, not separate passwords.
