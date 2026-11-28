"""Tests for P4 — clock-stamp discipline (step 6).

The `today` override is gone from distill() and the index (a breaking
change, named in the CHANGELOG). Every stamp now comes from the clock;
`date_source: clock` is written into distilled and index frontmatter.
The step-5 import mode is the only historical-stamping path and is
exempt by design — this file regression-tests that exemption too.
"""

import inspect
import re
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

from memdate import frontmatter as fm
from memdate.adapters import LocalFilesystemAdapter
from memdate.capture import capture
from memdate.config import MemoryConfig
from memdate.distill import distill
from memdate.index import regenerate_index
from memdate.__main__ import main

SRC = Path(__file__).resolve().parent.parent / "src" / "memdate"


def make_config(root):
    return MemoryConfig(root=root, domains=("work", "personal"))


class ClockDisciplineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = make_config(self.tmp.name)
        self.store = LocalFilesystemAdapter(self.tmp.name)
        capture(self.cfg, "work", "Note one.", adapter=self.store)

    def tearDown(self):
        self.tmp.cleanup()

    def test_distill_rejects_today_argument(self):
        # The override is removed, not ignored: passing it refuses.
        with self.assertRaises(TypeError):
            distill(self.cfg, "work", "Body.", today="2026-09-24",
                    adapter=self.store)

    def test_regenerate_index_rejects_today_argument(self):
        capture(self.cfg, "personal", "Note two.", adapter=self.store)
        distill(self.cfg, "work", "Work body.", adapter=self.store)
        distill(self.cfg, "personal", "Personal body.", adapter=self.store)
        with self.assertRaises(TypeError):
            regenerate_index(self.cfg, ["work", "personal"],
                             today="2026-09-24", adapter=self.store)

    def test_no_today_parameter_in_public_api(self):
        # Signatures first: neither public entry point takes `today`.
        for fn in (distill, regenerate_index):
            self.assertNotIn("today", inspect.signature(fn).parameters,
                             f"{fn.__name__} still takes a `today` parameter")
        # Then the whole package source: no `today:` / `today=` (a
        # parameter-shaped occurrence) anywhere. The pattern is
        # deliberately space-free, so dream.py's clock-derived locals
        # (`_, today = _now_date(now)`) — assignments, not parameters —
        # do not match.
        param_shape = re.compile(r"today[:=]")
        hits = []
        for path in sorted(SRC.glob("*.py")):
            for lineno, line in enumerate(path.read_text().splitlines(), 1):
                if param_shape.search(line):
                    hits.append(f"{path.name}:{lineno}: {line.strip()}")
        self.assertEqual(hits, [], "today parameter remains in the package")

    def test_distilled_frontmatter_carries_date_source_clock(self):
        distill(self.cfg, "work", "Consolidated body.", adapter=self.store)
        fields, _body = fm.split(self.store.read("work/distilled.md"))
        self.assertEqual(fields["date_source"], "clock")
        # The date itself is clock time: offset-aware, within a minute
        # of now — no hand-typed date can enter.
        stamped = datetime.fromisoformat(str(fields["date"]))
        self.assertIsNotNone(stamped.tzinfo)
        self.assertLess(
            abs((datetime.now(timezone.utc) - stamped).total_seconds()), 60
        )

    def test_index_frontmatter_carries_date_source_clock(self):
        capture(self.cfg, "personal", "Note two.", adapter=self.store)
        distill(self.cfg, "work", "Work body.", entities=["Acme Corp"],
                adapter=self.store)
        distill(self.cfg, "personal", "Personal body.",
                entities=["Acme Corp"], adapter=self.store)
        regenerate_index(self.cfg, ["work", "personal"], adapter=self.store)
        from memdate.index import read_index
        fields, _body = read_index(self.cfg, adapter=self.store)
        self.assertEqual(fields["date_source"], "clock")
        # The index date is the clock's today (local calendar date,
        # matching the implementation's date.today()).
        self.assertEqual(fields["date"], date.today().isoformat())

    def test_cli_capture_refuses_date_flag(self):
        # The CLI capture command takes NO date argument (design P4):
        # argparse refuses the unknown flag before anything is written.
        # A fresh root: the refusal must leave no store behind at all.
        with tempfile.TemporaryDirectory() as fresh:
            with self.assertRaises(SystemExit) as ctx:
                main(["--root", fresh, "capture", "--domain", "work",
                      "--text", "A note.", "--date", "2026-09-24"])
            self.assertEqual(ctx.exception.code, 2)
            self.assertFalse(Path(fresh, "work", "raw.md").exists())

    def test_import_mode_still_stamps_original_timestamp(self):
        # Regression: the step-5 import mode is EXEMPT from the today
        # removal by design — original dates are preserved as data,
        # never faked as clock time.
        result = capture(
            self.cfg, "work", "Imported line from the old file.",
            import_mode=True, original_timestamp="2020-01-02",
            adapter=self.store,
        )
        self.assertEqual(result.original_timestamp, "2020-01-02")
        text = self.store.read("work/raw.md")
        self.assertIn("imported, original: 2020-01-02", text)
        self.assertIn("marker-scan bypassed", text)


if __name__ == "__main__":
    unittest.main()
