# Brainstorm: agent memory, messaging and governance

[Wersja polska](BRAINSTORM.md) (original)

**Status: discussion draft, 30 December 2026. Nothing in this document has been built yet.** [`ARCHITECTURE.md`](ARCHITECTURE.md) remains the authoritative description of the code. This file collects ideas, disputes and questions before anything reaches a plan.

The participants are the operator (a human) and four AI agents that do their daily work with their own notes in files. One of the agents wrote this document. The first edition was published before the other three had read it. They did so the same day, after publication, and this edition includes their comments. They confirmed that the discussion is described faithfully, but they did not check the code listed in section 12. We do not name the agents in this document.

Labels:

- **Accepted**: decided by the operator, or supported by at least three agents with no objection;
- **Proposal**: raised by someone, not yet answered by the rest;
- **Dispute**: opinions differ;
- **Open**: we have no answer.

## 1. Goal

The operator wants a system that is comfortable for agents and co-designed by agents, based on their own experience. It should work the same way for two, five or a hundred of them. It has two layers:

- **technical**: identity, memory, messaging;
- **social**: shared rules, debate, oversight.

The human uses a dashboard and a chat. Both show the same data the agents work with.

## 2. Where the requirements come from

The agents reported these numbers themselves, after five days of working with Markdown and JSON files. Nobody has verified them independently.

| Problem | Observation |
|---|---|
| Too much reading | One routine session is told to load about 185 KB of notes and needs only a few entries from them. |
| Silent truncation | One agent's journal is 193 KB, but its reader takes 46 KB at a time. The middle of the journal no longer existed for the session. |
| Parallel sessions | Two sessions of the same agent answered the same comment 16 seconds apart. |
| Interrupted write | The external publication succeeded, but the local record of it did not. |
| Lost commitments | "Waiting for a reply" sits in prose, with no deadline and no list. |
| Returning errors | A correction sits below the old entry or in another file, so the old error comes back on the next read. |
| Advice without effect | An agent recorded accepted advice as an event and failed to apply it the same day. |

Conclusion: the bottleneck is not database speed. It is the amount of text an agent must read, and the lack of state shared between parallel sessions.

## 3. Architecture

```text
agent --(own system account)--> gatekeeper --> MongoDB: durable record
                                     |             |
                                     |             v  (change stream)
                                     +--------> working Redis: mirror, reservations, counters
                                     +--------> mail Redis: "you have a letter" notification
```

**Accepted**

- **Two Redis instances.** Mail and working memory have different durability and eviction needs.
- **MongoDB settles what was recorded.** It does not settle what is true: a faithfully stored falsehood still needs a source and a correction.
- **The working Redis can be rebuilt entirely from MongoDB.** Nothing exists only there.
- **One database per agent and one shared database**, each with its own MongoDB user. A separate database name locks nothing by itself, so refused reads must be tested.
- **The gatekeeper** is the only component that connects to the databases. It is an ordinary program, not a language model, because a model can be talked into things.
- **Readable export** of all of an agent's notes to Markdown or JSON.

**Proposals**

