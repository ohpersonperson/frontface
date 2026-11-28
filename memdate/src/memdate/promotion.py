"""PROMOTION: the citation lint (P1).

A standing-rule line in a distilled body must rest on a SAID capture.
The claim is carried as an explicit, machine-readable citation:

    cites: <domain>@<timestamp>#<digest-short>

``verify_promotion()`` parses every citation in a body and checks it
against ``<domain>/raw.md``:

- the cited entry must exist — a citation to a missing entry is refused;
- the short digest must match the entry's body digest — a mismatch is a
  forged citation and is refused;
- the entry's provenance must be SAID — a citation to a PASTED or
  OBSERVED entry is refused. An entry with no provenance stamp (written
  before v2) reads as OBSERVED, so it can never carry a rule.

The digest covers the entry BODY only (the words, stripped). The
timestamp identifies which entry; the digest proves the words in the
record are the words cited. Provenance itself stays caller-attested
metadata: the lint verifies that a rule rests on the SAID capture it
cites, not that the caller's words are true.

A body with no citations passes vacuously: it makes no promotion claim,
so there is nothing to verify. ``distill()`` runs this lint before
writing, so a bad citation refuses the distill run.

Boundary, stated plainly: the lint verifies citations that are present.
It cannot detect a standing-rule line that carries no citation at all —
``distill()`` takes an opaque body string and cannot inspect body
semantics (design §1/P1, finding 1). The citation format is the
enforcement surface; an uncited rule is a caller discipline problem,
not a library-detectable one.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from .adapters import StorageAdapter, default_adapter
from .capture import Provenance
from .config import ConfigError, MemoryConfig

# A short digest is a prefix of the full SHA-256 hex digest: at least 7
# hex chars (git-short-hash territory), at most the full 64.
MIN_SHORT_DIGEST_LEN = 7
SHORT_DIGEST_LEN = 12  # what callers should write; longer prefixes also verify

# Entry headers look like: ## 2026-09-24T18:00:00+00:00 — source: ... — provenance: SAID
# Only a line starting with "## " followed by a timestamp-shaped token
# opens a new entry, so a body line that happens to start with "## "
# does not split the record.
ENTRY_HEADER_RE = re.compile(
    r"^## (\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\S*)\s*(.*)$"
)
PROVENANCE_RE = re.compile(r"provenance:\s*(SAID|PASTED|OBSERVED)", re.IGNORECASE)
# The citation rides on the rule line: "cites: <domain>@<timestamp>#<digest-short>".
# Timestamp stops at "#" (it contains ":" and "+" but never "#"); the
# digest is hex and stops at the first non-hex character.
CITES_RE = re.compile(
    r"cites:\s*([^@\s]+)@([^#\s]+)#([0-9a-fA-F]{7,64})",
    re.IGNORECASE,
)


class PromotionError(ValueError):
    """A citation in a distilled body does not verify. The run is refused."""


@dataclass
class Citation:
    """One parsed ``cites:`` claim. ``provenance`` is filled by verification."""

    raw: str
    domain: str
    timestamp: str
    digest_short: str
    provenance: Provenance | None = None


@dataclass
class RawEntry:
    """One entry parsed out of a domain's raw.md."""

    timestamp: str
    provenance: Provenance
    body: str
    # Tiered decay (design v1.2 §2.2): the kind stamped at capture
    # time, the named sub-fact for composite bullets, and the evidence
    # linkage fields. Unstamped (pre-v2) entries read kind "unknown".
    kind: str = "unknown"
    sub_fact: str | None = None
    confirms: str | None = None
    revives: str | None = None
    restored_from: str | None = None
    # Full SHA-256 hex of the entry body (entry_digest(body)).
    digest: str = ""


def entry_digest(body: str) -> str:
    """Full SHA-256 hex of an entry body (the words, stripped)."""
    return hashlib.sha256(body.strip().encode("utf-8")).hexdigest()


def parse_citations(body: str) -> list[Citation]:
    """Return every ``cites:`` claim in a body, in order of appearance."""
    found: list[Citation] = []
    for match in CITES_RE.finditer(body):
        found.append(
            Citation(
                raw=match.group(0),
                domain=match.group(1),
                timestamp=match.group(2),
                digest_short=match.group(3),
            )
        )
    return found


