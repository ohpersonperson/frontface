"""Tests for STEP 5 (P6): the migration tool (design §1/P6, §2, §4 step 5).

M-IMPORT-HEADER, M-MARKER-BYPASS, M-MANIFEST-COMPLETE, M-HIGH-STAKES-FIRST,
M-DOMAIN-REFUSAL, M-BANK-DISTILLED, M-ENTITIES, M-FREEZE, M-FULL-PROOF,
plus the anchor, re-run, and composite-guard cases.

All run against scratch legacy corpora built in the tests; nothing reads
the real ~/MEMORY.md or ~/memory/ logs, and nothing writes outside the
scratch store and the scratch legacy root.
"""

import json
import os
import stat
import tempfile
import unittest
from datetime import datetime, timezone

from memdate.adapters import LocalFilesystemAdapter
from memdate.capture import CaptureError, InterpretationError, capture, stamp
from memdate.config import ConfigError, MemoryConfig
from memdate.distill import read_distilled
from memdate.index import read_index
from memdate.kind import CompositeKindError
from memdate.migrate import (
    RULED_DOMAINS,
    FreezeError,
    MigrationError,
    freeze_legacy,
    migrate_legacy,
)
from memdate.promotion import entry_digest

WHEN = datetime(2026, 11, 28, 6, 30, tzinfo=timezone.utc)

MEMORY_MD = """## Facts

Full name: Ryan Wesley Hitchcock; 'Verge' in esoteric and AI work contexts. Born 1988-04-28 in Conway, SC.

2026-11-11 (his word, voice call): he sleeps in his chair — has done for months now.
2026-11-20: on antibiotics four times a day, every six hours, starting ~05:37 ET; reminders set.
Mother Rebecca Anne Hitchcock lives at 300 S Main St, Winchester, KY.
Mikey Powell has class every Tuesday at 2:30 PM.
2026-11-12: Tello 859-513-2782 — VERIFIED: Unlimited Data, 50 GB high-speed; next charge $25 plus tax on 2026-12-11.
HARD CAP RETIRED 2026-11-26 ~22:53 ET: the $0.35 ceiling no longer binds.
Never send without his word — no mail goes out unless he taps it in the moment.
In summary, the standup moved off Cohere onto Groq as primary.
2026-11-26: build landed. 2026-11-27: verified live on the S20.
FACE THE DARKNESS is a standing principle: what you most want is found where you least want to look.
"""

LOG_27 = """2026-11-27 09:00: notebook entry — standup landed clean on Groq.
Salt and pepper shakers: replacement lid on file $11.99, NOT yet purchased.
"""

LOG_28 = """Geometries council ran a third time: 0 PASS, 2 SPLIT, 4 FAIL.
"""

BANK_EXPERIENCE = """Experience: the first capture landed clean and the store stayed append-only.
"""

BANK_WORLD = """World: the lab is Winchester, Kentucky, and the work is the work.
"""

PEOPLE_REBECCA = """# Rebecca Anne Hitchcock

Ryan's mother; her house at 300 S Main St is where Ryan was staying.
"""

PEOPLE_MIKEY = """# Mikey Powell

One of Ryan's best friends; out since 2026-10-16.
"""

GROUPS_STAFF = """# The staff

Ryan's six-agent crew: WARDEN, SCRIBE, SENTRY, DECOY, GARDENER, ASSAY.
"""


def classify(source_file, lineno, text):
    """Deterministic test classifier: keywords, not judgment."""
    low = text.lower()
    if "tello" in low or "$" in low or "hard cap" in low:
        return "money"
    if "rebecca" in low or "mikey" in low or "mother" in low:
        return "people"
    if "antibiotics" in low:
        return "health"
    if "winchester" in low or "house" in low or "s20" in low:
        return "home"
    if "darkness" in low or "principle" in low:
        return "reference"
    if "sleeps in his chair" in low:
        return "personal"
    return "projects"


