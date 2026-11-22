# INTEROP.md — frontface interop contract, v1 (internal)

Status: **internal chain format, v1, subject to change.** This is not a
public API and carries no stability promise. Do not advertise it as one,
do not publish it as one. The eight tools are stdlib-only, offline, and
self-contained; nothing in this document adds a shared dependency.

Date: 2026-11-22. Built as build-queue steps 0–3 (version drift,
this spec, vendored `to_envelope()` in fairit + pressit, one
fairit → pressit demo chain on the stub backend). Source plan:
`~/workspace/goals/frontface-webapp/files/frontface-all-control-plan-part2.md`
§1 (envelope spec v1) and §7 (interop), §5 (build queue).

## The problem, stated once

The eight tools do not talk to each other. There is no shared protocol,
no common record format, no adapter layer, no runtime. Each tool is an
island. The one exception is meminqu reading memdate stores, a one-way
import, not an interop layer. This document is the contract that lets
them talk, without breaking the self-contained-packages rule.

## Decision (frozen): vendored envelope, not a shared module

Ember's vendored envelope wins. GPT's proposed shared
`frontface/common.py` is **not** adopted: a relative import from a ninth
module fails when a package is installed alone from PyPI, which is how
the packages are actually distributed. The envelope helper
(`to_envelope()`) is vendored per tool, following the `ledger.py`
pattern — a copy in each package, no shared import, no new dependency.

What is kept from GPT's proposal: per-package thin adapter functions
with save/read verbs are the *spelling* of `to_envelope()` inside each
vendored copy.

Re-vendor note (the `ledger.py` gap, stated honestly): `ledger.py`
cites a `vendor.sh` that does not exist in this repo. The same gap
applies to `envelope.py`. Until a re-vendor script exists, the rule is:
the shared core of every `envelope.py` copy (canonical JSON, digest,
id computation, verification, file writing) must stay byte-identical
across copies; verify with `diff` before any release. A copy that
drifts is a bug.

## 1. Envelope v1

One envelope per tool run. A JSON object written to a run directory
(§1.8). It wraps the tool's existing artifact without changing the
artifact, and it is the only thing adapters are allowed to read
mechanically.

### 1.1 Field table

| Field | Type | Required | Meaning and rules |
|---|---|---|---|
| `v` | int | yes | Envelope format version. `1`. A reader must reject (not guess at) any `v` it does not know. |
| `id` | string, 64 hex chars | yes | Envelope identity. Full SHA-256 hex, computed by §1.2. Never truncated. |
| `ts` | string | yes | Timestamp of the run, ISO 8601 with UTC offset, exactly the format `ledger.py` writes: `datetime.now(timezone.utc).isoformat()`, e.g. `2026-11-22T12:00:00+00:00`. No `Z`, no naive local time. |
| `source` | string | yes | The tool that produced this envelope: one of `pressit`, `metacog`, `flashy`, `memdate`, `meminqu`, `fairit`, `postmo`, `proofit`. Must equal the `tool` argument the ledger was constructed with, so envelopes and ledger lines join. |
| `kind` | string | yes | What kind of artifact this is, per-tool vocabulary in §1.5. A consumer must reject an unknown `kind` for a known `source`. |
| `tool_version` | string | yes | The producing package's `__version__` at run time, read from code (the same lazy resolution `Ledger.version` uses). Never hardcoded. |
| `run_id` | string, UUID hex with hyphens | yes | Chain identity. One UUID per chain, generated once by the chain runner (`uuid.uuid4()`), shared unchanged across every step of that chain. A standalone single-tool run generates its own `run_id`. |
| `input_digest` | string, 64 hex chars | yes | SHA-256 of the tool's input, canonicalized per §1.3. The only trace of the input in the envelope. The envelope never contains input text. |
| `summary` | object | yes | Small typed counts/verdicts per §1.5. The only part another tool may read mechanically (besides `source`, `kind`, `run_id`, `prior`, `next`). Keys are fixed per `kind`; unknown keys are ignored by readers, never trusted. |
| `backend` | object or `null` | yes for engine tools (`pressit`, `metacog`); `null` for the other six | `{"name": "stub" \| "ollama" \| "openrouter", "model": <string or null>, "stub": <bool>}`. See §1.6. |
| `artifact_markdown` | string | yes | The tool's own rendered artifact (Markdown), byte-identical to what the tool prints today. The envelope does not re-render, summarise, or reformat it. |
| `artifact_path` | string or `null` | yes | Filesystem path of the artifact when run locally, else `null`. In the browser panel this is always `null`. |
| `prior` | object or `null` | yes | The previous envelope in this chain, or `null` for the first step: `{"tool": <source>, "run_id": <same run_id>, "envelope_id": <id of the prior envelope>}`. `prior.run_id` must equal this envelope's `run_id`; a mismatch is a corrupt chain and the runner must stop. |
| `next` | list of strings | yes | Tools this envelope is *offered* to, e.g. `["pressit"]`. A plan, not a promise: it names the adapters that exist for this `kind`, it does not claim the next step ran. Empty list `[]` when no adapter exists yet. |

