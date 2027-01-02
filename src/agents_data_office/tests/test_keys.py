from __future__ import annotations

import json
import stat
import unittest
from pathlib import Path

from agents_data_office.app.services import AnnouncementsService, AppService, HumanClient, KeysService, RightsService, RoomsService
from agents_data_office.tests.data_office_case import ME, DataOfficeCase
from lib.authorization import ConfigurationInvalid
from lib.office import OfficeError
from lib.service_client import ServiceClient
from manifests import ManifestValidator

MANIFEST = Path(__file__).resolve().parents[1] / "resources" / "agents_data_office.module.json"


class KeysTests(DataOfficeCase):
    def states(self, owner: str) -> list[str]:
        return [key.state for key in self.files.keys() if key.owner == owner]

    def test_founding_again_changes_nothing(self) -> None:
        before = {path: path.read_bytes() for path in self.directory.rglob("*") if path.is_file()}
        self.assertEqual(self.keys.init(), {"created": [], "missing_rights": [], "added_rights": []})
        self.assertEqual({path: path.read_bytes() for path in self.directory.rglob("*") if path.is_file()}, before)

    def test_an_older_office_learns_of_new_rights_and_takes_them_only_when_told(self) -> None:
        path = self.directory / "public/rules.json"
        rules = json.loads(path.read_text())
        rules["hard_barrier"] = {"enabled": True, "rules": [{"resource": "data/x", "actions": ["*"], "who": "everyone", "reason": "moje"}]}
        own = {"subject": "mimir", "actions": ["read"], "scope": "exact", "resource": "data/room/rada"}
        rules["basic_rights"] = [right for right in rules["basic_rights"] if right["resource"] not in ("data/catalog", "data/market", "data/talk", "data/announcement", "data/memory/agent/{subject}")] + [own]
        path.write_text(json.dumps(rules))
        (self.directory / "registry/rooms.json").unlink()
        before, commands = path.read_bytes(), self.commands()

        message = commands.exec("init", {"run": True})["message"]
        self.assertIn("dołożone: rooms", message)
        self.assertIn("root  append,change data/catalog i wszystko pod nim", message)
        self.assertIn("każde konto  read,append data/market i wszystko pod nim", message)
        self.assertIn("init --run --add-rights", message)
        self.assertEqual(path.read_bytes(), before)

        self.assertIn("Dopisane prawa podstawowe:", commands.exec("init", {"run": True, "add_rights": True})["message"])
        after = json.loads(path.read_text())
        self.assertEqual(after["hard_barrier"], rules["hard_barrier"])
        self.assertEqual(after["basic_rights"][:len(rules["basic_rights"])], rules["basic_rights"])
        self.assertEqual(len(after["basic_rights"]), len(rules["basic_rights"]) + 7)
        self.assertEqual(commands.exec("init", {"run": True})["message"], "Urząd usług już jest, niczego nie zmieniam.")

    def test_private_keys_are_private_and_the_rest_is_readable(self) -> None:
        self.keys.register("mimir")
        modes = {str(path.relative_to(self.directory)): stat.S_IMODE(path.stat().st_mode) for path in self.directory.rglob("*")}
        for name in ("private/office.key", "human/root.key", "agents/mimir.key"):
            self.assertEqual(modes[name], 0o400, name)
        for name in ("public/rules.json", "public/keys.json", "registry/bans.json"):
            self.assertEqual(modes[name], 0o644, name)
        self.assertEqual(modes["registry/grants"], 0o755)
        self.assertNotIn(self.files.signing_key("mimir", "agents").to_text(), (self.directory / "public/keys.json").read_text())

    def test_one_account_one_key(self) -> None:
        self.keys.register("mimir")
        with self.assertRaises(OfficeError):
            self.keys.register("mimir")
        for name in ("root", "", "*", "../x", "Mimir", "x" * 40):
            with self.assertRaises(OfficeError):
                self.keys.register(name)
        self.assertEqual(self.states("mimir"), ["active"])

    def test_an_ordinary_change_keeps_the_old_key_for_the_rights_a_theft_does_not(self) -> None:
        self.keys.register("mimir")
        old = self.files.signing_key("mimir", "agents").to_text()
        self.keys.rotate_keys("mimir", stolen=False)
        self.assertEqual(self.states("mimir"), ["retiring", "active"])
        self.assertNotEqual(self.files.signing_key("mimir", "agents").to_text(), old)
        self.keys.rotate_keys("mimir", stolen=True)
        self.assertEqual(self.states("mimir"), ["revoked", "revoked", "active"])
        self.keys.rotate_keys(None, stolen=False)
        self.assertEqual(self.states("data"), ["retiring", "active"])
        self.assertEqual(self.states("root"), ["active"])
        with self.assertRaises(OfficeError):
            self.keys.rotate_keys("hugin", stolen=False)

    def test_a_withdrawn_account_may_come_back_with_another_key(self) -> None:
        self.keys.register("mimir")
        self.keys.unregister("mimir")
        self.assertEqual(self.states("mimir"), ["revoked"])
        self.assertFalse((self.directory / "agents/mimir.key").exists())
        for name in ("mimir", "root", "data"):
            with self.assertRaises(OfficeError):
                self.keys.unregister(name)
        self.keys.register("mimir")
        self.assertEqual(self.states("mimir"), ["revoked", "active"])

    def test_without_sudo_nothing_changes(self) -> None:
        plain = KeysService(self.files, ME, effective_uid=lambda: 1000, root_account=ME)
        human = HumanClient(self.files, ServiceClient({}), effective_uid=lambda: 1000)
        commands = AppService(plain, RightsService(self.files, human), RoomsService(self.files, human), AnnouncementsService(human))
        given = {"account": "mimir", "id": "w-1", "reason": "x", "actions": "read", "action": "read", "resource": "data/room", "days": "1",
                 "place": "market/rynek", "purpose": "x", "hours": "24", "title": "x", "text": "x"}
        for name in AppService.COMMANDS:
            answer = commands.exec(name, given)
            if name in ("list", "check", "rooms"):
                self.assertTrue(answer["status"], answer)
            else:
                self.assertFalse(answer["status"], name)
                self.assertIn("sudo", answer["message"])
        self.assertEqual(self.states("mimir"), [])

    def test_the_journal_never_holds_a_key(self) -> None:
        self.keys.register("mimir")
        journal = (self.directory / "journal.jsonl").read_text()
        self.assertEqual([json.loads(line)["event"] for line in journal.splitlines()], ["init", "register"])
        self.assertNotIn(self.files.signing_key("mimir", "agents").to_text(), journal)

    def test_files_others_could_write_are_not_trusted(self) -> None:
        (self.directory / "public/keys.json").chmod(0o664)
        with self.assertRaises(ConfigurationInvalid):
            self.keys.register("mimir")
        self.assertFalse(self.commands().exec("list", {"show": True})["status"])

    def test_check_reads_the_rules_and_bans(self) -> None:
        self.keys.register("mimir")
        commands = self.commands()
        check = lambda account, action, resource: commands.exec("check", {"account": account, "action": action, "resource": resource})["message"]
        self.assertIn("praw podstawowych", check("mimir", "read", "data/mail/box/mimir"))
        self.assertIn("NO_RIGHT", check("mimir", "read", "data/mail/box/hugin"))
        self.assertIn("praw podstawowych", check("mimir", "append", "data/memory/agent/mimir"))
        for action, resource in (("read", "data/memory/agent/hugin"), ("change", "data/memory/agent/mimir"), ("read", "data/memory/agent")):
            self.assertIn("NO_RIGHT", check("mimir", action, resource))
        self.assertIn("nie ma klucza", check("hugin", "read", "data/mail/box/hugin"))
        self.assertIn("Wzór", check("mimir", "read", "ipc/main"))

    def test_every_command_of_the_manifest_exists_and_the_other_way_round(self) -> None:
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        self.assertTrue(ManifestValidator.validate(manifest))
        self.assertEqual({command.get("method", command["name"]) for command in manifest["commands"]}, set(AppService.COMMANDS))

    def test_passwords_are_made_once_and_match(self) -> None:
        secrets = self.directory / "secrets"
        read = lambda name: (secrets / name).read_text(encoding="ascii").strip()
        self.assertEqual(secrets.stat().st_mode & 0o777, 0o700)
        self.assertEqual({path.stat().st_mode & 0o777 for path in secrets.rglob("*") if path.is_file()}, {0o444})
        for user, url in (("office", "authorization_officium/mongo.url"), ("data", "mail_ministerium/mongo.url"), ("silva_rerum", "silva_rerum_cancellaria/mongo.url")):
            self.assertIn(f"://{user}:{read(f'mongodb/{user}.password')}@mongodb:27017/", read(url))
        self.assertEqual(read("redis-streams/client/redis.url"), f"redis://:{read('redis-streams/server/redis.conf').split()[1]}@redis-streams:6380")
        self.assertEqual(read("metrica_regni_cancellaria/redis.url"), f"redis://:{read('redis-index/server/redis.conf').split()[1]}@redis-index:6381")
        # The one between two services is the same at both ends; no other file is like another.
        self.assertEqual(read("silva_rerum_cancellaria/metrica.password"), read("metrica_regni_cancellaria/feed.password"))
        before = {path: path.read_bytes() for path in secrets.rglob("*") if path.is_file()}
        self.assertEqual(len(set(before.values())), len(before) - 1)
        self.assertEqual(self.keys.init()["created"], [])
        self.assertEqual(before, {path: path.read_bytes() for path in before})
        # Half of a pair is worth nothing: both ends get a new password, the others keep theirs.
        (secrets / "mail_ministerium/mongo.url").unlink()
        self.assertEqual(self.keys.init()["created"], ["passwords"])
        self.assertIn(read("mongodb/data.password"), read("mail_ministerium/mongo.url"))
        self.assertEqual({path.relative_to(secrets).as_posix() for path in before if path.read_bytes() != before[path]}, {"mongodb/data.password", "mail_ministerium/mongo.url"})

    def test_no_service_no_decision(self) -> None:
        commands = self.commands(ServiceClient({"authorization_officium": "http://127.0.0.1:1"}))
        answer = commands.exec("revoke", {"id": "g-1"})
        self.assertEqual((answer["status"], answer["code"]), (False, "SERVICE_UNAVAILABLE"))
        self.assertTrue(commands.exec("list", {"show": True})["status"])


if __name__ == "__main__":
    unittest.main()
