"""Envelope writer for fairit — vendored per tool, stdlib only.

Follows the `ledger.py` vendoring pattern: a copy in each package, no
shared import, no new dependency. The shared core of every
`envelope.py` copy (canonical JSON, digest, id computation,
verification, file writing) must stay byte-identical across copies;
verify with `diff` before any release. There is no `vendor.sh` —
re-vendoring is a manual copy (see INTEROP.md).

An envelope is a local file, never a network payload. It carries
`input_digest`, never input text. The ledger is never changed by this
module: one `Ledger("fairit").record()` call per envelope, event =
envelope `kind`, summary = envelope summary plus run_id / envelope_id /
backend name.
"""

from __future__ import annotations

import hashlib
import json
import sys
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from .ledger import Ledger

ENVELOPE_VERSION = 1
SOURCE = "fairit"
KIND = "audit-brief"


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


# --- fairit-specific builder ----------------------------------------------


def fairit_input_digest(input_data: dict) -> str:
    """SHA-256 of the canonical JSON of the fairit input.

    `input_data` is exactly the object INTEROP.md §1.3 names:
    {"memo", "tensions", "person_states", "corrections", "evidence"}.
    """
    return sha256_hex(canonical(input_data))


def fairit_summary(brief) -> dict:
    """Fixed `audit-brief` summary keys, from the brief itself."""
    verdicts = Counter(record.verdict for record in brief.records)
    return {
        "verdicts": dict(verdicts),
        "seeds": len(brief.seeds),
        "case": brief.case_name,
    }


def to_envelope(
    brief,
    *,
    input_data: dict,
    run_id: str | None = None,
    ts: str | None = None,
    prior: dict | None = None,
    next_tools: list | None = None,
    run_dir: str | Path | None = None,
    step: int = 1,
    record: bool = True,
) -> dict:
    """Build (and optionally ledger-record and write) the envelope for
    one fairit run. The brief and its return value are untouched; the
    envelope wraps them.

    `input_data` is the canonical fairit input dict (§1.3). `run_dir`
    None means: build and ledger-record, but write no file.
    Returns the envelope dict.
    """
    run_id = run_id or str(uuid.uuid4())
    ts = ts or datetime.now(timezone.utc).isoformat()
    summary = fairit_summary(brief)
    input_digest = fairit_input_digest(input_data)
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
        "backend": None,
        "artifact_markdown": brief.render(),
        "artifact_path": None,
        "prior": prior,
        "next": list(next_tools) if next_tools is not None else ["pressit"],
    }
    if record:
        _record_ledger(
            kind=KIND, summary=summary, run_id=run_id,
            envelope_id_=env["id"], backend_name=None,
            input_text=input_data.get("memo"),
        )
    if run_dir is not None:
        write_envelope(env, run_dir, step)
    return env