### 1.2 Identity and digest rule (exact)

Canonical JSON, everywhere a digest is computed:

```
canonical(x) = json.dumps(x, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
sha256_hex(b) = hashlib.sha256(b).hexdigest()
```

- `input_digest = sha256_hex(canonical(input))` for structured inputs,
  or `sha256_hex(input_text.encode("utf-8"))` for plain-text inputs.
  This is exactly `Ledger.digest()` for text inputs — the same
  function, the same bytes, the same hex. Do not hash the envelope,
  the artifact, or the summary into `input_digest`.
- `id = sha256_hex(canonical({"v": v, "ts": ts, "source": source,
  "kind": kind, "run_id": run_id, "input_digest": input_digest,
  "summary": summary}))`. Full 64 hex characters. Hashing the
  canonical *summary* instead of the *payload* keeps `id` stable when
  the artifact rendering changes cosmetically, and the input is
  represented by `input_digest`, so raw input is never an ingredient
  of `id`.
- A reader verifies an envelope by recomputing `id` from its fields
  and comparing. A mismatch means the envelope was edited after
  writing; the reader must refuse it, not repair it.

### 1.3 Input canonicalization, per tool

| Tool | `input_digest` is SHA-256 of |
|---|---|
| pressit | The field text, UTF-8 bytes, exactly as passed to `FieldInput` (after `.strip()`; the strip is part of the input — digest the stripped text). Evidence items, mode, and overlay are *not* in the digest; they go in `summary` (`mode`, `overlay`, `evidence_count`). |
| metacog | Canonical JSON of `{"conclusion": ..., "reasoning": ..., "evidence": [...], "stated_confidence": ...}` — the `ReasoningInput` as built. |
| flashy | Canonical JSON of `{"objective": ..., "quality_bar": ..., "scope": [...], "milestones": [...]}` at session creation. Later milestone completions are separate envelopes with their own digests, same `run_id`. |
| memdate | Canonical JSON of `{"command": ..., "domain": ..., "text": ...}` for captures; for distill/index/sweep, the canonical JSON of the command arguments (file paths digested as strings, not read). |
| meminqu | Canonical JSON of `{"domains": [...], "registers": [...], "question": ...}` per answered question. Answers are *not* hashed into the envelope at all — the answer lives in memdate's `raw.md`; the envelope records only that an entry landed. |
| fairit | Canonical JSON of `{"memo": ..., "tensions": [...], "person_states": [[date, who, state], ...], "corrections": [[kind, text], ...], "evidence": {phrase: [supports, refutes], ...}}`. |
| postmo | The draft text, UTF-8 bytes, as passed to `scan_text`. Restatement and typed corrections go in `summary`. |
| proofit | The runbook text, UTF-8 bytes, as passed to `lint_text`. |

### 1.4 Privacy rule (extends the ledger rule, does not weaken it)

The ledger rule is non-negotiable: the ledger NEVER stores raw input
text — digests plus structural summaries only. The envelope inherits
it in two layers:

- **Ledger layer (unchanged):** ledger lines carry `ts`, `tool`,
  `tool_version`, `event`, `summary`, and `input_digest` only.
  Nothing in this document changes `ledger.py`.
- **Envelope layer:** the envelope carries `input_digest`, never input
  text. It *does* carry `artifact_markdown`, which is output text, not
  input text — but an artifact can quote its input (a pressit artifact
  restates the field; a postmo scan report quotes flagged lines). So:
  an envelope is a **local file, never a network payload**. It lives
  in the operator's run directory (§1.8), under the same trust as the
  artifact file itself. It must never be posted, uploaded, or pasted
  into a chat as a matter of routine, and no tool may send an envelope
  anywhere without the operator's explicit act.

### 1.5 `kind` and `summary` vocabulary (per tool)

`summary` keys are fixed per `kind`. A producer must emit exactly
these keys (plus the halt extension in §2.3, where it applies); a
consumer must ignore extras.

