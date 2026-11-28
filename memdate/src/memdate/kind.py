"""Fact kind: the closed enum and the composite-bullet rule (tiered decay).

Kind is a claim about a fact's nature at birth — what it would mean for
the fact to go stale. The enum is CLOSED and enforced by ``capture()``:

- ``event`` — one-shot record. A thing that happened and finished.
- ``state`` — live state. True now, may stop being true later.
- ``standing`` — never decayable. A standing rule, order, principle,
  or permanent history.
- ``unknown`` — kind not yet assigned. The default.

Any other string raises ``KindError`` — including near-misses
(``"evnt"``, ``"Event"``, ``"EVENT"``, ``""``), which are refused,
never coerced, never case-folded, never defaulted silently. The four
strings are exact.

The composite rule is a syntactic scan, not a semantic judgment
(design §2.2): a body carrying >= 2 distinct ISO dates or >= 2
sub-bullet lines must name the sub-fact being kinded, or
``capture()`` raises ``CompositeKindError``. The scan counts ISO dates
in non-heading lines — a date on the first line does not count when
that line is an ATX heading, because the first line is the entry's
title and its date is the entry's own date, not a second fact — and
sub-bullet lines; it never judges meaning.
"""

from __future__ import annotations

import re
from enum import Enum

ISO_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
SUB_BULLET_RE = re.compile(r"(?m)^- ")
HEADING_RE = re.compile(r"^#{1,6}[ \t]")


class KindError(ValueError):
    """A kind value is not one of the four exact strings, or kind is
    required (after the cutover) and was not given."""


class CompositeKindError(ValueError):
    """A body carries >= 2 dates or sub-bullets and no ``sub_fact``
    names which sub-fact the kind attaches to.

    Deliberately NOT a subclass of ``KindError``: the ordering test
    (T-COMPOSITE-KIND) asserts that an invalid kind string raises
    ``KindError`` and never reaches the composite scan, and that
    assertion would be vacuous if ``CompositeKindError`` were a
    ``KindError``.
    """


class Kind(str, Enum):
    """The four exact kind strings. ``Kind("Event")`` raises ValueError
    (use :func:`validate_kind` for the ``KindError`` contract)."""

    EVENT = "event"
    STATE = "state"
    STANDING = "standing"
    UNKNOWN = "unknown"


_EXACT = frozenset(m.value for m in Kind)


def validate_kind(value: "Kind | str | None") -> str:
    """Return the exact kind string, or raise ``KindError``.

    Accepts a ``Kind`` member or one of the four exact strings.
    ``None`` is the caller's "not passed" and is returned as ``None``
    here — the cutover rule in ``capture()`` decides what ``None``
    means; this function only validates values that were given.
    """
    if value is None:
        return None  # type: ignore[return-value]
    if isinstance(value, Kind):
        return value.value
    if isinstance(value, str) and value in _EXACT:
        return value
    raise KindError(
        f"Unknown kind {value!r}. Use one of the four exact strings: "
        f"{', '.join(m.value for m in Kind)}. No coercion, no "
        f"case-folding, no silent default."
    )


def scan_composite(body: str) -> tuple[int, int]:
    """Count (distinct ISO dates, sub-bullet lines) in a capture body.

    A sub-bullet line starts with ``"- "``. An ISO date on the first
    line does not count when that line is an ATX heading (``#`` to
    ``######`` followed by a space or tab): the first line is the
    entry's title, and its date is the entry's own date, not a second
    fact the kind could attach to. Dates on any other line count,
    including dates in sub-headings. The exclusion is per-line, not
    per-date: the whole first line is dropped when it is an ATX
    heading, however many dates it carries. The scan is syntactic: it
    counts by line shape, it never judges meaning.
    """
    lines = body.splitlines()
    if lines and HEADING_RE.match(lines[0]):
        lines = lines[1:]
    dates: set[str] = set()
    for line in lines:
        dates.update(ISO_DATE_RE.findall(line))
    bullets = len(SUB_BULLET_RE.findall(body))
    return len(dates), bullets
