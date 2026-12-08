# Frontface cold-start tutorial (Spine 5, revised 2026-12-08)

Zero-assumption walkthrough for a stranger with Python 3.10+ and git. Built only from material verified against the repo source and live runs — every command below was run from a fresh clone of the repo, and every name, enum, and count was checked against the code, not against a summary.

Revised 2026-12-08 for the frontface-docs-and-examples goal, steps 1–5:
pressable fields and the thin-input stop (new §10), code-checked names
(new §10), the harness and receipt ledger first (new §1), the two-seat
verification bar (§12), and the missing raw-text record, named honestly
(§12). Test counts re-verified the same day from a fresh GitHub clone
of the default branch (HEAD `d7035bd`): 68, 61 + 5 subtests,
60 + 5, 208, 91, 90, 123, 59 — 760 passed plus 10 subtests.
Note: the working copy on disk has more tests (1042) from unpushed
local work — a stranger cloning from GitHub gets 760, and this
tutorial quotes what the stranger gets.
Nothing here needs an account, a key, or an install — except the
last engine section, which says so up front.

## 0. What you need

- Python 3.10 or newer (`python3 --version`).
- git.
- Every package is stdlib-only and fully offline, except the two engine tools in section 11, which need a model backend. One install is still needed: the root test loop in section 2 uses pytest, which is not in the standard library:

```bash
python3 -m pip install pytest
```

## 1. The harness first: point the receipt ledger at scratch, before anything runs

Every frontface tool keeps a local append-only receipt ledger: one
record per run — timestamps, counts, verdicts, confidence deltas.
The ledger is the harness. It comes before the loop, before any
model call, and before any example, because without it a run leaves
no trail a stranger can check afterwards.

The rules, from the ledger code (`*/src/*/ledger.py`, same vendored
copy in every tool):

- Location: `~/.frontface/<tool>/ledger.jsonl`. Override it with
  `FRONTFACE_LEDGER_DIR=<dir>` — records then go to
  `<dir>/<tool>/ledger.jsonl`. Disable it with
  `FRONTFACE_NO_LEDGER=1` — `record()` becomes a silent no-op.
- **The ledger never stores raw input text.** A record carries a
  SHA-256 digest of the input plus structural summaries (counts,
  verdicts, deltas). What happened, and what kind — never the words.
- `record()` never raises: a bad summary or an I/O error returns
  `False` instead of breaking the tool it serves.

Set the override first, in the same shell you will use for the rest
of this tutorial, so no run in this walkthrough touches your real
ledger. You need the code first — clone it now (the test loop itself
is section 2):

```bash
git clone https://github.com/ohpersonperson/frontface.git
cd frontface
export FRONTFACE_LEDGER_DIR=/tmp/ff-tutorial-ledger
```

Prove the ledger works before you need it. Lint the known-good
runbook (the full proofit walkthrough is section 4; this is only
the receipt half of it):

```bash
cd proofit
PYTHONPATH=src python3 -m proofit lint examples/fixed-runbook.md
# (a blank line, then) PASS: no violations — the runbook is locked down.
```

Now read the receipt that lint just wrote:

```bash
cat /tmp/ff-tutorial-ledger/proofit/ledger.jsonl
```

```text
{"ts": "2026-12-08T14:04:25.288074+00:00", "tool": "proofit", "tool_version": "1.2.2", "event": "lint", "summary": {"passed": true, "violations": 0, "by_rule": {}, "waivers": 0, "waivers_valid": 0, "waived_violations": 0, "waiver_rules": [], "waiver_detail": []}, "input_digest": "6da604d73fb0a3da0cd324297f8fd195f45203710e2452646b98b799fb483f28"}
```

That is what a receipt looks like: a timestamp, the tool and its
version, the event, a summary of counts — and an `input_digest`,
not the runbook text. (`tool_version` reads `1.2.2` here — the `__version__` in the
cloned source, `pyproject.toml`, and the wheel on PyPI all agree.
An earlier draft of this tutorial showed `1.0.0` there: the source
used to lag the packaging, a repo wart fixed on 2026-12-08 when the
default branch moved to `main`. If a receipt ever shows a version
that does not match what you installed, that mismatch is real signal,
not your mistake.) If you can
read that line, the harness is live. Every section after this one assumes it is. Go back to the
repo root before the next section:

```bash
cd ..
```

## 2. Get it and prove it

