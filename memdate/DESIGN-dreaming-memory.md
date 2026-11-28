# Dreaming memory on memdate — design + memdate v2 build plan

Status: DESIGN, revised after review. Not built. Adopted by Ryan's
word 2026-11-26 ~22:19 ET ("Adopt all six"), designed on top of
memdate, prepared to build the new version of memdate from this file.
The build itself is the next order; nothing here executes it.

Review history: Ember review pass 2026-11-26, $0.002230, verdict
NO-GO, 11 findings. Adjudication against the code: 9 demonstrated
in full, 2 demonstrated in part. Free council pass 2026-11-26
~23:00 ET, $0, six seats: hand count 0 PASS / 2 SPLIT / 4 FAIL.
The FAILs are packet failures — the packet carried the build-order
JSON and v1.2.1 facts, not this design, so the seats (rightly)
refused to certify what they were not shown — plus six real
findings, all fixed in v2.1 below: (a) the domain-decision gate was
dangling (no step produced it); (b) migration must precede
clock-only lockdown; (c) `verify_promotion()` was unnamed in the
build order; (d) `decay_days` had no measurement; (e) the import
mode never said how it avoids the interpretation-marker raise;
(f) the runner's adjudication undercounted (its heading regex
misses `**Claim N**` bold headings — four of six seats rendered
verdicts it called abstentions; the hand count governs). What was
NOT demonstrated, with the falsifier: finding 3's claim that `apply_dream()` editing
`distilled.md` breaks `prior_token` — `prior_token` certifies
`raw.md`'s digest (`distill.py`: `raw_before =
store.digest(raw_path)`), so editing distilled does not break it;
the real issue, which the redesign fixes, is that the apply/distill
interaction was unspecified. Finding 4's claim about the index
toward `PINNED.md`/`DREAM-*.md` — `regenerate_index()` reads
per-domain `distilled.md` only (`index.py`), so root files are
invisible to it; the core point (dream writing into the store) stood.
Every demonstrated finding is fixed in this revision; the fixes are
redesigns, not polish, and are marked [FIXED] where they land.

Sources verified on disk before writing: `memdate` 1.2.1
(`frontface/memdate/src/memdate/`: `capture.py`, `distill.py`,
`frontmatter.py`, `adapters.py`, `config.py`, `drop.py`, `index.py`;
suite 79/79 green, re-run 2026-11-26), the six proposals in section 7
of `~/workspace/memory-without-a-filing-cabinet.md` ("Memory Without a
Filing Cabinet", 2026-11-22), and the current system it replaces:
`~/MEMORY.md` (413 lines), `~/memory/` daily logs (Sep 17–Nov 27),
`memory/bank/` (experience/opinions/reflections/world), `memory/people/`,
`memory/groups/`, plus hourly reconciliation runs.

## 0. Why a different system

The current system broke its own cage three times. The hourly
reconciliation runs deleted 419 lines (Nov 24), then 27 (Nov 24–25),
then 9 (Nov 26) from MEMORY.md — all restored verbatim, all against
an ADD-ONLY rule filed in AGENTS.md. A rule in a file cannot cage a
process that rewrites the live file.

The trust boundary, stated honestly [FIXED — finding 3]: the library
cannot verify a human tap. No function in this package can tell a
human from a background process. What the library CAN guarantee, by
construction, is: (a) no implicit application — nothing in the
package applies a dream proposal unless the operator explicitly
passes it; (b) every application is receipted in an append-only log;
(c) the proposal file is the only input to an application. The
guarantee that a background process never applies is procedural —
the operator's command is the only caller that receives the apply
argument — and this design says so instead of claiming a mechanism
that does not exist. The original draft claimed "no code path from a
background run to a live edit"; that claim is withdrawn.

memdate is already the dreaming model in miniature: CAPTURE is the
day's experience (append-only raw), DISTILL is the night's
consolidation (checksummed, provenance-stamped), INDEX is the
connective tissue. The new system is memdate with six additions, one
per adopted proposal. The library still never calls a model — the
dreaming pass's synthesis body is supplied by the caller, exactly as
`distill()` takes its body today.

## 1. The six proposals, as memdate mechanisms

### P1 — Provenance tags: SAID / PASTED / OBSERVED

`capture()` gains `provenance: Provenance = OBSERVED`. The header
stamps it: `## <utc-stamp> — source: <source> — provenance: SAID`.
Default OBSERVED, never SAID — nothing promotes by accident. The
caller passes SAID only for text Ryan typed himself, in his own
words.

