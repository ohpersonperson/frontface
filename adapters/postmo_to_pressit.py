"""Adapter B — postmo -> pressit. Pure function, no I/O, no network.

Rules (frozen in INTEROP.md §2.2, worked in plan part 2 §2.2):
- Field text = the held tensions restated as parallel sentences, one
  per D1/D2/D4 flag, in the draft's own words — never the auditor's
  verdict words. A D2 verdict word (e.g. "liar") must not become the
  field's claim: the hit sentence becomes CLAIM evidence, not a field
  sentence. A D4 supplied-motive sentence is split on "because" and
  "but" into parallel sentences; the because-clause is restated as a
  teller claim ("He panicked, says the teller.") — the why stays
  attributed to the teller, never narrated as settled fact.
- D2 verdict-word hits -> EvidenceItem(sentence, "CLAIM") — the
  teller's word, not established.
- D4 supplied-motive flags -> EvidenceItem(sentence, "UNKNOWN") — the
  why is presently undetermined. A motive explicitly marked as a guess
  is allowed and stays marked: it is logged, not evidence.
- D1 subordinators are a *form* finding: noted in the chain log, not
  evidence.
- D5 softening is excluded unless a restatement was supplied; when it
  was, softening flags are noted in the log only.
- Operator-typed corrections: "detail" -> OBSERVATION evidence,
  "core-claim" -> CLAIM evidence.
- Mode: standard. Overlay: False by default; True only when the
  operator explicitly turns it on — human-controlled, never
  auto-engaged.
- A draft with zero flags stops the chain: this adapter raises
  ValueError rather than interrogating nothing.
"""

from __future__ import annotations

import re

from postmo.scans import SUBORDINATORS, sentences
from pressit import EvidenceItem
from pressit.protocol import FieldInput

_SPLIT_WORDS = tuple(SUBORDINATORS) + ("because",)
_SPLIT_RE = re.compile(
    r"\b(" + "|".join(re.escape(w) for w in _SPLIT_WORDS) + r")\b",
    re.IGNORECASE,
)

# Clauses split on these words are restated as teller claims, not facts.
_MOTIVE_SPLITTERS = ("because",)


def _clean_clause(text: str) -> str:
    """Strip a clause to a bare sentence stem: no trailing comma or
    period, no leading/trailing space, first letter capitalized.
    The caller adds exactly one terminal period."""
    cleaned = text.strip().strip(",;:.")
    if not cleaned:
        return ""
    return cleaned[0].upper() + cleaned[1:]


def _split_parallel(sentence: str) -> list[tuple[str, str | None]]:
    """Split one sentence on subordinators and "because" into parallel
    clauses. Returns (clause, splitter) pairs, where splitter is the
    word that preceded the clause ("because" for a motive clause,
    the subordinator, or None for the first clause)."""
    parts = _SPLIT_RE.split(sentence)
    # re.split with a group: [clause, splitter, clause, splitter, ...]
    out: list[tuple[str, str | None]] = []
    pending: str | None = None
    for i, part in enumerate(parts):
        if i % 2 == 0:
            out.append((part, pending))
            pending = None
        else:
            pending = part.lower()
    return out


def postmo_to_pressit(report, draft_text: str, *, typed=(), overlay: bool = False):
    """Build the pressit FieldInput for a postmo ScanReport.

    Returns (field_input, log) where log is a plain dict recording
    what the adapter did: field sentences, evidence counts per tag,
    form findings, and what was withheld. The log is chain record,
    not evidence.
    """
    typed = list(typed)
    field_sentences: list[str] = []
    evidence: list[EvidenceItem] = []
    log: dict = {
        "subordinators": list(report.subordinators),
        "verdict_words": [h.word for h in report.verdict_words],
        "motive_flags": len(report.motive_flags),
        "motive_guesses": 0,
        "typed_detail": 0,
        "typed_core_claim": 0,
        "d5_checked": bool(report.softening_checked),
        "d5_flags": len(report.softening_flags),
        "withheld_verdict_sentences": 0,
        "untyped_correction_candidates": len(report.correction_candidates),
    }

    # D4-flagged sentences are the tensions: split them into parallel
    # sentences. The because-clause becomes a teller claim.
    d4_sentences = {f.sentence for f in report.motive_flags}
    for sentence in sentences(draft_text):
        if sentence not in d4_sentences:
            continue
        for clause, splitter in _split_parallel(sentence):
            cleaned = _clean_clause(clause)
            if not cleaned:
                continue
            if splitter in _MOTIVE_SPLITTERS:
                field_sentences.append(f"{cleaned}, says the teller.")
            else:
                field_sentences.append(f"{cleaned}.")

    # D1-only sentences (subordinators, no motive flag): split into
    # parallel sentences too — the form finding is the log, the
    # parallel restatement is the field.
    for sentence in sentences(draft_text):
        if sentence in d4_sentences:
            continue
        if not _SPLIT_RE.search(sentence):
            continue
        for clause, _splitter in _split_parallel(sentence):
            cleaned = _clean_clause(clause)
            if cleaned:
                field_sentences.append(f"{cleaned}.")

    # D2 verdict-word hits: the teller's word as CLAIM evidence, never
    # as a field sentence — the verdict word must not become the claim.
    for hit in report.verdict_words:
        evidence.append(EvidenceItem(hit.sentence, "CLAIM"))
        log["withheld_verdict_sentences"] += 1

    # D4 motive flags: the why is UNKNOWN. Guesses stay marked, logged.
    for flag in report.motive_flags:
        if flag.severity == "guess":
            log["motive_guesses"] += 1
        else:
            evidence.append(EvidenceItem(flag.sentence, "UNKNOWN"))

    # Operator-typed corrections, by kind.
    for correction in typed:
        if correction.kind == "detail":
            evidence.append(EvidenceItem(correction.text, "OBSERVATION"))
            log["typed_detail"] += 1
        else:  # core-claim
            evidence.append(EvidenceItem(correction.text, "CLAIM"))
            log["typed_core_claim"] += 1

    if not field_sentences and not evidence:
        raise ValueError(
            "postmo scan has no flags (no D1/D2/D4 findings, no typed "
            "corrections); refusing to interrogate nothing."
        )
    if not field_sentences:
        raise ValueError(
            "postmo scan produced no held tensions (flags exist, but none "
            "yields a parallel field sentence); refusing to invent a field."
        )

    field_text = " ".join(field_sentences)
    field_input = FieldInput(
        field=field_text, mode="standard", overlay=overlay, evidence=evidence
    )
    log.update({
        "field_sentences": len(field_sentences),
        "evidence_count": len(evidence),
        "overlay": overlay,
    })
    return field_input, log
