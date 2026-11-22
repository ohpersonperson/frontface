"""Adapter A — fairit -> pressit. Pure function, no I/O, no network.

Rules (frozen in INTEROP.md §2.1):
- Field text = the brief's 2-3 handoff seeds joined with a single space,
  in brief order, nothing added, nothing paraphrased.
- Each held tension becomes one EvidenceItem: tag FACT only if it
  states a dated, checkable fact (a month name, a calendar date, or a
  dated event in the text); otherwise tag CLAIM.
- Each H-obfuscation verdict becomes one EvidenceItem with tag
  OBFUSCATION only if the overlay is on. With the overlay off the item
  is withheld and the count is recorded in the returned log, because
  OBFUSCATION tags are rejected when the overlay is off.
- Mode: standard. Overlay: False by default; True only when the
  operator explicitly turns it on — human-controlled, never
  auto-engaged.
- A brief with zero seeds stops the chain: this adapter raises
  ValueError rather than inventing a field.
"""

from __future__ import annotations

import re

from pressit import EvidenceItem
from pressit.protocol import FieldInput

_MONTHS = (
    "january", "february", "march", "april", "may", "june", "july",
    "august", "september", "october", "november", "december",
)
_DATE_RE = re.compile(
    r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}\s+(?:"
    + "|".join(_MONTHS)
    + r")|(?:"
    + "|".join(_MONTHS)
    + r")\s+\d{1,2})\b",
    re.IGNORECASE,
)


def is_dated_fact(text: str) -> bool:
    """True when the text states a dated, checkable fact: it names a
    calendar date or a month. A bare month name counts (e.g. 'by
    October') because the date is checkable against the contract."""
    lowered = text.lower()
    if _DATE_RE.search(text):
        return True
    return any(month in lowered for month in _MONTHS)


def fairit_to_pressit(brief, *, overlay: bool = False):
    """Build the pressit FieldInput for a fairit AuditBrief.

    Returns (field_input, log) where log is a plain dict recording
    what the adapter did: evidence_count, withheld_obfuscation count,
    and the tags assigned. The log is chain record, not evidence.
    """
    if not brief.seeds:
        raise ValueError(
            "fairit brief has no handoff seeds; refusing to invent a field."
        )
    field_text = " ".join(seed.strip() for seed in brief.seeds)
    evidence = []
    for tension in brief.ground.tensions:
        text = tension.text.strip()
        tag = "FACT" if is_dated_fact(text) else "CLAIM"
        evidence.append(EvidenceItem(text, tag))
    withheld = 0
    for record in brief.records:
        if record.verdict == "H-obfuscation":
            if overlay:
                evidence.append(
                    EvidenceItem(record.candidate, "OBFUSCATION")
                )
            else:
                withheld += 1
    field_input = FieldInput(
        field=field_text, mode="standard", overlay=overlay, evidence=evidence
    )
    log = {
        "evidence_count": len(evidence),
        "withheld_obfuscation": withheld,
        "overlay": overlay,
    }
    return field_input, log
