"""Tiered decay T3 tests (design v1.2 §7, §9 step T3): dream() tiers.

T-KIND-CONTRADICTION, T-UNKNOWN-NEVER, T-UNKNOWN-OPTIN, T-47-NO-ARCHIVE,
T-STATE-30, T-STATE-WEAK-NO-COVER, T-STATE-7, T-EVENT-INTERIM,
T-EVENT-CANDIDATE-NOT-SET, T-STANDING, T-PINNED, T-PROPOSAL-TIER-LABEL,
T-BUDGET-NO-OVERRIDE, T-DREAM-BYTE-IDENTITY, T-LEGACY-UNKNOWN-AGING,
T-SUPERSEDED, T-RECLASSIFY-KEEPS-LAST-CONFIRMED.

T-SUPERSEDED and T-RECLASSIFY-KEEPS-LAST-CONFIRMED are filed here
rather than under T2 (§9): their full assertions need dream().
"""

import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from memdate import frontmatter as fm
from memdate.adapters import LocalFilesystemAdapter
from memdate.capture import capture, stamp
from memdate.config import ConfigError, MemoryConfig
from memdate.dream import dream, parse_proposal
from memdate.evidence import (
    defer_kind,
    kind_pass_complete,
    record_kind_pass_complete,
    set_kind,
    set_unknown_clock,
    supersede,
)
from memdate.promotion import entry_digest
from tiered_helpers import build_legacy_corpus, tree_digest


def make_config(root, domains=("work", "personal"), **kwargs):
    return MemoryConfig(root=root, domains=domains, **kwargs)


BASE = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)


def day(n):
    return BASE + timedelta(days=n)


class DreamCase(unittest.TestCase):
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
        return result, text

    def cut_digests(self, text):
        return {
            cut["digest"] for cut in parse_proposal(text)["cuts"]
        }


class KindContradictionTests(DreamCase):
    """T-KIND-CONTRADICTION: the test that catches a mis-kinded fact."""

    def test_t_kind_contradiction(self):
        fact = capture(self.cfg, "work", "H7 batch closed, 27 built, 3 refuted.",
                       kind="event", now=day(0), adapter=self.store)
        digest = entry_digest("H7 batch closed, 27 built, 3 refuted.")
        capture(self.cfg, "work", "H7 batch verified closed.",
                confirms=digest, strength="STRONG", now=day(5),
                adapter=self.store)
        # Day 40: 35 days past last_confirmed — without the §2.5
        # suspension the fact would be proposed (35 > interim 30).
        # With it, the fact is NOT proposed and IS kind-reviewed.
        result, text = self.dream(day(40))
        self.assertNotIn(digest, self.cut_digests(text))
        proposal = parse_proposal(text)
        kr = "\n".join(proposal["kind_review"])
        self.assertIn(digest[:12], kr)
        self.assertIn("reclassify via set_kind()", kr)
        # And the suspension is indefinite, not a 30-day delay: at
        # day 100 the contradiction still holds it out.
        result, text = self.dream(day(100))
        self.assertNotIn(digest, self.cut_digests(text))


