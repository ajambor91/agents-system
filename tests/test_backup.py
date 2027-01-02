"""Backup and restore of the offices and the database, with a pretended docker command."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from unittest.mock import patch

from install.src.errors import InstallationError
from install.src.shared.stack import LABEL, Stack
from install.src.shared.stored_backup import unpack
from install.src.uninstaller import Uninstaller
from install.src.enums import InstallerMode
from tests.backup_case import BackupCase

TEST_SHARDS = 3


class FakeDocker:
    """Containers with a state; the databases are texts that `exec` reads and replaces."""

    def __init__(self) -> None:
        self.states = dict.fromkeys(("authorization_officium", "mail_ministerium", "forum_ministerium", "silva_rerum_cancellaria", "mongodb"), "running")
        self.databases = {"office": b"rights", "appdb": b"letters", "agent_mimir": b"notes"}
        self.calls: list[str] = []
        self.failures: list[str] = []

    def __call__(self, argv, *, stdin=None, stdout=None, **_):
        arguments = argv[1:]
        action = arguments[0]
        if action == "exec":
            action = next(name for name in ("mongodump", "mongorestore", "PREFIX", "mongosh") if any(name in word for word in arguments))
        self.calls.append(f"{action} {arguments[-1]}" if action not in ("ps", "inspect", "PREFIX", "mongosh") else action)
        if action in self.failures:
            self.failures.remove(action)
            return subprocess.CompletedProcess(argv, 1, b"", b"injected")
        answer = b""
        if action == "ps":
            assert f"label={LABEL}.app_name=agents_data_backend" in arguments
            answer = "".join(f"{name} {name} {state}\n" for name, state in self.states.items()).encode()
        elif action == "inspect":
            answer = b"healthy\n" if self.states[arguments[-1]] == "running" else b"exited\n"
        elif action == "mongodump":
            assert "running" not in {self.states[name] for name in ("authorization_officium", "mail_ministerium", "silva_rerum_cancellaria")}, "somebody may write during the backup"
            stdout.write(self.databases.get(arguments[-1], b""))
        elif action == "PREFIX":
            answer = "\n".join(name for name in self.databases if name.startswith("agent_")).encode()
        elif action == "mongosh":
            # A database that is not there is dropped without a word.
            self.databases.pop(next(word for word in arguments if word.startswith("DATABASE=")).partition("=")[2], None)
        elif action == "mongorestore":
            assert arguments[-1] not in self.databases, "what was added after the backup would stay"
            self.databases[arguments[-1]] = stdin.read()
        else:
            self.states[arguments[-1]] = {"pause": "paused", "unpause": "running", "start": "running", "stop": "exited"}[action]
        return subprocess.CompletedProcess(argv, 0, answer, b"")


class BackupTests(BackupCase):
    def make_stack(self) -> Stack:
        self.docker = FakeDocker()
        return Stack(self.docker)

    def change_everything(self) -> None:
        self.grant.unlink()
        later = self.grant.with_name("g-2.json")
        later.write_text("a later right")
        later.chmod(0o644)
        self.key.chmod(0o600)
        self.key.write_text("a later key")
        # Mimir has a later note, and Hugin has written the first one.
        self.docker.databases = {"office": b"later rights", "appdb": b"later letters", "agent_mimir": b"later notes", "agent_hugin": b"first note"}

    def state(self):
        files = {str(path.relative_to(self.system_root)): (path.read_bytes(), path.stat().st_mode)
                 for office in (self.ipc_office, self.data_office) for path in office.rglob("*") if path.is_file() and path.name != ".lock"}
        return files, dict(self.docker.databases), dict(self.docker.states)

    def test_restore_brings_back_exactly_what_was_saved(self) -> None:
        saved = self.state()
        backup = self.backup()["backup"]
        self.assertEqual(self.state(), saved)
        self.change_everything()
        changed = self.state()
        result = self.restore(backup)
        self.assertEqual(self.state(), saved)
        # The state from before the restoration is a backup too.
        self.restore(result["previous_state"])
        self.assertEqual(self.state(), changed)

    def test_everybody_reads_the_restored_files_from_the_start(self) -> None:
        backup = self.backup()["backup"]
        self.calls.clear()
        self.docker.calls.clear()
        self.restore(backup)
        services = [call[1] for call in self.calls if call[0] == "systemctl" and call[1] in ("stop", "start")]
        self.assertEqual(services, ["stop"] * 5 + ["start"] * 5)
        changes = [call for call in self.docker.calls if call.split()[0] in ("stop", "start", "mongorestore")]
        services = ["authorization_officium", "forum_ministerium", "mail_ministerium", "silva_rerum_cancellaria"]
        self.assertEqual(changes, [f"stop {name}" for name in sorted([*services, "mongodb"])] + ["start mongodb"]
                         + [f"mongorestore {name}" for name in ("office", "appdb", "agent_mimir")] + [f"start {name}" for name in services])

    def test_a_backup_from_before_the_first_note_leaves_no_notes(self) -> None:
        del self.docker.databases["agent_mimir"]
        backup = self.backup()["backup"]
        self.assertEqual({path.name for path in Path(backup).glob("*.archive")}, {"office.archive", "appdb.archive"})
        self.change_everything()
        self.restore(backup)
        self.assertEqual(self.docker.databases, {"office": b"rights", "appdb": b"letters"})

    def test_an_older_office_gets_what_the_services_of_today_need(self) -> None:
        needed = self.forget_services()
        backup = self.backup()["backup"]
        self.init_data_office()
        self.restore(backup)
        secrets = self.data_office / "secrets"
        self.assertEqual({name for name in needed if not (secrets / name).is_file()}, set())
        password = (secrets / "mongodb/office.password").read_text().strip()
        self.assertIn(f":{password}@", (secrets / "authorization_officium/mongo.url").read_text())

    def test_containers_still_under_their_old_names_do_not_write_during_the_backup(self) -> None:
        for old, new in (("app-office", "authorization_officium"), ("app-data", "mail_ministerium")):
            self.docker.states[old] = self.docker.states.pop(new)
        self.docker.states.update(dict.fromkeys(("authorization_officium", "mail_ministerium"), "exited"))
        self.backup()
        self.assertIn("pause app-office", self.docker.calls)
        self.assertIn("pause app-data", self.docker.calls)

    def test_a_container_that_was_stopped_stays_stopped(self) -> None:
        self.docker.states["forum_ministerium"] = "exited"
        self.restore(self.backup()["backup"])
        self.assertEqual(self.docker.states["forum_ministerium"], "exited")

    def test_the_backup_is_closed_to_others_and_complete_or_absent(self) -> None:
        directory = Path(self.backup()["backup"])
        self.assertEqual(directory.parent, self.system_root / "var/backups/agents-system")
        self.assertEqual({path.stat().st_mode & 0o777 for path in (directory.parent, directory)}, {0o700})
        self.assertEqual({path.stat().st_mode & 0o777 for path in directory.iterdir()}, {0o600})
        self.docker.failures = ["mongodump"]
        with self.assertRaisesRegex(InstallationError, "injected"):
            self.backup()
        self.assertEqual(list(directory.parent.iterdir()), [directory])
        self.assertEqual(set(self.docker.states.values()), {"running"}, "a failed backup leaves nobody paused")

    def test_the_backup_goes_where_it_was_told(self) -> None:
        elsewhere = self.base / "disk"
        elsewhere.mkdir()
        directory = Path(self.backup("--directory", str(elsewhere))["backup"])
        self.assertEqual((directory.parent, directory.stat().st_mode & 0o777), (elsewhere, 0o700))

    def test_without_the_database_there_is_no_backup(self) -> None:
        self.docker.states["mongodb"] = "exited"
        with self.assertRaisesRegex(InstallationError, "docker_up --run"):
            self.backup()
        self.assertFalse((self.system_root / "var/backups").exists())

    def test_a_restoration_that_fails_leaves_everything_as_it_was(self) -> None:
        backup = self.backup()["backup"]
        self.change_everything()
        changed = self.state()
        for failure in ("mongorestore", "mongosh", "start", "stop"):
            with self.subTest(failure):
                self.docker.failures = [failure]
                with self.assertRaisesRegex(InstallationError, "injected.*Wrócił stan sprzed"):
                    self.restore(backup)
                self.assertEqual(self.state(), changed)

    def test_an_office_that_cannot_be_replaced_stays(self) -> None:
        archive = Path(self.backup()["backup"]) / "ipc-office.tar"
        self.change_everything()
        changed = self.state()
        rename = Path.rename

        def refuse_the_new_one(path: Path, target: Path) -> Path:
            if path.name.endswith(".new"):
                raise OSError("injected")
            return rename(path, target)

        with patch.object(Path, "rename", refuse_the_new_one), self.assertRaisesRegex(OSError, "injected"):
            unpack(archive, self.ipc_office)
        self.assertEqual(self.state(), changed)
        self.assertEqual([path.name for path in self.ipc_office.parent.iterdir() if path.name.startswith(".")], [])

    def test_when_the_way_back_fails_too_the_human_learns_where_the_state_is(self) -> None:
        backup = self.backup()["backup"]
        self.change_everything()
        self.docker.failures = ["mongorestore", "mongorestore"]
        with self.assertRaises(InstallationError) as caught:
            self.restore(backup)
        previous = str(caught.exception).rpartition("--backup ")[2]
        self.assertNotEqual(previous, backup)
        self.restore(previous)
        self.assertEqual(self.docker.databases["office"], b"later rights")

    def test_a_foreign_broken_or_open_backup_changes_nothing(self) -> None:
        good = Path(self.backup()["backup"])
        before = self.state()

        def spoil(name, change):
            directory = good.with_name(name)
            shutil.copytree(good, directory)
            directory.chmod(0o700)
            change(directory)
            return directory

        def rewrite(directory, **changes):
            path = directory / "backup.json"
            path.write_text(json.dumps({**json.loads(path.read_text()), **changes}))

        def sums(directory):
            return json.loads((directory / "backup.json").read_text())["sha256"]

        link = good.with_name("link")
        link.symlink_to(good)
        cases = [
            (spoil("changed", lambda path: (path / "office.archive").write_bytes(b"other")), "uszkodzona"),
            (spoil("missing", lambda path: (path / "data-office.tar").unlink()), "uszkodzona"),
            (spoil("open", lambda path: path.chmod(0o755)), "zamknięty"),
            (spoil("newer", lambda path: rewrite(path, schema_version=2)), "nie umie"),
            (spoil("foreign", lambda path: rewrite(path, kind="x")), "nie umie"),
            (spoil("extra", lambda path: rewrite(path, sha256={**sums(path), "admin.archive": "0" * 64})), "nie umie"),
            (spoil("outside", lambda path: rewrite(path, sha256={**sums(path), "agent_../../x.archive": "0" * 64})), "nie umie"),
            (spoil("fewer", lambda path: rewrite(path, sha256={name: sum_ for name, sum_ in sums(path).items() if name != "appdb.archive"})), "nie umie"),
            (spoil("empty", lambda path: (path / "backup.json").unlink()), "nie jest kopi"),
            (link, "Nie ma takiej kopii"), (good / "nowhere", "Nie ma takiej kopii"), (Path("relative"), "Nie ma takiej kopii"),
        ]
        for directory, message in cases:
            with self.subTest(directory.name), self.assertRaisesRegex(InstallationError, message):
                self.restore(str(directory))
        self.assertEqual(self.state(), before)

    def test_only_root_and_only_an_installed_system(self) -> None:
        self.installer.effective_uid = 1000
        for operation in (self.backup, lambda: self.restore("/x")):
            with self.assertRaisesRegex(InstallationError, "root"):
                operation()
        self.installer.effective_uid = 0
        Uninstaller(installer=self.installer).execute(self.arguments(InstallerMode.UNINSTALL))
        with self.assertRaisesRegex(InstallationError, "odinstalowany"):
            self.backup()
