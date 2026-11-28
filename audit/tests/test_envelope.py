"""Envelope tests for postmo: round-trip, tamper refusal, ledger line.

Isolates the ledger to a temp dir; test runs never touch the real ledger.
"""

import json
import os
import tempfile
import unittest

from postmo import scan_text
from postmo.envelope import (
    postmo_input_digest,
    to_envelope,
    verify_envelope,
)
from postmo.ledger import Ledger

DRAFT = (
    "He's a liar, that's the truth of it. He tackled you because he "
    "panicked, but I adored him anyway. Actually the whole thing was "
    "basically a misunderstanding."
)

RESTATEMENT = (
    "So what you're saying is it was all a mistake really. The real "
    "feeling underneath is just frustration."
)


def make_report():
    return scan_text(DRAFT, restatement=RESTATEMENT)


class PostmoEnvelopeTest(unittest.TestCase):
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
        env = to_envelope(make_report(), draft_text=DRAFT,
                          restatement=RESTATEMENT, record=False)
        self.assertTrue(verify_envelope(env))
        self.assertEqual(env["source"], "postmo")
        self.assertEqual(env["kind"], "scan-report")
        self.assertEqual(env["tool_version"], "1.2.2")
        self.assertEqual(env["backend"], None)
        self.assertEqual(env["next"], ["pressit"])
        self.assertIsNone(env["prior"])
        self.assertEqual(env["input_digest"], postmo_input_digest(DRAFT))
        # Fixed scan-report summary keys (INTEROP.md §1.5).
        self.assertEqual(env["summary"], {
            "softening": 2,
            "supplied_motive": 1,
            "verdict_words": 1,
            "subordinators": 1,
            "typed_corrections": 0,
            "restatement_supplied": True,
            "clean": False,
        })
        # The envelope never carries the draft text in its summary.
        self.assertNotIn("liar", json.dumps(env["summary"]))

    def test_tampered_envelope_refused(self):
        env = to_envelope(make_report(), draft_text=DRAFT,
                          restatement=RESTATEMENT, record=False)
        tampered = dict(env)
        tampered["summary"] = dict(env["summary"])
        tampered["summary"]["verdict_words"] = 99
        self.assertFalse(verify_envelope(tampered))

    def test_unknown_version_refused(self):
        env = to_envelope(make_report(), draft_text=DRAFT,
                          restatement=RESTATEMENT, record=False)
        tampered = dict(env)
        tampered["v"] = 2
        self.assertFalse(verify_envelope(tampered))

    def test_ledger_line_written_with_kind_event(self):
        env = to_envelope(make_report(), draft_text=DRAFT,
                          restatement=RESTATEMENT, record=True)
        recs = [r for r in Ledger("postmo").read() if r["event"] == "scan-report"]
        self.assertEqual(len(recs), 1)
        rec = recs[0]
        self.assertEqual(rec["event"], "scan-report")
        self.assertEqual(rec["summary"]["run_id"], env["run_id"])
        self.assertEqual(rec["summary"]["envelope_id"], env["id"])
        self.assertIsNone(rec["summary"]["backend"])
        self.assertEqual(rec["input_digest"], Ledger.digest(DRAFT))
        self.assertEqual(env["input_digest"], postmo_input_digest(DRAFT))
        self.assertNotIn("liar", json.dumps(rec))


if __name__ == "__main__":
    unittest.main()
