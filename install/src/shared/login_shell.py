"""Login shell of agent accounts: the agents-shell client and its /etc/shells entry.

The client (src/agents_shell/client/agents_shell.py) is rendered with the
shell runtime socket and installed root:root 0755 at AGENTS_SHELL_PATH, outside
the application directory, which agent accounts cannot read. Every change goes
through the journal, so rollback restores the previous client and /etc/shells.
"""
from __future__ import annotations

import os
from pathlib import Path
import pwd
import re
from typing import TYPE_CHECKING, Mapping

from ..errors import InstallationError
from .operations import atomic_text, prepare_path_change

if TYPE_CHECKING:
    from ..journal import InstallJournal

CLIENT_RELATIVE_PATH = Path("src/agents_shell/client/agents_shell.py")
CLIENT_MARKER = "agents-shell: login shell of agent accounts"
CLIENT_MODE = 0o755
SHELLS_FILE_MODE = 0o644
# Journal configuration key: host paths outside the installation that rollback may restore.
JOURNAL_KEY = "login_shell_paths"
PLACEHOLDER = re.compile(r"\{\{[^{}]+\}\}")


def client_path(values: Mapping[str, str]) -> Path:
    raw = values.get("AGENTS_SHELL_PATH")
    if not isinstance(raw, str) or not raw:
        raise InstallationError("Brak AGENTS_SHELL_PATH w app_env.json")
    path = Path(raw)
    if not path.is_absolute() or ".." in path.parts or any(character in raw for character in "\x00\n\r"):
        raise InstallationError(f"AGENTS_SHELL_PATH musi być bezwzględną ścieżką: {raw}")
    return path


def render_client(source: Path, values: Mapping[str, str]) -> str:
    socket_path = values.get("SYSTEM_SHELL_RUNTIME_SOCKET")
    if not isinstance(socket_path, str) or not socket_path.startswith("/") or '"' in socket_path or "\\" in socket_path:
        raise InstallationError("SYSTEM_SHELL_RUNTIME_SOCKET musi być bezwzględną ścieżką")
    content = source.read_text(encoding="utf-8").replace("{{SYSTEM_SHELL_RUNTIME_SOCKET}}", socket_path)
    if PLACEHOLDER.search(content):
        raise InstallationError("Klient powłoki zawiera nierozwiązany placeholder")
    return content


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
    """Install the client and list it in shells_file; return the client path."""
    shell = client_path(values)
    target = on_disk(shell, root)
    if target.is_symlink() or (target.exists() and not target.is_file()):
        raise InstallationError(f"AGENTS_SHELL_PATH nie jest zwykłym plikiem: {target}")
    if target.is_file() and CLIENT_MARKER not in target.read_text(encoding="utf-8", errors="replace"):
        raise InstallationError(f"Obcy plik pod AGENTS_SHELL_PATH: {target}")
    content = render_client(install_dir / CLIENT_RELATIVE_PATH, values)
    allow_rollback(journal, target, shells_file)
    target.parent.mkdir(parents=True, exist_ok=True)
    index = prepare_path_change(target, journal)
    atomic_text(target, content, mode=CLIENT_MODE, owner=owner)
    journal.applied(index)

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
    """Remove the shells_file entry and the client; report accounts still using it.

    An installation from before agents-shell has no AGENTS_SHELL_PATH: nothing to do.
    """
    if not values.get("AGENTS_SHELL_PATH"):
        return {"login_shell": None, "login_shell_accounts": []}
    shell = client_path(values)
    target = on_disk(shell, root)
    accounts = accounts_using(shell)
    allow_rollback(journal, target, shells_file)
    lines = shells_lines(shells_file)
    kept = [line for line in lines if line.strip() != str(shell)]
    if kept != lines:
        index = prepare_path_change(shells_file, journal)
        atomic_text(shells_file, "".join(f"{line}\n" for line in kept), mode=SHELLS_FILE_MODE, owner=owner)
        journal.applied(index)
    if target.is_file() and not target.is_symlink():
        if CLIENT_MARKER not in target.read_text(encoding="utf-8", errors="replace"):
            raise InstallationError(f"Obcy plik pod AGENTS_SHELL_PATH: {target}")
        index = prepare_path_change(target, journal)
        os.unlink(target)
        journal.applied(index)
    return {"login_shell": str(shell), "login_shell_accounts": accounts}
