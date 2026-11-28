# Runbook: Run the journals through frontface

Date: 2026-11-28

## Ground Rules & Prerequisites

### Required Baseline

The Collected Notes canon file exists at `~/workspace/goals/notebooklm-working-backwards-notebook/hidden_files/rebuild-collected-notes-2026-11-24.md` and holds 49 entries in exact order (58 `## ` lines, 38 re-draft markers). The per-entry split exists at `~/workspace/frontface/journal-runs/entries/` with `manifest.json` beside it. The Drive adapter exists at `~/workspace/frontface/journal-runs/drive_adapter.py`. The surrogate OpenRouter backend exists at `~/workspace/frontface/journal-runs/surrogate_backend.py`. No step starts until the baseline checks in Step 2 display the expected counts.

### Routing Architecture

#### Input spec

One entry file per journal entry, verbatim from the canon, named `NN-slug.md` under `~/workspace/frontface/journal-runs/entries/`. Each entry carries its `## ` heading. Domain assignment is fixed: titles starting with `Journal — ` go to `journals`; titles starting with `Dream — ` go to `creative`; the four structural titles go to `reference`; every other title goes to `creative`. The memdate store root is the Google Drive folder `memdate-journals`. The run directory is `~/workspace/frontface/journal-runs/runs/<YYYY-MM-DD>/<run_id>/`.

#### Service 1: Google Drive CLI

- **When to use:** use when the memdate store reads or writes — every capture, distill, and index step. Trigger: any memdate call in this runbook.
- **Free-tier limits:** no per-call charge; Drive API quota is generous for this scale (under 200 calls for the full run). Rate limit: none observed at this volume.
- **Prompt (verbatim):**
  ```
  /opt/hatch/bin/hatch_gws_cli drive files list --params '{"q":"'"'"'<folder_id>'"'"' in parents and trashed=false","pageSize":50}'
  /opt/hatch/bin/hatch_gws_cli drive files get --params '{"fileId":"<id>","fields":"id,name,mimeType,parents,webViewLink,modifiedTime","alt":"media"}' --output <absolute-path>
  /opt/hatch/bin/hatch_gws_cli drive files create --params '{"ignoreDefaultVisibility":true}' --json '{"name":"<name>","mimeType":"application/vnd.google-apps.folder","parents":["<parent_id>"]}'
  /opt/hatch/bin/hatch_gws_cli drive +upload <absolute-path> --parent <folder_id> --name <name>
  /opt/hatch/bin/hatch_gws_cli drive files update --params '{"fileId":"<id>"}' --upload <absolute-path>
  ```
- **Expected output format:** JSON objects with `id`, `name`, `mimeType`, `webViewLink` fields; downloaded files land at the `--output` path as UTF-8 text.

#### Service 2: OpenRouter free tier

- **When to use:** use when an engine tool needs a real model — pressit and metacog only. Trigger: a pressit `engine.run` call or a metacog `run` call. Never use for the other six tools.
- **Free-tier limits:** model `nvidia/nemotron-3-ultra-550b-a55b:free`, $0 per call on the free tier. Rate limit: one call at a time, 120-second timeout per call. Context window: the engine payloads are short (one field plus evidence); no call approaches the limit.
- **Prompt (verbatim):**
  ```json
  {"model": "nvidia/nemotron-3-ultra-550b-a55b:free", "messages": [{"role": "system", "content": "<engine system prompt>"}, {"role": "user", "content": "<engine user message>"}], "temperature": 0.2, "response_format": {"type": "json_object"}}
  ```
- **Expected output format:** a JSON object with `choices[0].message.content` holding the engine artifact JSON. A response without that shape is a failure, not a result.

#### Service 3: frontface packages (local Python)

- **When to use:** use for every tool step — memdate, meminqu, fairit, postmo, pressit, metacog, proofit, flashy. Trigger: the step names the tool.
- **Free-tier limits:** no charge, no network, stdlib only. Rate limit: none. Context window: not applicable.
- **Prompt (verbatim):** the exact Python call named in each step, run from `~/workspace/frontface/journal-runs/` with `PYTHONPATH` set to the package `src` directories named in the step.
- **Expected output format:** the tool's own return value plus one envelope JSON per run in the run directory, verified by the tool's `verify_envelope` function.

#### Rate limit handling

When hitting a rate limit (HTTP 429 from OpenRouter, or a Drive quota error): stop the engine step, wait 60 seconds, retry that single call once. A second failure is recorded as a failed stop for that step; the run continues to the report, which names it, and the process exits 1. Never switch to the stub backend to get past a limit — a stub result is not a real interrogation.

#### Error paths

