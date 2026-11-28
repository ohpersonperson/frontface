"""DREAM: compute the tiered proposal. Reads everything, writes one file.

``dream()`` reads raw + distilled + PINNED + EVIDENCE.md + KIND-log.md
(+ RESTORE-log.md) and writes a proposal to a CALLER-SUPPLIED path
OUTSIDE the store root. The store tree is byte-identical after the run
— ``dream()`` itself changes nothing; ``distill(apply_proposal=...)``
applies a proposal, explicitly, with a receipt.

Per fact (design v1.2 §5.1) the library computes:

- **Tier** — from pin status, then kind (current kind from the
  KIND-log; ``unknown`` if no kind recorded).
- **last_confirmed** — the latest STRONG evidence record for the
  fact in EVIDENCE.md, else the fact's own date. Computed ONLY from
  records whose strength reads STRONG.
- **last_seen** — the latest evidence record of any strength, else
  the fact's own date.
- **Age** — clock now minus ``last_confirmed``, in days.
- **Kind/evidence contradiction** — an ``event`` fact with a STRONG
  evidence record: the event clock is suspended for that fact —
  indefinitely, until ``set_kind()`` — and it is listed under
  ``kind-review:``, never proposed for archive while the
  contradiction stands.

Eligibility for archive in a proposal:

- EVENT and age > state clock (interim) -> archivable, AGED_OUT,
  clock labeled ``"state (interim)"``.
- STATE and age > ``decay_days_state`` -> archivable, AGED_OUT.
- UNKNOWN and ``unknown_clock = "state"`` (opt-in) and age >
  ``decay_days_state`` -> archivable, AGED_OUT. UNKNOWN and
  ``unknown_clock = "never"`` (default) -> never archivable.
- Any kind, superseded by a newer fact -> archivable at any age,
  reason SUPERSEDED. Supersession is an explicit operator act, so it
  archives regardless of age (PINNED/STANDING still never archive).
- PINNED or STANDING -> never archivable, at any age.

The budget is the trigger; the tiers are the selection rule. A
domain over budget whose only facts are ineligible yields a proposal
with zero cuts and a non-empty HELD section — the proposal reports
the overage, it does not invent cuts to meet it.

The proposal file carries a ``proposal_digest:`` line in its
frontmatter: the SHA-256 of the document with that line removed, so
``distill()`` can verify the proposal it is asked to apply is the
proposal that was written. See :func:`compute_proposal_digest`.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timezone

from . import frontmatter as fm
from .adapters import StorageAdapter, default_adapter
from .config import MemoryConfig
from .evidence import (
    applied_stamp,
    archived_digests,
    current_kind,
    evidence_for,
    iter_facts,
    kind_pass_complete,
    read_archive,
    read_evidence_log,
    read_restore_log,
    superseded_by,
)
from .promotion import parse_citations, parse_raw_entries

PROPOSAL_ARTIFACT = "memdate-dream-proposal"

# Tiers, in the order the proposal lists them.
TIERS = ("PINNED", "STANDING", "EVENT", "STATE", "UNKNOWN")

# The event clock is not set (design §4.2). The interim is the state
# clock, labeled as such in every per-cut record it touches, and the
# candidate 7 days stays a labeled guess in the proposal header —
# never a config key.
EVENT_CLOCK_LABEL = "state (interim)"
EVENT_CLOCK_HEADER = (
    "event clock: INTERIM = state clock; candidate 7 days awaits "
    "re-run measurement"
)


@dataclass
class CutRecord:
    """One proposed cut, with the §5.2 audit record."""

    domain: str
    digest: str
    timestamp: str
    tier: str
    kind: str
    last_confirmed: date
    last_confirmed_cites: str  # "none on record" or the citing capture
    weak_sightings: list[tuple[date, str]] = field(default_factory=list)
    age: int = 0
    clock: str = ""
    clock_days: int = 0
    reason: str = "AGED_OUT"
    superseding_digest: str | None = None
    archive: str = ""

    def render(self) -> str:
        lines = [
            "## cut",
            f"domain: {self.domain}",
            f"digest: {self.digest}",
            f"timestamp: {self.timestamp}",
            f"tier: {self.tier}",
            f"kind: {self.kind}",
            f"last_confirmed: {self.last_confirmed.isoformat()}",
            f"last_confirmed_cites: {self.last_confirmed_cites}",
        ]
        if self.weak_sightings:
            seen = "; ".join(
                f"{d.isoformat()} WEAK {cites}" for d, cites in self.weak_sightings
            )
            lines.append(f"seen_not_confirmed: {seen}")
        else:
            lines.append("seen_not_confirmed: none")
        lines += [
            f"age: {self.age}",
            f"clock: {self.clock} {self.clock_days}",
            f"reason: {self.reason}",
        ]
        if self.superseding_digest:
            lines.append(f"superseding: {self.superseding_digest}")
        lines.append(f"archive: {self.archive}")
        return "\n".join(lines) + "\n"


@dataclass
class FactState:
    """The §5.1 computation for one fact."""

    domain: str
    digest: str
    timestamp: str
    body: str
    kind: str
    tier: str
    last_confirmed: date
    last_seen: date
    age: int
    weak_sightings: list[tuple[date, str]]
    contradiction: bool = False  # event kind + STRONG evidence
    superseding_digest: str | None = None
    restored_from: str | None = None
    restored_unconfirmed: bool = False
    # True when an archive file exists for this digest. A restored
    # copy carries this too (its archive stays as history); the
    # original entry is filtered out of the proposal by
    # compute_fact_states, so an archived flag on a listed state
    # always names a live restored copy.
    archived: bool = False


@dataclass
class DreamResult:
    path: str
    digest: str
    cuts: list[CutRecord]
    unclassified: int
    kind_review: int
    held: int
    over_budget: dict[str, tuple[int, int]]  # domain -> (lines, budget)


def _date_of(timestamp: str) -> date:
    return date.fromisoformat(timestamp[:10])


def _now_date(now: datetime | None) -> tuple[datetime, date]:
    dt = now if now is not None else datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    dt = dt.astimezone(timezone.utc)
    return dt, dt.date()


def read_pinned_digests(
    config: MemoryConfig,
    *,
    adapter: StorageAdapter | None = None,
) -> set[str]:
    """Digest shorts pinned in PINNED.md (the read half of P2).

    Step 3: this delegates to :mod:`memdate.pinned`, which validates
    the frontmatter strictly — a missing PINNED.md pins nothing,
    but a PINNED.md whose frontmatter fails validation raises, the
    same way a distilled.md with bad frontmatter raises. A derived
    file the library cannot read is a file it cannot trust. The
    exemption itself lives in :func:`compute_fact_states`: a PINNED
    tier is never eligible for archive, at any age, on any clock —
    including a superseded pinned fact, which must be unpinned
    first.
    """
    from .pinned import pinned_digests

    store = adapter or default_adapter(config.root)
    return pinned_digests(config, adapter=store)


def _is_pinned(digest: str, pinned_shorts: set[str]) -> bool:
    return any(digest.startswith(short) for short in pinned_shorts)


def compute_fact_states(
    config: MemoryConfig,
    *,
    now: datetime | None = None,
    adapter: StorageAdapter | None = None,
) -> list[FactState]:
    """The §5.1 computation for every fact in the store.

    Facts whose archived copy was restored are handled per §6.4: the
    pre-restore original (same digest, no restored-from stamp) is not
    re-proposed; the restored capture ages normally from its restore
    date. An archived fact that was never restored is likewise never
    re-proposed — the archive is the record of the archiving, and a
    second apply would fail the archive-exists pre-check anyway, so
    offering the cut again would only be noise. The restored copy
    (restored-from stamp set) is the live fact and ages normally.
    """
    store = adapter or default_adapter(config.root)
    _, today = _now_date(now)
    pinned = read_pinned_digests(config, adapter=store)
    evidence = read_evidence_log(config, adapter=store)
    restored_digests = {
        row["archive_digest"]
        for row in read_restore_log(config, adapter=store)
        if row["action"] == "restore"
    }
    archived = archived_digests(config, adapter=store)

    states: list[FactState] = []
    for domain, entry in iter_facts(config, adapter=store):
        # Archived and not the restored copy: the fact already left
        # the live block; do not propose it again.
        if entry.restored_from is None and entry.digest in archived:
            continue
        kind = current_kind(config, domain, entry.digest, adapter=store)
        own_date = _date_of(entry.timestamp)
        last_confirmed, last_seen, weak = evidence_for(
            config, entry.digest, adapter=store
        )
        if last_confirmed is None:
            last_confirmed = own_date
        if last_seen is None:
            last_seen = own_date
        age = (today - last_confirmed).days
        if _is_pinned(entry.digest, pinned):
            tier = "PINNED"
        elif kind == "standing":
            tier = "STANDING"
        elif kind == "event":
            tier = "EVENT"
        elif kind == "state":
            tier = "STATE"
        else:
            tier = "UNKNOWN"
        # A STRONG record on an event fact contradicts its kind.
        has_strong = any(
            r.fact_digest == entry.digest and r.strength == "STRONG"
            for r in evidence
        )
        contradiction = kind == "event" and has_strong
        # A restored fact with no STRONG reconfirmation after its
        # restore date is listed under kind-review: (§5.3).
        restored_unconfirmed = False
        if entry.restored_from is not None:
            confirmed_after = False
            for record in evidence:
                if (
                    record.fact_digest != entry.digest
                    or record.strength != "STRONG"
                ):
                    continue
                cites = parse_citations(record.cites)
                if cites and _date_of(cites[0].timestamp) > own_date:
                    confirmed_after = True
                    break
            restored_unconfirmed = not confirmed_after
        states.append(
            FactState(
                domain=domain,
                digest=entry.digest,
                timestamp=entry.timestamp,
                body=entry.body,
                kind=kind,
                tier=tier,
                last_confirmed=last_confirmed,
                last_seen=last_seen,
                age=age,
                weak_sightings=weak,
                contradiction=contradiction,
                superseding_digest=superseded_by(
                    config, entry.digest, adapter=store
                ),
                restored_from=entry.restored_from,
                restored_unconfirmed=restored_unconfirmed,
                archived=entry.digest in archived,
            )
        )
    return [
        state
        for state in states
        if not (
            state.digest in restored_digests and state.restored_from is None
        )
    ]


def archived_with_later_strong(
    config: MemoryConfig,
    *,
    adapter: StorageAdapter | None = None,
) -> list[dict[str, object]]:
    """Archived facts with a STRONG reconfirmation after their archive
    date (design §6.2).

    A later STRONG capture without ``revives:`` is recorded as
    evidence on the archived fact and the fact stays archived — but
    the mention is visible in the next proposal's ``kind-review:``
    section, so the operator can restore it by hand if the mention
    convinces him. The archive date is the apply stamp of the
    proposal that archived the fact (APPLIED.md); a hand-written
    archive with no apply receipt has no date to compare against and
    is not listed. Returns ``{"domain", "digest", "timestamp",
    "body", "last_confirmed"}`` dicts.
    """
    store = adapter or default_adapter(config.root)
    found: list[dict[str, object]] = []
    for digest in sorted(archived_digests(config, adapter=store)):
        read = read_archive(config, digest, adapter=store)
        if read is None:
            continue
        fields, body, domain = read
        proposal = str(fields.get("proposal", "") or "")
        if not proposal:
            continue
        stamp_text = applied_stamp(config, proposal, adapter=store)
        if stamp_text is None:
            continue
        archive_date = _date_of(stamp_text)
        last_confirmed, _, _ = evidence_for(config, digest, adapter=store)
        if last_confirmed is not None and last_confirmed > archive_date:
            found.append(
                {
                    "domain": domain,
                    "digest": digest,
                    "timestamp": str(fields.get("timestamp", "")),
                    "body": body.strip(),
                    "last_confirmed": last_confirmed,
                }
            )
    return found


def _domain_line_count(
    config: MemoryConfig,
    domain: str,
    *,
    adapter: StorageAdapter | None = None,
) -> int:
    """Lines in a domain's live block, for the budget check.

    The distilled block's non-blank lines when distilled.md exists;
    the raw entry count when nothing is consolidated yet (the live
    block is the raw record until the first distill).
    """
    store = adapter or default_adapter(config.root)
    distilled = store.read(f"{domain}/distilled.md")
    if distilled is not None:
        _, body = fm.split(distilled)
        return sum(1 for line in body.splitlines() if line.strip())
    raw_text = store.read(f"{domain}/raw.md")
    if raw_text is None:
        return 0
    return len(parse_raw_entries(raw_text))


def _cites_for_last_confirmed(config, state: FactState, store) -> str:
    """The citing capture of the fact's last STRONG confirmation."""
    for record in read_evidence_log(config, adapter=store):
        if record.fact_digest != state.digest or record.strength != "STRONG":
            continue
        cites = parse_citations(record.cites)
        if cites and _date_of(cites[0].timestamp) == state.last_confirmed:
            return record.cites
    return "none on record"


