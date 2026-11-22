"""Envelope tests for pressit: round-trip, halt envelope, ledger line.

Isolates the ledger to a temp dir; test runs never touch the real ledger.
"""

import json
import os
import tempfile
import unittest

from pressit import backends, engine
from pressit.envelope import (
    halt_envelope,
    pressit_input_digest,
    to_envelope,
    verify_envelope,
)
from pressit.ledger import Ledger
from pressit.overlay import EvasionHalt
from pressit.protocol import EvidenceItem, FieldInput

# Valid canned artifact: 2 takes, 1 collision, 3 keys (plan §1.9 shape).
MODEL_JSON = {
    "meta": {"field": "Test field", "status": "INITIAL"},
    "field": {"objective": "o", "scope": "s"},
    "priorState": {"reference": None, "evaluations": []},
    "evidence": {"facts": [], "claims": [], "unknowns": []},
    "takes": [
        {"id": "A", "title": "TA", "argument": "arg A"},
        {"id": "B", "title": "TB", "argument": "arg B"},
    ],
    "collisions": [
        {"pair": "A/B", "contradiction": "c", "premiseFailure": "p",
         "discriminator": "d"},
    ],
    "keys": [
        {"statement": f"k{i}", "classification": "PLAUSIBLE", "evidence": "e",
         "confidence": "MODERATE", "vulnerability": "v", "falsifier": "f"}
        for i in range(3)
    ],
    "surprise": "s",
    "synthesis": {"establishedGround": "g", "survivingModel": "m",
                  "remainingUncertainties": "u", "primaryNextTarget": "n"},
}

CLEAN_FIELD = "Restarting the router always fixes the connection."
CUE_FIELD = "mistakes were made in the scoping phase"


class PressitEnvelopeTest(unittest.TestCase):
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

    def _run_stub(self):
        field = FieldInput(
            field=CLEAN_FIELD, mode="standard", overlay=False,
            evidence=[EvidenceItem("The contract promised September 1.", "FACT")],
        )
        backend = backends.StubBackend(MODEL_JSON)
        result = engine.run(field, backend)
        self.assertTrue(result.ok)
        return field, backend, result

    def test_round_trip_verifies(self):
        field, backend, result = self._run_stub()
        env = to_envelope(field, result, backend=backend, record=False)
        self.assertTrue(verify_envelope(env))
        self.assertEqual(env["source"], "pressit")
        self.assertEqual(env["kind"], "state-artifact")
        self.assertEqual(env["tool_version"], "1.2.1")
        self.assertEqual(
            env["summary"],
            {"ok": True, "takes": 2, "collisions": 1, "keys": 3,
             "session": 1, "mode": "standard", "overlay": False,
             "evidence_count": 1},
        )
        self.assertEqual(env["backend"], {"name": "stub", "model": None, "stub": True})
        self.assertEqual(env["input_digest"], pressit_input_digest(CLEAN_FIELD))
        self.assertIn("interrogation-state", env["artifact_markdown"])
        self.assertEqual(env["next"], ["metacog"])

    def test_tampered_envelope_refused(self):
        field, backend, result = self._run_stub()
        env = to_envelope(field, result, backend=backend, record=False)
        tampered = dict(env)
        tampered["summary"] = dict(env["summary"])
        tampered["summary"]["keys"] = 99
        self.assertFalse(verify_envelope(tampered))

    def test_ledger_line_written_with_kind_event(self):
        field, backend, result = self._run_stub()
        env = to_envelope(field, result, backend=backend, record=True)
        recs = Ledger("pressit").read()
        # engine.run() already wrote one "pressure" line; the envelope
        # adds exactly one "state-artifact" line.
        kinds = [r["event"] for r in recs]
        self.assertIn("state-artifact", kinds)
        rec = [r for r in recs if r["event"] == "state-artifact"][0]
        self.assertEqual(rec["summary"]["run_id"], env["run_id"])
        self.assertEqual(rec["summary"]["envelope_id"], env["id"])
        self.assertEqual(rec["summary"]["backend"], "stub")
        self.assertNotIn(CLEAN_FIELD, json.dumps(rec))

    def test_evasion_halt_envelope(self):
        field = FieldInput(field=CUE_FIELD, mode="standard", overlay=False)
        backend = backends.StubBackend(MODEL_JSON)
        with self.assertRaises(EvasionHalt) as ctx:
            engine.run(field, backend)
        self.assertIn("mistakes were made", ctx.exception.cues)
        env = halt_envelope(field, ctx.exception.cues, backend=backend,
                            record=False)
        self.assertTrue(verify_envelope(env))
        self.assertEqual(env["summary"]["ok"], False)
        self.assertEqual(env["summary"]["halt"], "evasion")
        self.assertEqual(env["summary"]["keys"], 0)
        self.assertEqual(env["backend"]["stub"], True)
        self.assertEqual(env["next"], [])


if __name__ == "__main__":
    unittest.main()
