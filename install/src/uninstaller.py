"""Remove proven installation artifacts, retaining data and accounts by default."""
from __future__ import annotations
import argparse
import json
import hashlib
import sys
from pathlib import Path
from typing import Any

from .parent import InstallerParent
from .enums import InstallerMode
from .consts import ENVIRONMENT_FILE, INSTALLER_MODULE_NAME, RUNTIME_UNIT_JOURNAL_KEYS
from .errors import InstallationError
from .installer import Installer
from .journal import InstallJournal
from .shared.lifecycle import (
    validate_dev_runtime_stopped,
    configuration_from_journal, lifecycle_journal_configuration, managed_commands,
    read_installed_environment, require_root, safe_managed_path, transaction,
    validate_environment_identity, validate_owned_installation, validate_managed_unit, validate_owned_directory,
    previous_journal,
)
from .shared.operations import delete_path
from .shared.offices import purge_offices
from .shared.login_shell import uninstall_login_shell
from .shared.runtime_directories import remove_runtime_directories, runtime_directories


class Uninstaller(InstallerParent):
    operation = InstallerMode.UNINSTALL

    def __init__(self, *, installer: Installer | None = None, **installer_options: Any) -> None:
        self.installer = installer or Installer(**installer_options)

    def execute(self, arguments: argparse.Namespace) -> dict[str, Any]:
        self.require_yes(arguments)
        require_root(self.installer.effective_uid)
        previous = previous_journal(arguments, self.installer.app_name)
        if previous.state.get('status') == 'success' and previous.state.get('outputs', {}).get('status') == 'uninstalled':
            return {'status': 'already-uninstalled', 'journal': str(previous.root)}
        configuration = configuration_from_journal(previous, verbose=arguments.verbose, require_source=False)
        validate_owned_installation(configuration, run_root=self.installer.run_root)
        document = read_installed_environment(configuration, self.installer.package_dir)
        validate_environment_identity(document, configuration)
        validate_dev_runtime_stopped(document, configuration)
        commands = managed_commands(previous, configuration)
        self.installer.verbose = configuration.verbose
        unit = self.installer.unit_root / f'{configuration.app_name}.service'
        if configuration.mode == 'system':
            for service in self.installer._unit_paths(configuration):
                validate_managed_unit(service, configuration)
        env = configuration.install_dir / 'src/.env'
        expected = f"ABSOLUTE_CONFIG_PATH={configuration.config_dir / ENVIRONMENT_FILE}\n"
        if env.is_symlink() or not env.is_file() or env.read_text(encoding='utf-8') != expected:
            raise InstallationError(f"Obcy wskaźnik konfiguracji: {env}")
        record_raw = previous.state['configuration'].get('installed_modules_file')
        record = None
        if record_raw:
            record = safe_managed_path(record_raw, 'installed_modules_file')
            values = {item['name']: item['value'] for item in document['variables']}
            expected_record = Path(values['INSTALLED_MODULES_DIR']) / 'agents-system.json'
            if record != expected_record or record.is_symlink():
                raise InstallationError(f"Obcy rejestr modułów: {record}")
            if record.exists():
                fingerprint = previous.state['configuration'].get('installed_modules_sha256')
                if fingerprint is not None and hashlib.sha256(record.read_bytes()).hexdigest() != fingerprint:
                    raise InstallationError(f"Zmieniony rejestr modułów: {record}")
                source = configuration.package_dir / 'resources/agents-system.json'
                if fingerprint is None and source.is_file() and json.loads(record.read_text(encoding='utf-8')) != json.loads(source.read_text(encoding='utf-8')):
                    raise InstallationError(f"Zmieniony rejestr modułów: {record}")
        installer_module = Path(next(item['value'] for item in document['variables'] if item['name'] == 'MODULES_DIR')) / INSTALLER_MODULE_NAME
        validate_owned_directory(installer_module, configuration)
        directories = runtime_directories(configuration, {item['name']: item['value'] for item in document['variables']})
        raw = lifecycle_journal_configuration(configuration, previous, 'uninstall')
        raw['unit_path'] = str(unit)
        raw.update({key: str(unit) for key, unit in zip(RUNTIME_UNIT_JOURNAL_KEYS[1:], self.installer._unit_paths(configuration)[1:])})

        def apply(journal: InstallJournal) -> dict[str, Any]:
            if configuration.mode == 'system':
                for service in reversed(self.installer._unit_paths(configuration)):
                    journal.record('service_state', unit=service.name, **self.installer._service_state(service.name))
                    self.installer._run(['systemctl', 'disable', '--now', service.name])
            for command in commands:
                delete_path(command, journal)
            login_shell: dict[str, Any] = {}
            if configuration.mode == 'system':
                login_shell = uninstall_login_shell(
                    {item['name']: item['value'] for item in document['variables']}, journal,
                    self.installer.shells_file, root=self.installer.system_root,
                    owner=self.installer._login_shell_owner(),
                )
                if login_shell['login_shell_accounts']:
                    print(
                        f"[uninstall] warning: accounts still use {login_shell['login_shell']} as login shell: "
                        f"{', '.join(login_shell['login_shell_accounts'])}", file=sys.stderr,
                    )
                for service in self.installer._unit_paths(configuration):
                    delete_path(service, journal)
                self.installer._run(['systemctl', 'daemon-reload'])
                journal.record('daemon_reload')
            if record is not None:
                delete_path(record, journal)
            if configuration.mode == 'dev' and not configuration.clone_repo:
                delete_path(env.resolve(strict=False), journal)
                delete_path(installer_module, journal)
            if configuration.mode == 'system':
                remove_runtime_directories(configuration.app_name, directories, journal, root=self.installer.system_root)
            else:
                delete_path(configuration.runtime_dir, journal)
            delete_path(configuration.config_dir, journal)
            delete_path(configuration.install_dir, journal)
            if arguments.purge_data:
                delete_path(configuration.data_dir, journal)
                if configuration.mode == 'system':
                    purge_offices(
                        {item['name']: item['value'] for item in document['variables']}, journal,
                        root=self.installer.system_root,
                    )
            return {
                'status': 'uninstalled', 'mode': configuration.mode,
                'install_dir': str(configuration.install_dir),
                'data_preserved': not arguments.purge_data, 'accounts_preserved': True,
                'commands': [],
                **login_shell,
            }

        outputs = transaction(configuration, raw, apply, runner=self.installer.runner, effective_uid=self.installer.effective_uid)
        if arguments.purge_data:
            # The journals hold copies of the deleted data, keys and passwords.
            InstallJournal.forget(configuration.app_name)
            outputs['journal'] = None
        return outputs