| Tool | `kind` | `summary` keys |
|---|---|---|
| pressit | `state-artifact` | `ok` (bool), `takes` (int), `collisions` (int), `keys` (int), `session` (int), `mode` (string), `overlay` (bool), `evidence_count` (int) |
| metacog | `collision-record` | `stand_down` (bool), `triggers` (list), `trigger_findings` (int), `assumptions` (int), `load_bearing` (int), `collisions` (int), `broken` (int), `confidence_before` (int or null), `confidence_after` (int or null), `confidence_delta` (int or null) |
| flashy | `mission-state` | `state` (string), `milestones_done` (int), `milestones_total` (int), `gates_passed` (int), `gates_failed` (int), `drift_flags` (int) |
| memdate | `capture` / `distill` / `index` / `sweep` | `command` (string), `domain` (string), `entries_written` (int), `files_touched` (int) |
| meminqu | `inquiry-capture` | `domain` (string), `register` (string), `entries_written` (int), `skipped` (int) |
| fairit | `audit-brief` | `verdicts` (object, verdict → count), `seeds` (int), `case` (string) |
| postmo | `scan-report` | `softening` (int), `supplied_motive` (int), `verdict_words` (int), `subordinators` (int), `typed_corrections` (int), `restatement_supplied` (bool), `clean` (bool) |
| proofit | `lint-result` | `ok` (bool), `errors` (int), `warnings` (int), `waived` (int), `strict` (bool) |

Exit vocabulary for chains (shared): `ok`, `stand-down`,
`halted` (pressit `EvasionHalt`), `rejected` (proofit),
`insufficient-evidence` (fairit verdict), `failed`
(backend/normalize error). A chain runner stops on anything except
`ok` and keeps the envelopes written so far.

### 1.6 Stub labelling (exact)

Engine envelopes (`pressit`, `metacog`) carry `backend` as an object;
the other six carry `backend: null`.

- Stub: `{"name": "stub", "model": null, "stub": true}`. Panel badge:
  `backend: stub — canned output, not an interrogation`.
- Ollama: `{"name": "ollama", "model": "<model id>", "stub": false}`.
  Badge: `backend: ollama <model> — local, no key, no network beyond localhost`.
- OpenRouter: `{"name": "openrouter", "model": "<model id>", "stub": false}`.
  Badge: `backend: openrouter <model> — your key, sent only to openrouter.ai`.
- The `stub` boolean is redundant with `name` on purpose: a consumer
  checks `stub`, not the name string, so a future backend cannot
  silently pass as real by naming itself cleverly.
- Staff bridge rule (unchanged): `frontface_pressit_run` stays
  stub-only; its envelope must carry `backend.stub: true`.

### 1.7 Ledger compatibility (exact call)

No change to `ledger.py`. The envelope writer (`to_envelope()`,
vendored per tool) does, in order:

1. Run the tool normally; keep its existing return value untouched.
2. Build the envelope object (§1.1) from the run's inputs and outputs.
3. Call `Ledger(<tool>).record(kind, ledger_summary,
   input_text=<original input text or None>)`, where `ledger_summary`
   is the envelope `summary` plus exactly three envelope fields:
   `{"run_id": ..., "envelope_id": ..., "backend": <backend.name or null>}`.
   `event` is the envelope `kind`, so `Ledger.summary()` counts by
   kind and keeps working unchanged.
4. Write the envelope JSON to the run directory (§1.8). If the ledger
   write returns `False` (disabled via `FRONTFACE_NO_LEDGER=1`, or
   I/O error), the envelope is still written and the run still
   succeeds — the ledger must never break the tool it serves. If the
   envelope write fails, the run fails loudly: a chain without its
   receipt is worse than no chain.
5. For tools with no `ledger.py` (memdate, meminqu): step 3 is
   skipped and the envelope's `run_id` is the only join key. Adding a
   vendored `ledger.py` to memdate/meminqu is a separate step, not a
   precondition.

`tool_version` in both the envelope and the ledger line comes from the
same lazy `Ledger.version` resolution.

### 1.8 Storage (run directory)

- Local: `<run_dir>/<YYYY-MM-DD>/<run_id>/step-<n>-<source>-<kind>.json`,
  one file per envelope, plus `chain.json` (the chain spec: ordered
  steps, `run_id`, timestamps, final status). `run_dir` defaults to
  `./frontface-runs/` under the current working directory, overridable
  by `FRONTFACE_RUN_DIR`. Files are append-only in practice: a step
  file is written once, never rewritten; a re-run gets a new `run_id`.
- Browser panel: no run directory exists. The panel holds envelopes in
  page memory and offers "download run as .zip / .jsonl" (one JSON
  object per line, in step order). Nothing is persisted unless the
  operator downloads it.
- `records.jsonl` is the single-file form of the same thing: one
  envelope per line, same objects, same order. The chain runner writes
  both the per-step files and `records.jsonl` in the run directory;
  either form must be readable by the same loader. Do not invent a
  second format for the JSONL form.

