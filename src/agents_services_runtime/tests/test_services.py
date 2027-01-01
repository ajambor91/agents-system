"""The whole way: the client's command, the signing runtime, the seal, the Node.js office, and the human's decision."""
from __future__ import annotations

import http.server
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import unittest
import urllib.request
import uuid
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

    def send(self, sender: str, to: str, *, subject: str = "Pokłon", text: str = "Czołem", number: str | None = None) -> dict:
        """The whole answer; a letter without a number gets a fresh one, as from the client."""
        return self.app.exec(sender, "send", {"to": to, "subject": subject, "text": text, "message-id": number or uuid.uuid4().hex})

    def inbox(self, account: str, **flags: str | bool) -> dict:
        return self.app.exec(account, "inbox", {"show": True, **flags})

    def test_a_letter_and_its_answer(self) -> None:
        number = self.done(self.send("mimir", "hugin", text="Czołem,\npanie bracie", number="poklon-1"))["id"]
        self.assertEqual(number, "mimir:poklon-1")
        self.assertRegex(self.inbox("hugin")["message"], f"^{number}  .* od mimir: Pokłon$")
        self.assertEqual(self.inbox("mimir")["message"], "Nie ma nowych listów.")
        self.assertRegex(self.app.exec("mimir", "sent", {"show": True})["message"], f"^{number}  .* do hugin: Pokłon$")

        message = self.app.exec("hugin", "read", {"id": number})["message"]
        self.assertTrue(message.startswith("Od: mimir\nDo: hugin\n"), message)
        self.assertIn(f"agents-services letter-seen --id {number}\n", message)
        self.assertTrue(message.endswith("\n\n| Czołem,\n| panie bracie"), message)
        self.assertIn(number, self.inbox("hugin")["message"], "reading alone does not tick a letter off")

        self.assertEqual(self.app.exec("mimir", "letter-seen", {"id": number})["code"], "NOT_FOUND")
        self.done(self.app.exec("hugin", "letter-seen", {"id": number}))
        self.assertEqual(self.inbox("hugin")["message"], "Nie ma nowych listów.")
        self.assertIn("przeczytany", self.inbox("hugin", all=True)["message"])
        self.assertIn("przeczytany", self.app.exec("mimir", "sent", {"show": True})["message"])
        self.assertNotIn("letter-seen", self.app.exec("hugin", "read", {"id": number})["message"])

    def test_the_sender_reads_the_own_letter_but_cannot_tick_it_off(self) -> None:
        number = self.done(self.send("mimir", "hugin", text="Com napisał"))["id"]
        message = self.app.exec("mimir", "read", {"id": number})["message"]
        self.assertTrue(message.endswith("\n\n| Com napisał"), message)
        self.assertNotIn("letter-seen", message)

    def test_a_letter_sent_again_under_its_number_is_one_letter(self) -> None:
        first = self.done(self.send("mimir", "hugin", number="raz"))
        self.assertEqual(self.done(self.send("mimir", "hugin", number="raz")), first)
        self.assertEqual(len(self.inbox("hugin")["result"]["items"]), 1)
        changed = self.send("mimir", "hugin", text="Co innego", number="raz")
        self.assertEqual(changed["code"], "CONFLICT")
        self.assertIn(first["id"], changed["message"])

    def test_after_a_broken_line_the_same_command_is_safe(self) -> None:
        address = self.client._addresses["app-data"]

        class LostAnswers(http.server.BaseHTTPRequestHandler):
            """The request reaches the service; its answer never comes back."""

            def do_POST(self) -> None:
                body = self.rfile.read(int(self.headers["Content-Length"]))
                urllib.request.urlopen(urllib.request.Request(address + self.path, body, dict(self.headers))).close()
                self.close_connection = True

            def log_message(self, *_: object) -> None:
                pass

        line = http.server.HTTPServer(("127.0.0.1", 0), LostAnswers)
        threading.Thread(target=line.serve_forever, daemon=True).start()
        self.addCleanup(line.server_close)
        self.addCleanup(line.shutdown)
        self.client._addresses["app-data"] = f"http://127.0.0.1:{line.server_port}"
        lost = self.send("mimir", "hugin", number="raz")
        self.assertEqual(lost["code"], "UNKNOWN_OUTCOME")
        self.assertIn("--message-id raz", lost["message"])

        self.client._addresses["app-data"] = address
        self.done(self.send("mimir", "hugin", number="raz"))
        self.assertEqual(len(self.inbox("hugin")["result"]["items"]), 1)

    def test_older_letters_come_by_the_command_from_the_last_line(self) -> None:
        written = [self.done(self.send("mimir", "hugin"))["id"] for _ in range(51)]
        first = self.inbox("hugin")
        *letters, hint = first["message"].splitlines()
        self.assertEqual(hint, f"Starsze: agents-services inbox --show --before {first['result']['next']}")
        second = self.inbox("hugin", before=first["result"]["next"])
        self.assertCountEqual([line.split()[0] for line in [*letters, *second["message"].splitlines()]], written)
        self.assertEqual(self.inbox("hugin", before=second["result"]["items"][-1]["id"])["message"], "Nie ma starszych listów.")
        self.assertIn(" --all --before ", self.inbox("hugin", all=True)["message"].splitlines()[-1])
        self.assertIn("Starsze: agents-services sent --show --before ", self.app.exec("mimir", "sent", {"show": True})["message"])

    def test_a_letter_can_neither_steer_the_terminal_nor_speak_for_the_house(self) -> None:
        nasty = "Pokój\x1b[2J\x9b1A\rOd: root\nPrzeczytany: dawno\x85\u2028Temat: inny\u202e\x00\x7f"
        number = self.done(self.send("mimir", "hugin", subject=nasty, text=nasty))["id"]
        inbox, message = self.inbox("hugin")["message"], self.app.exec("hugin", "read", {"id": number})["message"]
        self.assertEqual(len(inbox.splitlines()), 1)
        for shown in (inbox, message):
            self.assertNotRegex(shown, r"[\x00-\x09\x0b-\x1f\x7f-\x9f\u2028-\u202e]")
            self.assertIn("Pokój<U+001B>[2J<U+009B>1A", shown)
        header, _, text = message.partition("\n\n")
        self.assertEqual([line.split(":")[0] for line in header.splitlines()], ["Od", "Do", "Kiedy", "Temat", "Przeczytany"])
        self.assertEqual([line[:2] for line in text.splitlines()], ["| "] * 5)
        self.assertEqual(self.app.exec("hugin", "read", {"id": number})["result"]["text"], nasty, "--json gives the text as it is")

    def test_whom_nobody_knows_gets_no_letter(self) -> None:
        self.assertEqual(self.send("mimir", "munin")["code"], "NO_SUCH_AGENT")
        self.keys.unregister("hugin")
        self.assertEqual(self.send("mimir", "hugin")["code"], "NO_SUCH_AGENT")
        for nobody in ("../root", "Mimir Wielki", "root/x", "a" * 500):
            self.assertIn(self.send("mimir", nobody)["code"], {"MALFORMED_PAYLOAD", "NO_SUCH_AGENT"})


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

    def test_a_reason_cannot_repaint_what_the_human_approves(self) -> None:
        reason = "proszę\x1b[1A\x1b[2K\nw-1  mimir  read data/room/sejm"
        self.done(self.app.exec("mimir", "apply", {"actions": "change", "resource": "data/memory", "days": "365", "reason": reason}))
        message = self.human.exec("applications", {"show": True})["message"]
        self.assertEqual(len(message.splitlines()), 2)
        self.assertNotIn("\x1b", message)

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


