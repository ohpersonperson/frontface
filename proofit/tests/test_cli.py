"""CLI tests: exit codes are the fail-closed contract."""
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.normpath(os.path.join(HERE, ".."))
EXAMPLES = os.path.join(PKG, "examples")

# Isolate the ledger: CLI test runs must not touch the user's real ledger.
ENV = dict(os.environ, PYTHONPATH=os.path.join(PKG, "src"),
           FRONTFACE_LEDGER_DIR=tempfile.mkdtemp(prefix="proofit-cli-test-"))
# Isolate the CLI runs from the ambient opt-out: with FRONTFACE_NO_LEDGER=1
# the ledger records nothing, so test_ledger_records_waiver_metadata would
# read an empty ledger (R3-1). The opt-out itself is covered by test_ledger.py.
ENV.pop("FRONTFACE_NO_LEDGER", None)


def run_cli(*args):
    return subprocess.run(
        [sys.executable, "-m", "proofit", *args],
        capture_output=True, text=True, env=ENV,
    )


class TestCLI(unittest.TestCase):
    def test_lint_broken_exits_1(self):
        r = run_cli("lint", os.path.join(EXAMPLES, "broken-runbook.md"))
        self.assertEqual(r.returncode, 1)
        self.assertIn("REJECTED", r.stdout)
        self.assertIn("RULE 3", r.stdout)

    def test_lint_fixed_exits_0(self):
        r = run_cli("lint", os.path.join(EXAMPLES, "fixed-runbook.md"))
        self.assertEqual(r.returncode, 0)
        self.assertIn("PASS", r.stdout)

    def test_lint_missing_file_exits_2(self):
        r = run_cli("lint", os.path.join(EXAMPLES, "no-such-file.md"))
        self.assertEqual(r.returncode, 2)

    def test_template_prints(self):
        r = run_cli("template")
        self.assertEqual(r.returncode, 0)
        self.assertIn("Step 1", r.stdout)
        self.assertIn("**Do:**", r.stdout)

    def test_help_exits_0(self):
        r = run_cli("--help")
        self.assertEqual(r.returncode, 0)
        self.assertIn("lint", r.stdout)


class TestTemplatePackaging(unittest.TestCase):
    """The template ships in the wheel (1.2.0 bug: it did not).

    `proofit/templates/runbook-template.md` is the canonical file —
    the live demo page fetches it from the repo — and
    `src/proofit/templates/runbook-template.md` is the packaged copy.
    The two must stay byte-identical, and `proofit template` must
    print exactly that file, from a pip install as well as from source.
    """

    def test_packaged_template_matches_repo_template(self):
        sys.path.insert(0, os.path.join(PKG, "src"))
        from importlib import resources
        packaged = (resources.files("proofit") / "templates"
                    / "runbook-template.md").read_bytes()
        with open(os.path.join(PKG, "templates",
                               "runbook-template.md"), "rb") as f:
            repo = f.read()
        self.assertEqual(packaged, repo)

    def test_template_command_prints_repo_template(self):
        r = run_cli("template")
        self.assertEqual(r.returncode, 0)
        with open(os.path.join(PKG, "templates",
                               "runbook-template.md"),
                  encoding="utf-8") as f:
            self.assertEqual(r.stdout, f.read())


# PARAM-PROOFIT-001: WARNINGs pass by default, fail under --strict;
# ERRORs fail in both modes.
R1_ONLY = """# Runbook: test

## Ground Rules & Prerequisites

### Required Baseline

Starting state: clean machine.

### Needed Tools/Items

- Hardware: a laptop
- Software: a browser
- Accounts: a free account
- Permissions: write access to ~/out/
- Files: ~/in/data.csv
- Internet access: required throughout
- Free-tier limits: 100 requests per day

### Expected Outcome

A report exists.

## Step-by-Step Directives

### Step 1: Do the thing

**Do:** Press Continue.

**Look for:** The results panel.

**Verify:** The panel displays the report.

**If wrong:** Nothing loads.

**Fix:** Click **Go** again.

## Validation & Closure

### Success Condition

The report exists at ~/out/report.md.

### Consistency Checkpoints

- [ ] The input met the spec.
- [ ] The workflow produced the intended result.
"""

