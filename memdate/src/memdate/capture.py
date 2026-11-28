"""CAPTURE: append-only, timestamped raw records. Never interprets.

The isolation rule is enforced two ways:
1. Structural: ``capture()`` only ever appends. It has no code path that
   modifies, reorders, or deletes prior entries.
2. Heuristic: the entry text is scanned for interpretation markers
   (configurable; see ``config.MemoryConfig.interpretation_markers``).
   A hit raises ``InterpretationError`` unless the caller passes
   ``force=True``, in which case the bypass is recorded in the entry
   header — the exception is visible, never silent.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum

from .adapters import StorageAdapter, default_adapter
from .config import MemoryConfig
from .kind import (
    CompositeKindError,
    Kind,
    KindError,
    scan_composite,
    validate_kind,
)


class CaptureError(ValueError):
    """Base for capture failures."""


class InterpretationError(CaptureError):
    """The entry looks like synthesis, not capture. Move it to DISTILL."""


class EvidenceError(ValueError):
    """An evidence linkage does not verify: a ``confirms`` target that
    does not exist in the store, a ``revives`` digest with no archive
    file, a missing or invalid strength judgment, or a strength passed
    without anything to confirm. Lives here (not in evidence.py) so
    evidence.py can import it without a cycle: capture.py imports
    nothing from evidence.py at module level."""


# Strength values a caller may judge an evidence record with.
# SUPERSEDED is deliberately absent: it is a record type (an explicit
# operator act via supersede()), never a strength argument.
STRENGTHS = ("STRONG", "WEAK")


def validate_strength(value: str | None) -> str:
    """Return the normalized strength (``STRONG`` / ``WEAK``).

    Accepts either case (like ``Provenance.coerce``). ``None`` means
    "no judgment was made" and raises — strength is required whenever
    evidence is recorded, and there is no default anywhere.
    """
    if value is None:
        raise EvidenceError(
            "strength required: STRONG or WEAK, with the operator's "
            "judgment. There is no default strength."
        )
    if isinstance(value, str) and value.strip().upper() in STRENGTHS:
        return value.strip().upper()
    raise EvidenceError(
        f"Unknown strength {value!r}. Use STRONG or WEAK. SUPERSEDED "
        f"is not a strength value — supersession is an explicit "
        f"operator act (see supersede())."
    )


class Provenance(str, Enum):
    """Who the captured words come from. Caller-attested metadata (P1).

    SAID — text Ryan typed himself, in his own words. Only a SAID
    capture may carry a standing rule (see ``verify_promotion``).
    PASTED — text pasted in from elsewhere. OBSERVED — text the system
    recorded. The default is OBSERVED, never SAID: nothing promotes
    by accident.
    """

    SAID = "SAID"
    PASTED = "PASTED"
    OBSERVED = "OBSERVED"

    @classmethod
    def coerce(cls, value: "Provenance | str") -> "Provenance":
        """Accept a Provenance or a case-insensitive string; reject the rest."""
        if isinstance(value, cls):
            return value
        if isinstance(value, str):
            try:
                return cls(value.strip().upper())
            except ValueError:
                pass
        raise CaptureError(
            f"Unknown provenance {value!r}. Use one of: "
            f"{', '.join(m.value for m in cls)}."
        )


ENTRY_HEADER_PREFIX = "## "


def scan_interpretation(text: str, markers: tuple[str, ...]) -> list[str]:
    """Return the interpretation markers found in text (case-insensitive)."""
    lowered = text.lower()
    return [m for m in markers if m.lower() in lowered]


def stamp(now: datetime | None = None) -> str:
    """UTC ISO-8601 timestamp with offset (PARAM-MEMDATE-015).

    One format everywhere: no naive timestamps leave this function.
    A naive ``now`` is assumed UTC (documented; callers should prefer
    aware datetimes).
    """
    dt = now if now is not None else datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()


@dataclass
class CaptureResult:
    domain: str
    path: str
    timestamp: str
    bytes_written: int
    bypassed_check: bool
    provenance: str = "OBSERVED"
    kind: str = "unknown"
    # Full digest of the entry body just written (entry_digest(body)).
    digest: str = ""
    # Full digest of the fact this capture confirms / revives, if any.
    confirms: str | None = None
    revives: str | None = None
    # P6 import mode: the original date preserved as data (never faked
    # as clock time). None for a live capture.
    original_timestamp: str | None = None


def capture(
    config: MemoryConfig,
    domain: str,
    text: str,
    *,
    source: str = "",
    now: datetime | None = None,
    force: bool = False,
    provenance: Provenance | str = Provenance.OBSERVED,
    adapter: StorageAdapter | None = None,
    # Tiered decay (design v1.2 §2.2, §3.4, §6.2).
    kind: "Kind | str | None" = None,
    confirms: str | None = None,
    strength: str | None = None,
    sub_fact: str | None = None,
    revives: str | None = None,
    import_mode: bool = False,
    # P6 import mode (design §1/P6, §4 step 5): the original date of
    # the imported record, preserved as data — stamped as such in the
    # header, never faked as clock time. Requires import_mode=True.
    original_timestamp: str | None = None,
    operator: str = "operator",
) -> CaptureResult:
    """Append one raw record to ``<domain>/raw.md``.

    Raises ``InterpretationError`` if the text trips an interpretation
    marker (unless ``force=True``), ``CaptureError`` on empty text, an
    unknown domain, or an unknown provenance value. Never touches any
    other file.

    ``provenance`` defaults to OBSERVED, never SAID — nothing promotes
    by accident. Pass SAID only for text Ryan typed himself, in his
    own words. The header always stamps the provenance, so every entry
    in raw.md is self-describing.

    Tiered decay arguments (all optional, all validated before any
    write — a refused capture writes nothing, neither the capture nor
    any evidence record):

    - ``kind`` — one of the four exact strings (``event`` / ``state`` /
      ``standing`` / ``unknown``). Anything else raises ``KindError``
      (no coercion, no case-folding). ``None`` means "not passed":
      pre-cutover it records ``kind: unknown``; after the cutover
      (``config.kind_required``) it raises ``KindError``, unless
      ``import_mode`` is set (the P6 migration path, which stamps the
      import bypass in the header).
    - ``confirms`` — the digest of a fact this capture restates. The
      digest must exist in the store or the capture is refused
      (``EvidenceError``). ``strength`` is required whenever
      ``confirms`` is passed (no default); a ``strength`` without
      ``confirms`` is refused too. The evidence record is appended to
      ``EVIDENCE.md`` with a library-derived ``cites:`` field — a
      caller-supplied ``cites:`` string in the body is ignored.
    - ``sub_fact`` — required when the body carries >= 2 distinct ISO
      dates or >= 2 sub-bullet lines (``CompositeKindError`` otherwise,
      naming the count found). The kind then attaches to the named
      sub-fact. Enum validation precedes the composite scan: an
      invalid kind raises ``KindError`` before any composite check.
    - ``revives`` — the digest of an archived fact this capture
      revives. ``kind`` is required (no default) when ``revives`` is
      given, and the archive digest must exist in ``archive/`` or the
      capture is refused (``EvidenceError``). The revival is receipted
      in ``RESTORE-log.md``.
    - ``import_mode`` — the P6 migration path (design §1/P6, §4 step
      5). It imports history; it does not capture new synthesis. The
      interpretation-marker scan is bypassed BY DESIGN and the bypass
      is stamped in the header (``imported, ..., marker-scan
      bypassed``); the composite scan is likewise bypassed when no
      kind is given (kind stays ``unknown (import, unclassified)`` —
      there is no sub-fact to attach a kind to). ``import_mode`` also
      exempts the ``kind_required`` cutover. ``original_timestamp``
      carries the record's original date, preserved as data and
      stamped as ``imported, original: <date>`` — it is never faked
      as clock time. ``original_timestamp`` without ``import_mode``
      is refused: a live capture has no original date to preserve.
    """
    name = config.require_domain(domain)
    body = text.strip()
    if not body:
        raise CaptureError("Capture text must not be empty.")
    prov = Provenance.coerce(provenance)

    # P6 import mode: the original date is preserved data, never a
    # faked clock stamp — and it only exists on the import path.
    original_ts: str | None = None
    if original_timestamp is not None:
        if not import_mode:
            raise CaptureError(
                "original_timestamp requires import_mode=True: a live "
                "capture has no original date to preserve."
            )
        original_ts = original_timestamp.strip()
        if not original_ts:
            raise CaptureError("original_timestamp must not be blank.")

    # Argument validation first, in the order the design pins:
    # enum validation precedes the composite scan (T-COMPOSITE-KIND).
    kind_value = validate_kind(kind)
    if kind_value is None:
        if config.kind_required and not import_mode:
            raise KindError(
                "kind required after cutover. Pass kind= explicitly "
                "(event / state / standing / unknown)."
            )
        kind_value = "unknown"
    if confirms is not None and strength is None:
        raise EvidenceError(
            "strength required: STRONG or WEAK, with the operator's "
            "judgment. There is no default strength."
        )
    if confirms is None and strength is not None:
        raise EvidenceError(
            "strength given without confirms: a strength judgment "
            "attaches to a fact being restated, and there is none here."
        )
    strength_value = validate_strength(strength) if confirms is not None else None
    if revives is not None and kind is None:
        raise KindError(
            "kind required with revives: revival is the moment to "
            "decide what the fact is, and the kind must be stated, "
            "not inherited silently."
        )

    # Target verification — lazily imported: evidence.py imports this
    # module at top level, so a top-level import here would cycle.
    store = adapter or default_adapter(config.root)
    confirms_full: str | None = None
    if confirms is not None:
        from .evidence import fact_exists

        confirms_full = fact_exists(config, confirms, adapter=store)
        if confirms_full is None:
            raise EvidenceError(
                f"confirms target {confirms!r} does not exist in the "
                f"store — a reconfirmation must name a fact that is "
                f"there. Nothing was written."
            )
    revives_full: str | None = None
    if revives is not None:
        from .evidence import find_archive

        revives_full = find_archive(config, revives, adapter=store)
        if revives_full is None:
            raise EvidenceError(
                f"revives target {revives!r} has no archive file — a "
                f"revival must name an archived fact. Nothing was "
                f"written."
            )

    # Composite scan (syntactic: counts dates in non-heading lines
    # and bullets, never judges meaning). Runs after enum validation,
    # before the interpretation scan. A first-line ATX heading's date
    # does not count — it is the entry's own date. Skipped on the P6
    # import path when no kind is given: kind stays unclassified, so
    # there is no sub-fact to attach a kind to. An explicit kind in
    # import mode still runs the scan — a stated kind is a claim, not
    # an import.
    n_dates, n_bullets = scan_composite(body)
    if (
        (n_dates >= 2 or n_bullets >= 2)
        and not (sub_fact or "").strip()
        and not (import_mode and kind is None)
    ):
        what = (
            f"{n_dates} dates" if n_dates >= 2 else f"{n_bullets} sub-bullets"
        )
        raise CompositeKindError(
            f"body carries {what}; name the sub-fact with "
            f"sub_fact= (the kind attaches to the named sub-fact)."
        )

    # P6 import mode bypasses the interpretation scan BY DESIGN (it
    # imports history, it does not capture new synthesis). The bypass
    # is stamped in the header below — never silent.
    hits = [] if import_mode else scan_interpretation(body, config.interpretation_markers)
    if hits and not force:
        raise InterpretationError(
            f"Entry looks like interpretation, not capture — markers found: "
            f"{', '.join(hits)}. Rewrite as raw record, or pass force=True "
            f"to record the bypass explicitly."
        )

    ts = stamp(now)
    header = f"{ENTRY_HEADER_PREFIX}{ts}"
    if import_mode:
        # Design §1/P6 header shape: "imported, original: <date>,
        # marker-scan bypassed" — the original date preserved as data,
        # the bypass stamped, never faked as clock time.
        segment = " — imported"
        if original_ts is not None:
            segment += f", original: {original_ts}"
        segment += ", marker-scan bypassed"
        header += segment
    if source.strip():
        header += f" — source: {source.strip()}"
    header += f" — provenance: {prov.value}"
    header += f" — kind: {kind_value}"
    if import_mode and kind is None:
        header += " (import, unclassified)"
    if (sub_fact or "").strip():
        header += f" — sub-fact: {sub_fact.strip()}"
    if confirms_full is not None:
        header += (
            f" — confirms: {confirms_full[:12]} "
            f"({strength_value.lower()}, judged by {operator})"  # type: ignore[union-attr]
        )
    if revives_full is not None:
        header += f" — revives: {revives_full}"
    if hits:
        header += " — [interpretation-check bypassed: " + ", ".join(hits) + "]"
    entry = f"{header}\n\n{body}\n\n"

    path = f"{name}/raw.md"
    existed = store.exists(path)
    store.append(path, ("\n" if existed and not _ends_blank(store, path) else "") + entry)

    # Library-derived digest of the entry just written.
    from .promotion import entry_digest

    digest = entry_digest(body)

    # The evidence record (capture-time point): the cites: field is
    # derived from the capture just written, never taken from the
    # caller — a forged cites: string in the body is ignored.
    if confirms_full is not None:
        from .evidence import append_evidence_record

        append_evidence_record(
            config,
            fact_digest=confirms_full,
            strength=strength_value,  # type: ignore[arg-type]
            cites_domain=name,
            cites_timestamp=ts,
            cites_digest=digest,
            operator=operator,
            adapter=store,
        )
    # The revival receipt (RESTORE-log.md).
    if revives_full is not None:
        from .evidence import append_restore_record

        append_restore_record(
            config,
            kind="revive",
            archive_digest=revives_full,
            new_digest=digest,
            fact_kind=kind_value,
            operator=operator,
            reason=f"revived by capture {digest[:12]}",
            adapter=store,
        )

    return CaptureResult(
        domain=name,
        path=path,
        timestamp=ts,
        bytes_written=len(entry.encode("utf-8")),
        # The check was bypassed by design on the import path (the
        # scan never ran) as well as by force=True on a live capture.
        bypassed_check=bool(hits) or import_mode,
        provenance=prov.value,
        kind=kind_value,
        digest=digest,
        confirms=confirms_full,
        revives=revives_full,
        original_timestamp=original_ts,
    )


def _ends_blank(store: StorageAdapter, path: str) -> bool:
    text = store.read(path) or ""
    return text.endswith("\n\n") or not text


def read_raw(
    config: MemoryConfig,
    domain: str,
    *,
    adapter: StorageAdapter | None = None,
) -> str | None:
    """Return a domain's raw.md, or None if it has no captures yet."""
    name = config.require_domain(domain)
    store = adapter or default_adapter(config.root)
    return store.read(f"{name}/raw.md")


def route(kind: str) -> str:
    """The decision rule as a dispatch: recording→capture, consolidating→distill.

    ``kind`` must be exactly "capture" or "distill". Anything else —
    including "both" — raises, because the skill forbids performing both
    implicitly in one operation.
    """
    normalized = kind.strip().lower()
    if normalized == "capture":
        return "capture"
    if normalized == "distill":
        return "distill"
    raise CaptureError(
        f"Unknown operation {kind!r}: use 'capture' for recording new "
        f"information, 'distill' for consolidating existing information. "
        f"Never both in one operation."
    )