If any service fails or returns unexpected data: the step's failure is recorded as a stop, the milestone stays undone, later steps that need it refuse gracefully in sequence, and the report step always runs and writes the run report (status `partial` when milestones are missing — including when the lock step itself failed, or when the state file cannot be loaded, in which case the report names the failed lock / the unreadable state). A pressit leg that produced no artifact is listed under Failed steps in the report, and metacog records a `stopped-narrowed` stop when it runs on a subset of the Keys. The process exits 1 when any step failed. Only `Exception` and `SystemExit` are contained this way; `KeyboardInterrupt` still aborts the run. A failed run may still write later independent steps' outputs; the memdate store is append-only, so a stopped run loses nothing already captured and nothing is overwritten. A failed engine call is retried once after the rate-limit wait above; any other failure is not retried in the same run.

### Needed Tools/Items

- Hardware: this VM (Linux, Python 3.12).
- Software: Python 3.12, the frontface packages under `~/workspace/frontface/`, the Drive CLI at `/opt/hatch/bin/hatch_gws_cli`.
- Accounts: the connected Google Drive account (status `connected`); the stored OpenRouter credential `custom.openrouter` (used only through the surrogate helper, never as a pasted key).
- Permissions: read/write on `~/workspace/frontface/journal-runs/`; Drive write access to the `memdate-journals` folder.
- Files: the canon file, the per-entry split, `manifest.json`, `drive_adapter.py`, `surrogate_backend.py`, `pipeline.py`, this runbook.
- Internet access: required for the Drive CLI and OpenRouter calls only; the six offline tools need none.
- Free-tier limits: OpenRouter free tier, $0 per call; Drive calls are unmetered at this scale; this run spends $0. No spend without Ryan naming the exact amount and method first.
- Starting state: the memdate store in Drive holds no journal entries yet; the run directory for today does not exist yet.

### Expected Outcome

The Drive store holds 49 captured entries (26 journals, 19 creative, 4 reference), three distilled files, and a regenerated cross-domain index. The run directory holds one envelope per tool run, `records.jsonl`, `chain.json`, and a run report. The meminqu cycle captured one entry per domain. The postmo scans, fairit brief, pressit presses, and metacog collision records are filed with their verdicts. This runbook lints clean under proofit.

## Step-by-Step Directives

### Step 1: Lock the flashy mission session

**Do:** Run `python3 pipeline.py --lock` from `~/workspace/frontface/journal-runs/`.

**Look for:** the session dashboard displays `LOCKED` with the objective `Run the 49 journal entries through all eight frontface modules, memdate store in Drive`.

**Verify:** the run directory `~/workspace/frontface/journal-runs/runs/<YYYY-MM-DD>/<run_id>/` exists and contains `flashy-session.json` with state `LOCKED`.

**If wrong:** the command fails or the directory is missing.

**Fix:** Check the `pipeline.py` path and re-run the same command once; if it fails again, stop and report the error.

### Step 2: Confirm the canon parses to 49 entries

**Do:** Run `python3 prep_entries.py` from `~/workspace/frontface/journal-runs/`.

**Look for:** the terminal displays `OK: 49 entries split, domains {'journals': 26, 'creative': 19, 'reference': 4}` and `OK: re-drafted entries = 38`.

**Verify:** `~/workspace/frontface/journal-runs/manifest.json` exists and contains 49 entries.

**If wrong:** the counts differ or the script exits with an assertion error.

**Fix:** Stop the run. Do not proceed — the canon file changed since the verified rebuild, and the split must be re-derived before any capture.

### Step 3: Confirm the Drive folder exists

**Do:** Run `python3 check_drive_folder.py` from `~/workspace/frontface/journal-runs/`.

**Look for:** the terminal displays a Drive folder ID string.

**Verify:** the Drive folder `memdate-journals` exists at the top level of My Drive and its `webViewLink` opens the folder.

**If wrong:** the adapter raises because the folder is missing.

**Fix:** Create the folder with the Drive CLI files create call from Service 1, then re-run the same check once.

### Step 4: Capture the 49 entries into the Drive store

**Do:** Run `python3 pipeline.py --capture` from `~/workspace/frontface/journal-runs/`.

**Look for:** the terminal displays 49 capture lines, each naming an entry title and its domain.

**Verify:** the Drive store contains `journals/raw.md` with 26 dated entry headings, `creative/raw.md` with 19, and `reference/raw.md` with 4.

**If wrong:** a capture raises `InterpretationError` or a Drive error.

**Fix:** For an `InterpretationError`, re-run that single entry with `force=True` so the bypass is stamped into the entry header, and record the forced entry in the run report. For a Drive error, stop and report the error.

### Step 5: Distill the journals domain

**Do:** Run `python3 pipeline.py --distill journals` from `~/workspace/frontface/journal-runs/`.

**Look for:** the terminal displays the `distilled.md` path and the raw digest match.

