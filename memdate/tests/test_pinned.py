"""Step 3 tests (design P2): PINNED.md + pin log + validation.

- PINNED.md frontmatter validation (valid passes, invalid refused).
- pin/unpin round-trip with the log appended.
- PINNED.md regenerated from the log (overwriting it loses
  nothing, because the log is the record).
- A PINNED entry is never proposed by dream() — including one that
  would otherwise be archivable on its tier clock (superseded) —
  and unpin then allows the normal tier rules to apply.
- The pin list holds memory; the hard lines (gates) are not
  pin-list entries and are never added by these tests.
"""

import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from memdate import frontmatter as fm
from memdate.adapters import LocalFilesystemAdapter
from memdate.capture import capture, stamp
from memdate.config import MemoryConfig
from memdate.dream import dream, parse_proposal
from memdate.evidence import supersede
from memdate.pinned import (
    PINNED_ARTIFACT,
    PinEntry,
    PinnedError,
    is_pinned,
    pin,
    pinned_digests,
    read_pin_log,
    read_pinned,
    regenerate_pinned,
    unpin,
)
from memdate.promotion import entry_digest


def make_config(root, domains=("work", "personal"), **kwargs):
    return MemoryConfig(root=root, domains=domains, **kwargs)


BASE = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)


def day(n):
    return BASE + timedelta(days=n)


class PinCase(unittest.TestCase):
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

    def capture_state(self, body, n=0):
        result = capture(self.cfg, "work", body, kind="state",
                         now=day(n), adapter=self.store)
        return result.digest


class FrontmatterTests(PinCase):
    """PINNED.md frontmatter validation: valid passes, invalid refused."""

    def test_pin_writes_valid_pinned_md(self):
        digest = self.capture_state("Tello plan verified.")
        entry = pin(self.cfg, "work", digest, "must never decay",
                    now=day(0), adapter=self.store)
        self.assertIsInstance(entry, PinEntry)
        self.assertEqual(entry.domain, "work")
        self.assertEqual(entry.digest, digest[:12])
        self.assertEqual(entry.reason, "must never decay")
        text = self.store.read("PINNED.md")
        fields, body = fm.split(text)
        fm.require(fields, "artifact", "date", "protocol", "pinned_by",
                   what="PINNED.md")
        self.assertEqual(fields["artifact"], PINNED_ARTIFACT)
        self.assertIn(
            f"- work@{stamp(day(0))}#{digest[:12]} — must never decay",
            body,
        )
        # The validated reader agrees with what pin() wrote.
        self.assertEqual(read_pinned(self.cfg, adapter=self.store),
                         [entry])
        self.assertEqual(pinned_digests(self.cfg, adapter=self.store),
                         {digest[:12]})
        self.assertTrue(is_pinned(self.cfg, "work", digest,
                                  adapter=self.store))

    def test_frontmatter_missing_block_refused(self):
        self.store.write("PINNED.md", "- work@2026-11-26T12:00:00+00:00#abcdef012345 — x\n")
        with self.assertRaises(fm.FrontmatterError):
            read_pinned(self.cfg, adapter=self.store)

    def test_frontmatter_missing_key_refused(self):
        fields = {
            "artifact": PINNED_ARTIFACT,
            "date": stamp(day(0)),
            "protocol": "memdate/2.0.0",
            # "pinned_by" omitted
        }
        self.store.write("PINNED.md", fm.render(fields))
        with self.assertRaises(fm.FrontmatterError):
            read_pinned(self.cfg, adapter=self.store)

    def test_frontmatter_wrong_artifact_refused(self):
        fields = {
            "artifact": "memdate-distilled",
            "date": stamp(day(0)),
            "protocol": "memdate/2.0.0",
            "pinned_by": "operator",
        }
        self.store.write("PINNED.md", fm.render(fields))
        with self.assertRaises(PinnedError):
            read_pinned(self.cfg, adapter=self.store)

    def test_entry_line_malformed_refused(self):
        fields = {
            "artifact": PINNED_ARTIFACT,
            "date": stamp(day(0)),
            "protocol": "memdate/2.0.0",
            "pinned_by": "operator",
        }
        body = "- garbage line with no coordinate\n"
        self.store.write("PINNED.md", fm.render(fields) + body)
        with self.assertRaises(PinnedError):
            read_pinned(self.cfg, adapter=self.store)

    def test_entry_line_without_reason_refused(self):
        fields = {
            "artifact": PINNED_ARTIFACT,
            "date": stamp(day(0)),
            "protocol": "memdate/2.0.0",
            "pinned_by": "operator",
        }
        body = "- work@2026-11-26T12:00:00+00:00#abcdef012345\n"
        self.store.write("PINNED.md", fm.render(fields) + body)
        with self.assertRaises(PinnedError):
            read_pinned(self.cfg, adapter=self.store)

    def test_missing_pinned_md_pins_nothing(self):
        self.assertEqual(read_pinned(self.cfg, adapter=self.store), [])
        self.assertEqual(pinned_digests(self.cfg, adapter=self.store),
                         set())


