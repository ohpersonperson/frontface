"""Adapter C — pressit -> metacog. Pure function, no I/O, no network.

Rules (frozen in INTEROP.md §2.3, worked in plan part 2 §2.3):
- One Key per call: a 3-Key artifact produces 3 metacog runs, same
  `run_id`, sequential step numbers. A stand-down on one Key does not
  stop the other Keys — the chain runner treats it as a result.
- `conclusion` = the Key statement, verbatim.
- `reasoning` = `Classification: <classification>. Vulnerability:
  <vulnerability>.` — nothing else, no embellishment.
- `evidence` = the Key's evidence list, each item as `<tag> #<n>`
  (e.g. `FACT #1`). A Key's evidence may be one comma-separated
  string or a list; both spellings are accepted.
- `stated_confidence` = HIGH -> 85, MODERATE -> 60, LOW -> 35 (fixed
  mapping, frozen here — arbitrary and visible, not hidden in code).
- The falsifier is NOT passed as evidence. It is the credible
  counter-take, so it trips the protocol trigger
  `contradiction-present` — and the falsifier text itself is recorded
  in the chain log, verbatim. (Correction to INTEROP.md §2.3 as
  written: the plan names the trigger `falsifier-present`, but that
  name is not in metacog's protocol trigger list — passing it would
  manufacture an "unknown trigger" finding on every run. The honest
  mapping is the trigger the falsifier actually trips.)
- Keys with classification UNRESOLVED or confidence LOW are still
  valid adapter inputs — filtering is a metacog result, not an
  adapter decision. A Key missing statement / classification /
  confidence / vulnerability / falsifier cannot exist (the pressit
  validator rejects it at pressit time), so adapter input validation
  is a backstop, not the guard.
"""

from __future__ import annotations

from metacog import ReasoningInput

CONFIDENCE_MAP = {"HIGH": 85, "MODERATE": 60, "LOW": 35}


def _evidence_items(evidence) -> list[str]:
    """Normalize a Key's evidence to a list of `<tag> #<n>` items."""
    if evidence is None:
        return []
    if isinstance(evidence, str):
        return [item.strip() for item in evidence.split(",") if item.strip()]
    return [str(item).strip() for item in evidence if str(item).strip()]


def pressit_key_to_metacog(key: dict):
    """Build the metacog ReasoningInput for one pressit Key dict.

    Returns (reasoning_input, log) where log records the confidence
    mapping applied and the falsifier, verbatim. The log is chain
    record, not evidence.
    """
    for field in ("statement", "classification", "confidence",
                  "vulnerability", "falsifier"):
        if not key.get(field):
            raise ValueError(
                f"pressit Key is missing {field!r}; refusing to audit "
                "an invalid Key."
            )
    confidence = key["confidence"]
    if confidence not in CONFIDENCE_MAP:
        raise ValueError(
            f"pressit Key confidence {confidence!r} has no frozen "
            f"mapping; known: {sorted(CONFIDENCE_MAP)}."
        )
    vulnerability = key["vulnerability"].rstrip()
    if not vulnerability.endswith("."):
        vulnerability += "."
    reasoning_input = ReasoningInput(
        conclusion=key["statement"],
        reasoning=(
            f"Classification: {key['classification']}. "
            f"Vulnerability: {vulnerability}"
        ),
        evidence=_evidence_items(key.get("evidence")),
        stated_confidence=CONFIDENCE_MAP[confidence],
        triggers=["contradiction-present"],
    )
    log = {
        "key_statement": key["statement"],
        "classification": key["classification"],
        "confidence": confidence,
        "stated_confidence": CONFIDENCE_MAP[confidence],
        "evidence_count": len(reasoning_input.evidence),
        "falsifier": key["falsifier"],
        "trigger": "contradiction-present",
    }
    return reasoning_input, log
