#!/usr/bin/env python3
"""Demo: flashy-as-wrapper — a mission evidenced by envelope run_ids.

Two tool milestones, each done by a real chain run (stub backends, no
key, no network). The mission is evidence-bound
(plan(require_evidence=True)), so it finishes only when both
envelopes exist. A second mission with one envelope missing is
refused at the gate, with the missing milestone named.

Usage:
    python3 flashy/examples/wrapped_mission.py [--run-dir DIR]

Run dirs and ledgers go under the run dir (a temp dir by default),
so the demo never touches the operator's real ledger.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "flashy" / "src"))
sys.path.insert(0, str(ROOT))

from chain import run_chain  # noqa: E402
from flashy import MissionSession  # noqa: E402
from flashy.state_machine import TransitionError  # noqa: E402


def _run_chain(name: str, run_dir: Path) -> str:
    spec = json.loads((ROOT / "chain-specs" / f"{name}.json").read_text())
    code, directory = run_chain(name, spec, run_dir)
    assert code == 0, f"{name} failed"
    chain = json.loads((directory / "chain.json").read_text())
    assert chain["status"] == "ok", f"{name} status {chain['status']}"
    return chain["run_id"]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-dir", default=None,
                    help="run directory (default: a temp dir)")
    args = ap.parse_args()
    run_dir = Path(args.run_dir or tempfile.mkdtemp(prefix="wrapped-mission-"))
    os.environ["FRONTFACE_LEDGER_DIR"] = str(run_dir / "ledger")

    # Two tool runs, two envelope run_ids.
    run_a = _run_chain("chain-a", run_dir)
    run_b = _run_chain("chain-b", run_dir)
    print(f"chain-a run_id={run_a}")
    print(f"chain-b run_id={run_b}")
    print()

    # Mission 1: both envelopes exist — completes.
    m1 = MissionSession(
        "Audit the vendor memo and the bad draft.",
        slug="wrapped-demo",
    )
    m1.plan(["Vendor memo audit", "Bad draft scan"], require_evidence=True)
    m1.start_executing()
    m1.record_evidence("Vendor memo audit", run_a)
    m1.complete_milestone("Vendor memo audit")
    m1.record_evidence("Bad draft scan", run_b)
    m1.complete_milestone("Bad draft scan")
    print("--- mission 1: evidence ---")
    print(m1.evidence_report())
    m1.begin_verification()
    m1.gate.check_all()
    m1.finish()
    print(f"mission 1: state={m1.machine.state} (DONE)")
    print()

    # Mission 2: one envelope missing — refused at the gate.
    m2 = MissionSession(
        "Audit the vendor memo and the bad draft.",
        slug="wrapped-demo-refused",
    )
    m2.plan(["Vendor memo audit", "Bad draft scan"], require_evidence=True)
    m2.start_executing()
    m2.record_evidence("Vendor memo audit", run_a)
    m2.complete_milestone("Vendor memo audit")
    m2.complete_milestone("Bad draft scan")  # no evidence recorded
    print("--- mission 2: evidence ---")
    print(m2.evidence_report())
    m2.begin_verification()
    m2.gate.check_all()
    try:
        m2.finish()
    except TransitionError as exc:
        print(f"mission 2: REFUSED at the gate — {exc}")
        print(f"mission 2: state={m2.machine.state} (still VERIFYING)")
    else:  # pragma: no cover — the refusal is the point
        print("mission 2: UNEXPECTED — finished without evidence")
        return 1
    print()
    print(f"run dir: {run_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
