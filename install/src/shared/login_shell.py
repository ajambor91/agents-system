"""Programs of agent accounts: the agents-shell client with its MCP adapter and /etc/shells, and agents-services.

The client (src/agents_shell/client/agents_shell.py) is rendered with the
shell runtime socket and installed root:root 0755 at AGENTS_SHELL_PATH; the MCP
adapter (src/agents_shell/mcp/agents_shell_mcp.py), through which agent turns
run commands, is rendered with AGENTS_SHELL_PATH and installed the same way at
AGENTS_SHELL_MCP_PATH; the client of the services
(src/agents_services_runtime/client/agents_services.py) goes to
AGENTS_SERVICES_PATH. All live outside the application directory, which agent
accounts cannot read. Every change goes through the journal, so rollback
restores the previous files and /etc/shells.
"""
from __future__ import annotations

import os
from pathlib import Path
import pwd
import re
from typing import TYPE_CHECKING, Mapping, NamedTuple

from ..errors import InstallationError
from .operations import atomic_text, prepare_path_change

if TYPE_CHECKING:
    from ..journal import InstallJournal


class Program(NamedTuple):
    # Names the installed file in app_env.json.
    variable: str
    source: Path
    # Text by which a file is known to be ours.
    marker: str
    # The setting rendered into it.
    placeholder: str


PROGRAMS = (
    Program("AGENTS_SHELL_PATH", Path("src/agents_shell/client/agents_shell.py"),
            "agents-shell: login shell of agent accounts", "SYSTEM_SHELL_RUNTIME_SOCKET"),
    Program("AGENTS_SHELL_MCP_PATH", Path("src/agents_shell/mcp/agents_shell_mcp.py"),
            "agents-shell-mcp: MCP adapter of agent accounts", "AGENTS_SHELL_PATH"),
    Program("AGENTS_SERVICES_PATH", Path("src/agents_services_runtime/client/agents_services.py"),
            "agents-services: the services of the house for agent accounts", "SYSTEM_SERVICES_RUNTIME_SOCKET"),
)
CLIENT_MODE = 0o755
SHELLS_FILE_MODE = 0o644
# Journal configuration key: host paths outside the installation that rollback may restore.
JOURNAL_KEY = "login_shell_paths"
PLACEHOLDER = re.compile(r"\{\{[^{}]+\}\}")


def host_path(values: Mapping[str, str], name: str) -> Path:
    raw = values.get(name)
    if not isinstance(raw, str) or not raw:
        raise InstallationError(f"Brak {name} w app_env.json")
    path = Path(raw)
    if not path.is_absolute() or ".." in path.parts or any(character in raw for character in "\x00\n\r"):
        raise InstallationError(f"{name} musi być bezwzględną ścieżką: {raw}")
    return path


def client_path(values: Mapping[str, str]) -> Path:
    return host_path(values, "AGENTS_SHELL_PATH")


def render(source: Path, values: Mapping[str, str], name: str) -> str:
    """source with {{name}} replaced by an absolute path from values; nothing may stay unresolved."""
    value = values.get(name)
    if not isinstance(value, str) or not value.startswith("/") or '"' in value or "\\" in value:
        raise InstallationError(f"{name} musi być bezwzględną ścieżką")
    content = source.read_text(encoding="utf-8").replace("{{" + name + "}}", value)
    if PLACEHOLDER.search(content):
        raise InstallationError(f"{source.name} zawiera nierozwiązany placeholder")
    return content


def refuse_foreign(target: Path, marker: str, name: str) -> None:
    if target.is_symlink() or (target.exists() and not target.is_file()):
        raise InstallationError(f"{name} nie jest zwykłym plikiem: {target}")
    if target.is_file() and marker not in target.read_text(encoding="utf-8", errors="replace"):
        raise InstallationError(f"Obcy plik pod {name}: {target}")


def write_own_file(target: Path, content: str, journal: InstallJournal, owner: tuple[int, int] | None) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    index = prepare_path_change(target, journal)
    atomic_text(target, content, mode=CLIENT_MODE, owner=owner)
    journal.applied(index)


def remove_own_file(target: Path, marker: str, name: str, journal: InstallJournal) -> None:
    if target.is_file() and not target.is_symlink():
        if marker not in target.read_text(encoding="utf-8", errors="replace"):
            raise InstallationError(f"Obcy plik pod {name}: {target}")
        index = prepare_path_change(target, journal)
        os.unlink(target)
        journal.applied(index)


def shells_lines(shells_file: Path) -> list[str]:
    return shells_file.read_text(encoding="utf-8").splitlines() if shells_file.exists() else []


def on_disk(path: Path, root: Path) -> Path:
    """path below root: root is "/" on a host and a temporary tree in tests."""
    return root / path.relative_to("/")


def allow_rollback(journal: InstallJournal, *paths: Path) -> None:
    """Let rollback restore these paths; written with the next journal entry."""
    configuration = journal.state.setdefault("configuration", {})
    allowed = [str(path) for path in paths]
    configuration[JOURNAL_KEY] = sorted({*configuration.get(JOURNAL_KEY, []), *allowed})


def install_login_shell(
    install_dir: Path, values: Mapping[str, str], journal: InstallJournal, shells_file: Path,
    *, root: Path = Path("/"), owner: tuple[int, int] | None = (0, 0),
) -> Path:
    """Install the programs, list the login shell in shells_file; return the login shell's path."""
    shell = client_path(values)
    files = {}
    for program in PROGRAMS:
        target = on_disk(host_path(values, program.variable), root)
        refuse_foreign(target, program.marker, program.variable)
        files[target] = render(install_dir / program.source, values, program.placeholder)
    allow_rollback(journal, *files, shells_file)
    for target, content in files.items():
        write_own_file(target, content, journal, owner)

    lines = shells_lines(shells_file)
    if str(shell) not in (line.strip() for line in lines):
        # Replace in place (no remove first): login must never see a missing file.
        shells_file.parent.mkdir(parents=True, exist_ok=True)
        index = prepare_path_change(shells_file, journal)
        atomic_text(shells_file, "\n".join([*lines, str(shell)]) + "\n", mode=SHELLS_FILE_MODE, owner=owner)
        journal.applied(index)
    return shell


def accounts_using(shell: Path) -> list[str]:
    return sorted(account.pw_name for account in pwd.getpwall() if account.pw_shell == str(shell))


def uninstall_login_shell(
    values: Mapping[str, str], journal: InstallJournal, shells_file: Path,
    *, root: Path = Path("/"), owner: tuple[int, int] | None = (0, 0),
) -> dict[str, object]:
    """Remove the shells_file entry and the programs; report accounts still using the shell.

    An installation from before agents-shell has no AGENTS_SHELL_PATH: nothing to do.
    """
    if not values.get("AGENTS_SHELL_PATH"):
        return {"login_shell": None, "login_shell_accounts": []}
    shell = client_path(values)
    # An older installation knows fewer programs.
    files = {on_disk(host_path(values, program.variable), root): program for program in PROGRAMS if values.get(program.variable)}
    accounts = accounts_using(shell)
    allow_rollback(journal, *files, shells_file)
    lines = shells_lines(shells_file)
    kept = [line for line in lines if line.strip() != str(shell)]
    if kept != lines:
        index = prepare_path_change(shells_file, journal)
        atomic_text(shells_file, "".join(f"{line}\n" for line in kept), mode=SHELLS_FILE_MODE, owner=owner)
        journal.applied(index)
    for target, program in files.items():
        remove_own_file(target, program.marker, program.variable, journal)
    return {"login_shell": str(shell), "login_shell_accounts": accounts}
