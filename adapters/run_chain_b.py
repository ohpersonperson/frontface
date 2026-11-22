"""Demo chain B — postmo -> pressit, stub backend, no key, no network.

Runs the audit draft from audit/examples/bad-draft.txt (verbatim) with
the restatement from audit/examples/bad-restatement.txt (verbatim, so
the D5 softening comparison is checked, not "not-checked"): postmo
scans the draft, the adapter turns the scan report into a pressit
field, pressit runs against a canned stub artifact. Proves wiring, not
real interrogation — every pressit result here carries backend.stub:
true.

An EvasionHalt is a normal, reportable outcome, not a crash: if the
field carries evasion cues the chain stops with the envelopes written
so far and exit code 0. After the chain, a separate halt probe (its
own run_id, not part of the chain) exercises the halt path on a
cue-bearing field and reports it. A zero-flag draft stops the chain
with a reason — see the adapter test, which asserts it.

Writes, under <run_dir>/<YYYY-MM-DD>/<run_id>/ (default run_dir
./frontface-runs, override with FRONTFACE_RUN_DIR):
  step-1-postmo-scan-report.json, step-2-pressit-state-artifact.json,
  records.jsonl (one envelope per line), chain.json (chain record).
Ledger lines go to <run_dir>/ledger unless FRONTFACE_LEDGER_DIR is
already set, so a demo never touches the operator's real ledger.

Usage:
    python3 adapters/run_chain_b.py [--run-dir DIR]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "audit" / "src"))
sys.path.insert(0, str(ROOT / "ifs" / "src"))
sys.path.insert(0, str(ROOT / "adapters"))

from postmo import scan_text  # noqa: E402
from postmo.envelope import (  # noqa: E402
    to_envelope as postmo_to_envelope,
    verify_envelope as verify_postmo_envelope,
)
from pressit import StubBackend, engine  # noqa: E402
from pressit.envelope import (  # noqa: E402
    halt_envelope,
    to_envelope as pressit_to_envelope,
    verify_envelope as verify_pressit_envelope,
)
from pressit.overlay import EvasionHalt, scan_evasion_cues  # noqa: E402
from pressit.protocol import FieldInput  # noqa: E402
from postmo_to_pressit import postmo_to_pressit  # noqa: E402

# --- Audit draft + restatement, verbatim from audit/examples/ -------------

DRAFT = (
    "He's a liar, that's the truth of it. He tackled you because he "
    "panicked, but I adored him anyway. Actually the whole thing was "
    "basically a misunderstanding."
)

RESTATEMENT = (
    "So what you're saying is it was all a mistake really. The real "
    "feeling underneath is just frustration."
)

# Canned stub artifact: 2 takes, 1 collision, 3 keys. Valid per the
# Key contract (validate_keys), so the stub proves the wiring, not the
# validator. The artifact is canned, not a real interrogation.
CANNED_ARTIFACT = {
    "meta": {"field": "Workplace dispute audit", "status": "INITIAL"},
    "field": {"objective": "o", "scope": "s"},
    "priorState": {"reference": None, "evaluations": []},
    "evidence": {"facts": [], "claims": [], "unknowns": []},
    "takes": [
        {"id": "A", "title": "Teller's account holds",
         "argument": "He tackled you. The teller's account is the record."},
        {"id": "B", "title": "Motive undetermined",
         "argument": "He panicked, says the teller — the why is not established."},
    ],
    "collisions": [
        {"pair": "A/B",
         "contradiction": "Is the tackle an account of what happened or a claim about why?",
         "premiseFailure": "A requires the teller's account to settle the why.",
         "discriminator": "Whether the teller ever stated the why themselves."},
    ],
    "keys": [
        {"statement": "He tackled you.",
         "classification": "ESTABLISHED", "evidence": "CLAIM #1",
         "confidence": "HIGH",
         "vulnerability": "Established only for the teller's account; no independent corroboration.",
         "falsifier": "A second account saying no tackle happened."},
        {"statement": "He panicked, says the teller.",
         "classification": "PLAUSIBLE", "evidence": "UNKNOWN #1",
         "confidence": "MODERATE",
         "vulnerability": "The why was supplied by the auditor, not the teller.",
         "falsifier": "The teller stating the why in their own words."},
        {"statement": "I adored him anyway.",
         "classification": "STRONGLY INFERRED", "evidence": "FACT #1",
         "confidence": "HIGH",
         "vulnerability": "Affection and the tackle are held in parallel; neither resolves the other.",
         "falsifier": "A statement that the affection was withdrawn after the tackle."},
    ],
    "surprise": "The dispute is held, not resolved: the tackle and the affection stand side by side.",
    "synthesis": {
        "establishedGround": "A tackle happened; affection persisted.",
        "survivingModel": "Hold both: the tackle and the affection, without resolving them.",
        "remainingUncertainties": "Why the tackle happened; what the misunderstanding was.",
        "primaryNextTarget": "Ask the teller for the why in their own words.",
    },
}


def _write_chain_files(run_dir: Path, run_id: str, envelopes: list,
                       status: str, adapter_log: dict) -> Path:
    date = datetime.now(timezone.utc).date().isoformat()
    directory = run_dir / date / run_id
    directory.mkdir(parents=True, exist_ok=True)
    with open(directory / "records.jsonl", "w", encoding="utf-8") as f:
        for env in envelopes:
            f.write(json.dumps(env) + "\n")
    chain = {
        "chain": "B",
        "steps": ["postmo", "pressit"],
        "run_id": run_id,
        "status": status,
        "adapter": adapter_log,
        "envelopes": [env["id"] for env in envelopes],
        "ts": datetime.now(timezone.utc).isoformat(),
    }
    (directory / "chain.json").write_text(
        json.dumps(chain, indent=2), encoding="utf-8"
    )
    return directory


def main() -> int:
    ap = argparse.ArgumentParser(description="Demo chain B: postmo -> pressit (stub).")
    ap.add_argument("--run-dir", default=None,
                    help="run directory (default ./frontface-runs, or FRONTFACE_RUN_DIR)")
    args = ap.parse_args()

    run_dir = Path(args.run_dir or os.environ.get("FRONTFACE_RUN_DIR", "./frontface-runs"))
    if "FRONTFACE_LEDGER_DIR" not in os.environ:
        os.environ["FRONTFACE_LEDGER_DIR"] = str(run_dir / "ledger")
    run_id = str(uuid.uuid4())
    print(f"chain B  run_id={run_id}")

    # Step 1 — postmo.
    report = scan_text(DRAFT, restatement=RESTATEMENT)
    env1 = postmo_to_envelope(
        report, draft_text=DRAFT, restatement=RESTATEMENT,
        run_id=run_id, run_dir=run_dir, step=1,
    )
    print(f"step 1  postmo  envelope {env1['id'][:16]}…  "
          f"summary={env1['summary']}  "
          f"verify={verify_postmo_envelope(env1)}")

    # Adapter.
    try:
        field_input, adapter_log = postmo_to_pressit(report, DRAFT)
    except ValueError as exc:
        directory = _write_chain_files(
            run_dir, run_id, [env1], "stopped-no-flags",
            {"reason": str(exc)},
        )
        print(f"adapter  STOPPED: {exc}")
        print(f"chain stopped with envelopes so far. run dir: {directory}")
        return 0
    print(f"adapter  field={len(field_input.field)} chars  "
          f"evidence={adapter_log['evidence_count']}  "
          f"field_sentences={adapter_log['field_sentences']}  "
          f"subordinators={adapter_log['subordinators']}  "
          f"verdict_words={adapter_log['verdict_words']}")
    print(f"pre-scan  field cues={scan_evasion_cues(field_input.field)}  "
          f"draft cues={scan_evasion_cues(DRAFT)}")

    # Step 2 — pressit on the stub backend.
    backend = StubBackend(CANNED_ARTIFACT)
    prior = {"tool": "postmo", "run_id": run_id, "envelope_id": env1["id"]}
    try:
        result = engine.run(field_input, backend)
    except EvasionHalt as halt:
        env2 = halt_envelope(
            field_input, halt.cues, backend=backend, run_id=run_id,
            prior=prior, run_dir=run_dir, step=2,
        )
        directory = _write_chain_files(
            run_dir, run_id, [env1, env2], "halted", adapter_log
        )
        print(f"step 2  pressit  HALTED — evasion cues: {halt.cues}")
        print(f"        halt envelope {env2['id'][:16]}…  verify={verify_pressit_envelope(env2)}")
        print(f"chain stopped cleanly with envelopes so far. run dir: {directory}")
        return 0
    if not result.ok:
        print(f"step 2  pressit  FAILED: {result.error}", file=sys.stderr)
        return 1
    env2 = pressit_to_envelope(
        field_input, result, backend=backend, run_id=run_id,
        prior=prior, run_dir=run_dir, step=2,
    )
    print(f"step 2  pressit  envelope {env2['id'][:16]}…  "
          f"takes={env2['summary']['takes']} collisions={env2['summary']['collisions']} "
          f"keys={env2['summary']['keys']}  stub={env2['backend']['stub']}  "
          f"verify={verify_pressit_envelope(env2)}")
    directory = _write_chain_files(
        run_dir, run_id, [env1, env2], "ok", adapter_log
    )

    # Halt probe (separate run_id, not part of the chain): exercise the
    # EvasionHalt path on a cue-bearing field and report it.
    probe_id = str(uuid.uuid4())
    probe_field = FieldInput(field="mistakes were made in the scoping phase")
    try:
        engine.run(probe_field, backend)
        print("halt probe  UNEXPECTED: cue-bearing field did not halt")
    except EvasionHalt as halt:
        probe_env = halt_envelope(
            probe_field, halt.cues, backend=backend, run_id=probe_id,
            run_dir=run_dir, step=1,
        )
        print(f"halt probe  EvasionHalt caught, cues={halt.cues}  "
              f"envelope {probe_env['id'][:16]}…  "
              f"verify={verify_pressit_envelope(probe_env)}")

    print(f"chain B complete. run dir: {directory}")
    print("stub run — canned artifact. No model was called.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
