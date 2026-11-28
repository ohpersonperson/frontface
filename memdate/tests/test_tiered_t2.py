"""Tiered decay T2 tests (design v1.2 §7, §9 step T2): logs + verifier + ops.

T-KIND-UNKNOWN-DEFAULT, T-SET-KIND-DUPLICATE, T-KIND-PASS-COMPLETE,
T-VERIFY-PROMOTION-EVIDENCE, T-RECORD-EVIDENCE-VERIFY,
T-SUPERSEDE-STRENGTH-REJECTED, T-SUPERSEDE-CHAIN,
T-SUPERSEDE-UNKNOWN-DIGEST, T-RESTORE, T-RESTORE-UNKNOWN-DIGEST,
T-RESTORE-TWICE, T-RESTORE-SUPERSEDED.

T-SUPERSEDED and T-RECLASSIFY-KEEPS-LAST-CONFIRMED are filed under T3:
their full assertions ("archives immediately regardless of age",
"proposed at 31 days, not at 8") need dream(). The T2 operations they
stand on (supersede(), set_kind()) are covered here.

Restore tests hand-write their archive files: restore() reads archive
files, however produced; the dream->apply production of archives is
exercised in T4.
"""

import tempfile
import unittest
from datetime import datetime, timezone

from memdate import frontmatter as fm
from memdate.adapters import LocalFilesystemAdapter
from memdate.capture import EvidenceError, capture, stamp
from memdate.config import ConfigError, MemoryConfig
from memdate.evidence import (
    current_kind,
    defer_kind,
    kind_pass_complete,
    record_evidence,
    record_kind_pass_complete,
    restore,
    set_kind,
    set_unknown_clock,
    supersede,
    superseded_by,
)
from memdate.kind import KindError
from memdate.promotion import PromotionError, entry_digest, verify_promotion


def make_config(root, **kwargs):
    return MemoryConfig(root=root, domains=("work", "personal"), **kwargs)


WHEN = datetime(2026, 11, 26, 5, 30, tzinfo=timezone.utc)
WHEN2 = datetime(2026, 11, 27, 5, 30, tzinfo=timezone.utc)


def write_archive(store, domain, body, timestamp, kind="state",
                  tier="STATE", reason="AGED_OUT", proposal=""):
    """Hand-write an archive file the way distill's apply path will."""
    digest = entry_digest(body)
    fields = {
        "artifact": "memdate-archive",
        "domain": domain,
        "timestamp": timestamp,
        "digest": digest,
        "tier": tier,
        "kind": kind,
        "clock": "state 30",
        "last_confirmed": timestamp[:10],
        "reason": reason,
        "proposal": proposal or "0" * 64,
        "provenance": "OBSERVED",
    }
    store.write(f"archive/{domain}/{timestamp}-{digest}.md",
                fm.render(fields) + body + "\n")
    return digest