R3_ONLY = R1_ONLY.replace("**Do:** Press Continue.",
                          "**Do:** Click the **Go** button and export the report.")


class TestSeverityCLI(unittest.TestCase):
    def _write(self, content):
        tmp = tempfile.NamedTemporaryFile("w", suffix=".md", delete=False)
        tmp.write(content)
        tmp.close()
        self.addCleanup(os.unlink, tmp.name)
        return tmp.name

    def test_warnings_only_exit_0_by_default(self):
        r = run_cli("lint", self._write(R1_ONLY))
        self.assertEqual(r.returncode, 0)
        self.assertIn("WARNING", r.stdout)
        self.assertIn("WARNINGS", r.stdout)

    def test_warnings_only_exit_1_with_strict(self):
        r = run_cli("lint", "--strict", self._write(R1_ONLY))
        self.assertEqual(r.returncode, 1)
        self.assertIn("REJECTED", r.stdout)

    def test_errors_exit_1_in_both_modes(self):
        path = self._write(R3_ONLY)
        for args in (("lint", path), ("lint", "--strict", path)):
            r = run_cli(*args)
            self.assertEqual(r.returncode, 1, args)
            self.assertIn("REJECTED", r.stdout)
            self.assertIn("ERROR", r.stdout)


# PARAM-PROOFIT-002: sanctioned, auditable waiver via CLI.
R3_WAIVED = R3_ONLY + "\n# waiver(3): the click and the export are one operator gesture\n"
R3_WAIVER_NOREASON = R3_ONLY + "\n# waiver(3):\n"


class TestWaiverCLI(unittest.TestCase):
    def _write(self, content):
        tmp = tempfile.NamedTemporaryFile("w", suffix=".md", delete=False)
        tmp.write(content)
        tmp.close()
        self.addCleanup(os.unlink, tmp.name)
        return tmp.name

    def test_waiver_exits_0_reason_visible(self):
        for args in (("lint",), ("lint", "--strict")):
            r = run_cli(*args, self._write(R3_WAIVED))
            self.assertEqual(r.returncode, 0, args)
            self.assertIn("WAIVER", r.stdout)
            self.assertIn("one operator gesture", r.stdout)

    def test_no_waiver_exits_1(self):
        r = run_cli("lint", self._write(R3_ONLY))
        self.assertEqual(r.returncode, 1)

    def test_waiver_without_reason_exits_1(self):
        r = run_cli("lint", self._write(R3_WAIVER_NOREASON))
        self.assertEqual(r.returncode, 1)
        self.assertIn("REJECTED", r.stdout)
        self.assertIn("INVALID", r.stdout)

    def test_ledger_records_waiver_metadata(self):
        # PARAM-PROOFIT-002: the ledger carries waiver metadata — counts,
        # rule numbers, validity — never the reason text.
        import json
        r = run_cli("lint", self._write(R3_WAIVED))
        self.assertEqual(r.returncode, 0)
        sys.path.insert(0, os.path.join(PKG, "src"))
        from proofit.ledger import Ledger
        os.environ["FRONTFACE_LEDGER_DIR"] = ENV["FRONTFACE_LEDGER_DIR"]
        records = Ledger("proofit").read()
        self.assertTrue(records,
                        "ledger empty — the ledger must be on for this test")
        rec = records[-1]
        self.assertEqual(rec["event"], "lint")
        summary = rec["summary"]
        self.assertEqual(summary["waivers"], 1)
        self.assertEqual(summary["waivers_valid"], 1)
        self.assertEqual(summary["waiver_rules"], [3])
        self.assertEqual(summary["waiver_detail"], [{"rule": 3, "valid": True}])
        self.assertNotIn("one operator gesture", json.dumps(rec))


if __name__ == "__main__":
    unittest.main()
