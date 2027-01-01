"""The installation use-case defined by install/src/resources/installer.json."""

from __future__ import annotations

import argparse
import grp
import hashlib
import json
import os
import pwd
import re
import shutil
import socket
import stat
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable, Mapping, NamedTuple

from .errors import InstallationError
from .journal import InstallJournal
from .models import Account, InstallConfiguration
from .parent import InstallerParent
from .enums import InstallerMode
from .shared import (
    load_defaults,
    default,
    configured_path,
    remove,
    is_below,
    absolute,
    install_parser,
)
from .shared.operations import atomic_copy, atomic_link, atomic_json, atomic_text, replace_path, prepare_path_change, run_command, copy_payload_tree
from .shared.offices import install_offices, prepare_services_account, require_cryptography
from .shared.login_shell import install_login_shell
from .shared.runtime_directories import install_runtime_directories, runtime_directories, validate_runtime_directory
from .shared.release import RELEASE_FILE, VERSION_FILE, release_of
from .shared.lifecycle import validate_environment, validate_environment_identity, transaction, renderer_process_environment
from .consts import  (
    UNIT_ROOT,
    SAFE_APP_NAME,
    SAFE_NAME,
    MARKER_NAME,
    INSTALLER_MODULE_NAME, INSTALLER_SOURCE_RELATIVE_PATH, INSTALLER_MODULE_RELATIVE_PATH,
    HELP_MANIFEST_FILES,
    RUNTIME_UNITS, RUNTIME_UNIT_TEMPLATES, RUNTIME_UNIT_SOCKETS, SERVICE_READY_SECONDS,
    APPLICATION_DIRECTORY_MODE, APPLICATION_FILE_MODE, APPLICATION_EXECUTABLE_MODE,
    PROTECTED_DIRECTORY_MODE, PROTECTED_FILE_MODE, PROTECTED_EXECUTABLE_MODE,
)


def answers(path: Path) -> bool:
    """Whether a runtime listens at this socket; the file itself may be left from a dead one."""
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(1)
        try:
            client.connect(str(path))
        except OSError:
            return False
    return True


class Access(NamedTuple):
    owner: int
    directory: int
    file: int
    executable: int