class KindLogTests(unittest.TestCase):
    """T-KIND-UNKNOWN-DEFAULT / T-SET-KIND-DUPLICATE."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = make_config(self.tmp.name)
        self.store = LocalFilesystemAdapter(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_t_kind_unknown_default(self):
        result = capture(self.cfg, "work", "An unkinded fact.",
                         adapter=self.store)
        self.assertEqual(result.kind, "unknown")
        digest = entry_digest("An unkinded fact.")
        self.assertEqual(current_kind(self.cfg, "work", digest,
                                      adapter=self.store), "unknown")
        # set_kind changes it with a receipt in KIND-log.md.
        set_kind(self.cfg, "work", digest, "state", "live plan",
                 adapter=self.store)
        log = self.store.read("KIND-log.md")
        self.assertIn(digest, log)
        self.assertIn("unknown -> state", log)
        self.assertIn("live plan", log)
        self.assertEqual(current_kind(self.cfg, "work", digest,
                                      adapter=self.store), "state")

    def test_t_set_kind_duplicate(self):
        capture(self.cfg, "work", "A state fact.", kind="state",
                adapter=self.store)
        digest = entry_digest("A state fact.")
        with self.assertRaises(KindError):
            set_kind(self.cfg, "work", digest, "state", "no change",
                     adapter=self.store)
        # Refused: no KIND-log line was written.
        self.assertIsNone(self.store.read("KIND-log.md"))
        # An invalid kind string is refused too.
        with self.assertRaises(KindError):
            set_kind(self.cfg, "work", digest, "STATE", "caps",
                     adapter=self.store)


class KindPassTests(unittest.TestCase):
    """T-KIND-PASS-COMPLETE / the unknown-clock opt-in gate."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = make_config(self.tmp.name)
        self.store = LocalFilesystemAdapter(self.tmp.name)
        capture(self.cfg, "work", "First fact.", adapter=self.store)
        capture(self.cfg, "work", "Second fact.", adapter=self.store)
        self.d1 = entry_digest("First fact.")
        self.d2 = entry_digest("Second fact.")

    def tearDown(self):
        self.tmp.cleanup()

    def test_t_kind_pass_complete(self):
        # Only the first fact kinded: a receipt claiming coverage is
        # treated as absent, and the opt-in is refused.
        set_kind(self.cfg, "work", self.d1, "state", "live",
                 adapter=self.store)
        self.store.append(
            "KIND-log.md",
            f"{stamp(WHEN)} | kind-pass-complete | 2 kinded, 0 deferred, "
            f"2 total | operator | —\n",
        )
        self.assertFalse(kind_pass_complete(self.cfg, adapter=self.store))
        with self.assertRaises(ConfigError):
            set_unknown_clock(self.cfg, "state", adapter=self.store)
        # Kind the second fact; a proper receipt verifies.
        set_kind(self.cfg, "work", self.d2, "event", "done",
                 adapter=self.store)
        record_kind_pass_complete(self.cfg, adapter=self.store)
        self.assertTrue(kind_pass_complete(self.cfg, adapter=self.store))
        self.assertEqual(set_unknown_clock(self.cfg, "state",
                                           adapter=self.store), "state")
        # A new fact after the receipt breaks coverage again.
        capture(self.cfg, "work", "Third fact.", adapter=self.store)
        self.assertFalse(kind_pass_complete(self.cfg, adapter=self.store))

    def test_defer_covers_like_kind(self):
        # A deferred fact counts toward coverage (T-UNKNOWN-OPTIN's
        # setup depends on it).
        set_kind(self.cfg, "work", self.d1, "state", "live",
                 adapter=self.store)
        defer_kind(self.cfg, "work", self.d2, "ambiguous wording",
                   adapter=self.store)
        record_kind_pass_complete(self.cfg, adapter=self.store)
        self.assertTrue(kind_pass_complete(self.cfg, adapter=self.store))


