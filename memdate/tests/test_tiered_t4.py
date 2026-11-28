"""Tiered decay T4 tests (design v1.2 §7, §9 step T4): the distill()
apply path.

T-FORGED-APPLY, T-REAPPLY, T-FIRST-DREAM-CORPUS, T-REVIVE-LINKED,
T-REVIVE-EVENT.
"""

import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from memdate.adapters import LocalFilesystemAdapter
from memdate.capture import capture
from memdate.config import MemoryConfig
from memdate.distill import DistillError, distill, read_distilled
from memdate.dream import dream, parse_proposal
from memdate.evidence import read_evidence_log, read_restore_log
from memdate.promotion import entry_digest
from tiered_helpers import build_legacy_corpus, tree_digest


def make_config(root, domains=("work", "personal"), **kwargs):
    return MemoryConfig(root=root, domains=domains, **kwargs)


BASE = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)


def day(n):
    return BASE + timedelta(days=n)


class ApplyCase(unittest.TestCase):
    """Scratch store + an output dir outside it for proposals."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = tempfile.TemporaryDirectory()
        self.cfg = make_config(self.tmp.name)
        self.store = LocalFilesystemAdapter(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()
        self.out.cleanup()

    def dream(self, now, **kwargs):
        path = os.path.join(self.out.name, "proposal.md")
        result = dream(self.cfg, path, now=now, adapter=self.store,
                       **kwargs)
        with open(path, encoding="utf-8") as f:
            text = f.read()
        return result, path, text

    def apply(self, digest, path, body="Consolidated.", domain="work",
              now=None):
        return distill(
            self.cfg, domain, body,
            apply_proposal=digest, proposal_path=path,
            adapter=self.store, now=now,
        )

    def cut_digests(self, text):
        return {
            cut["digest"] for cut in parse_proposal(text)["cuts"]
        }

    def archive_paths(self, domain="work"):
        return self.store.list_files(f"archive/{domain}")


class ForgedApplyTests(ApplyCase):
    """T-FORGED-APPLY: a proposal whose evidence cites a digest that
    does not match raw.md is refused whole at apply."""

    def test_t_forged_apply(self):
        capture(self.cfg, "work", "Tello plan verified.", kind="state",
                now=day(0), adapter=self.store)
        fact = entry_digest("Tello plan verified.")
        forged = {
            "fact_digest": fact,
            "strength": "STRONG",
            "cites": "cites: work@2026-11-27T12:00:00+00:00#000000000000",
        }
        result, path, _ = self.dream(day(31), spotted_evidence=[forged])
        with self.assertRaises(DistillError):
            self.apply(result.digest, path, now=day(31))
        # Refused whole: no archive, no evidence record, no
        # APPLIED.md line, and no distilled.md either — the whole
        # distill call is refused.
        self.assertEqual(self.archive_paths(), [])
        self.assertIsNone(self.store.read("EVIDENCE.md"))
        self.assertIsNone(self.store.read("APPLIED.md"))
        self.assertIsNone(self.store.read("work/distilled.md"))


class ReapplyTests(ApplyCase):
    """T-REAPPLY: applying the same proposal digest twice is refused
    with receipt on record — covering the evidence section too, so
    evidence is never double-recorded."""

    def test_t_reapply(self):
        capture(self.cfg, "work", "Tello plan verified.", kind="state",
                now=day(0), adapter=self.store)
        fact = entry_digest("Tello plan verified.")
        capture(self.cfg, "work", "Plan still verified.", now=day(5),
                adapter=self.store)
        citing = entry_digest("Plan still verified.")
        spotted = {
            "fact_digest": fact,
            "strength": "STRONG",
            "cites": f"cites: work@{day(5).isoformat()}#{citing[:12]}",
        }
        result, path, _ = self.dream(day(31), spotted_evidence=[spotted])
        applied = self.apply(result.digest, path, now=day(31))
        self.assertEqual(applied.applied_dream, result.digest)
        self.assertEqual(len(self.archive_paths()), 1)
        applied_text = self.store.read("APPLIED.md")
        self.assertIn(result.digest, applied_text)
        self.assertEqual(len(read_evidence_log(self.cfg, adapter=self.store)), 1)
        fields, _ = read_distilled(self.cfg, "work", adapter=self.store)
        self.assertEqual(fields.get("applied_dream"), result.digest)

        # Second apply of the same digest: refused, receipt on
        # record, evidence never double-recorded, archive untouched.
        with self.assertRaises(DistillError):
            self.apply(result.digest, path, body="Consolidated again.",
                       now=day(32))
        self.assertEqual(len(read_evidence_log(self.cfg, adapter=self.store)), 1)
        self.assertEqual(
            self.store.read("APPLIED.md").count("apply |"), 1
        )
        self.assertEqual(len(self.archive_paths()), 1)


class FirstDreamCorpusTests(unittest.TestCase):
    """T-FIRST-DREAM-CORPUS: corpus-level, read-only — dream() over
    the 373-line legacy-shaped corpus proposes zero cuts."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = tempfile.TemporaryDirectory()
        self.cfg = make_config(
            self.tmp.name,
            domains=("personal", "people", "projects", "money", "health",
                     "home", "reference"),
        )
        self.store = LocalFilesystemAdapter(self.tmp.name)
        self.captured = build_legacy_corpus(self.cfg, self.store)

    def tearDown(self):
        self.tmp.cleanup()
        self.out.cleanup()

    def test_t_first_dream_corpus(self):
        before = tree_digest(self.tmp.name)
        path = os.path.join(self.out.name, "proposal.md")
        result = dream(self.cfg, path, now=BASE, adapter=self.store)
        with open(path, encoding="utf-8") as f:
            text = f.read()
        after = tree_digest(self.tmp.name)
        # The store is untouched by the dream (read-only).
        self.assertEqual(before, after)
        proposal = parse_proposal(text)
        # Zero cuts among the 373 imported unknown lines.
        self.assertEqual(proposal["cuts"], [])
        # Projects is NOT over budget at the adopted line_budget=250:
        # 225 content lines, 25 lines of headroom.
        self.assertIn(
            "projects: 225 lines / budget 250 (25 headroom)", text
        )
        # A non-empty UNCLASSIFIED worklist (all 373 unknowns).
        unclassified = [
            line for line in proposal["unclassified"]
            if line.startswith("- ")
        ]
        self.assertEqual(len(unclassified), 373)
        # None of the 55 measured facts appears in the cuts.
        measured = {digest for _, digest in self.captured[:55]}
        self.assertEqual(
            measured & {c["digest"] for c in proposal["cuts"]}, set()
        )


