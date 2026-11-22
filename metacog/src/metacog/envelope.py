"""Envelope writer for metacog — vendored per tool, stdlib only.

Follows the `ledger.py` vendoring pattern: a copy in each package, no
shared import, no new dependency. The shared core of every
`envelope.py` copy (canonical JSON, digest, id computation,
verification, file writing) must stay byte-identical across copies;
verify with `diff` before any release. There is no `vendor.sh` —
re-vendoring is a manual copy (see INTEROP.md).

An envelope is a local file, never a network payload. It carries
`input_digest`, never input text. The ledger is never changed by this
module: one `Ledger("metacog").record()` call per envelope, event =
envelope `kind`, summary = envelope summary plus run_id / envelope_id /
backend name.

The `stub` boolean on `backend` is what a consumer checks, not the
name string: `stub: true` means the record is canned, not a real
pressure test.
"""

from __future__ import annotations

import hashlib
import json
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .ledger import Ledger

ENVELOPE_VERSION = 1
SOURCE = "metacog"
KIND = "collision-record"


# --- Shared core (keep byte-identical across vendored copies) -------------


def canonical(obj: object) -> bytes:
    """Canonical JSON bytes: sorted keys, tight separators, UTF-8."""
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def envelope_id(
    *,
    v: int,
    ts: str,
    source: str,
    kind: str,
    run_id: str,
    input_digest: str,
    summary: dict,
) -> str:
    """Full 64-hex envelope identity. Never truncated."""
    return sha256_hex(
        canonical(
            {
                "v": v,
                "ts": ts,
                "source": source,
                "kind": kind,
                "run_id": run_id,
                "input_digest": input_digest,
                "summary": summary,
            }
        )
    )


def tool_version() -> str:
    """The owning package's __version__, resolved lazily (Ledger pattern)."""
    try:
        pkg = sys.modules.get(__package__ or "")
        return str(getattr(pkg, "__version__", "unknown"))
    except Exception:
        return "unknown"


def verify_envelope(env: dict) -> bool:
    """Recompute `id` from the envelope's own fields and compare.

    Refuses (returns False) on unknown version, missing fields, a
    mismatched id, or a `prior.run_id` that does not match `run_id`.
    Never repairs.
    """
    try:
        if env.get("v") != ENVELOPE_VERSION:
            return False
        for key in (
            "id", "ts", "source", "kind", "tool_version",
            "run_id", "input_digest", "summary", "backend",
            "artifact_markdown", "artifact_path", "prior", "next",
        ):
            if key not in env:
                return False
        recomputed = envelope_id(
            v=env["v"],
            ts=env["ts"],
            source=env["source"],
            kind=env["kind"],
            run_id=env["run_id"],
            input_digest=env["input_digest"],
            summary=env["summary"],
        )
        if recomputed != env["id"]:
            return False
        prior = env.get("prior")
        if prior is not None and prior.get("run_id") != env["run_id"]:
            return False
        return True
    except Exception:
        return False


def write_envelope(env: dict, run_dir: str | Path, step: int) -> Path:
    """Write one envelope file. Loud on failure: a chain without its
    receipt is worse than no chain.

    Layout: <run_dir>/<YYYY-MM-DD>/<run_id>/step-<n>-<source>-<kind>.json
    """
    date = str(env["ts"])[:10]
    directory = Path(run_dir) / date / str(env["run_id"])
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"step-{step}-{env['source']}-{env['kind']}.json"
    path.write_text(json.dumps(env, indent=2), encoding="utf-8")
    return path


def _record_ledger(
    *, kind: str, summary: dict, run_id: str, envelope_id_: str,
    backend_name: str | None, input_text: str | None,
) -> bool:
    """One ledger line per envelope. Never raises, never breaks the run:
    a False return (disabled, or I/O error) still leaves the envelope
    written and the run successful."""
    ledger_summary = dict(summary)
    ledger_summary.update(
        {"run_id": run_id, "envelope_id": envelope_id_, "backend": backend_name}
    )
    return Ledger(SOURCE).record(kind, ledger_summary, input_text=input_text)


# --- metacog-specific builder ---------------------------------------------


