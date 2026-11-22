"""Demo chain C — pressit -> metacog, stub backends, no key, no network.

Closes the loop: pressit's surviving Keys become metacog's
ReasoningInput, one metacog run per Key. Proves wiring, not real
interrogation — every engine result here carries backend.stub: true.

Step 1 runs pressit on the vendor field (the exact field text from
plan part 2 §1.9 — the two fairit seeds joined) against the canned
stub artifact from run_chain_a.py. Steps 2–4 run metacog once per Key
against canned stub records: Key 1 collides (weakened), Key 2 stands
down, Key 3 breaks (demotion). A stand-down on one Key does not stop
the other Keys — it is a result, not a chain failure.

Writes, under <run_dir>/<YYYY-MM-DD>/<run_id>/ (default run_dir
./frontface-runs, override with FRONTFACE_RUN_DIR):
  step-1-pressit-state-artifact.json,
  step-2-metacog-collision-record.json,
  step-3-metacog-collision-record.json,
  step-4-metacog-collision-record.json,
  records.jsonl (one envelope per line), chain.json (chain record).
Ledger lines go to <run_dir>/ledger unless FRONTFACE_LEDGER_DIR is
already set, so a demo never touches the operator's real ledger.

Usage:
    python3 adapters/run_chain_c.py [--run-dir DIR]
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
sys.path.insert(0, str(ROOT / "ifs" / "src"))
sys.path.insert(0, str(ROOT / "metacog" / "src"))
sys.path.insert(0, str(ROOT / "adapters"))

from metacog import StubBackend, engine as metacog_engine  # noqa: E402
from metacog.envelope import (  # noqa: E402
    to_envelope as metacog_to_envelope,
    verify_envelope as verify_metacog_envelope,
)
from pressit import EvidenceItem, StubBackend as PressitStub, engine as pressit_engine  # noqa: E402
from pressit.envelope import (  # noqa: E402
    halt_envelope,
    to_envelope as pressit_to_envelope,
    verify_envelope as verify_pressit_envelope,
)
from pressit.overlay import EvasionHalt  # noqa: E402
from pressit.protocol import FieldInput  # noqa: E402
from pressit_to_metacog import pressit_key_to_metacog  # noqa: E402
from run_chain_a import CANNED_ARTIFACT  # noqa: E402

# The vendor field, exactly as adapter A builds it (plan part 2 §1.9).
FIELD_TEXT = (
    "The vendor is managing the relationship, not the delivery: language "
    "erases actors exactly where accountability would attach. The "
    "'learnings' frame converts a missed contract into process "
    "improvement — watch whether a new date ever appears."
)
EVIDENCE = [
    EvidenceItem(
        "The contract promised delivery September 1. Nothing was delivered by October.",
        "FACT",
    ),
    EvidenceItem(
        "The memo says the team is committed to excellence. No named person takes responsibility for the miss.",
        "CLAIM",
    ),
]

# Canned metacog records, one per Key. Each countermodel clears the
# 40-word steelman check (see metacog/tests/test_envelope.py) — the
# check runs on the countermodel text, not on the user message.
COUNTERMODEL_KEY_1 = (
    "The strongest opposing case has three premises. Premise one: the vendor's "
    "delivery record shows the September 1 date was never in the signed contract "
    "— the data shows the contract promised delivery in the third quarter without "
    "a fixed date, because the statement of work lists September 1 as a target, "
    "not a deadline. Premise two: the language argument reverses under measurement. "
    "The evidence from the internal emails shows the project manager named the "
    "scoping cut explicitly, so the mechanism attributed to language erasure is "
    "actually a documented decision. Premise three: the relationship framing is "
    "weaker than claimed — three documented status meetings in the last quarter "
    "covered delivery dates directly, instead of avoiding them. Therefore the "
    "conclusion rests on a misread contract date, a misattributed mechanism, and "
    "a weaker framing premise, and managing the relationship is not the whole story."
)

COUNTERMODEL_KEY_3 = (
    "The strongest opposing case has three premises. Premise one: the memo does "
    "name a person — the data shows the vendor project manager signed the memo, "
    "because the signature block carries the name and the role. Premise two: "
    "responsibility is not erased by passive voice alone. The evidence from the "
    "meeting record shows the manager accepted the scoping decision in writing, "
    "so the mechanism is a documented choice, not evasion. Premise three: the "
    "miss has a named owner in the contract itself — the statement of work assigns "
    "delivery to the vendor lead, instead of leaving it unassigned. Therefore the "
    "claim that no named person takes responsibility fails against the signature, "
    "the meeting record, and the contract, and the responsibility premise is broken."
)

CANNED_METACOG = [
    {
        "triggers": ["stakes", "contradiction-present"],
        "countermodel": COUNTERMODEL_KEY_1,
        "assumptions": [
            {"text": "The September 1 contract promise is as stated", "kind": "load-bearing"},
            {"text": "The vendor's language erases actors", "kind": "load-bearing"},
            {"text": "The team is committed to excellence", "kind": "structural"},
        ],
        "collisions": [
            {"assumption": "The September 1 contract promise is as stated",
             "attack": "The statement of work lists September 1 as a target, not a deadline.",
             "result": "weakened"},
            {"assumption": "The vendor's language erases actors",
             "attack": "Internal emails name the scoping cut explicitly.",
             "result": "survives"},
        ],
        "confidence_before": 85,
        "confidence_after": 60,
        "demotions": [],
        "surprise": "The contract date and the language mechanism are independent — the date was a target, the erasure was a documented decision.",
    },
    {"stand_down": True},
    {
        "triggers": ["stakes", "contradiction-present"],
        "countermodel": COUNTERMODEL_KEY_3,
        "assumptions": [
            {"text": "No memo names a person responsible", "kind": "load-bearing"},
        ],
        "collisions": [
            {"assumption": "No memo names a person responsible",
             "attack": "The memo's signature block names the vendor project manager.",
             "result": "broken"},
        ],
        "confidence_before": 85,
        "confidence_after": 35,
        "demotions": [],
        "surprise": "The signature block is the finding — responsibility was named, not erased.",
    },
]


def _write_chain_files(run_dir: Path, run_id: str, envelopes: list,
                       status: str, adapter_logs: list) -> Path:
    date = datetime.now(timezone.utc).date().isoformat()
    directory = run_dir / date / run_id
    directory.mkdir(parents=True, exist_ok=True)
    with open(directory / "records.jsonl", "w", encoding="utf-8") as f:
        for env in envelopes:
            f.write(json.dumps(env) + "\n")
    chain = {
        "chain": "C",
        "steps": ["pressit"] + ["metacog"] * (len(envelopes) - 1),
        "run_id": run_id,
        "status": status,
        "adapters": adapter_logs,
        "envelopes": [env["id"] for env in envelopes],
        "ts": datetime.now(timezone.utc).isoformat(),
    }
    (directory / "chain.json").write_text(
        json.dumps(chain, indent=2), encoding="utf-8"
    )
    return directory


def main() -> int:
    ap = argparse.ArgumentParser(description="Demo chain C: pressit -> metacog (stub).")
    ap.add_argument("--run-dir", default=None,
                    help="run directory (default ./frontface-runs, or FRONTFACE_RUN_DIR)")
    args = ap.parse_args()

    run_dir = Path(args.run_dir or os.environ.get("FRONTFACE_RUN_DIR", "./frontface-runs"))
    if "FRONTFACE_LEDGER_DIR" not in os.environ:
        os.environ["FRONTFACE_LEDGER_DIR"] = str(run_dir / "ledger")
    run_id = str(uuid.uuid4())
    print(f"chain C  run_id={run_id}")

    # Step 1 — pressit on the stub backend.
    field_input = FieldInput(field=FIELD_TEXT, mode="standard", overlay=False,
                             evidence=list(EVIDENCE))
    pressit_backend = PressitStub(CANNED_ARTIFACT)
    try:
        result = pressit_engine.run(field_input, pressit_backend)
    except EvasionHalt as halt:
        env1 = halt_envelope(
            field_input, halt.cues, backend=pressit_backend, run_id=run_id,
            run_dir=run_dir, step=1,
        )
        directory = _write_chain_files(run_dir, run_id, [env1], "halted", [])
        print(f"step 1  pressit  HALTED — evasion cues: {halt.cues}")
        print(f"chain stopped cleanly with envelopes so far. run dir: {directory}")
        return 0
    if not result.ok:
        print(f"step 1  pressit  FAILED: {result.error}", file=sys.stderr)
        return 1
    env1 = pressit_to_envelope(
        field_input, result, backend=pressit_backend, run_id=run_id,
        run_dir=run_dir, step=1,
    )
    print(f"step 1  pressit  envelope {env1['id'][:16]}…  "
          f"takes={env1['summary']['takes']} collisions={env1['summary']['collisions']} "
          f"keys={env1['summary']['keys']}  stub={env1['backend']['stub']}  "
          f"verify={verify_pressit_envelope(env1)}")

    # Steps 2–4 — one metacog run per Key.
    envelopes = [env1]
    adapter_logs: list[dict] = []
    prior = {"tool": "pressit", "run_id": run_id, "envelope_id": env1["id"]}
    keys = result.artifact["keys"]
    if len(keys) != len(CANNED_METACOG):
        print(f"step 1 produced {len(keys)} keys but {len(CANNED_METACOG)} "
              "canned metacog records exist", file=sys.stderr)
        return 1
    for i, (key, canned) in enumerate(zip(keys, CANNED_METACOG)):
        reasoning_input, log = pressit_key_to_metacog(key)
        adapter_logs.append(log)
        backend = StubBackend(canned)
        mc_result = metacog_engine.run(reasoning_input, backend)
        if not mc_result.ok:
            print(f"step {i + 2}  metacog  FAILED: {mc_result.error}",
                  file=sys.stderr)
            directory = _write_chain_files(
                run_dir, run_id, envelopes, "failed", adapter_logs
            )
            print(f"chain stopped with envelopes so far. run dir: {directory}")
            return 1
        env = metacog_to_envelope(
            reasoning_input, mc_result, backend=backend, run_id=run_id,
            prior=prior, run_dir=run_dir, step=i + 2,
        )
        envelopes.append(env)
        prior = {"tool": "metacog", "run_id": run_id, "envelope_id": env["id"]}
        summary = env["summary"]
        if summary["stand_down"]:
            print(f"step {i + 2}  metacog  key {i + 1}  STAND DOWN — no thresholds "
                  f"tripped (a result, not a failure)  envelope {env['id'][:16]}…  "
                  f"verify={verify_metacog_envelope(env)}")
        else:
            print(f"step {i + 2}  metacog  key {i + 1}  envelope {env['id'][:16]}…  "
                  f"collisions={summary['collisions']} broken={summary['broken']} "
                  f"confidence {summary['confidence_before']}→{summary['confidence_after']}  "
                  f"stub={env['backend']['stub']}  verify={verify_metacog_envelope(env)}")

    directory = _write_chain_files(run_dir, run_id, envelopes, "ok", adapter_logs)
    print(f"chain C complete. run dir: {directory}")
    print("stub runs — canned records. No model was called.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