class VerifyPromotionEvidenceTests(unittest.TestCase):
    """T-VERIFY-PROMOTION-EVIDENCE: one verifier, two contexts."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = make_config(self.tmp.name)
        self.store = LocalFilesystemAdapter(self.tmp.name)
        capture(self.cfg, "personal", "Tello plan verified.",
                kind="state", now=WHEN, adapter=self.store)
        capture(self.cfg, "personal", "A later note.", now=WHEN2,
                adapter=self.store)
        self.target = entry_digest("Tello plan verified.")
        self.cite = (
            f"cites: personal@{stamp(WHEN2)}#"
            f"{entry_digest('A later note.')[:12]}"
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_t_verify_promotion_evidence(self):
        # OBSERVED citing capture passes in evidence context...
        verified = verify_promotion(self.cfg, self.cite,
                                    target_digest=self.target,
                                    context="evidence", adapter=self.store)
        self.assertEqual(len(verified), 1)
        self.assertEqual(verified[0].provenance.value, "OBSERVED")
        # ...while the same citation fails in promotion context
        # (the citing capture is OBSERVED, not SAID).
        with self.assertRaises(PromotionError):
            verify_promotion(self.cfg, self.cite, adapter=self.store)
        # A nonexistent target digest is refused.
        with self.assertRaises(PromotionError):
            verify_promotion(self.cfg, self.cite,
                             target_digest="f" * 64,
                             context="evidence", adapter=self.store)
        # Target digest omitted in evidence context is refused.
        with self.assertRaises(PromotionError):
            verify_promotion(self.cfg, self.cite, context="evidence",
                             adapter=self.store)
        # A citation to a nonexistent capture is refused.
        ghost = (
            f"cites: personal@{stamp(WHEN2)}#"
            f"{entry_digest('Never captured.')[:12]}"
        )
        with self.assertRaises(PromotionError):
            verify_promotion(self.cfg, ghost, target_digest=self.target,
                             context="evidence", adapter=self.store)


class RecordEvidenceTests(unittest.TestCase):
    """T-RECORD-EVIDENCE-VERIFY."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = make_config(self.tmp.name)
        self.store = LocalFilesystemAdapter(self.tmp.name)
        capture(self.cfg, "personal", "Tello plan verified.",
                kind="state", now=WHEN, adapter=self.store)
        capture(self.cfg, "personal", "A later note.", now=WHEN2,
                adapter=self.store)
        self.target = entry_digest("Tello plan verified.")

    def tearDown(self):
        self.tmp.cleanup()

    def test_t_record_evidence_verify(self):
        good_cite = (
            f"cites: personal@{stamp(WHEN2)}#"
            f"{entry_digest('A later note.')[:12]}"
        )
        # Nonexistent citing capture: refused.
        ghost_cite = (
            f"cites: personal@{stamp(WHEN2)}#"
            f"{entry_digest('Never captured.')[:12]}"
        )
        with self.assertRaises(PromotionError):
            record_evidence(self.cfg, "personal", self.target, "STRONG",
                            ghost_cite, adapter=self.store)
        self.assertIsNone(self.store.read("EVIDENCE.md"))
        # Nonexistent target digest: refused.
        with self.assertRaises(PromotionError):
            record_evidence(self.cfg, "personal", "f" * 64, "STRONG",
                            good_cite, adapter=self.store)
        self.assertIsNone(self.store.read("EVIDENCE.md"))
        # A valid record lands with the derived citation.
        record_evidence(self.cfg, "personal", self.target, "STRONG",
                        good_cite, adapter=self.store)
        self.assertIn(self.target, self.store.read("EVIDENCE.md"))