class PinLogTests(PinCase):
    """pin/unpin round-trip with the log appended; regeneration."""

    def test_pin_unpin_roundtrip_log(self):
        a = self.capture_state("Tello plan verified.")
        b = self.capture_state("Inbox triage LIVE.")
        pin(self.cfg, "work", a, "must never decay",
            operator="ryan", now=day(0), adapter=self.store)
        pin(self.cfg, "work", b, "live system", operator="ryan",
            now=day(0), adapter=self.store)
        removed = unpin(self.cfg, "work", a, "plan lapsed",
                        operator="ryan", now=day(1), adapter=self.store)
        self.assertEqual(removed.digest, a[:12])
        rows = read_pin_log(self.cfg, adapter=self.store)
        self.assertEqual(len(rows), 3)
        self.assertEqual([r.action for r in rows],
                         ["pin", "pin", "unpin"])
        self.assertEqual([r.operator for r in rows],
                         ["ryan", "ryan", "ryan"])
        self.assertEqual([r.reason for r in rows],
                         ["must never decay", "live system",
                          "plan lapsed"])
        # The derived list holds only B.
        self.assertEqual(
            [e.digest for e in read_pinned(self.cfg, adapter=self.store)],
            [b[:12]],
        )
        self.assertTrue(is_pinned(self.cfg, "work", b,
                                  adapter=self.store))
        self.assertFalse(is_pinned(self.cfg, "work", a,
                                   adapter=self.store))

    def test_regenerate_from_log(self):
        a = self.capture_state("Tello plan verified.")
        b = self.capture_state("Inbox triage LIVE.")
        pin(self.cfg, "work", a, "must never decay",
            now=day(0), adapter=self.store)
        pin(self.cfg, "work", b, "live system",
            now=day(0), adapter=self.store)
        before = self.store.read("PINNED.md")
        # Hand-corrupt the derived file: a bogus entry and a wrong
        # reason. Regeneration from the log must restore it exactly.
        fields = {
            "artifact": PINNED_ARTIFACT,
            "date": stamp(day(0)),
            "protocol": "memdate/2.0.0",
            "pinned_by": "someone-else",
        }
        bogus = (
            "- work@2026-11-26T12:00:00+00:00#deadbeef0123 — bogus\n"
            f"- work@{stamp(day(0))}#{a[:12]} — wrong reason\n"
        )
        self.store.write("PINNED.md", fm.render(fields) + bogus)
        regenerate_pinned(self.cfg, operator="operator", now=day(0),
                          adapter=self.store)
        self.assertEqual(self.store.read("PINNED.md"), before)
        # Deleting the derived file entirely loses nothing either.
        os.remove(os.path.join(self.tmp.name, "PINNED.md"))
        regenerate_pinned(self.cfg, operator="operator", now=day(0),
                          adapter=self.store)
        self.assertEqual(self.store.read("PINNED.md"), before)

    def test_pin_duplicate_refused(self):
        digest = self.capture_state("Tello plan verified.")
        pin(self.cfg, "work", digest, "must never decay",
            now=day(0), adapter=self.store)
        with self.assertRaises(PinnedError):
            pin(self.cfg, "work", digest, "again",
                now=day(1), adapter=self.store)
        # The duplicate wrote no log line.
        self.assertEqual(len(read_pin_log(self.cfg, adapter=self.store)),
                         1)

    def test_pin_unknown_digest_refused(self):
        with self.assertRaises(PinnedError):
            pin(self.cfg, "work", "0" * 64, "must never decay",
                now=day(0), adapter=self.store)
        self.assertIsNone(self.store.read("PINNED-log.md"))
        self.assertIsNone(self.store.read("PINNED.md"))

    def test_pin_reason_required(self):
        digest = self.capture_state("Tello plan verified.")
        for bad in ("", "   "):
            with self.assertRaises(PinnedError):
                pin(self.cfg, "work", digest, bad,
                    now=day(0), adapter=self.store)
        self.assertIsNone(self.store.read("PINNED-log.md"))

    def test_unpin_not_pinned_refused(self):
        digest = self.capture_state("Tello plan verified.")
        with self.assertRaises(PinnedError):
            unpin(self.cfg, "work", digest, "no pin on record",
                  now=day(0), adapter=self.store)
        self.assertIsNone(self.store.read("PINNED-log.md"))

    def test_repin_after_unpin(self):
        digest = self.capture_state("Tello plan verified.")
        pin(self.cfg, "work", digest, "must never decay",
            now=day(0), adapter=self.store)
        unpin(self.cfg, "work", digest, "plan lapsed",
              now=day(1), adapter=self.store)
        pin(self.cfg, "work", digest, "plan revived",
            now=day(2), adapter=self.store)
        self.assertEqual(
            [e.reason for e in read_pinned(self.cfg, adapter=self.store)],
            ["plan revived"],
        )
        self.assertEqual(len(read_pin_log(self.cfg, adapter=self.store)),
                         3)


