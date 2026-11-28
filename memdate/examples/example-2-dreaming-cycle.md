# Worked example: a dreaming cycle, end to end

A complete CAPTURE → DREAM → DISTILL-with-proposal → INDEX cycle,
including a cut, a held fact, an unclassified fact, a pin, and a
refused re-apply. Everything below runs against a scratch directory
— nothing here touches your real files.

*The field is constructed for teaching — it shows the mechanism's shape,
not real findings.*

Two things to know before you run it:

- The store's `line_budget` is set to **5** here so the budget
  mechanism is visible on one page. The shipped default is **250**.
  The mechanism is identical; only the number changes.
- The captures and the dream pass fixed dates (`now=...`), so the
  digests below reproduce exactly. The distilled and index
  frontmatter dates come from the clock (step 6), so yours will show
  today instead of 2026-11-28 — the structure is the same.

## 1. Configure and lay out the store

```python
from datetime import datetime, timezone
from memdate import MemoryConfig, default_adapter, ensure_layout

T0 = datetime(2026, 10, 20, 10, 0, 0, tzinfo=timezone.utc)   # old captures
T1 = datetime(2026, 11, 23, 10, 0, 0, tzinfo=timezone.utc)   # recent capture
TD = datetime(2026, 11, 28, 10, 0, 0, tzinfo=timezone.utc)   # dream day

cfg = MemoryConfig(root="/tmp/demo-dreaming",
                   domains=("work", "personal"), line_budget=5)
store = default_adapter("/tmp/demo-dreaming")
ensure_layout(cfg, adapter=store)
```

Layout after init:

```
/tmp/demo-dreaming/
├── DROP/NEW/  DROP/PROCESSED/  DROP/PENDING/  DROP/QUARANTINE/
├── personal/
└── work/
```

## 2. CAPTURE — raw records with provenance and kind

Four facts, each stamped with where it came from and what kind of
fact it is:

```python
from memdate import capture

r_old = capture(cfg, "work",
                "Acme Corp signed the renewal on October 16, same terms.",
                source="email", provenance="SAID", kind="event",
                now=T0, adapter=store)
r_pin = capture(cfg, "work",
                "Acme Corp is our largest client.",
                source="email", provenance="SAID", kind="standing",
                now=T0, adapter=store)
r_state = capture(cfg, "work",
                  "Q1 budget frozen until the audit closes.",
                  source="standup", provenance="OBSERVED", kind="state",
                  now=T1, adapter=store)
r_unk = capture(cfg, "personal",
                "Priya mentioned she might switch teams in March.",
                source="call", provenance="OBSERVED",
                now=T0, adapter=store)
```

`provenance` defaults to OBSERVED, never SAID — the two SAID entries
above are Ryan's own words, passed explicitly. `kind` is one of four
exact strings (`event` / `state` / `standing` / `unknown`); the
personal fact carries no kind, so it records `kind: unknown`.

`work/raw.md` now holds three timestamped entries, verbatim:

```
## 2026-10-20T10:00:00+00:00 — source: email — provenance: SAID — kind: event

Acme Corp signed the renewal on October 16, same terms.

## 2026-10-20T10:00:00+00:00 — source: email — provenance: SAID — kind: standing

Acme Corp is our largest client.

## 2026-11-23T10:00:00+00:00 — source: standup — provenance: OBSERVED — kind: state

Q1 budget frozen until the audit closes.
```

Each capture returns its digest — the handle every later operation
uses:

```
old event : 2ef18748b69c3955083c4ba091e3a0051b04190703ffecfa0c80c5fcdbbcebc8
pinned    : 1e137fecedfcdf358ad34f419a17baa26ec33e7f68318f642e78a03b3b034ba7
state     : 04d0ef6bc76e44cca8b73ab6dd774ec86a4cba81ab136f52dea1b2186f21e1ca
unknown   : 73a9313e115bb6335e80d7f8cbb48ce2370d4442cf537052cd32ac164b6f988e
```

## 3. PIN — the fact that must never decay

```python
from memdate import pin

pin(cfg, "work", r_pin.digest, "largest client — must never decay",
    operator="operator", now=T1, adapter=store)
```

A pin needs a reason — a pin with no reason is unauditable and is
refused. The pin lands in the append-only log, and `PINNED.md` is the
derived current list:

`PINNED-log.md`:

```
2026-11-23T10:00:00+00:00 | pin | work@2026-10-20T10:00:00+00:00#1e137fecedfc | operator | largest client — must never decay
```

