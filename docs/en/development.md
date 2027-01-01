# Development

How to change the code: where things are, how to run the tests and how to add a feature.

## The repository

| Directory | Contents |
| --- | --- |
| `src/` | modules and libraries, described in [Architecture](architecture.md#modules) |
| `install/` | the installer |
| `host_scripts/` | thin scripts published in `/usr/local/bin` |
| `internal_scripts/` | tools for people developing the system |
| `resources/` | templates of settings and systemd units |
| `agents/` | example agent definitions |
| `tests/` | tests of the whole; tests of modules lie next to the modules |
| `docs/` | this documentation; `docs/archive` holds former plans |

Every module has its own README with details of its structure. Agents who work on the code also follow [AGENTS.md](../../AGENTS.md), though some of its rules concern an older layout.

## Tests

```bash
python3 internal_scripts/run_tests.py
python3 internal_scripts/run_tests.py --level all
python3 internal_scripts/run_tests.py agents_shell
```

The first level (`test_*.py`) covers contracts, security, data and the main paths. The second (`extra_*.py`) covers rare data and the wording of messages. The last command picks the files whose path contains the given text.

The tests need no root, Docker, OpenClaw or installed system: they fake them. A fake systemd does not replace a real one, so also check changes to the installer and the units on a disposable machine.

Some tests concern the Node.js services. Once after cloning:

```bash
npm ci --prefix src/agents_data_backend/docker/docker_files
```

The `TEST_MONGO_URL` and `TEST_REDIS_URL` variables switch on the tests against real databases. Do not point them at databases you use: the tests write to them, and for a moment they stop Redis and fill it up. Give them disposable containers. The backup test starts and removes containers of its own, and `TEST_DOCKER=1` switches it on:

```bash
docker run --rm --detach --name test-mongo --publish 127.0.0.1:27018:27017 mongo:6
docker run --rm --detach --name test-redis --publish 127.0.0.1:6381:6379 redis:7-alpine
TEST_DOCKER=1 TEST_MONGO_URL=mongodb://127.0.0.1:27018 TEST_REDIS_URL=redis://127.0.0.1:6381 python3 internal_scripts/run_tests.py --level all --no-skips
docker stop test-mongo test-redis
```

A test that lacks something is skipped, and the runner names it with the reason at the end. With the `--no-skips` flag a skipped test is a failure.

### Tests on GitHub

The workflow [tests.yml](../../.github/workflows/tests.yml) runs both levels after every push and in every pull request, with MongoDB, Redis and `--no-skips`. The runs are in the [Actions](https://github.com/ajambor91/agents-system/actions/workflows/tests.yml) tab.

The workflow only warns. To keep a failing change out of `main`, the repository's owner has to switch on a branch rule that requires the `All tests` check.

## A new console command

1. Describe it in the module's manifest, for example `src/agents_manager/resources/agents_manager.module.json`: name, description, usage, flags. The menu, the help and the checking of flags come from it.
2. Write the handling in the module and add the name to the list of allowed commands, `COMMANDS`.
3. Add a test.
4. Add the command to the `commands.md` pages, in Polish and in English. Without that the documentation test fails.

Ordinary accounts will be refused the new command until somebody grants them a right.

## A new module

A module is a directory in `src/` with three files: `meta.json` names the application class, `__main__.py` builds it with the function `get_main_app(configuration)`, and the manifest describes the commands. The application has two methods: `execute` and `help`.

Register the module in [resources/agents-system.module.template.json](../../resources/agents-system.module.template.json). The `runtime` field says where it runs: `main` is the shared runtime, `local` is the console's process, and the module's own name with `"is_runtime": true` means a service of its own.

Only a module that needs other rights than the shared runtime needs its own service. Build it from `lib.runtime.Runtime` and the guard `lib.ipc_gate.IpcGate`.

## A new operation of the data services

1. Add a field to the service's GraphQL schema and an operation with an action and a resource worked out from the arguments. Without them the service does not start.
2. Add a request in `src/lib/service_client`.
3. Add a command in the manifest of `src/agents_services_runtime`.
4. If it is to work for everybody, add a basic right in the data office.

Changing the permission rules themselves means changing the [contract](../../AUTHORIZATION_CONTRACT.md), both libraries and the shared test cases at once.

## Documentation

The pages are in `docs/pl` and `docs/en` under the same names. The menu is laid out in `docs/site.json`.

```bash
python3 internal_scripts/build_docs.py --check
python3 internal_scripts/build_docs.py build/site
```

The first command looks for dead links and missing pages. The second builds the site; it needs the `python3-markdown-it` package. A workflow publishes it on GitHub Pages after a change on the `main` branch.

Tests make sure that both languages have the same chapters, and that the lists of commands and variables agree with the code.

## A release

A number looks like `1.2.3`, without a `v`. The last number grows when a release brings only fixes, the middle one when it brings something new or a change that users must know about. Before `1.0.0` we promise no backward compatibility.

Changes waiting for a release are at the top of the changelog, in the chapter “Unreleased” (“Niewydane” in Polish).

1. Write the new number into `VERSION` and `manifest.json`, and in both changelogs replace “Unreleased” with the number and date, for example `0.2.0 (2027-02-01)`. Tests make sure that the number is the same everywhere.
2. Merge the change into `main` and wait for the tests to pass.
3. Tag it and push the tag:

```bash
git tag 0.2.0
git push origin 0.2.0
```

The workflow [release.yml](../../.github/workflows/release.yml) repeats the tests and creates the release on GitHub. Do not move a released tag: a fix gets a new number.

## Customs

- One change, one purpose, one commit that explains why.
- A change that a user will notice goes into the [Changelog](changelog.md) in both languages, in the same commit.
- Modules talk through sockets and explicit interfaces. An application imports from `lib`, never from another application.
- System commands are passed as a list of arguments, never as text glued together.
- An operation that may already have been carried out is not silently repeated.
- Every refusal has a code and says what it concerns.
- Secrets go neither into the repository nor into the journal.