class SupersedeTests(unittest.TestCase):
    """T-SUPERSEDE-STRENGTH-REJECTED / T-SUPERSEDE-CHAIN /
    T-SUPERSEDE-UNKNOWN-DIGEST."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = make_config(self.tmp.name)
        self.store = LocalFilesystemAdapter(self.tmp.name)
        capture(self.cfg, "work", "Suite count: 222 files.",
                kind="event", now=WHEN, adapter=self.store)
        capture(self.cfg, "work", "Suite count: 228 files.",
                kind="event", now=WHEN2, adapter=self.store)
        self.a = entry_digest("Suite count: 222 files.")
        self.b = entry_digest("Suite count: 228 files.")

    def tearDown(self):
        self.tmp.cleanup()

    def test_t_supersede_strength_rejected(self):
        with self.assertRaises(EvidenceError):
            capture(self.cfg, "work", "Replacing the count.",
                    confirms=self.a, strength="SUPERSEDED",
                    adapter=self.store)

    def test_t_supersede_chain(self):
        capture(self.cfg, "work", "Suite count: 231 files.",
                kind="event", adapter=self.store)
        c = entry_digest("Suite count: 231 files.")
        supersede(self.cfg, "work", self.a, self.b, "count moved",
                  adapter=self.store)
        supersede(self.cfg, "work", self.b, c, "count moved again",
                  adapter=self.store)
        log = self.store.read("EVIDENCE.md")
        self.assertEqual(log.count("SUPERSEDED"), 2)
        self.assertIn(f"supersede {self.a} by {self.b}",
                      self.store.read("APPLIED.md"))
        # The chain is visible; the first fact is not revived.
        self.assertEqual(superseded_by(self.cfg, self.a,
                                       adapter=self.store), self.b)
        self.assertEqual(superseded_by(self.cfg, self.b,
                                       adapter=self.store), c)
        self.assertIsNone(self.store.read("RESTORE-log.md"))

    def test_t_supersede_unknown_digest(self):
        with self.assertRaises(EvidenceError):
            supersede(self.cfg, "work", "0" * 64, self.b, "ghost old",
                      adapter=self.store)
        with self.assertRaises(EvidenceError):
            supersede(self.cfg, "work", self.a, "0" * 64, "ghost new",
                      adapter=self.store)
        self.assertIsNone(self.store.read("EVIDENCE.md"))


class RestoreTests(unittest.TestCase):
    """T-RESTORE / T-RESTORE-UNKNOWN-DIGEST / T-RESTORE-TWICE /
    T-RESTORE-SUPERSEDED."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = make_config(self.tmp.name)
        self.store = LocalFilesystemAdapter(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_t_restore(self):
        digest = write_archive(self.store, "work", "Tello plan verified.",
                               stamp(WHEN), kind="state")
        capture(self.cfg, "work", "Seed note.", adapter=self.store)
        new_digest = restore(self.cfg, digest, "state",
                             "misclassified; was live state",
                             adapter=self.store)
        self.assertEqual(new_digest, digest)
        raw = self.store.read("work/raw.md")
        self.assertIn(f"restored-from: {digest}", raw)
        self.assertIn("kind: state", raw)
        log = self.store.read("RESTORE-log.md")
        self.assertIn(f"restore | {digest} | {digest}", log)
        self.assertIn("kind: state", log)
        # The archived copy stays in the archive as history.
        self.assertIsNotNone(
            self.store.read(f"archive/work/{stamp(WHEN)}-{digest}.md"))

    def test_t_restore_unknown_digest(self):
        with self.assertRaises(EvidenceError):
            restore(self.cfg, "f" * 64, "state", "ghost",
                    adapter=self.store)

    def test_t_restore_twice(self):
        digest = write_archive(self.store, "work", "Tello plan verified.",
                               stamp(WHEN), kind="state")
        capture(self.cfg, "work", "Seed note.", adapter=self.store)
        restore(self.cfg, digest, "state", "first restore",
                adapter=self.store)
        with self.assertRaises(EvidenceError):
            restore(self.cfg, digest, "state", "second restore",
                    adapter=self.store)
        # Exactly one restore receipt on record.
        log = self.store.read("RESTORE-log.md")
        self.assertEqual(log.count(f"restore | {digest}"), 1)

    def test_t_restore_superseded(self):
        capture(self.cfg, "work", "Suite count: 222 files.",
                kind="event", now=WHEN, adapter=self.store)
        capture(self.cfg, "work", "Suite count: 228 files.",
                kind="event", now=WHEN2, adapter=self.store)
        a = entry_digest("Suite count: 222 files.")
        b = entry_digest("Suite count: 228 files.")
        supersede(self.cfg, "work", a, b, "count moved",
                  adapter=self.store)
        write_archive(self.store, "work", "Suite count: 222 files.",
                      stamp(WHEN), kind="event", tier="EVENT",
                      reason="SUPERSEDED")
        capture(self.cfg, "work", "Seed note.", adapter=self.store)
        # The reason must name the superseding error.
        with self.assertRaises(EvidenceError):
            restore(self.cfg, a, "state", "changed my mind",
                    adapter=self.store)
        restore(self.cfg, a, "state",
                "the superseding count was wrong; 222 was right",
                adapter=self.store)
        log = self.store.read("RESTORE-log.md")
        self.assertIn(f"restores-superseded: {a}", log)
        # The supersession record stays in EVIDENCE.md as history.
        self.assertIn("SUPERSEDED", self.store.read("EVIDENCE.md"))


if __name__ == "__main__":
    unittest.main()
