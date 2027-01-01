"""Group access to the installed files, using only temporary paths."""
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from install.src.installer import Installer
from install.src.rollback import InstallationRollback


class InstallationPermissionsTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.gid = os.getgid()
        self.installer = Installer(effective_uid=0, runner=Mock())

    def test_state_roots_are_group_writable_and_inherit_group(self):
        configuration = SimpleNamespace(data_dir=self.root/'data', runtime_dir=self.root/'run')
        self.installer._write_marker = Mock(side_effect=lambda root, configuration: (root/'.agents-system-install.json').write_text('{}'))
        self.installer._prepare_state_directories(configuration, Mock(), os.getuid(), self.gid)
        for path in (configuration.data_dir, configuration.runtime_dir):
            self.assertEqual(path.stat().st_mode & 0o7777, 0o2770)
            self.assertEqual(path.stat().st_gid, self.gid)

    def test_existing_state_permission_change_can_be_rolled_back(self):
        path = self.root/'data'
        path.mkdir(mode=0o750)
        configuration = SimpleNamespace(data_dir=path, runtime_dir=self.root/'run')
        journal = Mock()
        self.installer._write_marker = Mock(side_effect=lambda root, configuration: (root/'.agents-system-install.json').write_text('{}'))
        self.installer._prepare_state_directories(configuration, journal, os.getuid(), self.gid)
        mutation = journal.prepare.call_args_list[0].kwargs
        self.assertEqual(mutation['mode'], 0o750)
        with patch.object(InstallationRollback, '_validated_path', return_value=path):
            InstallationRollback()._reverse(journal, {'kind':'path_permissions', **mutation})
        self.assertEqual(path.stat().st_mode & 0o7777, 0o750)

    def test_the_group_changes_a_dev_clone_and_only_reads_what_root_runs(self):
        plain, executable = self.root/'data.json', self.root/'command.sh'
        plain.write_text('{}')
        executable.write_text('#!/bin/bash\n')
        executable.chmod(0o700)
        for mode, expected in (('dev', [0o2770, 0o660, 0o770]), ('system', [0o2750, 0o640, 0o750])):
            self.installer._set_ownership(self.root, os.getuid(), self.gid, mode)
            self.assertEqual([path.stat().st_mode & 0o7777 for path in (self.root, plain, executable)], expected)

    def test_root_owns_the_code_it_runs(self):
        with patch('install.src.installer.os.geteuid', return_value=0):
            self.assertEqual(self.installer._application_access('system', 980).owner, 0)
            self.assertEqual(self.installer._application_access('dev', 980).owner, 980)

    def test_invoker_added_to_user_system_group_once_and_journaled(self):
        configuration = SimpleNamespace(invoker=SimpleNamespace(name='caller', gid=123), user_system='selected-user')
        self.installer._run = Mock()
        journal = Mock()
        with patch('install.src.installer.os.getgrouplist', return_value=[123]):
            self.installer._add_invoker_to_access_group(configuration, journal, 456)
        self.installer._run.assert_called_once_with(['usermod','-a','-G','selected-user','caller'])
        journal.prepare.assert_called_once_with('added_membership', user='caller', group='selected-user')
        journal.applied.assert_called_once_with(journal.prepare.return_value)
        self.installer._run.reset_mock()
        with patch('install.src.installer.os.getgrouplist', return_value=[123,456]):
            self.installer._add_invoker_to_access_group(configuration, journal, 456)
        self.installer._run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
