"""Adapter tests (B, then C): pure functions, no I/O, no network.

Bootstraps sys.path to the repo src dirs so the file runs under pytest
from any working directory — the adapters live at the repo root, not
inside a package.
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
for _d in ("audit/src", "ifs/src", "metacog/src", "probe-forge/src"):
    _p = str(ROOT / _d)
    if _p not in sys.path:
        sys.path.insert(0, _p)
sys.path.insert(0, str(ROOT / "adapters"))

os.environ.setdefault("FRONTFACE_LEDGER_DIR", tempfile.mkdtemp(prefix="adapter-test-"))

from metacog import ReasoningInput, build_user_message  # noqa: E402
from metacog.steelman import check_countermodel  # noqa: E402
from postmo import Correction, scan_text  # noqa: E402
from postmo_to_pressit import postmo_to_pressit  # noqa: E402
from pressit_to_metacog import CONFIDENCE_MAP, pressit_key_to_metacog  # noqa: E402

DRAFT = (
    "He's a liar, that's the truth of it. He tackled you because he "
    "panicked, but I adored him anyway. Actually the whole thing was "
    "basically a misunderstanding."
)

RESTATEMENT = (
    "So what you're saying is it was all a mistake really. The real "
    "feeling underneath is just frustration."
)


class AdapterBTest(unittest.TestCase):
    def test_field_is_parallel_draft_words(self):
        report = scan_text(DRAFT, restatement=RESTATEMENT)
        field_input, log = postmo_to_pressit(report, DRAFT)
        # The plan's example field, verbatim: parallel sentences, the
        # because-clause restated as a teller claim, no "but".
        self.assertEqual(
            field_input.field,
            "He tackled you. He panicked, says the teller. "
            "I adored him anyway.",
        )
        self.assertNotIn("but", field_input.field)
        self.assertNotIn("liar", field_input.field)
        self.assertEqual(field_input.mode, "standard")
        self.assertFalse(field_input.overlay)

    def test_evidence_tags(self):
        report = scan_text(DRAFT, restatement=RESTATEMENT)
        _fi, log = postmo_to_pressit(report, DRAFT)
        field_input, _log = postmo_to_pressit(report, DRAFT)
        tags = [(e.text, e.tag) for e in field_input.evidence]
        # D2 verdict word -> CLAIM evidence (teller's word, not established).
        self.assertIn(
            ("He's a liar, that's the truth of it.", "CLAIM"), tags
        )
        # D4 supplied motive -> UNKNOWN evidence (why undetermined).
        self.assertIn(
            ("He tackled you because he panicked, but I adored him anyway.",
             "UNKNOWN"),
            tags,
        )
        self.assertEqual(log["subordinators"], ["but"])
        self.assertEqual(log["verdict_words"], ["liar"])
        self.assertEqual(log["motive_flags"], 1)
        self.assertEqual(log["d5_checked"], True)
        self.assertEqual(log["d5_flags"], 2)

    def test_typed_corrections_become_evidence(self):
        report = scan_text(DRAFT, restatement=RESTATEMENT)
        typed = [
            Correction("detail", "The tackle was on Tuesday."),
            Correction("core-claim", "It was not a misunderstanding."),
        ]
        field_input, log = postmo_to_pressit(report, DRAFT, typed=typed)
        tags = [(e.text, e.tag) for e in field_input.evidence]
        self.assertIn(("The tackle was on Tuesday.", "OBSERVATION"), tags)
        self.assertIn(("It was not a misunderstanding.", "CLAIM"), tags)
        self.assertEqual(log["typed_detail"], 1)
        self.assertEqual(log["typed_core_claim"], 1)

    def test_zero_flag_draft_stops_with_reason(self):
        clean = "The meeting was on Tuesday. The report arrived on Friday."
        report = scan_text(clean)
        with self.assertRaisesRegex(ValueError, "no flags"):
            postmo_to_pressit(report, clean)


KEY_1 = {
    "statement": "The vendor is managing the relationship, not the delivery.",
    "classification": "STRONGLY INFERRED",
    "evidence": "FACT #1",
    "confidence": "HIGH",
    "vulnerability": "Depends on the September 1 contract promise being as stated.",
    "falsifier": "A signed contract amendment moving delivery past September 1.",
}


class AdapterCTest(unittest.TestCase):
    def test_key_maps_to_reasoning_input(self):
        inp, log = pressit_key_to_metacog(KEY_1)
        self.assertIsInstance(inp, ReasoningInput)
        self.assertEqual(inp.conclusion, KEY_1["statement"])
        self.assertEqual(
            inp.reasoning,
            "Classification: STRONGLY INFERRED. Vulnerability: Depends on "
            "the September 1 contract promise being as stated.",
        )
        self.assertEqual(inp.evidence, ["FACT #1"])
        self.assertEqual(inp.stated_confidence, 85)
        # The falsifier trips the protocol trigger contradiction-present
        # (a credible counter-take exists); it is not evidence, and its
        # text is logged verbatim, not hidden.
        self.assertEqual(inp.triggers, ["contradiction-present"])
        self.assertEqual(log["falsifier"], KEY_1["falsifier"])
        self.assertEqual(log["stated_confidence"], 85)

    def test_confidence_mapping_is_frozen_and_visible(self):
        self.assertEqual(CONFIDENCE_MAP, {"HIGH": 85, "MODERATE": 60, "LOW": 35})
        for confidence, expected in CONFIDENCE_MAP.items():
            key = dict(KEY_1, confidence=confidence)
            inp, _log = pressit_key_to_metacog(key)
            self.assertEqual(inp.stated_confidence, expected)

    def test_user_message_word_count_is_recorded_not_gated(self):
        # CORRECTION to plan part 2 §2.3 and to the step-5 gate as
        # written: the 40-word steelman check runs on the countermodel
        # text (the model's output), never on the user message — see
        # metacog/tests/test_envelope.py, which asserts the canned
        # countermodel passes check_countermodel. This Key's full user
        # message is 35 words: under 40, and the run still succeeds,
        # because no code path gates on it. The adapter must not pad
        # the conclusion or reasoning to clear 40 — the frozen rule
        # (conclusion verbatim, reasoning = classification +
        # vulnerability) is what keeps the adapter honest.
        inp, _log = pressit_key_to_metacog(KEY_1)
        self.assertEqual(len(build_user_message(inp).split()), 35)

    def test_invalid_key_refused(self):
        bad = dict(KEY_1)
        del bad["falsifier"]
        with self.assertRaisesRegex(ValueError, "missing 'falsifier'"):
            pressit_key_to_metacog(bad)
        bad = dict(KEY_1, confidence="CERTAIN")
        with self.assertRaisesRegex(ValueError, "no frozen mapping"):
            pressit_key_to_metacog(bad)

    def test_evidence_string_and_list_spellings(self):
        key = dict(KEY_1, evidence="FACT #1, FACT #2, OBSERVATION #3")
        inp, _log = pressit_key_to_metacog(key)
        self.assertEqual(inp.evidence, ["FACT #1", "FACT #2", "OBSERVATION #3"])
        key = dict(KEY_1, evidence=["FACT #1", "FACT #2"])
        inp, _log = pressit_key_to_metacog(key)
        self.assertEqual(inp.evidence, ["FACT #1", "FACT #2"])


if __name__ == "__main__":
    unittest.main()
