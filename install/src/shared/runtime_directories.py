"""Directories of the runtime sockets.

/run is empty after every boot, and a unit whose ReadWritePaths is missing does not
start at all. systemd-tmpfiles makes the directories from our rule in
/etc/tmpfiles.d before any service starts. The installer applies the same rule, so
what works after installing also works after a boot.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path
import pwd
import stat
from typing import TYPE_CHECKING, Any, NamedTuple

from ..consts import APPLICATION_DIRECTORY_MODE
from ..errors import InstallationError
from .login_shell import allow_rollback, host_path
from .operations import atomic_text, delete_path, prepare_path_change

if TYPE_CHECKING:
    from ..journal import InstallJournal
    from ..models import InstallConfiguration

RULE_MARKER = "Managed by agents-system installer"


class RuntimeDirectory(NamedTuple):
    path: Path
    mode: int
    user: str
    group: str


def runtime_directories(configuration: InstallConfiguration, values: Mapping[str, str]) -> tuple[RuntimeDirectory, ...]:
    """The shared directory, and next to it the ones that agent accounts can reach."""
    shared = configuration.runtime_dir
    result = [RuntimeDirectory(shared, APPLICATION_DIRECTORY_MODE, configuration.user_system, configuration.user_system)]
    for variable, account in (("SYSTEM_SHELL_RUNTIME_DIR", "root"), ("SYSTEM_SERVICES_RUNTIME_DIR", values.get("SERVICES_ACCOUNT", ""))):
        if not values.get(variable):
            continue  # An older installation knows fewer.
        path = host_path(values, variable)
        # Root makes and deletes them, so the settings may not point just anywhere.
        if path.parent != shared.parent or not path.name.startswith(f"{shared.name}-"):
            raise InstallationError(f"{variable} musi leżeć obok {shared} i zaczynać się od {shared.name}-: {path}")
        result.append(RuntimeDirectory(path, 0o755, account, account))
    return tuple(result)


def rule_path(app_name: str, root: Path) -> Path:
    return root / "etc/tmpfiles.d" / f"{app_name}.conf"


def rule_text(directories: tuple[RuntimeDirectory, ...]) -> str:
    for directory in directories:
        if any(character in str(directory.path) for character in '"\\%\n\r'):
            raise InstallationError(f"Niedozwolony znak w ścieżce katalogu runtime: {directory.path}")
    lines = [f'd "{item.path}" {item.mode:04o} {item.user} {item.group} -' for item in directories]
    return "\n".join([f"# {RULE_MARKER}. /run is empty after every boot.", *lines]) + "\n"


def validate_runtime_directory(path: Path, user_system: str) -> None:
    """Below /run a marker file says nothing: the boot makes the directory again without it. The owner does."""
    if not path.exists() and not path.is_symlink():
        return
    if path.is_symlink() or not path.is_dir():
        raise InstallationError(f"Obcy katalog runtime: {path}")
    try:
        owned = path.stat().st_uid == pwd.getpwnam(user_system).pw_uid
    except KeyError:
        owned = False
    if not owned and any(path.iterdir()):
        raise InstallationError(f"Katalog runtime ma obcego właściciela: {path}; jeśli nikt go nie używa, usuń go i powtórz")


def install_runtime_directories(
    app_name: str, directories: tuple[RuntimeDirectory, ...], journal: InstallJournal, run: Callable[..., Any],
    *, root: Path = Path("/"), owner: tuple[int, int] | None = (0, 0),
) -> None:
    rule = rule_path(app_name, root)
    if rule.is_symlink() or (rule.exists() and RULE_MARKER not in rule.read_text(encoding="utf-8", errors="replace")):
        raise InstallationError(f"Obca reguła tmpfiles.d: {rule}")
    allow_rollback(journal, rule, *(item.path for item in directories))
    rule.parent.mkdir(parents=True, exist_ok=True)
    changes = [prepare_path_change(rule, journal)]
    atomic_text(rule, rule_text(directories), mode=0o644, owner=owner)
    for item in directories:
        if item.path.exists() or item.path.is_symlink():
            if item.path.is_symlink() or not item.path.is_dir():
                raise InstallationError(f"Obcy katalog runtime: {item.path}")
            before = item.path.stat()
            changes.append(journal.prepare("path_permissions", path=str(item.path), uid=before.st_uid, gid=before.st_gid,
                                           mode=stat.S_IMODE(before.st_mode)))
        else:
            changes.append(journal.prepare("created_path", path=str(item.path)))
    run(["systemd-tmpfiles", "--create", str(rule)])
    for index in changes:
        journal.applied(index)


def remove_runtime_directories(
    app_name: str, directories: tuple[RuntimeDirectory, ...], journal: InstallJournal, *, root: Path = Path("/"),
) -> None:
    rule = rule_path(app_name, root)
    allow_rollback(journal, rule, *(item.path for item in directories))
    for item in directories:
        delete_path(item.path, journal)
    delete_path(rule, journal)