You are already in the clone from section 1. Run the whole suite
first. This is the loop from the root README: seven packages in the
loop, meminqu as its own step because it imports memdate's core.

```bash
for d in ifs metacog flashy memdate probe-forge audit proofit; do
  PYTHONPATH="$d/src" python3 -m pytest "$d/tests/" -q
done
PYTHONPATH="meminqu/src:memdate/src" python3 -m pytest meminqu/tests/ -q
```

Expect eight green summaries, one per package, in this order —
verified 2026-12-08 from a fresh GitHub clone of the default
branch (HEAD `d7035bd`): pressit 68, metacog 61 passed + 5
subtests, flashy 60 passed + 5 subtests, memdate 208 passed
(2 skipped), fairit 91, postmo 90, proofit 123, meminqu 59
— 760 passed plus 10 subtests in total. If any step is not green,
stop — the rest of this tutorial assumes a green tree.

## 3. The map (read this before you type `cd`)

Run the sections in order: each section's `cd ../<dir>` assumes you are still in the previous section's directory. If you jump in mid-tutorial, `cd` to the named directory from the repo root instead.

Package names and directory names differ for three tools. The docs use directory names, so do the same:

| Tool | Directory | Job in one line |
|---|---|---|
| pressit | `ifs` | Pressure-tests a claim until what's load-bearing is left standing |
| proofit | `proofit` | Fail-closed linter for runbooks: shape, not truth |
| flashy | `flashy` | Finishing discipline: checkpoints, gates, no dropped threads |
| memdate | `memdate` | File-based memory: capture raw, distill separately |
| meminqu | `meminqu` | Interviews a memdate store, captures answers raw |
| metacog | `metacog` | Audits whether confidence is earned |
| fairit | `probe-forge` | Catches responsibility-obfuscation in how something is said |
| postmo | `audit` | Holds a messy multi-person situation without resolving it early |

`cd pressit`, `cd fairit`, and `cd postmo` do not exist. Use `ifs`, `probe-forge`, and `audit`.

## 4. proofit: see a PASS before you see a REJECTED

Lint the known-good file first, so you know what passing looks like:

```bash
cd proofit
PYTHONPATH=src python3 -m proofit lint examples/fixed-runbook.md
# (a blank line, then) PASS: no violations — the runbook is locked down.
```

Now print the blank template and lint it. Expect REJECTED — the template's placeholders (like `[observable success condition]`) are not observable checks yet. That is the linter working, not failing:

```bash
PYTHONPATH=src python3 -m proofit template > my-runbook.md
PYTHONPATH=src python3 -m proofit lint my-runbook.md
# Violations listed (first is RULE 6: verification not objectively checkable),
# ending in a REJECTED summary.
```

The template command works from a pip install as well as from
source: since 1.2.1 the template ships inside the wheel as package
data (`proofit/templates/runbook-template.md`, resolved with
`importlib.resources` first), with the repo copy as fallback. At
1.2.0 it did not ship, and the command failed with "template not
found" — if you are on 1.2.0, upgrade or run it from the clone as
above.

Two rules that surprise newcomers: proofit checks a runbook's **shape, not its truth** — a fully-specified unwise workflow passes, a wise but sloppy one doesn't. And warnings (rules R1, R5, R8, R13) pass in default mode and only fail under `--strict`; structural errors always fail.

## 5. flashy: prove the machinery, then watch it finish

```bash
cd ../flashy
PYTHONPATH=src python3 -m unittest discover -s tests   # 52 offline tests
python3 examples/demo_session.py                        # ends: "The user has the finished thing, not a starting point."
```

The `PYTHONPATH=src` on the test line matters — without it the tests fail with `No module named 'flashy'`. The demo needs no path because it sets its own up. The demo ends with the line "The user has the finished thing, not a starting point."

## 6. fairit: one full cycle, no model needed

```bash
cd ../probe-forge
PYTHONPATH=src python3 examples/run_cycle.py
```

This runs ground → probe → brief on a sample text and ends with handoff seeds: phrases where language erases the actor exactly where accountability would attach.

## 7. memdate: a memory store in four commands, one shell

The `export` must stay in the same shell for all four commands:

```bash
cd ../memdate
export PYTHONPATH=src
python3 examples/run_local.py --root /tmp/memo init
python3 examples/run_local.py --root /tmp/memo capture \
  --domain work --text "Acme Corp emailed: contract renews March 1." --source email
```

