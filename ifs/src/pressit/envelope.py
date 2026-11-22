"""Envelope writer for pressit — vendored per tool, stdlib only.

Follows the `ledger.py` vendoring pattern: a copy in each package, no
shared import, no new dependency. The shared core of every
`envelope.py` copy (canonical JSON, digest, id computation,
verification, file writing) must stay byte-identical across copies;
verify with `diff` before any release. There is no `vendor.sh` —
re-vendoring is a manual copy (see INTEROP.md).

An envelope is a local file, never a network payload. It carries
`input_digest`, never input text. The ledger is never changed by this
module: one `Ledger("pressit").record()` call per envelope, event =
envelope `kind`, summary = envelope summary plus run_id / envelope_id /
backend name.

The `stub` boolean on `backend` is what a consumer checks, not the
name string: `stub: true` means the artifact is canned, not a real
interrogation.
"""

from __future__ import annotations

import hashlib
import json
import sys
import uuid
from datetime import date, datetime, timezone
from pathlib import Path

from .ledger import Ledger

ENVELOPE_VERSION = 1
SOURCE = "pressit"
KIND = "state-artifact"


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


# --- pressit-specific builders --------------------------------------------


def pressit_input_digest(field_text: str) -> str:
    """SHA-256 of the field text, UTF-8 bytes, after `.strip()`.

    This is exactly `Ledger.digest()` for the same text — the same
    function, the same bytes, the same hex.
    """
    return sha256_hex(field_text.strip().encode("utf-8"))


def render_artifact_markdown(artifact: dict, *, field: str, mode: str) -> str:
    """Render the normalized artifact dict as the canonical Markdown
    state artifact — the same construction `examples/run_local.py`
    uses, so the envelope's markdown is byte-identical to what the
    tool prints today.
    """
    from . import artifact as art
    from . import protocol as proto

    a = artifact
    keys = [
        proto.KeyDraft(
            statement=k["statement"], classification=k["classification"],
            evidence=k["evidence"], confidence=k["confidence"],
            vulnerability=k["vulnerability"], falsifier=k["falsifier"],
        )
        for k in a["keys"]
    ]
    s = a.get("synthesis") or {}
    state = art.StateArtifact(
        field=a["meta"]["field"], session=a["meta"]["session"],
        date=date.today().isoformat(), depth=mode,
        trigger_context="envelope run",
        lifecycle=a["meta"]["status"],
        prior_interrogation=None, prior_date=None, prior_keys=[],
        takes=[art.Take(t["id"], t["title"], t["argument"]) for t in a["takes"]],
        collisions=[
            art.Collision(c["pair"], c["contradiction"], c["premiseFailure"],
                          c["discriminator"])
            for c in a["collisions"]
        ],
        keys=keys, surprise=a.get("surprise"),
        synthesis=art.Synthesis(
            established_ground=s.get("establishedGround", ""),
            surviving_model=s.get("survivingModel", ""),
            remaining_uncertainties=s.get("remainingUncertainties", ""),
            primary_next_target=s.get("primaryNextTarget", ""),
        ),
        interrogation=a["meta"]["session"],
    )
    return art.render(state)


def pressit_summary(result, field_input) -> dict:
    """Fixed `state-artifact` summary keys, from the run result."""
    artifact = result.artifact or {}
    meta = artifact.get("meta", {}) if isinstance(artifact, dict) else {}
    return {
        "ok": bool(result.ok),
        "takes": len(artifact.get("takes", [])),
        "collisions": len(artifact.get("collisions", [])),
        "keys": len(artifact.get("keys", [])),
        "session": meta.get("session", 0),
        "mode": field_input.mode,
        "overlay": bool(field_input.overlay),
        "evidence_count": len(field_input.evidence),
    }


def _build_envelope(
    *, summary: dict, input_digest: str, backend: dict,
    artifact_markdown: str, run_id: str, ts: str,
    prior: dict | None, next_tools: list | None,
) -> dict:
    return {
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
        "backend": backend,
        "artifact_markdown": artifact_markdown,
        "artifact_path": None,
        "prior": prior,
        "next": list(next_tools) if next_tools is not None else ["metacog"],
    }


