"""DISTILL: consolidate raw into derived distilled.md. Never touches raw.

The caller (human or model) supplies the consolidated body; the library
writes it with provenance frontmatter and enforces the isolation rule by
checksumming raw.md before and after the write. If raw changed in
between, the run fails — DISTILL never alters raw, and it refuses to
certify a run where something else did.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime, timezone

from . import frontmatter as fm
from .adapters import StorageAdapter, default_adapter
from .capture import CaptureError, EvidenceError, Provenance, stamp, validate_strength
from .config import MemoryConfig
from .dream import compute_proposal_digest, parse_proposal
from .evidence import (
    APPLIED_LOG,
    append_evidence_record,
    applied_digests,
    find_entry,
    read_evidence_log,
    verify_evidence_log,
)
from .promotion import PromotionError, verify_promotion

ARTIFACT = "memdate-distilled"
PROTOCOL_VERSION = "memdate/2.0.0"

LIFECYCLES = ("INITIAL", "ITERATIVE", "FINAL")
# FINAL only if the domain's raw record is fully consolidated with no open threads.


class DistillError(ValueError):
    """Raised when a distill run breaks the isolation rules."""


@dataclass
class DistillResult:
    domain: str
    path: str
    lifecycle: str
    raw_untouched: bool
    entities: tuple[str, ...] = ()
    open_questions: tuple[str, ...] = ()
    # PARAM-MEMDATE-014: operator-held digest token for raw.md as certified
    # by this run. Present it as prior_token on the next distill() call;
    # a mismatch refuses the run (inter-run mutation detected).
    raw_token: str = ""
    # Tiered decay (design v1.2 §5, §6): the proposal digest applied
    # by this run, "" when no proposal was applied.
    applied_dream: str = ""


def _read_proposal(proposal_path) -> str:
    """Read a proposal file from a caller-supplied filesystem path.

    The proposal lives OUTSIDE the store root (design P3), so it is
    read with a plain open, not through the store adapter.
    """
    try:
        with open(proposal_path, encoding="utf-8") as f:
            return f.read()
    except OSError as exc:
        raise DistillError(
            f"Cannot read proposal at {proposal_path!r}: {exc} — a "
            f"proposal digest the file does not exist for is refused."
        ) from exc


def _parse_proposal_evidence(lines: list[str]) -> list[dict[str, str]]:
    """Parse a proposal's ``evidence:`` lines into records.

    Each line is ``- <fact digest> | <STRENGTH> | cites: <domain>@
    <timestamp>#<short> | <operator>`` (the shape ``dream()`` writes
    for spotted evidence). A malformed line refuses the whole apply.
    """
    records: list[dict[str, str]] = []
    for line in lines:
        text = line.strip()
        if not text.startswith("- "):
            raise DistillError(
                f"Proposal evidence line {line!r} is malformed — "
                f"expected '- <fact digest> | <strength> | cites: ... "
                f"| <operator>'."
            )
        parts = [p.strip() for p in text[2:].split(" | ")]
        if len(parts) != 4:
            raise DistillError(
                f"Proposal evidence line {line!r}: expected 4 "
                f"' | '-separated fields, found {len(parts)}."
            )
        fact_digest, strength, cites, operator = parts
        if not cites.startswith("cites: "):
            raise DistillError(
                f"Proposal evidence line {line!r}: the citation field "
                f"must start with 'cites: '."
            )
        records.append(
            {
                "fact_digest": fact_digest,
                "strength": strength,
                "cites": cites,
                "operator": operator,
            }
        )
    return records


def _apply_proposal(
    config: MemoryConfig,
    proposal_digest: str,
    proposal_path,
    store: StorageAdapter,
    *,
    operator: str = "operator",
    now: datetime | None = None,
) -> tuple[int, int]:
    """Apply a dream proposal (design v1.2 §5, §6; design P3).

    All verification happens before the first write, so a refused
    apply writes nothing — no archive, no evidence record, no
    APPLIED.md line:

    1. The proposal file must exist and its digest must match
       ``proposal_digest`` (unknown proposal refused).
    2. The digest must not already be in APPLIED.md (re-apply
       refused, receipt on record).
    3. Every evidence record the proposal carries is verified with
       ``verify_promotion(context="evidence")``, and the whole
       EVIDENCE.md log is swept the same way — a failed citation
       refuses the whole apply (cuts, archives, and evidence
       together).
    4. Every cut's fact must exist in raw.md, and no archive target
       may already exist (append-only; overwrite refused).

    Then the writes: archive files (fact bodies looked up from
    raw.md by digest), evidence records (exact-dedupe on the
    fact/strength/cites triple, so a record capture already wrote is
    never double-recorded), and one APPLIED.md line. Returns
    ``(cuts_applied, evidence_appended)``.
    """
    text = _read_proposal(proposal_path)
    computed = compute_proposal_digest(text)
    if computed != proposal_digest.strip().lower():
        raise DistillError(
            f"Proposal digest mismatch: asked to apply "
            f"{proposal_digest[:12]}, the file at {proposal_path!r} "
            f"hashes to {computed[:12]} — an unknown proposal is "
            f"refused."
        )
    if proposal_digest.strip().lower() in applied_digests(
        config, adapter=store
    ):
        raise DistillError(
            f"Proposal {proposal_digest[:12]} was already applied "
            f"(receipt on record in APPLIED.md) — a re-apply is "
            f"refused."
        )
    try:
        proposal = parse_proposal(text)
    except ValueError as exc:
        raise DistillError(
            f"Proposal {proposal_digest[:12]} fails validation: {exc}"
        ) from exc

    evidence_records = _parse_proposal_evidence(proposal["evidence"])

    # Verification, all before any write. A PromotionError or
    # EvidenceError here is a refused apply, not a crash.
    try:
        verified: list[dict[str, object]] = []
        for record in evidence_records:
            strength = validate_strength(record["strength"])
            cited = verify_promotion(
                config,
                record["cites"],
                context="evidence",
                target_digest=record["fact_digest"],
                adapter=store,
            )[0]
            citing = find_entry(
                config, cited.domain, cited.digest_short, adapter=store
            )
            if citing is None:
                raise PromotionError(
                    f"Evidence citation {record['cites']!r}: the citing "
                    f"capture is not in raw.md."
                )
            verified.append(
                {
                    "fact_digest": record["fact_digest"].lower(),
                    "strength": strength,
                    "cites_domain": cited.domain,
                    "cites_timestamp": cited.timestamp,
                    "cites_digest": citing.digest,
                    "operator": record["operator"],
                }
            )
        verify_evidence_log(config, adapter=store)
    except (PromotionError, EvidenceError) as exc:
        raise DistillError(
            f"Proposal {proposal_digest[:12]} refused whole: evidence "
            f"verification failed — {exc}"
        ) from exc

    # Archive pre-checks: every cut's fact must exist, and no archive
    # target may already exist.
    archive_bodies: list[tuple[object, object]] = []
    for cut in proposal["cuts"]:
        entry = find_entry(config, cut["domain"], cut["digest"],
                           adapter=store)
        if entry is None:
            raise DistillError(
                f"Proposal {proposal_digest[:12]} refused whole: cut "
                f"names digest {cut['digest'][:12]} in domain "
                f"{cut['domain']!r}, which is not in raw.md."
            )
        if store.exists(cut["archive"]):
            raise DistillError(
                f"Proposal {proposal_digest[:12]} refused whole: "
                f"archive target {cut['archive']!r} already exists — "
                f"append-only, overwrite refused."
            )
        archive_bodies.append((cut, entry))

    # Writes. Archives first, then evidence, then the APPLIED.md
    # receipt.
    for cut, entry in archive_bodies:
        # The proposal carries the clock as one string ("state 30",
        # "state (interim) 30", "superseded"); split the trailing
        # day count off for the archive frontmatter.
        clock_label, _, clock_days = cut["clock"].rpartition(" ")
        if not clock_days.isdigit():
            clock_label, clock_days = cut["clock"], "0"
        clock = (
            clock_label
            if clock_days == "0"
            else f"{clock_label} {clock_days}"
        )
        fields: dict[str, object] = {
            "artifact": "memdate-archive",
            "domain": cut["domain"],
            "timestamp": cut["timestamp"],
            "digest": cut["digest"],
            "tier": cut["tier"],
            "kind": cut["kind"],
            "clock": clock,
            "last_confirmed": cut["last_confirmed"],
            "reason": cut["reason"],
            "proposal": proposal_digest.strip().lower(),
            "provenance": entry.provenance.value,
        }
        if cut.get("superseding"):
            fields["superseding"] = cut["superseding"]
        store.write(
            cut["archive"],
            fm.render(fields) + entry.body.strip() + "\n",
        )

    existing = {
        (record.fact_digest, record.strength, record.cites)
        for record in read_evidence_log(config, adapter=store)
    }
    appended = 0
    for record in verified:
        cites = (
            f"cites: {record['cites_domain']}@{record['cites_timestamp']}"
            f"#{str(record['cites_digest'])[:12]}"
        )
        key = (
            str(record["fact_digest"]),
            str(record["strength"]),
            cites,
        )
        if key in existing:
            continue  # exact-dedupe: never double-record evidence
        append_evidence_record(
            config,
            fact_digest=str(record["fact_digest"]),
            strength=str(record["strength"]),
            cites_domain=str(record["cites_domain"]),
            cites_timestamp=str(record["cites_timestamp"]),
            cites_digest=str(record["cites_digest"]),
            operator=str(record["operator"]),
            reason=f"applied via proposal {proposal_digest[:12]}",
            now=now,
            adapter=store,
        )
        existing.add(key)
        appended += 1

    store.append(
        APPLIED_LOG,
        f"{stamp(now)} | apply | {proposal_digest.strip().lower()} | "
        f"{operator} | {len(proposal['cuts'])} cuts, {appended} "
        f"evidence records\n",
    )
    return len(proposal["cuts"]), appended


def distill(
    config: MemoryConfig,
    domain: str,
    body: str,
    *,
    entities: list[str] | None = None,
    entity_notes: dict[str, str] | None = None,
    informs: list[str] | None = None,
    open_questions: list[str] | None = None,
    lifecycle: str = "ITERATIVE",
    adapter: StorageAdapter | None = None,
    prior_token: str | None = None,
    apply_proposal: str | None = None,
    proposal_path=None,
    operator: str = "operator",
    now: datetime | None = None,
    # P6 migration (design §2): bank content is imported as a
    # distilled body with provenance OBSERVED (machine-derived, not
    # SAID). Optional and additive — omitted, the field is absent.
    provenance: Provenance | str | None = None,
) -> DistillResult:
    """Write ``<domain>/distilled.md`` with provenance frontmatter.

    - ``body`` is the consolidated synthesis (supplied by the caller).
    - ``entities`` names people/places/concepts this distillation
      references; the cross-domain index uses them. ``entity_notes`` maps
      an entity to a one-line status note.
    - ``informs`` lists other domains this domain's material informs
      (dependency direction).
    - ``open_questions`` are contradictions/unknowns visible in this domain.
    - ``prior_token`` is the ``raw_token`` returned by the previous
      distill run (PARAM-MEMDATE-014). When given, raw.md's current digest
      must match it, or the run is refused: something mutated raw.md
      between runs. Omit it on the first run (bootstrap).
    - ``apply_proposal`` applies a dream proposal by its digest
      (design v1.2 §5, §6; design P3): the cuts are archived, the
      proposal's evidence records are appended, and the digest is
      recorded in the distilled frontmatter (``applied_dream``) and
      in APPLIED.md. ``proposal_path`` is the caller-supplied
      filesystem path of the proposal file (outside the store root);
      it is required when ``apply_proposal`` is given. Default None
      means "no proposal applied", so old call shapes keep working.
      The apply is verified whole before the first write — an
      unknown proposal, a re-apply, a failed evidence citation, a
      cut naming a missing fact, or an existing archive target
      refuses the whole run (``DistillError``) and writes nothing.
      ``operator`` receipts the apply; ``now`` stamps its log lines
      (the distilled ``date`` is unaffected — step 6 owns the clock).
    - Returns a ``DistillResult`` carrying the fresh ``raw_token`` for the
      next run.
    - ``provenance`` (P6 migration, design §2) stamps the distilled
      frontmatter when given — bank content is imported with
      ``provenance=OBSERVED`` (machine-derived, not SAID). Omitted,
      the field is absent and old call shapes are unchanged.
    - Every ``cites:`` claim in the body is linted by
      ``verify_promotion()`` before anything is written: a forged
      citation, a citation to a missing capture, or a citation to a
      non-SAID capture refuses the run (``PromotionError``). A body
      with no citations passes vacuously.
    - The frontmatter ``date`` is always a UTC ISO-8601 timestamp with
      offset (PARAM-MEMDATE-015), taken from the clock — never from a
      caller. v2.0.0 REMOVED the ``today`` override (breaking change,
      named in the CHANGELOG): keeping it while claiming "no hand-typed
      date enters" was a contradiction. The frontmatter carries
      ``date_source: clock`` (the only value it can now take). The one
      exception is the step-5 import mode, which stamps original
      timestamps on captures — ``distill()`` itself never stamps
      history.
    - Raises ``DistillError`` if raw.md is missing (nothing to distill),
      if lifecycle is invalid, if raw.md's bytes changed during the run,
      or if a presented ``prior_token`` does not match raw.md's digest.
    """
    name = config.require_domain(domain)
    text = body.strip()
    if not text:
        raise DistillError("Distilled body must not be empty.")
    cycle = lifecycle.strip().upper()
    if cycle not in LIFECYCLES:
        raise DistillError(
            f"Invalid lifecycle {lifecycle!r}. Use one of: {', '.join(LIFECYCLES)}."
        )
    if informs:
        for other in informs:
            config.require_domain(other)
    prov_value: str | None = None
    if provenance is not None:
        try:
            prov_value = Provenance.coerce(provenance).value
        except CaptureError as exc:
            raise DistillError(
                f"Unknown provenance {provenance!r} for distill."
            ) from exc

    store = adapter or default_adapter(config.root)
    raw_path = f"{name}/raw.md"
    raw_text = store.read(raw_path)
    if raw_text is None:
        raise DistillError(
            f"Cannot distill domain {name!r}: no raw.md exists. "
            f"Capture something first."
        )
    raw_before = store.digest(raw_path)
    if prior_token is not None and prior_token != raw_before:
        raise DistillError(
            f"Inter-run mutation detected: {raw_path} changed since the "
            f"last certified distill run (presented token does not match "
            f"raw.md's current digest). The run is refused — inspect what "
            f"mutated raw.md out-of-band, then re-run with a fresh token."
        )

    # P1: a bad citation refuses the run before anything is written.
    verify_promotion(config, text, adapter=store)

    # T4: the apply path. Verified whole before the first write, so a
    # refused apply writes nothing; the archive/evidence/APPLIED.md
    # writes land before the distilled write, which receipts them.
    applied = ""
    if apply_proposal is not None:
        if proposal_path is None:
            raise DistillError(
                "apply_proposal requires proposal_path — the proposal "
                "file the digest is verified against."
            )
        applied = apply_proposal.strip().lower()
        _apply_proposal(
            config, applied, proposal_path, store,
            operator=operator, now=now,
        )

    fields: dict[str, object] = {
        "artifact": ARTIFACT,
        "domain": name,
        # PARAM-MEMDATE-015 / P4 (step 6): generated stamps are UTC
        # ISO-8601 with offset, never naive, and always from the clock.
        # The `today` override was removed in 2.0.0 — no caller may
        # hand-type a date into a distill.
        "date": datetime.now(timezone.utc).isoformat(),
        "date_source": "clock",
        "protocol": PROTOCOL_VERSION,
        "lifecycle": cycle,
        "entities": [e.strip() for e in (entities or []) if e.strip()],
        "informs": [config.require_domain(d) for d in (informs or [])],
        "open_questions": [q.strip() for q in (open_questions or []) if q.strip()],
    }
    if applied:
        fields["applied_dream"] = applied
    if prov_value is not None:
        fields["provenance"] = prov_value
    if entity_notes:
        fields["entity_notes"] = {k.strip(): v.strip() for k, v in entity_notes.items()}

    document = fm.render(fields) + text.rstrip() + "\n"
    distilled_path = f"{name}/distilled.md"
    store.write(distilled_path, document)

    raw_after = store.digest(raw_path)
    if raw_after != raw_before:
        raise DistillError(
            f"Isolation violation: {raw_path} changed during the distill run. "
            f"DISTILL never alters raw — the run is void; inspect what wrote to raw."
        )

    return DistillResult(
        domain=name,
        path=distilled_path,
        lifecycle=cycle,
        raw_untouched=True,
        entities=tuple(fields["entities"]),  # type: ignore[arg-type]
        open_questions=tuple(fields["open_questions"]),  # type: ignore[arg-type]
        raw_token=raw_after,
        applied_dream=applied,
    )


def read_distilled(
    config: MemoryConfig,
    domain: str,
    *,
    adapter: StorageAdapter | None = None,
) -> tuple[dict[str, object], str] | None:
    """Return ``(frontmatter, body)`` for a domain's distilled.md, or None."""
    name = config.require_domain(domain)
    store = adapter or default_adapter(config.root)
    text = store.read(f"{name}/distilled.md")
    if text is None:
        return None
    fields, body = fm.split(text)
    fm.require(fields, "artifact", "domain", "date", "protocol", "lifecycle",
               what=f"distilled.md for {name!r}")
    if fields.get("artifact") != ARTIFACT:
        raise DistillError(
            f"distilled.md for {name!r} has artifact {fields.get('artifact')!r}, "
            f"expected {ARTIFACT!r}."
        )
    return fields, body
