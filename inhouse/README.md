# In-house layer-loading backend

AirLLM's idea, built here instead of imported: load a big model one
layer at a time (llama.cpp memory-maps the GGUF and pages layers in)
and run it slowly on a small machine, instead of paying a hosted
model or pretending the machine is bigger than it is.

Useful first, not a demo. A call that finishes late and valid beats
a call that times out and dies.

## Model

Ryan's own Heretic — Qwen3-4B abliterated, the competence baseline.
File already on disk, never downloaded by this package:

`~/workspace/your_files/library-downloads/qwen3-4b-heretic-Q4_K_M.gguf`
(2.4 GB, sha256 `2ff4f196...`)

## Measured limits (this VM, 2026-11-22)

- 7.7 GB RAM, ~0.5–1.2 GB free, 1.0 GB swap, 1.5 shared CPUs.
- Heretic generates at **~1.8–2.6 tok/s** here (S20: 9.4 tok/s).
- Pressit: ~1296 prompt tokens + ~695 completion tokens, **~386 s**.
- Metacog: ~727 prompt tokens + ~300 completion tokens, **~113–127 s**.
- The old backends timed out at 120 s (OpenRouter) / 300 s (Ollama).
  This backend never times out under an hour; the queue owns the wait.

## The two things that make it work

1. **`/no_think` kills Qwen3 thinking.** On this server build,
   `enable_thinking: false` does NOT stop it: a probe without the
   prefix burned all 60 tokens thinking and returned empty content.
   With the `/no_think` prefix (the Qwen3 chat template honours it,
   and the phone harness relies on it): 7 tokens, 0 reasoning chars,
   content `"Hello!"`. Measured in `runs/think-probe.json`.
   A stray fragment can still leak (one smoke run: 22 reasoning
   chars) — it does not burn the budget.
2. **The steelman cue.** Metacog's steelman check is mechanical: it
   requires the countermodel to literally contain "premise",
   "evidence", "mechanism", and contrast words ("instead",
   "rather") — while Step 4 of the same protocol forbids "however"
   / "but". A 4B model following Step 2 in prose never uses the
   literal words, so it failed the check twice. The backend
   restates Step 2 in the checker's own vocabulary, and restates
   Step 3 ("collide ONLY load-bearing assumptions, copy the text
   exactly"). Same class as `/no_think`: a backend adaptation, not
   an engine change. Caveat, recorded not hidden: the check is
   mechanical, so a model can fill the shape with invented
   specifics — seen once ("maintenance logs show delays on three
   occasions", invented). Pressit's keys have the same exposure
   (bare "FACT" tags, "vulnerability: None").

## What it is

- `layerload.py` — `HereticServer` (owns one llama-server process,
  port 18080, context 2048, 4 threads), `LayerLoadBackend`
  (`complete(system, user)`, same shape as the other backends),
  `JobQueue` (single-worker async queue, jobs persisted as JSON
  under `inhouse/runs/`), `extract_json` / `strip_thinking`.
- `cli.py` — `serve` (HTTP queue on 127.0.0.1:18081: POST /jobs,
  GET /jobs/<id>), `smoke`, `run-pressit`, `run-metacog`.
- `tests/test_layerload.py` — 17 unit tests, no model needed.
- `tests/test_live.py` — smoke / pressit / metacog against real
  Heretic, gated behind `INHOUSE_LIVE=1` (each call takes minutes).

## Use

```bash
# Start the server + queue (Heretic loads in ~60 s):
python3 -m inhouse.cli serve
# In another shell, submit a call (returns a job id at once):
curl -s -X POST http://127.0.0.1:18081/jobs \
  -H 'Content-Type: application/json' \
  -d '{"tool": "pressit", "input_file": "ollama-field.txt"}'
# Poll until done (short polls never kill the slow call):
curl -s http://127.0.0.1:18081/jobs/<job_id>

# Or run one call in the foreground queue (it waits for you):
python3 -m inhouse.cli run-pressit ollama-field.txt
python3 -m inhouse.cli run-metacog ollama-reasoning.txt

# Same backend from the example runners:
python3 ifs/examples/run_local.py field.txt --inhouse
python3 metacog/examples/run_local.py reasoning.txt --inhouse
```

Stop the server when done — the model holds ~2.5 GB of RAM:

```bash
# kill the llama-server on 18080 (and the serve process, if running)
```

## What it is not

- Not fast. ~6 minutes for pressit, ~2 for metacog. Interactive
  use wants the S20 (9.4 tok/s) or a machine with headroom.
- Not a fix for the VM. The VM is not the machine to run Heretic
  on; this service makes the VM usable anyway, slowly.
- Not a model download. No model is ever pulled by this package.
  (Ollama itself was reinstalled 2026-11-22 after a VM wipe took
  the binary; its bundled llama-server is what serves Heretic.)
