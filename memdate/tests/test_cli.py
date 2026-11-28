"""Tests for the memdate CLI (``python -m memdate`` / ``memdate`` script).

The CLI is the stranger's first contact: these tests run the exact
commands the README prints, against a temp store, and prove the
installed entry point works without a repo checkout.
"""

import io
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

from memdate import __version__ as MEMDATE_VERSION
from memdate.__main__ import main as cli_main
from memdate.capture import InterpretationError
from memdate.distill import PROTOCOL_VERSION as DISTILL_PROTOCOL
from memdate.index import PROTOCOL_VERSION as INDEX_PROTOCOL

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.normpath(os.path.join(HERE, "..", "src"))
README = os.path.normpath(os.path.join(HERE, "..", "README.md"))


def run_cli(*argv):
    """Run main() capturing stdout; return the printed text."""
    buf = io.StringIO()
    with redirect_stdout(buf):
        cli_main(list(argv))
    return buf.getvalue()


class CLITests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, "memo")
        run_cli("--root", self.root, "init")

    def tearDown(self):
        self.tmp.cleanup()

    def test_init_creates_layout(self):
        self.assertTrue(os.path.isdir(os.path.join(self.root, "DROP", "NEW")))
        self.assertTrue(os.path.isdir(os.path.join(self.root, "work")))

    def test_capture_distill_index_cycle(self):
        out = run_cli("--root", self.root, "capture", "--domain", "work",
                      "--text", "Acme Corp emailed: contract renews March 1.",
                      "--source", "email")
        self.assertIn("captured ->", out)
        with open(os.path.join(self.root, "work", "raw.md")) as f:
            self.assertIn("Acme Corp emailed", f.read())
        run_cli("--root", self.root, "capture", "--domain", "personal",
                "--text", "Priya confirmed she handles the paperwork.")
        body = os.path.join(self.tmp.name, "work-distilled.md")
        with open(body, "w", encoding="utf-8") as f:
            f.write("Acme Corp: contract renews March 1.\n")
        out = run_cli("--root", self.root, "distill", "--domain", "work",
                      "--file", body, "--entities", "Acme Corp,Priya",
                      "--informs", "personal",
                      "--questions", "Does the freeze delay the paperwork?")
        self.assertIn("distilled ->", out)
        self.assertIn("raw untouched: True", out)
        body2 = os.path.join(self.tmp.name, "personal-distilled.md")
        with open(body2, "w", encoding="utf-8") as f:
            f.write("Priya handles the paperwork.\n")
        run_cli("--root", self.root, "distill", "--domain", "personal",
                "--file", body2, "--entities", "Priya", "--informs", "work")
        out = run_cli("--root", self.root, "index", "--touched", "work,personal")
        self.assertIn("index ->", out)

    def test_index_needs_two_distilled_domains(self):
        # The README quickstart used to index after distilling one domain;
        # that raises IndexError — the index needs two distilled domains.
        run_cli("--root", self.root, "capture", "--domain", "work",
                "--text", "A note.")
        body = os.path.join(self.tmp.name, "work-distilled.md")
        with open(body, "w", encoding="utf-8") as f:
            f.write("A note, consolidated.\n")
        run_cli("--root", self.root, "distill", "--domain", "work",
                "--file", body)
        from memdate.index import IndexError
        with self.assertRaises(IndexError):
            run_cli("--root", self.root, "index", "--touched", "work,personal")

    def test_capture_interpretation_marker_refused(self):
        with self.assertRaises(InterpretationError):
            run_cli("--root", self.root, "capture", "--domain", "work",
                    "--text", "In summary, the deal is safe.")

    def test_capture_force_records_bypass(self):
        out = run_cli("--root", self.root, "capture", "--domain", "work",
                      "--text", "In summary, the deal is safe.", "--force")
        self.assertIn("captured ->", out)

    def test_sweep_routes_drop_file(self):
        note = os.path.join(self.root, "DROP", "NEW", "note.md")
        with open(note, "w", encoding="utf-8") as f:
            f.write("domain: work\n\nFixed the flaky test.\n")
        out = run_cli("--root", self.root, "sweep")
        self.assertIn("note.md: captured -> work", out)

    def test_console_script_target_is_callable(self):
        # The [project.scripts] target: memdate = "memdate.__main__:main".
        self.assertTrue(callable(cli_main))


