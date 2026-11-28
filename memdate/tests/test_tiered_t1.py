"""Tiered decay T1 tests (design v1.2 §7, §9 step T1): capture-time fields.

T-KIND-ENUM, T-KIND-REQUIRED, T-COMPOSITE-KIND, T-STRENGTH-REQUIRED,
T-STRENGTH-STRONG, T-STRENGTH-WEAK, T-CAPTURE-NONEXISTENT-TARGET,
T-FORGED-CAPTURE-CITE, T-EVIDENCE-CITE-DERIVED.

All run against scratch stores; nothing touches live memory.
"""

import tempfile
import unittest
from datetime import datetime, timezone

from memdate.adapters import LocalFilesystemAdapter
from memdate.capture import EvidenceError, capture, stamp
from memdate.config import MemoryConfig
from memdate.evidence import evidence_for, record_evidence
from memdate.kind import CompositeKindError, KindError, scan_composite
from memdate.promotion import entry_digest


def make_config(root, **kwargs):
    return MemoryConfig(root=root, domains=("work", "personal"), **kwargs)


WHEN = datetime(2026, 11, 26, 5, 30, tzinfo=timezone.utc)
WHEN2 = datetime(2026, 11, 27, 5, 30, tzinfo=timezone.utc)

L41 = (
    "2026-09-19: no money right now; ONLY payment card is Cash App "
    "prepaid. 2026-10-18: the card is the only payment method."
)


class KindEnumTests(unittest.TestCase):
    """T-KIND-ENUM: the closed enum, exact strings only."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = make_config(self.tmp.name)
        self.store = LocalFilesystemAdapter(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_t_kind_enum(self):
        for bad in ("evnt", "Event", "EVENT", ""):
            with self.assertRaises(KindError, msg=f"kind={bad!r}"):
                capture(self.cfg, "work", "A note.", kind=bad,
                        adapter=self.store)
        self.assertIsNone(self.store.read("work/raw.md"))
        for good in ("event", "state", "standing", "unknown"):
            result = capture(self.cfg, "work", f"Kind {good}.",
                             kind=good, adapter=self.store)
            self.assertEqual(result.kind, good)
            self.assertIn(f"kind: {good}", self.store.read("work/raw.md"))


class KindRequiredTests(unittest.TestCase):
    """T-KIND-REQUIRED: the cutover rule and the import-mode bypass."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = LocalFilesystemAdapter(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_t_kind_required(self):
        cfg = make_config(self.tmp.name, kind_required=True)
        with self.assertRaises(KindError):
            capture(cfg, "work", "No kind given.", adapter=self.store)
        self.assertIsNone(self.store.read("work/raw.md"))
        # The P6 migration path is exempt: it stamps the bypass.
        result = capture(cfg, "work", "Imported line.", import_mode=True,
                         adapter=self.store)
        self.assertEqual(result.kind, "unknown")
        header = self.store.read("work/raw.md").splitlines()[0]
        self.assertIn("kind: unknown (import, unclassified)", header)
        # An explicit kind still works after the cutover.
        result = capture(cfg, "work", "Kinded line.", kind="state",
                         adapter=self.store)
        self.assertEqual(result.kind, "state")
        # Pre-cutover (default), no kind records unknown.
        cfg2 = make_config(self.tmp.name)
        self.assertFalse(cfg2.kind_required)
        result = capture(cfg2, "personal", "Pre-cutover line.",
                         adapter=self.store)
        self.assertEqual(result.kind, "unknown")
        self.assertIn("kind: unknown", self.store.read("personal/raw.md"))


