"""DISTILL: consolidate raw into derived distilled.md. Never touches raw.

The caller (human or model) supplies the consolidated body; the library
writes it with provenance frontmatter and enforces the isolation rule by
checksumming raw.md before and after the write. If raw changed in
between, the run fails — DISTILL never alters raw, and it refuses to
certify a run where something else did.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

from . import frontmatter as fm
from .adapters import StorageAdapter, default_adapter
from .config import MemoryConfig
from .promotion import verify_promotion

ARTIFACT = "memdate-distilled"
PROTOCOL_VERSION = "memdate/1.2.1"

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
    today: str | None = None,
    adapter: StorageAdapter | None = None,
    prior_token: str | None = None,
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
    - Returns a ``DistillResult`` carrying the fresh ``raw_token`` for the
      next run.
    - Every ``cites:`` claim in the body is linted by
      ``verify_promotion()`` before anything is written: a forged
      citation, a citation to a missing capture, or a citation to a
      non-SAID capture refuses the run (``PromotionError``). A body
      with no citations passes vacuously.
    - The frontmatter ``date`` is a UTC ISO-8601 timestamp with offset
      (PARAM-MEMDATE-015) unless ``today`` is explicitly passed, in which
      case the caller's string is written verbatim.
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

    fields: dict[str, object] = {
        "artifact": ARTIFACT,
        "domain": name,
        # PARAM-MEMDATE-015: generated stamps are UTC ISO-8601 with offset,
        # never naive. An explicit `today` override is written verbatim
        # (caller-owned determinism).
        "date": today or datetime.now(timezone.utc).isoformat(),
        "protocol": PROTOCOL_VERSION,
        "lifecycle": cycle,
        "entities": [e.strip() for e in (entities or []) if e.strip()],
        "informs": [config.require_domain(d) for d in (informs or [])],
        "open_questions": [q.strip() for q in (open_questions or []) if q.strip()],
    }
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