## 2. Adapters

Adapters are pure functions: envelope (or brief/report) in, tool
input out, no I/O, no network, no model calls. Each adapter lives in
`adapters/` at the repo root until a tool earns one in its own package.

### 2.1 Adapter A — fairit → pressit (built, step 3)

`adapters/fairit_to_pressit.py`: `fairit_to_pressit(brief) -> FieldInput`.

- Field text = the 2–3 handoff seeds joined with a single space, in
  brief order, nothing added, nothing paraphrased.
- Each held tension becomes one `EvidenceItem`: tag `FACT` only if it
  states a dated, checkable fact (a month name, a calendar date, or a
  dated event in the text); otherwise tag `CLAIM`.
- Each H-obfuscation verdict becomes one `EvidenceItem` with tag
  `OBFUSCATION` *only if* `overlay=True` on the pressit side —
  otherwise the adapter withholds it and records the count in the
  chain log, because `OBFUSCATION` tags are rejected when the overlay
  is off. Mode: `standard`. Overlay: `False` by default; `True` only
  when the operator explicitly turns it on — the overlay is
  human-controlled, never auto-engaged.
- A brief with zero records / zero seeds stops the chain: the adapter
  must not invent a field.

### 2.2 Adapter B — postmo → pressit (planned, step 4)

`adapters/postmo_to_pressit.py`: field text = the held tensions
restated as parallel sentences, one per D1/D2/D4 flag, in the draft's
own words — never the auditor's verdict words. D2 verdict-word hits
→ tag `CLAIM`; D4 supplied-motive flags → tag `UNKNOWN`; D1
subordinators are a *form* finding, noted in the chain log, not
evidence. A draft with zero flags stops the chain with a reason.

### 2.3 Adapter C — pressit → metacog (planned, step 5)

`adapters/pressit_to_metacog.py`: one Key per call.
`conclusion` = the Key statement, verbatim; `reasoning` =
`Classification: <classification>. Vulnerability: <vulnerability>.`;
`evidence` = the Key's evidence list as `<tag> #<n>` items;
`stated_confidence` = HIGH → 85, MODERATE → 60, LOW → 35 (fixed
mapping, frozen here — arbitrary and visible, not hidden in code).
The falsifier is passed as a trigger (`triggers:
["falsifier-present"]`), not as evidence. One envelope per Key; a
stand-down on one Key does not stop the other Keys.

### 2.4 Halt envelopes

When `engine.run()` raises `EvasionHalt`, that is a normal,
reportable outcome, not a crash. The chain runner catches it, writes
a halt envelope (`kind: state-artifact`, `summary.ok: false`,
`summary.halt: "evasion"`, plus the standard `state-artifact`
summary keys with the counts the run never produced set to 0, and
`artifact_markdown` carrying the halt notice and the matched cues),
stops the chain with the envelopes written so far, and reports the
halt. The two honest resolutions are (a) re-invoke with
`acknowledge_evasion=True`, or (b) turn the overlay on — both are
operator decisions, never automatic.

## 3. Chains

- **Chain A — fairit → pressit.** Built (step 3, demo script
  `adapters/run_chain_a.py`, stub backend, canned artifact). Proves
  wiring, not real interrogation.
- **Chain B — postmo → pressit.** Planned (step 4). Halts more often
  than not — audit drafts are full of evasion cues by construction.
- **Chain C — pressit → metacog.** Planned (step 5). Closes the loop:
  pressit's surviving Keys become metacog's `ReasoningInput`. Watch
  the designed 40-word steelman trap: metacog fails short conclusions
  by design; the adapter must include reasoning and evidence in the
  message so the full message clears 40 words.

## 4. What must NOT be claimed as done until it is tested end to end

1. Shared protocol / common record format adopted by all 8 — only
   fairit and pressit produce envelopes in v1; the other six do not.
2. Any workflow orchestration, runtime, or cross-tool automation —
   there is no runtime, only demo scripts and (later) a chain-runner
   script.
3. That a `pressit` stub output is a real run, or that envelope
   presence means tools interoperate semantically — payloads are
   opaque, unvalidated across tools. The stub badge must show wherever
   the result is shown.
4. PyPI / public API stability for the envelope. Envelope v1 is an
   internal format, subject to change.
5. A spec is not interop. A stub chain is a wiring demo, not a real
   interrogation. Live-ness needs a fresh 200 check on the live hosts
   before any public claim.

## 5. Version note

Envelope `tool_version` reads the producing package's `__version__`
at run time. As of build step 0 (2026-11-22), all eight packages
report `1.2.1`, matching every `pyproject.toml`. An envelope that
reports anything else is reporting a real drift, not a spec error.
