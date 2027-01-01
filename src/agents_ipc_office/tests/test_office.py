"""Commands of the IPC office."""
from __future__ import annotations

import json
import os
import stat
from pathlib import Path

from agents_ipc_office.app.services.app_service import AppService
from agents_ipc_office.app.services.office_service import OfficeService
from lib.ipc_gate.tests.office_case import ME, OfficeCase

RUN = "ipc/main/agents_manager/run"
MANIFEST = Path(__file__).resolve().parents[1] / "resources" / "agents_ipc_office.module.json"


class OfficeCommandTests(OfficeCase):
    def setUp(self) -> None:
        super().setUp()
        self.commands = AppService(self.office, ME)

    def test_every_command_of_the_manifest_exists_and_the_other_way_round(self) -> None:
        commands = json.loads(MANIFEST.read_text(encoding="utf-8"))["commands"]
        self.assertEqual(set(AppService.COMMANDS), {command.get("method") or command["name"] for command in commands})

    def test_only_root_changes_the_office_and_anybody_may_look(self) -> None:
        commands = AppService(OfficeService(self.directory, effective_uid=lambda: 1007), ME)
        flags = {"account": "mimir", "resource": RUN, "days": 1, "reason": "x", "id": "g-1"}
        for command in ("init", "grant", "revoke", "ban", "unban", "rotate_keys"):
            answer = commands.exec(command, flags)
            self.assertFalse(answer["status"], command)
            self.assertIn("sudo", answer["message"])
        self.assertEqual([], self.office.list()["grants"] + self.office.list()["bans"])
        self.assertTrue(commands.exec("list")["status"])
        self.assertIn("Nie wolno (NO_RIGHT)", commands.exec("check", flags)["message"])

    def test_grant_list_check_and_revoke(self) -> None:
        answer = self.commands.exec("grant", {"account": "mimir", "resource": RUN, "days": 7, "subtree": True})
        number = answer["result"]["grant"]["grantId"]
        self.assertRegex(number, r"^g-[0-9a-f]{32}$")
        self.assertIn(f"{number}  mimir  {RUN} i wszystko pod nim", answer["message"])
        self.assertIn(number, self.commands.exec("list")["message"])
        self.assertIn(number, self.commands.exec("check", {"account": "mimir", "resource": f"{RUN}/hugin"})["message"])
        self.assertTrue(self.commands.exec("revoke", {"id": number})["status"])
        self.assertFalse(self.commands.exec("revoke", {"id": number})["status"])
        self.assertIn("Nie wolno", self.commands.exec("check", {"account": "mimir", "resource": f"{RUN}/hugin"})["message"])

    def test_a_grant_covers_one_resource_unless_told_otherwise(self) -> None:
        self.commands.exec("grant", {"account": "mimir", "resource": RUN, "days": 1})
        self.assertFalse(self.office.check("mimir", f"{RUN}/hugin")["allowed"])

    def test_the_human_sees_the_ban_a_grant_meets(self) -> None:
        ban = self.commands.exec("ban", {"account": "*", "resource": f"{RUN}/hugin", "reason": "Hugin śpi"})["result"]["ban"]["banId"]
        self.assertRegex(ban, r"^b-[0-9a-f]{32}$", "a right lifts a ban by its number, so it must never come twice")
        flags = {"account": "mimir", "resource": RUN, "days": 1, "subtree": True}
        self.assertIn(f"--lifts {ban}", self.commands.exec("grant", flags)["message"])
        self.assertNotIn("Uwaga", self.commands.exec("grant", {**flags, "lifts": ban})["message"])
        answer = self.commands.exec("grant", {**flags, "lifts": f"{ban},b-nieznany"})
        self.assertEqual((False, True), (answer["status"], "b-nieznany" in answer["message"]))
        self.assertTrue(self.commands.exec("unban", {"id": ban})["status"])

    def test_wrong_words_change_nothing(self) -> None:
        good = {"account": "mimir", "resource": RUN, "days": 1}
        for wrong in ({"account": "Mimir"}, {"account": "*"}, {"account": "../mimir"}, {"account": None}, {"resource": "data/room/sejm"},
                      {"resource": "ipc/../x"}, {"resource": ""}, {"days": 0}, {"days": 366}, {"days": "x"}, {"days": None}):
            self.assertFalse(self.commands.exec("grant", {**good, **wrong})["status"], wrong)
        self.assertFalse(self.commands.exec("ban", {"account": "mimir", "resource": RUN, "reason": " "})["status"])
        self.assertFalse(self.commands.exec("exec", {})["status"])
        self.assertEqual([], self.office.list()["grants"] + self.office.list()["bans"])

    def test_init_again_keeps_every_file(self) -> None:
        self.commands.exec("grant", {"account": "mimir", "resource": RUN, "days": 1})
        (self.directory / "rules.json").write_text((self.directory / "rules.json").read_text().replace("ipc/agents_shell", "ipc/agents_shell/shell_exec"))
        before = {path: path.read_bytes() for path in self.directory.rglob("*") if path.is_file()}
        self.assertIn("niczego nie zmieniam", self.commands.exec("init")["message"])
        self.assertEqual(before, {path: path.read_bytes() for path in self.directory.rglob("*") if path.is_file()})

    def test_private_keys_and_the_journal_are_closed_and_the_rest_is_readable(self) -> None:
        self.commands.exec("grant", {"account": "mimir", "resource": RUN, "days": 1})
        modes = {str(path.relative_to(self.directory)): stat.S_IMODE(path.stat().st_mode) for path in self.directory.rglob("*")}
        self.assertEqual((0o400, 0o400, 0o600), (modes["keys/office.key"], modes["keys/main.key"], modes["journal.jsonl"]))
        for name, mode in modes.items():
            self.assertEqual(0, mode & 0o022, name)
        self.assertEqual({0o755}, {modes["grants"], modes["grants/mimir"], modes["keys"]})
        journal = (self.directory / "journal.jsonl").read_text()
        self.assertEqual(["init", "grant"], [json.loads(line)["event"] for line in journal.splitlines()])
        self.assertNotIn((self.directory / "keys/office.key").read_text().strip(), journal)

    def test_a_missing_office_is_explained(self) -> None:
        commands = AppService(OfficeService(self.directory / "nowhere", effective_uid=os.geteuid), ME)
        self.assertIn("sudo asystem office init --run", commands.exec("list")["message"])