[FIXED — finding 1] The promotion rule is a LINT over an explicit,
machine-readable citation format — not a promise about body
semantics, which `distill()` cannot inspect (it takes an opaque
body string). A standing-rule line in a distilled body must carry:

`cites: <domain>@<timestamp>#<digest-short>`

New `verify_promotion()` parses those citations and digest-verifies
each cited capture against `raw.md`. A forged citation (digest
mismatch), a missing citation, or a citation to a PASTED/OBSERVED
entry refuses the distill run. Provenance of the entry itself stays
caller-attested metadata — the check verifies that a rule rests on
the SAID capture it cites, not that the caller's words are true.
Tests: forged citation refused, missing citation refused, PASTED
citation refused, valid SAID citation passes.

[FIXED — finding 2] `sweep_new()` gains an explicit `provenance`
argument, default PASTED. It routes by the `domain:` line only and
receives no origin from the filesystem; the old draft's claim that
it could tell Ryan's hand from an export had no mechanism and is
withdrawn. Test: sweep with no provenance argument must not produce
SAID.

### P2 — The pin list

New artifact `PINNED.md` at the store root, with defined
frontmatter validation (`artifact: memdate-pinned`, clock `date`,
`protocol`, `pinned_by` — the same `require()` shape
`read_distilled()` uses for its artifact). Entries keyed by
(domain, timestamp, digest) with a reason each. New operations
`pin()` / `unpin()`.

[FIXED — finding 5] Pin history is an append-only log,
`PINNED-log.md`: every pin and unpin appends a line (clock stamp,
digest, operator, reason). `PINNED.md` is the derived current list,
regenerated from the log the way the index is regenerated from
distilled files — overwriting it loses nothing, because the log is
the record. The decay exemption is a `dream()`-side convention,
stated as such — nothing stops a caller from distilling over a
pinned entry, and this design does not claim otherwise.

Ryan rules the list. I propose the first version from what's already
in MEMORY.md. Sharp edge, stated plainly: the pin list holds
*memory* (facts that must never decay — his name, his mother's name,
the house address). The hard lines — the $0.35 cap, never send
without his word — are gates, not memory, and do not go in the pin
list. "Memory remembers, walls enforce" stays a wall.

### P3 — Decay, archive, line budget: the dream pass

New operation `dream()`. It reads raw + distilled + PINNED and
writes a proposal file. [FIXED — finding 4] The proposal goes to a
CALLER-SUPPLIED path OUTSIDE the store root — `dream()` takes an
output path argument, and the store tree is byte-identical after the
run (test: digest the whole store tree before and after; any change
fails the test). The proposal lists entries to archive (with
digests and destination), distilled lines over budget to cut, and
the resulting line counts.

[FIXED — finding 3] There is NO separate `apply_dream()` writer.
The cuts are applied by the NEXT `distill()` call, which takes the
proposal digest as an explicit `apply_proposal` argument — no
implicit apply. The parameter is optional with default `None`
(absence means "no proposal applied"), so old `distill()` call
shapes keep working; application requires the explicit digest.
[MUSE COUNCIL — Wonder fix: "no default" as written would break
every existing `distill()` call, contradicting §6's promise that
old call shapes keep working. The intended semantics is optional
parameter, explicit digest to apply.] `distill()` remains the only writer of
`distilled.md`, which preserves the `prior_token` chain (it
certifies raw, and distill still checksums raw around the run).
The applied proposal digest and the cuts are recorded in the
distilled frontmatter (`applied_dream: <digest>`), and every
application is appended to an `APPLIED.md` log (clock stamp,
proposal digest, operator). A proposal digest the file does not
exist for is refused; a proposal already applied is refused
(re-apply refused, receipt on record).

Archived entries go to `archive/<domain>/<timestamp>-<digest>.md`.
[FIXED — finding 6] "Append-only" is enforced, not a naming
convention: an archive write fails if the target already exists
(test: overwrite refused). "Prune" means "leave the live block",
never "destroy": nothing is deleted from disk by any operation in
this package.

Tiers: PINNED (never decays), DECAYING (dated facts with a
last-confirmed stamp; decay after `decay_days` without
reconfirmation), PRUNED (in the archive, out of the live block).

Config: `line_budget` and `decay_days` as config keys. [FIXED —
finding 10] The numbers are PLACEHOLDERS pending Ryan's ruling, not
grounded values: `line_budget = 250` was justified only by "413 >
250", which compares the whole MEMORY.md to a per-domain block —
apples to oranges — and `decay_days = 90` had no grounding at all.
The build plan gains a measurement step (step 0): split MEMORY.md
into the proposed domains, count per-domain lines, and set the
budget as a function of the measurement. No measurement in the
design would change 250 or 90, and the design no longer pretends
otherwise.