`PINNED.md`:

```
---
artifact: memdate-pinned
date: 2026-11-23T10:00:00+00:00
protocol: memdate/2.0.0
pinned_by: operator
---
- work@2026-10-20T10:00:00+00:00#1e137fecedfc — largest client — must never decay
```

## 4. DISTILL — first consolidation, over budget

```python
from memdate import distill

distill(cfg, "work",
        "Acme Corp signed the renewal on October 16, same terms.\n"
        "Acme Corp is our largest client.\n"
        "Q1 budget frozen until the audit closes.\n"
        "Renewal paperwork filed with Priya.\n"
        "Audit opens November 30.\n"
        "Priya handles the paperwork.",
        entities=["Acme Corp", "Priya"],
        entity_notes={"Acme Corp": "client, renews October 16"},
        lifecycle="ITERATIVE", adapter=store)
distill(cfg, "personal",
        "Priya may switch teams in March.",
        entities=["Priya"],
        entity_notes={"Priya": "colleague, possible team switch"},
        lifecycle="ITERATIVE", adapter=store)
```

The work block is 6 lines against a budget of 5 — over budget by 1.
That is what the dream pass will act on. The distilled frontmatter
carries `date_source: clock` — the date comes from the clock, never
from a caller (the old `today` override is gone in v2):

```
---
artifact: memdate-distilled
domain: work
date: 2026-11-28T11:41:27.975390+00:00
date_source: clock
protocol: memdate/2.0.0
lifecycle: ITERATIVE
entities:
  - Acme Corp
  - Priya
informs:
open_questions:
entity_notes:
  Acme Corp: client, renews October 16
---
```

## 5. DREAM — the proposal (nothing applied yet)

```python
from memdate import dream

result = dream(cfg, "/tmp/demo-dreaming-proposal.md", now=TD, adapter=store)
print(result.digest)   # 46b713f529c5185c698879826ab5e908a8711589c053f4b4ce82a53d556a3854
```

The proposal goes to a caller-supplied path **outside** the store
root. The store tree is byte-identical after the run — the dream pass
proposes, it never edits. The proposal, in full:

```
---
proposal_digest: 46b713f529c5185c698879826ab5e908a8711589c053f4b4ce82a53d556a3854
artifact: memdate-dream-proposal
date: 2026-11-28T10:00:00+00:00
line_budget: 5
decay_days_state: 30
event_clock: event clock: INTERIM = state clock; candidate 7 days awaits re-run measurement
operator: operator
---
## budget
work: 6 lines / budget 5 (OVER BUDGET by 1)
personal: 1 lines / budget 5 (4 headroom)

## cuts
## cut
domain: work
digest: 2ef18748b69c3955083c4ba091e3a0051b04190703ffecfa0c80c5fcdbbcebc8
timestamp: 2026-10-20T10:00:00+00:00
tier: EVENT
kind: event
last_confirmed: 2026-10-20
last_confirmed_cites: none on record
seen_not_confirmed: none
age: 39
clock: state (interim) 30
reason: AGED_OUT
archive: archive/work/2026-10-20T10:00:00+00:00-2ef18748b69c3955083c4ba091e3a0051b04190703ffecfa0c80c5fcdbbcebc8.md

## evidence
(none)

## unclassified
- personal@2026-10-20T10:00:00+00:00#73a9313e115b | kind: unknown | age: 39 | recommended: none | Priya mentioned she might switch teams in March.

## kind-review
(none)

## held
- work@2026-10-20T10:00:00+00:00#1e137fecedfc | tier: PINNED | kind: standing | age: 39
- work@2026-11-23T10:00:00+00:00#04d0ef6bc76e | tier: STATE | kind: state | age: 5
```

Read it as four verdicts:

- **Cut (1):** the renewal signing — a one-shot event, 39 days old,
  past the 30-day clock. Note the clock label: `state (interim)`.
  The event clock is not set yet — it runs on the state clock until
  a re-run measurement earns it its own number — and the proposal
  says so in its header instead of hiding it.
- **Held (2):** the pinned standing fact (PINNED never archives, at
  any age) and the budget freeze (a live state fact, only 5 days
  old — too young to archive, but in an over-budget domain, so it is
  held for the line-budget cut instead).
- **Unclassified (1):** the personal fact with no kind — surfaced,
  not silently archived. It gets a kind only when someone sets one.
- **Kind-review (none):** no event fact carries a STRONG
  reconfirmation contradicting its kind, and no restored fact awaits
  confirmation.

## 6. DISTILL with the proposal — the apply

