# Bounding proposal — frontface journal pipeline

Date: 2026-11-26
Order: Ryan's word, 2026-11-26 ~23:32 ET — "Bound the hell out of it."
Scope: `~/workspace/frontface/journal-runs/pipeline.py` and `runbook.md` ONLY.
No frontface package is modified. No notebook, Drive store, or cron job is
touched. No live runs. No spend except the Ember vetting call on this
proposal itself.

## The failure being fixed

The 2026-11-26 22:35 live-test run (runonce, run_id
582a1707-d56b-4514-9075-b0363dd02f99) aborted at pressit-fairit: the
engine returned 0 valid Takes, `_run_pressit` raised `SystemExit`, and
the whole run died. pressit-postmo, metacog, proofit-lint, and report
never ran. No `run-report.md`, no `chain.json`, no flashy DONE — only a
hand-written partial report. The Drive-append proof landed (gap 4
closed); the run itself did not survive its own failure.

## Verified facts (read in code tonight, pipeline.py)

- `main()` (line 953) runs `for fn in steps: fn(args)` with NO
  containment. Any `SystemExit` or `Exception` from any step kills the
  whole process.
- `require_milestones` (line 191) raises `SystemExit` when a
  prerequisite milestone is not done. A step whose input failed
  therefore aborts the run instead of refusing gracefully.
- `step_pressit_fairit` (line 591) catches only the adapter's
  `ValueError` (zero seeds). Its `_run_pressit` call is UNWRAPPED: a
  0-Takes engine result raises `SystemExit` out of `_run_pressit`
  (line 541: `raise SystemExit(f"pressit run failed: {result.error}")`)
  and aborts the run. This is exactly the 23:12 abort.
- `step_pressit_direct` (line 562) has the same unwrapped exposure,
  unhit so far because the direct leg succeeded both runs. It also has
  a second inconsistency: on an evasion halt it records the stop but
  does NOT mark the milestone done — unlike fairit (marks done
  unconditionally at the end of the step), postmo, and metacog. An
  evasion halt on the direct leg therefore aborts the run at the NEXT
  step's `require_milestones`, an unbounded cascade of the same class.
- `step_pressit_postmo` (line 642) catches `(Exception, SystemExit)`
  per draft at line 682, records the failure, and continues — the
  pattern to mirror. A plain `except Exception` does NOT catch
  `SystemExit` (proven twice); every catch below is
  `(Exception, SystemExit)`.
- `step_metacog` (line 717) is resume-safe per Key — bounded.
- `step_report` (line 847) requires ALL sixteen other milestones and
  replays flashy completions for every one, reading
  `state["milestones"][name]["evidence_run_id"]`. With any milestone
  missing it cannot run at all (KeyError / gate failure) — so as
  written it can never satisfy "report always runs".
- `step_lint` (line 801) raises `SystemExit` when the runbook lint
  fails — an abort today, a recorded stop under this proposal.

## Milestone semantics (the rule the code already mostly follows)

A milestone is DONE when its outcome is recorded in state — success,
halt, or stop. It does NOT mean "the step succeeded". postmo
(stopped-no-press), metacog (per-Key failed / envelope-failed), and
fairit (zero-seed stop, evasion halt) already follow this rule. The
direct leg's evasion-halt path is the one exception, fixed below.

## Design

### (a) Driver wrap — one containment point, --all only

Add a helper and use it for the `--all` step list only. Single-step
invocations (`pipeline.py --fairit`, etc.) stay fail-loud: an operator
running one step wants the error, not a recorded stop.

```python
def _run_bounded(label, fn, args):
    """Run one --all step with failure contained to that step."""
    try:
        return fn(args)
    except (Exception, SystemExit) as exc:
        try:
            state = load_state()
        except Exception:
            raise exc  # no run state exists to record into — fail loud
        state["stops"].append({"step": state["next_step"],
                               "leg": label,
                               "status": "failed",
                               "reason": str(exc)})
        save_state(state)
        print(f"{label} FAILED ({exc}) — recorded, continuing")
        return 1
```

`main()` builds the `--all` list as `(label, fn)` pairs
(`lock`, `canon`, `drive-folder`, `capture`, `distill-journals`,
`distill-creative`, `distill-reference`, `index`, `meminqu`, `postmo`,
`fairit`, `pressit-direct`, `pressit-fairit`, `pressit-postmo`,
`metacog`, `proofit-lint`, `report`), runs each through
`_run_bounded`, and returns 1 if any bounded step failed, else 0.
Recorded normal stops (milestones done, outcome recorded) do NOT
affect the exit code — a run with stops but all milestones done is
still `ok-with-stops`, exit 0, exactly as the first run was.

