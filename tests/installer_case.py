"""A whole installation in a temporary tree with a mocked systemd, shared by the installer tests."""
from __future__ import annotations
from dataclasses import replace
import grp
import json
import os
from pathlib import Path
import pwd
import shlex
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'src')]
from install.src.installer import Installer, install_parser
from install.src.journal import InstallJournal
from install.src.shared import lifecycle_parser


class InstalledCase(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name)
        self.units = self.base / 'units'
        self.units.mkdir()
        self.calls = []
        self.fail_restart = False
        self.account = pwd.getpwuid(os.getuid())
        self.group = grp.getgrgid(os.getgid())
        self.system_root = self.base / 'system-root'
        (self.system_root / 'etc').mkdir(parents=True)
        (self.system_root / 'run').mkdir()
        (self.system_root / 'etc/shells').write_text('/bin/sh\n/bin/bash\n')
        self.installer = Installer(ROOT, environment={}, effective_uid=0, runner=self.runner, unit_root=self.units,
                                   system_root=self.system_root, socket_answers=lambda path: True)
        config = self.installer.resolve(install_parser().parse_args([
            '--mode', 'system', '--system-user', self.account.pw_name,
            '--system-group', self.group.gr_name, '--target', str(self.base / 'application'),
            '--config-dir', str(self.base / 'config'), '--data-dir', str(self.base / 'data'),
            '--runtime-dir', str(self.system_root / 'run/application'),
        ]))
        self.config = replace(config, commands_dir=self.base / 'bin', user_home=Path(self.account.pw_dir))
        state = self.base / 'state'
        state.mkdir()
        state_patch = patch.object(InstallJournal, 'state_root', state)
        state_patch.start()
        self.addCleanup(state_patch.stop)
        # A computer without the system: the one the tests run on may have it installed.
        accounts_patch = patch('install.src.shared.offices.pwd', SimpleNamespace(getpwnam={}.__getitem__))
        accounts_patch.start()
        self.addCleanup(accounts_patch.stop)
        self.journals = []
        real_create = InstallJournal.create

        def create(*args):
            self.journals.append(real_create(*args))
            return self.journals[-1]

        create_patch = patch.object(InstallJournal, 'create', side_effect=create)
        create_patch.start()
        self.addCleanup(create_patch.stop)
        with patch.object(self.installer, '_prepare_account', return_value=(os.getuid(), os.getgid())):
            self.install_result = self.installer.install_configuration(self.config)
        self.journal = self.install_result['journal']

    def runner(self, argv, **kwargs):
        self.calls.append(list(argv))
        if argv[0] in {'usermod', 'gpasswd', 'groupadd', 'groupdel', 'useradd', 'userdel'}:
            return subprocess.CompletedProcess(argv, 0, '', '')
        if argv[0] in {'systemctl', 'systemd-analyze'}:
            if argv[:3] == ['systemctl', 'enable', '--now']:
                pointer = self.config.install_dir / 'src/.env'
                self.assertTrue(pointer.is_file(), 'runtime must start after .env exists')
                self.assertEqual(pointer.read_text(), f'ABSOLUTE_CONFIG_PATH={self.config.config_dir / "app_env.json"}\n')
                # As the real one: a unit does not start while a directory it may write to is missing.
                for line in (self.units / argv[3]).read_text().splitlines():
                    for path in line.partition('ReadWritePaths=')[2].split():
                        if not path.startswith('-') and not Path(path).exists():
                            return subprocess.CompletedProcess(argv, 1, '', f'226/NAMESPACE: {path}')
            if self.fail_restart and argv[:3] == ['systemctl', 'enable', '--now']:
                self.fail_restart = False
                return subprocess.CompletedProcess(argv, 1, '', 'injected restart failure')
            return subprocess.CompletedProcess(argv, 0, '', '')
        if argv[0] == 'systemd-tmpfiles':
            self.apply_tmpfiles(Path(argv[-1]))
            return subprocess.CompletedProcess(argv, 0, '', '')
        if argv[0] == 'journalctl':
            return subprocess.CompletedProcess(argv, 0, 'the last words of the service', '')
        if argv[1:2] == ['-m'] and argv[2] in {'agents_ipc_office', 'agents_data_office'} and argv[3] == 'init':
            # The offices themselves refuse to work without root; their own tests cover them.
            directory = Path(argv[argv.index('--directory') + 1])
            self.assertTrue(directory.is_relative_to(self.system_root))
            directory.mkdir(exist_ok=True)
            return subprocess.CompletedProcess(argv, 0, '', '')
        return subprocess.run(argv, **kwargs)

    @staticmethod
    def apply_tmpfiles(rule):
        for line in rule.read_text().splitlines():
            if not line.startswith('#'):
                kind, path, mode, _user, _group, _age = shlex.split(line)
                assert kind == 'd'
                Path(path).mkdir(exist_ok=True)
                Path(path).chmod(int(mode, 8))

    def reboot(self):
        """/run is empty again; systemd-tmpfiles applies the rules left in /etc."""
        shutil.rmtree(self.system_root / 'run')
        (self.system_root / 'run').mkdir()
        for rule in (self.system_root / 'etc/tmpfiles.d').glob('*.conf'):
            self.apply_tmpfiles(rule)

    def offices(self):
        return [self.system_root / self.environment_value(name).lstrip('/') for name in ('IPC_OFFICE_DIR', 'DATA_OFFICE_DIR')]

    def environment_value(self, name):
        document = json.loads((self.config.config_dir / 'app_env.json').read_text())
        return next(item['value'] for item in document['variables'] if item['name'] == name)

    def arguments(self, mode, *extra):
        return lifecycle_parser(mode).parse_args(['--yes', '--journal', self.journal, *extra])

    def new_environment(self, **changes):
        document = json.loads((self.config.config_dir / 'app_env.json').read_text())
        for item in document['variables']:
            if item['name'] in changes:
                item['value'] = changes[item['name']]
        path = self.base / 'new configuration.json'
        path.write_text(json.dumps(document))
        return path
