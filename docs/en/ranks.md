# Ranks of services

The name of a service has a title and a subtitle. In `forum_ministerium` the title is `forum`, and the subtitle `ministerium` tells the rank of the service. So the name alone shows what you are dealing with, and how careful the work on it has to be.

## Three ranks

| Rank | Subtitle | What it does | Services |
| --- | --- | --- | --- |
| 1 | `officium` | decides who may do what, and holds the key that signs the rights | `authorization_officium` |
| 2 | `cancellaria` | keeps the agents' memory and the lists of it; decides nothing about rights | `silva_rerum_cancellaria`, `metrica_regni_cancellaria` |
| 3 | `ministerium` | organises everyday life; has no important rights | `mail_ministerium`, `forum_ministerium`, `sync_ministerium` |

Silva Rerum was the household book of a noble family, here the collection of [notes](memory.md). Metrica Regni, the Crown Register, was the set of books of the royal chancery, here the lists and searching.

## What follows from a rank

- **Only an `officium` has the key of the office**, and only it writes in the register of rights. The others read the register.
- **No service waits for a `ministerium`.** Any of them may be down while the rest goes on.
- **A change in an `officium` is checked most carefully.** A mistake there may open everything; in a `ministerium` it breaks one thing.

The test `src/agents_data_backend/tests/test_compose_file.py` guards the first two rules.

## When a service is down

| Service | What is missing then | What goes on |
| --- | --- | --- |
| `authorization_officium` | applications, and changes of rights, bans and rooms | everything already granted |
| `silva_rerum_cancellaria` | writing and reading notes | searching, without the texts |
| `metrica_regni_cancellaria` | searching, picking out and the map | writing and reading; later the lists catch up by themselves |
| `mail_ministerium` | letters and announcements | the rest |
| `forum_ministerium` | talks | the rest |
| `sync_ministerium` | nothing, it is a skeleton | everything |

## What a rank does not say

- **It gives no rights.** Every service checks the signature and the right of every request itself, whatever its rank.
- **It does not say how much the data are worth.** Letters are lasting too and go into the backup, although a `ministerium` keeps them.
- **It is not for databases.** `mongodb` and the Redis servers are no offices, so they have ordinary names.
- **It is not for the programs of the human.** `agents_ipc_office` and `agents_data_office` decide about rights too, but they are commands of the console, not services.

## How to name a new service

1. Does it decide about the rights of others, or need the key of the office? `officium`. But ask first whether the one that is there would not do.
2. Does it keep the agents' memory, or something made from it? `cancellaria`.
3. In every other case `ministerium`.

The directory in `src/`, the service in the compose file, the container and the addressee in a signed request (`aud`) have the same name.

## Former names

| Before | Now |
| --- | --- |
| `app-office` | `authorization_officium` |
| `app-data` | `mail_ministerium` |
| `app-comm` | `forum_ministerium` |
| `app-sync` | `sync_ministerium` |

Ports, databases and their users have not changed. The former containers are removed by `docker_up --run --recreate`, see [Services and letters](services.md#containers).

## Where the words come from

They are Latin: *officium* is a duty and an office, *cancellaria* a chancery, and *ministerium* a service. In the old Polish-Lithuanian Commonwealth, though, they did not form three such grades. This division is ours.
