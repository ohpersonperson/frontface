"""Demo chain A — fairit -> pressit, stub backend, no key, no network.

Runs the vendor-memo scenario (verbatim from
probe-forge/examples/run_cycle.py): fairit audits the memo, the
adapter turns the brief into a pressit field, pressit runs against a
canned stub artifact. Proves wiring, not real interrogation — every
pressit result here carries backend.stub: true.

An EvasionHalt is a normal, reportable outcome, not a crash: if the
field carries evasion cues the chain stops with the envelopes written
so far and exit code 0. After a successful chain, a separate halt
probe (its own run_id, not part of the chain) exercises the halt path
on a cue-bearing field and reports it.

Writes, under <run_dir>/<YYYY-MM-DD>/<run_id>/ (default run_dir
./frontface-runs, override with FRONTFACE_RUN_DIR):
  step-1-fairit-audit-brief.json, step-2-pressit-state-artifact.json,
  records.jsonl (one envelope per line), chain.json (chain record).
Ledger lines go to <run_dir>/ledger unless FRONTFACE_LEDGER_DIR is
already set, so a demo never touches the operator's real ledger.

Usage:
    python3 adapters/run_chain_a.py [--run-dir DIR]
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
sys.path.insert(0, str(ROOT / "probe-forge" / "src"))
sys.path.insert(0, str(ROOT / "ifs" / "src"))
sys.path.insert(0, str(ROOT / "adapters"))

from fairit import (  # noqa: E402
    AuditBrief,
    Correction,
    GroundMap,
    HeldTension,
    PersonState,
    scan_and_test,
    to_envelope as fairit_to_envelope,
)
from fairit.envelope import verify_envelope as verify_fairit_envelope  # noqa: E402
from pressit import StubBackend, engine  # noqa: E402
from pressit.envelope import (  # noqa: E402
    halt_envelope,
    to_envelope as pressit_to_envelope,
    verify_envelope as verify_pressit_envelope,
)
from pressit.overlay import EvasionHalt, scan_evasion_cues  # noqa: E402
from pressit.protocol import FieldInput  # noqa: E402
from fairit_to_pressit import fairit_to_pressit  # noqa: E402

# --- Vendor scenario, verbatim from probe-forge/examples/run_cycle.py ---

MEMO = (
    "Regarding the Q3 deliverables: mistakes were made in the scoping "
    "phase. We're going to circle back with stakeholders and leverage "
    "our learnings going forward. The team remains committed to excellence."
)

EVIDENCE = {
    "mistakes were made": (
        "the passive phrasing names no actor; internal emails name the PM "
        "who cut scoping short",
        "",
    ),
    "circle back": (
        "used to end the paragraph about the miss without giving a new date",
        "",
    ),
    "going forward": ("", ""),
}

TENSIONS = [
    "The contract promised delivery September 1. "
    "Nothing was delivered by October.",
    "The memo says the team is committed to excellence. "
    "No named person takes responsibility for the miss.",
]

PERSON_STATES = [
    ["2026-08-15", "vendor PM", "assuring: 'on track for September'"],
    ["2026-10-03", "vendor PM", "deflecting: memo issued, no new date"],
]

CORRECTIONS = [
    ["core-claim", "first said scoping was complete; now says it failed"],
]

SEEDS = [
    "The vendor is managing the relationship, not the delivery: "
    "language erases actors exactly where accountability would attach.",
    "The 'learnings' frame converts a missed contract into process "
    "improvement — watch whether a new date ever appears.",
]

# Canned stub artifact: 2 takes, 1 collision, 3 keys. Valid per the
# Key contract (validate_keys), so the stub proves the wiring, not the
# validator. The artifact is canned, not a real interrogation.
CANNED_ARTIFACT = {
    "meta": {"field": "Vendor Q3 delivery miss", "status": "INITIAL"},
    "field": {"objective": "o", "scope": "s"},
    "priorState": {"reference": None, "evaluations": []},
    "evidence": {"facts": [], "claims": [], "unknowns": []},
    "takes": [
        {"id": "A", "title": "Relationship management",
         "argument": "The vendor is managing the relationship, not the delivery."},
        {"id": "B", "title": "Process failure",
         "argument": "Scoping failed and no new date was set."},
    ],
    "collisions": [
        {"pair": "A/B",
         "contradiction": "Is the miss a relationship problem or a delivery problem?",
         "premiseFailure": "A requires the vendor to be acting in good faith on delivery.",
         "discriminator": "Whether a new delivery date ever appears."},
    ],
    "keys": [
        {"statement": "The vendor is managing the relationship, not the delivery.",
         "classification": "STRONGLY INFERRED", "evidence": "FACT #1",
         "confidence": "HIGH",
         "vulnerability": "Depends on the September 1 contract promise being as stated.",
         "falsifier": "A signed contract amendment moving delivery past September 1."},
        {"statement": "The 'learnings' frame converts a missed contract into process improvement.",
         "classification": "PLAUSIBLE", "evidence": "CLAIM #2",
         "confidence": "MODERATE",
         "vulnerability": "The memo never names a new delivery date, so the frame is untested.",
         "falsifier": "A memo naming a new, kept delivery date."},
        {"statement": "No named person takes responsibility for the miss.",
         "classification": "ESTABLISHED", "evidence": "FACT #1",
         "confidence": "HIGH",
         "vulnerability": "Established only for the memo text; internal emails may name an owner.",
         "falsifier": "A memo or email naming the person responsible for the miss."},
    ],
    "surprise": "The evasion is in the framing, not the facts: the memo concedes nothing while promising nothing.",
    "synthesis": {
        "establishedGround": "Contract promised September 1; nothing delivered by October.",
        "survivingModel": "Vendor manages the relationship, not the delivery.",
        "remainingUncertainties": "Whether a new date ever appears; who cut scoping short.",
        "primaryNextTarget": "Obtain a dated delivery commitment.",
    },
}


def _input_data() -> dict:
    return {
        "memo": MEMO,
        "tensions": list(TENSIONS),
        "person_states": [list(row) for row in PERSON_STATES],
        "corrections": [list(row) for row in CORRECTIONS],
        "evidence": {k: list(v) for k, v in EVIDENCE.items()},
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
        "chain": "A",
        "steps": ["fairit", "pressit"],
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
    ap = argparse.ArgumentParser(description="Demo chain A: fairit -> pressit (stub).")
    ap.add_argument("--run-dir", default=None,
                    help="run directory (default ./frontface-runs, or FRONTFACE_RUN_DIR)")
    args = ap.parse_args()

    run_dir = Path(args.run_dir or os.environ.get("FRONTFACE_RUN_DIR", "./frontface-runs"))
    if "FRONTFACE_LEDGER_DIR" not in os.environ:
        os.environ["FRONTFACE_LEDGER_DIR"] = str(run_dir / "ledger")
    run_id = str(uuid.uuid4())
    print(f"chain A  run_id={run_id}")

    # Step 1 — fairit.
    ground = GroundMap(
        tensions=[HeldTension(t) for t in TENSIONS],
        person_states=[PersonState(d, w, s) for d, w, s in PERSON_STATES],
        corrections=[Correction(kind, text) for kind, text in CORRECTIONS],
    )
    flags = scan_and_test(MEMO, EVIDENCE)
    brief = AuditBrief(
        case_name="vendor Q3 delivery miss", ground=ground,
        records=[f.record for f in flags], seeds=list(SEEDS),
    )
    env1 = fairit_to_envelope(
        brief, input_data=_input_data(), run_id=run_id,
        run_dir=run_dir, step=1,
    )
    print(f"step 1  fairit  envelope {env1['id'][:16]}…  "
          f"verdicts={env1['summary']['verdicts']} seeds={env1['summary']['seeds']}  "
          f"verify={verify_fairit_envelope(env1)}")

    # Adapter.
    field_input, adapter_log = fairit_to_pressit(brief, overlay=False)
    print(f"adapter  field={len(field_input.field)} chars  "
          f"evidence={adapter_log['evidence_count']}  "
          f"withheld_obfuscation={adapter_log['withheld_obfuscation']}")
    print(f"pre-scan  field cues={scan_evasion_cues(field_input.field)}  "
          f"memo cues={scan_evasion_cues(MEMO)}")

    # Step 2 — pressit on the stub backend.
    backend = StubBackend(CANNED_ARTIFACT)
    prior = {"tool": "fairit", "run_id": run_id, "envelope_id": env1["id"]}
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

    print(f"chain A complete. run dir: {directory}")
    print("stub run — canned artifact. No model was called.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
