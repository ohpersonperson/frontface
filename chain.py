#!/usr/bin/env python3
"""Chain runner — one command per named chain, in-process, stub only.

Reads a chain spec (JSON: ordered steps, tool + input ref), runs each
step in-process, passes envelopes to the adapters, writes the run
directory + records.jsonl, and stops on the first non-ok step with
the envelopes written so far.

A halt (EvasionHalt) and a zero-flag stop are NORMAL outcomes, not
crashes: the chain stops, the halt/stop is recorded in chain.json,
and the exit code is 0. A real failure (bad spec, adapter error other
than zero flags, engine run failure, missing canned record) exits 1.
A metacog stand-down is a result, not a stop — the other Keys still
run.

Specs live in ./chain-specs/ (chain-a.json, chain-b.json,
chain-c.json). A spec path may also be given directly.

Usage:
    python3 chain.py chain-a [--run-dir DIR]
    python3 chain.py chain-specs/chain-b.json [--run-dir DIR]
    python3 chain.py --list

Run layout (INTEROP.md §1.7): <run_dir>/<YYYY-MM-DD>/<run_id>/
  step-<n>-<source>-<kind>.json  (one file per envelope)
  records.jsonl                  (one envelope per line, in order)
  chain.json                     (the chain spec: name, steps, run_id,
                                  status, adapter logs, envelope ids)
Ledger lines go to <run_dir>/ledger unless FRONTFACE_LEDGER_DIR is
already set, so a demo never touches the operator's real ledger.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "probe-forge" / "src"))
sys.path.insert(0, str(ROOT / "ifs" / "src"))
sys.path.insert(0, str(ROOT / "audit" / "src"))
sys.path.insert(0, str(ROOT / "metacog" / "src"))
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
from fairit_to_pressit import fairit_to_pressit  # noqa: E402
from metacog import StubBackend as MetacogStub, run as metacog_run  # noqa: E402
from metacog.envelope import (  # noqa: E402
    to_envelope as metacog_to_envelope,
    verify_envelope as verify_metacog_envelope,
)
from postmo import Correction as PostmoCorrection, scan_text  # noqa: E402
from postmo.envelope import (  # noqa: E402
    to_envelope as postmo_to_envelope,
    verify_envelope as verify_postmo_envelope,
)
from postmo_to_pressit import postmo_to_pressit  # noqa: E402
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
from run_chain_c import CANNED_METACOG  # noqa: E402

SPEC_DIR = ROOT / "chain-specs"

# Adapter registry: (previous tool, next tool) -> adapter function.
# pressit -> metacog fans out: one ReasoningInput per Key.
ADAPTERS = {
    ("fairit", "pressit"): fairit_to_pressit,
    ("postmo", "pressit"): postmo_to_pressit,
    ("pressit", "metacog"): pressit_key_to_metacog,
}


class ChainError(Exception):
    """A real chain failure: bad spec, missing input, engine failure."""


def _load_spec(name_or_path: str) -> tuple[str, dict]:
    path = Path(name_or_path)
    if path.suffix == ".json" and path.is_file():
        return path.stem, json.loads(path.read_text(encoding="utf-8"))
    candidate = SPEC_DIR / f"{name_or_path}.json"
    if candidate.is_file():
        return name_or_path, json.loads(candidate.read_text(encoding="utf-8"))
    raise ChainError(
        f"no chain spec {name_or_path!r} "
        f"(looked for {candidate} and {path})"
    )


def _validate_spec(spec: dict) -> None:
    if not isinstance(spec.get("steps"), list) or not spec["steps"]:
        raise ChainError("spec needs a non-empty 'steps' list")
    prev_tool = None
    for i, step in enumerate(spec["steps"], 1):
        tool = step.get("tool")
        if tool not in ("fairit", "postmo", "pressit", "metacog"):
            raise ChainError(f"step {i}: unknown tool {tool!r}")
        if i == 1:
            if "input" not in step:
                raise ChainError(f"step {i}: first step needs a literal 'input'")
        else:
            if "from_adapter" not in step and "input" not in step:
                raise ChainError(
                    f"step {i}: needs 'from_adapter' or a literal 'input'"
                )
            if "from_adapter" in step and (prev_tool, tool) not in ADAPTERS:
                raise ChainError(
                    f"step {i}: no adapter from {prev_tool!r} to {tool!r}"
                )
        prev_tool = tool


def _run_fairit(inp: dict, run_id: str, run_dir: Path, step: int,
                prior: dict | None) -> tuple[dict, object]:
    ground = GroundMap(
        tensions=[HeldTension(t) for t in inp["tensions"]],
        person_states=[PersonState(d, w, s) for d, w, s in inp["person_states"]],
        corrections=[Correction(k, t) for k, t in inp["corrections"]],
    )
    evidence = {k: tuple(v) for k, v in inp.get("evidence", {}).items()}
    flags = scan_and_test(inp["memo"], evidence)
    brief = AuditBrief(
        case_name=inp.get("case_name", "memo audit"), ground=ground,
        records=[f.record for f in flags], seeds=list(inp.get("seeds", [])),
    )
    env = fairit_to_envelope(
        brief,
        input_data={
            "memo": inp["memo"],
            "tensions": list(inp["tensions"]),
            "person_states": [list(r) for r in inp["person_states"]],
            "corrections": [list(r) for r in inp["corrections"]],
            "evidence": {k: list(v) for k, v in inp.get("evidence", {}).items()},
        },
        run_id=run_id, run_dir=run_dir, step=step, prior=prior,
    )
    print(f"step {step}  fairit  envelope {env['id'][:16]}…  "
          f"verdicts={env['summary']['verdicts']} seeds={env['summary']['seeds']}  "
          f"verify={verify_fairit_envelope(env)}")
    return env, brief


def _run_postmo(inp: dict, run_id: str, run_dir: Path, step: int,
                prior: dict | None) -> tuple[dict, object]:
    typed = [PostmoCorrection(kind=k, text=t) for k, t in inp.get("typed", [])]
    report = scan_text(
        inp["draft"], restatement=inp.get("restatement", ""), typed=typed
    )
    env = postmo_to_envelope(
        report, draft_text=inp["draft"],
        restatement=inp.get("restatement", ""),
        run_id=run_id, run_dir=run_dir, step=step, prior=prior,
    )
    print(f"step {step}  postmo  envelope {env['id'][:16]}…  "
          f"summary={env['summary']}  verify={verify_postmo_envelope(env)}")
    return env, (report, inp["draft"], typed)


def _run_pressit(field_input: FieldInput, run_id: str, run_dir: Path,
                 step: int, prior: dict | None) -> tuple[dict, object]:
    backend = PressitStub(CANNED_ARTIFACT)
    result = pressit_engine.run(field_input, backend)
    if not result.ok:
        raise ChainError(f"pressit run failed: {result.error}")
    env = pressit_to_envelope(
        field_input, result, backend=backend,
        run_id=run_id, run_dir=run_dir, step=step, prior=prior,
    )
    summary = env["summary"]
    print(f"step {step}  pressit  envelope {env['id'][:16]}…  "
          f"takes={summary['takes']} collisions={summary['collisions']} "
          f"keys={summary['keys']}  verify={verify_pressit_envelope(env)}")
    return env, result.artifact


def _run_metacog_fanout(artifact: dict, run_id: str, run_dir: Path,
                        start_step: int, prior: dict | None,
                        envelopes: list, adapter_logs: list) -> tuple[list, dict | None, int]:
    """One metacog run per pressit Key. A stand-down is a result, not
    a stop — the other Keys still run. Returns (new envelopes, last
    prior, next step number)."""
    keys = artifact["keys"]
    for i, key in enumerate(keys):
        step = start_step + i
        if i >= len(CANNED_METACOG):
            raise ChainError(
                f"no canned metacog record for Key {i + 1} "
                f"({key['statement'][:60]!r}); refusing to invent one"
            )
        reasoning_input, log = pressit_key_to_metacog(key)
        backend = MetacogStub(CANNED_METACOG[i])
        result = metacog_run(reasoning_input, backend)
        if not result.ok:
            raise ChainError(f"metacog run for Key {i + 1} failed: {result.error}")
        env = metacog_to_envelope(
            reasoning_input, result, backend=backend,
            run_id=run_id, run_dir=run_dir, step=step, prior=prior,
        )
        summary = env["summary"]
        if summary.get("stand_down"):
            print(f"step {step}  metacog Key {i + 1}  STAND DOWN  "
                  f"envelope {env['id'][:16]}…  verify={verify_metacog_envelope(env)}")
        else:
            print(f"step {step}  metacog Key {i + 1}  envelope {env['id'][:16]}…  "
                  f"confidence {summary['confidence_before']}→{summary['confidence_after']}  "
                  f"broken={summary['broken']}  verify={verify_metacog_envelope(env)}")
        envelopes.append(env)
        adapter_logs.append({"step": step, "key": i + 1, **log})
        prior = env
    return envelopes, prior, start_step + len(keys)


def _write_chain_files(run_dir: Path, run_id: str, name: str, spec: dict,
                       envelopes: list, status: str, adapter_logs: list,
                       stopped_at_step: int | None, error: str | None) -> Path:
    date = datetime.now(timezone.utc).date().isoformat()
    directory = run_dir / date / run_id
    directory.mkdir(parents=True, exist_ok=True)
    with open(directory / "records.jsonl", "w", encoding="utf-8") as f:
        for env in envelopes:
            f.write(json.dumps(env) + "\n")
    chain = {
        "chain": name,
        "steps": [s["tool"] for s in spec["steps"]],
        "run_id": run_id,
        "status": status,
        "adapter": adapter_logs,
        "envelopes": [env["id"] for env in envelopes],
        "stopped_at_step": stopped_at_step,
        "error": error,
        "ts": datetime.now(timezone.utc).isoformat(),
    }
    (directory / "chain.json").write_text(
        json.dumps(chain, indent=2), encoding="utf-8"
    )
    return directory


def run_chain(name: str, spec: dict, run_dir: Path) -> tuple[int, Path]:
    """Run one chain spec. Returns (exit_code, run directory)."""
    if "FRONTFACE_LEDGER_DIR" not in os.environ:
        os.environ["FRONTFACE_LEDGER_DIR"] = str(run_dir / "ledger")
    run_id = str(uuid.uuid4())
    print(f"{name}  run_id={run_id}")
    envelopes: list = []
    adapter_logs: list = []
    prior: dict | None = None
    prev_tool: str | None = None
    prev_artifact: object = None
    step_no = 0
    status = "ok"
    stopped_at: int | None = None
    error: str | None = None

    try:
        for spec_step in spec["steps"]:
            tool = spec_step["tool"]
            if "from_adapter" in spec_step:
                adapter = ADAPTERS[(prev_tool, tool)]
                if tool == "pressit":
                    if prev_tool == "fairit":
                        field_input, log = adapter(prev_artifact, overlay=False)
                    else:  # postmo
                        report, draft_text, typed = prev_artifact
                        field_input, log = adapter(
                            report, draft_text, typed=typed, overlay=False
                        )
                    adapter_logs.append(log)
                    step_no += 1
                    try:
                        env, artifact = _run_pressit(
                            field_input, run_id, run_dir, step_no, prior
                        )
                    except EvasionHalt as halt:
                        env = halt_envelope(
                            field_input, halt.cues, backend=PressitStub(CANNED_ARTIFACT),
                            run_id=run_id, run_dir=run_dir, step=step_no, prior=prior,
                        )
                        print(f"step {step_no}  pressit  HALTED — evasion cues: {halt.cues}")
                        print(f"        halt envelope {env['id'][:16]}…  "
                              f"verify={verify_pressit_envelope(env)}")
                        envelopes.append(env)
                        status = "halted"
                        stopped_at = step_no
                        break
                    envelopes.append(env)
                    prior, prev_artifact = env, artifact
                elif tool == "metacog":
                    step_no += 1
                    envelopes, prior, step_no = _run_metacog_fanout(
                        prev_artifact, run_id, run_dir, step_no, prior,
                        envelopes, adapter_logs,
                    )
                    step_no -= 1  # _run_metacog_fanout returns next step
                    prev_artifact = None
                else:  # pragma: no cover — no adapter fans into fairit/postmo
                    raise ChainError(f"no adapter path into {tool!r}")
            else:
                step_no += 1
                if tool == "fairit":
                    env, artifact = _run_fairit(
                        spec_step["input"], run_id, run_dir, step_no, prior
                    )
                elif tool == "postmo":
                    env, artifact = _run_postmo(
                        spec_step["input"], run_id, run_dir, step_no, prior
                    )
                elif tool == "pressit":
                    inp = spec_step["input"]
                    field_input = FieldInput(
                        field=inp["field"], mode=inp.get("mode", "standard"),
                        overlay=inp.get("overlay", False),
                        evidence=[
                            EvidenceItem(e["text"], e["tag"])
                            for e in inp.get("evidence", [])
                        ],
                    )
                    try:
                        env, artifact = _run_pressit(
                            field_input, run_id, run_dir, step_no, prior
                        )
                    except EvasionHalt as halt:
                        env = halt_envelope(
                            field_input, halt.cues, backend=PressitStub(CANNED_ARTIFACT),
                            run_id=run_id, run_dir=run_dir, step=step_no, prior=prior,
                        )
                        print(f"step {step_no}  pressit  HALTED — evasion cues: {halt.cues}")
                        envelopes.append(env)
                        status = "halted"
                        stopped_at = step_no
                        break
                    envelopes.append(env)
                    prior, prev_artifact = env, artifact
                    prev_tool = tool
                    continue
                else:  # metacog with a literal input is not a chain step
                    raise ChainError(
                        "metacog steps come from the pressit adapter, "
                        "never from a literal input"
                    )
                envelopes.append(env)
                prior, prev_artifact = env, artifact
            prev_tool = tool
    except ValueError as exc:
        # Adapter refusals (zero flags, invalid Key) stop the chain
        # with a reason, not a crash.
        error = str(exc)
        status = "stopped-no-flags" if "no flags" in error else "failed"
        stopped_at = step_no + 1
        print(f"chain stopped: {error}")
    except ChainError as exc:
        error = str(exc)
        status = "failed"
        stopped_at = step_no + 1
        print(f"chain failed: {error}")

    directory = _write_chain_files(
        run_dir, run_id, name, spec, envelopes, status, adapter_logs,
        stopped_at, error,
    )
    print(f"{name}  status={status}  envelopes={len(envelopes)}  dir={directory}")
    return (0 if status in ("ok", "halted", "stopped-no-flags") else 1), directory


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("chain", nargs="?", help="chain name (chain-a) or spec path")
    ap.add_argument("--run-dir", default=None,
                    help="run directory (default ./frontface-runs, or FRONTFACE_RUN_DIR)")
    ap.add_argument("--list", action="store_true", help="list the named chains")
    args = ap.parse_args()

    if args.list:
        for spec_file in sorted(SPEC_DIR.glob("*.json")):
            print(spec_file.stem)
        return 0
    if not args.chain:
        ap.error("give a chain name, a spec path, or --list")

    try:
        name, spec = _load_spec(args.chain)
        _validate_spec(spec)
    except (ChainError, json.JSONDecodeError, KeyError) as exc:
        print(f"chain.py: {exc}", file=sys.stderr)
        return 1

    run_dir = Path(
        args.run_dir or os.environ.get("FRONTFACE_RUN_DIR", "./frontface-runs")
    )
    code, _ = run_chain(name, spec, run_dir)
    return code


if __name__ == "__main__":
    sys.exit(main())
