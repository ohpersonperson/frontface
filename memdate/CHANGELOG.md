# Changelog — memdate (front-facing memdate-v2)

All notable changes. The package converts the `memdate-v2` skill
(Ryan's skill-suite, MIT) into front-facing, production-ready code.
This changelog doubles as the decoupling record: every entry names what
was changed and why.

## 1.2.2 — 2026-11-28

- `memdate` console script + `python -m memdate` entry point
  (`memdate.__main__`, `[project.scripts]`). The README quickstart was
  clone-only — `examples/run_local.py` does not ship in the wheel, so a
  stranger following it from a PyPI install got "No such file or
  directory" at the first command. `examples/run_local.py` is now a thin
  wrapper over the installed CLI; the README leads with
  `pip install memdate` + `memdate --root ...`.
- README quickstart now completes as printed: it distills two domains
  before indexing (the index raises unless at least two domains hold
  distilled files) and creates the distill body files with printf first
  (the old text referenced `/tmp/work-distilled.md` without creating it).
- `PROTOCOL_VERSION` is `memdate/1.2.2`, tracking the package version
  (was `memdate/1.0.0`, which read as a stale version on every artifact
  a 1.2.1 install wrote). Readers only require the field be present, so
  files stamped 1.0.0 still read.
- CLI tests, including one that executes the exact commands printed in
  the README quickstart, and a test pinning the protocol stamp to
  `memdate.__version__`.

## 2.0.0 — Unreleased

- **BREAKING (2.0.0, P4 — clock-stamp discipline): the `today` override
  is removed from `distill()` and from `regenerate_index()`.** A call
  passing `today` is now refused, not ignored. Every stamp comes from
  the clock: distilled frontmatter carries `date` as a UTC ISO-8601
  timestamp with offset plus `date_source: clock`, and the index
  frontmatter carries the same. Keeping the override while claiming
  "no hand-typed date enters" was a contradiction; the override goes.
  The CLI `capture` command takes no date argument (it never did —
  argparse refuses `--date`). The step-5 import mode is the only
  historical-stamping path and is unaffected: `capture(...,
  import_mode=True, original_timestamp=<date>)` still stamps
  `imported, original: <date>`, preserved as data, never faked as
  clock time. Readers do not require `date_source` — files written by
  1.2.1 without it still read.
- **Provenance (P1).** `capture()` gains `provenance` (SAID / PASTED /
  OBSERVED, default OBSERVED, never SAID), stamped in every entry
  header; unknown values raise `CaptureError`. New `verify_promotion()`
  lints every `cites: <domain>@<timestamp>#<digest-short>` claim in a
  distilled body against `<domain>/raw.md` — a forged citation, a
  missing capture, or a citation to a PASTED/OBSERVED entry refuses
  the distill run (`PromotionError`); a valid SAID citation passes; a
  body with no citations passes vacuously. The lint verifies citations
  that are present; it cannot detect a standing-rule line carrying no
  citation at all, since `distill()` takes an opaque body string.
  `sweep_new()` gains an explicit `provenance` argument, default
  PASTED — a sweep with no provenance never produces SAID.
- **Kinds and tiered decay.** `capture()` gains `kind` (closed enum:
  `event` / `state` / `standing` / `unknown`; anything else raises
  `KindError`), `confirms` + required `strength` (no default; a
  strength without `confirms` is refused), `sub_fact` (required when
  the body carries >= 2 distinct ISO dates in non-heading lines — a
  date on the first line does not count when that line is an ATX
  heading, the entry's title — or sub-bullet lines, else
  `CompositeKindError`), and `revives` (kind required, archive digest
  must exist). New `evidence.py`: append-only `EVIDENCE.md`,
  `KIND-log.md`, `RESTORE-log.md`; `set_kind()` / `defer_kind()` /
  `record_evidence()` / `supersede()` / `restore()` /
  `set_unknown_clock()`. New `promotion.py` evidence context:
  `verify_promotion(context="evidence", target_digest=...)` checks the
  citing capture and the target fact, and does not check provenance —
  a restatement recorded in an OBSERVED log is still a restatement.
  Config gains `line_budget = 250`, `decay_days_state = 30`,
  `unknown_clock = "never"`, `kind_required = False`; there is no
  `decay_days_event` key by design — the event clock is not set, and
  event facts age on the state clock, labeled `state (interim)`.
- **PINNED (P2).** New `pinned.py`: `pin()` / `unpin()` (reason
  required), `read_pinned()` with strict frontmatter validation
  (`artifact: memdate-pinned`, clock `date`, `protocol`,
  `pinned_by`), `regenerate_pinned()`, and the append-only
  `PINNED-log.md`. `PINNED.md` is the derived current list. A corrupt
  `PINNED.md` fails `dream()` loudly instead of silently pinning
  nothing. The pin list holds memory; hard lines (spend cap,
  never-send) are gates, not memory, and do not go in it.
- **Dream and apply (P3).** New `dream.py`: `dream(cfg, output_path)`
  writes a proposal (budget / cuts / evidence / unclassified /
  kind-review / held) to a caller-supplied path outside the store
  root — the store tree is byte-identical after the run. `distill()`
  gains `apply_proposal` (a proposal digest; default `None` means no
  proposal applied) and `proposal_path`. The apply is verified whole
  before the first write and refused entirely on an unknown proposal,
  a re-apply, a failed evidence citation, a missing cut fact, or an
  existing archive target; then it archives the cut facts to
  `archive/<domain>/<timestamp>-<digest>.md`, appends the evidence
  records (exact-dedupe), records `applied_dream: <digest>` in the
  distilled frontmatter, and appends one line to `APPLIED.md`.
- **Migration and import mode (P6).** New `migrate.py`:
  `migrate_legacy(cfg, legacy_root, classify=...)` imports a legacy
  corpus line for line with a manifest covering every imported entry
  (digest + source file + line number); high-stakes lines are tagged
  first in the manifest. It refuses to run unless the config carries
  exactly the ruled domain set, unless a `classify` mapping is
  supplied, and if a manifest already exists. `capture()` gains the
  import mode (`import_mode=True`, `original_timestamp=<date>`): the
  interpretation-marker scan is bypassed by design with the bypass
  stamped in the header, and the original date is preserved as data,
  never faked as clock time. `freeze_legacy()` sets the legacy file
  read-only after migration (mode verified) and deletes the
  reconciler's write path, not pauses it. Bank content
  imports as distilled bodies with provenance OBSERVED;
  `memory/people/` and `memory/groups/` stay as they are and are
  named as entities in distill frontmatter. `distill()` gains an
  optional `provenance` parameter for the bank import.
- **Heretic policy (P5).** `HERETIC-POLICY.md` — deployment policy for
  Ostral's own memdate store (operator-only capture, read-before-you-
  describe as a harness wall, obedience and trust pinned). Policy,
  not library mechanism: no library code, no library test.