class UnknownTests(DreamCase):
    """T-UNKNOWN-NEVER / T-UNKNOWN-OPTIN / T-47-NO-ARCHIVE."""

    def test_t_unknown_never(self):
        capture(self.cfg, "work", "An unkinded fact.", now=day(0),
                adapter=self.store)
        digest = entry_digest("An unkinded fact.")
        _, text = self.dream(day(365))
        self.assertNotIn(digest, self.cut_digests(text))

    def test_t_unknown_optin(self):
        capture(self.cfg, "work", "First unknown.", now=day(0),
                adapter=self.store)
        capture(self.cfg, "work", "Second unknown.", now=day(0),
                adapter=self.store)
        d1 = entry_digest("First unknown.")
        d2 = entry_digest("Second unknown.")
        # Without a kind-pass-complete receipt the opt-in is refused.
        with self.assertRaises(ConfigError):
            set_unknown_clock(self.cfg, "state", adapter=self.store)
        # Before the pass, neither fact is proposed at day 31.
        _, text = self.dream(day(31))
        self.assertNotIn(d1, self.cut_digests(text))
        self.assertNotIn(d2, self.cut_digests(text))
        # Kind one, defer the other, receipt, opt-in: the deferred
        # unknown ages on the state clock.
        set_kind(self.cfg, "work", d1, "state", "live", adapter=self.store)
        defer_kind(self.cfg, "work", d2, "ambiguous wording",
                   adapter=self.store)
        record_kind_pass_complete(self.cfg, adapter=self.store)
        self.assertTrue(kind_pass_complete(self.cfg, adapter=self.store))
        set_unknown_clock(self.cfg, "state", adapter=self.store)
        result, text = self.dream(day(31))
        cuts = {c["digest"]: c for c in parse_proposal(text)["cuts"]}
        self.assertIn(d2, cuts)
        self.assertEqual(cuts[d2]["tier"], "UNKNOWN")
        self.assertEqual(cuts[d2]["clock"], "state 30")

    def test_t_47_no_archive(self):
        # Shaped like #47: dated 2026-11-26, kind unknown, no evidence.
        capture(self.cfg, "work",
                "Dreaming memory system ADOPTED and DESIGNED on memdate; "
                "build prepared, not started.",
                now=datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc),
                adapter=self.store)
        digest = entry_digest(
            "Dreaming memory system ADOPTED and DESIGNED on memdate; "
            "build prepared, not started.")
        _, text = self.dream(datetime(2026, 12, 27, 12, 0,
                                      tzinfo=timezone.utc))
        self.assertNotIn(digest, self.cut_digests(text))
        # Even with unknown_clock set directly on the config (bypassing
        # the setter), dream() refuses without the receipt — the
        # independent dream-side check.
        self.cfg.unknown_clock = "state"
        _, text = self.dream(datetime(2026, 12, 27, 12, 0,
                                      tzinfo=timezone.utc))
        self.assertNotIn(digest, self.cut_digests(text))


class ClockTests(DreamCase):
    """T-STATE-30 / T-STATE-WEAK-NO-COVER / T-STATE-7 / T-EVENT-INTERIM /
    T-EVENT-CANDIDATE-NOT-SET."""

    def test_t_state_30(self):
        capture(self.cfg, "work", "Tello plan verified.", kind="state",
                now=day(0), adapter=self.store)
        digest = entry_digest("Tello plan verified.")
        _, text = self.dream(day(29))
        self.assertNotIn(digest, self.cut_digests(text))
        result, text = self.dream(day(31))
        cuts = {c["digest"]: c for c in parse_proposal(text)["cuts"]}
        self.assertIn(digest, cuts)
        self.assertEqual(cuts[digest]["reason"], "AGED_OUT")
        self.assertEqual(cuts[digest]["clock"], "state 30")

    def test_t_state_weak_no_cover(self):
        capture(self.cfg, "work", "Tello plan verified.", kind="state",
                now=day(0), adapter=self.store)
        digest = entry_digest("Tello plan verified.")
        capture(self.cfg, "work", "Saw the plan mentioned.",
                confirms=digest, strength="WEAK", now=day(29),
                adapter=self.store)
        # Weak evidence does not reset the clock: still proposed at 31.
        result, text = self.dream(day(31))
        cuts = {c["digest"]: c for c in parse_proposal(text)["cuts"]}
        self.assertIn(digest, cuts)
        # ...and the proposal lists the sighting as seen-not-confirmed.
        self.assertIn("seen_not_confirmed:", text)
        self.assertIn("WEAK", text)

    def test_t_state_7(self):
        capture(self.cfg, "work", "Tello plan verified.", kind="state",
                now=day(0), adapter=self.store)
        digest = entry_digest("Tello plan verified.")
        _, text = self.dream(day(8))
        self.assertNotIn(digest, self.cut_digests(text))

    def test_t_event_interim(self):
        capture(self.cfg, "work", "H7 batch closed.", kind="event",
                now=day(0), adapter=self.store)
        digest = entry_digest("H7 batch closed.")
        _, text = self.dream(day(8))
        self.assertNotIn(digest, self.cut_digests(text))
        result, text = self.dream(day(31))
        cuts = {c["digest"]: c for c in parse_proposal(text)["cuts"]}
        self.assertIn(digest, cuts)
        # The interim is labeled in the per-cut record, never silent.
        self.assertEqual(cuts[digest]["clock"], "state (interim) 30")

    def test_t_event_candidate_not_set(self):
        # The store config has no decay_days_event key.
        self.assertFalse(hasattr(self.cfg, "decay_days_event"))
        capture(self.cfg, "work", "H7 batch closed.", kind="event",
                now=day(0), adapter=self.store)
        _, text = self.dream(day(31))
        self.assertIn(
            "event clock: INTERIM = state clock; candidate 7 days "
            "awaits re-run measurement",
            text,
        )


