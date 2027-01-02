"""The two offices: rules, keys, bans and rights of the runtimes and of the services.

Their directories belong to root and lie outside the application, configuration
and data directories, where the system user may write. Each office creates its
own files (python -m MODULE init) and never overwrites existing ones, so
reinstalling keeps every right, ban, key and password.
"""
from __future__ import annotations

import pwd
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple

from ..errors import InstallationError
from .login_shell import allow_rollback, host_path, on_disk
from .operations import delete_path

if TYPE_CHECKING:
    from ..journal import InstallJournal

NOLOGIN = "/usr/sbin/nologin"


class Office(NamedTuple):
    variable: str
    module: str
    # The account that reads the keys this office hands out.
    account_variable: str


OFFICES = (
    Office("IPC_OFFICE_DIR", "agents_ipc_office", "USER_SYSTEM"),
    Office("DATA_OFFICE_DIR", "agents_data_office", "SERVICES_ACCOUNT"),
)


def require_cryptography(run: Callable[..., Any], python: str) -> None:
    """Without this package no runtime would start; say so before anything on the host changes."""
    run([python, "-c", "import cryptography.hazmat.primitives.asymmetric.ed25519"])


def prepare_services_account(values: Mapping[str, str], journal: InstallJournal, run: Callable[..., Any]) -> str:
    """The account of the services runtime, which reads the agents' keys: nobody may log in to it."""
    name = values["SERVICES_ACCOUNT"]
    try:
        account = pwd.getpwnam(name)
    except KeyError:
        run(["useradd", "--system", "--user-group", "--home-dir", "/nonexistent", "--no-create-home", "--shell", NOLOGIN, name])
        journal.record("created_user", name=name)
        return name
    if account.pw_uid == 0 or account.pw_shell != NOLOGIN:
        raise InstallationError(f"SERVICES_ACCOUNT musi być osobnym kontem z powłoką {NOLOGIN}: {name}")
    return name


def install_offices(
    install_dir: Path, values: Mapping[str, str], journal: InstallJournal, run: Callable[..., Any], python: str,
    *, root: Path = Path("/"),
) -> list[Path]:
    """Run before the runtimes start: without the offices they refuse to."""
    directories = []
    for office in OFFICES:
        directory = host_path(values, office.variable)
        target = on_disk(directory, root)
        index = None
        if not target.exists():
            allow_rollback(journal, target)
            index = journal.prepare("created_path", path=str(target))
        target.parent.mkdir(parents=True, exist_ok=True)
        _init(office, target, install_dir, values, run, python)
        if index is not None:
            journal.applied(index)
        directories.append(directory)
    return directories


def complete_offices(install_dir: Path, values: Mapping[str, str], run: Callable[..., Any], python: str, *, root: Path = Path("/")) -> None:
    """Give offices from an older release what this one needs, such as the password of a new service."""
    for office in OFFICES:
        _init(office, on_disk(host_path(values, office.variable), root), install_dir, values, run, python)


def _init(office: Office, target: Path, install_dir: Path, values: Mapping[str, str], run: Callable[..., Any], python: str) -> None:
    run([python, "-m", office.module, "init", "--directory", str(target), "--account", values[office.account_variable]],
        environment={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "PYTHONPATH": str(install_dir / "src"), "PYTHONDONTWRITEBYTECODE": "1"})


def purge_offices(values: Mapping[str, str], journal: InstallJournal, *, root: Path = Path("/")) -> None:
    """Rights and keys are data: only --purge-data removes them."""
    for office in OFFICES:
        if values.get(office.variable):
            target = on_disk(host_path(values, office.variable), root)
            allow_rollback(journal, target)
            delete_path(target, journal)
