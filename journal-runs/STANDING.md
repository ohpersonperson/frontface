# Standing integration — the eight frontface packages in Sansweet's own life

Filed 2026-11-26. This is the standing order for how the eight packages
run in the journal work — not a one-off run, the way they live here now.

## The store

The journal memory lives in **Google Drive, folder `memdate-journals`** —
memdate domains `journals` / `creative` / `reference`, raw + distilled,
plus `INDEX-cross-domain.md`. There is no second store: the local run
directory holds run artifacts (envelopes, chain.json, run reports), never
a mirror of the store. The on-disk canon
(`~/workspace/goals/notebooklm-working-backwards-notebook/hidden_files/rebuild-collected-notes-2026-11-24.md`)
remains the load-bearing backup for the notebook note itself.

## When each module fires

- **memdate** — every run. New journal/creative/dream entries are captured
  verbatim into the Drive store first (source `notebook-collected-notes`),
  then the touched domains are distilled, then the index regenerates.
  Raw stays raw; distill never touches it.
- **meminqu** — on SHOCK, not on a clock (Ryan's 2026-11-21 rule). A shock
  is a contradiction in the store, a surprise in a run, a fact that does
  not fit what is distilled. When one fires, one interview cycle over the
  touched domains, answers captured VERBATIM from the record. The exact
  shock list is still to be defined — until then, a shock is named in the
  run log when it fires, never assumed.
- **fairit** — when new prose is written about a failure, a loss, or a
  decision where responsibility could be blurred. One brief per incident,
  memo + tensions + person states + corrections + evidence, all from the
  record. fairit audits and hands off; it does not adjudicate.
- **postmo** — every new draft (journal, creative, dream) gets a scan,
  always WITH a restatement so the softening check runs. An unchecked
  D5 never reports clean.
- **pressit** — real backend only, free Nemotron tier, $0. Three legs when
  they exist: the settled claim direct; from fairit seeds; from postmo
  flags. An evasion halt stops that leg — re-invocation is Ryan's call,
  never automatic. A zero-seed / zero-flag leg stops as a normal outcome.
- **metacog** — one run per pressit Key, via the adapter. A stand-down is
  a result, not a failure; it does not stop the other Keys.
- **proofit** — the pipeline procedure itself is a runbook in the template
  shape, linted to PASS. It is re-linted whenever the procedure changes.
- **flashy** — one evidence-bound MissionSession per run. The session is
  locked before any work, milestones are the pipeline steps, and finish()
  refuses until every Quality Gate box is checked. Flashy never writes
  files; the harness owns persistence.

## Ledgers

The six stateless tools keep append-only ledgers at
`~/.frontface/<tool>/ledger.jsonl` (digests + summaries only, never input
text). Real runs use the real ledgers. Demo/stub runs set
`FRONTFACE_LEDGER_DIR` elsewhere and never touch them.

## The pipeline

- Run home: `~/workspace/frontface/journal-runs/`
- Procedure: `runbook.md` (proofit PASS)
- Runner: `pipeline.py --all` (or one step flag at a time, in runbook order)
- Dry-run proof: `dry_run.py` (local store, temp ledgers, no Drive,
  no model calls) — re-run it after any pipeline change before the
  next real run.
- Real backend: `surrogate_backend.py` — OpenRouter via the dynamic
  credential surrogate, model `nvidia/nemotron-3-ultra-550b-a55b:free`.
  The raw key never enters env, files, or logs.

## The journal cron

Job `notebooklm-sansweet-journal`, daily ~21:39 ET, delivery to the
NotebookLM channel. Its body now includes the frontface pipeline steps
(append the new entries to the Drive store, distill, index, scan, press
settled claims). The job stays PAUSED — resume only on Ryan's word.

## First full run

2026-11-26: 49 entries captured by memdate; the other modules ran on
the pieces their contracts cover (postmo 3 drafts, fairit 1 brief,
pressit 3 legs, metacog 8 Keys). Run dir under
`runs/2026-11-26/<run_id>/`. One forced capture (Journal — 2026-11-16,
the word "overall," tripped an interpretation marker; bypass stamped).
Spend $0.