class DreamExemptionTests(PinCase):
    """A PINNED entry is never proposed by dream()."""

    def test_pinned_never_proposed(self):
        digest = self.capture_state("Tello plan verified.")
        pin(self.cfg, "work", digest, "must never decay",
            now=day(0), adapter=self.store)
        _, text = self.dream(day(365))
        self.assertNotIn(digest, self.cut_digests(text))

    def test_pinned_superseded_never_proposed(self):
        # A superseded fact would archive at any age — the pin
        # blocks it. Supersession is an operator act; the pin is
        # the operator's stronger act. Unpin first to archive it.
        old = self.capture_state("Tello plan verified: 50 GB.")
        new = self.capture_state("Tello plan verified: 100 GB.")
        pin(self.cfg, "work", old, "must never decay",
            now=day(0), adapter=self.store)
        supersede(self.cfg, "work", old, new,
                  "plan changed", now=day(1), adapter=self.store)
        _, text = self.dream(day(365))
        self.assertNotIn(old, self.cut_digests(text))

    def test_unpin_allows_tier_rules(self):
        digest = self.capture_state("Tello plan verified.")
        pin(self.cfg, "work", digest, "must never decay",
            now=day(0), adapter=self.store)
        _, text = self.dream(day(31))
        self.assertNotIn(digest, self.cut_digests(text))
        unpin(self.cfg, "work", digest, "plan lapsed",
              now=day(31), adapter=self.store)
        _, text = self.dream(day(31))
        cuts = {
            c["digest"]: c for c in parse_proposal(text)["cuts"]
        }
        self.assertIn(digest, cuts)
        self.assertEqual(cuts[digest]["tier"], "STATE")


if __name__ == "__main__":
    unittest.main()
