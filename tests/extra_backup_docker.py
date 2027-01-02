"""Backup and restore with the real database in throwaway containers. Set TEST_DOCKER=1; needs the image mongo:8.0."""
from __future__ import annotations

import json
import os
import secrets
import subprocess
import unittest

from install.src.errors import InstallationError
from install.src.shared.stack import LABEL, Stack
from tests.backup_case import BackupCase
from tests.installer_case import ROOT

TEST_SHARDS = 3
SETUP = ROOT / "src/agents_data_backend/docker/docker_files/mongo-db"
LOGIN = 'const password = require("fs").readFileSync("/run/office/root.password", "utf8").trim(); db.getSiblingDB("admin").auth("root", password);'
# Writes the same number to the database and, right after it, to a file of the office.
WRITER = """
const { readFileSync, writeFileSync } = require("fs");
const password = readFileSync("/run/office/root.password", "utf8").trim();
const office = connect(`mongodb://root:${password}@database:27017/office?authSource=admin`);
for (let n = 1; ; n += 1) { office.counter.replaceOne({ _id: 1 }, { n }, { upsert: true }); writeFileSync("/registry/counter", String(n)); }
"""


@unittest.skipUnless(os.environ.get("TEST_DOCKER"), "needs TEST_DOCKER=1 and Docker")
class RealDatabaseTests(BackupCase):
    def make_stack(self) -> Stack:
        # Its own name and label: the containers of an installed system are not touched.
        self.name = f"agents-system-test-{secrets.token_hex(4)}"
        self.addCleanup(subprocess.run, ["docker", "network", "rm", self.name], capture_output=True, check=False)
        self.docker("network", "create", self.name)
        passwords = f"{self.data_office}/secrets/mongodb:/run/office:ro"
        self.run_container("mongodb", "--network-alias", "database", "--volume", passwords, "--volume", f"{SETUP}:/setup:ro",
                           "--health-cmd", "mongosh --quiet --eval 1", "--health-interval", "1s", "--health-retries", "60",
                           command=["bash", "/setup/start.sh"])
        self.failing = []
        stack = Stack(self.docker_runner, owner=self.name)
        stack.wait_healthy({"mongodb"})
        (self.data_office / "registry").chmod(0o777)
        self.run_container("authorization_officium", "--volume", passwords, "--volume", f"{self.data_office}/registry:/registry",
                           command=["mongosh", "--quiet", "--nodb", "--eval", WRITER])
        return stack

    def run_container(self, service: str, *options: str, command: list[str]) -> None:
        name = f"{self.name}-{service}"
        self.addCleanup(subprocess.run, ["docker", "rm", "--force", "--volumes", name], capture_output=True, check=False)
        self.docker("run", "--detach", "--name", name, "--network", self.name, "--label", f"{LABEL}.app_name={self.name}",
                    "--label", f"{LABEL}.service_name={service}", *options, "mongo:8.0", *command)

    @staticmethod
    def docker(*arguments: str) -> str:
        return subprocess.run(["docker", *arguments], check=True, capture_output=True, text=True).stdout.strip()

    def docker_runner(self, argv, **options):
        for word in self.failing:
            if any(word in part for part in argv):
                self.failing.remove(word)
                return subprocess.CompletedProcess(argv, 1, b"", b"injected")
        return subprocess.run(argv, **options)

    def database(self, script: str):
        answer = self.docker("exec", f"{self.name}-mongodb", "mongosh", "--quiet", "--eval", f"{LOGIN} JSON.stringify({script})")
        return json.loads(answer.splitlines()[-1])

    def as_silva_rerum(self, script: str):
        """notes("mimir") is the collection that the service would use."""
        login = ('const password = require("fs").readFileSync("/run/office/silva_rerum.password", "utf8").trim(); db.getSiblingDB("admin").auth("silva_rerum", password);'
                 'const book = (account, name) => db.getSiblingDB(`agent_${account}`)[name]; const notes = (account) => book(account, "notes"); const attempt = (deed) => { try { deed(); return true; } catch (error) { return error.codeName; } };')
        answer = self.docker("exec", f"{self.name}-mongodb", "mongosh", "--quiet", "--eval", f"{login} JSON.stringify({script})")
        return json.loads(answer.splitlines()[-1])

    def letters(self):
        return self.database('db.getSiblingDB("appdb").letters.find().sort({_id: 1}).toArray().map(one => one._id)')

    def test_rights_and_letters_come_back_together(self) -> None:
        letters = 'db.getSiblingDB("appdb").letters'
        self.database(f'{letters}.insertMany([{{_id: "a"}}, {{_id: "b"}}])')
        self.database(f'{letters}.createIndex({{to: 1}})')
        # The users as the services have them, set up by the real users.js.
        self.assertEqual(self.as_silva_rerum('notes("mimir").insertOne({_id: 1, text: "x"}).acknowledged'), True)
        backup = self.backup()["backup"]
        self.assertEqual(self.stack.running(), {"mongodb", "authorization_officium"}, "nobody stays paused")

        # After the backup: one letter is gone, one is new, so are a whole collection and the password.
        self.database(f'[{letters}.deleteOne({{_id: "a"}}), {letters}.insertOne({{_id: "c"}}), db.getSiblingDB("appdb").later.insertOne({{}})]')
        for account, number in (("mimir", 2), ("hugin", 1)):
            self.as_silva_rerum(f'notes("{account}").insertOne({{_id: {number}}}).acknowledged')
        self.docker("stop", "--time", "1", f"{self.name}-authorization_officium")
        password = self.data_office / "secrets/mongodb/root.password"
        old_password = password.read_text()
        password.chmod(0o644)
        password.write_text("another\n")
        self.docker("restart", f"{self.name}-mongodb")
        self.stack.wait_healthy({"mongodb"})
        self.assertEqual(self.letters(), ["b", "c"])

        self.failing = ["mongorestore"]
        with self.assertRaisesRegex(InstallationError, "injected.*Wrócił stan sprzed"):
            self.restore(backup)
        self.assertEqual((self.letters(), password.read_text()), (["b", "c"], "another\n"))

        self.restore(backup)
        self.assertEqual((self.letters(), password.read_text()), (["a", "b"], old_password))
        self.assertEqual(self.database('db.getSiblingDB("appdb").getCollectionNames()'), ["letters"])
        self.assertEqual(self.stack.databases(), ["office", "appdb", "agent_mimir"])
        self.assertEqual(self.as_silva_rerum('notes("mimir").find().toArray()'), [{"_id": 1, "text": "x"}])
        self.assertEqual(self.database(f'{letters}.getIndexes().length'), 2)
        # The files and the database were saved in the same moment, although somebody was writing to both.
        in_database = self.database('db.getSiblingDB("office").counter.findOne().n')
        in_file = int((self.data_office / "registry/counter").read_text())
        self.assertGreater(in_file, 0)
        self.assertIn(in_database - in_file, (0, 1))

    def test_a_backup_from_before_a_service_starts_with_a_password_for_it(self) -> None:
        self.database('db.getSiblingDB("appdb").letters.insertOne({_id: "a"})')
        self.forget_services()
        backup = self.backup()["backup"]
        self.init_data_office()
        self.restore(backup)
        self.assertEqual(self.letters(), ["a"])
        self.assertEqual(self.as_silva_rerum('notes("mimir").insertOne({_id: 1}).acknowledged'), True)

    def test_the_database_itself_keeps_notes_from_being_changed(self) -> None:
        mine = 'notes("mimir")'
        domains = mine.replace("notes(", "book(").replace(")", ', "domains")')
        allowed = {"domain": f'{domains}.insertOne({{_id: 1, text: "x"}})', "domains": f"{domains}.findOne()", "index": f"{mine}.createIndex({{messageId: 1}}, {{unique: true}})", "insert": f'{mine}.insertOne({{_id: 1, text: "x"}})', "read": f"{mine}.findOne()",
                   "count": f"{mine}.aggregate([{{$group: {{_id: null, notes: {{$sum: 1}}}}}}]).toArray()"}
        refused = {
            "change": f'{mine}.updateOne({{_id: 1}}, {{$set: {{text: "y"}}}})', "replace": f'{mine}.replaceOne({{_id: 1}}, {{text: "y"}})', "remove": f"{mine}.deleteOne({{_id: 1}})",
            "change domain": f'{domains}.updateOne({{_id: 1}}, {{$set: {{text: "y"}}}})', "remove domain": f"{domains}.deleteOne({{_id: 1}})",
            "another book": f'{domains.replace("domains", "inne")}.insertOne({{_id: 1}})',
            "upsert": f'{mine}.updateOne({{_id: 2}}, {{$set: {{text: "y"}}}}, {{upsert: true}})', "drop": f"{mine}.drop()", "drop all": 'db.getSiblingDB("agent_mimir").runCommand({dropDatabase: 1}).ok || fail()',
            "out": f'{mine}.aggregate([{{$match: {{}}}}, {{$out: "notes"}}]).toArray()', "rename": f'{mine}.renameCollection("old")', "no index": f'{mine}.dropIndex("messageId_1")',
            "merge": f'{mine}.aggregate([{{$set: {{text: "y"}}}}, {{$merge: {{into: "notes", whenMatched: "replace"}}}}]).toArray()',
            "letters": 'db.getSiblingDB("appdb").letters.findOne()', "rights": 'db.getSiblingDB("office").grants.findOne()', "names": "db.getSiblingDB('admin').system.users.findOne()",
        }
        answers = self.as_silva_rerum("({" + ", ".join(f'"{name}": attempt(() => {deed})' for name, deed in {**allowed, **refused}.items()) + "})")
        self.assertEqual({name: answers[name] for name in allowed}, dict.fromkeys(allowed, True))
        self.assertEqual({name: answers[name] for name in refused}, dict.fromkeys(refused, "Unauthorized"))
        self.assertEqual(self.as_silva_rerum(f"{mine}.find().toArray()"), [{"_id": 1, "text": "x"}])


if __name__ == "__main__":
    unittest.main()