def dream(
    config: MemoryConfig,
    output_path: str,
    *,
    now: datetime | None = None,
    adapter: StorageAdapter | None = None,
    kind_recommendations: dict[str, str] | None = None,
    spotted_evidence: list[dict[str, str]] | None = None,
    operator: str = "operator",
) -> DreamResult:
    """Write a tiered proposal to ``output_path`` (outside the store).

    ``output_path`` is a filesystem path (not a store-relative path):
    the proposal goes to a caller-supplied path outside the store
    root, and the store tree is byte-identical after the run.

    ``kind_recommendations`` maps fact digests to recommended kinds
    for the UNCLASSIFIED section (the dream synthesis's suggestions —
    never applied by ``distill()``). ``spotted_evidence`` is a list of
    ``{"fact_digest": ..., "strength": ..., "cites": ...}`` records
    the synthesis spotted; each is verified at apply time.
    """
    store = adapter or default_adapter(config.root)
    clock_dt, _today = _now_date(now)
    unknown_on_state_clock = (
        config.unknown_clock == "state"
        and kind_pass_complete(config, adapter=store)
    )
    states = compute_fact_states(config, now=clock_dt, adapter=store)

    cuts: list[CutRecord] = []
    unclassified: list[FactState] = []
    kind_review: list[FactState] = []
    held: list[FactState] = []
    over_budget: dict[str, tuple[int, int]] = {}
    for domain in config.domains:
        count = _domain_line_count(config, domain, adapter=store)
        if count > config.line_budget:
            over_budget[domain] = (count, config.line_budget)

    for state in states:
        if state.tier == "UNKNOWN":
            unclassified.append(state)
        if state.contradiction or state.restored_unconfirmed:
            kind_review.append(state)
        # Eligibility (§5.1). PINNED and STANDING never archive, at
        # any age — that line is absolute, so it is checked before
        # supersession (whose "any kind" is about kind, not tier; a
        # superseded pinned fact is unpinned first). A contradiction
        # suspends the event clock indefinitely; a restored original
        # is already out.
        eligible = False
        reason = "AGED_OUT"
        clock_label = ""
        clock_days = 0
        if state.tier in ("PINNED", "STANDING"):
            eligible = False
        elif state.superseding_digest is not None:
            # Supersession is an explicit operator act: it archives
            # regardless of age (§3.5, §5.1 "any kind").
            eligible = True
            reason = "SUPERSEDED"
            clock_label = "superseded"
            clock_days = 0
        elif state.contradiction:
            eligible = False
        elif state.tier == "EVENT":
            if state.age > config.decay_days_state:
                eligible = True
                clock_label = EVENT_CLOCK_LABEL
                clock_days = config.decay_days_state
        elif state.tier == "STATE":
            if state.age > config.decay_days_state:
                eligible = True
                clock_label = "state"
                clock_days = config.decay_days_state
        elif state.tier == "UNKNOWN":
            if unknown_on_state_clock and state.age > config.decay_days_state:
                eligible = True
                clock_label = "state"
                clock_days = config.decay_days_state
        if eligible:
            last_cites = "none on record"
            if state.last_confirmed != _date_of(state.timestamp):
                last_cites = _cites_for_last_confirmed(config, state, store)
            cuts.append(
                CutRecord(
                    domain=state.domain,
                    digest=state.digest,
                    timestamp=state.timestamp,
                    tier=state.tier,
                    kind=state.kind,
                    last_confirmed=state.last_confirmed,
                    last_confirmed_cites=last_cites,
                    weak_sightings=state.weak_sightings,
                    age=state.age,
                    clock=clock_label,
                    clock_days=clock_days,
                    reason=reason,
                    superseding_digest=state.superseding_digest,
                    archive=(
                        f"archive/{state.domain}/{state.timestamp}-"
                        f"{state.digest}.md"
                    ),
                )
            )
        elif state.domain in over_budget:
            held.append(state)

    # The proposal document.
    fields: dict[str, object] = {
        "artifact": PROPOSAL_ARTIFACT,
        "date": clock_dt.isoformat(),
        "line_budget": config.line_budget,
        "decay_days_state": config.decay_days_state,
        "event_clock": EVENT_CLOCK_HEADER,
        "operator": operator,
    }
    sections: list[str] = []
    budget_lines = ["## budget"]
    for domain in config.domains:
        count = _domain_line_count(config, domain, adapter=store)
        headroom = config.line_budget - count
        if count > config.line_budget:
            budget_lines.append(
                f"{domain}: {count} lines / budget {config.line_budget} "
                f"(OVER BUDGET by {count - config.line_budget})"
            )
        else:
            budget_lines.append(
                f"{domain}: {count} lines / budget {config.line_budget} "
                f"({headroom} headroom)"
            )
    sections.append("\n".join(budget_lines) + "\n")

    cut_text = ["## cuts"]
    if cuts:
        for cut in cuts:
            cut_text.append(cut.render())
    else:
        cut_text.append("(none)\n")
    sections.append("\n".join(cut_text))

    ev_lines = ["## evidence"]
    for record in spotted_evidence or []:
        ev_lines.append(
            f"- {record['fact_digest']} | {record['strength']} | "
            f"{record['cites']} | {operator}"
        )
    if not (spotted_evidence or []):
        ev_lines.append("(none)")
    sections.append("\n".join(ev_lines) + "\n")

    unc_lines = ["## unclassified"]
    unclassified.sort(key=lambda s: s.timestamp)
    for state in unclassified:
        rec = (kind_recommendations or {}).get(state.digest, "none")
        first_line = state.body.splitlines()[0] if state.body else ""
        unc_lines.append(
            f"- {state.domain}@{state.timestamp}#{state.digest[:12]} | "
            f"kind: unknown | age: {state.age} | recommended: {rec} | "
            f"{first_line}"
        )
    if not unclassified:
        unc_lines.append("(none)")
    sections.append("\n".join(unc_lines) + "\n")

    kr_lines = ["## kind-review"]
    for state in kind_review:
        if state.contradiction:
            why = "kind contradicts evidence — reclassify via set_kind()"
        else:
            why = (
                "restored fact not yet confirmed by a later STRONG "
                "reconfirmation"
            )
        kr_lines.append(
            f"- {state.domain}@{state.timestamp}#{state.digest[:12]} | "
            f"kind: {state.kind} | {why}"
        )
    # §6.2: an archived fact with a STRONG reconfirmation after its
    # archive date stays archived, but the mention is visible here so
    # the operator can restore it by hand if it convinces him.
    archived_strong = archived_with_later_strong(config, adapter=store)
    for row in archived_strong:
        kr_lines.append(
            f"- {row['domain']}@{row['timestamp']}#"
            f"{str(row['digest'])[:12]} | archived, STRONG "
            f"reconfirmation {row['last_confirmed']} — restore by hand "
            f"if the mention convinces (see §6.2)"
        )
    if not kind_review and not archived_strong:
        kr_lines.append("(none)")
    sections.append("\n".join(kr_lines) + "\n")

    held_lines = ["## held"]
    for state in held:
        held_lines.append(
            f"- {state.domain}@{state.timestamp}#{state.digest[:12]} | "
            f"tier: {state.tier} | kind: {state.kind} | age: {state.age}"
        )
    if not held:
        held_lines.append("(none)")
    sections.append("\n".join(held_lines) + "\n")

    body = "\n".join(sections)
    text_without_digest = fm.render(fields) + body
    digest = compute_proposal_digest(text_without_digest)
    # Insert the digest line just inside the frontmatter block; the
    # digest is computed over the document with that line removed, so
    # verification strips it and hashes the rest.
    lines = text_without_digest.splitlines(keepends=True)
    lines.insert(1, f"proposal_digest: {digest}\n")
    text = "".join(lines)

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(text)
    return DreamResult(
        path=output_path,
        digest=digest,
        cuts=cuts,
        unclassified=len(unclassified),
        kind_review=len(kind_review) + len(archived_strong),
        held=len(held),
        over_budget=over_budget,
    )


