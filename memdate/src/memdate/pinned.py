"""PINNED: the pin list (design P2, build step 3).

``PINNED.md`` at the store root is the derived current list of facts
that must never decay, keyed by (domain, timestamp, digest) with a
reason each. ``PINNED-log.md`` is the append-only record: every pin
and unpin appends a line (clock stamp, digest, operator, reason).
``PINNED.md`` is regenerated from the log the way the index is
regenerated from distilled files — overwriting it loses nothing,
because the log is the record.

Frontmatter validation for ``PINNED.md`` (the same ``require()``
shape ``read_distilled()`` uses for its artifact): ``artifact:
memdate-pinned``, clock ``date``, ``protocol``, ``pinned_by``.

The pin list holds MEMORY (facts that must never decay). The hard
lines — the spend cap, never send without his word — are gates, not
memory, and do NOT go in the pin list.

The decay exemption is a dream()-side convention: ``dream()`` reads
``PINNED.md`` (via :func:`pinned_digests`) and never proposes a cut
or archive for a PINNED entry, at any age, on any clock — including
a superseded pinned fact, which must be unpinned first. Nothing
stops a caller from distilling over a pinned entry; the design does
not claim otherwise.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

from . import frontmatter as fm
from .adapters import StorageAdapter, default_adapter
from .capture import stamp
from .config import MemoryConfig
from .evidence import find_entry

PINNED_FILE = "PINNED.md"
PINNED_LOG = "PINNED-log.md"
PINNED_ARTIFACT = "memdate-pinned"
# Tracks the package version (__init__.__version__); bump with the
# 2.0.0 release. The tiered T-PINNED test hand-writes this same
# string, so writer and hand-written files agree.
PINNED_PROTOCOL = "memdate/2.0.0"

# Entry line: "- <domain>@<timestamp>#<digest-short> — <reason>".
# The reason is everything after the first " — " separator.
_ENTRY_RE = re.compile(
    r"^([^@\s]+)@([^#\s]+)#([0-9a-fA-F]{7,64})$"
)
SHORT_DIGEST_LEN = 12


class PinnedError(ValueError):
    """A pin operation was refused, or PINNED.md / PINNED-log.md
    cannot be read or trusted."""


@dataclass
class PinEntry:
    """One entry of the derived pin list."""

    domain: str
    timestamp: str
    digest: str  # 12-char short digest, as stored in PINNED.md
    reason: str


@dataclass
class PinLogEntry:
    """One parsed line of PINNED-log.md."""

    timestamp: str  # clock stamp of the record
    action: str  # "pin" | "unpin"
    domain: str
    fact_timestamp: str
    digest: str  # 12-char short digest
    operator: str
    reason: str


def _cite(domain: str, timestamp: str, digest: str) -> str:
    """Canonical pin coordinate: ``domain@timestamp#short``."""
    return f"{domain}@{timestamp}#{digest[:SHORT_DIGEST_LEN]}"


# ---------------------------------------------------------------- logs

def parse_pin_log(text: str) -> list[PinLogEntry]:
    """Parse PINNED-log.md lines.

    Blank lines are skipped; a malformed line raises PinnedError (a
    log the library cannot read is a log it cannot trust).
    """
    entries: list[PinLogEntry] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        parts = [p.strip() for p in line.split(" | ")]
        if len(parts) != 5:
            raise PinnedError(
                f"PINNED-log.md line {lineno}: expected 5 ' | '-"
                f"separated fields, found {len(parts)}."
            )
        ts, action, cite, operator, reason = parts
        if action not in ("pin", "unpin"):
            raise PinnedError(
                f"PINNED-log.md line {lineno}: unknown action "
                f"{action!r}."
            )
        match = _ENTRY_RE.match(cite)
        if not match:
            raise PinnedError(
                f"PINNED-log.md line {lineno}: malformed pin "
                f"coordinate {cite!r}."
            )
        domain, fact_ts, short = match.groups()
        entries.append(
            PinLogEntry(
                timestamp=ts,
                action=action,
                domain=domain,
                fact_timestamp=fact_ts,
                digest=short.lower(),
                operator=operator,
                reason=reason,
            )
        )
    return entries


