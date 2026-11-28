"""Tests for the migration classifier (``memdate.classify``).

Ground truth is the step-0 domain split
(``staff/standup-sandbox/reviews-2026-11-28/memdate-v2/
step0-domain-split.md``): all 373 MEMORY.md content lines
classified exactly once into the seven ruled domains, against the
verified pre-deletion snapshot (``sirun_22cc99``'s
``MEMORY.before.md``). The table test loads both files at test
time and asserts every line — it is the agreement proof, not a
copy of it. The two files are workspace fixtures, not package
fixtures: if they are absent (a checkout without Ryan's corpus)
the table tests skip with the missing path named.

Daily-log fixtures are real lines from ``~/memory/*.md`` copied
verbatim into this file — the test never reads the live logs, so
a log edit cannot silently move the goalposts. Each fixture
names its source file and line.
"""

import re
import unittest
from pathlib import Path

from memdate.classify import (
    MARGIN,
    ClassifyError,
    classify,
    classify_line,
    score_line,
)
from memdate.migrate import RULED_DOMAINS

WORKSPACE = Path(__file__).resolve().parents[3]
STEP0 = (
    WORKSPACE
    / "staff/standup-sandbox/reviews-2026-11-28/memdate-v2"
    / "step0-domain-split.md"
)
SNAPSHOT = (
    WORKSPACE
    / "self_improvement/staging/memory"
    / "sirun_22cc998ad7ea43afba0ac7c463d832e5"
    / "memory_reconciliation/review/MEMORY.before.md"
)

_ROW = re.compile(r"\|\s*(\d+)\s*\|\s*([a-z]+)\s*\|")
_AMB_ROW = re.compile(r"\|\s*(\d+)\s*\|\s*([a-z]+)\s*\|\s*([a-z]+)\s*\|")


def _section(text, heading):
    """The markdown section starting at ``heading`` (exclusive)."""
    start = text.index(heading)
    rest = text[start + len(heading):]
    end = rest.find("\n## ")
    return rest if end == -1 else rest[:end]


def _load_table():
    """(line_number, expected_domain) for all 373 table rows."""
    if not STEP0.exists():
        raise unittest.SkipTest(f"step-0 table absent: {STEP0}")
    if not SNAPSHOT.exists():
        raise unittest.SkipTest(f"step-0 snapshot absent: {SNAPSHOT}")
    step0 = STEP0.read_text(encoding="utf-8")
    rows = [
        (int(m.group(1)), m.group(2))
        for m in _ROW.finditer(_section(step0, "## Full classification table"))
    ]
    return rows


def _load_snapshot_lines():
    if not SNAPSHOT.exists():
        raise unittest.SkipTest(f"step-0 snapshot absent: {SNAPSHOT}")
    return SNAPSHOT.read_text(encoding="utf-8").splitlines()


# Daily-log fixtures — verbatim copies, never live reads.
# Source file:line is named in each entry's comment.
DAILY_LOG_FIXTURES = [
    # memory/2026-11-27.md:42 — Thanksgiving turkey: a household
    # fact about his own cooking, not a work line.
    (
        "personal",
        "- 2026-11-25 ~23:35 ET (his word, voice call): Thanksgiving "
        "turkey — 14 lb Shady Brook roast, ~3.5 hours. Thaw is ~3 hours "
        "soaking in cold water, then into the fridge; a fully thawed bird "
        "at 1 a.m. means cooking starts at 1 a.m.",
    ),
    # memory/2026-11-27.md:96 — the Thanksgiving guest list: the
    # people named are the news; the address is context.
    (
        "people",
        '- 2026-11-25 ~18:22 ET (voice call, Thanksgiving 2026 at 300 S '
        "Main St, Winchester): core guests are Ryan, mom Rebecca, and dad "
        "Wesley — anyone outside that is a big maybe, not confirmed. "
        "Maybes named: Mikey Powell, Michael Donahue, Raechyl, and Kim. "
        'Corrections from the same call: "Cam" is not a person, and "M" is '
        "not a person — do not list either as a guest.",
    ),
    # memory/2026-11-28.md:22 — a hook-script repair listing the
    # staff services: work vocabulary throughout.
    (
        "projects",
        "[2026-11-28T01:44:14Z script repair] VM outage repaired by hook "
        "script, no worker woken (was down: router-mvp staff-dashboard "
        "staff-a2a-scout staff-a2a-artifax-1 staff-a2a-verifier "
        "staff-a2a-runner staff-a2a-clerk staff-a2a-builder staff-mcp "
        "staff-a2a-bounty-hunter)",
    ),
    # memory/2026-11-27.md:550 — watchdog kill-revival proofs on the
    # V35 and f4ux: devices are the subject, the Ember vetting is context.
    (
        "home",
        """- 2026-11-27 (this chat): after the watchdog v1.1 kill-revival proofs on the V35 (22:59:09, one restart, pid 26854) and f4ux (23:02:57, one restart, pid 15028) on 2026-11-26 — Ember SOUND WITH FIXES $0.0003996, boot persistence reboot-proven on the S20 only, V35/f4ux boot scripts installed but not yet reboot-tested — Ryan's word was "I trust.\"""",
    ),
    # memory/2026-11-27.md:145 — an OpenRouter balance read: a money
    # fact, not a work line, even though OpenRouter is a work lane.
    (
        "money",
        "- 2026-11-25 ~17:06 ET (verified live via credits.py): "
        "OpenRouter — total purchased $15.15, total used $8.86, balance "
        "~$6.29. Supersedes the $6.65 figure from Nov 24. No $100 credit "
        "pot exists on the account.",
    ),
    # memory/2026-11-26.md:327 — the antibiotic identified: the one
    # health fact in the corpus, and the only line the health signals
    # are allowed to fire on.
    (
        "health",
        "- 2026-11-26 ~11:39 ET (his word + photo): the antibiotic is "
        "clindamycin — green capsules in an orange bottle. Drug now "
        "known; duration still unstated.",
    ),
]


