"""Required flags of asystem commands must be given by the user."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from agents_system_cli.app.exceptions import ApiError
from agents_system_cli.app.services.flag_parser import FlagParser
from lib.modules_catalog import Command, ExclusiveGroup, Flag


def flag(name: str, **options) -> Flag:
    return Flag(**{"name": name, "short": None, "long": f"--{name}", "aliases": [], "description": "",
                   "usage": f"--{name}", "takes_value": False, "type": "boolean", "required": False,
                   "default": False, **options})


class RequiredFlagTests(unittest.TestCase):
    def setUp(self) -> None:
        self.command = Command(name="docker_up", method=None, description="", usage="",
                               implementation_status="implemented",
                               flags=[flag("run", required=True), flag("recreate")])

    def parse(self, *argv: str) -> dict:
        return {item.name: item.value for item in FlagParser.parse(self.command, list(argv))}

    def test_a_default_does_not_stand_in_for_a_required_flag(self) -> None:
        with self.assertRaisesRegex(ApiError, "docker_up wymaga --run"):
            self.parse("--recreate")

    def test_other_flags_still_get_their_defaults(self) -> None:
        self.assertEqual(self.parse("--run"), {"run": True, "recreate": False})


class ExclusiveGroupTests(unittest.TestCase):
    def parse(self, minimum: int, maximum: int, *argv: str) -> dict:
        command = Command(name="modules", method=None, description="", usage="", implementation_status="implemented",
                          flags=[flag("installed"), flag("running"), flag("other")],
                          exclusive_groups=[ExclusiveGroup(["installed", "running"], minimum, maximum)])
        return {item.name: item.value for item in FlagParser.parse(command, list(argv))}

    def test_one_flag_of_the_group_has_to_be_given(self) -> None:
        self.assertEqual(self.parse(1, 1, "--running"), {"installed": False, "running": True, "other": False})
        for argv in ((), ("--other",), ("--installed", "--running")):
            with self.subTest(argv), self.assertRaisesRegex(ApiError, "dokładnie jedną z flag: --installed, --running"):
                self.parse(1, 1, *argv)

    def test_a_group_may_be_optional(self) -> None:
        self.parse(0, 1)
        with self.assertRaisesRegex(ApiError, "od 0 do 1"):
            self.parse(0, 1, "--installed", "--running")


if __name__ == "__main__":
    unittest.main()