def parse_raw_entries(raw_text: str) -> list[RawEntry]:
    """Split a raw.md into entries.

    Entries open on ``## <timestamp>`` header lines; everything up to
    the next header belongs to the entry. The body is the entry text
    minus the header, stripped — the same canonical form ``capture()``
    writes, so a digest over it reproduces the caller's digest.
    """
    entries: list[RawEntry] = []
    current_header: str | None = None
    current_rest: str = ""
    current_chunk: list[str] = []

    def flush() -> None:
        nonlocal current_header, current_rest, current_chunk
        if current_header is None:
            return
        stamp, rest = current_header, current_rest
        prov_match = PROVENANCE_RE.search(rest)
        prov = (
            Provenance(prov_match.group(1).upper())
            if prov_match
            else Provenance.OBSERVED  # pre-v2 entries carry no stamp
        )
        fields = _parse_header_fields(rest)
        body = "\n".join(current_chunk).strip()
        entries.append(
            RawEntry(
                timestamp=stamp,
                provenance=prov,
                body=body,
                kind=fields.get("kind", "unknown"),
                sub_fact=fields.get("sub_fact"),
                confirms=fields.get("confirms"),
                revives=fields.get("revives"),
                restored_from=fields.get("restored_from"),
                digest=entry_digest(body),
            )
        )
        current_header, current_rest, current_chunk = None, "", []

    for line in raw_text.splitlines():
        header = ENTRY_HEADER_RE.match(line)
        if header:
            flush()
            current_header, current_rest = header.group(1), header.group(2)
        elif current_header is not None:
            current_chunk.append(line)
        # Lines before the first header are ignored (no entry owns them).
    flush()
    return entries


# Header fields ride after the timestamp, separated by " — ".
# A kind stamp may carry a parenthetical ("kind: unknown (import,
# unclassified)"); the first word is the kind.
_FIELD_PREFIXES = (
    "kind:",
    "sub-fact:",
    "confirms:",
    "revives:",
    "restored-from:",
)


def _parse_header_fields(rest: str) -> dict[str, str]:
    """Parse the `` — ``-separated fields of an entry header.

    Unknown fields are ignored (forward-compatible: the P6 import
    stamp ``imported, original: <date>`` rides here too).
    """
    found: dict[str, str] = {}
    for part in rest.split(" — "):
        part = part.strip()
        for prefix in _FIELD_PREFIXES:
            if part.startswith(prefix):
                value = part[len(prefix):].strip()
                key = prefix[:-1].replace("-", "_")
                if key == "kind":
                    # First word only: "unknown (import, unclassified)".
                    value = value.split()[0] if value.split() else value
                elif key == "confirms":
                    # "abc123 (strong, judged by op)" -> the digest short.
                    value = value.split()[0] if value.split() else value
                found[key] = value
                break
    return found


def verify_promotion(
    config: MemoryConfig,
    body: str,
    *,
    adapter: StorageAdapter | None = None,
    context: str = "promotion",
    target_digest: str | None = None,
) -> list[Citation]:
    """Lint every citation in ``body`` against the cited raw.md.

    Two contexts, one verifier (design v1.2 §3.4) — distinct duties:

    - ``context="promotion"`` (default, unchanged behavior): the
      citation must name a capture that exists in ``raw.md`` with a
      matching digest, and the cited capture's provenance must be
      SAID. A forged citation (digest mismatch), a missing citation,
      or a citation to a PASTED/OBSERVED entry refuses the distill
      run. A body with no citations returns ``[]``.
    - ``context="evidence"``: ``body`` must carry exactly one
      citation, and ``target_digest`` is required — the verifier
      cannot check a target it is not given, and a call with it
      omitted is refused. It checks that the citation names a capture
      that exists in ``raw.md`` with a matching digest, AND that the
      target fact digest exists in the store (raw entries across all
      domains). It does NOT check provenance: a restatement recorded
      in an OBSERVED log is still a restatement, and an evidence
      record may cite a capture of any provenance. A citation to a
      nonexistent capture, a digest mismatch, or a nonexistent target
      fact refuses the recording. The SAID-only rule belongs to
      promotion, not to evidence, and the two contexts are not
      confused.
    """
    store = adapter or default_adapter(config.root)
    if context not in ("promotion", "evidence"):
        raise PromotionError(
            f"Unknown verify context {context!r}: use 'promotion' or "
            f"'evidence'."
        )
    citations = parse_citations(body)
    if context == "evidence":
        if target_digest is None:
            raise PromotionError(
                "verify_promotion(context='evidence') requires "
                "target_digest — the verifier cannot check a target "
                "it is not given."
            )
        if len(citations) != 1:
            raise PromotionError(
                f"Evidence verification takes exactly one citation, "
                f"found {len(citations)}."
            )
        cit = citations[0]
        _verify_citing_capture(config, cit, store)
        if fact_exists(config, target_digest, adapter=store) is None:
            raise PromotionError(
                f"Evidence target {target_digest!r} does not exist in "
                f"the store — the fact the evidence is about is not "
                f"there."
            )
        return [
            Citation(
                raw=cit.raw,
                domain=cit.domain,
                timestamp=cit.timestamp,
                digest_short=cit.digest_short,
                provenance=_citing_provenance(config, cit, store),
            )
        ]
    verified: list[Citation] = []
    for cit in citations:
        _verify_citing_capture(config, cit, store)
        said = _citing_provenance(config, cit, store)
        if said is not Provenance.SAID:
            raise PromotionError(
                f"Citation {cit.raw!r}: the cited capture is "
                f"{said.value}, not SAID — a rule may only rest on a "
                f"SAID capture."
            )
        verified.append(
            Citation(
                raw=cit.raw,
                domain=cit.domain,
                timestamp=cit.timestamp,
                digest_short=cit.digest_short,
                provenance=Provenance.SAID,
            )
        )
    return verified


