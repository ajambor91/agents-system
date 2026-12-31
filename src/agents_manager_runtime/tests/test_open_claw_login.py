"""The OpenClaw side of a login: the exact command and the reading of `models status`."""
from __future__ import annotations

import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

SRC = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SRC))

from agents_manager_runtime.app.open_claw import OpenClawFacade

FACADE = "agents_manager_runtime.app.open_claw.facade"


def status(auth: dict | None = None, **document) -> dict:
    return {"resolvedDefault": "openai/gpt", "auth": {"missingProvidersInUse": [], **(auth or {})}, **document}


class OpenClawLoginTests(unittest.TestCase):
    def setUp(self) -> None:
        self.facade = OpenClawFacade()

    def read(self, document: object, before: str = "") -> dict:
        output = before + (document if isinstance(document, str) else json.dumps(document))
        with patch.object(self.facade, "_run_as_user", return_value=SimpleNamespace(stdout=output)) as run:
            answer = self.facade.auth_status("mimir")
        self.assertEqual(run.call_args.args[0], ["openclaw", "models", "status", "--agent", "mimir", "--json"])
        return answer

    def test_the_login_is_saved_for_this_agent_under_its_own_profile(self) -> None:
        with patch(f"{FACADE}.DeviceLogin") as login:
            self.facade.start_login("mimir", "openai", "openai:mimir")
        command, profile = login.call_args.args[:2]
        self.assertEqual(command[:4], ["runuser", "-u", self.facade.gateway_user(), "--"])
        # Without --profile-id OpenClaw imports the login of Codex instead of asking for a new one.
        self.assertEqual(command[command.index("openclaw"):], [
            "openclaw", "models", "auth", "login", "--provider", "openai", "--agent", "mimir",
            "--device-code", "--profile-id", "openai:mimir"])
        self.assertEqual(profile, "openai:mimir")

    def test_only_logins_of_the_provider_of_the_model_are_listed(self) -> None:
        answer = self.read(status({
            "oauth": {"profiles": [
                {"provider": "openai", "profileId": "openai:mimir", "type": "oauth", "status": "ok", "expiresAt": 1_900_000_000_000},
                {"provider": "google", "profileId": "google:x", "type": "oauth", "status": "ok"}]},
            "unusableProfiles": [{"profileId": "openai:mimir", "until": 1_800_000_000_000}],
        }), before="Doctor warnings [1]\n")
        self.assertEqual((answer["model"], answer["ready"]), ("openai/gpt", True))
        [profile] = answer["profiles"]
        self.assertEqual((profile["id"], profile["status"]), ("openai:mimir", "ok"))
        self.assertTrue(profile["expires_at"].startswith("2030-03-17T"))
        self.assertTrue(profile["paused_until"].startswith("2027-01-15T"))

    def test_a_missing_login_or_model_is_not_ready(self) -> None:
        self.assertIs(self.read(status({"missingProvidersInUse": ["openai"]}))["ready"], False)
        self.assertEqual(self.read({"auth": {}}), {"model": "", "ready": False, "profiles": []})

    def test_an_answer_without_login_data_is_an_error_not_a_missing_login(self) -> None:
        for document in ("", "no json here", [], {"model": "x"}, {"auth": None}):
            with self.subTest(document=document), self.assertRaises(ValueError):
                self.read(document)


if __name__ == "__main__":
    unittest.main()