Capture preserves raw records without interpretation. If you capture something that reads like interpretation ("In summary, the deal is safe"), expect an `InterpretationError` telling you to rewrite it as a raw record or pass `force=True` to record the bypass explicitly. Distill separately, from a file holding your consolidated synthesis — never by editing raw records in place.

## 8. meminqu: the interviewer needs memdate on the path

```bash
cd ../meminqu
PYTHONPATH=../memdate/src:src python3 -m unittest discover -s tests   # 51 offline tests
PYTHONPATH=../memdate/src:src python3 examples/demo_interview.py
```

The double path is the whole trick: meminqu deliberately imports memdate's shared core instead of duplicating it, so a bare `PYTHONPATH=src` fails. The demo leaves its store under `/tmp/interview-demo-*` and says so when it ends.

## 9. postmo: lint an audit draft

```bash
cd ../audit
PYTHONPATH=src python3 -m unittest discover -s tests   # 86 offline tests
PYTHONPATH=src python3 examples/lint_audit.py --text examples/bad-draft.txt \
  --restatement examples/bad-restatement.txt
```

Expect flags like softening and ambivalence-resolved. Postmo holds tensions as parallel sentences; it does not pick a side for you.

## 10. What a pressable field looks like — and the names that must match the code

Read this section before section 11. A pressit run is only as good
as the field you feed it, and the field is your job, not the
engine's. The code checks almost nothing about the field's shape:
`FieldInput` (`ifs/src/pressit/protocol.py`) requires only that the
field be a non-empty string, the mode be one of `standard`,
`systemic`, `stress-test`, `adjudication`, and every evidence item
be a valid `EvidenceItem` with a tag from the taxonomy. Everything
below is a discipline you apply by hand, before you spend a model
call — there is no shipped pre-press shape gate yet, and this
tutorial does not pretend there is one.

### A pressable field

A field is pressable when it has all three:

1. **A falsifiable claim.** Some sentence in the field could be
   wrong, and you could say what would show it wrong. "Restarting
   the router always fixes the connection." is falsifiable — one
   restart that does not fix the connection breaks it.
2. **At least two positions.** Two genuinely different takes must
   be available — two explanations, two decisions, two readings.
   The engine builds 2–3 Takes and forces them into conflict; with
   one position there is nothing to collide, and the run
   manufactures a second one.
3. **No dangling fragments.** Every sentence is complete and
   belongs to a position. A clause torn out of its sentence is not
   a position, it is noise the model will try to defend.

A field that fails any of the three is thin input. Stop with a
reason **before** any model call — write the reason down, fix the
field, and only then run. Do not let the pipeline fail three gates
downstream on input you could have caught in ten seconds.

Thin input is not hypothetical. A real run over journal entries
(2026-11-26) fed the adapter clause fragments of a single "but"
sentence as the press field: 45 / 80 / 29 words, zero evidence
items, no falsifiable claim, one mangled fragment — "The house
stayed standing, not." The run correctly recorded
`stopped-no-press`. Retrying that leg as-is would fail again at a
different gate. The stop was the right outcome; the field was the
problem.

### Evidence is validated but never sent

This is the easiest thing in the whole tutorial to get wrong, so
here it is plainly: **your evidence list never reaches the model.**
`build_user_message` (`ifs/src/pressit/engine.py`) sends exactly
three things — the overlay flag, the prior artifact if any, and the
field text. Evidence items are validated by `FieldInput` (an
unknown tag raises `ProtocolError`) and then used by nobody in the
prompt. If the model is to use a fact, write that fact into the
field text yourself. Any example that implies evidence flows into
the prompt is wrong.

### Names that must match the code

Summaries drift; the code does not. Every name below was read from
the source file named, on 2026-12-08. If a summary tells you a
different name, the summary is wrong.

- **Key classification** (`ifs/src/pressit/protocol.py`,
  `KEY_CLASSIFICATIONS`): exactly `ESTABLISHED`, `STRONGLY
  INFERRED`, `PLAUSIBLE`, `SPECULATIVE`, `UNRESOLVED`. The
  validator rejects anything else with `ProtocolError: Bad Key
  classification`. `INFERENCE` is **not** a Key classification —
  it is an evidence tag (below). A real run produced a Key
  classified `INFERENCE` and the validator refused it; that refusal
  is the check working.