class Installer(InstallerParent):
    """Install the package transactionally, with journal-proven rollback."""

    operation = InstallerMode.INSTALL

    def __init__(
        self,
        package_dir: Path | None = None,
        *,
        environment: Mapping[str, str] | None = None,
        effective_uid: int | None = None,
        runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
        unit_root: Path = UNIT_ROOT,
        system_root: Path = Path("/"),
        socket_answers: Callable[[Path], bool] = answers,
    ) -> None:
        self.package_dir = (package_dir or Path(__file__).resolve().parents[2]).resolve()
        self.environment = dict(os.environ if environment is None else environment)
        self.effective_uid = os.geteuid() if effective_uid is None else effective_uid
        self.runner = runner
        self.unit_root = unit_root
        # Root of host paths outside the installation (agents-shell, /etc/shells):
        # "/" on a host, a temporary tree in tests.
        self.system_root = system_root
        self.socket_answers = socket_answers
        self.verbose = False

    def execute(self, arguments: argparse.Namespace) -> dict[str, Any]:
        self.require_yes(arguments)
        configuration = self.resolve(arguments)
        return self.install_configuration(configuration)

    def install_configuration(self, configuration: InstallConfiguration, *, environment_document: dict[str, Any] | None = None, operation: str = "install", previous_journal: str | None = None) -> dict[str, Any]:
        if environment_document is not None:
            validate_environment(environment_document)
            validate_environment_identity(environment_document, configuration)
        if self.effective_uid != 0:
            raise InstallationError("Instalator wymaga uprawnień root")
        self.verbose = configuration.verbose
        journal_configuration = configuration.public_dict()
        journal_configuration["operation"] = operation
        if previous_journal is not None:
            journal_configuration["previous_journal"] = previous_journal
        for (_, _, journal_key), unit in zip(RUNTIME_UNITS, self._unit_paths(configuration)):
            journal_configuration[journal_key] = str(unit)
        def apply(journal: InstallJournal) -> dict[str, Any]:
            self._log(f"journal: {journal.root}")
            self._preflight(configuration)
            require_cryptography(self._run, sys.executable)
            self._log("preflight: ok")
            self._quiesce_service(configuration, journal)
            uid, primary_gid = self._prepare_account(configuration, journal)
            gid = self._prepare_access_group(configuration, journal, primary_gid)
            self._log(f"account: {configuration.user_system}:{configuration.user_group}")
            self._install_payload(configuration, journal)
            self._log(f"payload: {configuration.install_dir}")
            self._render_resources(configuration, journal, environment_document=environment_document)
            self._log("resources: rendered")
            installer_module = self._install_installer_module(configuration, journal)
            self._generate_configuration(configuration, journal)
            self._log("configuration class: generated")
            self._prepare_state_directories(configuration, journal, uid, gid)
            self._log("state directories: ready")
            module_record = self._install_module_record(configuration, journal, uid, gid)
            self._log("installed modules: recorded")
            if configuration.mode == "system" or configuration.clone_repo:
                self._set_ownership(configuration.install_dir, uid, gid, configuration.mode)
            else:
                self._set_checkout_permissions(configuration, journal, uid, gid)
            self._set_ownership(configuration.config_dir, uid, gid, configuration.mode)
            self._publish_commands(configuration, journal, uid, gid)
            self._log("commands: published")
            if configuration.mode == "system":
                shell = self._install_login_shell(configuration, journal)
                self._log(f"login shell: {shell}")
                values = self._installed_values(configuration)
                self._log(f"services account: {prepare_services_account(values, journal, self._run)}")
                offices = install_offices(configuration.install_dir, values, journal, self._run, sys.executable,
                                          root=self.system_root)
                self._log(f"offices: {', '.join(map(str, offices))}")
            if configuration.mode == "system":
                self._install_runtime_directories(configuration, journal)
                self._install_unit(configuration, journal)
                self._log("systemd: active")
            self._write_absolute_config_pointer(
                configuration, journal, owner_id=uid, group_id=gid
            )
            self._log("src/.env: ready")
            if configuration.mode == "system":
                self._activate_service(configuration, journal)
            outputs = self._verify(configuration)
            self._add_invoker_to_access_group(configuration, journal, gid)
            self._log(f"group access: {configuration.invoker.name} -> {configuration.user_system}")
            if operation == "reinstall":
                outputs["status"] = "reinstalled"
            if configuration.mode == "system":
                outputs["release"] = json.loads((configuration.install_dir / RELEASE_FILE).read_text(encoding="utf-8"))
            outputs["installed_modules_file"] = str(module_record)
            outputs["installer_module_dir"] = str(installer_module)
            return outputs
        return transaction(
            configuration, journal_configuration, apply,
            runner=self.runner, effective_uid=self.effective_uid,
        )

    def _log(self, message: str) -> None:
        if self.verbose:
            print(f"[install] {message}", file=sys.stderr)

    @property
    def run_root(self) -> Path:
        """Empty after every boot."""
        return self.system_root / "run"

    def _defaults(self) -> dict[str, Any]:
        defaults_path = self.package_dir / "resources" / "default_install.json"
        if not defaults_path.is_file():
            defaults_path = self.package_dir / "install" / "src" / "resources" / "default_install.json"
        return load_defaults(defaults_path)

    @property
    def app_name(self) -> str:
        app_name = default(self._defaults(), "APP_NAME", "agents-system")
        if not SAFE_APP_NAME.fullmatch(app_name):
            raise InstallationError(f"Nieprawidłowy APP_NAME: {app_name!r}")
        return app_name

    def resolve(self, arguments: argparse.Namespace) -> InstallConfiguration:
        defaults = self._defaults()
        app_name = self.app_name
        self._validate_sources(arguments.mode)

        if arguments.mode == "system":
            forbidden = {
                "--commands-dir": arguments.commands_dir,
                "--clone-repo": arguments.clone_repo,
                "--user-system": arguments.user_system,
                "--user-group": arguments.user_group,
            }
        else:
            forbidden = {
                "--system-user": arguments.system_user,
                "--system-group": arguments.system_group,
            }
            if not arguments.clone_repo:
                forbidden.update({
                    "--user-system": arguments.user_system,
                    "--user-group": arguments.user_group,
                })
            if arguments.clone_repo and arguments.target:
                raise InstallationError("--target nie może być użyte razem z --clone-repo")
        selected_forbidden = [
            name for name, value in forbidden.items() if value not in (None, False)
        ]
        if selected_forbidden:
            raise InstallationError(
                f"Tryb {arguments.mode} nie obsługuje: {', '.join(selected_forbidden)}"
            )

        invoker_name = arguments.invoker or self.environment.get("SUDO_USER")
        if not invoker_name or invoker_name == "root":
            if arguments.mode == "dev":
                raise InstallationError(
                    "Tryb dev uruchomiony bez sudo wymaga --invoker wskazującego użytkownika innego niż root"
                )
            invoker_name = pwd.getpwuid(os.getuid()).pw_name
        invoker = self._account(invoker_name, "INVOKER")
        if arguments.mode == "dev" and invoker.uid == 0:
            raise InstallationError("INVOKER w trybie dev musi być użytkownikiem innym niż root")

        clone_repo = arguments.mode == "dev" and arguments.clone_repo
        dedicated = arguments.mode == "system" or clone_repo
        if arguments.mode == "system":
            user_system = arguments.system_user or default(defaults, "USER_SYSTEM", "user-system")
            user_group = arguments.system_group or default(defaults, "USER_GROUP", "user-system")
        elif clone_repo:
            user_system = arguments.user_system or default(defaults, "USER_SYSTEM", "user-system")
            user_group = arguments.user_group or default(defaults, "USER_GROUP", "user-system")
        else:
            user_system = invoker.name
            try:
                user_group = grp.getgrgid(invoker.gid).gr_name
            except KeyError as exc:
                raise InstallationError(f"Nie istnieje główna grupa użytkownika {invoker.name}") from exc

        if not SAFE_NAME.fullmatch(user_system) or not SAFE_NAME.fullmatch(user_group):
            raise InstallationError("USER_SYSTEM lub USER_GROUP ma nieprawidłową nazwę")

        if dedicated:
            configured_user = default(defaults, "USER_SYSTEM", "user-system")
            fallback_home = f"/home/{user_system}"
            configured_home = default(defaults, "USER_HOME", fallback_home)
            if user_system != configured_user and "USER_HOME" in defaults:
                configured_home = fallback_home
            user_home = configured_path(configured_home, "USER_HOME", invoker.home)
        else:
            user_home = invoker.home

        path_variables = {
            "APP_NAME": app_name,
            "USER_SYSTEM": user_system,
            "USER_SYSTEM_HOME": str(user_home),
        }
        bash_source = arguments.bash_source or defaults.get("BASH_SOURCE")
        if not isinstance(bash_source, str):
            bash_source = "true" if arguments.mode == "dev" else "false"
        if bash_source not in {"true", "false"}:
            raise InstallationError("BASH_SOURCE musi mieć wartość true albo false")

        if arguments.mode == "system":
            if arguments.target:
                install_dir = configured_path(
                    arguments.target, "TARGET", invoker.home, path_variables, preserve_symlinks=True
                )
            else:
                install_root = configured_path(
                    default(defaults, "SYSTEM_INSTALL_ROOT", "/opt"),
                    "SYSTEM_INSTALL_ROOT", invoker.home, path_variables,
                )
                install_dir = install_root / app_name
            default_config = f"/etc/{app_name}"
            default_data = f"/var/lib/{app_name}"
            default_runtime = f"/run/{app_name}"
        else:
            if clone_repo:
                install_dir = user_home / app_name
            elif arguments.target:
                install_dir = configured_path(
                    arguments.target, "TARGET", invoker.home, path_variables, preserve_symlinks=True
                )
            elif isinstance(defaults.get("SYSTEM_INSTALL_ROOT"), str):
                install_dir = configured_path(
                    str(defaults["SYSTEM_INSTALL_ROOT"]),
                    "SYSTEM_INSTALL_ROOT", invoker.home, path_variables,
                ) / app_name
            else:
                install_dir = invoker.home / app_name
            dev_root = user_home / f".{app_name}"
            default_config = str(dev_root / "config")
            default_data = str(dev_root / "data")
            default_runtime = str(dev_root / "run")

        config_value = arguments.config_root or default(
            defaults, "APP_CONFIG_DIR", default(defaults, "CONFIG_ROOT", default_config)
        )
        data_value = arguments.data_dir or default(defaults, "APP_DATA_DIR", default_data)
        runtime_value = arguments.runtime_dir or default(
            defaults, "APP_RUNTIME_DIR", default_runtime
        )
        config_dir = configured_path(
            config_value, "APP_CONFIG_DIR", user_home, path_variables
        )
        data_dir = configured_path(
            data_value, "APP_DATA_DIR", user_home, path_variables
        )
        runtime_dir = configured_path(
            runtime_value, "APP_RUNTIME_DIR", user_home, path_variables
        )
        commands_dir = configured_path(
            arguments.commands_dir or default(defaults, "COMMANDS_DIR", "/usr/local/bin"),
            "COMMANDS_DIR", invoker.home, path_variables,
        )
        install_dir = install_dir.absolute()
        if install_dir == self.package_dir or is_below(install_dir, self.package_dir):
            raise InstallationError("Katalog instalacji nie może znajdować się wewnątrz pakietu źródłowego")
        return InstallConfiguration(
            mode=arguments.mode,
            package_dir=self.package_dir,
            app_name=app_name,
            invoker=invoker,
            user_system=user_system,
            user_group=user_group,
            user_home=user_home,
            install_dir=install_dir,
            config_dir=config_dir,
            data_dir=data_dir,
            runtime_dir=runtime_dir,
            commands_dir=commands_dir,
            bash_source=bash_source,
            force=arguments.force,
            dedicated_user=dedicated,
            clone_repo=clone_repo,
            verbose=arguments.verbose,
        )

    def _validate_sources(self, mode: str) -> None:
        required = [
            self.package_dir / VERSION_FILE,
            self.package_dir / "resources" / "app_env.template.json",
            self.package_dir / "resources" / "agents-system.json",
            self.package_dir / "resources" / "agents-system.module.template.json",
            self.package_dir / "internal_scripts" / "render-app-env.sh",
            self.package_dir / "internal_scripts" / "render-modules-manifest.sh",
            self.package_dir / "internal_scripts" / "generate_configuration.sh",
            self.package_dir / "src",
            self.package_dir / "host_scripts",
            self._installer_source(self.package_dir),
        ]
        if mode == "system":
            required.extend(self.package_dir / "resources" / name for name in RUNTIME_UNIT_TEMPLATES)
            required.append(self.package_dir / "src/agents_manager_runtime/__main__.py")
        missing = [str(path) for path in required if not path.exists()]
        if missing:
            raise InstallationError("Brak wymaganych źródeł instalacji: " + ", ".join(missing))
        for path in required:
            resolved = path.resolve(strict=True)
            if not is_below(resolved, self.package_dir):
                raise InstallationError(f"Źródło wychodzi poza katalog aplikacji: {path}")

    def _account(self, name: str, label: str) -> Account:
        if not SAFE_NAME.fullmatch(name):
            raise InstallationError(f"{label} ma nieprawidłową nazwę: {name!r}")
        try:
            item = pwd.getpwnam(name)
        except KeyError as exc:
            raise InstallationError(f"Nie istnieje użytkownik {label}={name}") from exc
        home = absolute(item.pw_dir, f"{label}_HOME")
        return Account(item.pw_name, item.pw_uid, item.pw_gid, home, item.pw_shell)

    def _marker(self, root: Path) -> dict[str, Any] | None:
        path = root / MARKER_NAME
        if root.is_symlink() or path.is_symlink():
            return None
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, OSError, json.JSONDecodeError):
            return None
        if not isinstance(value, dict) or value.get("kind") != "agents-system-installation":
            return None
        return value

    def _command_sources(self, configuration: InstallConfiguration, *, installed: bool) -> list[tuple[str, Path]]:
        if installed:
            root = configuration.install_dir / "host_scripts"
        else:
            root = configuration.package_dir / "host_scripts"
        result: list[tuple[str, Path]] = []
        names: set[str] = set()
        for path in sorted(root.glob("*.sh")):
            if not path.is_file() or path.is_symlink():
                raise InstallationError(f"Skrypt komendy musi być zwykłym plikiem: {path}")
            name = path.stem.replace("_", "-")
            if not SAFE_APP_NAME.fullmatch(name) or name in names:
                raise InstallationError(f"Niebezpieczna lub powtórzona nazwa komendy: {name}")
            names.add(name)
            result.append((name, path))
        return result

    def _preflight(self, configuration: InstallConfiguration) -> None:
        def present(path: Path) -> bool:
            return path.exists() or path.is_symlink()

        units = [unit for unit in self._unit_paths(configuration) if present(unit)] if configuration.mode == "system" else []
        commands = [target for name, _ in self._command_sources(configuration, installed=False)
                    if present(target := configuration.commands_dir / name)]
        self._refuse_foreign(configuration, units, commands)
        # Data kept by the uninstaller, links of commands and sockets in /run are no installation: nothing to confirm.
        existing = [path for path in (configuration.install_dir, configuration.config_dir, *units) if present(path)]
        if existing and not configuration.force:
            raise InstallationError(
                "Instalacja już istnieje; aby ją odświeżyć i zachować konfigurację: sudo ./install/reinstall.sh --yes, "
                "aby zastąpić ją nową: --force. Znaleziono: " + ", ".join(map(str, existing))
            )

    def _refuse_foreign(self, configuration: InstallConfiguration, units: list[Path], commands: list[Path]) -> None:
        install_exists = configuration.install_dir.exists() or configuration.install_dir.is_symlink()
        if configuration.mode == "dev" and not configuration.clone_repo:
            if install_exists and (
                not configuration.install_dir.is_symlink()
                or configuration.install_dir.resolve(strict=False) != configuration.package_dir
            ):
                raise InstallationError(f"Odmowa przejęcia obcego celu dev: {configuration.install_dir}")
        else:
            marker = self._marker(configuration.install_dir)
            if install_exists and (
                configuration.install_dir.is_symlink()
                or marker is None
                or marker.get("app_name") != configuration.app_name
                or marker.get("install_dir") != str(configuration.install_dir)
            ):
                raise InstallationError(f"Odmowa przejęcia obcego katalogu: {configuration.install_dir}")
        if (
            configuration.config_dir.exists() or configuration.config_dir.is_symlink()
        ):
            config_marker = self._marker(configuration.config_dir)
            if (
                configuration.config_dir.is_symlink()
                or config_marker is None
                or config_marker.get("install_dir") != str(configuration.install_dir)
            ):
                raise InstallationError(f"Odmowa przejęcia obcej konfiguracji: {configuration.config_dir}")
        state_dirs = [configuration.data_dir, configuration.runtime_dir]
        if is_below(configuration.runtime_dir, self.run_root):
            validate_runtime_directory(state_dirs.pop(), configuration.user_system)
        for state_dir in state_dirs:
            if state_dir.exists() or state_dir.is_symlink():
                state_marker = self._marker(state_dir)
                if (
                    state_dir.is_symlink()
                    or state_marker is None
                    or state_marker.get("install_dir") != str(configuration.install_dir)
                ):
                    raise InstallationError(f"Odmowa przejęcia obcego katalogu stanu: {state_dir}")
        for path in commands:
            if not path.is_symlink():
                raise InstallationError(f"Odmowa nadpisania obcej komendy: {path}")
            if not is_below(path.resolve(strict=False), configuration.install_dir.resolve(strict=False)):
                raise InstallationError(f"Odmowa nadpisania obcego dowiązania: {path}")
        for path in units:
            if path.is_symlink():
                raise InstallationError(f"Odmowa nadpisania dowiązanej usługi: {path}")
            try:
                content = path.read_text(encoding="utf-8")
            except OSError:
                content = ""
            if "Managed by agents-system installer" not in content:
                raise InstallationError(f"Odmowa nadpisania obcej usługi: {path}")
            if f"WorkingDirectory={configuration.install_dir}" not in content:
                raise InstallationError(f"Usługa nie należy do tej instalacji: {path}")

    def _run(self, arguments: list[str], *, allowed: set[int] | None = None, environment: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        if self.verbose:
            print("+ " + " ".join(arguments), file=sys.stderr)
        return run_command(self.runner, arguments, allowed=allowed, environment=environment)

    def _unit_paths(self, configuration: InstallConfiguration) -> tuple[Path, ...]:
        """Unit paths in RUNTIME_UNITS order: [0] shared runtime, [1] manager, [2] Docker, [3] shell, [4] services."""
        return tuple(self.unit_root / f"{configuration.app_name}{suffix}.service" for suffix, _, _ in RUNTIME_UNITS)

    def _quiesce_service(self, configuration: InstallConfiguration, journal: InstallJournal) -> None:
        if configuration.mode == "system":
            for unit in reversed(self._unit_paths(configuration)):
                if unit.exists():
                    journal.record("service_state", unit=unit.name, **self._service_state(unit.name))
                    self._run(["systemctl", "stop", unit.name])

    def _prepare_account(self, configuration: InstallConfiguration, journal: InstallJournal) -> tuple[int, int]:
        if not configuration.dedicated_user:
            return configuration.invoker.uid, configuration.invoker.gid
        try:
            group = grp.getgrnam(configuration.user_group)
        except KeyError:
            arguments = ["groupadd"]
            if configuration.mode == "system":
                arguments.append("--system")
            arguments.append(configuration.user_group)
            self._run(arguments)
            journal.record("created_group", name=configuration.user_group)
            group = grp.getgrnam(configuration.user_group)
        try:
            account = pwd.getpwnam(configuration.user_system)
        except KeyError:
            if configuration.mode == "system":
                arguments = [
                    "useradd", "--system", "--gid", configuration.user_group,
                    "--home-dir", str(configuration.user_home), "--no-create-home",
                    "--shell", "/usr/sbin/nologin", configuration.user_system,
                ]
            else:
                arguments = [
                    "useradd", "--gid", configuration.user_group,
                    "--home-dir", str(configuration.user_home), "--create-home",
                    "--shell", "/bin/bash", configuration.user_system,
                ]
            self._run(arguments)
            journal.record("created_user", name=configuration.user_system)
            account = pwd.getpwnam(configuration.user_system)
        expected_home = configuration.user_home
        if Path(account.pw_dir).resolve(strict=False) != expected_home.resolve(strict=False):
            raise InstallationError(f"Katalog domowy {configuration.user_system} nie odpowiada kontraktowi")
        if configuration.mode == "system" and account.pw_shell != "/usr/sbin/nologin":
            raise InstallationError("Konto systemowe musi używać /usr/sbin/nologin")
        if configuration.mode == "dev" and account.pw_shell.endswith(("nologin", "false")):
            raise InstallationError("Konto dev --clone-repo musi mieć zwykłą powłokę logowania")
        if account.pw_gid != group.gr_gid:
            raise InstallationError("Główna grupa USER_SYSTEM nie odpowiada USER_GROUP")
        return account.pw_uid, group.gr_gid

    def _prepare_access_group(self, configuration: InstallConfiguration, journal: InstallJournal, primary_gid: int) -> int:
        try:
            group = grp.getgrnam(configuration.user_system)
        except KeyError:
            arguments = ["groupadd"]
            if configuration.mode == "system":
                arguments.append("--system")
            self._run([*arguments, configuration.user_system])
            journal.record("created_group", name=configuration.user_system)
            group = grp.getgrnam(configuration.user_system)
        # USER_GROUP remains the account's primary group; USER_SYSTEM owns shared files.
        self._add_group_membership(configuration.user_system, primary_gid, group.gr_gid,
                                   configuration.user_system, journal)
        return group.gr_gid

    def _add_group_membership(self, username: str, primary_gid: int, group_gid: int,
                              group_name: str, journal: InstallJournal) -> None:
        if group_gid in os.getgrouplist(username, primary_gid):
            return
        index = journal.prepare("added_membership", user=username, group=group_name)
        self._run(["usermod", "-a", "-G", group_name, username])
        journal.applied(index)

    def _add_invoker_to_access_group(self, configuration: InstallConfiguration,
                                     journal: InstallJournal, gid: int) -> None:
        self._add_group_membership(configuration.invoker.name, configuration.invoker.gid,
                                   gid, configuration.user_system, journal)

    def _replace(self, path: Path, journal: InstallJournal, writer: Callable[[], None]) -> None:
        replace_path(path, journal, writer)

    def _write_marker(self, root: Path, configuration: InstallConfiguration) -> None:
        marker = {
            "schema_version": 1,
            "kind": "agents-system-installation",
            "app_name": configuration.app_name,
            "install_dir": str(configuration.install_dir),
            "package_dir": str(configuration.package_dir),
            "mode": configuration.mode,
        }
        atomic_json(root / MARKER_NAME, marker)

    _atomic_copy = staticmethod(atomic_copy)
    _atomic_link = staticmethod(atomic_link)

    @staticmethod
    def _installer_source(package_dir: Path) -> Path:
        source = package_dir / INSTALLER_SOURCE_RELATIVE_PATH
        return source if source.is_dir() else package_dir / INSTALLER_MODULE_RELATIVE_PATH

    def _install_installer_module(self, configuration: InstallConfiguration, journal: InstallJournal) -> Path:
        document = json.loads((configuration.config_dir / "app_env.json").read_text(encoding="utf-8"))
        validate_environment(document)
        validate_environment_identity(document, configuration)
        values = {item["name"]: item["value"] for item in document["variables"]}
        modules_dir = absolute(values["MODULES_DIR"], "MODULES_DIR", must_exist=True)
        target = modules_dir / INSTALLER_MODULE_NAME
        source = self._installer_source(configuration.package_dir)
        if not source.is_dir() or source.is_symlink():
            raise InstallationError(f"Brak zwykłego katalogu paczki instalatora: {source}")
        if target.exists() or target.is_symlink():
            marker = self._marker(target)
            if target.is_symlink() or marker is None or marker.get("install_dir") != str(configuration.install_dir):
                raise InstallationError(f"Odmowa nadpisania obcej paczki instalatora: {target}")
        journal.state["configuration"]["installer_module_dir"] = str(target)
        journal._write()
        # Copy before replacement, also when rebuilding from an installed package.
        staged = journal.root / "installer-package"
        shutil.copytree(source, staged, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.egg-info", "build"))
        def write_package() -> None:
            shutil.copytree(staged, target)
            self._write_marker(target, configuration)
        self._replace(target, journal, write_package)
        return target

    def _install_payload(self, configuration: InstallConfiguration, journal: InstallJournal) -> None:
        def write_clone() -> None:
            copy_payload_tree(configuration.package_dir, configuration.install_dir, application_sources=configuration.package_dir / "src")
            self._write_marker(configuration.install_dir, configuration)

        def write_dev_link() -> None:
            configuration.install_dir.symlink_to(configuration.package_dir, target_is_directory=True)

        def write_system() -> None:
            configuration.install_dir.mkdir(mode=0o750)
            copy_payload_tree(configuration.package_dir / "src", configuration.install_dir / "src", application_sources=configuration.package_dir / "src")
            shutil.copytree(
                configuration.package_dir / "internal_scripts",
                configuration.install_dir / "internal_scripts",
                symlinks=True,
            )
            shutil.copytree(
                configuration.package_dir / "host_scripts",
                configuration.install_dir / "src" / "host-scripts",
                symlinks=False,
            )
            # Public wrappers retain their package-root-relative contract.
            shutil.copytree(
                configuration.package_dir / "host_scripts",
                configuration.install_dir / "host_scripts",
                symlinks=False,
            )
            resources = configuration.install_dir / "resources"
            resources.mkdir(exist_ok=True)
            for name in ("app_env.template.json", "agents-system.module.template.json", "agents-system.json", *RUNTIME_UNIT_TEMPLATES):
                source = configuration.package_dir / "resources" / name
                if source.is_file():
                    shutil.copy2(source, resources / name)
            defaults = configuration.package_dir / "resources/default_install.json"
            if not defaults.is_file():
                defaults = configuration.package_dir / "install/src/resources/default_install.json"
            shutil.copy2(defaults, resources / "default_install.json")
            readme = configuration.package_dir / "README.md"
            if readme.is_file():
                shutil.copy2(readme, configuration.install_dir / "src" / "README.md")
            docs = configuration.package_dir / "docs"
            if docs.is_dir():
                shutil.copytree(docs, configuration.install_dir / "src" / "docs", symlinks=True)
            atomic_json(configuration.install_dir / RELEASE_FILE, release_of(configuration.package_dir, self.runner))
            self._write_marker(configuration.install_dir, configuration)

        self._replace(
            configuration.install_dir,
            journal,
            write_system if configuration.mode == "system"
            else write_clone if configuration.clone_repo
            else write_dev_link,
        )

    def _render_resources(self, configuration: InstallConfiguration, journal: InstallJournal, *, environment_document: dict[str, Any] | None = None) -> None:
        artifacts = [
            configuration.install_dir / "resources" / name
            for name in ("app_env.json", "agents-system.module.json")
        ] + [
            configuration.install_dir / "src" / "resources" / name
            for name in ("app_env.json", "agents-system.module.json")
        ]
        artifact_mutations = [prepare_path_change(path, journal) for path in artifacts]
        if configuration.mode == "dev":
            rendered_root = configuration.install_dir / "resources"
            rendered_root.mkdir(parents=True, exist_ok=True)
        else:
            rendered_root = journal.root / "rendered"
            rendered_root.mkdir(mode=0o700)

        app_env = rendered_root / "app_env.json"
        env_arguments = [
            str(configuration.package_dir / "internal_scripts" / "render-app-env.sh"),
            "--mode", configuration.mode,
            "--install-dir", str(configuration.install_dir),
            "--user-system", configuration.user_system,
            "--user-group", configuration.user_group,
            "--user-system-home", str(configuration.user_home),
            "--config-dir", str(configuration.config_dir),
            "--data-dir", str(configuration.data_dir),
            "--runtime-dir", str(configuration.runtime_dir),
            "--bash-source", configuration.bash_source,
            "--output", str(app_env), "--force",
        ]
        if environment_document is None:
            self._run(env_arguments, environment=renderer_process_environment(configuration, self.environment))
        else:
            atomic_json(app_env, environment_document)

        try:
            environment_document = json.loads(app_env.read_text(encoding="utf-8"))
            validate_environment(environment_document)
            environment_values = {
                item["name"]: item["value"]
                for item in environment_document["variables"]
            }
            app_dir = absolute(
                environment_values["APP_DIR"], "APP_DIR", must_exist=True
            )
            modules_dir = absolute(environment_values["MODULES_DIR"], "MODULES_DIR")
            manifest_file = environment_values["MODULES_MANIFEST_FILE"]
            manifest_path = absolute(
                environment_values["MODULES_MANIFEST_PATH"], "MODULES_MANIFEST_PATH"
            )
        except (OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
            raise InstallationError(f"Nieprawidłowy wyrenderowany app_env.json: {exc}") from exc
        if app_dir != configuration.install_dir.resolve(strict=False):
            raise InstallationError("APP_DIR nie wskazuje katalogu zainstalowanej aplikacji")
        if not isinstance(manifest_file, str) or Path(manifest_file).name != manifest_file:
            raise InstallationError("MODULES_MANIFEST_FILE musi być samą nazwą pliku")
        if manifest_path != (configuration.config_dir / manifest_file).resolve(strict=False):
            raise InstallationError(
                "MODULES_MANIFEST_PATH nie odpowiada APP_CONFIG_DIR/MODULES_MANIFEST_FILE"
            )

        modules_manifest = rendered_root / "agents-system.module.json"
        self._run([
            str(configuration.package_dir / "internal_scripts" / "render-modules-manifest.sh"),
            "--app-dir", str(app_dir),
            "--modules-dir", str(modules_dir),
            "--manifest-path", str(manifest_path),
            "--output", str(modules_manifest),
            "--force",
        ])

        package_resources = configuration.install_dir / "resources"
        if configuration.mode == "system":
            package_resources.mkdir(parents=True, exist_ok=True)
            package_app_env = package_resources / app_env.name
            package_manifest = package_resources / modules_manifest.name
            self._atomic_copy(app_env, package_app_env, mode=0o640)
            self._atomic_copy(modules_manifest, package_manifest, mode=0o640)
        else:
            package_app_env = app_env
            package_manifest = modules_manifest

        compatibility_resources = configuration.install_dir / "src" / "resources"
        compatibility_resources.mkdir(parents=True, exist_ok=True)
        for source in (package_app_env, package_manifest):
            target = compatibility_resources / source.name
            remove(target)
            self._atomic_link(source, target)

        def write_config() -> None:
            configuration.config_dir.mkdir(mode=0o750)
            self._atomic_copy(
                package_app_env, configuration.config_dir / package_app_env.name, mode=0o640
            )
            self._atomic_copy(
                package_manifest, configuration.config_dir / manifest_file, mode=0o640
            )
            self._write_marker(configuration.config_dir, configuration)

        self._replace(configuration.config_dir, journal, write_config)
        for index in artifact_mutations:
            journal.applied(index)

    def _generate_configuration(
        self, configuration: InstallConfiguration, journal: InstallJournal
    ) -> Path:
        """Generate the installed runtime Configuration from the active app_env.json."""
        source = (configuration.config_dir / "app_env.json").resolve(strict=False)
        script = configuration.install_dir / "internal_scripts" / "generate_configuration.sh"
        if not script.is_file():
            raise InstallationError(f"Brak generatora Configuration w paczce: {script}")
        target = (
            configuration.install_dir
            / "src"
            / "lib"
            / "configuration"
            / "configuration.py"
        )

        def write_configuration() -> None:
            self._run([str(script), "--source", str(source)])
            if not target.is_file():
                raise InstallationError(
                    f"Generator nie utworzył klasy Configuration: {target}"
                )

        self._replace(target, journal, write_configuration)
        return target

    def _prepare_state_directories(
        self,
        configuration: InstallConfiguration,
        journal: InstallJournal,
        uid: int,
        gid: int,
    ) -> None:
        for path in (configuration.data_dir, configuration.runtime_dir):
            if is_below(path, self.run_root) and configuration.mode == "system":
                continue  # _install_runtime_directories
            if path.exists():
                metadata = path.stat()
                if not path.is_dir() or path.is_symlink():
                    raise InstallationError(f"Katalog stanu ma nieprawidłowy typ: {path}")
                if metadata.st_uid != uid:
                    raise InstallationError(f"Katalog stanu ma obcego właściciela: {path}")
                index = journal.prepare("path_permissions", path=str(path), uid=metadata.st_uid,
                                        gid=metadata.st_gid, mode=stat.S_IMODE(metadata.st_mode))
                os.chown(path, uid, gid)
                path.chmod(APPLICATION_DIRECTORY_MODE)
                journal.applied(index)
                continue
            index = journal.prepare("created_path", path=str(path))
            path.mkdir(parents=True, mode=APPLICATION_DIRECTORY_MODE)
            path.chmod(APPLICATION_DIRECTORY_MODE)
            self._write_marker(path, configuration)
            os.chown(path, uid, gid)
            os.chown(path / MARKER_NAME, uid, gid)
            (path / MARKER_NAME).chmod(APPLICATION_FILE_MODE)
            journal.applied(index)

    def _install_module_record(
        self, configuration: InstallConfiguration, journal: InstallJournal, uid: int, gid: int
    ) -> Path:
        source = configuration.package_dir / "resources" / "agents-system.json"
        try:
            document = json.loads((configuration.config_dir / "app_env.json").read_text(encoding="utf-8"))
            values = {item["name"]: item["value"] for item in document["variables"]}
            raw_path = values["INSTALLED_MODULES_DIR"]
            if not isinstance(raw_path, str) or not raw_path:
                raise ValueError("INSTALLED_MODULES_DIR musi być niepustym tekstem")
            path = Path(raw_path).expanduser()
            for component in (path, *path.parents):
                if component.is_symlink():
                    raise InstallationError(f"Katalog modułów zawiera dowiązanie: {component}")
            directory = absolute(raw_path, "INSTALLED_MODULES_DIR")
            record = json.loads(source.read_text(encoding="utf-8"))
            if not isinstance(record, dict) or not isinstance(record.get("modules"), list):
                raise ValueError("agents-system.json wymaga tablicy modules")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise InstallationError(f"Nie można przygotować listy zainstalowanych modułów: {exc}") from exc
        if directory.exists() and not directory.is_dir():
            raise InstallationError(f"INSTALLED_MODULES_DIR nie jest katalogiem: {directory}")
        target = directory / "agents-system.json"
        if target.is_symlink() or (target.exists() and not target.is_file()):
            raise InstallationError(f"Nieprawidłowy cel listy modułów: {target}")
        if target.exists() and not configuration.force:
            raise InstallationError(f"Lista modułów już istnieje; użyj --force: {target}")
        missing = []
        parent = directory
        while not parent.exists():
            missing.append(parent)
            parent = parent.parent
        journal.state["configuration"].update({
            "installed_modules_dir": str(directory),
            "installed_modules_file": str(target),
            "installed_modules_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
            "installed_modules_created_parents": [str(path) for path in missing if path != directory],
        })
        journal._write()
        for path in reversed(missing):
            index = journal.prepare("created_path", path=str(path))
            path.mkdir(mode=APPLICATION_DIRECTORY_MODE)
            path.chmod(APPLICATION_DIRECTORY_MODE)
            os.chown(path, uid, gid)
            journal.applied(index)

        def write_record() -> None:
            self._atomic_copy(source, target, mode=APPLICATION_FILE_MODE)
            os.chown(target, uid, gid)

        self._replace(target, journal, write_record)
        return target

    def _publish_commands(
        self, configuration: InstallConfiguration, journal: InstallJournal, owner_id: int, group_id: int
    ) -> None:
        configuration.commands_dir.mkdir(parents=True, exist_ok=True)
        for name, source in self._command_sources(configuration, installed=True):
            # A plain dev install points at the current checkout. Publishing a
            # command must not mutate files owned by the developer.
            if configuration.mode == "system" or configuration.clone_repo:
                access = self._application_access(configuration.mode, owner_id)
                os.chmod(source, access.executable)
                os.chown(source, access.owner, group_id)
            target = configuration.commands_dir / name

            def write_link(target: Path = target, source: Path = source) -> None:
                self._atomic_link(source, target)

            self._replace(target, journal, write_link)

    @property
    def shells_file(self) -> Path:
        return self.system_root / "etc/shells"

    def _login_shell_owner(self) -> tuple[int, int] | None:
        # Production always runs as root; tests fake effective_uid only.
        return (0, 0) if os.geteuid() == 0 else None

    @staticmethod
    def _installed_values(configuration: InstallConfiguration) -> dict[str, str]:
        document = json.loads((configuration.config_dir / "app_env.json").read_text(encoding="utf-8"))
        return {item["name"]: item["value"] for item in document["variables"]}

    def _install_login_shell(self, configuration: InstallConfiguration, journal: InstallJournal) -> Path:
        """Install the programs of agent accounts (root:root 0755) and list agents-shell in /etc/shells."""
        return install_login_shell(
            configuration.install_dir, self._installed_values(configuration), journal, self.shells_file,
            root=self.system_root, owner=self._login_shell_owner(),
        )

    def _install_runtime_directories(self, configuration: InstallConfiguration, journal: InstallJournal) -> None:
        install_runtime_directories(
            configuration.app_name, runtime_directories(configuration, self._installed_values(configuration)), journal,
            self._run, root=self.system_root, owner=self._login_shell_owner(),
        )

    def _await_services(self, configuration: InstallConfiguration, values: Mapping[str, str]) -> None:
        """systemd calls a service active as soon as its process exists; ready is one that answers."""
        for unit, variable in zip(self._unit_paths(configuration), RUNTIME_UNIT_SOCKETS):
            deadline = time.monotonic() + SERVICE_READY_SECONDS
            while True:
                state = self._run(["systemctl", "is-active", unit.name], allowed={0, 1, 3, 4})
                if state.returncode == 0 and self.socket_answers(Path(values[variable])):
                    break
                restarts = self._run(["systemctl", "show", "--property", "NRestarts", "--value", unit.name]).stdout.strip()
                if state.stdout.strip() == "failed" or restarts.isdigit() and int(restarts) > 2 or time.monotonic() > deadline:
                    log = self._run(["journalctl", "--unit", unit.name, "--lines", "15", "--no-pager", "--output", "cat"],
                                    allowed={0, 1})
                    raise InstallationError(
                        f"Usługa {unit.name} nie jest gotowa (stan: {state.stdout.strip()}, gniazdo: {values[variable]}). "
                        f"Ostatnie wpisy:\n{log.stdout.strip()}"
                    )
                time.sleep(0.2)

    def _service_state(self, unit: str) -> dict[str, bool]:
        enabled = self._run(["systemctl", "is-enabled", unit], allowed={0, 1, 3, 4})
        active = self._run(["systemctl", "is-active", unit], allowed={0, 1, 3, 4})
        return {"enabled": enabled.returncode == 0, "active": active.returncode == 0}

    def _install_unit(self, configuration: InstallConfiguration, journal: InstallJournal) -> None:
        for template_name, unit in zip(RUNTIME_UNIT_TEMPLATES, self._unit_paths(configuration)):
            self._install_runtime_unit(configuration, journal, template_name, unit.name)

    def _install_runtime_unit(self, configuration: InstallConfiguration, journal: InstallJournal, template_name: str, unit_name: str) -> None:
        journal.record("service_state", unit=unit_name, **self._service_state(unit_name))
        env_path = configuration.config_dir / "app_env.json"
        values = {
            item["name"]: item["value"]
            for item in json.loads(env_path.read_text(encoding="utf-8"))["variables"]
        }
        context = {
            **values,
            "APP_NAME": unit_name.removesuffix(".service"),
            "APP_DIR": str(configuration.install_dir),
            "USER_SYSTEM": configuration.user_system,
            "USER_GROUP": configuration.user_group,
            "PYTHON_BIN": sys.executable,
        }
        template = (configuration.package_dir / "resources" / template_name).read_text(
            encoding="utf-8"
        )
        for name, value in context.items():
            template = template.replace("{{" + name + "}}", value)
        if re.search(r"\{\{[^{}]+\}\}", template):
            raise InstallationError("Szablon usługi zawiera nierozwiązany placeholder")
        rendered = journal.root / unit_name
        rendered.write_text(template, encoding="utf-8")
        rendered.chmod(0o644)
        self._run(["systemd-analyze", "verify", str(rendered)])
        package_unit = configuration.install_dir / "system" / unit_name
        package_unit.parent.mkdir(mode=0o750, exist_ok=True)
        self._replace(package_unit, journal, lambda: atomic_copy(rendered, package_unit, mode=0o640))
        account = pwd.getpwnam(configuration.user_system)
        group = grp.getgrnam(configuration.user_system)
        self._set_ownership(package_unit.parent, account.pw_uid, group.gr_gid, configuration.mode)
        unit_path = self.unit_root / unit_name
        self._replace(
            unit_path,
            journal,
            lambda: self._atomic_copy(rendered, unit_path, mode=0o644),
        )
        self._run(["systemctl", "daemon-reload"])
        journal.record("daemon_reload")

    def _activate_service(self, configuration: InstallConfiguration, journal: InstallJournal) -> None:
        for unit in self._unit_paths(configuration):
            index = journal.prepare("service_enabled", unit=unit.name)
            survived = self._service_state(unit.name)["active"]
            self._run(["systemctl", "enable", "--now", unit.name])
            if survived:
                # `enable --now` leaves a running service alone: it would keep the old code.
                self._run(["systemctl", "restart", unit.name])
            journal.applied(index)

    def _write_absolute_config_pointer(
        self,
        configuration: InstallConfiguration,
        journal: InstallJournal,
        *,
        owner_id: int,
        group_id: int,
    ) -> Path:
        """Write the final one-variable src/.env after all other mutations."""
        app_env_path = (configuration.config_dir / "app_env.json").resolve(strict=False)
        try:
            document = json.loads(app_env_path.read_text(encoding="utf-8"))
            values = {
                item["name"]: item["value"]
                for item in document["variables"]
            }
            configured_path = values["APP_ENV_PATH"]
        except (OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
            raise InstallationError(
                f"Nie można wyznaczyć APP_ENV_PATH dla src/.env: {exc}"
            ) from exc
        if not isinstance(configured_path, str) or any(
            character in configured_path for character in ("\x00", "\r", "\n")
        ):
            raise InstallationError("APP_ENV_PATH nie może zostać zapisany w src/.env")
        resolved_configured_path = absolute(
            configured_path, "APP_ENV_PATH"
        )
        if resolved_configured_path != app_env_path:
            raise InstallationError(
                "APP_ENV_PATH nie wskazuje zainstalowanego app_env.json"
            )

        source_root = (configuration.install_dir / "src").resolve(strict=False)
        if not source_root.is_dir():
            raise InstallationError(f"Brak katalogu źródłowego aplikacji: {source_root}")
        target = source_root / ".env"
        content = f"ABSOLUTE_CONFIG_PATH={configured_path}\n"

        def write_env() -> None:
            access = self._application_access(configuration.mode, owner_id)
            atomic_text(target, content, mode=access.file, owner=(access.owner, group_id))

        self._replace(target, journal, write_env)
        return target

    def _set_checkout_permissions(self, configuration: InstallConfiguration,
                                  journal: InstallJournal, uid: int, gid: int) -> None:
        root = configuration.package_dir
        tree = []
        for path in [root, *root.rglob("*")]:
            metadata = path.lstat()
            tree.append({"path": "." if path == root else str(path.relative_to(root)),
                         "uid": metadata.st_uid, "gid": metadata.st_gid,
                         "mode": stat.S_IMODE(metadata.st_mode)})
        index = journal.prepare("checkout_permissions", path=str(root), tree=tree)
        self._set_ownership(root, uid, gid, configuration.mode)
        journal.applied(index)

    @staticmethod
    def _application_access(mode: str, uid: int) -> Access:
        """In the system mode root runs the code and obeys the settings: whoever could change them would be root."""
        if mode == "system":
            # Production always runs as root; tests fake effective_uid only.
            return Access(0 if os.geteuid() == 0 else uid, PROTECTED_DIRECTORY_MODE, PROTECTED_FILE_MODE, PROTECTED_EXECUTABLE_MODE)
        return Access(uid, APPLICATION_DIRECTORY_MODE, APPLICATION_FILE_MODE, APPLICATION_EXECUTABLE_MODE)

    def _set_ownership(self, root: Path, uid: int, gid: int, mode: str) -> None:
        if not root.exists():
            return
        access = self._application_access(mode, uid)
        for path in [root, *root.rglob("*")]:
            if path.is_symlink():
                os.lchown(path, access.owner, gid)
                continue
            current = path.stat().st_mode
            os.chown(path, access.owner, gid)
            if path.is_dir():
                path.chmod(access.directory)
            elif current & stat.S_IXUSR:
                path.chmod(access.executable)
            else:
                path.chmod(access.file)

    def _verify(self, configuration: InstallConfiguration) -> dict[str, Any]:
        if configuration.mode == "dev" and not configuration.clone_repo:
            if (
                not configuration.install_dir.is_symlink()
                or configuration.install_dir.resolve(strict=False) != configuration.package_dir
            ):
                raise InstallationError("Nieprawidłowe dowiązanie instalacji dev")
        elif self._marker(configuration.install_dir) is None:
            raise InstallationError("Brak znacznika zainstalowanej aplikacji")
        resources = configuration.config_dir
        app_env_path = resources / "app_env.json"
        try:
            app_env_document = json.loads(app_env_path.read_text(encoding="utf-8"))
            validate_environment(app_env_document)
            environment_values = {
                item["name"]: item["value"]
                for item in app_env_document["variables"]
            }
            configured_app_env_path = Path(
                environment_values["APP_ENV_PATH"]
            ).resolve(strict=False)
            if configured_app_env_path != app_env_path.resolve(strict=False):
                raise ValueError("APP_ENV_PATH nie wskazuje zainstalowanego app_env.json")
            manifest_name = environment_values["MODULES_MANIFEST_FILE"]
            manifest_path = resources / manifest_name
            if Path(environment_values["MODULES_MANIFEST_PATH"]) != manifest_path:
                raise ValueError(
                    "MODULES_MANIFEST_PATH nie odpowiada APP_CONFIG_DIR/MODULES_MANIFEST_FILE"
                )
            modules_document = json.loads(manifest_path.read_text(encoding="utf-8"))
            if modules_document.get("kind") != "agents-system-modules-manifest":
                raise ValueError("nieprawidłowe kind manifestu modułów")
            for child in modules_document["children"]:
                module_manifest = Path(child["manifest_path"])
                module_root = Path(child["absolute_module_path"]).resolve()
                if not module_manifest.is_absolute() or ".." in module_manifest.parts:
                    raise ValueError("nieprawidłowa ścieżka manifestu modułu")
                module_manifest.resolve().relative_to(module_root)
                detail = json.loads(module_manifest.read_text(encoding="utf-8"))
                if (detail.get("kind") != "module-manifest"
                        or detail.get("schema_version") != 1
                        or detail.get("module_name") != child["module_name"]):
                    raise ValueError("nieprawidłowy manifest modułu")
        except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            raise InstallationError(f"Nieprawidłowe zasoby w {resources}: {exc}") from exc
        env_path = configuration.install_dir / "src" / ".env"
        expected_env = (
            f"ABSOLUTE_CONFIG_PATH={environment_values['APP_ENV_PATH']}\n"
        )
        try:
            env_content = env_path.read_text(encoding="utf-8")
        except OSError as exc:
            raise InstallationError(f"Nie można odczytać {env_path}: {exc}") from exc
        if env_content != expected_env:
            raise InstallationError(
                f"{env_path} musi zawierać wyłącznie ABSOLUTE_CONFIG_PATH"
            )

        installer_module = Path(environment_values["MODULES_DIR"]) / INSTALLER_MODULE_NAME
        if not (installer_module / "__main__.py").is_file():
            raise InstallationError(f"Brak zainstalowanej paczki instalatora: {installer_module}")
        for filename in HELP_MANIFEST_FILES.values():
            if not (installer_module / "resources" / filename).is_file():
                raise InstallationError(f"Brak pomocy instalatora: {filename}")
        commands: list[str] = []
        for name, source in self._command_sources(configuration, installed=True):
            target = configuration.commands_dir / name
            if not target.is_symlink() or target.resolve(strict=False) != source.resolve(strict=False):
                raise InstallationError(f"Nieprawidłowe dowiązanie komendy: {target}")
            commands.append(str(target))
        if configuration.mode == "system":
            self._await_services(configuration, environment_values)
        return {
            "status": "installed",
            "mode": configuration.mode,
            "install_dir": str(configuration.install_dir),
            "config_dir": str(configuration.config_dir),
            "environment_file": str(configuration.install_dir / "src" / ".env"),
            "commands": commands,
            "service": f"{configuration.app_name}.service" if configuration.mode == "system" else None,
        }