class CompositeKindTests(unittest.TestCase):
    """T-COMPOSITE-KIND: the syntactic composite rule + ordering."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = make_config(self.tmp.name)
        self.store = LocalFilesystemAdapter(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_t_composite_kind(self):
        # Two distinct dates, no sub_fact: refused, naming the count.
        with self.assertRaises(CompositeKindError) as ctx:
            capture(self.cfg, "work", L41, kind="state", adapter=self.store)
        self.assertIn("2 dates", str(ctx.exception))
        self.assertIsNone(self.store.read("work/raw.md"))
        # Ordering: enum validation precedes the composite scan.
        # "STATE" raises KindError (exactly KindError, not the composite
        # error) and never reaches the scan.
        with self.assertRaises(KindError) as ctx2:
            capture(self.cfg, "work", L41, kind="STATE", adapter=self.store)
        self.assertIs(type(ctx2.exception), KindError)
        # With sub_fact the kind attaches to the named sub-fact.
        result = capture(self.cfg, "work", L41, kind="state",
                         sub_fact="Cash App prepaid card", adapter=self.store)
        self.assertEqual(result.kind, "state")
        header = self.store.read("work/raw.md").splitlines()[0]
        self.assertIn("sub-fact: Cash App prepaid card", header)
        # Two sub-bullets, no sub_fact: refused, naming the count.
        bullets = "- first item\n- second item"
        with self.assertRaises(CompositeKindError) as ctx3:
            capture(self.cfg, "work", bullets, kind="event",
                    adapter=self.store)
        self.assertIn("2 sub-bullets", str(ctx3.exception))
        # A single-date body with a kind passes without sub_fact.
        result = capture(self.cfg, "work", "2026-09-19: one date only.",
                         kind="state", adapter=self.store)
        self.assertEqual(result.kind, "state")

    def test_t_composite_heading_dates(self):
        # A first-line ATX heading's date is the entry's own date and
        # does not count. Journal entry 04 verbatim (title + re-draft
        # marker + one prose sentence): 1 counted date, captures.
        entry04 = (
            "## Journal — 2026-10-29\n"
            "*Re-drafted 2026-11-23 from the daily record — original prose lost.*\n"
            "\n"
            "The fusion cold test came back wrong."
        )
        self.assertEqual(scan_composite(entry04), (1, 0))
        result = capture(self.cfg, "work", entry04, kind="state",
                         adapter=self.store)
        self.assertEqual(result.kind, "state")
        # Heading + two prose dates: 2 counted, still refused.
        with self.assertRaises(CompositeKindError):
            capture(self.cfg, "work",
                    "## Journal — 2026-10-29\n2026-11-23: one. 2026-11-24: two.",
                    kind="state", adapter=self.store)
        # Title + sub-heading date + prose date: 2 counted, refused.
        with self.assertRaises(CompositeKindError):
            capture(self.cfg, "work",
                    "## Journal — 2026-10-29\n## Re-draft — 2026-11-23\nProse 2026-11-24.",
                    kind="state", adapter=self.store)
        # Title + two sub-heading dates: 2 counted, refused.
        with self.assertRaises(CompositeKindError):
            capture(self.cfg, "work",
                    "## Journal — 2026-10-29\n## A — 2026-11-23\n## B — 2026-11-24",
                    kind="state", adapter=self.store)
        # Title + one sub-heading date, no prose date: 1 counted,
        # captures — only one fact is counted, so no ambiguity.
        result = capture(self.cfg, "work",
                         "## Journal — 2026-10-29\n## Re-draft — 2026-11-23\nProse, no dates.",
                         kind="state", adapter=self.store)
        self.assertEqual(result.kind, "state")
        # Known syntactic limit, pinned not hidden: a fact rewritten
        # as a heading hides from the scan — L41 as two headings
        # counts 1 date. No body in the corpus does this (headings
        # are titles, facts live in prose — verified by inventory of
        # the 49 journal entries), and the carve-out is exactly one
        # line, the title. The scan is syntactic; it never promised
        # to catch reformatting.
        self.assertEqual(scan_composite(
            "## 2026-09-19: no money right now.\n"
            "## 2026-10-18: the card is the only payment method."),
            (1, 0))


class StrengthTests(unittest.TestCase):
    """T-STRENGTH-REQUIRED / T-STRENGTH-STRONG / T-STRENGTH-WEAK."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = make_config(self.tmp.name)
        self.store = LocalFilesystemAdapter(self.tmp.name)
        self.fact = capture(self.cfg, "work", "Tello plan verified.",
                            kind="state", now=WHEN, adapter=self.store)

    def tearDown(self):
        self.tmp.cleanup()

    def _fact_digest(self):
        return entry_digest("Tello plan verified.")

    def test_t_strength_required(self):
        with self.assertRaises(EvidenceError):
            capture(self.cfg, "work", "Restating the plan.",
                    confirms=self._fact_digest(), adapter=self.store)
        # Nothing was written for the refused capture.
        self.assertEqual(self.store.read("work/raw.md").count("## "), 1)
        self.assertIsNone(self.store.read("EVIDENCE.md"))
        # Strength without confirms is refused too.
        with self.assertRaises(EvidenceError):
            capture(self.cfg, "work", "No fact named.",
                    strength="STRONG", adapter=self.store)

    def test_t_strength_strong(self):
        result = capture(self.cfg, "work", "Plan still verified.",
                         confirms=self._fact_digest(), strength="STRONG",
                         now=WHEN2, adapter=self.store)
        self.assertEqual(result.confirms, self._fact_digest())
        # The evidence record carries the operator and the derived cites.
        record = self.store.read("EVIDENCE.md")
        self.assertIn("STRONG", record)
        self.assertIn(f"cites: work@{stamp(WHEN2)}#", record)
        self.assertIn("judged by operator", self.store.read("work/raw.md"))
        # last_confirmed moves to the confirming capture's date.
        last_confirmed, last_seen, weak = evidence_for(
            self.cfg, self._fact_digest(), adapter=self.store
        )
        self.assertEqual(last_confirmed, WHEN2.date())
        self.assertEqual(last_seen, WHEN2.date())
        self.assertEqual(weak, [])

    def test_t_strength_weak(self):
        capture(self.cfg, "work", "Saw the plan mentioned.",
                confirms=self._fact_digest(), strength="WEAK",
                now=WHEN2, adapter=self.store)
        record = self.store.read("EVIDENCE.md")
        self.assertIn("WEAK", record)
        # last_confirmed does NOT move on weak evidence; the sighting
        # is listed as seen-not-confirmed (the proposal lists it in T3).
        last_confirmed, last_seen, weak = evidence_for(
            self.cfg, self._fact_digest(), adapter=self.store
        )
        self.assertIsNone(last_confirmed)
        self.assertEqual(last_seen, WHEN2.date())
        self.assertEqual(len(weak), 1)
        self.assertEqual(weak[0][0], WHEN2.date())