class TableAgreementTests(unittest.TestCase):
    def test_all_373_lines_agree_with_step0_table(self):
        rows = _load_table()
        snap = _load_snapshot_lines()
        self.assertEqual(len(rows), 373,
                         "the step-0 table holds 373 content lines; "
                         "a different count means the parser drifted")
        failures = []
        for number, expected in rows:
            text = snap[number - 1].strip()
            try:
                got = classify_line(text)
            except ClassifyError as exc:
                failures.append((number, expected, f"REFUSED: {exc}"))
                continue
            if got != expected:
                failures.append((number, expected,
                                 f"got {got} scores={score_line(text)}"))
        self.assertEqual(failures, [],
                         f"{len(failures)} table lines disagree:\n{failures[:10]}")

    def test_ambiguous_entries_agree_or_refuse(self):
        """The 76 compound lines: the table's call, or a refusal.

        The task allows refusal for these; the classifier in fact
        resolves all 76, so the test also asserts zero refusals —
        a future refusal shows up here by name, not as a silent pass.
        """
        if not STEP0.exists():
            raise unittest.SkipTest(f"step-0 table absent: {STEP0}")
        step0 = STEP0.read_text(encoding="utf-8")
        snap = _load_snapshot_lines()
        rows = [
            (int(m.group(1)), m.group(2))
            for m in _AMB_ROW.finditer(_section(step0, "## Ambiguous lines (76)"))
        ]
        self.assertEqual(len(rows), 76,
                         "the step-0 file flags 76 ambiguous lines")
        refused = []
        wrong = []
        for number, expected in rows:
            text = snap[number - 1].strip()
            try:
                got = classify_line(text)
            except ClassifyError:
                refused.append(number)
                continue
            if got != expected:
                wrong.append((number, expected, got))
        self.assertEqual(wrong, [],
                         f"ambiguous lines misclassified: {wrong}")
        self.assertEqual(refused, [],
                         f"ambiguous lines refused (allowed, but v2 "
                         f"resolves all 76): {refused}")


class DailyLogFixtureTests(unittest.TestCase):
    def test_daily_log_lines_classify_as_expected(self):
        failures = []
        for expected, text in DAILY_LOG_FIXTURES:
            try:
                got = classify_line(text)
            except ClassifyError as exc:
                failures.append((expected, f"REFUSED: {exc}", text[:80]))
                continue
            if got != expected:
                failures.append((expected, got, text[:80]))
        self.assertEqual(failures, [],
                         f"daily-log fixtures disagree: {failures}")


class RefusalTests(unittest.TestCase):
    def test_blank_input_raises(self):
        for blank in ("", "   ", "- ", "\n"):
            with self.assertRaises(ClassifyError, msg=repr(blank)):
                classify_line(blank)

    def test_line_with_no_signal_raises(self):
        with self.assertRaises(ClassifyError):
            classify_line("The quick brown fox jumps over the lazy dog.")

    def test_tie_within_margin_raises(self):
        # Mikey (people 3) against the S20 (home 3): no "most about".
        with self.assertRaises(ClassifyError):
            classify_line("Mikey on the S20")

    def test_non_string_raises(self):
        with self.assertRaises(ClassifyError):
            classify_line(None)  # type: ignore[arg-type]

    def test_heading_is_reference_not_a_fact(self):
        self.assertEqual(classify_line("## Some heading"), "reference")
        self.assertEqual(classify_line("# MEMORY.md"), "reference")


class AdapterTests(unittest.TestCase):
    def test_classify_adapter_ignores_file_and_line(self):
        text = DAILY_LOG_FIXTURES[0][1]
        expected = classify_line(text)
        self.assertEqual(classify("MEMORY.md", 42, text), expected)
        self.assertEqual(classify("2026-11-27.md", 42, text), expected)
        self.assertEqual(classify("anything.md", 9999, text), expected)

    def test_score_line_covers_all_ruled_domains(self):
        scores = score_line("Mikey on the S20")
        self.assertEqual(set(scores), set(RULED_DOMAINS))
        self.assertEqual(scores["people"], 3)
        self.assertEqual(scores["home"], 3)
        blank = score_line("   ")
        self.assertEqual(blank, {domain: 0 for domain in RULED_DOMAINS})

    def test_margin_is_two(self):
        self.assertEqual(MARGIN, 2)


if __name__ == "__main__":
    unittest.main()