**Verify:** `journals/distilled.md` exists in the Drive store and its provenance frontmatter names the capture count 26.

**If wrong:** the distill refuses because the raw digest moved mid-run.

**Fix:** Stop the run. The distill is void by design when raw changes mid-run; re-check the store contents before any retry.

### Step 6: Distill the creative domain

**Do:** Run `python3 pipeline.py --distill creative` from `~/workspace/frontface/journal-runs/`.

**Look for:** the terminal displays the `distilled.md` path and the raw digest match.

**Verify:** `creative/distilled.md` exists in the Drive store and its provenance frontmatter names the capture count 19.

**If wrong:** the distill refuses because the raw digest moved mid-run.

**Fix:** Stop the run. The distill is void by design when raw changes mid-run; re-check the store contents before any retry.

### Step 7: Distill the reference domain

**Do:** Run `python3 pipeline.py --distill reference` from `~/workspace/frontface/journal-runs/`.

**Look for:** the terminal displays the `distilled.md` path and the raw digest match.

**Verify:** `reference/distilled.md` exists in the Drive store and its provenance frontmatter names the capture count 4.

**If wrong:** the distill refuses because the raw digest moved mid-run.

**Fix:** Stop the run. The distill is void by design when raw changes mid-run; re-check the store contents before any retry.

### Step 8: Regenerate the cross-domain index

**Do:** Run `python3 pipeline.py --index` from `~/workspace/frontface/journal-runs/`.

**Look for:** the terminal displays the `INDEX-cross-domain.md` path and the three touched domains.

**Verify:** `INDEX-cross-domain.md` exists in the Drive store and lists entities from all three domains.

**If wrong:** the index reports a skip or an error.

**Fix:** Check that all three domains were distilled in Steps 5–7, then re-run the same command once.

### Step 9: Run the meminqu interview cycle

**Do:** Run `python3 pipeline.py --meminqu` from `~/workspace/frontface/journal-runs/`.

**Look for:** the terminal displays `Captured:` with one line per domain (`journals`, `creative`, `reference`).

**Verify:** each domain's `raw.md` in the Drive store contains one new `### Inquiry capture` entry with its registers listed.

**If wrong:** the session raises `SessionError` or a capture raises `InterpretationError`.

**Fix:** For a `SessionError`, check the domain list against the store config and re-run. For an `InterpretationError`, rewrite the offending answer as a raw record without interpretation markers and re-run that domain only.

### Step 10: Scan the three drafts with postmo

**Do:** Run `python3 pipeline.py --postmo` from `~/workspace/frontface/journal-runs/`.

**Look for:** the terminal displays one summary line per draft (`Dream — 2026-11-24`, `Journal — 2026-11-24`, `The Line That Wobbled`) with flag counts.

**Verify:** the run directory contains three postmo envelope files, and the terminal output shows `verify=True` for each.

**If wrong:** a scan raises `ScanError` or an envelope fails verification.

**Fix:** Stop the run and report the error. A zero-flag draft is not an error — the adapter in Step 13 records the stop with its reason.

### Step 11: Audit the loss memo with fairit

**Do:** Run `python3 pipeline.py --fairit` from `~/workspace/frontface/journal-runs/`.

**Look for:** the terminal displays the verdict counts and the seed count.

**Verify:** the run directory contains one fairit envelope file showing `verify=True` and at least one seed.

**If wrong:** fairit raises `BriefError` or the brief holds zero seeds.

**Fix:** For a `BriefError`, read its message — the memo is the wrong shape for a brief — and stop the run without inventing a brief. For zero seeds, stop the chain at this step with the reason recorded; do not invent a field.

### Step 12: Press the third-way claim with pressit

**Do:** Run `python3 pipeline.py --pressit-direct` from `~/workspace/frontface/journal-runs/`.

**Look for:** the terminal displays `takes`, `collisions`, and `keys` counts and `backend: openrouter`.

**Verify:** the run directory contains one pressit envelope file showing `verify=True` and `backend.stub` false.

**If wrong:** the engine raises `EvasionHalt` or the OpenRouter call fails.

**Fix:** For an `EvasionHalt`, write the halt envelope and stop this leg — re-invoking with acknowledgement or turning on the overlay is Ryan's decision, never automatic — and mark the leg done, since a recorded halt is a recorded outcome. For an engine failure (for example 0 valid Takes) or an OpenRouter failure, record `stopped-engine-failure` with the reason, mark the leg done, and continue: the run does not stop for a failed press. The failed leg is listed under Failed steps in the run report. For an OpenRouter failure, wait 60 seconds and retry the single call once before recording the stop.

### Step 13: Press the fairit seeds with pressit

**Do:** Run `python3 pipeline.py --pressit-fairit` from `~/workspace/frontface/journal-runs/`.