class ModuleEntryPointTests(unittest.TestCase):
    """``python -m memdate`` — the entry point a stranger actually has."""

    def test_module_runs_init(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = os.path.join(tmp, "memo")
            env = dict(os.environ, PYTHONPATH=SRC)
            proc = subprocess.run(
                [sys.executable, "-m", "memdate", "--root", root, "init"],
                env=env, capture_output=True, text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("initialized", proc.stdout)
            self.assertTrue(os.path.isdir(os.path.join(root, "work")))

    def test_module_help_exits_zero(self):
        env = dict(os.environ, PYTHONPATH=SRC)
        proc = subprocess.run(
            [sys.executable, "-m", "memdate", "--help"],
            env=env, capture_output=True, text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("capture", proc.stdout)

    def test_version_flag_reports_package_version(self):
        env = dict(os.environ, PYTHONPATH=SRC)
        proc = subprocess.run(
            [sys.executable, "-m", "memdate", "--version"],
            env=env, capture_output=True, text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("1.2.2", proc.stdout)


class ReadmeCommandsTests(unittest.TestCase):
    """The exact ``memdate ...`` commands printed in README.md run clean.

    Commands are extracted from the README's Quickstart section, the
    /tmp paths rewritten into a temp dir, and each run through main().
    The one command the README shows failing (the "In summary" capture)
    must raise InterpretationError — the refusal is the feature.
    """

    def test_readme_quickstart_commands(self):
        with open(README, encoding="utf-8") as f:
            lines = f.read().splitlines()
        # Quickstart section only.
        start = next(i for i, l in enumerate(lines) if l.startswith("## Quickstart"))
        end = start + 1 + next(
            i for i, l in enumerate(lines[start + 1:]) if l.startswith("## ")
        )
        commands = []
        current = None
        for line in lines[start:end]:
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if stripped.startswith("memdate "):
                if current is not None:
                    commands.append(current)
                current = stripped
            elif current is not None:
                current = current + " " + stripped
            else:
                continue
            if current.endswith("\\"):
                current = current[:-1].rstrip()
            else:
                commands.append(current)
                current = None
        if current is not None:
            commands.append(current)
        self.assertTrue(commands, "no memdate commands found in README quickstart")

        with tempfile.TemporaryDirectory() as tmp:
            root = os.path.join(tmp, "memo")
            # The README's printf lines create these bodies; the test
            # pre-creates them (the extractor runs memdate commands only).
            body = os.path.join(tmp, "work-distilled.md")
            with open(body, "w", encoding="utf-8") as f:
                f.write("Acme Corp: contract renews March 1.\n")
            body2 = os.path.join(tmp, "personal-distilled.md")
            with open(body2, "w", encoding="utf-8") as f:
                f.write("Priya handles the paperwork.\n")
            for cmd in commands:
                argv = shlex.split(
                    cmd.replace("/tmp/work-distilled.md", body)
                       .replace("/tmp/personal-distilled.md", body2)
                       .replace("/tmp/memo", root)
                )
                if "In summary" in cmd:
                    with self.assertRaises(InterpretationError, msg=cmd):
                        run_cli(*argv[1:])
                else:
                    run_cli(*argv[1:])
            # The cycle landed: raw has the capture, distilled exists.
            with open(os.path.join(root, "work", "raw.md")) as f:
                self.assertIn("Acme Corp emailed", f.read())
            self.assertTrue(os.path.isfile(
                os.path.join(root, "work", "distilled.md")))
            self.assertTrue(os.path.isfile(
                os.path.join(root, "INDEX-cross-domain.md")))


class ProtocolVersionTests(unittest.TestCase):
    """The artifact protocol stamp tracks the package version.

    A stranger reading ``protocol: memdate/1.0.0`` in a file written
    by memdate 1.2.1 reasonably concludes something is stale. The
    stamp is the package's format version; there is no separate
    protocol spec, and readers only require the field be present —
    so it tracks __version__, and this test pins the two together.
    """

    def test_protocol_versions_match_package_version(self):
        expected = f"memdate/{MEMDATE_VERSION}"
        self.assertEqual(DISTILL_PROTOCOL, expected)
        self.assertEqual(INDEX_PROTOCOL, expected)

    def test_package_version_is_current_release(self):
        self.assertEqual(MEMDATE_VERSION, "1.2.2")


if __name__ == "__main__":
    unittest.main()
