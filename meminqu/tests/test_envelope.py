"""Envelope tests for meminqu: round-trip, tamper refusal, no ledger.

meminqu has no ledger.py (INTEROP.md §1.7): the envelope carries no
ledger line and its run_id is the only join key. These tests assert
exactly that — no ledger file is created anywhere.
"""

import json
import os
import tempfile
import unittest

from meminqu.envelope import (
    meminqu_input_digest,
    to_envelope,
    verify_envelope,
)

DOMAIN = "personal"
REGISTER = "direct"
QUESTION = "What did you actually do today?"
ANSWER = "I wrote the chain runner and ran the three chains."


class MeminquEnvelopeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._old_dir = os.environ.get("FRONTFACE_LEDGER_DIR")
        os.environ["FRONTFACE_LEDGER_DIR"] = self.tmp.name

    def tearDown(self):
        if self._old_dir is None:
            os.environ.pop("FRONTFACE_LEDGER_DIR", None)
        else:
            os.environ["FRONTFACE_LEDGER_DIR"] = self._old_dir
        self.tmp.cleanup()

    def test_round_trip_verifies(self):
        env = to_envelope(
            domain=DOMAIN, register=REGISTER, question=QUESTION,
            answer=ANSWER, entry_body="### Inquiry capture — personal\n\n" + ANSWER + "\n",
        )
        self.assertTrue(verify_envelope(env))
        self.assertEqual(env["source"], "meminqu")
        self.assertEqual(env["kind"], "inquiry-capture")
        self.assertEqual(env["tool_version"], "1.2.1")
        self.assertEqual(env["backend"], None)
        self.assertEqual(env["next"], [])
        self.assertIsNone(env["prior"])
        self.assertEqual(
            env["input_digest"],
            meminqu_input_digest(DOMAIN, REGISTER, QUESTION),
        )
        self.assertEqual(env["summary"], {
            "domain": DOMAIN,
            "register": REGISTER,
            "entries_written": 1,
            "skipped": 0,
        })
        # The answer is never hashed into the envelope and never in
        # the summary — it lives in memdate's raw.md.
        self.assertNotIn("chain runner", json.dumps(env["summary"]))

    def test_skipped_answer_envelope(self):
        env = to_envelope(
            domain=DOMAIN, register=REGISTER, question=QUESTION,
            answer=None, entry_body="### Inquiry capture — personal\n\n_[no answer]_\n",
        )
        self.assertTrue(verify_envelope(env))
        self.assertEqual(env["summary"]["entries_written"], 0)
        self.assertEqual(env["summary"]["skipped"], 1)

    def test_tampered_envelope_refused(self):
        env = to_envelope(
            domain=DOMAIN, register=REGISTER, question=QUESTION,
            answer=ANSWER, entry_body="body\n",
        )
        tampered = dict(env)
        tampered["summary"] = dict(env["summary"])
        tampered["summary"]["skipped"] = 1
        self.assertFalse(verify_envelope(tampered))

    def test_no_ledger_line_written(self):
        to_envelope(
            domain=DOMAIN, register=REGISTER, question=QUESTION,
            answer=ANSWER, entry_body="body\n",
        )
        # No ledger dir at all under the isolated ledger root.
        self.assertEqual(os.listdir(self.tmp.name), [])


if __name__ == "__main__":
    unittest.main()
