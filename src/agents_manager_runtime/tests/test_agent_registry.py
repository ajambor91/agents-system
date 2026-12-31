"""The registry of installed agents and the validation of config.json."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SRC = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SRC))

from agents_manager_runtime.app.agent import AgentOpenclaw
from agents_manager_runtime.app.exceptions import AgentDataNotExists
from agents_manager_runtime.app.services import AppDataService

CONFIG = {"schema_version": 1, "kind": "agent-config", "name": "tester", "user": "tester", "model": "openai/gpt"}


class RegistryTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "agents_list.json"
        self.data = AppDataService(type("Settings", (), {"INSTALLED_AGENTS_LIST_PATH": str(self.path)})())

    def test_an_agent_is_added_found_and_removed(self) -> None:
        self.assertFalse(self.data.is_agent_exists("mimir"))
        self.data.add_agent_data("mimir", Path("/data/mimir"))
        self.data.add_agent_data("sindri", Path("/data/sindri"))
        self.assertEqual(self.data.get_agents_path("mimir"), "/data/mimir")
        self.data.remove_agent_data("mimir")
        self.assertEqual(json.loads(self.path.read_text()), {"sindri": "/data/sindri"})

    def test_an_installed_agent_is_never_overwritten(self) -> None:
        self.data.add_agent_data("mimir", Path("/data/mimir"))
        with self.assertRaises(FileExistsError):
            self.data.add_agent_data("mimir", Path("/elsewhere"))
        self.assertEqual(self.data.get_agents_path("mimir"), "/data/mimir")

    def test_a_missing_agent_is_named(self) -> None:
        for call in (self.data.get_agents_path, self.data.remove_agent_data):
            with self.assertRaisesRegex(AgentDataNotExists, "nobody"):
                call("nobody")
        self.assertTrue(self.data.clean_agent_data("nobody"))

    def test_a_damaged_registry_is_an_error_and_is_left_as_it_is(self) -> None:
        # Read as "no agents", the next installation would erase the others.
        for content in ("{broken", "", "[]", "null"):
            with self.subTest(content=content):
                self.path.write_text(content)
                for call in (lambda: self.data.is_agent_exists("mimir"), lambda: self.data.clean_agent_data("mimir"),
                             lambda: self.data.add_agent_data("mimir", Path("/x"))):
                    with self.assertRaises(Exception) as raised:
                        call()
                    self.assertNotIsInstance(raised.exception, AgentDataNotExists)
                self.assertEqual(self.path.read_text(), content)

    def test_a_failed_write_keeps_the_previous_registry(self) -> None:
        self.data.add_agent_data("mimir", Path("/data/mimir"))
        before = self.path.read_text()
        with patch("lib.json_loader.json_loader.os.replace", side_effect=OSError("disk full")), self.assertRaises(OSError):
            self.data.add_agent_data("sindri", Path("/data/sindri"))
        self.assertEqual(self.path.read_text(), before)


class AgentConfigTests(unittest.TestCase):
    def create(self, **changes):
        return AgentOpenclaw.create("/agents/tester", {**CONFIG, **changes})

    def test_a_name_that_could_leave_its_directory_or_become_an_option_is_refused(self) -> None:
        for name in ("../etc", "a/b", "-rf", ".", "Root", "a b", "a" * 33, "ąę", "a\n", "a.b", 7, ["a"]):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.create(name=name)

    def test_ordinary_names_are_accepted(self) -> None:
        for name in ("mimir", "_x", "agent-2", "a" * 32):
            self.assertEqual(self.create(name=name).get_agent_name(), name)

    def test_every_required_field_is_required(self) -> None:
        for field in CONFIG:
            for empty in (None, ""):
                with self.subTest(field, empty=empty), self.assertRaisesRegex(ValueError, field):
                    self.create(**{field: empty})

    def test_other_documents_and_versions_are_refused(self) -> None:
        for changes in ({"schema_version": 2}, {"schema_version": "1"}, {"kind": "module-manifest"}):
            with self.subTest(changes), self.assertRaises(ValueError):
                self.create(**changes)
        for document in ([], "text", None):
            with self.subTest(document=document), self.assertRaises(ValueError):
                AgentOpenclaw.create("/agents/tester", document)

    def test_a_home_must_be_a_plain_absolute_path(self) -> None:
        for home in ("relative", "/home/../etc", 5):
            with self.subTest(home=home), self.assertRaises(ValueError):
                self.create(home=home)
        self.assertEqual(str(self.create(home="/srv/tester").get_agent_home()), "/srv/tester")


if __name__ == "__main__":
    unittest.main()