**Look for:** the terminal displays `takes`, `collisions`, and `keys` counts and `backend: openrouter`.

**Verify:** the run directory contains one pressit envelope file showing `verify=True` and `backend.stub` false, with `prior` naming the fairit envelope.

**If wrong:** the adapter refuses because the brief holds zero seeds, or the engine raises `EvasionHalt`.

**Fix:** For zero seeds, record the stop with its reason and move on — the adapter must not invent a field. For an `EvasionHalt`, write the halt envelope and stop this leg. For an engine failure (for example 0 valid Takes), record `stopped-engine-failure` with the reason, mark the leg done, and continue — this mirrors Step 14, and its absence is what aborted the 2026-11-26 23:12 live-test run. The failed leg is listed under Failed steps in the run report.

### Step 14: Press the postmo tensions with pressit

**Do:** Run `python3 pipeline.py --pressit-postmo` from `~/workspace/frontface/journal-runs/`.

**Look for:** the terminal displays either the press counts or `stopped: no flags`.

**Verify:** the run directory contains either one pressit envelope file showing `verify=True`, or a chain-log entry showing the zero-flag stop.

**If wrong:** the engine raises `EvasionHalt`.

**Fix:** Write the halt envelope and stop this leg. A zero-flag stop is a normal outcome, not an error.

### Step 15: Run metacog on each pressit Key

**Do:** Run `python3 pipeline.py --metacog` from `~/workspace/frontface/journal-runs/`.

**Look for:** the terminal displays one line per Key with the confidence change and the broken count.

**Verify:** the run directory contains one metacog envelope file per Key, each showing `verify=True` and `backend.stub` false.

**If wrong:** a Key run fails or its conclusion is under 40 words and the steelman check fails it.

**Fix:** For a failed Key run, record the failure and continue with the remaining Keys — a stand-down on one Key does not stop the others. For a short conclusion, include the reasoning and evidence in the message so the full message clears 40 words, then re-run that Key once. If any pressit leg produced no artifact, record a `stopped-narrowed` stop naming the legs before running — the report must show metacog ran on a subset of the Keys, not the whole Key set.

### Step 16: Lint this runbook with proofit

**Do:** Run `PYTHONPATH=~/workspace/frontface/proofit/src python3 -m proofit lint ~/workspace/frontface/journal-runs/runbook.md`.

**Look for:** the terminal displays `PASS` with zero errors.

**Verify:** the terminal displays `PASS` with zero errors and the exit code shows 0.

**If wrong:** the linter lists violations.

**Fix:** Edit the runbook to fix the listed violations, then re-run the same lint command until it passes. Never waive a structural violation.

### Step 17: Write the run report and verify the envelopes

**Do:** Run `python3 pipeline.py --report` from `~/workspace/frontface/journal-runs/`.

**Look for:** the terminal displays the envelope count, the `records.jsonl` line count, and `chain.json` status.

**Verify:** the run directory contains `records.jsonl`, `chain.json`, and `run-report.md`, and `chain.json` shows status `ok` (or the recorded stop status). The report step always runs, even after failures: when milestones are missing it writes a partial report (`chain.json` status `partial`) instead of certifying DONE. It runs even when the lock step failed or the state file cannot be loaded: the report names the failed lock / the unreadable state. Failed pressit legs appear under Failed steps; a metacog narrowing appears as a `stopped-narrowed` stop.

**If wrong:** an envelope fails verification or the counts mismatch.

**Fix:** Stop and report the mismatch. A chain without its receipts is worse than no chain — do not present the run as complete. A partial report is not a complete run: the process exits 1 when any step failed.

## Validation & Closure

**Success condition:** the Drive store holds 49 captures, 3 distills, and a regenerated index; the run directory holds one verified envelope per tool run plus `records.jsonl`, `chain.json`, and `run-report.md`; the meminqu cycle captured one entry per domain; the postmo scans, fairit brief, pressit presses, and metacog records are filed with their verdicts; this runbook lints clean. A run with failed steps is reported, not complete: `run-report.md` and `chain.json` exist with status `partial`, and the process exit code is 1. That holds even when the lock step failed or the state file could not be loaded.

**Consistency checkpoints:**

- [ ] Entry counts match the manifest (26 journals, 19 creative, 4 reference) in the Drive store.
- [ ] Every envelope in the run directory passes its tool's `verify_envelope`.
- [ ] Every pressit and metacog envelope carries `backend.stub` false and names the free Nemotron model.
- [ ] The memdate raw files were never edited by a distill (digests match before and after).
- [ ] The run report names every step outcome, including any normal stop (zero flags, zero seeds, halt, stand-down), every failed pressit leg under Failed steps, and any metacog narrowing as a `stopped-narrowed` stop.
- [ ] No step spent money: the run total is $0.