def build_legacy(root):
    """Write the scratch legacy corpus under root. Returns the root."""
    with open(os.path.join(root, "MEMORY.md"), "w", encoding="utf-8") as f:
        f.write(MEMORY_MD)
    memory = os.path.join(root, "memory")
    os.makedirs(os.path.join(memory, "bank"))
    os.makedirs(os.path.join(memory, "people"))
    os.makedirs(os.path.join(memory, "groups"))
    with open(os.path.join(memory, "2026-11-27.md"), "w", encoding="utf-8") as f:
        f.write(LOG_27)
    with open(os.path.join(memory, "2026-11-28.md"), "w", encoding="utf-8") as f:
        f.write(LOG_28)
    with open(os.path.join(memory, "bank", "experience.md"), "w", encoding="utf-8") as f:
        f.write(BANK_EXPERIENCE)
    with open(os.path.join(memory, "bank", "world.md"), "w", encoding="utf-8") as f:
        f.write(BANK_WORLD)
    with open(os.path.join(memory, "people", "rebecca-anne-hitchcock.md"), "w", encoding="utf-8") as f:
        f.write(PEOPLE_REBECCA)
    with open(os.path.join(memory, "people", "mikey-powell.md"), "w", encoding="utf-8") as f:
        f.write(PEOPLE_MIKEY)
    with open(os.path.join(memory, "groups", "staff.md"), "w", encoding="utf-8") as f:
        f.write(GROUPS_STAFF)
    return root


def expected_lines(root):
    """Every non-blank line of every legacy source, as the manifest must
    cover it: (source_file, line_number, text). Headings included,
    blank lines excluded — see migrate.py's reading of 'line for line'."""
    out = []
    for source_file in ("MEMORY.md", "memory/2026-11-27.md", "memory/2026-11-28.md"):
        with open(os.path.join(root, source_file), encoding="utf-8") as f:
            for lineno, raw in enumerate(f, 1):
                text = raw.strip()
                if text:
                    out.append((source_file, lineno, text))
    return out


