"""Envelope writer for postmo — vendored per tool, stdlib only.

Follows the `ledger.py` vendoring pattern: a copy in each package, no
shared import, no new dependency. The shared core of every
`envelope.py` copy (canonical JSON, digest, id computation,
verification, file writing) must stay byte-identical across copies;
verify with `diff` before any release. There is no `vendor.sh` —
re-vendoring is a manual copy (see INTEROP.md).

An envelope is a local file, never a network payload. It carries
`input_digest`, never input text. The ledger is never changed by this
module: one `Ledger("postmo").record()` call per envelope, event =
envelope `kind`, summary = envelope summary plus run_id / envelope_id /
backend name.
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
SOURCE = "postmo"
KIND = "scan-report"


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


# --- postmo-specific builder ----------------------------------------------


def postmo_input_digest(draft_text: str) -> str:
    """SHA-256 of the draft text, UTF-8 bytes, as passed to `scan_text`.

    This is exactly `Ledger.digest()` for the same text — the same
    function, the same bytes, the same hex.
    """
    return sha256_hex(draft_text.encode("utf-8"))


def postmo_summary(report, *, typed_corrections: int, restatement_supplied: bool) -> dict:
    """Fixed `scan-report` summary keys, from the scan report itself.

    `supplied_motive` counts only severity "flag" hits — a motive marked
    as a guess is allowed and stays marked, it is not a violation.
    """
    return {
        "softening": len(report.softening_flags),
        "supplied_motive": sum(
            1 for f in report.motive_flags if f.severity == "flag"
        ),
        "verdict_words": len(report.verdict_words),
        "subordinators": len(report.subordinators),
        "typed_corrections": typed_corrections,
        "restatement_supplied": bool(restatement_supplied),
        "clean": bool(report.clean()),
    }


def render_scan_report(report, *, typed=()) -> str:
    """Render the scan report as Markdown — the same lines
    `examples/lint_audit.py` prints, so the envelope's markdown is
    byte-identical to what the tool prints today. Flags are REVIEW items
    for the operator; the scan finds, the operator decides.
    """
    from .scans import render_correction_coverage

    lines = ["# Postmo scan report", ""]
    lines.append(render_correction_coverage(report_text(report), typed))
    lines.append("")
    if report.subordinators:
        lines.append(
            "[D1] subordinating conjunctions: " + ", ".join(report.subordinators)
        )
        lines.append("     Held tensions must be parallel sentences, never 'X, but Y'.")
        lines.append("")
    for hit in report.verdict_words:
        lines.append(f"[D2] permanent-label language: {hit.word}")
        lines.append(f"     -> {hit.sentence}")
        lines.append("     REVIEW: verdict word — the teller's word (their CLAIM) or the auditor's verdict?")
        lines.append("")
    for cand in report.correction_candidates:
        lines.append(f"[D3] untyped correction candidate (marker: {cand.marker!r}):")
        lines.append(f"     -> {cand.sentence}")
        lines.append("     Type as detail or core-claim, or drop it.")
        lines.append("")
    for flag in report.motive_flags:
        lines.append(f"[D4] supplied motive ({flag.severity}):")
        lines.append(f"     -> {flag.sentence}")
        if flag.severity == "flag":
            lines.append("     No attribution marker — the teller didn't state this why.")
        else:
            lines.append("     Marked as a guess — allowed, but it must stay marked.")
        lines.append("")
    if not report.softening_checked:
        lines.append("[D5] softening not checked — no restatement supplied.")
        lines.append("     'Not checked' is not 'no softening found'.")
        lines.append("")
    for flag in report.softening_flags:
        lines.append(f"[D5] softening [{flag.kind}]:")
        lines.append(f"     {flag.detail}")
        lines.append("")
    if report.clean():
        lines.append("No mechanical flags. (Not a clean bill of health — see the discipline table for what stays human.)")
    return "\n".join(lines)


def report_text(report) -> str:
    """Rebuild the scanned text from the report's own sentences, for the
    D3 coverage render. The coverage render needs the source text; the
    report carries every sentence in its flags and coverage rows, so the
    reconstruction is the sentences in coverage order, joined.
    """
    seen: list[str] = []
    for row in report.correction_coverage:
        if row.status == "unmatched":
            continue  # typed corrections matching no sentence — not source text
        if row.sentence not in seen:
            seen.append(row.sentence)
    return " ".join(seen)


def to_envelope(
    report,
    *,
    draft_text: str,
    typed=(),
    restatement: str = "",
    run_id: str | None = None,
    ts: str | None = None,
    prior: dict | None = None,
    next_tools: list | None = None,
    run_dir: str | Path | None = None,
    step: int = 1,
    record: bool = True,
) -> dict:
    """Build (and optionally ledger-record and write) the envelope for
    one postmo scan. The report is untouched; the envelope wraps it.

    `typed` is the operator's typed Corrections (their count goes in the
    summary; their text is never hashed into the envelope — the digest
    is the draft text alone, per INTEROP.md §1.3). `run_dir` None means:
    build and ledger-record, but write no file. Returns the envelope dict.
    """
    run_id = run_id or str(uuid.uuid4())
    ts = ts or datetime.now(timezone.utc).isoformat()
    typed = list(typed)
    summary = postmo_summary(
        report,
        typed_corrections=len(typed),
        restatement_supplied=bool(restatement),
    )
    input_digest = postmo_input_digest(draft_text)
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
        "artifact_markdown": render_scan_report(report, typed=typed),
        "artifact_path": None,
        "prior": prior,
        "next": list(next_tools) if next_tools is not None else ["pressit"],
    }
    if record:
        _record_ledger(
            kind=KIND, summary=summary, run_id=run_id,
            envelope_id_=env["id"], backend_name=None,
            input_text=draft_text,
        )
    if run_dir is not None:
        write_envelope(env, run_dir, step)
    return env
