"""Who gets through the gate of a runtime, and as whom."""
from __future__ import annotations

import json
import os
from typing import Any
from unittest.mock import patch

from lib.authorization import ConfigurationInvalid, SigningKey, seal
from lib.ipc_gate import CallAttestor
from lib.ipc_gate.requested_resource import payload_sha256
from lib.ipc_gate.tests.office_case import ME, NOW, OfficeCase
from lib.runtime import RuntimeDispatchError

MANAGER = "agents_manager_runtime"
RUN_HUGIN = {"module_name": None, "method": "run_agent", "kwargs": {"agent_name": "hugin", "message": "Czołem"}}


def console(command: str, module: str | None = "agents_manager", instance: str = "agents_system", **flags: Any) -> dict[str, Any]:
    return {"module_name": instance, "method": "execute", "kwargs": {"module_name": module, "method_name": command, "flags": flags}}


class GateCase(OfficeCase):
    def assert_refused(self, code: str, gate: Any, *request: Any) -> RuntimeDispatchError:
        with self.assertRaises(RuntimeDispatchError) as caught:
            gate.admit(self.request(*request))
        self.assertEqual(code, caught.exception.code)
        return caught.exception


class DirectCallTests(GateCase):
    def test_without_a_right_nobody_but_root_gets_through(self) -> None:
        main = self.gate("main")
        self.assertEqual("root", main.admit(self.request("root", console("run", name="hugin"))).account)
        for account in ("mimir", "operator", "user-system"):
            error = self.assert_refused("NO_RIGHT", main, account, console("run", name="hugin"))
            self.assertEqual("ipc/main/agents_manager/run/hugin", error.details["resource"])

    def test_everybody_may_ask_for_help_and_use_the_shell(self) -> None:
        main = self.gate("main")
        main.admit(self.request("mimir", {"module_name": "health-check", "method": "is_healthy"}))
        main.admit(self.request("mimir", {"module_name": "agents_system", "method": "help", "kwargs": {"module_name": "agents_manager", "method_name": "run"}}))
        shell = {"module_name": None, "method": "execute", "kwargs": {"module_name": "agents_shell", "method_name": "shell_exec", "flags": {"command": "id"}}}
        self.assertEqual("mimir", self.gate("agents_shell").admit(self.request("mimir", shell)).account)

    def test_a_grant_opens_exactly_what_it_names_until_it_ends(self) -> None:
        main = self.gate("main")
        grant = self.office.grant("mimir", "ipc/main/agents_manager/run/hugin", 1)["grant"]
        main.admit(self.request("mimir", console("run", name="hugin")))
        self.assert_refused("NO_RIGHT", main, "mimir", console("run", name="hugin2"))
        self.assert_refused("NO_RIGHT", main, "mimir", console("delete", name="hugin"))
        self.assert_refused("NO_RIGHT", main, "mimir", console("run"))
        self.assert_refused("NO_RIGHT", main, "hugin", console("run", name="hugin"))
        self.now = NOW + 24 * 3600
        error = self.assert_refused("NO_RIGHT", main, "mimir", console("run", name="hugin"))
        self.assertEqual({grant["grantId"]: "EXPIRED"}, error.details["ignored_authorizations"])

    def test_revoking_and_banning_work_at_once(self) -> None:
        main, resource = self.gate("main"), "ipc/main/agents_manager/run/hugin"
        first = self.office.grant("mimir", resource, 7)["grant"]
        ban = self.office.ban("*", "ipc/main/agents_manager", "remont")["ban"]
        self.assertIn("remont", str(self.assert_refused("BANNED", main, "mimir", console("run", name="hugin"))))
        self.assertEqual([ban["banId"]], [item["banId"] for item in self.office.grant("mimir", resource, 7)["still_banned"]])
        lifting = self.office.grant("mimir", resource, 7, lifts=[ban["banId"]])["grant"]
        main.admit(self.request("mimir", console("run", name="hugin")))
        self.office.ban("mimir", resource, "drugi, nowszy zakaz")
        self.assert_refused("BANNED", main, "mimir", console("run", name="hugin"))
        for ban_view in self.office.list()["bans"]:
            self.office.unban(ban_view["banId"])
        for grant in (first, lifting):
            main.admit(self.request("mimir", console("run", name="hugin")))
        for grant in self.office.list()["grants"]:
            self.office.revoke(grant["grantId"])
        self.assert_refused("NO_RIGHT", main, "mimir", console("run", name="hugin"))

    def test_the_hard_barrier_stops_root_too(self) -> None:
        rules = json.loads((self.directory / "rules.json").read_text())
        rules["hard_barrier"] = {"enabled": True, "rules": [
            {"resource": "ipc/main/agents_manager/delete/mimir", "actions": ["*"], "who": "everyone", "reason": "Mimir zostaje"}]}
        (self.directory / "rules.json").write_text(json.dumps(rules))
        main = self.gate("main")
        self.assert_refused("HARD_BARRIER", main, "root", console("delete", name="mimir"))
        main.admit(self.request("root", console("delete", name="hugin")))

    def test_no_spelling_of_a_command_slips_past_a_ban(self) -> None:
        self.office.ban("*", "ipc/main/agents_manager/apply_shell", "zakaz")
        self.office.ban("*", "ipc/main/agents_system/logging", "zakaz")
        main = self.gate("main")
        for payload in (console("apply_shell", name="mimir"), console("apply-shell", name="mimir"),
                        console("apply_shell", module=None, instance="agents_manager", name="mimir"),
                        console("logging", module="system"), console("logging", module=None), console("logging", module="")):
            self.assert_refused("BANNED", main, "root", payload)

    def test_an_ambiguous_request_is_refused_even_to_root(self) -> None:
        main = self.gate("main")
        for payload in (
            console("run", module="agents_data", instance="agents_manager", name="mimir"), console("run", name="mimir/../hugin"),
            console("run", name="Mimir"), console("run", name=""), console("run", name=["mimir"]), console("run/mimir"),
            {"module_name": "agents_system", "method": "execute", "kwargs": {"method_name": None}},
            {"module_name": "agents_system", "method": "execute", "kwargs": {"method_name": "run", "flags": "name"}},
            {"module_name": None, "method": "execute", "kwargs": {"method_name": "run"}},
        ):
            with self.subTest(payload=payload):
                self.assert_refused("NO_RIGHT", main, "root", payload)