def compute_proposal_digest(text: str) -> str:
    """SHA-256 of a proposal document with its ``proposal_digest:``
    line removed. ``dream()`` writes the digest this computes;
    ``distill()`` recomputes it the same way to verify the proposal
    it is asked to apply is the proposal that was written."""
    kept = [
        line
        for line in text.splitlines()
        if not line.startswith("proposal_digest:")
    ]
    return hashlib.sha256("\n".join(kept).encode("utf-8")).hexdigest()


def parse_proposal(text: str) -> dict:
    """Parse a proposal document into its sections.

    Returns ``{"fields": ..., "cuts": [cut dicts], "evidence": [raw
    lines], "unclassified": [...], "kind_review": [...], "held":
    [...], "budget": [...]}``. A cut missing a required field
    (including its tier label) raises ValueError — an unlabeled cut
    is not a cut (§5.2, T-PROPOSAL-TIER-LABEL).
    """
    fields, body = fm.split(text)
    if fields.get("artifact") != PROPOSAL_ARTIFACT:
        raise ValueError(
            f"Not a dream proposal (artifact "
            f"{fields.get('artifact')!r})."
        )
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in body.splitlines():
        if line.startswith("## "):
            head = line[3:].strip()
            if head == "cut" and current == "cuts":
                # A cut block nests INSIDE the cuts section (§5.2):
                # it is content of "cuts", not a new section.
                sections[current].append(line)
                continue
            current = head
            sections.setdefault(current, [])
        elif current is not None:
            sections[current].append(line)
    cuts = [_parse_cut_block(block) for block in _split_cut_blocks(
        sections.get("cuts", []))]
    return {
        "fields": fields,
        "cuts": cuts,
        "evidence": [
            line for line in sections.get("evidence", [])
            if line.strip() and line.strip() != "(none)"
        ],
        "unclassified": sections.get("unclassified", []),
        "kind_review": sections.get("kind-review", []),
        "held": sections.get("held", []),
        "budget": sections.get("budget", []),
    }


def _split_cut_blocks(lines: list[str]) -> list[list[str]]:
    blocks: list[list[str]] = []
    current: list[str] | None = None
    for line in lines:
        if line.strip() == "## cut":
            if current is not None:
                blocks.append(current)
            current = []
        elif current is not None:
            current.append(line)
    if current is not None:
        blocks.append(current)
    return blocks


_CUT_REQUIRED = (
    "domain",
    "digest",
    "timestamp",
    "tier",
    "kind",
    "last_confirmed",
    "clock",
    "reason",
    "archive",
)


def _parse_cut_block(block: list[str]) -> dict:
    cut: dict[str, str] = {}
    for line in block:
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        cut[key.strip()] = value.strip()
    missing = [k for k in _CUT_REQUIRED if not cut.get(k)]
    if missing:
        raise ValueError(
            f"Proposal cut missing required fields: "
            f"{', '.join(missing)} — an unlabeled cut is not a cut."
        )
    if cut["tier"] not in TIERS:
        raise ValueError(f"Proposal cut has unknown tier {cut['tier']!r}.")
    return cut