def metacog_input_digest(reasoning_input) -> str:
    """SHA-256 of the canonical JSON of the ReasoningInput as built
    (INTEROP.md §1.3): conclusion, reasoning, evidence,
    stated_confidence. Triggers are not in the digest — they are a
    claim about the run, not part of the reasoning under test.
    """
    return sha256_hex(canonical({
        "conclusion": reasoning_input.conclusion,
        "reasoning": reasoning_input.reasoning,
        "evidence": list(reasoning_input.evidence),
        "stated_confidence": reasoning_input.stated_confidence,
    }))


def metacog_summary(record: dict, reasoning_input) -> dict:
    """Fixed `collision-record` summary keys, from the normalized
    record dict. A stand-down run has no collisions: its counts are 0
    and its confidences are the stated confidence, unchanged.
    """
    if record.get("stand_down"):
        stated = reasoning_input.stated_confidence
        return {
            "stand_down": True,
            "triggers": [],
            "trigger_findings": 0,
            "assumptions": 0,
            "load_bearing": 0,
            "collisions": 0,
            "broken": 0,
            "confidence_before": stated,
            "confidence_after": stated,
            "confidence_delta": 0,
        }
    assumptions = record.get("assumptions", [])
    collisions = record.get("collisions", [])
    return {
        "stand_down": False,
        "triggers": list(record.get("triggers", [])),
        "trigger_findings": len(record.get("trigger_findings", [])),
        "assumptions": len(assumptions),
        "load_bearing": sum(
            1 for a in assumptions if a.get("kind") == "load-bearing"
        ),
        "collisions": len(collisions),
        "broken": sum(
            1 for c in collisions if c.get("result") == "broken"
        ),
        "confidence_before": record.get("confidence_before"),
        "confidence_after": record.get("confidence_after"),
        "confidence_delta": record.get("confidence_delta"),
    }


def to_envelope(
    reasoning_input,
    result,
    *,
    backend,
    run_id: str | None = None,
    ts: str | None = None,
    prior: dict | None = None,
    next_tools: list | None = None,
    run_dir: str | Path | None = None,
    step: int = 2,
    record: bool = True,
) -> dict:
    """Build (and optionally ledger-record and write) the envelope for
    one metacog run. The run result is untouched; the envelope wraps
    it. A stand-down is a result, not a failure: it gets an envelope
    with `summary.stand_down: true` and the stand-down report as its
    artifact. `backend` is the LLMBackend used (a `StubBackend` is
    `{"name": "stub", "model": null, "stub": true}`). `run_dir` None
    means: build and ledger-record, but write no file. Returns the
    envelope dict.
    """
    from .engine import build_user_message, to_collision_record

    run_id = run_id or str(uuid.uuid4())
    ts = ts or datetime.now(timezone.utc).isoformat()
    if not result.ok or result.record is None:
        raise ValueError(
            "metacog run did not produce a record; refusing to wrap a "
            f"failed run in an envelope: {result.error}"
        )
    rec = result.record
    summary = metacog_summary(rec, reasoning_input)
    input_digest = metacog_input_digest(reasoning_input)
    backend_obj = {
        "name": getattr(backend, "name", "unknown"),
        "model": getattr(backend, "model", None),
        "stub": getattr(backend, "name", "") == "stub",
    }
    if rec.get("stand_down"):
        artifact_markdown = (
            "# Metacog stand-down\n\n" + rec.get("report", "") + "\n"
        )
    else:
        artifact_markdown = to_collision_record(rec).render()
    env = {
        "v": ENVELOPE_VERSION,
        "id": envelope_id(
            v=ENVELOPE_VERSION, ts=ts, source=SOURCE, kind=KIND,
            run_id=run_id, input_digest=input_digest, summary=summary,
        ),
        "ts": ts,
        "source": SOURCE,
        "kind": KIND,
        "tool_version": tool_version(),
        "run_id": run_id,
        "input_digest": input_digest,
        "summary": summary,
        "backend": backend_obj,
        "artifact_markdown": artifact_markdown,
        "artifact_path": None,
        "prior": prior,
        "next": list(next_tools) if next_tools is not None else [],
    }
    if record:
        _record_ledger(
            kind=KIND, summary=summary, run_id=run_id,
            envelope_id_=env["id"], backend_name=backend_obj["name"],
            input_text=build_user_message(reasoning_input),
        )
    if run_dir is not None:
        write_envelope(env, run_dir, step)
    return env