- **Evidence tags** (`ifs/src/pressit/evidence.py`, `TAXONOMY`):
  `FACT`, `OBSERVATION`, `CLAIM`, `INFERENCE`, `ASSUMPTION`,
  `HYPOTHESIS`, `REQUIREMENT`, `CONSTRAINT`, `DEPENDENCY`,
  `UNKNOWN` — plus `OBFUSCATION`, which is overlay-only and
  raises unless the evasion-probe overlay is on. A tag is a claim
  about what kind of thing an input is; a classification is a
  verdict on a Key. Do not mix them.
- **Confidence**: `HIGH`, `MODERATE`, `LOW` — and only those.
- **Takes and Keys**: 2–3 Takes (ids `A`, `B`, `C`, in order),
  3–5 Keys. Fewer, stronger.
- **metacog triggers** (`metacog/src/metacog/triggers.py`,
  `TRIGGERS`): exactly `stakes`,
  `confidence-without-evidence`, `contradiction-present`,
  `premature-convergence`, `explicit-invocation`. An unknown
  trigger raises `TriggerError`. **`falsifier-present` is not a
  trigger** — a summary once told Ryan it was, and the records
  were right and the summary wrong. The pressit-to-metacog adapter
  (`adapters/pressit_to_metacog.py`) passes the falsifier as the
  trigger it actually trips, `contradiction-present`, and records
  the falsifier text verbatim in the chain log — it is the credible
  counter-take, so it is never passed as evidence.
- **Adapter confidence mapping** (same file, frozen):
  `HIGH` → 85, `MODERATE` → 60, `LOW` → 35. A Key's conclusion
  goes to metacog verbatim as the Key statement; its reasoning is
  `Classification: <classification>. Vulnerability:
  <vulnerability>.` — nothing else.

## 11. pressit and metacog last: these two need a model

Both are engines that run on a model following a protocol prompt. Their tests run offline (pressit passes with no path at all; metacog needs `PYTHONPATH=src`), but a real run needs a backend, and the docs' only line is "a model to run the engine on." Concretely:

- **pressit:** install and start Ollama and pass `--ollama <model>`, or export `OPENROUTER_MODEL` and `OPENROUTER_API_KEY`. With neither, `run_local.py` stops with `No backend selected.` — that message is the whole story, not a bug.
- **metacog:** with no backend it uses a stub. A conclusion under 40 words fails the stub's steelman check on purpose (`RUN FAILED: countermodel failed the steelman check (weak): too-short`). Use at least 40 words, with named premises, evidence, or mechanism. A RUN FAILED line from that check is the check working, not a crash.

```bash
cd ../ifs
python3 -m unittest discover -s tests   # 64 offline tests, no path needed
cd ../metacog
PYTHONPATH=src python3 -m unittest discover -s tests   # 55 offline tests
```

Before you spend a model call on pressit, run the evasion
pre-scan — it needs no key, no backend, and no model call, and it
is the same deterministic check the engine runs first on every
run:

```bash
python3 -c "from pressit import scan_evasion_cues; print(scan_evasion_cues('Restarting the router always fixes the connection.'))"
# []
python3 -c "from pressit import scan_evasion_cues; print(scan_evasion_cues('Mistakes were made, but it was not my fault.'))"
# ['not my fault', 'was not my fault', 'mistakes were made']
```

`scan_evasion_cues` (`ifs/src/pressit/overlay.py`) matches the
field against a fixed cue list, case-insensitive substring match,
no side effects. An empty list means no cues, not a clean bill of
health — the list is deliberately narrow. If cues are present and
the overlay is off, `engine.run()` raises `EvasionHalt` and stops
the run until you re-invoke with `acknowledge_evasion=True` —
either turning the overlay on or confirming the false alarm. The
halt itself is recorded in the ledger (`ok=False`,
`error="evasion-halt"`), so the stop is reportable, not silent.
The overlay flag is never auto-engaged.

## 12. Verify like the bar requires — and what you cannot check yet

### The two-seat bar

A claim coming out of these tools counts when **two independent
checks corroborate it and no third check contradicts it**. One
check corroborating is a coin flip, not corroboration. A claim one
check asserts and another contradicts is **held**, with the
disagreement logged — not corroborated, not rejected, held. That
is the bar from the Ostral continuity skill, and it is the
verification standard for this tutorial: apply it to every claim
a tool emits before you feed it onward.