class StandingPinnedTests(DreamCase):
    """T-STANDING / T-PINNED."""

    def test_t_standing(self):
        capture(self.cfg, "work", "Chill over correctitude.",
                kind="standing", now=day(0), adapter=self.store)
        capture(self.cfg, "work", "Nanny died 2005.", kind="standing",
                now=day(0), adapter=self.store)
        _, text = self.dream(day(365))
        cuts = self.cut_digests(text)
        self.assertNotIn(entry_digest("Chill over correctitude."), cuts)
        self.assertNotIn(entry_digest("Nanny died 2005."), cuts)

    def test_t_pinned(self):
        capture(self.cfg, "work", "Tello plan verified.", kind="state",
                now=day(0), adapter=self.store)
        digest = entry_digest("Tello plan verified.")
        fields = {
            "artifact": "memdate-pinned",
            "date": stamp(day(0)),
            "protocol": "memdate/2.0.0",
            "pinned_by": "operator",
        }
        body = (
            f"- work@{stamp(day(0))}#{digest[:12]} — must never decay\n"
        )
        self.store.write("PINNED.md", fm.render(fields) + body)
        _, text = self.dream(day(365))
        self.assertNotIn(digest, self.cut_digests(text))


class ProposalLabelTests(DreamCase):
    """T-PROPOSAL-TIER-LABEL / T-BUDGET-NO-OVERRIDE."""

    def test_t_proposal_tier_label(self):
        capture(self.cfg, "work", "Tello plan verified.", kind="state",
                now=day(0), adapter=self.store)
        _, text = self.dream(day(31))
        proposal = parse_proposal(text)
        self.assertEqual(len(proposal["cuts"]), 1)
        cut = proposal["cuts"][0]
        for required in ("tier", "kind", "last_confirmed", "clock"):
            self.assertIn(required, cut)
            self.assertTrue(cut[required])
        # A proposal with a cut missing its tier label fails validation.
        bad = text.replace("tier: STATE\n", "", 1)
        with self.assertRaises(ValueError):
            parse_proposal(bad)

    def test_t_budget_no_override(self):
        for i in range(251):
            capture(self.cfg, "work", f"Unknown fact {i}.",
                    now=day(0), adapter=self.store)
        result, text = self.dream(day(0))
        proposal = parse_proposal(text)
        self.assertEqual(proposal["cuts"], [])
        self.assertTrue(result.over_budget)
        self.assertIn("OVER BUDGET by 1", text)
        held = [line for line in proposal["held"] if line.startswith("- ")]
        self.assertEqual(len(held), 251)


class DreamByteIdentityTests(DreamCase):
    """T-DREAM-BYTE-IDENTITY."""

    def test_t_dream_byte_identity(self):
        fact = capture(self.cfg, "work", "Tello plan verified.",
                       kind="state", now=day(0), adapter=self.store)
        digest = entry_digest("Tello plan verified.")
        capture(self.cfg, "work", "Plan still verified.",
                confirms=digest, strength="STRONG", now=day(5),
                adapter=self.store)
        # KIND-log + EVIDENCE.md + a RESTORE-log entry all exist:
        # the fact is confirmed, and a hand-written archive is
        # restored (T2's restore path).
        from memdate.evidence import restore as _restore

        self.store.write(
            f"archive/work/{stamp(day(0))}-{digest}.md",
            fm.render({
                "artifact": "memdate-archive",
                "domain": "work",
                "timestamp": stamp(day(0)),
                "digest": digest,
                "tier": "STATE",
                "kind": "state",
                "clock": "state 30",
                "last_confirmed": "2026-11-26",
                "reason": "AGED_OUT",
                "proposal": "0" * 64,
                "provenance": "OBSERVED",
            }) + "Tello plan verified.\n",
        )
        _restore(self.cfg, digest, "state", "was live state",
                 adapter=self.store)
        before = tree_digest(self.tmp.name)
        _, text = self.dream(day(10))
        after = tree_digest(self.tmp.name)
        self.assertEqual(before, after)


