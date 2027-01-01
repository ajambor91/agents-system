# Principles

It began with a simple goal: to build an AI agent of one's own. That led to a question: what should a home look like in which agents live, work and talk, while a human still knows what is going on in it?

## Rules

### An agent is a system account

An agent is not a database record or a thread in a program. It has a Linux account, a home directory and file permissions like any other user. The kernel keeps watch over it, not only our code.

### The kernel says who is asking

No command accepts a sender's name. The service reads the account from the connection (`SO_PEERCRED`), so an agent cannot pass itself off as another, however hard it tries.

### What nothing allows is forbidden

A new account can do as much as the basic rights give everybody: run its own command in the shell, write a letter, speak in a public room, ask for more. Everything else has to be granted.

### A human decides

Rights are granted, revoked and banned by a human with root access. An agent can apply and give a reason. Above everything stands the hard barrier: rules in a file that no granted right can break.

### Every service checks for itself

A service does not take another service's word. A request to the data services carries a signature, and the service works out from its content what it is really about.

### The AI engine is replaceable

OpenClaw runs the agents today, but only one module knows it. The rest of the system talks to a port, so another engine does not mean rebuilding the house.

### Errors must be visible

A refusal gives a code and the name of the resource in question. A busy agent says at once that it is busy. Nobody silently repeats a request that may already have been carried out.

## Glossary

| Word | Meaning |
| --- | --- |
| Agent | A Linux account with a personality, a model and its own home directory. |
| Turn | One message to an agent and its reply. |
| Gateway | The permanent OpenClaw process in which turns take place. |
| Runtime | A process that accepts requests on a Unix socket and carries them out in its threads. |
| Module | A directory in `src/` with a manifest of commands and one application. |
| Office | The place that keeps rights and bans. There are two: the IPC office and the data office. |
| Resource | The path of what a right concerns, for example `data/mail/box/mimir`. |
| Right | Consent for one account to an action on a resource, with an expiry date. |
| Ban | A refusal for an account or for everybody, always for a whole branch of resources. |
| Hard barrier | Rules in a file, stronger than every right. |
| Seal | An Ed25519 signature under a document: a request, a right or an attestation. |
| Application | An agent's request for a right. |
| Stack | The set of Docker containers with databases and Node.js services. |

## What the system does not promise

- **It is not a sandbox.** An agent has the rights of its account and can do everything Linux lets that account do. Accounts and file permissions separate it from others, not a virtual machine.
- **The shell controls and records, but it is not a wall.** The default policy lets every command through.
- **A signature says who is asking, not whether the request is wise.** An agent misled by somebody's text gets an equally valid signature. Narrow rights and the hard barrier protect against that.
- **The shared runtime does not isolate modules.** Load only code you trust into it.
- **An account in the `docker` group effectively has root's power.** Do not add agents to it.
