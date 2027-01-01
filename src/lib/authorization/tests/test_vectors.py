"""The shared cases of resources/vectors.json; shared-auth runs the same file."""
from __future__ import annotations

import json
import unittest
from typing import Any

from lib.authorization import (Ban, BasicRight, ConfigurationInvalid, HardBarrier, KeyRegistry, PublicKey, Question,
                               Refused, ReplayGuard, check_delivery, decide, open_seal, sha256_hex)
from lib.authorization.tests import build_vectors

VECTORS = json.loads(build_vectors.TARGET.read_text(encoding="utf-8"))


class VectorTests(unittest.TestCase):
    def test_the_file_is_what_the_builder_writes(self) -> None:
        self.assertEqual(build_vectors.TARGET.read_text(encoding="utf-8"), build_vectors.build())

    def test_seals(self) -> None:
        keys = KeyRegistry(VECTORS["keys"])

        def judge(case: dict[str, Any]) -> str:
            open_seal(case["type"], case["sealed"], keys, case["now"])
            return "OK"

        self._run_cases("seals", judge, at_least=70)

    def test_configurations(self) -> None:
        readers = {"barrier": lambda value: "ON" if HardBarrier(value).enabled else "OFF",
                   "basic_right": lambda value: BasicRight.from_mapping(value) and "OK",
                   "ban": lambda value: Ban.from_mapping(value) and "OK",
                   "key": lambda value: PublicKey.from_mapping(value) and "OK"}

        def judge(case: dict[str, Any]) -> str:
            try:
                return readers[case["kind"]](case["value"])
            except ConfigurationInvalid:
                return "INVALID"

        self._run_cases("configurations", judge, at_least=30)

    def test_decisions(self) -> None:
        def judge(case: dict[str, Any]) -> str:
            asked = case["question"]
            decision = decide(
                Question(asked["subject"], asked["action"], asked["resource"], asked["subjectKid"], asked["bodySha256"]),
                barrier=HardBarrier(case["barrier"]), basic_rights=map(BasicRight.from_mapping, case["basicRights"]),
                bans=map(Ban.from_mapping, case["bans"]), authorizations=case["authorizations"])
            self.assertEqual((case["grantId"], case["reservationRequired"]), (decision.grant_id, decision.reservation_required))
            return decision.source

        self._run_cases("decisions", judge, at_least=35)

    def test_deliveries(self) -> None:
        guard = ReplayGuard(VECTORS["startedAt"])

        def judge(case: dict[str, Any]) -> str:
            check_delivery(case["document"], aud=case["aud"], body_sha256=sha256_hex(case["body"].encode()))
            guard.claim(case["document"], case["now"])
            return "OK"

        self._run_cases("deliveries", judge, at_least=9)

    def _run_cases(self, group: str, judge: Any, at_least: int) -> None:
        self.assertGreaterEqual(len(VECTORS[group]), at_least)
        for case in VECTORS[group]:
            with self.subTest(group=group, name=case["name"]):
                try:
                    outcome = judge(case)
                except Refused as refused:
                    outcome = refused.code
                self.assertEqual(case["expect"], outcome)


if __name__ == "__main__":
    unittest.main()
