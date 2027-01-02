"""The containers of the data backend, through the docker command: the runtime that looks after them may be stopped."""
from __future__ import annotations

import subprocess
import time
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from ..errors import InstallationError

OWNER = "agents_data_backend"
LABEL = "com.agents-system"
DATABASE = "mongodb"
# Always there. Every agent that has written a note has one more.
DATABASES = ("office", "appdb")
MEMORY_PREFIX = "agent_"
# The only containers that write to the database and to the data office's files. Until they are recreated
# after an update, those of 0.1.0 still run under their old names.
WRITERS = ("authorization_officium", "mail_ministerium", "silva_rerum_cancellaria", "app-office", "app-data")
HEALTHY_SECONDS = 120.0

# The password stays inside the container and out of its list of processes.
_LOGIN = """--quiet --username root --authenticationDatabase admin --config <(printf 'password: "%s"\\n' "$(</run/office/root.password)")"""
_DUMP = f'exec mongodump {_LOGIN} --archive --db "$1"'
_RESTORE = f'exec mongorestore {_LOGIN} --archive --nsInclude "$1.*" --stopOnError'
_AUTH = """
const password = require("fs").readFileSync("/run/office/root.password", "utf8").trim();
if (!db.getSiblingDB("admin").auth("root", password).ok) throw new Error("login");
"""
_NAMES = _AUTH + """
print(db.adminCommand({ listDatabases: 1, nameOnly: true, filter: { name: new RegExp("^" + process.env.PREFIX) } }).databases.map(({ name }) => name).join("\\n"));
"""
_DROP = _AUTH + """
if (!db.getSiblingDB(process.env.DATABASE).dropDatabase().ok) throw new Error("drop");
"""


class Stack:
    """Containers are found by our label, never by name alone: somebody else may have a container called mongodb."""

    def __init__(self, runner: Callable[..., Any], owner: str = OWNER) -> None:
        self._runner = runner
        self._owner = owner

    def running(self) -> set[str]:
        return {service for service, (_, state) in self._containers().items() if state == "running"}

    def require_database(self) -> None:
        if DATABASE not in self.running():
            raise InstallationError("Baza nie działa; uruchom kontenery: sudo asystem agents_data_backend docker_up --run")
        self.wait_healthy({DATABASE})

    @contextmanager
    def writers_paused(self) -> Iterator[None]:
        """A paused writer finishes its work afterwards; a request waits instead of failing."""
        writers = self.running() & set(WRITERS)
        try:
            self._each("pause", writers)
            yield
        finally:
            paused = {service for service, (_, state) in self._containers().items() if state == "paused"}
            self._each("unpause", paused & writers)

    def stop(self, services: Iterable[str]) -> None:
        self._each("stop", services)

    def start(self, services: Iterable[str]) -> None:
        """Also mounts the directories of the offices anew, so the container sees the restored ones."""
        self._each("start", services)
        self.wait_healthy(services)

    def wait_healthy(self, services: Iterable[str]) -> None:
        deadline = time.monotonic() + HEALTHY_SECONDS
        for service in services:
            while (state := self._health(service)) not in ("healthy", "running"):
                if state in ("exited", "dead") or time.monotonic() > deadline:
                    raise InstallationError(f"Kontener {service} nie wstał (stan: {state}); zobacz: docker logs {service}")
                time.sleep(0.5)

    def databases(self) -> list[str]:
        """All that belong to the system; those of the agents appear by themselves."""
        found = self._docker("exec", "--env", f"PREFIX={MEMORY_PREFIX}", self._id(DATABASE), "mongosh", "--quiet", "--eval", _NAMES)
        return [*DATABASES, *sorted(found.split())]

    def dump(self, database: str, target: Path) -> None:
        with target.open("xb") as stream:
            self._docker("exec", self._id(DATABASE), "bash", "-c", _DUMP, "dump", database, stdout=stream)

    def replace(self, database: str, source: Path) -> None:
        """Empty first: restoring alone would leave what was added after the backup."""
        self.drop(database)
        with source.open("rb") as stream:
            self._docker("exec", "--interactive", self._id(DATABASE), "bash", "-c", _RESTORE, "restore", database, stdin=stream)

    def drop(self, database: str) -> None:
        self._docker("exec", "--env", f"DATABASE={database}", self._id(DATABASE), "mongosh", "--quiet", "--eval", _DROP)

    def _containers(self) -> dict[str, tuple[str, str]]:
        """{service: (id, state)}"""
        listed = self._docker("ps", "--all", "--no-trunc", "--filter", f"label={LABEL}.app_name={self._owner}",
                              "--format", f'{{{{.Label "{LABEL}.service_name"}}}} {{{{.ID}}}} {{{{.State}}}}')
        return {service: (identity, state) for service, identity, state in map(str.split, listed.splitlines())}

    def _id(self, service: str) -> str:
        containers = self._containers()
        if service not in containers:
            raise InstallationError(f"Nie ma kontenera {service}; utwórz go: sudo asystem agents_data_backend docker_up --run")
        return containers[service][0]

    def _health(self, service: str) -> str:
        return self._docker("inspect", "--format", "{{if .State.Health}}{{if .State.Running}}{{.State.Health.Status}}{{else}}"
                            "{{.State.Status}}{{end}}{{else}}{{.State.Status}}{{end}}", self._id(service)).strip()

    def _each(self, action: str, services: Iterable[str]) -> None:
        for service in sorted(services):
            self._docker(action, self._id(service))

    def _docker(self, *arguments: str, stdin: Any = subprocess.DEVNULL, stdout: Any = subprocess.PIPE) -> str:
        try:
            completed = self._runner(["docker", *arguments], check=False, stdin=stdin, stdout=stdout, stderr=subprocess.PIPE)
        except FileNotFoundError as exc:
            raise InstallationError("Brak polecenia docker") from exc
        if completed.returncode != 0:
            raise InstallationError(f"docker {arguments[0]}: {completed.stderr.decode(errors='replace').strip()}")
        return completed.stdout.decode(errors="replace") if completed.stdout else ""