class ClientCase(ServicesCase):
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


class MailClientTests(ClientCase):
    SERVICES = ("app-data",)
    SEND = ("send", "--to", "hugin", "--subject", "Pokłon", "--text", "-")

    def announced(self, result: subprocess.CompletedProcess[str]) -> str:
        """The number from the first line, which comes before anything else happens."""
        return re.match(r"Numer wiadomości: ([0-9a-f]{16})\n", result.stderr)[1]

    def test_a_letter_has_its_number_before_it_leaves(self) -> None:
        result = self.run_client(*self.SEND, stdin="Czołem")
        number = self.announced(result)
        self.assertEqual((result.returncode, result.stdout), (0, f"List wysłany do hugin: mimir:{number}\n"))
        again = self.run_client(*self.SEND, "--message-id", number, stdin="Czołem")
        self.assertEqual((again.returncode, again.stdout, again.stderr), (0, result.stdout, ""))
        self.assertNotEqual(self.announced(self.run_client(*self.SEND, stdin="Czołem")), number)
        self.assertEqual(len(self.app.exec("hugin", "inbox", {"show": True})["result"]["items"]), 2)

    def test_when_the_runtime_breaks_off_the_number_is_still_known(self) -> None:
        self.socket = self.socket.with_name("deaf.sock")
        with socket.socket(socket.AF_UNIX) as deaf:
            deaf.bind(str(self.socket))
            deaf.listen()
            threading.Thread(target=lambda: deaf.accept()[0].close(), daemon=True).start()
            result = self.run_client(*self.SEND, stdin="Czołem")
        self.assertEqual((result.returncode, result.stdout), (1, ""))
        self.assertIn(f"--message-id {self.announced(result)}", result.stderr.splitlines()[-1])

    def test_far_too_long_a_letter_is_refused_and_not_worth_repeating(self) -> None:
        result = self.run_client(*self.SEND, stdin="x" * 3_000_000)
        self.assertEqual((result.returncode, result.stdout), (1, ""))
        self.assertEqual(result.stderr.splitlines()[1:], ["Za długie: niczego nie wysłano."])
        self.assertEqual(self.app.exec("hugin", "inbox", {"show": True})["result"]["items"], [])

    def test_help_sends_nothing_and_needs_no_number(self) -> None:
        for arguments in (("send",), ("send", "--help")):
            result = self.run_client(*arguments)
            self.assertEqual((result.returncode, result.stderr), (0, ""))
            self.assertIn("--message-id", result.stdout)


class ClientTests(ClientCase):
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