def _verify_citing_capture(
    config: MemoryConfig,
    cit: Citation,
    store: StorageAdapter,
) -> None:
    """Check the citing capture exists with a matching digest.

    Raises ``PromotionError`` on unknown domain, missing raw.md,
    missing capture at the timestamp, or digest mismatch. Does NOT
    check provenance (that is the caller's context to decide).
    """
    try:
        domain = config.require_domain(cit.domain)
    except ConfigError as exc:
        raise PromotionError(
            f"Citation {cit.raw!r} cites unknown domain {cit.domain!r}."
        ) from exc
    raw_text = store.read(f"{domain}/raw.md")
    if raw_text is None:
        raise PromotionError(
            f"Citation {cit.raw!r}: no raw.md for domain {domain!r} — "
            f"the cited capture is missing."
        )
    matches = [e for e in parse_raw_entries(raw_text)
               if e.timestamp == cit.timestamp]
    if not matches:
        raise PromotionError(
            f"Citation {cit.raw!r}: no capture at {cit.timestamp} in "
            f"domain {domain!r} — the cited capture is missing."
        )
    short = cit.digest_short.lower()
    if not any(e.digest.startswith(short) for e in matches):
        raise PromotionError(
            f"Citation {cit.raw!r}: digest mismatch — the cited words "
            f"do not match the capture at {cit.timestamp} (forged "
            f"citation)."
        )


def _citing_provenance(
    config: MemoryConfig,
    cit: Citation,
    store: StorageAdapter,
) -> Provenance:
    """Provenance of the capture a verified citation names."""
    domain = config.require_domain(cit.domain)
    raw_text = store.read(f"{domain}/raw.md") or ""
    short = cit.digest_short.lower()
    for entry in parse_raw_entries(raw_text):
        if entry.timestamp == cit.timestamp and entry.digest.startswith(short):
            return entry.provenance
    return Provenance.OBSERVED  # unreachable after _verify_citing_capture


def fact_exists(
    config: MemoryConfig,
    digest: str,
    *,
    adapter: StorageAdapter | None = None,
) -> str | None:
    """Return the full digest of a fact in the store, or None.

    Searches raw entries across all configured domains for an entry
    whose digest matches ``digest`` — a full 64-hex digest or a short
    prefix of at least 7 hex chars (the citation convention). The
    store is raw.md: raw is append-only and never edited, so a fact
    that was ever captured is still there, archived or not.
    """
    store = adapter or default_adapter(config.root)
    want = digest.strip().lower()
    if len(want) < MIN_SHORT_DIGEST_LEN or not all(
        c in "0123456789abcdef" for c in want
    ):
        return None
    for domain in config.domains:
        raw_text = store.read(f"{domain}/raw.md")
        if raw_text is None:
            continue
        for entry in parse_raw_entries(raw_text):
            if entry.digest.startswith(want):
                return entry.digest
    return None