The cuts are applied by the next `distill()` call, which takes the
proposal digest as an explicit argument. No digest, no apply — the
parameter defaults to `None`:

```python
distill(cfg, "work",
        "Acme Corp is our largest client.\n"
        "Q1 budget frozen until the audit closes.\n"
        "Renewal paperwork filed with Priya.\n"
        "Audit opens November 30.\n"
        "Priya handles the paperwork.",
        entities=["Acme Corp", "Priya"],
        entity_notes={"Acme Corp": "client, renews October 16"},
        lifecycle="ITERATIVE",
        apply_proposal=result.digest,
        proposal_path="/tmp/demo-dreaming-proposal.md",
        adapter=store)
```

The apply is verified whole before the first write — an unknown
proposal, a re-apply, a failed evidence citation, a cut naming a
missing fact, or an existing archive target refuses the whole run
and writes nothing. Three things land:

The cut fact is archived — a copy with full frontmatter, at the path
the proposal named:

`archive/work/2026-10-20T10:00:00+00:00-2ef18748b69c3955083c4ba091e3a0051b04190703ffecfa0c80c5fcdbbcebc8.md`:

```
---
artifact: memdate-archive
domain: work
timestamp: 2026-10-20T10:00:00+00:00
digest: 2ef18748b69c3955083c4ba091e3a0051b04190703ffecfa0c80c5fcdbbcebc8
tier: EVENT
kind: event
clock: state (interim) 30
last_confirmed: 2026-10-20
reason: AGED_OUT
proposal: 46b713f529c5185c698879826ab5e908a8711589c053f4b4ce82a53d556a3854
provenance: SAID
---
Acme Corp signed the renewal on October 16, same terms.
```

The application is receipted in `APPLIED.md`:

```
2026-11-28T11:41:27.978557+00:00 | apply | 46b713f529c5185c698879826ab5e908a8711589c053f4b4ce82a53d556a3854 | operator | 1 cuts, 0 evidence records
```

And the distilled frontmatter records the applied digest, so the
distillation itself says which dream it applied:

```
applied_dream: 46b713f529c5185c698879826ab5e908a8711589c053f4b4ce82a53d556a3854
```

The new work block is 5 lines — back inside the budget — and the cut
fact is gone from it. It is not gone from the disk: `work/raw.md` is
byte-identical to before the apply. "Prune" means "leave the live
block", never "destroy".

## 7. Re-apply — refused, with the receipt on record

```python
from memdate.distill import DistillError

try:
    distill(cfg, "work",
            "Acme Corp is our largest client.\n"
            "Q1 budget frozen until the audit closes.\n"
            "Renewal paperwork filed with Priya.\n"
            "Audit opens November 30.\n"
            "Priya handles the paperwork.",
            entities=["Acme Corp", "Priya"],
            lifecycle="ITERATIVE",
            apply_proposal=result.digest,
            proposal_path="/tmp/demo-dreaming-proposal.md",
            adapter=store)
except DistillError as exc:
    print(exc)
```

```
Proposal 46b713f529c5 was already applied (receipt on record in APPLIED.md) — a re-apply is refused.
```

The same digest can never be applied twice. The refusal is the
guarantee: a proposal is a one-time instruction, not a standing order.

## 8. INDEX — regenerate the connective tissue

```python
from memdate import regenerate_index

result = regenerate_index(cfg, touched=["work", "personal"], adapter=store)
print(result.reason)   # Regenerated from 2 distilled domains.
```

`INDEX-cross-domain.md`:

```
---
artifact: memdate-cross-domain-index
date: 2026-11-28
date_source: clock
protocol: memdate/2.0.0
lifecycle: FINAL
---
# Cross-domain index

_Regenerated 2026-11-28 from 2 distilled domains._

## Entities -> Domains

- **Priya**: personal, work — colleague, possible team switch

## Dependencies

- _No cross-domain dependencies declared yet._

## Open Questions

- _None._

## Hot Zones

- _None flagged._
```

The index lifecycle reads FINAL because there are no open questions
— it is derived from the distilled content, not copied from it.
"Acme Corp" doesn't appear under Entities → Domains — it's
referenced in only one domain, and the index is cross-domain tissue,
not a census.

## 9. The invariant, in one line

`work/raw.md` is byte-identical to before the dream and the apply —
the library checksums it around every distill run and voids the run
if anything changed it, and no operation in this package deletes
anything from disk. Raw is authoritative; the dream proposes, the
operator applies, the archive remembers.