### (b) Leg wraps — direct and fairit mirror postmo

In `step_pressit_direct` and `step_pressit_fairit`, wrap the
`_run_pressit` call the way the postmo leg wraps it:

```python
    try:
        env, artifact = _run_pressit(state, field_input, state["prior"], step)
    except (Exception, SystemExit) as exc:
        state["stops"].append({"step": step, "leg": "pressit-direct",
                               "status": "stopped-engine-failure",
                               "reason": str(exc)})
        save_state(state)
        print(f"pressit-direct engine failed ({exc}) — recorded, leg stopped")
        mark_done(state, "pressit-direct")
        return 0
```

Status is `stopped-engine-failure` (one status for any
`_run_pressit` exception; the reason string carries the detail, e.g.
0 valid Takes vs an OpenRouter failure). The leg marks done and
returns 0, so the run continues to the next leg.

Also fix the direct leg's evasion-halt path: add `mark_done(state,
"pressit-direct")` in the `else` (artifact is None) branch, matching
fairit/postmo/metacog. A recorded halt is a recorded outcome.

### (c) Dependency semantics — require_milestones unchanged

`require_milestones` keeps raising `SystemExit`. In `--all` the driver
wrap converts that refusal into a recorded `failed` stop (leg = the
refusing milestone, reason = the refusing message), and the run
continues to the next step, which refuses in turn. A step therefore
never runs on a failed input, and the cascade is a sequence of
recorded refusals, not an abort. Cosmetic wart, disclosed: the refusal
stop's `step` number is `state["next_step"]`, i.e. the failed step's
number, not the refusing step's — the `leg` field names the refusing
milestone, so the record is still unambiguous.

### (d) Report ALWAYS runs — restructure step_report

`step_report` requires only `lock` (a run state must exist;
`load_state` already fails loud when there is none). Then it branches:

- **All milestones done** (all except `report` itself): current
  behavior unchanged — flashy replay, gate, DONE envelope, chain
  status `ok` / `ok-with-stops`.
- **Any milestone missing**: skip the flashy replay (a DONE cannot be
  certified with missing milestones). Write a mission-state envelope
  with `state: "PARTIAL"` and the same summary keys
  (`milestones_done`, `milestones_total`, `gates_passed: 0`,
  `gates_failed: 0`, `drift_flags: 0`) plus the flashy ledger line, so
  the partial state is on the record. `chain.json` gets status
  `"partial"`, `stopped_at_step` = the first `failed` stop's step,
  `error` = the first `failed` stop's reason. `run-report.md` gains a
  `## Failed steps` section (stops with status `failed`) ahead of the
  existing `## Normal stops`, and its header names the partial count.
  `records.jsonl` is written from whatever envelopes exist.
  `mark_done(state, "report")` stays where it is, before the files
  are written. Print a `PARTIAL` summary, not the DONE dashboard.

Residual, disclosed: if the report step itself fails (e.g. disk error
writing the files), the driver wrap records it and the process exits
1 with no `run-report.md`. Nothing further can be done inside the
run; the run-state.json already holds every stop, saved after each
one, so the record survives.

### (e) Evasion halts — untouched, never auto-acknowledged

`_run_pressit` converts an `EvasionHalt` into a halt envelope and
returns `(halt_env, None)` before anything propagates, so the driver
wrap can never see one. No change to the evasion path, no
acknowledgement anywhere, no overlay change. A halted leg records
`halted-evasion` and the leg is done; re-invocation stays Ryan's
decision.

## What does NOT change

- No frontface package is modified. No new retry semantics, no stub
  fallback, no model-call change, no credential handling change.
- `step_metacog` and `step_pressit_postmo` internals are untouched
  (already bounded).
- Single-step CLI invocations stay fail-loud.
- The rate-limit retry in the runbook (wait 60s, retry the single
  call once) is operator procedure, not code; unchanged.
- The memdate store stays append-only; a failed run loses nothing
  already captured.

## Runbook changes (runbook.md, re-linted to PASS after)

- **Error paths**: replace "the step fails loudly and the run stops
  at that step" with the bounded rule — a step failure is recorded
  as a `failed` stop, the milestone stays undone, dependents refuse
  gracefully in sequence, and the report step always runs and writes
  the partial report. The process exits 1 when any step failed.
