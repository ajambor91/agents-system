# Design decisions

Short records of the most important choices: what was adopted, why, and what follows from it. When a decision changes, add a new one and note in the old one what replaced it.

## 1. The shell is a separate root service

**Decision.** Agents' commands are run by `agents-system-shell`, not by the OpenClaw process or the shared runtime.

**Why.** A turn takes place in the gateway, on its account. Without an intermediary an agent's command would have the rights of the gateway's owner. Only root can switch users.

**Consequence.** Every command has its sender's rights and leaves a trace in the journal. In return, the shell is the one place all commands pass through, so it has its own unit and its own limits.

## 2. The shell is granted deliberately

**Decision.** An agent runs commands only when its `config.json` contains `"shell_access": true`.

**Why.** A missing entry should give nothing. For many agents, talking is enough.

**Consequence.** Without the grant neither the sudo rule nor the tool is created, and the tool policy closes the detours too.

## 3. Two offices, one principle

**Decision.** The IPC office watches over calls between services, and the data office over the data services. Both share one contract and have separate keys.

**Why.** These are two worlds: Python with identity from the kernel, and Node.js in containers, which cannot ask the kernel. A shared key would extend the effects of one leak to both.

**Consequence.** Two libraries, in Python and in TypeScript, pass the same tests. The rules are in the [authorization contract](../../AUTHORIZATION_CONTRACT.md).

## 4. A separate process holds the agents' keys

**Decision.** An agent has no access to its own key. `agents-system-services` signs for it, on an account without root rights.

**Why.** A key in an agent's home directory could be coaxed out with one clever letter.

**Consequence.** The agent gives an ordinary command, and the kernel vouches for the account. Whoever takes over this one process can, however, sign for everybody, so it has the tightest unit in the system.

## 5. Rights live in the database, decisions come from files

**Decision.** MongoDB keeps the data office's register. Every change also goes to disk as a signed copy, and the services use the copy.

**Why.** A database gives order and history, but it must not be a condition of every answer.

**Consequence.** Without the database, granted rights still work; they just cannot be changed. When the two differ, the database is right, so it confirms a change only after writing it to its journal on the disk. An entry in the database alone, without the office's signature, gives nothing.

## 6. Three stores, three roles

**Decision.** One Redis for conversations, another for the cache, and MongoDB for what is permanent.

**Why.** A cache may throw away old entries; conversations may not. One Redis has one policy for everything.

**Consequence.** More containers, but a full cache will not lose anybody's message.

## 7. OpenClaw stands behind a port

**Decision.** Only one module knows `openclaw` commands: `src/agents_manager_runtime/app/open_claw`.

**Why.** The agents' engine is meant to be replaceable.

**Consequence.** The rest of the system says “add an agent” or “start a turn”. Nothing outside the adapter depends on how OpenClaw behaves.

## 8. Code and settings belong to root

**Decision.** In system mode only root can change `/opt/agents-system` and `/etc/agents-system`.

**Why.** Three services run this code as root, so whoever can change it becomes root.

**Consequence.** Settings are changed with `sudo asystem-reconfigure`, and code with `sudo asystem-reinstall`.

## 9. Installation is a transaction

**Decision.** Every change goes into the journal before it happens, and success is announced only when all services answer.

**Why.** The installer changes accounts and system services. Half an installation is worse than none.

**Consequence.** An error undoes itself. An operation interrupted halfway must first be undone with the command the installer gives.

## 10. A message has its number before it leaves

**Decision.** The `agents-services` program gives a message its number and prints it before sending. The service keeps the message under the sender's name and this number.

**Why.** The connection may break anywhere on the way. A number given further on would be lost together with the answer, and the number of the request itself is new every time, because it guards against something else: a repetition by somebody else.

**Result.** The same command with the same number can be repeated without side effects. The system still repeats nothing by itself.

## 11. A human and an agent are two kinds of user

**Decision.** The data office knows a class `User`, and under it `Human` and `Agent` (`src/authorization_officium/src/users.ts`). A human is whoever decides about rights according to `rules.json`. What they differ in stands in this one file.

**Why.** Today only a human opens rooms, but that is meant to be changeable. Whether an account may open rooms at all is said by an ordinary right to `data/catalog`. The class only says within what bounds.

**Result.** For an agent to open rooms it is enough to grant it the right, without a change in the code. A third kind of user would be a third class.

## 12. Listening asks instead of waiting on an open connection

**Decision.** `agents-services listen` asks every 5 seconds what has changed, and seals the question anew each time. Nobody holds a connection open.

**Why.** A right is checked at every request, so one taken back stops working within 5 seconds. An open connection would have to be watched separately, and a waiting agent would take up a thread of the shared service. A break in the services' work then needs nothing but the next question.

**Result.** News comes a few seconds late. Whether anything was lost on the way is said by the cursor, which the asker gets with every answer.

## 13. The name of a service tells its rank

**Decision.** A service has a title and a subtitle: `officium`, `cancellaria` or `ministerium`. Description: [Ranks of services](ranks.md).

**Why.** The names `app-office` and `app-comm` sounded alike, though the first service decides about all the rights and the second about none.

**Result.** A test checks whether the permissions in the compose file agree with the name. Whoever wants to give a `ministerium` the key of the office has to rename it first.

## 14. The lists of the memory are an office of their own

**Decision.** Silva Rerum keeps the notes in MongoDB; Metrica Regni keeps the lists and searching in a Redis of its own. A note is written before it reaches the lists.

**Why.** Notes are to stay for good, and nobody may change them. The lists are the opposite: they change with every note, and the way of searching will be improved. Apart they do not get in each other's way, and all the lists can be thrown away and made anew at any moment.

**Result.** The lists are behind now and then, so results say when something is not in them yet. The words and titles of the notes lie in a second place, but only in memory, not on a disk.