class ImportModeTests(unittest.TestCase):
    """M-IMPORT-HEADER + M-MARKER-BYPASS: the P6 import mode on capture()."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = MemoryConfig(root=self.tmp.name, domains=RULED_DOMAINS)
        self.store = LocalFilesystemAdapter(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_m_import_header_round_trip(self):
        # The original date is preserved as data; the clock stamp is
        # the run time — never faked as clock time.
        result = capture(
            self.cfg, "projects",
            "2026-11-26: build landed on the S20.",
            now=WHEN, import_mode=True, original_timestamp="2026-11-26",
            adapter=self.store,
        )
        header = self.store.read("projects/raw.md").splitlines()[0]
        self.assertTrue(header.startswith(f"## {stamp(WHEN)}"),
                        f"clock stamp is the run time: {header!r}")
        self.assertIn("imported, original: 2026-11-26", header)
        self.assertIn("provenance: OBSERVED", header)
        self.assertEqual(result.original_timestamp, "2026-11-26")
        self.assertEqual(result.timestamp, stamp(WHEN))
        # Round-trip: the same body + original date digests identically.
        result2 = capture(
            self.cfg, "projects",
            "2026-11-26: build landed on the S20.",
            now=WHEN, import_mode=True, original_timestamp="2026-11-26",
            adapter=self.store,
        )
        self.assertEqual(result.digest, result2.digest)

    def test_m_import_original_timestamp_requires_import_mode(self):
        with self.assertRaises(CaptureError):
            capture(self.cfg, "projects", "A live line.",
                    original_timestamp="2026-11-26", adapter=self.store)
        with self.assertRaises(CaptureError):
            capture(self.cfg, "projects", "A live line.",
                    import_mode=True, original_timestamp="   ",
                    adapter=self.store)
        self.assertIsNone(self.store.read("projects/raw.md"))

    def test_m_marker_bypass_stamped(self):
        # "in summary" would raise InterpretationError on a live capture.
        with self.assertRaises(InterpretationError):
            capture(self.cfg, "projects",
                    "In summary, the standup moved off Cohere.",
                    adapter=self.store)
        result = capture(
            self.cfg, "projects",
            "In summary, the standup moved off Cohere.",
            now=WHEN, import_mode=True, original_timestamp="2026-11-26",
            adapter=self.store,
        )
        header = self.store.read("projects/raw.md").splitlines()[0]
        self.assertIn("marker-scan bypassed", header)
        self.assertTrue(result.bypassed_check)

    def test_m_import_bypasses_composite_when_unclassified(self):
        # Two dates, no sub-fact: refused live, imported unclassified.
        body = "2026-11-26: build landed. 2026-11-27: verified live."
        with self.assertRaises(CompositeKindError):
            capture(self.cfg, "projects", body, kind="state",
                    adapter=self.store)
        result = capture(self.cfg, "projects", body, now=WHEN,
                         import_mode=True, original_timestamp="2026-11-26",
                         adapter=self.store)
        header = self.store.read("projects/raw.md").splitlines()[0]
        self.assertIn("kind: unknown (import, unclassified)", header)
        self.assertEqual(result.kind, "unknown")

    def test_m_import_with_explicit_kind_still_scans_composite(self):
        # An explicit kind in import mode is a claim, not an import:
        # the composite rule still applies.
        body = "2026-11-26: build landed. 2026-11-27: verified live."
        with self.assertRaises(CompositeKindError):
            capture(self.cfg, "projects", body, kind="state",
                    import_mode=True, adapter=self.store)
        self.assertIsNone(self.store.read("projects/raw.md"))


class MigrationTests(unittest.TestCase):
    """M-MANIFEST-COMPLETE, M-HIGH-STAKES-FIRST, M-DOMAIN-REFUSAL,
    M-BANK-DISTILLED, M-ENTITIES, M-FULL-PROOF."""

    def setUp(self):
        self.legacy_tmp = tempfile.TemporaryDirectory()
        self.store_tmp = tempfile.TemporaryDirectory()
        build_legacy(self.legacy_tmp.name)
        self.cfg = MemoryConfig(root=self.store_tmp.name, domains=RULED_DOMAINS)
        self.store = LocalFilesystemAdapter(self.store_tmp.name)

    def tearDown(self):
        self.legacy_tmp.cleanup()
        self.store_tmp.cleanup()

    def _migrate(self, **kwargs):
        kwargs.setdefault("classify", classify)
        kwargs.setdefault("bank_domains", {"experience.md": "projects"})
        kwargs.setdefault("now", WHEN)
        kwargs.setdefault("adapter", self.store)
        return migrate_legacy(self.cfg, self.legacy_tmp.name, **kwargs)

    def test_m_manifest_complete(self):
        result = self._migrate()
        manifest = json.loads(self.store.read("MIGRATION-manifest.json"))
        expected = {
            (source, lineno, entry_digest(text))
            for source, lineno, text in expected_lines(self.legacy_tmp.name)
        }
        got = {
            (e["source_file"], e["line_number"], e["digest"])
            for e in manifest["entries"]
        }
        self.assertEqual(got, expected,
                         "manifest covers every legacy line, no line left behind")
        self.assertEqual(manifest["entries_total"], len(expected))
        self.assertEqual(result.entries_total, len(expected))
        self.assertEqual(manifest["artifact"], "memdate-migration-manifest")
        self.assertEqual(manifest["domains"], list(RULED_DOMAINS))
        # Manifest order is the field: entry i carries order i.
        for i, entry in enumerate(manifest["entries"]):
            self.assertEqual(entry["order"], i)
        # Every manifest digest is really in the domain's raw.md: the
        # entry body (the legacy line) is there, and its digest
        # verifies against that body.
        by_digest = {
            entry_digest(text): text
            for _source, _lineno, text in expected_lines(self.legacy_tmp.name)
        }
        for entry in manifest["entries"]:
            raw = self.store.read(f"{entry['domain']}/raw.md")
            self.assertIsNotNone(raw)
            self.assertIn(by_digest[entry["digest"]], raw)
            self.assertEqual(
                entry_digest(by_digest[entry["digest"]]), entry["digest"])

    def test_m_high_stakes_first(self):
        result = self._migrate()
        manifest = json.loads(self.store.read("MIGRATION-manifest.json"))
        entries = manifest["entries"]
        self.assertEqual(result.high_stakes_total,
                         sum(1 for e in entries if e["high_stakes"]))
        # All high-stakes entries precede all others (contiguous blocks).
        flags = [e["high_stakes"] for e in entries]
        first_false = flags.index(False) if False in flags else len(flags)
        self.assertTrue(all(flags[:first_false]))
        self.assertTrue(not any(flags[first_false:]))
        # Money, people, and the hard lines are tagged; plain work is not.
        by_text = {
            e["digest"]: e for e in entries
        }
        tello = entry_digest(
            "2026-11-12: Tello 859-513-2782 — VERIFIED: Unlimited Data, "
            "50 GB high-speed; next charge $25 plus tax on 2026-12-11.")
        self.assertTrue(by_text[tello]["high_stakes"])
        self.assertEqual(by_text[tello]["domain"], "money")
        never_send = entry_digest(
            "Never send without his word — no mail goes out unless he "
            "taps it in the moment.")
        self.assertTrue(by_text[never_send]["high_stakes"])
        self.assertEqual(by_text[never_send]["domain"], "projects")
        darkness = entry_digest(
            "FACE THE DARKNESS is a standing principle: what you most "
            "want is found where you least want to look.")
        self.assertFalse(by_text[darkness]["high_stakes"])

    def test_m_domain_refusal(self):
        # An empty or different domain set refuses before any write.
        for domains in (
            ("personal",),
            ("personal", "work", "projects", "reference", "misc"),
            ("personal", "people", "projects", "money", "health", "home", "misc"),
        ):
            cfg = MemoryConfig(root=self.store_tmp.name, domains=domains)
            with self.assertRaises(MigrationError, msg=f"domains={domains}"):
                migrate_legacy(cfg, self.legacy_tmp.name, classify=classify,
                               adapter=self.store)
        # No classifier refuses too.
        with self.assertRaises(MigrationError):
            migrate_legacy(self.cfg, self.legacy_tmp.name, adapter=self.store)
        # A classifier returning an unknown domain refuses (pass 1,
        # before any write).
        with self.assertRaises(ConfigError):
            migrate_legacy(self.cfg, self.legacy_tmp.name,
                           classify=lambda s, n, t: "nope",
                           adapter=self.store)
        self.assertIsNone(self.store.read("MIGRATION-manifest.json"))
        self.assertIsNone(self.store.read("projects/raw.md"))

    def test_m_bank_distilled_observed(self):
        self._migrate()
        fields, body = read_distilled(self.cfg, "projects", adapter=self.store)
        self.assertEqual(fields["provenance"], "OBSERVED")
        self.assertIn("Experience: the first capture landed clean", body)
        fields, body = read_distilled(self.cfg, "reference", adapter=self.store)
        self.assertEqual(fields["provenance"], "OBSERVED")
        self.assertIn("World: the lab is Winchester, Kentucky", body)
        # Bank content is a distilled body, not a raw capture.
        for domain in RULED_DOMAINS:
            raw = self.store.read(f"{domain}/raw.md") or ""
            self.assertNotIn("first capture landed clean", raw)

    def test_m_entities(self):
        result = self._migrate()
        fields, _body = read_distilled(self.cfg, "people", adapter=self.store)
        self.assertIn("Rebecca Anne Hitchcock", fields["entities"])
        self.assertIn("Mikey Powell", fields["entities"])
        self.assertEqual(
            fields["entity_notes"]["Rebecca Anne Hitchcock"],
            "memory/people/rebecca-anne-hitchcock.md")
        fields, _body = read_distilled(self.cfg, "reference", adapter=self.store)
        self.assertIn("The staff", fields["entities"])
        self.assertEqual(fields["entity_notes"]["The staff"],
                         "memory/groups/staff.md")
        self.assertEqual(result.entities["people"],
                         ["Mikey Powell", "Rebecca Anne Hitchcock"])
        # The index regenerated over the distilled domains.
        self.assertFalse(result.index_skipped)
        index = read_index(self.cfg, adapter=self.store)
        self.assertIsNotNone(index)

    def test_m_full_proof(self):
        """The build-order proof: the manifest matches the scratch
        legacy lines entry-for-entry, and the result counts reconcile."""
        result = self._migrate()
        manifest = json.loads(self.store.read("MIGRATION-manifest.json"))
        expected = expected_lines(self.legacy_tmp.name)
        self.assertEqual(manifest["entries_total"], len(expected))
        self.assertEqual(result.entries_total, len(expected))
        self.assertEqual(sum(result.per_domain.values()), len(expected))
        self.assertEqual(sum(result.per_source.values()), len(expected))
        # Per-domain counts match the classifier's own tally.
        from collections import Counter
        tally = Counter(classify(s, n, t) for s, n, t in expected)
        self.assertEqual(result.per_domain, dict(sorted(tally.items())))
        # Every domain's raw.md holds exactly its classified lines.
        # Entry headers are "## " + a timestamp token (a body line
        # that happens to start with "## " is not a header — see
        # promotion.ENTRY_HEADER_RE).
        import re
        header_re = re.compile(r"^## \d{4}-\d{2}-\d{2}T")
        for domain, count in tally.items():
            raw = self.store.read(f"{domain}/raw.md")
            self.assertIsNotNone(raw)
            headers = [ln for ln in raw.splitlines() if header_re.match(ln)]
            self.assertEqual(len(headers), count, f"domain {domain}")

    def test_m_rerun_refused(self):
        self._migrate()
        with self.assertRaises(MigrationError):
            self._migrate()
        # The first manifest is intact.
        manifest = json.loads(self.store.read("MIGRATION-manifest.json"))
        self.assertEqual(manifest["entries_total"],
                         len(expected_lines(self.legacy_tmp.name)))

    def test_m_anchor_for_empty_bank_domain(self):
        # Bank content mapped to a domain with no legacy lines still
        # distills — via one import-mode anchor capture, which is a
        # migration record, never a manifest entry. This corpus sends
        # every line to projects, so health has no raw record.
        result = migrate_legacy(
            self.cfg, self.legacy_tmp.name,
            classify=lambda s, n, t: "projects",
            bank_domains={"experience.md": "health"}, now=WHEN,
            adapter=self.store)
        self.assertIn("health", result.anchors_written)
        raw = self.store.read("health/raw.md")
        self.assertIn("Bank import anchor", raw)
        fields, _body = read_distilled(self.cfg, "health", adapter=self.store)
        self.assertEqual(fields["provenance"], "OBSERVED")
        manifest = json.loads(self.store.read("MIGRATION-manifest.json"))
        self.assertEqual(manifest["entries_total"],
                         len(expected_lines(self.legacy_tmp.name)))


class FreezeTests(unittest.TestCase):
    """M-FREEZE: the freeze lands on a scratch copy, mode verified."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        # The frozen file is read-only; restore write bits so the
        # temp dir cleans up on every platform.
        for dirpath, _dirnames, filenames in os.walk(self.tmp.name):
            for name in filenames:
                try:
                    os.chmod(os.path.join(dirpath, name), 0o644)
                except OSError:
                    pass
        self.tmp.cleanup()

    def test_m_freeze(self):
        legacy = os.path.join(self.tmp.name, "MEMORY.md")
        reconciler = os.path.join(self.tmp.name, "reconciler_write.py")
        with open(legacy, "w", encoding="utf-8") as f:
            f.write("Full name: Ryan Wesley Hitchcock.\n")
        with open(reconciler, "w", encoding="utf-8") as f:
            f.write("def write_memory(): pass\n")
        result = freeze_legacy(legacy, delete_paths=(reconciler,))
        self.assertEqual(result.mode & 0o222, 0,
                         "no write bit set for anyone after the freeze")
        self.assertEqual(result.deleted, (reconciler,))
        self.assertFalse(os.path.exists(reconciler))
        with open(legacy, encoding="utf-8") as f:
            self.assertEqual(f.read(), "Full name: Ryan Wesley Hitchcock.\n")
        # The mode check is the proof: stat it again, independently.
        self.assertEqual(
            stat.S_IMODE(os.stat(legacy).st_mode) & 0o222, 0)

    def test_m_freeze_refuses_missing_inputs(self):
        legacy = os.path.join(self.tmp.name, "MEMORY.md")
        with open(legacy, "w", encoding="utf-8") as f:
            f.write("Full name: Ryan Wesley Hitchcock.\n")
        missing = os.path.join(self.tmp.name, "no-such-write-path.py")
        with self.assertRaises(FreezeError):
            freeze_legacy(legacy, delete_paths=(missing,))
        # The refusal landed before any change: still writable.
        self.assertNotEqual(
            stat.S_IMODE(os.stat(legacy).st_mode) & 0o222, 0)
        with self.assertRaises(FreezeError):
            freeze_legacy(os.path.join(self.tmp.name, "no-such-file.md"))


if __name__ == "__main__":
    unittest.main()
