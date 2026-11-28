"""Tests for P1 (step 1): provenance tags and the promotion lint."""

import tempfile
import unittest
from datetime import datetime, timezone

from memdate.adapters import LocalFilesystemAdapter
from memdate.capture import CaptureError, Provenance, capture, stamp
from memdate.config import MemoryConfig
from memdate.distill import distill
from memdate.drop import ensure_layout, sweep_new
from memdate.promotion import (
    PromotionError,
    entry_digest,
    parse_citations,
    parse_raw_entries,
    verify_promotion,
)


def make_config(root):
    return MemoryConfig(root=root, domains=("work", "personal"))


WHEN = datetime(2026, 11, 28, 5, 30, tzinfo=timezone.utc)
WHEN2 = datetime(2026, 11, 28, 5, 31, tzinfo=timezone.utc)


def citation(domain, text, when):
    """Build a valid citation for ``text`` captured at ``when``."""
    return (
        f"cites: {domain}@{stamp(when)}#{entry_digest(text)[:12]}"
    )


class CaptureProvenanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = make_config(self.tmp.name)
        self.store = LocalFilesystemAdapter(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_said_header_round_trip(self):
        result = capture(self.cfg, "work", "My own words.",
                         provenance=Provenance.SAID, now=WHEN,
                         adapter=self.store)
        self.assertEqual(result.provenance, "SAID")
        self.assertIn("provenance: SAID", self.store.read("work/raw.md"))
        self.assertIn("2026-11-28T05:30:00+00:00", self.store.read("work/raw.md"))

    def test_default_is_observed_never_said(self):
        result = capture(self.cfg, "work", "Observed note.", now=WHEN,
                         adapter=self.store)
        self.assertEqual(result.provenance, "OBSERVED")
        raw = self.store.read("work/raw.md")
        self.assertIn("provenance: OBSERVED", raw)
        self.assertNotIn("provenance: SAID", raw)

    def test_provenance_string_accepted_case_insensitively(self):
        result = capture(self.cfg, "work", "Said it.", provenance="said",
                         adapter=self.store)
        self.assertEqual(result.provenance, "SAID")
        self.assertIn("provenance: SAID", self.store.read("work/raw.md"))

    def test_unknown_provenance_rejected(self):
        with self.assertRaises(CaptureError):
            capture(self.cfg, "work", "A note.", provenance="MAYBE",
                    adapter=self.store)
        self.assertIsNone(self.store.read("work/raw.md"))

    def test_provenance_stamped_with_source_and_bypass(self):
        result = capture(self.cfg, "work", "Overall, fine.",
                         provenance="PASTED", source="export",
                         force=True, adapter=self.store)
        header = self.store.read("work/raw.md").splitlines()[0]
        self.assertIn("source: export", header)
        self.assertIn("provenance: PASTED", header)
        self.assertIn("interpretation-check bypassed", header)
        self.assertEqual(result.provenance, "PASTED")


class PromotionLintTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = make_config(self.tmp.name)
        self.store = LocalFilesystemAdapter(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _said(self, domain="personal", text="I rule this.", when=WHEN):
        capture(self.cfg, domain, text, provenance="SAID", now=when,
                adapter=self.store)
        return citation(domain, text, when)

    def test_valid_said_citation_passes(self):
        cit = self._said()
        verified = verify_promotion(self.cfg, f"Standing rule. {cit}",
                                    adapter=self.store)
        self.assertEqual(len(verified), 1)
        self.assertEqual(verified[0].provenance, Provenance.SAID)
        self.assertEqual(verified[0].domain, "personal")

    def test_valid_said_citation_passes_distill(self):
        cit = self._said()
        # Cross-domain: the rule lives in work, the SAID capture in personal.
        capture(self.cfg, "work", "Seed note.", adapter=self.store)
        result = distill(self.cfg, "work", f"Rule stands. {cit}",
                         adapter=self.store)
        self.assertEqual(result.domain, "work")

    def test_forged_citation_refused(self):
        cit = self._said()
        forged = cit[:-1] + ("0" if cit[-1] != "0" else "1")
        self.assertNotEqual(forged, cit)
        with self.assertRaises(PromotionError) as ctx:
            verify_promotion(self.cfg, f"Rule. {forged}", adapter=self.store)
        self.assertIn("digest mismatch", str(ctx.exception).lower())

    def test_forged_citation_refuses_distill_run(self):
        cit = self._said()
        forged = cit[:-1] + ("0" if cit[-1] != "0" else "1")
        capture(self.cfg, "work", "Seed note.", adapter=self.store)
        with self.assertRaises(PromotionError):
            distill(self.cfg, "work", f"Rule. {forged}", adapter=self.store)
        self.assertIsNone(self.store.read("work/distilled.md"))

    def test_citation_to_other_body_is_forged(self):
        # Cite entry A's timestamp with entry B's digest.
        self._said(text="First words.", when=WHEN)
        capture(self.cfg, "personal", "Second words.", provenance="SAID",
                now=WHEN2, adapter=self.store)
        wrong = (
            f"cites: personal@{stamp(WHEN)}#"
            f"{entry_digest('Second words.')[:12]}"
        )
        with self.assertRaises(PromotionError) as ctx:
            verify_promotion(self.cfg, f"Rule. {wrong}", adapter=self.store)
        self.assertIn("digest mismatch", str(ctx.exception).lower())

    def test_missing_citation_refused(self):
        # No capture exists at this timestamp at all.
        ghost = (
            f"cites: personal@{stamp(WHEN)}#"
            f"{entry_digest('Never captured.')[:12]}"
        )
        with self.assertRaises(PromotionError) as ctx:
            verify_promotion(self.cfg, f"Rule. {ghost}", adapter=self.store)
        self.assertIn("missing", str(ctx.exception).lower())

    def test_missing_domain_raw_refused(self):
        ghost = (
            f"cites: work@{stamp(WHEN)}#"
            f"{entry_digest('Never captured.')[:12]}"
        )
        with self.assertRaises(PromotionError) as ctx:
            verify_promotion(self.cfg, f"Rule. {ghost}", adapter=self.store)
        self.assertIn("missing", str(ctx.exception).lower())

    def test_pasted_citation_refused(self):
        capture(self.cfg, "personal", "Pasted words.", provenance="PASTED",
                now=WHEN, adapter=self.store)
        cit = citation("personal", "Pasted words.", WHEN)
        with self.assertRaises(PromotionError) as ctx:
            verify_promotion(self.cfg, f"Rule. {cit}", adapter=self.store)
        self.assertIn("not SAID", str(ctx.exception))

    def test_observed_citation_refused(self):
        capture(self.cfg, "personal", "Observed words.", now=WHEN,
                adapter=self.store)
        cit = citation("personal", "Observed words.", WHEN)
        with self.assertRaises(PromotionError) as ctx:
            verify_promotion(self.cfg, f"Rule. {cit}", adapter=self.store)
        self.assertIn("OBSERVED", str(ctx.exception))

    def test_unstamped_pre_v2_entry_refused(self):
        # An entry written before v2 carries no provenance stamp:
        # it reads as OBSERVED and can never carry a rule.
        self.store.write(
            "personal/raw.md",
            "## 2026-09-24T18:00:00+00:00\n\nOld words.\n\n",
        )
        cit = citation("personal", "Old words.",
                       datetime(2026, 9, 24, 18, 0, tzinfo=timezone.utc))
        with self.assertRaises(PromotionError) as ctx:
            verify_promotion(self.cfg, f"Rule. {cit}", adapter=self.store)
        self.assertIn("OBSERVED", str(ctx.exception))

    def test_unknown_domain_citation_refused(self):
        bad = (
            f"cites: fhk@{stamp(WHEN)}#"
            f"{entry_digest('Some words.')[:12]}"
        )
        with self.assertRaises(PromotionError) as ctx:
            verify_promotion(self.cfg, f"Rule. {bad}", adapter=self.store)
        self.assertIn("unknown domain", str(ctx.exception).lower())

    def test_body_without_citations_passes_vacuously(self):
        self.assertEqual(
            verify_promotion(self.cfg, "Plain synthesis, no claims.",
                             adapter=self.store),
            [],
        )

    def test_distill_without_citations_still_works(self):
        capture(self.cfg, "work", "Seed note.", adapter=self.store)
        result = distill(self.cfg, "work", "Plain synthesis, no claims.",
                         adapter=self.store)
        self.assertEqual(result.domain, "work")

    def test_parse_citations_finds_each_claim(self):
        cit1 = self._said(text="First.", when=WHEN)
        cit2 = self._said(text="Second.", when=WHEN2)
        found = parse_citations(f"Rule one. {cit1}\nRule two. {cit2}")
        self.assertEqual(len(found), 2)
        self.assertEqual(found[0].timestamp, stamp(WHEN))
        self.assertEqual(found[1].timestamp, stamp(WHEN2))

    def test_parse_raw_entries_reads_provenance(self):
        capture(self.cfg, "personal", "Said it.", provenance="SAID",
                now=WHEN, adapter=self.store)
        capture(self.cfg, "personal", "Pasted it.", provenance="PASTED",
                now=WHEN2, adapter=self.store)
        entries = parse_raw_entries(self.store.read("personal/raw.md"))
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0].provenance, Provenance.SAID)
        self.assertEqual(entries[0].body, "Said it.")
        self.assertEqual(entries[1].provenance, Provenance.PASTED)
        self.assertEqual(entries[1].body, "Pasted it.")


class SweepProvenanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = make_config(self.tmp.name)
        self.store = LocalFilesystemAdapter(self.tmp.name)
        ensure_layout(self.cfg, adapter=self.store)

    def tearDown(self):
        self.tmp.cleanup()

    def _drop(self, filename, text):
        self.store.write(f"DROP/NEW/{filename}", text)

    def test_sweep_default_is_pasted_not_said(self):
        self._drop("note.md", "domain: work\n\nFixed the flaky test.")
        results = sweep_new(self.cfg, adapter=self.store)
        self.assertEqual(results[0].outcome, "captured")
        raw = self.store.read("work/raw.md")
        self.assertIn("provenance: PASTED", raw)
        self.assertNotIn("provenance: SAID", raw)

    def test_sweep_explicit_provenance_honored(self):
        self._drop("note.md", "domain: work\n\nMy own words.")
        results = sweep_new(self.cfg, provenance="SAID", adapter=self.store)
        self.assertEqual(results[0].outcome, "captured")
        self.assertIn("provenance: SAID", self.store.read("work/raw.md"))

    def test_sweep_default_never_produces_said(self):
        # The design's test: sweep with no provenance argument must not
        # produce SAID — across a mixed batch, not just one file.
        self._drop("a.md", "domain: work\n\nFirst note.")
        self._drop("b.md", "domain: personal\n\nSecond note.")
        sweep_new(self.cfg, adapter=self.store)
        for domain in ("work", "personal"):
            self.assertNotIn("provenance: SAID",
                             self.store.read(f"{domain}/raw.md"))


if __name__ == "__main__":
    unittest.main()
