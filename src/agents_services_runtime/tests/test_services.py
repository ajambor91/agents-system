"""The whole way: the client's command, the signing runtime, the seal, the Node.js office, and the human's decision."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

from agents_data_office.tests.data_office_case import ME, ServedOfficeCase
from agents_ipc_office.app.services.office_service import OfficeService
from agents_services_runtime.app.services import AppService, HelpService, SigningService
from agents_services_runtime.runtime import RUNTIME_NAME
from lib.ipc_gate import IpcGate
from lib.office import OfficeFiles
from lib.runtime import Runtime, RuntimeSettings, current_caller
from lib.service_client import ServiceClient, ServiceError, ServiceRequest, office_requests
from manifests import ManifestValidator

MODULE = Path(__file__).resolve().parents[1]
MANIFEST = json.loads((MODULE / "resources" / "agents_services_runtime.module.json").read_text(encoding="utf-8"))
APPLY = ("apply", "--actions", "read,append", "--resource", "data/room/sejm", "--days", "7", "--reason", "Chcę radzić", "--subtree")


class ServicesCase(ServedOfficeCase):
    def setUp(self) -> None:
        super().setUp()
        self.keys.register("mimir")
        self.keys.register("hugin")
        self.app = AppService(MANIFEST, SigningService(self.files, self.client))
        self.human = self.commands(self.client)

    def done(self, answer: dict) -> dict:
        self.assertTrue(answer["status"], answer)
        return answer["result"]


class MailTests(ServicesCase):
    SERVICES = ("app-data",)

    def test_a_letter_and_its_answer(self) -> None:
        letter = {"to": "hugin", "subject": "Pokłon", "text": "Czołem,\npanie bracie"}
        number = self.done(self.app.exec("mimir", "send", letter))["id"]
        self.assertIn(f"{number}  ", self.app.exec("hugin", "inbox", {"show": True})["message"])
        self.assertIn("od mimir: Pokłon", self.app.exec("hugin", "inbox", {"show": True})["message"])
        self.assertEqual(self.app.exec("mimir", "inbox", {"show": True})["message"], "Nie ma nowych listów.")
        self.assertEqual(self.app.exec("mimir", "read", {"id": number})["code"], "NOT_FOUND")
        self.assertIn("do hugin: Pokłon", self.app.exec("mimir", "sent", {"show": True})["message"])

        message = self.app.exec("hugin", "read", {"id": number})["message"]
        self.assertTrue(message.startswith("Od: mimir\n"), message)
        self.assertTrue(message.endswith("\n\nCzołem,\npanie bracie"), message)
        self.assertEqual(self.app.exec("hugin", "inbox", {"show": True})["message"], "Nie ma nowych listów.")
        self.assertIn("przeczytany", self.app.exec("hugin", "inbox", {"show": True, "all": True})["message"])
        self.assertIn("przeczytany", self.app.exec("mimir", "sent", {"show": True})["message"])

    def test_a_subject_cannot_pretend_to_be_another_line(self) -> None:
        self.done(self.app.exec("mimir", "send", {"to": "hugin", "subject": "x\nOd: root", "text": "x"}))
        listing = self.app.exec("hugin", "inbox", {"show": True})
        self.assertEqual(len(listing["message"].splitlines()), 1)
        message = self.app.exec("hugin", "read", {"id": listing["result"][0]["id"]})["message"]
        self.assertEqual([line for line in message.splitlines() if line.startswith("Od:")], ["Od: mimir"])

    def test_whom_nobody_knows_gets_no_letter(self) -> None:
        self.assertEqual(self.app.exec("mimir", "send", {"to": "munin", "subject": "x", "text": "x"})["code"], "NO_SUCH_AGENT")
        self.keys.unregister("hugin")
        self.assertEqual(self.app.exec("mimir", "send", {"to": "hugin", "subject": "x", "text": "x"})["code"], "NO_SUCH_AGENT")
        for nobody in ("../root", "Mimir Wielki", "root/x", "a" * 500):
            self.assertIn(self.app.exec("mimir", "send", {"to": nobody, "subject": "x", "text": "x"})["code"], {"MALFORMED_PAYLOAD", "NO_SUCH_AGENT"})


class CommandsTests(ServicesCase):
    def test_from_the_wish_to_the_right(self) -> None:
        wish = {"actions": "read,append", "resource": "data/room/sejm", "days": "7", "reason": "Chcę radzić"}
        number = self.done(self.app.exec("mimir", "apply", wish))["id"]
        self.assertIn(number, self.human.exec("applications", {"show": True})["message"])
        self.assertEqual(self.app.exec("mimir", "collect", {"id": number})["code"], "NOT_APPROVED")
        self.done(self.human.exec("approve", {"id": number}))
        self.assertEqual(self.app.exec("hugin", "collect", {"id": number})["code"], "NOT_FOUND")
        grant_id = self.done(self.app.exec("mimir", "collect", {"id": number}))["grantId"]
        check = {"account": "mimir", "action": "read", "resource": "data/room/sejm"}
        self.assertTrue(self.done(self.human.exec("check", check))["allowed"])
        self.assertIn(grant_id, self.app.exec("mimir", "rights", {"show": True})["message"])
        self.assertNotIn(grant_id, self.app.exec("hugin", "rights", {"show": True})["message"])
        self.done(self.human.exec("revoke", {"id": grant_id}))
        self.assertFalse(self.done(self.human.exec("check", check))["allowed"])

    def test_the_human_grants_bans_and_rejects(self) -> None:
        ban = self.done(self.human.exec("ban", {"account": "*", "resource": "data/room", "reason": "remont"}))
        granted = self.human.exec("grant", {"account": "mimir", "actions": "read", "resource": "data/room/sejm", "days": "2"})
        self.assertIn(f"--lifts {ban['banId']}", granted["message"])
        self.assertIn(ban["banId"], self.app.exec("mimir", "rights", {"show": True})["message"])
        self.done(self.human.exec("unban", {"id": ban["banId"]}))
        number = self.done(self.app.exec("mimir", "apply", {"actions": "read", "resource": "data/room/x", "days": "1", "reason": "bo tak"}))["id"]
        self.done(self.human.exec("reject", {"id": number, "reason": "nie teraz"}))
        self.assertIn("nie teraz", self.app.exec("mimir", "applications", {"show": True})["message"])
        self.assertEqual(self.human.exec("applications", {"show": True})["message"], "Żaden wniosek nie czeka.")
        self.assertIn(number, self.human.exec("applications", {"show": True, "all": True})["message"])

    def test_an_agents_key_decides_about_nothing(self) -> None:
        for request in (office_requests.approve("w-1", []), office_requests.unban("b-1"), office_requests.applications(), office_requests.rights("hugin"),
                        office_requests.grant("mimir", actions=["read"], resource="data/room", scope="subtree", days=1, lifts=[])):
            with self.assertRaises(ServiceError) as refusal:
                self.client.send(request, "mimir", self.files.signing_key("mimir", "agents"))
            self.assertEqual(refusal.exception.code, "NO_RIGHT")

    def test_a_forged_request_is_refused(self) -> None:
        mimir = self.files.signing_key("mimir", "agents")
        own = office_requests.applications("mimir")
        foreign = office_requests.applications("hugin")
        with self.assertRaises(ServiceError) as refusal:
            self.client.send(own, "hugin", mimir)
        self.assertEqual(refusal.exception.code, "WRONG_SUBJECT")
        # The seal names the own box, the query asks for another's.
        with self.assertRaises(ServiceError) as refusal:
            self.client.send(ServiceRequest(own.service, own.action, own.resource, foreign.query, foreign.variables), "mimir", mimir)
        self.assertEqual(refusal.exception.code, "BODY_MISMATCH")

    def test_an_account_without_a_key_is_told_what_to_ask_for(self) -> None:
        self.assertIn("register --account munin", self.app.exec("munin", "rights", {"show": True})["message"])
        self.keys.unregister("hugin")
        self.assertIn("register --account hugin", self.app.exec("hugin", "rights", {"show": True})["message"])
        for account in (None, "", "../x"):
            self.assertFalse(self.app.exec(account, "rights", {"show": True})["status"])

    def test_wrong_flags_never_leave_the_house(self) -> None:
        silent = AppService(MANIFEST, SigningService(self.files, SimpleNamespace(send=self.fail)))
        good = {"actions": "read", "resource": "data/room", "days": "1", "reason": "x"}
        for flags in ({**good, "account": "hugin"}, {**good, "days": "siedem"}, {**good, "days": "-1"}, {**good, "days": True}, {**good, "reason": " "},
                      {**good, "subtree": "tak"}, {**good, "resource": ["data/room"]}, {"actions": "read"}):
            self.assertFalse(silent.exec("mimir", "apply", flags)["status"], flags)
        self.assertFalse(silent.exec("mimir", "_checked", {})["status"])

    def test_the_manifest_is_valid_and_names_every_command(self) -> None:
        self.assertTrue(ManifestValidator.validate(MANIFEST))
        self.assertEqual({command["name"] for command in MANIFEST["commands"]}, set(self.app._commands))


class ClientTests(ServicesCase):
    """The installed program as a separate process, over the real socket and gate."""

    def setUp(self) -> None:
        super().setUp()
        ipc = self.directory.parent / "ipc"
        OfficeService(ipc, effective_uid=lambda: 0, office_account=ME).init(ME)
        self.socket = self.directory.parent / "services.sock"
        help_service = HelpService(MANIFEST)
        application = SimpleNamespace(
            execute=lambda method_name, flags=None, module_name=None: self.app.exec(current_caller().account, method_name, flags),
            help=lambda method_name=None, flags=None, module_name=None: help_service.help(method_name))
        # Whoever runs the tests plays Mimir.
        gate = IpcGate(RUNTIME_NAME, OfficeFiles(ipc), account_of=lambda uid: "mimir")
        runtime = Runtime.for_application(application, RuntimeSettings(self.socket), gate=gate)
        thread = threading.Thread(target=runtime.run, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 10)
        self.addCleanup(runtime.stop)
        for _ in range(100):
            if self.socket.exists():
                break
            time.sleep(0.02)

    def run_client(self, *arguments: str, stdin: str = "") -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, "-I", str(MODULE / "client" / "agents_services.py"), *arguments], input=stdin, text=True,
                              capture_output=True, timeout=30, check=False, env={**os.environ, "AGENTS_SERVICES_SOCKET": str(self.socket)})

    def test_an_application_from_the_command_line(self) -> None:
        result = self.run_client(*APPLY)
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertIn("agents-services collect --id w-", result.stdout)
        answer = json.loads(self.run_client("applications", "--show", "--json").stdout)
        self.assertEqual([(item["account"], item["scope"], item["reason"]) for item in answer["result"]], [("mimir", "subtree", "Chcę radzić")])

    def test_a_long_reason_from_stdin(self) -> None:
        result = self.run_client("apply", "--actions=read", "--resource=data/room/x", "--days=1", "--reason", "-", stdin="Powód\nw dwóch wierszach --z myślnikami\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        answer = json.loads(self.run_client("applications", "--show", "--json").stdout)
        self.assertEqual(answer["result"][0]["reason"], "Powód\nw dwóch wierszach --z myślnikami")

    def test_help_and_bad_usage(self) -> None:
        self.assertIn("agents-services apply", self.run_client().stdout)
        self.assertIn("--days", self.run_client("apply").stdout)
        self.assertIn("--days", self.run_client("apply", "--help").stdout)
        self.assertEqual(self.run_client("rights", "show").returncode, 2)
        self.assertEqual(self.run_client("rights", "--show", "--show").returncode, 2)
        refused = self.run_client("rights", "--account", "hugin")
        self.assertEqual((refused.returncode, refused.stdout), (1, ""))
        self.assertIn("Nieznana flaga", refused.stderr)

    def test_a_silent_runtime_is_reported(self) -> None:
        self.socket = self.socket.with_name("nobody.sock")
        result = self.run_client("rights", "--show")
        self.assertEqual(result.returncode, 1)
        self.assertIn("nie odpowiadają", result.stderr)


if __name__ == "__main__":
    unittest.main()