- **Docs.** README documents the v2 surface (provenance, kinds,
  tiered decay with the adopted numbers, PINNED, dream/apply,
  migration, clock discipline, Heretic policy link). New worked
  example `examples/example-2-dreaming-cycle.md`: CAPTURE → DREAM →
  DISTILL-with-proposal → INDEX with actual file contents at each
  step, executed against a scratch store and verified to reproduce.
- No other breaking changes: every v2 addition besides the `today`
  removal is additive — optional parameters whose defaults preserve
  old call shapes. The package version stamp is 2.0.0
  (`PROTOCOL_VERSION`, `PINNED_PROTOCOL`); the release cut has landed.

## 1.2.1 — 2026-11-11

- Uniform version bump to 1.2.1 (uniform versioning across all eight packages). No code changes in this package; the release carries the proofit template fix.

## 1.2.0 — 2026-10-15

- Version bump only; no code changes since 1.1.0.

## 1.0.0 — 2026-09-24

### What was built

- `memdate` Python package, stdlib-only (no third-party
  dependencies): `config`, `adapters`, `frontmatter`, `capture`,
  `distill`, `index`, `drop`.
- The CAPTURE/DISTILL/INDEX mechanism converted intact — the skill's
  core invariant (CAPTURE preserves, DISTILL interprets, never mix them)
  needed no translation. The isolation checks moved from prose
  checklists into code: capture has no edit code path (append-only by
  construction), distill checksums raw around every run and voids the
  run on any change, the index verify pass asserts no orphans.