def read_pin_log(
    config: MemoryConfig,
    *,
    adapter: StorageAdapter | None = None,
) -> list[PinLogEntry]:
    """Return the parsed PINNED-log.md, or [] if it does not exist."""
    store = adapter or default_adapter(config.root)
    text = store.read(PINNED_LOG)
    return parse_pin_log(text) if text is not None else []


def _current_pins(
    config: MemoryConfig,
    *,
    adapter: StorageAdapter | None = None,
) -> dict[tuple[str, str, str], str]:
    """The log-derived current pin list: (domain, timestamp, short)
    -> reason. Pin adds, unpin removes, in log order; a later pin
    after an unpin re-pins with its own reason."""
    store = adapter or default_adapter(config.root)
    pins: dict[tuple[str, str, str], str] = {}
    for row in read_pin_log(config, adapter=store):
        key = (row.domain, row.fact_timestamp, row.digest)
        if row.action == "pin":
            pins[key] = row.reason
        else:
            pins.pop(key, None)
    return pins


# ------------------------------------------------------------- PINNED.md

def read_pinned(
    config: MemoryConfig,
    *,
    adapter: StorageAdapter | None = None,
) -> list[PinEntry]:
    """Return the derived pin list from PINNED.md, or [] if the file
    does not exist yet.

    Frontmatter is validated strictly — the same ``require()`` shape
    ``read_distilled()`` uses, plus the artifact value check. A
    malformed entry line raises PinnedError: a derived file the
    library cannot read is a file it cannot trust.
    """
    store = adapter or default_adapter(config.root)
    text = store.read(PINNED_FILE)
    if text is None:
        return []
    fields, body = fm.split(text)
    fm.require(fields, "artifact", "date", "protocol", "pinned_by",
               what="PINNED.md")
    if fields.get("artifact") != PINNED_ARTIFACT:
        raise PinnedError(
            f"PINNED.md has artifact {fields.get('artifact')!r}, "
            f"expected {PINNED_ARTIFACT!r}."
        )
    entries: list[PinEntry] = []
    for lineno, line in enumerate(body.splitlines(), 1):
        if not line.strip():
            continue
        if not line.startswith("- "):
            raise PinnedError(
                f"PINNED.md line {lineno}: expected a '- ' entry "
                f"line, found {line!r}."
            )
        cite, sep, reason = line[2:].partition(" — ")
        if not sep or not reason.strip():
            raise PinnedError(
                f"PINNED.md line {lineno}: entry without a reason "
                f"(expected '- domain@timestamp#digest — reason')."
            )
        match = _ENTRY_RE.match(cite.strip())
        if not match:
            raise PinnedError(
                f"PINNED.md line {lineno}: malformed pin coordinate "
                f"{cite.strip()!r}."
            )
        domain, fact_ts, short = match.groups()
        entries.append(
            PinEntry(
                domain=domain,
                timestamp=fact_ts,
                digest=short.lower(),
                reason=reason.strip(),
            )
        )
    return entries


def pinned_digests(
    config: MemoryConfig,
    *,
    adapter: StorageAdapter | None = None,
) -> set[str]:
    """The short digests pinned in PINNED.md (the read half of P2).

    A missing PINNED.md pins nothing. This is what ``dream()`` reads
    — the exemption check lives where dream reads its inputs.
    """
    return {entry.digest for entry in read_pinned(config, adapter=adapter)}


def is_pinned(
    config: MemoryConfig,
    domain: str,
    digest: str,
    *,
    adapter: StorageAdapter | None = None,
) -> bool:
    """True iff the fact is in the derived pin list.

    ``digest`` may be a full digest or a short prefix (>= 7 hex).
    """
    store = adapter or default_adapter(config.root)
    want = digest.strip().lower()
    return any(
        short.startswith(want) or want.startswith(short)
        for short in pinned_digests(config, adapter=store)
    )