def to_envelope(
    field_input,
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
    one pressit run. The run result is untouched; the envelope wraps it.

    `backend` is the LLMBackend used (its `.name` and stub-ness go in
    the envelope; a `StubBackend` is `{"name": "stub", "model": null,
    "stub": true}`). `run_dir` None means: build and ledger-record,
    but write no file. Returns the envelope dict.
    """
    run_id = run_id or str(uuid.uuid4())
    ts = ts or datetime.now(timezone.utc).isoformat()
    summary = pressit_summary(result, field_input)
    input_digest = pressit_input_digest(field_input.field)
    backend_obj = {
        "name": getattr(backend, "name", "unknown"),
        "model": getattr(backend, "model", None),
        "stub": getattr(backend, "name", "") == "stub",
    }
    artifact_markdown = ""
    if result.ok and result.artifact is not None:
        artifact_markdown = render_artifact_markdown(
            result.artifact, field=field_input.field, mode=field_input.mode
        )
    env = _build_envelope(
        summary=summary, input_digest=input_digest, backend=backend_obj,
        artifact_markdown=artifact_markdown, run_id=run_id, ts=ts,
        prior=prior, next_tools=next_tools,
    )
    if record:
        _record_ledger(
            kind=KIND, summary=summary, run_id=run_id,
            envelope_id_=env["id"], backend_name=backend_obj["name"],
            input_text=field_input.field,
        )
    if run_dir is not None:
        write_envelope(env, run_dir, step)
    return env


def halt_envelope(
    field_input,
    cues: list,
    *,
    backend,
    run_id: str | None = None,
    ts: str | None = None,
    prior: dict | None = None,
    run_dir: str | Path | None = None,
    step: int = 2,
    record: bool = True,
) -> dict:
    """Build the envelope for a run that halted on `EvasionHalt`.

    A halt is a normal, reportable outcome, not a crash: the envelope
    is written, the chain stops with the envelopes so far, and the
    operator is offered the two resolutions (re-invoke with
    `acknowledge_evasion=True`, or turn the overlay on). Counts the
    halted run never produced are 0. The `halt` key is the documented
    extension to the fixed `state-artifact` summary keys (INTEROP.md
    §2.4); readers ignore unknown keys, never trust them.
    """
    run_id = run_id or str(uuid.uuid4())
    ts = ts or datetime.now(timezone.utc).isoformat()
    summary = {
        "ok": False,
        "takes": 0,
        "collisions": 0,
        "keys": 0,
        "session": 0,
        "mode": field_input.mode,
        "overlay": bool(field_input.overlay),
        "evidence_count": len(field_input.evidence),
        "halt": "evasion",
    }
    input_digest = pressit_input_digest(field_input.field)
    backend_obj = {
        "name": getattr(backend, "name", "unknown"),
        "model": getattr(backend, "model", None),
        "stub": getattr(backend, "name", "") == "stub",
    }
    artifact_markdown = (
        "> Stub run — canned artifact. No model was called.\n\n"
        "# Evasion halt\n\n"
        "Field processing halted before the backend was called.\n\n"
        f"Evasion cues found: {', '.join(repr(c) for c in cues)}.\n\n"
        "Resolutions (operator decision, never automatic): re-invoke "
        "with acknowledge_evasion=True, or turn the evasion-probe "
        "overlay on.\n"
    )
    env = _build_envelope(
        summary=summary, input_digest=input_digest, backend=backend_obj,
        artifact_markdown=artifact_markdown, run_id=run_id, ts=ts,
        prior=prior, next_tools=[],
    )
    if record:
        _record_ledger(
            kind=KIND, summary=summary, run_id=run_id,
            envelope_id_=env["id"], backend_name=backend_obj["name"],
            input_text=field_input.field,
        )
    if run_dir is not None:
        write_envelope(env, run_dir, step)
    return env