- 72 offline unit tests, all passing — they prove the machinery, not
  just the prose.
- CLI (`examples/run_local.py`): `init`, `capture`, `distill`, `index`,
  `sweep`. Fully offline.
- 1 worked example a stranger can follow (two neutral domains, full
  cycle, actual file contents at each step).

### Decoupling decisions

1. **Renamed `memdate-v2` → `memdate`.** The old name told a
   stranger nothing; "ledger" names the append-only record at the
   system's heart.
2. **Domains are configuration, not identity.** The skill shipped
   Ryan's domains (`personal`, `fhk`, `tribunal`, `memory-system`,
   `misc`). The package ships neutral defaults (`personal`, `work`,
   `projects`, `reference`, `misc`) and takes the list from the
   constructor, JSON, or a small documented YAML subset. `fhk` and
   `tribunal` appear nowhere in the defaults — the tests assert their
   absence.
3. **Local filesystem is the default; Drive is an optional seam.** The
   skill's primary location was Ryan's `!Memory` Drive folder. The core
   talks only to a `StorageAdapter`; `LocalFilesystemAdapter` works out
   of the box. `GoogleDriveAdapter` documents the seven-method interface
   and raises `DriveNotConfigured` with implementation pointers on any
   call — it fails loudly instead of pretending to work. A subclass can
   wire the real Drive API or the `gws` CLI.
4. **Evidence taxonomy reconciled with the IFS package.** memdate never
   tagged evidence, so there was no competing taxonomy to merge — but
   the artifacts sit at defined tiers of the converted IFS ten-tier
   system, and the mapping is now explicit in the README (raw →
   OBSERVATION/CLAIM, distilled → INFERENCE, open questions → UNKNOWN).
   No code dependency between the packages: the table is the contract,
   so the two can't silently fork.
5. **DROP ingestion layer kept and hardened.** The skill's storage
   layout included a DROP ingestion layer; it's now `drop.py` with
   explicit routing rules — unroutable or synthesis-smelling files go to
   QUARANTINE with a reason file, never silently captured or deleted.
6. **No model backend shipped.** Unlike the IFS and metacog conversions,
   this package never calls a model: capture/distill/index govern text
   the caller supplies. The distill protocol (what a model should do)
   is documented; the enforcement (what the library guarantees) is code.

### Lossy in translation — honest notes

- **The interpretation scan is heuristic.** "In summary" usually means
  synthesis, but a raw quote could contain the phrase ("he said 'in
  summary, we're fine'"). The marker list is configurable and `force`
  records the bypass visibly — the failure mode is a false refusal, not
  silent corruption, and the bypass leaves a paper trail.
- **Entity extraction is caller-declared, not automatic.** The index
  builds Entities→Domains from frontmatter `entities` lists, not by NLP
  over the body text. Automatic extraction would need a model or an NLP
  library; declared entities keep the package stdlib-only and make the
  index deterministic. The cost: the distiller (human or model) must
  name entities.
- **The YAML config parser is a strict subset**, documented as such.
  Full YAML would need PyYAML; the subset covers what a memory config
  needs (scalars and lists). JSON is supported for anything fancier.
- **`! ` divergence notes rely on distiller honesty.** The library can
  detect that raw changed (checksum) but can't detect that distilled
  *misrepresents* raw — that judgment stays with the distiller. The
  `! ` convention gives them a place to flag it.