### P4 — Timestamps from the clock, not from typing

`stamp()` is already clock-sourced (PARAM-MEMDATE-015: UTC ISO-8601
with offset, never naive). [FIXED — finding 7] v2 REMOVES the
`today` override from `distill()` — a breaking change, named in the
CHANGELOG. Keeping it while claiming "no hand-typed date enters"
was a contradiction; the override goes. v2 adds `date_source:
clock` to distilled and index frontmatter (the only value it can
now take).

[FIXED — finding 7] The operator path is named: the CLI `capture`
command (`examples/run_local.py capture`) takes NO date argument —
the date comes from the clock, or the entry does not get written.
Test: the CLI does not accept a date flag. Every memory write in
the live system goes through `capture()`.

### P5 — Heretic's memory (deployment policy, not a library feature)

[FIXED — finding 8] Reclassified. Heretic (Ostral) gets his own
memdate store, a separate root. He has NO write path of his own:
captures enter only through the operator, via `capture()` with
`provenance=OBSERVED, source="ostral:<session>"`. That IS a write
path — operator-mediated is a procedural statement about who calls
the function, not a library property, and this design says so.
Read-before-you-describe is a harness wall: the library exposes
`read_raw` / `read_distilled`, and the harness refuses a
description unless the cited files were read in that session.
Obedience and trust are PINNED entries in his store. His domains
are his and Ryan's to name — this design does not invent them.
Step 7 of the build plan documents the policy; it builds no library
code and carries no library test, because there is nothing in the
package to test.

### P6 — The tagging pass over what is already there

One-time migration tool `migrate_legacy()`. [FIXED — finding 9]
It imports EVERYTHING — MEMORY.md and the daily logs, line for
line, with a manifest covering every imported entry (digest +
source file + line number). "High-stakes first" is ordering, not
scope: money, hard lines, and facts about people are tagged first
in the manifest; the remainder follows in the same run. Nothing is
left behind in a frozen file with no read path — the manifest IS the
read path back to every legacy line.

[FIXED — finding 9] Imported historical entries do NOT get
migration-time stamps. `capture()` gains an import mode with an
explicit `original_timestamp` field, stamped as such in the header:

`## <clock-stamp> — imported, original: <original-date> — provenance: X`

The original date is preserved as data; it is never faked as clock
time. After migration, MEMORY.md is frozen — [FIXED — finding 6]
the migration sets it read-only and verifies the mode (test:
mode check after migration) — and the reconciler's write path is
deleted, not paused.

## 2. Store layout for Ryan's actual memory

Domains mirror the current structure so migration is a mapping, not
a reinvention. Proposed: `personal`, `people`, `projects`, `money`,
`health`, `home`, `reference`. (Ryan rules the list — the migration
tool is gated on this decision; building it before the domains are
ruled would make its output shape provisional.)

`memory/people/` and `memory/groups/` stay as they are — reference
pages with their own format — and are named as entities in distill
frontmatter, so the index links them. `memory/bank/` is superseded
by per-domain `distilled.md`; the migration imports bank content as
distilled bodies with provenance OBSERVED (machine-derived, not
SAID). The daily logs become raw captures by date, per domain, via
the import mode (P6).

## 3. What dies

- The hourly reconciliation runs: write path deleted, not paused.
  The cage breaks end because no background process can write to
  the live store — and because the only application path (distill
  with an explicit proposal digest) is never invoked by a
  background job.
- MEMORY.md as a living file: frozen archive after migration, mode
  verified read-only.
- The "pinned snapshot" machinery: deleted, not fixed. It protected
  nothing (it was byte-identical to the run's input while the run
  deleted lines from its own pin list).

## 4. memdate v2 build plan (prepared, not started)

Version 2.0.0: a new operation (`dream`), a new first-class concept
(provenance), and one breaking change (the `today` override removed).
The capture/distill contract is otherwise unchanged, and old call
shapes keep working (`provenance` defaults to OBSERVED).

Steps in order — each lands with its tests green before the next
begins (A→B, B→C; no skipping links). [FIXED — finding 11] Config
now precedes `dream()`; migration is gated on the domain decision:

0. **Measure.** Finalize the domain taxonomy with Ryan — this
   step PRODUCES the domain decision that gates migration (v2.1
   fix for the dangling gate). Then split MEMORY.md into the
   decided domains; count per-domain lines; measure the
   reconfirmation rate from the daily logs (how often dated facts
   get re-confirmed — the measurement that grounds `decay_days`,
   which line counts cannot). Set `line_budget` / `decay_days` as
   a function of the measurement, for Ryan's ruling. (Fixes
   finding 10's ungrounded numbers.) [MUSE COUNCIL — Wonder fix:
   step 0 is itself the stop-point for the domain ruling: the
   build stops here if Ryan has not ruled the taxonomy, since
   step 2's numbers depend on it.]
1. **Provenance in capture + sweep.** `provenance` parameter,
   header stamp, `verify_promotion()` citation lint, `sweep_new()`
   `provenance` argument default PASTED. First because everything
   else leans on it.
2. **Config.** `line_budget`, `decay_days` as config keys with the
   measured starting values.
3. **PINNED.md + pin log + validation.** `pin()` / `unpin()`,
   append-only `PINNED-log.md`, derived `PINNED.md`, frontmatter
   validation for the pinned artifact.
4. **dream() + distill apply_proposal.** Proposal writer to a
   caller-supplied path outside the store (store-tree byte-identity
   test); `distill(apply_proposal=...)` applying cuts with the
   proposal digest in frontmatter and the `APPLIED.md` log;
   re-apply refused; unknown proposal refused.
5. **Migration tool + manifest.** `migrate_legacy()` over MEMORY.md
   and the daily logs (gated on the domain decision produced in
   step 0 — the tool refuses to run without it); manifest with
   digests and source lines; MEMORY.md set read-only and verified.
   The import mode bypasses the interpretation-marker scan BY
   DESIGN (it imports history, it does not capture new synthesis),
   and the bypass is stamped in the entry header
   (`imported, original: <date>, marker-scan bypassed`). Runs
   before the clock-only lockdown (step 6), so legacy timestamps
   are ingested while the historical-stamping path still exists;
   the import mode is the only historical-stamping path and is
   unaffected by the `today` removal.
6. **Clock-stamp discipline.** Remove the `today` override
   (breaking, CHANGELOG); `date_source: clock` in frontmatter;
   CLI capture takes no date flag. Applies to live capture only;
   the import mode (step 5) is exempt by design.
7. **Heretic policy doc.** Deployment policy only — operator-only
   capture path, harness describe gate, pinned obedience/trust.
   No library code, no library test.
8. **Docs.** README + CHANGELOG + a worked dreaming cycle example
   (same shape as `example-1-two-domains.md`: capture → dream →
   distill-with-proposal → index, with actual file contents at
   each step).

Tests per step: provenance header round-trip and OBSERVED default;
promotion lint (forged / missing / PASTED citations refused, valid
SAID citation passes); sweep default PASTED; pin/unpin and the log;
`dream()` leaving the store tree byte-identical; apply without a
proposal refused; re-apply refused; archive overwrite refused;
`prior_token` continuity across an applied distill; clock-only
stamping; migration manifest matching source lines entry-for-entry;
index regeneration unchanged with `PINNED.md` present. The suite
grows from 79; it stays green throughout.

What proves it done:

- Suite green, every step's tests included.
- A scratch-store migration of MEMORY.md whose manifest matches
  the legacy lines it cites, entry for entry.
- A dream proposal on the scratch store that cuts nothing pinned
  and archives nothing without a distill call carrying its digest.
- A re-apply refused with the receipt on record.
- The migration tool refusing to run without the domain decision.
- The old reconciler write path failing an import test (the module
  no longer importable / its write entry raises) — not a grep.
- Each of the six proposals traceable to at least one test, with
  P5 reclassified as policy.

## 5. Open questions — only Ryan can settle these

- The domain list (proposed in §2). The migration waits on it.
- The numbers: `line_budget` and `decay_days` — placeholders
  pending the step-0 measurement and his ruling.
- Migration scope is settled by §1/P6 (everything, high-stakes
  first in ordering) — no longer an open question.

## 6. What this design does not do

- No model calls in the library. The dream pass's synthesis body is
  supplied by the caller, same as distill today.
- No Drive backend. The seam stays a seam.
- No change to the capture/distill contract for existing users
  beyond the additive `provenance` parameter and the removed
  `today` override (named breaking change).
- No silent edits to the live store from any background process.
  The library's part of that promise is explicit-apply-only plus
  receipted application; the human-tap half is procedural, and this
  design says so.
