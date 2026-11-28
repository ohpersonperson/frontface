"""Envelope tests for fairit: round-trip, tamper refusal, ledger line.

Isolates the ledger to a temp dir; test runs never touch the real ledger.
"""

import json
import os
import tempfile
import unittest

from fairit import (
    AuditBrief,
    Correction,
    GroundMap,
    HeldTension,
    PersonState,
    scan_and_test,
)
from fairit.envelope import (
    fairit_input_digest,
    to_envelope,
    verify_envelope,
)
from fairit.ledger import Ledger

MEMO = (
    "Regarding the Q3 deliverables: mistakes were made in the scoping "
    "phase. We're going to circle back with stakeholders and leverage "
    "our learnings going forward. The team remains committed to excellence."
)

EVIDENCE = {
    "mistakes were made": (
        "the passive phrasing names no actor; internal emails name the PM "
        "who cut scoping short",
        "",
    ),
    "circle back": (
        "used to end the paragraph about the miss without giving a new date",
        "",
    ),
    "going forward": ("", ""),
}

INPUT_DATA = {
    "memo": MEMO,
    "tensions": [
        "The contract promised delivery September 1. "
        "Nothing was delivered by October.",
        "The memo says the team is committed to excellence. "
        "No named person takes responsibility for the miss.",
    ],
    "person_states": [
        ["2026-08-15", "vendor PM", "assuring: 'on track for September'"],
        ["2026-10-03", "vendor PM", "deflecting: memo issued, no new date"],
    ],
    "corrections": [
        ["core-claim", "first said scoping was complete; now says it failed"],
    ],
    "evidence": {k: list(v) for k, v in EVIDENCE.items()},
}


def make_brief() -> AuditBrief:
    ground = GroundMap(
        tensions=[HeldTension(t) for t in INPUT_DATA["tensions"]],
        person_states=[
            PersonState(d, w, s) for d, w, s in INPUT_DATA["person_states"]
        ],
        corrections=[
            Correction(kind, text) for kind, text in INPUT_DATA["corrections"]
        ],
    )
    flags = scan_and_test(MEMO, EVIDENCE)
    return AuditBrief(
        case_name="vendor Q3 delivery miss",
        ground=ground,
        records=[f.record for f in flags],
        seeds=[
            "The vendor is managing the relationship, not the delivery: "
            "language erases actors exactly where accountability would attach.",
            "The 'learnings' frame converts a missed contract into process "
            "improvement — watch whether a new date ever appears.",
        ],
    )


class FairitEnvelopeTest(unittest.TestCase):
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
        env = to_envelope(make_brief(), input_data=INPUT_DATA, record=False)
        self.assertTrue(verify_envelope(env))
        self.assertEqual(env["source"], "fairit")
        self.assertEqual(env["kind"], "audit-brief")
        self.assertEqual(env["tool_version"], "1.2.2")
        self.assertEqual(env["backend"], None)
        self.assertEqual(env["summary"]["seeds"], 2)
        self.assertEqual(env["summary"]["case"], "vendor Q3 delivery miss")
        self.assertEqual(env["next"], ["pressit"])
        self.assertIsNone(env["prior"])
        self.assertNotIn(MEMO, json.dumps(env["summary"]))
        self.assertEqual(env["input_digest"], fairit_input_digest(INPUT_DATA))

    def test_tampered_envelope_refused(self):
        env = to_envelope(make_brief(), input_data=INPUT_DATA, record=False)
        tampered = dict(env)
        tampered["summary"] = dict(env["summary"])
        tampered["summary"]["seeds"] = 99
        self.assertFalse(verify_envelope(tampered))

    def test_unknown_version_refused(self):
        env = to_envelope(make_brief(), input_data=INPUT_DATA, record=False)
        tampered = dict(env)
        tampered["v"] = 2
        self.assertFalse(verify_envelope(tampered))

    def test_ledger_line_written_with_kind_event(self):
        env = to_envelope(make_brief(), input_data=INPUT_DATA, record=True)
        # scan_and_test() already wrote one ledger line per jargon test;
        # the envelope adds exactly one "audit-brief" line.
        recs = [r for r in Ledger("fairit").read() if r["event"] == "audit-brief"]
        self.assertEqual(len(recs), 1)
        rec = recs[0]
        self.assertEqual(rec["event"], "audit-brief")
        self.assertEqual(rec["summary"]["run_id"], env["run_id"])
        self.assertEqual(rec["summary"]["envelope_id"], env["id"])
        self.assertIsNone(rec["summary"]["backend"])
        # Ledger digests the memo text (§1.7, input_text=memo); the
        # envelope digests the canonical input dict (§1.3). Different
        # inputs, different digests — both correct.
        self.assertEqual(rec["input_digest"], Ledger.digest(MEMO))
        self.assertEqual(env["input_digest"], fairit_input_digest(INPUT_DATA))
        self.assertNotIn("mistakes were made", json.dumps(rec))


if __name__ == "__main__":
    unittest.main()