- **Rate limit handling**: "a second failure stops the run" becomes
  "a second failure is recorded as a failed stop for that step and
  the run continues to the report".
- **Step 12 Fix**: engine failure → `stopped-engine-failure`
  recorded, leg done, run continues. Evasion halt → halt recorded,
  leg done (consistency fix).
- **Step 13 Fix**: engine failure → `stopped-engine-failure`
  recorded, leg done, run continues (mirrors Step 14).
- **Step 17**: report always runs; when milestones are missing it
  writes a partial report (`chain.json` status `partial`) instead of
  certifying DONE. Verify `run-report.md` exists even on a partial
  run.
- **Success condition**: add the partial case — a run with failed
  steps is reported, not complete, and the process exit code is 1.
- Incidental correction, flagged: the Needed Tools/Items line "the
  HARD $0.35 spend cap applies" is stale — the cap was retired
  2026-11-26 (Ryan's word). The explicit-yes rule for any spend
  still stands. The line becomes "this run spends $0; no spend
  without Ryan naming the exact amount and method first."

## Proof (dry_run.py)

Extend `dry_run.py` with bounding checks, run after the build:

1. Stub `P._run_pressit` to raise `SystemExit("pressit run failed: 0
   valid Takes")`; call `step_pressit_direct` and
   `step_pressit_fairit`; each must return 0 (not raise), record a
   `stopped-engine-failure` stop, and mark its milestone done.
2. Call `_run_bounded` with a raising function; it must return 1,
   record a `failed` stop, and not raise.
3. Flip one milestone to not-done in state and call `step_report`;
   it must write `run-report.md` and `chain.json` with status
   `partial` and not raise.
4. Re-run the full dry run; it must pass with 0 failures. Note: the
   baseline was 127 checks / 0 failures; the new bounding checks
   raise the total — the invariant is 0 failures, and the new total
   is reported, not hidden.

## Falsification check

The bounding failed if, after this build, a simulated 0-Takes engine
failure still aborts the run (no report step reached), or a run with
a failed step ends with no `run-report.md`. Either one voids the
claim; fix the wrap, don't re-describe it.

## Adjudication amendments (Ember SOUND WITH FIXES, 2026-11-26)

Review: `~/workspace/staff/standup-sandbox/reviews-2026-11-26/ember-bounding-review.txt`.
Adjudication:
`~/workspace/staff/standup-sandbox/reviews-2026-11-26/ember-bounding-adjudication.md`.
Review cost $0.001528 (plus $0.000475 for a first call that returned
only the outline — the first packet carried no review instructions;
total $0.002003). The build below is the proposal AS AMENDED:

1. Guard the whole `_run_bounded` recording block; stderr print +
   return 1 on recording failure.
2. `SystemExit` with code `None`/`0` returns 0, no stop.
3. Both leg wraps written explicitly with per-leg labels
   (`pressit-direct`, `pressit-fairit`).
4. Statuses `step-failed` (root exception) / `step-refused`
   (dependency refusal, message starts with `"refusing: milestones
   not done yet:"`); `chain.json` `stopped_at_step` / `error` name
   the first `step-failed` stop (first `step-refused` if none);
   exit 1 iff any `step-failed` / `step-refused` stop exists. The
   `step-` prefix avoids colliding with metacog's per-Key stops,
   which already use status `"failed"`.
5. Partial report branch fully separate, touching only `lock` (via
   `load_state`), `state["envelopes"]`, `state["stops"]`,
   `state["forced_captures"]`, `state["run_id"]`, `state["run_dir"]`,
   and the read-only milestone-done check.
6. `mark_done("report")` after file writes, both branches.
7. Runbook note: failed runs may still write later independent
   steps' outputs; the store stays append-only.
8. Document the `BaseException` boundary: only `(Exception,
   SystemExit)` are caught; `KeyboardInterrupt` aborts.
9. Re-verify every cited line number at build time.

Not adopted: F3's save-ordering change (refuted — `mark_done`
persists via `save_state`); F4's re-raise carve-out (refuted —
`_run_pressit` contains no `require_milestones` gate).

Oh by the way, how would you build it? Close your answer with a build outline for the work above: (1) steps in order, (2) the first thing to build, (3) what to test, (4) what proves it done. Outline only, no code, keep it short. If the work above is not something buildable, say so in one line and stop.