class ReviveLinkedTests(ApplyCase):
    """T-REVIVE-LINKED: an archived STATE fact with a later STRONG
    capture WITHOUT revives: stays archived (the evidence is
    recorded); WITH revives=<digest> + kind="state" it is live again
    with the linkage verified."""

    def _archive_state_fact(self):
        capture(self.cfg, "work", "Tello plan verified.", kind="state",
                now=day(0), adapter=self.store)
        fact = entry_digest("Tello plan verified.")
        result, path, _ = self.dream(day(31))
        self.apply(result.digest, path, now=day(31))
        self.assertEqual(len(self.archive_paths()), 1)
        return fact

    def test_t_revive_linked(self):
        fact = self._archive_state_fact()
        # WITHOUT revives: a later STRONG capture records evidence
        # and the fact stays archived.
        capture(self.cfg, "work", "Tello plan verified again.",
                confirms=fact, strength="STRONG", now=day(40),
                adapter=self.store)
        records = read_evidence_log(self.cfg, adapter=self.store)
        self.assertTrue(
            any(r.fact_digest == fact and r.strength == "STRONG"
                for r in records)
        )
        self.assertEqual(len(self.archive_paths()), 1)
        _, _, text = self.dream(day(41))
        self.assertNotIn(fact, self.cut_digests(text))
        # The mention is visible in the next proposal's kind-review:.
        kind_review = parse_proposal(text)["kind_review"]
        self.assertTrue(
            any(fact[:12] in line for line in kind_review),
            f"archived fact {fact[:12]} not in kind-review: {kind_review}",
        )
        # WITH revives: live again, linkage verified.
        revived = capture(
            self.cfg, "work", "Tello plan verified, revived.",
            revives=fact, kind="state", now=day(42), adapter=self.store,
        )
        raw = self.store.read("work/raw.md")
        self.assertIn(f"revives: {fact}", raw)
        self.assertIn("kind: state", raw)
        rows = read_restore_log(self.cfg, adapter=self.store)
        self.assertTrue(
            any(row["action"] == "revive"
                and row["archive_digest"] == fact
                and row["new_digest"] == revived.digest
                for row in rows)
        )
        # The archived copy stays in the archive as history; the
        # revived fact is live with a fresh clock.
        self.assertEqual(len(self.archive_paths()), 1)
        _, _, text = self.dream(day(43))
        self.assertNotIn(revived.digest, self.cut_digests(text))
        self.assertNotIn(fact, self.cut_digests(text))


class ReviveEventTests(ApplyCase):
    """T-REVIVE-EVENT: an archived EVENT fact with a later mention
    without revives: is a new fact with its own digest; with
    revives: + kind="state" it revives as reclassified state."""

    def _archive_event_fact(self):
        capture(self.cfg, "work", "H7 batch closed.", kind="event",
                now=day(0), adapter=self.store)
        fact = entry_digest("H7 batch closed.")
        result, path, _ = self.dream(day(31))
        self.apply(result.digest, path, now=day(31))
        self.assertEqual(len(self.archive_paths()), 1)
        return fact

    def test_t_revive_event(self):
        fact = self._archive_event_fact()
        # WITHOUT revives: a later mention is a new fact with its own
        # digest; the archived event stays archived.
        capture(self.cfg, "work", "H7 batch closed again.", now=day(40),
                adapter=self.store)
        new_fact = entry_digest("H7 batch closed again.")
        self.assertNotEqual(new_fact, fact)
        self.assertEqual(len(self.archive_paths()), 1)
        _, _, text = self.dream(day(41))
        self.assertNotIn(fact, self.cut_digests(text))
        self.assertNotIn(new_fact, self.cut_digests(text))
        # WITH revives: revives as reclassified state.
        revived = capture(
            self.cfg, "work", "H7 batch re-run, same scope.",
            revives=fact, kind="state", now=day(42), adapter=self.store,
        )
        raw = self.store.read("work/raw.md")
        self.assertIn(f"revives: {fact}", raw)
        self.assertIn("kind: state", raw)
        rows = read_restore_log(self.cfg, adapter=self.store)
        self.assertTrue(
            any(row["action"] == "revive"
                and row["archive_digest"] == fact
                and row["new_digest"] == revived.digest
                for row in rows)
        )
        self.assertEqual(len(self.archive_paths()), 1)
        _, _, text = self.dream(day(43))
        self.assertNotIn(revived.digest, self.cut_digests(text))
        self.assertNotIn(fact, self.cut_digests(text))


if __name__ == "__main__":
    unittest.main()