class CaptureTargetTests(unittest.TestCase):
    """T-CAPTURE-NONEXISTENT-TARGET / T-FORGED-CAPTURE-CITE."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = make_config(self.tmp.name)
        self.store = LocalFilesystemAdapter(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_t_capture_nonexistent_target(self):
        ghost = "0" * 64
        with self.assertRaises(EvidenceError):
            capture(self.cfg, "work", "Restating a ghost.",
                    confirms=ghost, strength="STRONG", adapter=self.store)
        # Writes nothing to raw.md or EVIDENCE.md.
        self.assertIsNone(self.store.read("work/raw.md"))
        self.assertIsNone(self.store.read("EVIDENCE.md"))

    def test_t_forged_capture_cite(self):
        fact = capture(self.cfg, "personal", "Tello plan verified.",
                       kind="state", now=WHEN, adapter=self.store)
        forged = (
            "cites: personal@2026-11-28T05:30:00+00:00#"
            "000000000000"
        )
        body = f"Restating the plan. {forged}"
        result = capture(self.cfg, "personal", body,
                         confirms=entry_digest("Tello plan verified."),
                         strength="STRONG", now=WHEN2, adapter=self.store)
        # The capture proceeds; the record carries the library-derived
        # citation (this capture's own coordinates), and the forged
        # string appears nowhere in the record.
        self.assertEqual(result.confirms, entry_digest("Tello plan verified."))
        record = self.store.read("EVIDENCE.md")
        self.assertIn(f"cites: personal@{stamp(WHEN2)}#", record)
        self.assertNotIn("000000000000", record)
        self.assertIn(result.digest[:12], record)


class EvidenceCiteDerivedTests(unittest.TestCase):
    """T-EVIDENCE-CITE-DERIVED: the cites field is library-derived."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = make_config(self.tmp.name)
        self.store = LocalFilesystemAdapter(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_t_evidence_cite_derived(self):
        capture(self.cfg, "personal", "Tello plan verified.",
                kind="state", now=WHEN, adapter=self.store)
        capture(self.cfg, "personal", "A later note.", now=WHEN2,
                adapter=self.store)
        target = entry_digest("Tello plan verified.")
        citing_full = entry_digest("A later note.")
        # Caller supplies the cite in non-canonical form: the full
        # 64-hex digest, uppercased. The library verifies it, then
        # writes the canonical 12-char lowercase derived form.
        cite = (
            f"cites: personal@{stamp(WHEN2)}#{citing_full.upper()}"
        )
        record_evidence(self.cfg, "personal", target, "STRONG", cite,
                         adapter=self.store)
        line = self.store.read("EVIDENCE.md")
        self.assertIn(
            f"cites: personal@{stamp(WHEN2)}#{citing_full[:12]}", line
        )
        self.assertNotIn(citing_full, line)
        self.assertNotIn(citing_full.upper(), line)


if __name__ == "__main__":
    unittest.main()