class ForwardedCallTests(GateCase):
    def setUp(self) -> None:
        super().setUp()
        self.manager = self.gate(MANAGER)

    def attested(self, account: str, payload: dict[str, Any] = RUN_HUGIN) -> dict[str, Any]:
        """Metadata the main runtime sends on for a caller it admitted."""
        self.office.grant(account, "ipc/main/agents_manager/run/hugin", 1)
        caller = self.gate("main").admit(self.request(account, console("run", name="hugin")))
        return caller.metadata_for(MANAGER, payload)

    def test_the_manager_judges_the_person_and_not_the_shared_runtime(self) -> None:
        self.assert_refused("NO_RIGHT", self.manager, "user-system", RUN_HUGIN)
        error = self.assert_refused("NO_RIGHT", self.manager, "user-system", RUN_HUGIN, self.attested("mimir"))
        self.assertEqual(("mimir", "main"), (error.details["subject"], error.details["via"]))
        self.office.grant("mimir", f"ipc/{MANAGER}/run_agent/hugin", 1)
        caller = self.manager.admit(self.request("user-system", RUN_HUGIN, self.attested("mimir")))
        self.assertEqual(("mimir", 1007, "main"), (caller.account, caller.uid, caller.via))
        self.assertEqual("root", self.manager.admit(self.request("user-system", RUN_HUGIN, self.attested("root"))).account)

    def test_an_attestation_serves_one_request_once(self) -> None:
        metadata = self.attested("root")
        self.manager.admit(self.request("user-system", RUN_HUGIN, metadata))
        self.assert_refused("REPLAYED", self.manager, "user-system", RUN_HUGIN, metadata)
        other = {**RUN_HUGIN, "kwargs": {**RUN_HUGIN["kwargs"], "message": "Inna treść"}}
        self.assert_refused("BODY_MISMATCH", self.manager, "user-system", other, self.attested("root"))
        self.assert_refused("WRONG_AUDIENCE", self.gate("agents_data_backend"), "user-system", RUN_HUGIN, self.attested("root"))
        late = self.attested("root")
        self.now += 60
        self.assert_refused("EXPIRED", self.manager, "user-system", RUN_HUGIN, late)

    def test_a_stolen_attestation_is_worth_nothing_in_other_hands(self) -> None:
        self.assert_refused("WRONG_SUBJECT", self.manager, "mimir", RUN_HUGIN, self.attested("root"))
        self.assert_refused("WRONG_SUBJECT", self.gate("main"), "user-system", console("run", name="hugin"), self.attested("root"))

    def test_a_forged_attestation_refuses_even_root(self) -> None:
        document = {"subject": "root", "uid": 0, "aud": MANAGER, "action": "call", "resource": f"ipc/{MANAGER}/run_agent/hugin",
                    "bodySha256": "0" * 64, "operationId": "op", "iat": NOW, "exp": NOW + 60}
        forged = {"attestation": seal("attestation", document, SigningKey.generate())}
        self.assert_refused("UNKNOWN_KEY", self.manager, "user-system", RUN_HUGIN, forged)
        for nonsense in ("x", [], {}, {"kid": "x"}, 1):
            self.assert_refused("MALFORMED_SEAL", self.manager, "root", RUN_HUGIN, {"attestation": nonsense})
        self.manager.admit(self.request("root", RUN_HUGIN, ["not", "an", "object"]))

    def test_an_attestation_must_name_the_command_it_carries(self) -> None:
        document = {"subject": "root", "uid": 0, "aud": MANAGER, "action": "call", "resource": f"ipc/{MANAGER}/login_status/hugin",
                    "bodySha256": payload_sha256(RUN_HUGIN), "operationId": "op", "iat": NOW, "exp": NOW + 60}
        metadata = {"attestation": seal("attestation", document, self.files.signing_key("main"))}
        self.assert_refused("BODY_MISMATCH", self.manager, "user-system", RUN_HUGIN, metadata)

    def test_after_a_theft_old_attestations_and_grants_die(self) -> None:
        old = self.attested("root")
        self.office.grant("mimir", f"ipc/{MANAGER}/run_agent/hugin", 7)
        self.office.rotate_keys(ME)
        self.assert_refused("KEY_REVOKED", self.manager, "user-system", RUN_HUGIN, old)
        self.manager.admit(self.request("user-system", RUN_HUGIN, self.attested("mimir")))
        self.office.rotate_keys(ME, stolen=True)
        error = self.assert_refused("NO_RIGHT", self.manager, "user-system", RUN_HUGIN, self.attested("mimir"))
        self.assertEqual({"KEY_REVOKED"}, set(error.details["ignored_authorizations"].values()))


