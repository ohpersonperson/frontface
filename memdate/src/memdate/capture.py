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


class CaptureError(ValueError):
    """Base for capture failures."""


class InterpretationError(CaptureError):
    """The entry looks like synthesis, not capture. Move it to DISTILL."""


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
    """
    name = config.require_domain(domain)
    body = text.strip()
    if not body:
        raise CaptureError("Capture text must not be empty.")
    prov = Provenance.coerce(provenance)

    hits = scan_interpretation(body, config.interpretation_markers)
    if hits and not force:
        raise InterpretationError(
            f"Entry looks like interpretation, not capture — markers found: "
            f"{', '.join(hits)}. Rewrite as raw record, or pass force=True "
            f"to record the bypass explicitly."
        )

    ts = stamp(now)
    header = f"{ENTRY_HEADER_PREFIX}{ts}"
    if source.strip():
        header += f" — source: {source.strip()}"
    header += f" — provenance: {prov.value}"
    if hits:
        header += " — [interpretation-check bypassed: " + ", ".join(hits) + "]"
    entry = f"{header}\n\n{body}\n\n"

    store = adapter or default_adapter(config.root)
    path = f"{name}/raw.md"
    existed = store.exists(path)
    store.append(path, ("\n" if existed and not _ends_blank(store, path) else "") + entry)
    return CaptureResult(
        domain=name,
        path=path,
        timestamp=ts,
        bytes_written=len(entry.encode("utf-8")),
        bypassed_check=bool(hits),
        provenance=prov.value,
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
