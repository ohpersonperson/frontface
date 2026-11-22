"""Envelope tests for metacog: round-trip, tamper refusal, ledger line,
stand-down envelope.

Isolates the ledger to a temp dir; test runs never touch the real ledger.
"""

import json
import os
import tempfile
import unittest

from metacog.backends import StubBackend
from metacog.engine import ReasoningInput, build_user_message, run
from metacog.envelope import (
    metacog_input_digest,
    to_envelope,
    verify_envelope,
)
from metacog.ledger import Ledger
from metacog.steelman import check_countermodel

STRONG_COUNTERMODEL = (
    "The strongest opposing case has three premises. Premise one: the migration "
    "cost is not the headline number — the data shows that the last three "
    "provider migrations in this industry overran by 2.4x on average, because "
    "contract penalties and dual-running fees were excluded from the business "
    "case. Premise two: the churn argument reverses under measurement. The "
    "evidence from the Q1 cohort shows churn fell only after support response "
    "times improved, not after the billing change, so the mechanism attributed "
    "to billing is actually support staffing. Premise three: the new provider's "
    "uptime record is worse, not better — three documented outages in the last "
    "twelve months versus one on the current contract. Therefore the conclusion "
    "rests on underestimated cost, misattributed churn improvement, and a "
    "weaker reliability premise, and migration now is the wrong call."
)


def _input() -> ReasoningInput:
    return ReasoningInput(
        conclusion="Migrate to the new provider now.",
        reasoning=(
            "Classification: STRONGLY INFERRED. "
            "Vulnerability: depends on the migration cost staying under $40k."
        ),
        evidence=["FACT #1", "FACT #2"],
        stated_confidence=85,
        triggers=["stakes", "contradiction-present"],
    )


def _valid_model() -> dict:
    return {
        "triggers": ["stakes", "contradiction-present"],
        "countermodel": STRONG_COUNTERMODEL,
        "assumptions": [
            {"text": "Migration cost stays under $40k", "kind": "load-bearing"},
            {"text": "Churn drops below 4% after migration", "kind": "load-bearing"},
            {"text": "The new UI is nicer", "kind": "structural"},
        ],
        "collisions": [
            {"assumption": "Migration cost stays under $40k",
             "attack": "Three comparable migrations overran by 2.4x on dual-running fees.",
             "result": "weakened"},
            {"assumption": "Churn drops below 4% after migration",
             "attack": "Q1 cohort churn fell on support improvements, not billing changes.",
             "result": "survives"},
        ],
        "confidence_before": 80,
        "confidence_after": 55,
        "demotions": [],
        "surprise": "The churn mechanism and the billing mechanism are independent.",
    }


class MetacogEnvelopeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._old_dir = os.environ.get("FRONTFACE_LEDGER_DIR")
        self._old_off = os.environ.get("FRONTFACE_NO_LEDGER")
        os.environ["FRONTFACE_LEDGER_DIR"] = self.tmp.name
        os.environ.pop("FRONTFACE_NO_LEDGER", None)

    def tearDown(self):
        if self._old_dir is None:
            os.environ.pop("FRONTFACE_LEDGER_DIR", None)
        else:
            os.environ["FRONTFACE_LEDGER_DIR"] = self._old_dir
        if self._old_off is None:
            os.environ.pop("FRONTFACE_NO_LEDGER", None)
        else:
            os.environ["FRONTFACE_NO_LEDGER"] = self._old_off
        self.tmp.cleanup()

    def test_round_trip_verifies(self):
        inp = _input()
        result = run(inp, StubBackend(_valid_model()))
        self.assertTrue(result.ok)
        env = to_envelope(inp, result, backend=StubBackend(_valid_model()),
                          record=False)
        self.assertTrue(verify_envelope(env))
        self.assertEqual(env["source"], "metacog")
        self.assertEqual(env["kind"], "collision-record")
        self.assertEqual(env["tool_version"], "1.2.1")
        self.assertEqual(env["backend"], {"name": "stub", "model": None, "stub": True})
        self.assertEqual(env["next"], [])
        self.assertIsNone(env["prior"])
        self.assertEqual(env["input_digest"], metacog_input_digest(inp))
        self.assertEqual(env["summary"], {
            "stand_down": False,
            "triggers": ["stakes", "contradiction-present"],
            "trigger_findings": 0,
            "assumptions": 3,
            "load_bearing": 2,
            "collisions": 2,
            "broken": 0,
            "confidence_before": 80,
            "confidence_after": 55,
            "confidence_delta": -25,
        })
        # The envelope never carries the reasoning text in its summary.
        self.assertNotIn("Migrate", json.dumps(env["summary"]))

    def test_tampered_envelope_refused(self):
        inp = _input()
        result = run(inp, StubBackend(_valid_model()))
        env = to_envelope(inp, result, backend=StubBackend(_valid_model()),
                          record=False)
        tampered = dict(env)
        tampered["summary"] = dict(env["summary"])
        tampered["summary"]["confidence_after"] = 99
        self.assertFalse(verify_envelope(tampered))

    def test_unknown_version_refused(self):
        inp = _input()
        result = run(inp, StubBackend(_valid_model()))
        env = to_envelope(inp, result, backend=StubBackend(_valid_model()),
                          record=False)
        tampered = dict(env)
        tampered["v"] = 2
        self.assertFalse(verify_envelope(tampered))

    def test_ledger_line_written_with_kind_event(self):
        inp = _input()
        result = run(inp, StubBackend(_valid_model()))
        env = to_envelope(inp, result, backend=StubBackend(_valid_model()),
                          record=True)
        # engine.run() already wrote one "collision" line; the envelope
        # adds exactly one "collision-record" line.
        recs = [r for r in Ledger("metacog").read()
                if r["event"] == "collision-record"]
        self.assertEqual(len(recs), 1)
        rec = recs[0]
        self.assertEqual(rec["summary"]["run_id"], env["run_id"])
        self.assertEqual(rec["summary"]["envelope_id"], env["id"])
        self.assertEqual(rec["summary"]["backend"], "stub")
        self.assertEqual(rec["input_digest"],
                         Ledger.digest(build_user_message(inp)))
        self.assertNotIn("Migrate", json.dumps(rec))

    def test_stand_down_gets_envelope(self):
        inp = _input()
        result = run(inp, StubBackend({"stand_down": True}))
        self.assertTrue(result.ok)
        self.assertTrue(result.record["stand_down"])
        env = to_envelope(inp, result, backend=StubBackend({"stand_down": True}),
                          record=False)
        self.assertTrue(verify_envelope(env))
        self.assertTrue(env["summary"]["stand_down"])
        self.assertEqual(env["summary"]["collisions"], 0)
        self.assertEqual(env["summary"]["confidence_before"], 85)
        self.assertEqual(env["summary"]["confidence_after"], 85)
        self.assertIn("Standing down", env["artifact_markdown"])

    def test_countermodel_clears_steelman_check(self):
        # CORRECTION to plan part 2 §2.3 and to the step-5 gate as
        # written: the designed 40-word steelman check runs on the
        # countermodel text (the model's output — see
        # engine.normalize: check_countermodel(model["countermodel"])),
        # never on the user message. No code path gates on the user
        # message's length, and a short Key statement cannot be padded
        # without breaking the frozen adapter rule (conclusion verbatim,
        # reasoning = classification + vulnerability only). The canned
        # countermodel used here must pass the check — and the user
        # message's word count is recorded here as 34, below 40, to
        # prove the run succeeds anyway: the check is on the model,
        # not on the input.
        report = check_countermodel(STRONG_COUNTERMODEL, _input().conclusion)
        self.assertTrue(report.ok, report.flags)
        words = build_user_message(_input()).split()
        self.assertEqual(len(words), 34)


if __name__ == "__main__":
    unittest.main()
