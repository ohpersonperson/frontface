"""EVIDENCE: the second signal — reconfirmation evidence and kind history.

Three append-only logs at the store root (same enforcement as the
archive and PINNED-log: a write fails if it would overwrite an
existing record; nothing is deleted from them):

- ``EVIDENCE.md`` — one line per evidence record::

      <clock-stamp> | <fact digest> | <STRONG|WEAK> |
      cites: <domain>@<timestamp>#<digest-short> | <operator> | <reason>

  A SUPERSEDED record carries strength field ``SUPERSEDED`` and the
  superseding digest in its reason (``superseded-by: <digest>``) —
  the only place that value may appear. The ``cites:`` field is
  library-derived, never caller-supplied (design §3.3).
- ``KIND-log.md`` — kind changes, deferrals, and the kind-pass
  receipt (design §2.4).
- ``RESTORE-log.md`` — restores and revivals (design §6.2, §6.4).

Operations: ``set_kind()``, ``defer_kind()``,
``record_kind_pass_complete()`` / ``kind_pass_complete()``,
``set_unknown_clock()``, ``record_evidence()``, ``supersede()``,
``restore()``. All are operator acts, receipted; none of them calls
a model, and none of them edits raw.md except ``restore()``, which
appends the restored entry as a new capture.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

from .adapters import StorageAdapter, default_adapter
from .capture import EvidenceError, stamp, validate_strength
from .config import ConfigError, MemoryConfig
from .kind import KindError, validate_kind
from .promotion import (
    entry_digest,
    fact_exists,
    parse_citations,
    parse_raw_entries,
    verify_promotion,
)

EVIDENCE_LOG = "EVIDENCE.md"
KIND_LOG = "KIND-log.md"
RESTORE_LOG = "RESTORE-log.md"

# A short digest is a prefix of the full SHA-256 hex digest.
SHORT_DIGEST_LEN = 12


@dataclass
class EvidenceRecord:
    """One parsed line of EVIDENCE.md."""

    timestamp: str  # clock stamp of the record
    fact_digest: str
    strength: str  # STRONG | WEAK | SUPERSEDED
    cites: str  # canonical "cites: domain@timestamp#short"
    operator: str
    reason: str = ""
    # For SUPERSEDED records: the digest of the superseding fact.
    superseded_by: str | None = None


@dataclass
class KindLogEntry:
    """One parsed line of KIND-log.md."""

    timestamp: str
    digest: str | None  # None for kind-pass-complete lines
    kind: str  # "event" | "state" | "standing" | "unknown" | "defer"
    operator: str
    reason: str = ""
    # For set_kind lines: the kind before the change.
    old_kind: str | None = None
    # For kind-pass-complete lines: (kinded, deferred, total).
    coverage: tuple[int, int, int] | None = None


def _cite(domain: str, timestamp: str, digest: str) -> str:
    """Canonical library-derived citation for a capture."""
    return f"cites: {domain}@{timestamp}#{digest[:SHORT_DIGEST_LEN]}"


def _stamp(now: datetime | None) -> str:
    return stamp(now)


# ---------------------------------------------------------------- logs

def parse_evidence_log(text: str) -> list[EvidenceRecord]:
    """Parse EVIDENCE.md lines. Blank lines are skipped; a malformed
    line raises EvidenceError (a log the library cannot read is a log
    it cannot trust)."""
    records: list[EvidenceRecord] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        parts = [p.strip() for p in line.split(" | ")]
        if len(parts) != 6:
            raise EvidenceError(
                f"EVIDENCE.md line {lineno}: expected 6 ' | '-separated "
                f"fields, found {len(parts)}."
            )
        ts, digest, strength, cites, operator, reason = parts
        if strength not in ("STRONG", "WEAK", "SUPERSEDED"):
            raise EvidenceError(
                f"EVIDENCE.md line {lineno}: unknown strength "
                f"{strength!r}."
            )
        superseded_by = None
        if strength == "SUPERSEDED":
            match = re.search(r"superseded-by:\s*([0-9a-fA-F]+)", reason)
            if match:
                superseded_by = match.group(1).lower()
        records.append(
            EvidenceRecord(
                timestamp=ts,
                fact_digest=digest.lower(),
                strength=strength,
                cites=cites,
                operator=operator,
                reason=reason,
                superseded_by=superseded_by,
            )
        )
    return records


def read_evidence_log(
    config: MemoryConfig,
    *,
    adapter: StorageAdapter | None = None,
) -> list[EvidenceRecord]:
    """Return the parsed EVIDENCE.md, or [] if it does not exist yet."""
    store = adapter or default_adapter(config.root)
    text = store.read(EVIDENCE_LOG)
    return parse_evidence_log(text) if text is not None else []


def append_evidence_record(
    config: MemoryConfig,
    *,
    fact_digest: str,
    strength: str,
    cites_domain: str,
    cites_timestamp: str,
    cites_digest: str,
    operator: str = "operator",
    reason: str = "",
    now: datetime | None = None,
    adapter: StorageAdapter | None = None,
) -> EvidenceRecord:
    """Append one STRONG/WEAK record to EVIDENCE.md.

    Low-level append: the caller has already verified the target and
    the citing capture. The ``cites:`` field is derived here from the
    citing capture's coordinates — never taken from a caller string.
    """
    store = adapter or default_adapter(config.root)
    record = EvidenceRecord(
        timestamp=_stamp(now),
        fact_digest=fact_digest.lower(),
        strength=strength,
        cites=_cite(cites_domain, cites_timestamp, cites_digest),
        operator=operator,
        reason=reason,
    )
    line = (
        f"{record.timestamp} | {record.fact_digest} | {record.strength} | "
        f"{record.cites} | {record.operator} | {record.reason}\n"
    )
    store.append(EVIDENCE_LOG, line)
    return record


def parse_kind_log(text: str) -> list[KindLogEntry]:
    """Parse KIND-log.md lines (set_kind, defer, kind-pass-complete)."""
    entries: list[KindLogEntry] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        parts = [p.strip() for p in line.split(" | ")]
        if len(parts) != 5:
            raise EvidenceError(
                f"KIND-log.md line {lineno}: expected 5 ' | '-separated "
                f"fields, found {len(parts)}."
            )
        ts, second, third, operator, reason = parts
        if second == "kind-pass-complete":
            match = re.match(
                r"(\d+) kinded, (\d+) deferred, (\d+) total", third
            )
            if not match:
                raise EvidenceError(
                    f"KIND-log.md line {lineno}: malformed coverage "
                    f"{third!r}."
                )
            entries.append(
                KindLogEntry(
                    timestamp=ts,
                    digest=None,
                    kind="kind-pass-complete",
                    operator=operator,
                    reason=reason,
                    coverage=tuple(int(g) for g in match.groups()),  # type: ignore[arg-type]
                )
            )
        elif third == "defer":
            entries.append(
                KindLogEntry(
                    timestamp=ts,
                    digest=second.lower(),
                    kind="defer",
                    operator=operator,
                    reason=reason,
                )
            )
        elif " -> " in third:
            old, _, new = third.partition(" -> ")
            entries.append(
                KindLogEntry(
                    timestamp=ts,
                    digest=second.lower(),
                    kind=new.strip(),
                    operator=operator,
                    reason=reason,
                    old_kind=old.strip(),
                )
            )
        else:
            raise EvidenceError(
                f"KIND-log.md line {lineno}: unrecognized shape "
                f"{third!r}."
            )
    return entries


def read_kind_log(
    config: MemoryConfig,
    *,
    adapter: StorageAdapter | None = None,
) -> list[KindLogEntry]:
    """Return the parsed KIND-log.md, or [] if it does not exist yet."""
    store = adapter or default_adapter(config.root)
    text = store.read(KIND_LOG)
    return parse_kind_log(text) if text is not None else []


def append_restore_record(
    config: MemoryConfig,
    *,
    kind: str,  # "restore" | "revive"
    archive_digest: str,
    new_digest: str,
    fact_kind: str,
    operator: str = "operator",
    reason: str = "",
    restores_superseded: str | None = None,
    now: datetime | None = None,
    adapter: StorageAdapter | None = None,
) -> None:
    """Append one line to RESTORE-log.md."""
    store = adapter or default_adapter(config.root)
    line_reason = reason
    if restores_superseded is not None:
        line_reason = (
            f"{reason}; restores-superseded: {restores_superseded}"
            if reason
            else f"restores-superseded: {restores_superseded}"
        )
    line = (
        f"{_stamp(now)} | {kind} | {archive_digest.lower()} | "
        f"{new_digest.lower()} | kind: {fact_kind} | {operator} | "
        f"{line_reason}\n"
    )
    store.append(RESTORE_LOG, line)


def read_restore_log(
    config: MemoryConfig,
    *,
    adapter: StorageAdapter | None = None,
) -> list[dict[str, str]]:
    """Return RESTORE-log.md as a list of field dicts (or [] if absent)."""
    store = adapter or default_adapter(config.root)
    text = store.read(RESTORE_LOG)
    if text is None:
        return []
    rows: list[dict[str, str]] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        parts = [p.strip() for p in line.split(" | ")]
        if len(parts) != 7:
            raise EvidenceError(
                f"RESTORE-log.md line {lineno}: expected 7 "
                f"' | '-separated fields, found {len(parts)}."
            )
        ts, action, archive_digest, new_digest, kind_field, operator, reason = parts
        rows.append(
            {
                "timestamp": ts,
                "action": action,
                "archive_digest": archive_digest.lower(),
                "new_digest": new_digest.lower(),
                "kind": kind_field.replace("kind:", "").strip(),
                "operator": operator,
                "reason": reason,
            }
        )
    return rows


# ------------------------------------------------------- fact lookup

def iter_facts(
    config: MemoryConfig,
    *,
    adapter: StorageAdapter | None = None,
):
    """Yield ``(domain, RawEntry)`` for every raw entry in the store."""
    store = adapter or default_adapter(config.root)
    for domain in config.domains:
        raw_text = store.read(f"{domain}/raw.md")
        if raw_text is None:
            continue
        for entry in parse_raw_entries(raw_text):
            yield domain, entry


def find_entry(
    config: MemoryConfig,
    domain: str,
    digest: str,
    *,
    adapter: StorageAdapter | None = None,
):
    """Return the raw entry in ``domain`` with this digest, or None.

    ``digest`` may be a full digest or a short prefix (>= 7 hex).
    """
    store = adapter or default_adapter(config.root)
    name = config.require_domain(domain)
    raw_text = store.read(f"{name}/raw.md")
    if raw_text is None:
        return None
    want = digest.strip().lower()
    for entry in parse_raw_entries(raw_text):
        if entry.digest.startswith(want):
            return entry
    return None


def find_archive(
    config: MemoryConfig,
    digest: str,
    *,
    adapter: StorageAdapter | None = None,
) -> str | None:
    """Return the full digest of an archive file, or None.

    Archive files live at ``archive/<domain>/<timestamp>-<digest>.md``.
    ``digest`` may be a full digest or a short prefix (>= 7 hex).
    """
    store = adapter or default_adapter(config.root)
    want = digest.strip().lower()
    if len(want) < 7 or not all(c in "0123456789abcdef" for c in want):
        return None
    for domain in config.domains:
        for name in store.list_files(f"archive/{domain}"):
            match = re.search(r"-([0-9a-f]{64})\.md$", name)
            if match and match.group(1).startswith(want):
                return match.group(1)
    return None


def read_archive(
    config: MemoryConfig,
    digest: str,
    *,
    adapter: StorageAdapter | None = None,
):
    """Return ``(fields, body, domain)`` for an archive file, or None."""
    from . import frontmatter as fm

    store = adapter or default_adapter(config.root)
    full = find_archive(config, digest, adapter=store)
    if full is None:
        return None
    for domain in config.domains:
        for name in store.list_files(f"archive/{domain}"):
            if name.endswith(f"-{full}.md"):
                text = store.read(f"archive/{domain}/{name}")
                if text is None:
                    return None
                fields, body = fm.split(text)
                return fields, body, domain
    return None


def archived_digests(
    config: MemoryConfig,
    *,
    adapter: StorageAdapter | None = None,
) -> set[str]:
    """The full digests of every archive file in the store.

    One directory listing per domain, not one per fact — the set is
    the archive's inventory, used by ``dream()`` so an archived fact
    is never re-proposed (§6.4 principle: an archived copy is not
    offered again; a second apply would fail the archive-exists
    pre-check anyway).
    """
    store = adapter or default_adapter(config.root)
    found: set[str] = set()
    for domain in config.domains:
        for name in store.list_files(f"archive/{domain}"):
            match = re.search(r"-([0-9a-f]{64})\.md$", name)
            if match:
                found.add(match.group(1))
    return found


# ------------------------------------------------------- APPLIED.md

APPLIED_LOG = "APPLIED.md"


def parse_applied_log(text: str) -> list[dict[str, str]]:
    """Parse APPLIED.md lines (``apply`` and ``supersede`` shapes).

    Blank lines are skipped; a line matching neither shape raises
    EvidenceError — a log the library cannot read is a log it cannot
    trust.
    """
    rows: list[dict[str, str]] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        parts = [p.strip() for p in line.split(" | ")]
        if len(parts) == 5 and parts[1] == "apply":
            rows.append(
                {
                    "timestamp": parts[0],
                    "action": "apply",
                    "digest": parts[2].lower(),
                    "operator": parts[3],
                    "detail": parts[4],
                }
            )
        elif len(parts) >= 4 and parts[1].startswith("supersede "):
            rows.append(
                {
                    "timestamp": parts[0],
                    "action": "supersede",
                    "detail": parts[1],
                    "operator": parts[2],
                    "reason": " | ".join(parts[3:]),
                }
            )
        else:
            raise EvidenceError(
                f"APPLIED.md line {lineno}: unrecognized shape "
                f"{line!r}."
            )
    return rows


def read_applied_log(
    config: MemoryConfig,
    *,
    adapter: StorageAdapter | None = None,
) -> list[dict[str, str]]:
    """Return the parsed APPLIED.md, or [] if it does not exist yet."""
    store = adapter or default_adapter(config.root)
    text = store.read(APPLIED_LOG)
    return parse_applied_log(text) if text is not None else []


def applied_digests(
    config: MemoryConfig,
    *,
    adapter: StorageAdapter | None = None,
) -> set[str]:
    """The proposal digests already applied (the re-apply check)."""
    return {
        row["digest"]
        for row in read_applied_log(config, adapter=adapter)
        if row["action"] == "apply"
    }


def applied_stamp(
    config: MemoryConfig,
    proposal_digest: str,
    *,
    adapter: StorageAdapter | None = None,
) -> str | None:
    """The clock stamp of the apply line for a proposal digest, or
    None if the proposal was never applied (e.g. a hand-written
    archive with no apply receipt)."""
    want = proposal_digest.strip().lower()
    for row in read_applied_log(config, adapter=adapter):
        if row["action"] == "apply" and row["digest"] == want:
            return row["timestamp"]
    return None


# ------------------------------------------------------------ kind ops

def current_kind(
    config: MemoryConfig,
    domain: str,
    digest: str,
    *,
    adapter: StorageAdapter | None = None,
) -> str:
    """A fact's current kind: the header kind, overridden by the latest
    KIND-log set_kind entry for that digest. The entry header is never
    rewritten; the log is the record."""
    store = adapter or default_adapter(config.root)
    entry = find_entry(config, domain, digest, adapter=store)
    kind = entry.kind if entry is not None else "unknown"
    want = digest.strip().lower()
    for row in read_kind_log(config, adapter=store):
        if row.digest == want and row.kind != "defer":
            kind = row.kind
    return kind


def set_kind(
    config: MemoryConfig,
    domain: str,
    digest: str,
    kind: str,
    reason: str,
    *,
    operator: str = "operator",
    now: datetime | None = None,
    adapter: StorageAdapter | None = None,
) -> str:
    """Change a fact's kind, receipted in KIND-log.md.

    The ``kind`` argument is validated against the same closed enum
    as ``capture()``. Setting a fact to the kind it already has is
    refused (``KindError``) and writes no log line — a duplicate
    receipt would be noise the log cannot distinguish from a real
    change. Reclassifying keeps ``last_confirmed`` (it is a property
    of the fact's history, not its kind).
    """
    store = adapter or default_adapter(config.root)
    new_kind = validate_kind(kind)
    if new_kind is None:
        raise KindError("set_kind requires a kind (event / state / "
                        "standing / unknown).")
    entry = find_entry(config, domain, digest, adapter=store)
    if entry is None:
        raise EvidenceError(
            f"set_kind: no fact with digest {digest!r} in domain "
            f"{domain!r}."
        )
    current = current_kind(config, domain, digest, adapter=store)
    if current == new_kind:
        raise KindError(
            f"Fact is already {new_kind!r} — refusing a duplicate "
            f"kind receipt."
        )
    line = (
        f"{_stamp(now)} | {entry.digest} | {current} -> {new_kind} | "
        f"{operator} | {reason}\n"
    )
    store.append(KIND_LOG, line)
    return new_kind


def defer_kind(
    config: MemoryConfig,
    domain: str,
    digest: str,
    reason: str,
    *,
    operator: str = "operator",
    now: datetime | None = None,
    adapter: StorageAdapter | None = None,
) -> None:
    """Record an explicit deferral of kinding a fact (design §2.4).

    A ``defer`` is a KIND-log line with kind ``unknown`` and reason
    ``deferred: <why>``. Deferred unknowns are the only facts the
    ``unknown_clock = "state"`` opt-in ever touches.
    """
    store = adapter or default_adapter(config.root)
    entry = find_entry(config, domain, digest, adapter=store)
    if entry is None:
        raise EvidenceError(
            f"defer_kind: no fact with digest {digest!r} in domain "
            f"{domain!r}."
        )
    line = (
        f"{_stamp(now)} | {entry.digest} | defer | {operator} | "
        f"deferred: {reason}\n"
    )
    store.append(KIND_LOG, line)


def _kind_coverage(
    config: MemoryConfig,
    *,
    adapter: StorageAdapter | None = None,
) -> tuple[int, int, int, set[str]]:
    """Return ``(total, kinded, deferred, missing)`` over the store.

    The universe is every raw entry digest. A digest is covered if it
    has a set_kind entry or a defer entry in KIND-log.md.
    """
    store = adapter or default_adapter(config.root)
    universe: set[str] = set()
    for _, entry in iter_facts(config, adapter=store):
        universe.add(entry.digest)
    kinded: set[str] = set()
    deferred: set[str] = set()
    for row in read_kind_log(config, adapter=store):
        if row.digest is None:
            continue
        if row.kind == "defer":
            deferred.add(row.digest)
        else:
            kinded.add(row.digest)
    missing = universe - kinded - deferred
    return len(universe), len(kinded & universe), len(deferred & universe), missing


def record_kind_pass_complete(
    config: MemoryConfig,
    *,
    operator: str = "operator",
    now: datetime | None = None,
    adapter: StorageAdapter | None = None,
) -> tuple[int, int, int]:
    """Append a kind-pass-complete receipt to KIND-log.md.

    The receipt carries the coverage counts computed at write time.
    It is valid only if its coverage matches the store — verified by
    :func:`kind_pass_complete`, which recomputes coverage from the
    log and the store. A receipt written while coverage is
    incomplete stays in the log but verifies as absent.
    """
    store = adapter or default_adapter(config.root)
    total, kinded, deferred, _ = _kind_coverage(config, adapter=store)
    line = (
        f"{_stamp(now)} | kind-pass-complete | {kinded} kinded, "
        f"{deferred} deferred, {total} total | {operator} | —\n"
    )
    store.append(KIND_LOG, line)
    return kinded, deferred, total


def kind_pass_complete(
    config: MemoryConfig,
    *,
    adapter: StorageAdapter | None = None,
) -> bool:
    """True iff a kind-pass-complete receipt exists AND its coverage
    matches the store: every raw entry digest has a kind entry or an
    explicit defer entry. A receipt whose coverage does not match is
    treated as absent."""
    store = adapter or default_adapter(config.root)
    rows = read_kind_log(config, adapter=store)
    if not any(row.kind == "kind-pass-complete" for row in rows):
        return False
    _, _, _, missing = _kind_coverage(config, adapter=store)
    return not missing


def set_unknown_clock(
    config: MemoryConfig,
    value: str,
    *,
    operator: str = "operator",
    adapter: StorageAdapter | None = None,
) -> str:
    """The config setter for ``unknown_clock`` (design §2.3).

    ``"never"`` always succeeds. ``"state"`` is refused unless a
    valid kind-pass-complete receipt exists — the opt-in applies only
    after the kind pass is complete. ``dream()`` checks the receipt
    independently, so a directly-assigned ``unknown_clock = "state"``
    without a receipt is still refused at dream time.
    """
    store = adapter or default_adapter(config.root)
    if value not in ("never", "state"):
        raise ConfigError(
            f"unknown_clock must be 'never' or 'state', not {value!r}."
        )
    if value == "state" and not kind_pass_complete(config, adapter=store):
        raise ConfigError(
            "unknown_clock='state' refused: no valid kind-pass-complete "
            "receipt. The kind pass must cover every fact (kinded or "
            "explicitly deferred) before unknown facts may age on the "
            "state clock."
        )
    config.unknown_clock = value
    return value


# ------------------------------------------------------- evidence ops

def evidence_for(
    config: MemoryConfig,
    digest: str,
    *,
    adapter: StorageAdapter | None = None,
):
    """Evidence state for one fact digest.

    Returns ``(last_confirmed, last_seen, weak_sightings)`` where the
    dates are ``datetime.date`` or ``None`` and ``weak_sightings`` is
    a list of ``(date, cites)`` for WEAK records. ``last_confirmed``
    reads ONLY records whose strength is STRONG (§3.1); SUPERSEDED
    records are not evidence for the clock.
    """
    from datetime import date as _date

    store = adapter or default_adapter(config.root)
    want = digest.strip().lower()
    last_confirmed: _date | None = None
    last_seen: _date | None = None
    weak: list[tuple[_date, str]] = []
    for record in read_evidence_log(config, adapter=store):
        if record.fact_digest != want or record.strength == "SUPERSEDED":
            continue
        cites = parse_citations(record.cites)
        if not cites:
            continue
        when = _date.fromisoformat(cites[0].timestamp[:10])
        if last_seen is None or when > last_seen:
            last_seen = when
        if record.strength == "STRONG":
            if last_confirmed is None or when > last_confirmed:
                last_confirmed = when
        elif record.strength == "WEAK":
            weak.append((when, record.cites))
    return last_confirmed, last_seen, weak


def superseded_by(
    config: MemoryConfig,
    digest: str,
    *,
    adapter: StorageAdapter | None = None,
) -> str | None:
    """The digest of the fact superseding this one, or None.

    The latest SUPERSEDED record for the digest wins.
    """
    store = adapter or default_adapter(config.root)
    want = digest.strip().lower()
    result: str | None = None
    for record in read_evidence_log(config, adapter=store):
        if record.fact_digest == want and record.strength == "SUPERSEDED":
            result = record.superseded_by
    return result


def record_evidence(
    config: MemoryConfig,
    domain: str,
    digest: str,
    strength: str,
    cite: str,
    *,
    operator: str = "operator",
    reason: str = "",
    now: datetime | None = None,
    adapter: StorageAdapter | None = None,
) -> EvidenceRecord:
    """Record evidence outside a capture or a dream pass.

    ``strength`` is required (no default); SUPERSEDED is rejected as
    a strength. The citing capture's coordinates are supplied by the
    operator as a ``cites:`` string and VERIFIED by the library (it
    must name a capture that exists in raw.md with a matching
    digest); the target digest must exist. The ``cites:`` field
    written to the log is library-derived from the verified citing
    capture, never taken from the caller.
    """
    store = adapter or default_adapter(config.root)
    strength_value = validate_strength(strength)
    verified = verify_promotion(
        config,
        cite,
        context="evidence",
        target_digest=digest,
        adapter=store,
    )
    cit = verified[0]
    # Canonical derived citation: the verified citing capture's own
    # digest (full), not the caller's string.
    citing_entry = find_entry(config, cit.domain, cit.digest_short,
                              adapter=store)
    cites_digest = citing_entry.digest if citing_entry is not None else cit.digest_short
    target_full = fact_exists(config, digest, adapter=store)
    return append_evidence_record(
        config,
        fact_digest=target_full or digest,
        strength=strength_value,
        cites_domain=cit.domain,
        cites_timestamp=cit.timestamp,
        cites_digest=cites_digest,
        operator=operator,
        reason=reason,
        now=now,
        adapter=store,
    )


def verify_evidence_log(
    config: MemoryConfig,
    *,
    adapter: StorageAdapter | None = None,
) -> int:
    """Re-verify every record in EVIDENCE.md (the apply-time sweep).

    Each record's citation is re-checked with
    ``verify_promotion(context="evidence")`` against its target
    digest, so a record smuggled in outside the apply path is caught
    here. Returns the number of records verified. Raises
    ``PromotionError`` on the first record that does not verify.
    """
    store = adapter or default_adapter(config.root)
    count = 0
    for record in read_evidence_log(config, adapter=store):
        verify_promotion(
            config,
            record.cites,
            context="evidence",
            target_digest=record.fact_digest,
            adapter=store,
        )
        count += 1
    return count


def supersede(
    config: MemoryConfig,
    domain: str,
    old_digest: str,
    new_digest: str,
    reason: str,
    *,
    operator: str = "operator",
    now: datetime | None = None,
    adapter: StorageAdapter | None = None,
) -> tuple[str, str]:
    """Supersede a fact: an explicit operator act, not a strength.

    Both digests must exist in ``domain`` or the call is refused.
    The record is appended to EVIDENCE.md with strength field
    SUPERSEDED (the only place that value may appear) and to
    APPLIED.md as a ``supersede <old> by <new>`` line. A SUPERSEDED
    fact archives at any age when the next dream proposes it (§5.1).
    Chain semantics: superseding a superseded fact appends a second
    record and does not revive the first (§3.5).
    """
    store = adapter or default_adapter(config.root)
    name = config.require_domain(domain)
    old_entry = find_entry(config, name, old_digest, adapter=store)
    if old_entry is None:
        raise EvidenceError(
            f"supersede: no fact with digest {old_digest!r} in domain "
            f"{name!r}."
        )
    new_entry = find_entry(config, name, new_digest, adapter=store)
    if new_entry is None:
        raise EvidenceError(
            f"supersede: no fact with digest {new_digest!r} in domain "
            f"{name!r}."
        )
    record = EvidenceRecord(
        timestamp=_stamp(now),
        fact_digest=old_entry.digest,
        strength="SUPERSEDED",
        cites=_cite(name, new_entry.timestamp, new_entry.digest),
        operator=operator,
        reason=f"superseded-by: {new_entry.digest}; {reason}",
        superseded_by=new_entry.digest,
    )
    line = (
        f"{record.timestamp} | {record.fact_digest} | SUPERSEDED | "
        f"{record.cites} | {record.operator} | {record.reason}\n"
    )
    store.append(EVIDENCE_LOG, line)
    store.append(
        "APPLIED.md",
        f"{record.timestamp} | supersede {old_entry.digest} by "
        f"{new_entry.digest} | {operator} | {reason}\n",
    )
    return old_entry.digest, new_entry.digest


def restore(
    config: MemoryConfig,
    archive_digest: str,
    kind: str,
    reason: str,
    *,
    operator: str = "operator",
    now: datetime | None = None,
    adapter: StorageAdapter | None = None,
) -> str:
    """Restore an archived fact into raw.md (design §6.4).

    ``kind`` is required — reclassification at restore time is
    mandatory, not optional. The archive digest must exist in
    ``archive/``. Restoring the same archive digest twice is refused
    ("already restored", receipt on record). Restoring a SUPERSEDED
    fact requires the reason to name the superseding error (the
    library checks for "supersed..." in the reason — the enforceable
    shadow of the semantic rule); the RESTORE-log line records
    ``restores-superseded: <digest>``.

    Returns the new capture's digest (the same digest as the archived
    fact — the digest covers the body only). The archived copy stays
    in the archive as history.
    """
    store = adapter or default_adapter(config.root)
    kind_value = validate_kind(kind)
    if kind_value is None:
        raise KindError(
            "restore requires a kind (event / state / standing / "
            "unknown) — reclassification at restore time is mandatory."
        )
    found = read_archive(config, archive_digest, adapter=store)
    if found is None:
        raise EvidenceError(
            f"restore: no archive file for digest {archive_digest!r}."
        )
    fields, body, domain = found
    full_digest = str(fields.get("digest", "")).lower()
    for row in read_restore_log(config, adapter=store):
        if row["action"] == "restore" and row["archive_digest"] == full_digest:
            raise EvidenceError(
                f"Archive digest {full_digest[:12]} was already "
                f"restored (receipt on record) — a duplicate restore "
                f"cannot resurrect a fact twice."
            )
    was_superseded = superseded_by(config, full_digest, adapter=store)
    restores_superseded: str | None = None
    if was_superseded is not None:
        if "supersed" not in reason.lower() and "supersess" not in reason.lower():
            raise EvidenceError(
                "Restoring a SUPERSEDED fact requires the reason to "
                "name the superseding error."
            )
        restores_superseded = full_digest

    ts = stamp(now)
    provenance = str(fields.get("provenance", "OBSERVED"))
    header = (
        f"## {ts} — restored-from: {full_digest} — provenance: "
        f"{provenance} — kind: {kind_value}"
    )
    entry = f"{header}\n\n{body.strip()}\n\n"
    path = f"{domain}/raw.md"
    existed = store.exists(path)
    raw_text = store.read(path) or ""
    prefix = "\n" if existed and not (raw_text.endswith("\n\n") or not raw_text) else ""
    store.append(path, prefix + entry)
    new_digest = entry_digest(body.strip())

    append_restore_record(
        config,
        kind="restore",
        archive_digest=full_digest,
        new_digest=new_digest,
        fact_kind=kind_value,
        operator=operator,
        reason=reason,
        restores_superseded=restores_superseded,
        now=now,
        adapter=store,
    )
    return new_digest