class LegacyCorpusTests(unittest.TestCase):
    """T-LEGACY-UNKNOWN-AGING — the 373-line legacy-shaped corpus."""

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

    def _dream(self, now):
        path = os.path.join(self.out.name, "proposal.md")
        result = dream(self.cfg, path, now=now, adapter=self.store)
        with open(path, encoding="utf-8") as f:
            return result, f.read()

    def test_t_legacy_unknown_aging(self):
        # After 365 days, zero of the 373 unknown lines are proposed.
        _, text = self._dream(datetime(2027, 11, 28, 12, 0,
                                       tzinfo=timezone.utc))
        self.assertEqual(parse_proposal(text)["cuts"], [])
        # Kind pass: kind a sample (5 state, 5 event), defer the rest.
        sample = self.captured[:10]
        for domain, digest in sample[:5]:
            set_kind(self.cfg, domain, digest, "state", "live",
                     adapter=self.store)
        for domain, digest in sample[5:]:
            set_kind(self.cfg, domain, digest, "event", "done",
                     adapter=self.store)
        for domain, digest in self.captured[10:]:
            defer_kind(self.cfg, domain, digest, "deferred in bulk",
                       adapter=self.store)
        record_kind_pass_complete(self.cfg, adapter=self.store)
        self.assertTrue(kind_pass_complete(self.cfg, adapter=self.store))
        set_unknown_clock(self.cfg, "state", adapter=self.store)
        # After the pass + opt-in, the deferred unknowns age on the
        # state clock — and the kinded sample too.
        result, text = self._dream(datetime(2027, 11, 28, 12, 0,
                                            tzinfo=timezone.utc))
        cuts = {c["digest"] for c in parse_proposal(text)["cuts"]}
        self.assertEqual(len(cuts), 373)
        self.assertEqual(
            cuts, {digest for _, digest in self.captured})


class SupersedeReclassifyTests(DreamCase):
    """T-SUPERSEDED / T-RECLASSIFY-KEEPS-LAST-CONFIRMED (filed under T3:
    their full assertions need dream())."""

    def test_t_superseded(self):
        capture(self.cfg, "work", "Suite count: 222 files.", kind="event",
                now=day(0), adapter=self.store)
        capture(self.cfg, "work", "Suite count: 228 files.", kind="event",
                now=day(1), adapter=self.store)
        a = entry_digest("Suite count: 222 files.")
        b = entry_digest("Suite count: 228 files.")
        supersede(self.cfg, "work", a, b, "count moved",
                  adapter=self.store)
        # One day old — far under any clock — yet proposed, reason
        # SUPERSEDED, with the superseding digest in the record.
        result, text = self.dream(day(1))
        cuts = {c["digest"]: c for c in parse_proposal(text)["cuts"]}
        self.assertIn(a, cuts)
        self.assertEqual(cuts[a]["reason"], "SUPERSEDED")
        self.assertEqual(cuts[a]["superseding"], b)

    def test_t_reclassify_keeps_last_confirmed(self):
        capture(self.cfg, "work", "H7 batch closed.", kind="event",
                now=day(0), adapter=self.store)
        digest = entry_digest("H7 batch closed.")
        capture(self.cfg, "work", "H7 batch verified closed.",
                confirms=digest, strength="STRONG", now=day(5),
                adapter=self.store)
        set_kind(self.cfg, "work", digest, "state", "was live",
                 adapter=self.store)
        # Reclassified event -> state: last_confirmed stays day 5, so
        # it ages under the state clock from day 5 — not proposed at
        # day 8 (8 - 5 = 3), proposed at day 36 (36 - 5 = 31).
        _, text = self.dream(day(8))
        self.assertNotIn(digest, self.cut_digests(text))
        _, text = self.dream(day(36))
        self.assertIn(digest, self.cut_digests(text))


if __name__ == "__main__":
    unittest.main()