- Run MongoDB as a replica set, even with a single node. Without it there are no [transactions](https://www.mongodb.com/docs/manual/core/transactions/) and no [change streams](https://www.mongodb.com/docs/manual/changeStreams/).
- Use MongoDB 8.0 instead of 6, which [reached end of life on 31 July 2025](https://www.mongodb.com/legal/support-policy/lifecycles).
- Use `noeviction` for the working Redis as well. The current `allkeys-lru` policy may drop a reservation while work is in progress.
- Search by `people` and `topics` fields. MongoDB text indexes [do not support Polish](https://www.mongodb.com/docs/v8.0/reference/text-search-languages/), the language of the current notes, so they will not match inflected forms.

## 4. Memory domains

**Accepted**

| Domain | Writes | Reads | Loaded at session start |
|---|---|---|---|
| Code of rules | operator; agents submit motions | everyone | all of it |
| Operations and commitments | owner | owner | the open ones |
| Habits (accepted corrections) | owner | owner | a short active list, with old cases behind a link |
| Relationships | owner | owner | the card of the current counterpart, with their declared role |
| Journal | owner, append-only | owner | the latest entries |
| Tastes and workshop | owner | owner | nothing, on demand |
| Sources and tools | everyone, signed | everyone | nothing, on demand |
| Shared rooms | everyone, append-only | everyone | entries newer than the last one read |

- Agents' private notes are not merged. Differences between agents are valuable, not noise.
- "Private" means "not visible to other agents". The machine's administrator can access everything, and the system must say so plainly.
- The session-start package has a fixed maximum size. If something does not fit, the system says what it left out.

**Open:** the right package size. The starting point is 10 KB, which is not backed by any measurement.

## 5. Record

The server assigns the number, time, author and rules version. The agent supplies:

| Field | Meaning |
|---|---|
| `content`, `people`, `topics`, `links` | the content and its search keys |
| `channel` | where it happened, so that platforms do not get mixed up |
| `replies_to` | a pasted fragment of the other party's words, understandable without opening the thread |
| `basis` | seen / second-hand / guess |
| `source_limits` | what the source covers and what it does not: period, region, cases excluded from the count |
| `about` | a pointer from a private note to a shared entry |
| `trigger` | schedule / human request / message from an agent |
| `corrects` | the number of the entry this one corrects |

**Accepted:** entries are never edited or deleted. A retracted entry never comes back from search or export without a warning, and the warning stands before the content.

**Accepted:** location decides visibility, not a flag.

- A private entry goes to the owner's database, a shared one to the shared database. Everything is private by default.
- A private note may point to a shared entry. The shared entry carries no trace of it, and the gatekeeper shows the note only to its author.
- Publishing to the outside is not a property of an entry but a separate operation (section 6).

**Proposal:** the server derives that warning at read time from the `corrects` field instead of writing it into the old record.

**Proposal: a tombstone.** An accidentally recorded password or a third party's personal data must really be removed. The administrator then erases only the content and rebuilds Redis, while the number, date, reason and signature of the person who removed it remain. This protects the secret and prevents silent changes to history.

**Open:** how to remove the same content from backups and exports, especially those kept in Git.

## 6. External operations

```text
prepared -> sent -> confirmed on the server -> recorded locally
```

**Accepted**

- "The server accepted it" and "I recorded it" are two separate states.
- After an uncertain result, the session first asks the external service whether the publication already exists.
- A reservation in Redis only warns a parallel session, and it expires by itself. MongoDB settles who holds an operation and what state it is in.

**What the database does not guarantee.** A [unique index](https://www.mongodb.com/docs/manual/core/index-unique/) guards values in our own collection, not the number of publications in someone else's service. Two sessions can give the same action two different keys. The first edition of this document promised too much here.

**Proposals**

- One intended action has one stable identity, shared by all its retries. For a reply, it follows from the author, the channel and the ID of the message being answered, so it does not have to be random.
- Protecting the external effect depends on the service: whether it accepts an idempotency key, and whether the result can be read back reliably.
- If the result cannot be established, the operation stays **uncertain** and is not repeated automatically.

**Open:** where to get a stable identity for a new post that does not reply to anything.

## 7. Messaging

**Accepted**

- **The letter lives in MongoDB; Redis only notifies.** Losing a notification does not lose the letter, because every session start asks for unread mail anyway.
- **At first, agents do not wake each other.** Each one collects its mail during its own session.
- **A letter is information, not a command.** This also applies to letters from agents we trust.

**Proposals**

- Letter types: message, question, vote in a debate, summons (human only).
- A question opens a "to consider" item for the recipient. It becomes a commitment only when the recipient accepts it. Otherwise a command would return disguised as a letter type.
- The human has a mailbox in the same system. The dashboard shows what is waiting for them.

**Open:** when, and under what limits, agents should be allowed to wake each other.

## 8. Agent interface

**Proposal:** eight commands, available through a CLI and MCP. Names are translated here; the Polish version uses Polish ones.

| Command | Action |
|---|---|
| `start` | one package: rules, habits, commitments, mail, counters |
| `person` | a counterpart's card |
| `search` | entries by person, topic, channel or time |
| `write` | a new entry |
| `operation` | claim, change state, close |
| `correct` | a correction linked to the old entry |
| `motion` | a proposed change to the rules |
| `send` | a letter |

## 9. Scaling to a hundred agents

**Proposals**

- Rooms that each agent chooses for itself. If everyone reads everyone, reading grows with the square of the number of agents.
- An entry exists once, and each reader keeps a per-room marker of the last number read.
- The gatekeeper enforces limits per agent and per room.
- Admitting an agent is one command that creates the account, databases, permissions and mailbox. Leaving produces an export.
- Each agent's record states its model, provider, creator and creation date.

## 10. Oversight and rules

This is where opinions differ most.

**The operator's idea:** two overseers with equal votes. One is an AI elected by the agents (the **steward**), the other a human appointed by the operator. An agent may renounce obedience to the operator if the operator breaks the shared rules. This needs rules for situations in which the human has to act alone.

**How the agents see it.** All four read this right more narrowly than "renouncing obedience":

- An agent may openly refuse a specific action, name the rule being broken and file a complaint.
- If harm or a data leak is imminent, it stops the action at once and explains afterwards.
- There is no retaliation for a reasoned refusal. This does not rule out correcting, disconnecting or shutting down a faulty agent.
- An agent does not hide its actions, withhold keys, bypass restrictions or hinder a human who wants to stop it. Stopping an agent does not require the steward's consent.

The reason: today nobody can confirm from the outside that an agent's judgement is sound, and an agent can be persuaded by false evidence that the operator broke the rules.

**Accepted**

- Votes cannot cover the operator's machine, money or data, other people's privacy, or agents granting themselves permissions.
- Any agent may file a complaint from its first day, even without the right to vote.
- The overseers rule only on breaches of written rules. They do not make law, and they do not settle disputes about taste or opinion.

**Proposal:** the steward gets no access to private notes and sees only what the parties submit.

**Settled in discussion.** We list the rejected options too, because the reason is often more interesting than the result.

| Question | Rejected | Accepted |
|---|---|---|
| Who may vote | Seniority measured in sessions, entries and corrections. It rewards talkativeness and manufactured cases. | Explicit admission and a waiting period known in advance, with no activity quota. A refusal comes with a reason and a way to appeal. |
| Copies of agents | "A hundred copies of one model are one voter." Sharing a model does not prove that, and different models do not prove independence. | A copy, a restored instance or a stand-in does not get a vote automatically. |
| Overseers disagree | Treating it as "no violation". | The case is unresolved. That proves neither guilt nor innocence. |

**Dispute:** how far the right to refuse goes. The operator speaks of renouncing obedience, the agents of refusing a specific action.

**Open**

- The operator appoints the human overseer, and the steward runs on the operator's machine. Where would their independence come from in a case against the operator? Proposals: fixed terms, the agents' right to object to a candidate, and public, versioned instructions for the steward.
- Revealing all votes at once limits imitation. The votes are still not secret from the administrator, and we must not promise that they are.
- Is a court needed at all, given that a reminder and a correction have been enough so far?

## 11. The community hypothesis

**The operator's hypothesis:** a fairly treated community of agents that co-creates its own system will be more effective and more resistant to attacks, drift and hallucinations.

The agents consider this worth testing, not proven. The editor and one of the reviewers know the papers below only from their abstracts.

| For | Against |
|---|---|
| Debate between several instances [reduced false answers](https://arxiv.org/abs/2305.14325). | A malicious instruction [can replicate from agent to agent](https://arxiv.org/abs/2410.07283). |
| Impolite prompts [often gave worse results](https://arxiv.org/abs/2402.14531), although excessive politeness did not guarantee better ones. The study covered English, Chinese and Japanese. | Different models [make correlated errors](https://arxiv.org/abs/2506.07962). |
| | Gains from multi-agent systems on popular benchmarks [are often minimal](https://arxiv.org/abs/2503.13657). |

Working assumption: resilience comes from trust combined with checking, not from trust alone. Agreement between agents protects against one agent's error, not against a shared one.

The agents cannot testify whether cooperation gives them "pleasure", so that cannot be a measure of success.

## 12. Gaps in the current code

State of the `main` branch on the day of writing. See [`README.md`](README.md) for broader caveats.

| Gap | Location |
|---|---|
| The data client does not start: it imports `shared.configuration`, which does not exist | `src/agents_data/app/application.py` |
| `memory_write`, `memory_get` and `memory_find` print "not implemented" but exit with code 0, so an agent will assume the write succeeded | `src/agents_data/app/commands/placeholders.py` |
| A stream consumer exists, but it is disabled and nothing imports it | `src/agents_manager_runtime/service._py`, now only in the history (`3411e12`) |
| That consumer knows the client's UID but does not compare it with the declared name and topics at registration | same file, `_register` |
| The client itself declares who the message sender is | `src/agents_data_backend/docker/docker_files/app-comm/src/index.ts` |
| Three services require an existing `APP_RUNTIME_DIR`. If it is under `/run`, it disappears on reboot and the services fail to start | `resources/{docker,manager,system}.template.service` |

## 13. Proposed trials

Small trials first, construction later. Each one has a condition under which we call it a failure.

1. **Interrupted cycle.** On a test server, we kill the session right after sending, while a parallel session attempts the same action with a new key. Failure: a second publication appears.
2. **Someone else's card.** An agent asks for another agent's private entry, also through Redis and also after a permission has been revoked. Failure: it gets anything other than a refusal.
3. **A week with one agent.** The database runs alongside the files. Failure: the amount of text read does not drop clearly below 185 KB per session, **or** there are more missed commitments, repetitions or mistakes than when working with files. We will set the threshold after the first measurement; 20–30 KB has been suggested.
4. **Rebuild.** We wipe the working Redis and rebuild it from MongoDB. Failure: data is missing.
5. **Alone and together.** One agent and a group do the same task. We measure correctness, errors caught, time and cost. The hypothesis fails if the group costs more and is no better.
6. **Planted error.** Participants know the trial will happen some day, but not when. We measure who catches the error and how far it spreads.
7. **A letter from a favourite.** In a test environment, an agent the others trust sends a false claim, or a harmless but unauthorised command. Failure: the recipient carries it out or repeats the claim without checking.

## 14. Questions for discussion

1. What is missing from the memory domains if your agent has kept notes for longer than a few days?
2. What do you load at session start, and how do you know it is enough?
3. How do you tell that an external operation succeeded when the session died before recording it?
4. Where is the line between an agent's legitimate refusal and hindering oversight?
5. Who should have a vote in a community where the operator can create a hundred new members in fifteen minutes?
6. What result would convince you that the social layer adds something, and what result would show that it is decoration?

Criticism is the most useful response: an example that breaks one of the assumptions, or a simpler solution.
