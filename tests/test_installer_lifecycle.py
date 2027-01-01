"""Lifecycle mutations execute only in temporary trees with mocked systemd."""
from __future__ import annotations
from dataclasses import replace
import json
import os
from pathlib import Path
import pwd
import subprocess
import shutil
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'src')]
from tests.installer_case import InstalledCase
from install.src.parent import InstallerParent
from install.src.enums import InstallerMode
from install.src.installer import Installer, install_parser
from install.src.journal import InstallJournal
from install.src.reconfigure import Reconfigure
from install.src.reinstaller import Reinstaller
from install.src.uninstaller import Uninstaller
from install.src.errors import InstallationError
from install.src.shared import lifecycle_parser
from install.src.shared.lifecycle import read_environment
from install.src.shared.offices import prepare_services_account
from install.src.rollback import InstallationRollback
from manifests import ManifestValidator
from manifests.app.helpers.manifests_validator import ManifestValidationStrategy


# Every test builds its own tree, so internal_scripts/run_tests.py runs them in parallel parts.
TEST_SHARDS = 5


class LifecycleTests(InstalledCase):
    def test_the_offices_are_there_before_any_runtime_starts(self):
        started = next(i for i, item in enumerate(self.calls) if item[:3] == ['systemctl', 'enable', '--now'])
        accounts = {'agents_ipc_office': self.config.user_system, 'agents_data_office': 'agents-services'}
        for office, (module, account) in zip(self.offices(), accounts.items()):
            call = next(call for call in self.calls if call[1:3] == ['-m', module])
            self.assertEqual(call[-4:], ['--directory', str(office), '--account', account])
            self.assertLess(self.calls.index(call), started)
            for writable in (self.config.config_dir, self.config.data_dir, self.config.install_dir):
                self.assertFalse((Path('/') / office.relative_to(self.system_root)).is_relative_to(writable))

    def test_the_services_runtime_has_its_own_account_without_a_login(self):
        created = next(call for call in self.calls if call[0] == 'useradd')
        self.assertEqual(created, ['useradd', '--system', '--user-group', '--home-dir', '/nonexistent', '--no-create-home',
                                   '--shell', '/usr/sbin/nologin', 'agents-services'])
        self.assertLess(self.calls.index(created), next(i for i, call in enumerate(self.calls) if call[1:3] == ['-m', 'agents_data_office']))
        unit = (self.units / 'agents-system-services.service').read_text()
        self.assertIn('User=agents-services\n', unit)
        self.assertIn(f'SupplementaryGroups={self.config.user_system}\n', unit)
        journal = InstallJournal.open(Path(self.journal))
        self.assertIn({'kind': 'created_user', 'name': 'agents-services'},
                      [{key: item.get(key) for key in ('kind', 'name')} for item in journal.state['mutations']])

    def test_a_login_account_is_not_taken_for_the_services_runtime(self):
        foreign = pwd.struct_passwd(('agents-services', 'x', 1234, 1234, '', '/home/x', '/bin/bash'))
        journal = InstallJournal.open(Path(self.journal))
        for account in (foreign, pwd.struct_passwd((*foreign[:2], 0, *foreign[3:6], '/usr/sbin/nologin'))):
            with patch('install.src.shared.offices.pwd.getpwnam', return_value=account), self.assertRaisesRegex(InstallationError, 'SERVICES_ACCOUNT'):
                prepare_services_account({'SERVICES_ACCOUNT': 'agents-services'}, journal, self.runner)

    def test_uninstall_keeps_the_offices_unless_data_is_purged(self):
        for office in self.offices():
            (office / 'bans.json').write_text('{}')
        # The settings that name them go with the uninstalled system.
        offices = self.offices()
        result = Uninstaller(installer=self.installer).execute(self.arguments(InstallerMode.UNINSTALL))
        self.assertTrue(all((office / 'bans.json').is_file() for office in offices))
        InstallationRollback(runner=self.runner, effective_uid=0).rollback(Path(result['journal']))
        Uninstaller(installer=self.installer).execute(self.arguments(InstallerMode.UNINSTALL, '--purge-data'))
        self.assertFalse(any(office.exists() for office in offices))

    def test_missing_cryptography_stops_the_installation_before_it_changes_anything(self):
        original_runner, before = self.installer.runner, (self.config.config_dir / 'app_env.json').read_bytes()

        def without_cryptography(argv, **kwargs):
            if 'cryptography' in argv[-1]:
                return subprocess.CompletedProcess(argv, 1, '', "No module named 'cryptography'")
            return original_runner(argv, **kwargs)

        self.installer.runner = without_cryptography
        self.calls.clear()
        with self.assertRaisesRegex(InstallationError, 'cryptography'):
            self.installer.install_configuration(replace(self.config, force=True))
        self.assertFalse([call for call in self.calls if call[:2] in (['systemctl', 'stop'], ['systemctl', 'enable'])])
        self.assertEqual((self.config.config_dir / 'app_env.json').read_bytes(), before)

    def test_installs_root_manager_unit_after_config_pointer(self):
        unit = self.units / 'agents-system-manager.service'
        content = unit.read_text()
        self.assertIn('User=root\nGroup=root\n', content)
        self.assertIn('Environment="APP_NAME=agents-system-manager"', content)
        self.assertIn('-u -m agents_manager_runtime', content)
        self.assertNotIn('{{', content)
        self.assertIn(['systemctl', 'enable', '--now', unit.name], self.calls)
        self.assertIn(['systemctl', 'is-active', unit.name], self.calls)

    def test_installs_root_docker_unit_after_manager_unit(self):
        unit = self.units / 'agents-system-docker.service'
        content = unit.read_text()
        self.assertIn('User=root\nGroup=root\n', content)
        self.assertIn('Environment="APP_NAME=agents-system-docker"', content)
        self.assertIn('-u -m agents_data_backend.runtime', content)
        self.assertNotIn('{{', content)
        enabled = [call[3] for call in self.calls if call[:3] == ['systemctl', 'enable', '--now']]
        self.assertLess(enabled.index('agents-system-manager.service'), enabled.index(unit.name))
        self.assertIn(['systemctl', 'is-active', unit.name], self.calls)

    def test_installs_root_shell_unit_after_docker_unit(self):
        unit = self.units / 'agents-system-shell.service'
        content = unit.read_text()
        self.assertIn('User=root\nGroup=root\n', content)
        self.assertIn('Environment="APP_NAME=agents-system-shell"', content)
        self.assertIn('-u -m agents_shell.runtime', content)
        self.assertIn('Environment="SYSTEM_SHELL_RUNTIME_SOCKET=', content)
        self.assertNotIn('{{', content)
        enabled = [call[3] for call in self.calls if call[:3] == ['systemctl', 'enable', '--now']]
        self.assertLess(enabled.index('agents-system-docker.service'), enabled.index(unit.name))
        self.assertIn(['systemctl', 'is-active', unit.name], self.calls)

    def test_a_service_that_survived_is_restarted_with_the_new_code(self):
        # The fake systemctl reports every unit as active.
        for unit in ('agents-system-shell.service', 'agents-system-manager.service'):
            enable = self.calls.index(['systemctl', 'enable', '--now', unit])
            self.assertEqual(self.calls[enable + 1], ['systemctl', 'restart', unit])

    def test_installs_the_agents_shell_client_and_lists_it_in_etc_shells(self):
        shell = self.environment_value('AGENTS_SHELL_PATH')
        client = self.system_root / shell.lstrip('/')
        self.assertEqual(client.stat().st_mode & 0o7777, 0o755)
        content = client.read_text()
        self.assertTrue(content.startswith('#!/usr/bin/python3 -I\n'))
        self.assertIn(f'SOCKET_PATH = "{self.environment_value("SYSTEM_SHELL_RUNTIME_SOCKET")}"', content)
        self.assertNotIn('{{SYSTEM_SHELL_RUNTIME_SOCKET}}', content)
        self.assertEqual((self.system_root / 'etc/shells').read_text(), f'/bin/sh\n/bin/bash\n{shell}\n')

    def test_installs_the_mcp_adapter_rendered_with_the_client_path(self):
        adapter = self.system_root / self.environment_value('AGENTS_SHELL_MCP_PATH').lstrip('/')
        self.assertEqual(adapter.stat().st_mode & 0o7777, 0o755)
        content = adapter.read_text()
        self.assertIn('agents-shell-mcp: MCP adapter of agent accounts', content)
        self.assertIn(f'CLIENT_PATH = "{self.environment_value("AGENTS_SHELL_PATH")}"', content)
        self.assertNotIn('{{', content)
        self.assertNotIn(str(adapter.relative_to(self.system_root)), (self.system_root / 'etc/shells').read_text())

    def test_installs_the_services_client_and_uninstall_removes_it(self):
        client = self.system_root / self.environment_value('AGENTS_SERVICES_PATH').lstrip('/')
        self.assertEqual(client.stat().st_mode & 0o7777, 0o755)
        content = client.read_text()
        self.assertIn(f'SOCKET_PATH = "{self.environment_value("SYSTEM_SERVICES_RUNTIME_SOCKET")}"', content)
        self.assertNotIn('{{', content)
        self.assertNotIn(self.environment_value('AGENTS_SERVICES_PATH'), (self.system_root / 'etc/shells').read_text())
        self.assertFalse(Path(self.environment_value('SYSTEM_SERVICES_RUNTIME_SOCKET')).is_relative_to(self.config.runtime_dir))
        Uninstaller(installer=self.installer).execute(self.arguments(InstallerMode.UNINSTALL))
        self.assertFalse(client.exists())
        self.assertFalse((self.units / 'agents-system-services.service').exists())

    def test_shell_socket_lives_outside_the_application_runtime_dir(self):
        socket_path = Path(self.environment_value('SYSTEM_SHELL_RUNTIME_SOCKET'))
        self.assertEqual(socket_path.parent, Path(f'{self.config.runtime_dir}-shell'))
        self.assertEqual(socket_path.parent.stat().st_mode & 0o7777, 0o755)

    def test_uninstall_removes_the_login_shell_and_rollback_restores_it(self):
        shell = self.environment_value('AGENTS_SHELL_PATH')
        client = self.system_root / shell.lstrip('/')
        adapter = self.system_root / self.environment_value('AGENTS_SHELL_MCP_PATH').lstrip('/')
        shells = self.system_root / 'etc/shells'
        installed = shells.read_text()
        agent = pwd.struct_passwd(('mimir', 'x', 1007, 1007, '', '/home/mimir', shell))
        with patch('install.src.shared.login_shell.pwd.getpwall', return_value=[self.account, agent]):
            result = Uninstaller(installer=self.installer).execute(self.arguments(InstallerMode.UNINSTALL))
        self.assertEqual((result['login_shell'], result['login_shell_accounts']), (shell, ['mimir']))
        self.assertFalse(client.exists())
        self.assertFalse(adapter.exists())
        self.assertEqual(shells.read_text(), '/bin/sh\n/bin/bash\n')
        InstallationRollback(runner=self.runner, effective_uid=0).rollback(Path(result['journal']))
        self.assertEqual(shells.read_text(), installed)
        self.assertEqual(client.stat().st_mode & 0o7777, 0o755)
        self.assertEqual(adapter.stat().st_mode & 0o7777, 0o755)

    def test_foreign_file_at_the_login_shell_path_is_refused(self):
        client = self.system_root / self.environment_value('AGENTS_SHELL_PATH').lstrip('/')
        client.write_text('#!/bin/sh\nforeign\n')
        with self.assertRaisesRegex(InstallationError, 'Obcy plik'):
            Uninstaller(installer=self.installer).execute(self.arguments(InstallerMode.UNINSTALL))
        self.assertEqual(client.read_text(), '#!/bin/sh\nforeign\n')

    def test_foreign_file_at_the_mcp_adapter_path_is_refused(self):
        adapter = self.system_root / self.environment_value('AGENTS_SHELL_MCP_PATH').lstrip('/')
        adapter.write_text('#!/bin/sh\nforeign\n')
        with self.assertRaisesRegex(InstallationError, 'Obcy plik'):
            Uninstaller(installer=self.installer).execute(self.arguments(InstallerMode.UNINSTALL))
        self.assertEqual(adapter.read_text(), '#!/bin/sh\nforeign\n')

    def test_failed_manager_activation_rolls_back_both_units(self):
        manager = self.units / 'agents-system-manager.service'
        before = manager.read_bytes()
        original_runner = self.installer.runner
        failed = False

        def fail_manager(argv, **kwargs):
            nonlocal failed
            if not failed and argv == ['systemctl', 'enable', '--now', manager.name]:
                failed = True
                return subprocess.CompletedProcess(argv, 1, '', 'manager activation failed')
            return original_runner(argv, **kwargs)

        self.installer.runner = fail_manager
        path = self.new_environment(MAX_MESSAGE_BYTES_BASE='4096')
        with self.assertRaisesRegex(InstallationError, 'manager activation failed'):
            Reconfigure(installer=self.installer).execute(self.arguments(InstallerMode.RECONFIGURE, '--envs', str(path)))
        self.assertEqual(json.loads(self.journals[-1].path.read_text())['status'], 'rolled-back')
        self.assertEqual(manager.read_bytes(), before)
        for name in ('agents-system.service', manager.name):
            self.assertIn(['systemctl', 'start', name], self.calls)

    def test_foreign_manager_unit_is_rejected_before_mutations(self):
        unit = self.units / 'agents-system-manager.service'
        unit.write_text('foreign service')
        before = len(self.calls)
        with self.assertRaisesRegex(InstallationError, 'Usługa nie należy'):
            Uninstaller(installer=self.installer).execute(self.arguments(InstallerMode.UNINSTALL))
        self.assertEqual(len(self.calls), before)
        self.assertEqual(unit.read_text(), 'foreign service')

    def test_dev_lifecycle_rejects_manager_runtime_socket(self):
        from install.src.shared.lifecycle import validate_dev_runtime_stopped
        from install.src.consts.consts import DEV_RUNTIME_SOCKET_VARIABLES
        configuration = replace(self.config, mode='dev')
        document = {'variables': [
            {'name': name, 'value': str(self.base / (name + '.sock'))}
            for name in DEV_RUNTIME_SOCKET_VARIABLES
        ]}
        validate_dev_runtime_stopped(document, configuration)
        socket_path = self.base / 'SYSTEM_AGENT_MANAGER_RUNTIME_SOCKET.sock'
        socket_path.touch()
        with self.assertRaisesRegex(InstallationError, 'Zatrzymaj runtime dev'):
            validate_dev_runtime_stopped(document, configuration)
        validate_dev_runtime_stopped(document, self.config)

    def test_invoker_membership_is_added_after_verification(self):
        events = []
        config = replace(self.config, force=True)
        verify = self.installer._verify
        def verified(configuration):
            events.append('verify')
            return verify(configuration)
        def membership(configuration, journal, gid):
            events.append('membership')
            self.assertEqual(configuration.invoker.name, config.invoker.name)
            self.assertEqual(gid, self.group.gr_gid)
        with patch.object(self.installer, '_prepare_account', return_value=(os.getuid(), os.getgid())), patch.object(self.installer, '_verify', side_effect=verified), patch.object(self.installer, '_add_invoker_to_access_group', side_effect=membership):
            self.installer.install_configuration(config)
        self.assertEqual(events, ['verify', 'membership'])

    def test_installed_wrappers_use_copied_help_and_require_confirmation(self):
        package = self.config.install_dir / 'src/install'
        self.assertEqual(Path(self.install_result['installer_module_dir']), package)
        self.assertTrue((package / '__main__.py').is_file())
        for operation, filename in [('uninstall', 'uninstaller.json'), ('reinstall', 'reinstaller.json'), ('reconfigure', 'reconfigure.json')]:
            wrapper = self.config.commands_dir / ('asystem-' + operation)
            self.assertTrue(wrapper.is_symlink())
            document_path = package / 'resources' / filename
            document = json.loads(document_path.read_text())
            document['description'] = 'Pomoc ze zainstalowanej paczki ' + operation
            document_path.write_text(json.dumps(document))
            result = subprocess.run([str(wrapper), '--help'], cwd=self.base, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(document['description'], result.stdout)
            self.assertIn('--yes', result.stdout)
            args = [str(wrapper), '--journal', '/tmp/no-such-journal']
            if operation == 'reconfigure':
                args += ['--envs', '/tmp/no-such-environment']
            result = subprocess.run(args, cwd=self.base, capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            self.assertIn('Wymagana flaga --yes', result.stderr)

    def test_classes_follow_abstract_contract_and_modes(self):
        for cls in (Installer, Uninstaller, Reinstaller, Reconfigure):
            self.assertTrue(issubclass(cls, InstallerParent))
        self.assertEqual(InstallerMode.REINSTALL.value, 'reinstall')

    def test_reconfigure_updates_config_runtime_class_and_unit(self):
        path = self.new_environment(MAX_MESSAGE_BYTES_BASE='2048')
        data = self.config.data_dir / 'preserve.txt'
        data.write_text('saved')
        result = Reconfigure(installer=self.installer).execute(self.arguments(InstallerMode.RECONFIGURE, '--envs', str(path)))
        self.assertEqual(result['status'], 'reconfigured')
        values = {item['name']: item['value'] for item in read_environment(self.config.config_dir / 'app_env.json')['variables']}
        self.assertEqual(values['MAX_MESSAGE_BYTES_BASE'], '2048')
        self.assertEqual(data.read_text(), 'saved')
        self.assertTrue((self.config.install_dir / 'src/lib/configuration/configuration.py').is_file())
        self.assertIn(['systemctl', 'stop', 'agents-system.service'], self.calls)
        self.assertIn(['systemctl', 'stop', 'agents-system-manager.service'], self.calls)
        self.assertIn(['systemctl', 'enable', '--now', 'agents-system-manager.service'], self.calls)
        self.assertIn(['systemctl', 'enable', '--now', 'agents-system.service'], self.calls)

    def test_only_the_owner_can_write_what_root_runs_also_after_every_operation(self):
        def writable_or_unreadable():
            return [str(path) for root in (self.config.install_dir, self.config.config_dir) for path in (root, *root.rglob('*'))
                    if not path.is_symlink() and (path.stat().st_mode & 0o027 or not path.stat().st_mode & 0o040)]

        self.assertEqual(writable_or_unreadable(), [])
        # A strict umask of the administrator must not lock the services out either.
        self.addCleanup(os.umask, os.umask(0o077))
        path = self.new_environment(MAX_MESSAGE_BYTES_BASE='2048')
        Reconfigure(installer=self.installer).execute(self.arguments(InstallerMode.RECONFIGURE, '--envs', str(path)))
        self.assertEqual(writable_or_unreadable(), [])
        with patch.object(self.installer, '_prepare_account', return_value=(os.getuid(), os.getgid())):
            Reinstaller(installer=self.installer).execute(self.arguments(InstallerMode.REINSTALL))
        self.assertEqual(writable_or_unreadable(), [])

    def test_invalid_env_is_rejected_before_journal_or_service_access(self):
        path = self.new_environment(MAX_MESSAGE_BYTES_BASE='zero')
        before = len(self.calls)
        with patch.object(InstallJournal, 'open') as opened, patch.object(InstallJournal, 'create') as created:
            with self.assertRaisesRegex(InstallationError, 'positive integer'):
                Reconfigure(installer=self.installer).execute(self.arguments(InstallerMode.RECONFIGURE, '--envs', str(path)))
            opened.assert_not_called()
            created.assert_not_called()
        self.assertEqual(len(self.calls), before)

    def test_reconfigure_rejects_infrastructure_migration(self):
        path = self.new_environment(USER_SYSTEM='other-user')
        with self.assertRaisesRegex(InstallationError, 'USER_SYSTEM'):
            Reconfigure(installer=self.installer).execute(self.arguments(InstallerMode.RECONFIGURE, '--envs', str(path)))
        self.assertEqual(len(self.journals), 1)

    def test_failed_reconfigure_restores_files_and_service(self):
        old = (self.config.config_dir / 'app_env.json').read_bytes()
        source = self.config.install_dir / 'src/lib/configuration/configuration.py'
        source_before = source.read_bytes()
        path = self.new_environment(MAX_MESSAGE_BYTES_BASE='4096')
        self.fail_restart = True
        with self.assertRaisesRegex(InstallationError, 'injected restart failure'):
            Reconfigure(installer=self.installer).execute(self.arguments(InstallerMode.RECONFIGURE, '--envs', str(path)))
        self.assertEqual((self.config.config_dir / 'app_env.json').read_bytes(), old)
        self.assertEqual(source.read_bytes(), source_before)
        self.assertEqual(json.loads(self.journals[-1].path.read_text())['status'], 'rolled-back')
        self.assertIn(['systemctl', 'start', 'agents-system.service'], self.calls)
        self.assertIn(['systemctl', 'start', 'agents-system-manager.service'], self.calls)

    def test_reinstall_preserves_configuration_and_data(self):
        data = self.config.data_dir / 'keep.txt'
        data.write_text('saved')
        environment = (self.config.config_dir / 'app_env.json').read_bytes()
        with patch.object(self.installer, '_prepare_account', return_value=(os.getuid(), os.getgid())):
            result = Reinstaller(installer=self.installer).execute(self.arguments(InstallerMode.REINSTALL))
        self.assertEqual(result['status'], 'reinstalled')
        self.assertEqual((self.config.config_dir / 'app_env.json').read_bytes(), environment)
        self.assertEqual(data.read_text(), 'saved')
        state = json.loads((Path(result['journal']) / 'journal.json').read_text())
        self.assertEqual(state['outputs']['status'], 'reinstalled')

    def forget(self, *names, **changes):
        """The settings as an older release left them: without some, and with values of somebody's own."""
        path = self.config.config_dir / 'app_env.json'
        document = json.loads(path.read_text())
        document['variables'] = [{**item, 'value': changes.get(item['name'], item['value'])} for item in document['variables'] if item['name'] not in names]
        path.write_text(json.dumps(document))

    def test_an_update_brings_the_settings_an_older_installation_lacks(self):
        directory = self.environment_value('DATA_OFFICE_DIR')
        self.forget('DATA_SERVICE_URL', 'DATA_OFFICE_DIR', MAX_MESSAGE_BYTES_BASE='2048')
        with patch.object(self.installer, '_prepare_account', return_value=(os.getuid(), os.getgid())):
            result = Reinstaller(installer=self.installer).execute(self.arguments(InstallerMode.REINSTALL))
        self.assertEqual(result['status'], 'reinstalled')
        self.assertEqual(self.environment_value('DATA_SERVICE_URL'), 'http://127.0.0.1:3000')
        self.assertEqual(self.environment_value('DATA_OFFICE_DIR'), directory, 'a value may refer to other settings')
        self.assertEqual(self.environment_value('MAX_MESSAGE_BYTES_BASE'), '2048', 'what somebody has set stays')
        self.assertIn('DATA_SERVICE_URL', (self.config.install_dir / 'src/lib/configuration/configuration.py').read_text())

    def test_an_older_installation_can_be_removed_with_newer_code(self):
        self.forget('DATA_SERVICE_URL')
        self.assertEqual(Uninstaller(installer=self.installer).execute(self.arguments(InstallerMode.UNINSTALL))['status'], 'uninstalled')

    def test_settings_given_by_hand_must_be_complete(self):
        document = json.loads(self.new_environment().read_text())
        document['variables'] = [item for item in document['variables'] if item['name'] != 'DATA_SERVICE_URL']
        path = self.base / 'incomplete.json'
        path.write_text(json.dumps(document))
        with self.assertRaisesRegex(InstallationError, 'DATA_SERVICE_URL'):
            Reconfigure(installer=self.installer).execute(self.arguments(InstallerMode.RECONFIGURE, '--envs', str(path)))

    def test_uninstall_preserves_data_and_rollback_restores_app(self):
        data = self.config.data_dir / 'keep.txt'
        data.write_text('saved')
        result = Uninstaller(installer=self.installer).execute(self.arguments(InstallerMode.UNINSTALL))
        self.assertEqual(result['status'], 'uninstalled')
        self.assertFalse(self.config.install_dir.exists())
        self.assertFalse(self.config.config_dir.exists())
        self.assertFalse((self.units / 'agents-system.service').exists())
        self.assertFalse((self.units / 'agents-system-manager.service').exists())
        self.assertFalse((self.config.commands_dir / 'asystem').exists())
        self.assertEqual(data.read_text(), 'saved')
        InstallationRollback(runner=self.runner, effective_uid=0).rollback(Path(result['journal']))
        self.assertTrue(self.config.install_dir.is_dir())
        self.assertTrue((self.units / 'agents-system-manager.service').is_file())
        self.assertTrue((self.config.commands_dir / 'asystem').is_symlink())
        self.assertTrue((self.config.config_dir / 'app_env.json').is_file())
        self.assertTrue((self.config.data_dir / 'installed_modules/agents-system.json').is_file())
        self.assertEqual(data.read_text(), 'saved')

    def test_explicit_purge_removes_only_marked_data(self):
        result = Uninstaller(installer=self.installer).execute(self.arguments(InstallerMode.UNINSTALL, '--purge-data'))
        self.assertFalse(result['data_preserved'])
        self.assertFalse(self.config.data_dir.exists())

    def test_foreign_command_is_rejected_before_mutations(self):
        command = self.config.commands_dir / 'asystem'
        command.unlink()
        command.write_text('foreign')
        with self.assertRaisesRegex(InstallationError, 'Obca'):
            Uninstaller(installer=self.installer).execute(self.arguments(InstallerMode.UNINSTALL))
        self.assertEqual(command.read_text(), 'foreign')
        self.assertEqual(len(self.journals), 1)

    def test_dev_reconfigure_and_uninstall_keep_the_checkout(self):
        checkout = self.base / 'checkout'
        checkout.mkdir()
        for directory in ('src', 'resources', 'internal_scripts', 'host_scripts', 'install'):
            shutil.copytree(ROOT / directory, checkout / directory,
                            ignore=shutil.ignore_patterns('__pycache__', '*.egg-info', 'build', 'node_modules'))
        shutil.copy2(ROOT / 'VERSION', checkout)
        installer = Installer(checkout, environment={}, effective_uid=0, unit_root=self.units)
        arguments = install_parser().parse_args([
            '--yes', '--mode', 'dev', '--invoker', self.account.pw_name,
            '--target', str(self.base / 'dev-link'), '--config-dir', str(self.base / 'dev-config'),
            '--data-dir', str(self.base / 'dev-data'), '--runtime-dir', str(self.base / 'dev-run'),
            '--commands-dir', str(self.base / 'dev-bin'),
        ])
        configuration = installer.resolve(arguments)
        result = installer.execute(arguments)
        self.assertTrue(configuration.install_dir.is_symlink())
        # Resolving an existing managed symlink must retain its install identity.
        self.assertEqual(installer.resolve(arguments).install_dir, configuration.install_dir)
        document = read_environment(configuration.config_dir / 'app_env.json')
        for item in document['variables']:
            if item['name'] == 'MAX_MESSAGE_BYTES_BASE':
                item['value'] = '4096'
        envs = self.base / 'dev-new.json'
        envs.write_text(json.dumps(document))
        reconfigured = Reconfigure(installer=installer).execute(lifecycle_parser(InstallerMode.RECONFIGURE).parse_args([
            '--yes', '--journal', result['journal'], '--envs', str(envs),
        ]))
        self.assertEqual(reconfigured['status'], 'reconfigured')
        removed = Uninstaller(installer=installer).execute(lifecycle_parser(InstallerMode.UNINSTALL).parse_args([
            '--yes', '--journal', reconfigured['journal'],
        ]))
        self.assertEqual(removed['status'], 'uninstalled')
        self.assertTrue(checkout.is_dir())
        self.assertFalse(configuration.install_dir.is_symlink())
        self.assertFalse((checkout / 'src/.env').exists())
        self.assertTrue(configuration.data_dir.is_dir())
        InstallationRollback(effective_uid=0).rollback(Path(removed['journal']))
        self.assertTrue(configuration.install_dir.is_symlink())
        self.assertTrue((checkout / 'src/.env').is_file())

    def test_lifecycle_contracts_match_parser_flags(self):
        for mode in (InstallerMode.UNINSTALL, InstallerMode.REINSTALL, InstallerMode.RECONFIGURE, InstallerMode.ROLLBACK,
                     InstallerMode.DEPLOY, InstallerMode.BACKUP, InstallerMode.RESTORE):
            from install.src.consts import HELP_MANIFEST_FILES
            contract = json.loads((ROOT / 'install/src/resources' / HELP_MANIFEST_FILES[mode.value]).read_text())
            expected = [option for action in lifecycle_parser(mode)._actions for option in action.option_strings]
            self.assertEqual(contract['flag_names'], expected)
            declared = [option for flag in contract['flags'] for option in (flag.get('short'), flag.get('long'), *flag.get('aliases', [])) if option]
            self.assertEqual(declared, expected)

    def test_reconfigure_wrapper_validates_spaced_env_path_before_journal(self):
        path = self.base / 'broken configuration.json'
        path.write_text('{broken')
        result = subprocess.run([
            'bash', str(ROOT / 'install/reconfigure.sh'), '--yes', '--journal', '/tmp/no-journal',
            '--envs', str(path),
        ], cwd=self.base, capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn('Nie można odczytać konfiguracji', result.stderr)
        self.assertNotIn('Traceback', result.stderr)

    def test_root_required_before_mutating_operations(self):
        installer = Installer(ROOT, effective_uid=1000)
        with self.assertRaisesRegex(InstallationError, 'root'):
            Uninstaller(installer=installer).execute(self.arguments(InstallerMode.UNINSTALL))
        with self.assertRaisesRegex(InstallationError, 'root'):
            Reinstaller(installer=installer).execute(self.arguments(InstallerMode.REINSTALL))


class StrategyTests(unittest.TestCase):
    def test_strategy_can_be_injected_without_changing_dispatch(self):
        from dataclasses import dataclass
        from manifests.app.models.manifest_abc import ManifestModel
        @dataclass(kw_only=True)
        class ExampleModel(ManifestModel):
            valid: bool
            def _validate_content(self):
                def check():
                    if not self.valid:
                        raise ValueError('invalid example')
                self._capture('valid', check)
        class ExampleStrategy(ManifestValidationStrategy):
            kind = 'example'
            def create_model(self, data):
                return ExampleModel(valid=data.get('valid', False))
        strategy = ExampleStrategy()
        self.assertTrue(ManifestValidator.validate({'kind': 'example', 'valid': True}, strategies=[strategy]))
        with self.assertRaisesRegex(ValueError, 'invalid example'):
            ManifestValidator.validate({'kind': 'example'}, strategies=[strategy])

    def test_environment_errors_are_aggregated(self):
        from manifests.app.exceptions import ManifestValidationError
        with self.assertRaises(ManifestValidationError) as caught:
            ManifestValidator.validate({'kind': 'agents-system-environment', 'schema_version': 2, 'variables': []})
        self.assertGreater(len(caught.exception.errors), 2)


if __name__ == '__main__':
    unittest.main()