Two worked cases, both runnable offline from the worked-examples
memdate section:

**A claim that passes.** "Regenerating the index with two touched
domains, only one distilled, raises `IndexError`." Seat one: run
it — `regenerate_index(cfg, ["garden", "car"])` with only garden
distilled raises `IndexError: Index needs at least two distilled
domains; found 1 (garden). Distill more domains first.` Seat two:
the check in `memdate/src/memdate/index.py` says the same thing.
Two independent corroborations, no third seat contradicting —
the claim passes, and you may feed it onward.

**A claim that is held.** "The index needs two distilled domains."
Seat one: `regenerate_index(cfg, ["garden"])` with only garden
distilled does not raise at all — the index is left alone and the
skip is recorded. Seat two: the two-domain call above raises.
The two seats disagree on the surface, so the claim as stated is
imprecise, and it is held — not accepted, not thrown away. The
disagreement is logged, and the claim is refined to the passing
form above: the `IndexError` fires when the *touched list* has
two domains but only one is distilled. The refined claim then
passes both seats. That is what "held" means: stop, refine,
re-check — never smooth over the disagreement.

### What you cannot check yet: the missing raw-text record

There is one check the pipeline cannot do yet, and this tutorial
names it instead of pretending otherwise. **The pipeline never
saves raw model text.** `parse_model_json`
(`ifs/src/pressit/engine.py`) extracts the JSON artifact from the
model's reply and the rest of the reply is discarded; the ledger
stores only SHA-256 digests of inputs by design (§1). So no
example in this tutorial — or anywhere in the repo yet — can show
a stranger checking a Key against the model's own words. What you
can check is the record: the artifact JSON, the chain log, the
ledger digests. What you cannot check is the words. Until the
pipeline saves raw model text, treat every Key as a claim about a
record, not a quote from a model — and if an example ever shows
you a model's words next to a Key, ask where the words came from,
because the pipeline did not save them.

## Troubleshooting

| You see | It means | Do this |
|---|---|---|
| `ModuleNotFoundError: No module named 'flashy'` (or `'metacog'`) | The test line needs the package on the path | Add `PYTHONPATH=src` before the test command |
| `No backend selected.` | pressit has no model to run on | Install/start Ollama (`--ollama <model>`) or export `OPENROUTER_MODEL` + `OPENROUTER_API_KEY` |
| `RUN FAILED: ... too-short: N words (minimum 40)` | metacog's stub steelman check, working as designed | Use at least 40 words with named premises/evidence |
| `REJECTED` (first violation RULE 6) on a blank template | Placeholders aren't observable checks | Lint `examples/fixed-runbook.md` first to see a PASS, then fill the template in |
| `cd pressit` / `cd fairit` / `cd postmo` fails | Those are package names, not directories | Use `ifs`, `probe-forge`, `audit` |
| `InterpretationError` on a memdate capture | The entry reads like interpretation, not capture | Rewrite as a raw record, or pass `force=True` to record the bypass |
| meminqu import errors | memdate isn't on the path | Use `PYTHONPATH=../memdate/src:src` |
| `EvasionHalt` / `Evasion pre-scan found cues` | The field carries evasion cues and the overlay is off | Re-invoke with `acknowledge_evasion=True`, overlay on or false alarm confirmed |
| `ProtocolError: Bad Key classification` | A Key carries a classification outside the five-name enum (§10) | Fix the classification — `INFERENCE` is an evidence tag, not a Key classification |
| `TriggerError: Unknown trigger(s)` | A trigger name is not one of the five in §10 | Fix the name — `falsifier-present` is not a trigger; the adapter uses `contradiction-present` |
| A run leaves no record in `/tmp/ff-tutorial-ledger` | The ledger override is not set in this shell | `export FRONTFACE_LEDGER_DIR=/tmp/ff-tutorial-ledger` before running anything (§1) |

Done. You have now run six tools end to end, tested all eight, seen a PASS and a REJECTED, and hit every first-hour wall on purpose instead of by accident. (pressit and metacog were tested only — their real runs need a model backend, section 11.) You have also set up the harness first, learned what a pressable field looks like, learned which names must match the code, verified a claim under the two-seat bar, and been told plainly what you cannot check yet. That last part is not a gap in the tutorial — it is the tutorial telling the truth about the pipeline.