def regenerate_pinned(
    config: MemoryConfig,
    *,
    operator: str = "operator",
    now: datetime | None = None,
    adapter: StorageAdapter | None = None,
) -> list[PinEntry]:
    """Rewrite PINNED.md from PINNED-log.md and return the list.

    The log is the record; this file is the derived current list.
    Overwriting it loses nothing. Entries render sorted by (domain,
    timestamp, digest) so regeneration is deterministic. The
    frontmatter's ``pinned_by`` names the operator of the most
    recent log line — the actor who last changed the list — or the
    caller when the log is empty.
    """
    store = adapter or default_adapter(config.root)
    pins = _current_pins(config, adapter=store)
    rows = read_pin_log(config, adapter=store)
    pinned_by = rows[-1].operator if rows else operator
    fields: dict[str, object] = {
        "artifact": PINNED_ARTIFACT,
        "date": stamp(now),
        "protocol": PINNED_PROTOCOL,
        "pinned_by": pinned_by,
    }
    lines = [
        f"- {_cite(domain, ts, short)} — {reason}"
        for (domain, ts, short), reason in sorted(pins.items())
    ]
    body = "\n".join(lines)
    if body:
        body += "\n"
    store.write(PINNED_FILE, fm.render(fields) + body)
    return [
        PinEntry(domain=domain, timestamp=ts, digest=short, reason=reason)
        for (domain, ts, short), reason in sorted(pins.items())
    ]


# ------------------------------------------------------------ operations

def pin(
    config: MemoryConfig,
    domain: str,
    digest: str,
    reason: str,
    *,
    operator: str = "operator",
    now: datetime | None = None,
    adapter: StorageAdapter | None = None,
) -> PinEntry:
    """Pin a fact: it must never decay.

    The fact must exist in ``domain`` (full digest or short prefix).
    ``reason`` is required — a pin with no reason is unauditable and
    is refused. Pinning an already-pinned fact is refused and writes
    no log line (a duplicate receipt would be noise the log cannot
    distinguish from a real change — the set_kind precedent). The
    pin is receipted in PINNED-log.md and PINNED.md is regenerated
    from the log.
    """
    store = adapter or default_adapter(config.root)
    name = config.require_domain(domain)
    if not reason.strip():
        raise PinnedError("pin requires a non-blank reason.")
    entry = find_entry(config, name, digest, adapter=store)
    if entry is None:
        raise PinnedError(
            f"pin: no fact with digest {digest!r} in domain {name!r}."
        )
    cite = _cite(name, entry.timestamp, entry.digest)
    key = (name, entry.timestamp, entry.digest[:SHORT_DIGEST_LEN])
    if key in _current_pins(config, adapter=store):
        raise PinnedError(
            f"Fact {cite} is already pinned — refusing a duplicate "
            f"pin receipt."
        )
    line = (
        f"{stamp(now)} | pin | {cite} | {operator} | "
        f"{reason.strip()}\n"
    )
    store.append(PINNED_LOG, line)
    regenerate_pinned(config, operator=operator, now=now, adapter=store)
    return PinEntry(
        domain=name,
        timestamp=entry.timestamp,
        digest=entry.digest[:SHORT_DIGEST_LEN],
        reason=reason.strip(),
    )


def unpin(
    config: MemoryConfig,
    domain: str,
    digest: str,
    reason: str,
    *,
    operator: str = "operator",
    now: datetime | None = None,
    adapter: StorageAdapter | None = None,
) -> PinEntry:
    """Unpin a fact: the normal tier rules apply to it again.

    The fact must be currently pinned (per the log — the record of
    record) or the call is refused. ``reason`` is required. The
    unpin is receipted in PINNED-log.md and PINNED.md is regenerated
    from the log. The log line stays as history; unpinning never
    erases the pin that was.
    """
    store = adapter or default_adapter(config.root)
    name = config.require_domain(domain)
    if not reason.strip():
        raise PinnedError("unpin requires a non-blank reason.")
    entry = find_entry(config, name, digest, adapter=store)
    if entry is None:
        raise PinnedError(
            f"unpin: no fact with digest {digest!r} in domain {name!r}."
        )
    cite = _cite(name, entry.timestamp, entry.digest)
    key = (name, entry.timestamp, entry.digest[:SHORT_DIGEST_LEN])
    pins = _current_pins(config, adapter=store)
    if key not in pins:
        raise PinnedError(
            f"Fact {cite} is not pinned — refusing an unpin with "
            f"no pin on record."
        )
    old_reason = pins[key]
    line = (
        f"{stamp(now)} | unpin | {cite} | {operator} | "
        f"{reason.strip()}\n"
    )
    store.append(PINNED_LOG, line)
    regenerate_pinned(config, operator=operator, now=now, adapter=store)
    return PinEntry(
        domain=name,
        timestamp=entry.timestamp,
        digest=entry.digest[:SHORT_DIGEST_LEN],
        reason=old_reason,
    )