class OfficeFilesTests(GateCase):
    def test_a_gate_does_not_start_without_an_office_it_can_trust(self) -> None:
        rules = self.directory / "rules.json"
        good = rules.read_text()
        for name, change in {
            "not JSON": lambda: rules.write_text("{"), "unknown field": lambda: rules.write_text(good.replace('"kind"', '"kinds"')),
            "another version": lambda: rules.write_text(good.replace('"schema_version": 1', '"schema_version": 2')),
            "barrier without rules": lambda: rules.write_text(good.replace('"enabled": false', '"enabled": true')),
            "writable by the group": lambda: rules.chmod(0o664), "directory writable by all": lambda: self.directory.chmod(0o777),
            "a link": lambda: (rules.rename(self.directory / "real.json"), rules.symlink_to("real.json")), "missing": rules.unlink,
        }.items():
            with self.subTest(name):
                change()
                with self.assertRaises((ConfigurationInvalid, OSError)):
                    self.gate("main")
            self.directory.chmod(0o755)
            rules.unlink(missing_ok=True)
            rules.write_text(good)
            rules.chmod(0o644)
        self.gate("main")

    def test_files_of_another_account_are_not_believed(self) -> None:
        main = self.gate("main")
        with patch("lib.office.office_files.os.geteuid", return_value=os.geteuid() + 1):
            self.assert_refused("OFFICE_UNAVAILABLE", main, "root", console("run", name="mimir"))
            with self.assertRaisesRegex(ConfigurationInvalid, "must belong to root"):
                self.gate("main")

    def test_an_unreadable_office_refuses_everybody(self) -> None:
        main = self.gate("main")
        (self.directory / "bans.json").write_text("[]")
        self.assert_refused("OFFICE_UNAVAILABLE", main, "root", console("run", name="mimir"))

    def test_a_grant_written_by_anybody_else_gives_nothing(self) -> None:
        document = self.office.grant("mimir", "ipc/main/agents_manager/run/hugin", 1)["grant"]
        self.office.revoke(document["grantId"])
        path = self.directory / "grants/mimir/g-x.json"
        path.write_text(json.dumps(seal("authorization", document, SigningKey.generate())))
        path.chmod(0o644)
        error = self.assert_refused("NO_RIGHT", self.gate("main"), "mimir", console("run", name="hugin"))
        self.assertEqual({"g-x": "UNKNOWN_KEY"}, error.details["ignored_authorizations"])

    def test_a_signing_key_open_to_others_is_not_used(self) -> None:
        (self.directory / "keys/main.key").chmod(0o440)
        with self.assertRaises(ConfigurationInvalid):
            CallAttestor("main", self.files).attest(self.gate("main").admit(self.request("root", console("run", name="hugin"))), MANAGER, RUN_HUGIN)
