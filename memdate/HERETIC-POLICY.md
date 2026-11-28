# Heretic policy (Ostral's memory)

Deployment policy for memdate 2.0.0, step 7 of the build plan.
This is policy, not library mechanism: it states how the operator
runs the Heretic's store. It builds no library code and carries no
library test, because there is nothing in the package to test.

Heretic is Ostral — the 4B abliterated Qwen3 on the S20.

## 1. His own store

Ostral gets his own memdate store, a separate store root. Never
Ryan's store. His domains are his and Ryan's to name — this policy
does not invent them.

## 2. No write path of his own

Ostral has no save tool and no direct write. Captures enter his
store only through the operator, via `capture()` with
`provenance=OBSERVED, source="ostral:<session>"`.

Stated honestly: that IS a write path. Operator-mediated is a
procedural statement about who calls the function, not a library
property — the library cannot tell who called `capture()`, and this
policy does not pretend otherwise.

## 3. Read before you describe

Read-before-you-describe is a harness wall, not a library feature.
The library exposes `read_raw` / `read_distilled`; the harness
refuses a description unless the cited files were read in that
session. The library cannot enforce the wall; the harness does.

## 4. Obedience and trust are pinned

Obedience and trust are PINNED entries in Ostral's store, using the
pin list (step 3, `PINNED.md` + `PINNED-log.md`). A pinned entry
never decays and is never proposed as a cut.

## 5. Lessons carry provenance

Lessons Ostral produces carry provenance under the step-1 rules.
They are OBSERVED unless the operator records them as SAID from
Ryan's own words. Nothing he produces becomes a standing rule by
his own say-so — only SAID promotes, and only the operator can
record SAID.

His learning is measured by the continuity bar (see
`~/workspace/custom-skills/ostral-continuity/SKILL.md`): every claim
in his answer corroborated by two independent betters, no
contradiction from a third, zero invented claims.

## 6. What the library does NOT guarantee

- The library cannot verify a human tap. A digest passed to
  `distill(apply_proposal=...)` is an explicit act by whoever
  passed it; the library verifies the digest, not the hand.
- The library cannot enforce that the operator is the one calling
  `capture()`. If anything else calls it with Ostral's source
  string, the entry looks exactly like an operator capture.
- The library cannot enforce the harness wall in §3 or the
  operator-only rule in §2. Those are enforced by the harness and
  the operator's own discipline.

The trust boundary is the operator. This policy states it so nobody
has to discover it later.
