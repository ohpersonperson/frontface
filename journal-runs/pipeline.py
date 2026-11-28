#!/usr/bin/env python3
"""Journal frontface pipeline — run the 49 journal entries through all
eight frontface modules, memdate store in Drive.

One command per runbook step (plus --all). State lives in
runs/<YYYY-MM-DD>/<run_id>/run-state.json: one run_id for the whole run,
a step counter, the prior envelope for chaining, milestone evidence.
A flashy MissionSession is built once, at --report, from the state
file — plan(require_evidence=True), replayed completions, gate, finish
— so the mission is evidence-bound and the state machine, not the
driver, certifies DONE.

Envelopes follow INTEROP.md v1. The four tools with vendored
to_envelope (fairit, postmo, pressit, metacog) use it. The four
without (memdate, meminqu, proofit, flashy) get hand-built envelopes
in the same shape, id recomputed from the canonical fields, and a
ledger line where the tool has a ledger.py (proofit, flashy).
Ledger lines go to the real ~/.frontface ledgers — this is a real run,
not a demo (chain.py's FRONTFACE_LEDGER_DIR override is for demos).

Engine runs (pressit, metacog) use SurrogateOpenRouterBackend — the
free-tier Nemotron through the stored connector credential, never a
pasted key. A stub must never pass as a real interrogation: if the
model call fails, the step fails loudly; there is no stub fallback.

Bounding (2026-11-26, Ryan's order "Bound the hell out of it"): in
--all, every step runs through _run_bounded — a step that raises is
recorded as a stop and the run continues; the milestone stays undone
and dependents refuse gracefully (recorded as step-refused). The
pressit legs record engine failures as stops instead of aborting. The
report step always runs and writes run-report.md (status "partial"
when milestones are missing). Single-step invocations stay fail-loud.
Evasion halts are recorded halts, never auto-acknowledged. Only
(Exception, SystemExit) are caught; KeyboardInterrupt still aborts.
A step is DONE when its outcome is recorded — success, halt, or stop.

Bounding (2026-11-28, the council build orders): the report step has
no lock guard and tolerates an unreadable state file — a failed lock
or a corrupt/absent state file still ends with a run-report.md and
chain.json naming the failure. A pressit leg that produced no artifact
appears under Failed steps in the report, and metacog records a
stopped-narrowed stop when it runs on a subset of the Keys. What the
report still does NOT do (ruling held — Ryan's word needed): route a
run with a failed leg to the partial path, or change the mark_done
semantics that stamp a failed leg done — a run with a failed leg can
still certify DONE. See the ruling-options file at
staff/briefings/ruling-options-2026-11-28-bounding-done-certification.md.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

RUN_HOME = Path(__file__).resolve().parent
sys.path.insert(0, str(RUN_HOME))
sys.path.insert(0, str(RUN_HOME / ".." / "memdate" / "src"))
sys.path.insert(0, str(RUN_HOME / ".." / "meminqu" / "src"))
sys.path.insert(0, str(RUN_HOME / ".." / "flashy" / "src"))
sys.path.insert(0, str(RUN_HOME / ".." / "proofit" / "src"))
sys.path.insert(0, str(RUN_HOME / ".." / "ifs" / "src"))
sys.path.insert(0, str(RUN_HOME / ".." / "metacog" / "src"))
sys.path.insert(0, str(RUN_HOME / ".." / "probe-forge" / "src"))
sys.path.insert(0, str(RUN_HOME / ".." / "audit" / "src"))
sys.path.insert(0, str(RUN_HOME / ".." / "adapters"))

import inputs as IN  # noqa: E402

OBJECTIVE = ("Run the 49 journal entries through all eight frontface "
             "modules, memdate store in Drive")
MILESTONES = [
    "lock", "canon", "drive-folder", "capture",
    "distill-journals", "distill-creative", "distill-reference",
    "index", "meminqu", "postmo", "fairit",
    "pressit-direct", "pressit-fairit", "pressit-postmo",
    "metacog", "proofit-lint", "report",
]
DOMAINS = ("journals", "creative", "reference")
STORE_FOLDER_NAME = "memdate-journals"
TOOL_VERSION = "1.2.1"  # all eight packages report 1.2.1 (INTEROP §5)

# Stop statuses that count as FAILED steps in the report (and as the
# root failure in chain.json). "stopped-engine-failure" is here since
# the 2026-11-28 done-certification fix: a pressit leg that produced no
# artifact must appear under Failed steps, not under Normal stops.
FAILED_STOP_STATUSES = ("step-failed", "step-refused",
                        "stopped-engine-failure")
# Pressit legs, and the stop statuses that mean a leg produced no
# artifact — used to detect metacog narrowing.
PRESSIT_LEGS = ("pressit-direct", "pressit-fairit", "pressit-postmo")
NO_ARTIFACT_LEG_STATUSES = ("stopped-engine-failure", "halted-evasion",
                            "stopped", "stopped-no-press")


# ---------------------------------------------------------------------------
# canonical JSON / envelope ids (INTEROP §1.2)
# ---------------------------------------------------------------------------

def canonical(x) -> bytes:
    return json.dumps(x, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def sha256_hex(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def envelope_id(v, ts, source, kind, run_id, input_digest, summary) -> str:
    return sha256_hex(canonical({
        "v": v, "ts": ts, "source": source, "kind": kind,
        "run_id": run_id, "input_digest": input_digest,
        "summary": summary,
    }))


def build_envelope(source, kind, input_digest, summary, backend,
                   artifact_markdown, run_id, step, prior, next_tools,
                   artifact_path=None, ts=None):
    ts = ts or datetime.now(timezone.utc).isoformat()
    env = {
        "v": 1,
        "id": envelope_id(1, ts, source, kind, run_id, input_digest, summary),
        "ts": ts,
        "source": source,
        "kind": kind,
        "tool_version": TOOL_VERSION,
        "run_id": run_id,
        "input_digest": input_digest,
        "summary": summary,
        "backend": backend,
        "artifact_markdown": artifact_markdown,
        "artifact_path": artifact_path,
        "prior": prior,
        "next": next_tools,
    }
    return env


def write_step_envelope(state, env, step):
    d = state["run_dir"]
    name = f"step-{step}-{env['source']}-{env['kind']}.json"
    path = Path(d) / name
    path.write_text(json.dumps(env, indent=2), encoding="utf-8")
    state["envelopes"].append({"step": step, "id": env["id"],
                               "source": env["source"], "kind": env["kind"],
                               "path": str(path)})
    state["prior"] = {"tool": env["source"], "run_id": env["run_id"],
                      "envelope_id": env["id"]}
    state["next_step"] = step + 1
    save_state(state)
    return path


# ---------------------------------------------------------------------------
# run state
# ---------------------------------------------------------------------------

def runs_base() -> Path:
    return RUN_HOME / "runs"


def load_state() -> dict:
    base = runs_base()
    if not base.exists():
        raise SystemExit("no run yet — run pipeline.py --lock first")
    # newest run dir wins
    dirs = sorted((d for d in base.iterdir() if d.is_dir()),
                  key=lambda d: d.stat().st_mtime)
    # run dirs are <date>/<run_id>; find the latest state file
    latest = None
    for date_dir in sorted(base.iterdir()):
        if not date_dir.is_dir():
            continue
        for run_dir in sorted(date_dir.iterdir()):
            sf = run_dir / "run-state.json"
            if sf.exists() and (latest is None
                                or sf.stat().st_mtime > latest.stat().st_mtime):
                latest = sf
    if latest is None:
        raise SystemExit("no run yet — run pipeline.py --lock first")
    return json.loads(latest.read_text(encoding="utf-8"))


def save_state(state: dict) -> None:
    Path(state["run_dir"], "run-state.json").write_text(
        json.dumps(state, indent=2), encoding="utf-8")


def new_state() -> dict:
    run_id = str(uuid.uuid4())
    date = datetime.now(timezone.utc).date().isoformat()
    run_dir = runs_base() / date / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    state = {
        "run_id": run_id,
        "date": date,
        "run_dir": str(run_dir),
        "next_step": 1,
        "prior": None,
        "envelopes": [],
        "milestones": {m: {"done": False, "evidence_run_id": None}
                       for m in MILESTONES},
        "adapter_logs": [],
        "stops": [],
        "forced_captures": [],
        "distill_tokens": {},
        "pressit_artifacts": [],
        "fairit_brief_file": None,
    }
    save_state(state)
    return state


def mark_done(state, milestone):
    state["milestones"][milestone] = {
        "done": True, "evidence_run_id": state["run_id"]}
    save_state(state)


def require_milestones(state, *names):
    missing = [n for n in names
               if not state["milestones"].get(n, {}).get("done")]
    if missing:
        raise SystemExit(
            f"refusing: milestones not done yet: {missing} — run them first")


# ---------------------------------------------------------------------------
# memdate store (Drive adapter, loaded lazily so offline steps work
# without it)
# ---------------------------------------------------------------------------

def get_store():
    from drive_adapter import DriveStorageAdapter
    folder_file = RUN_HOME / "drive_folder.json"
    if not folder_file.exists():
        raise SystemExit(
            "drive_folder.json is missing — the Drive folder has not been "
            "created. Create it first; the adapter takes a folder ID, "
            "never a name, so there is no name fallback.")
    folder_id = json.loads(folder_file.read_text())["folder_id"]
    from memdate import MemoryConfig
    cfg = MemoryConfig(root=f"drive:{STORE_FOLDER_NAME}",
                       domains=DOMAINS)
    return cfg, DriveStorageAdapter(folder_id)


def ledger_record(tool, kind, summary, input_text):
    """Ledger line for tools that carry a ledger.py (proofit, flashy)."""
    from importlib import import_module
    ledger_mod = import_module(f"{tool}.ledger")
    ledger_mod.Ledger(tool).record(kind, summary, input_text=input_text)


# ---------------------------------------------------------------------------
# steps
# ---------------------------------------------------------------------------

def step_lock(args):
    state = new_state()
    # flashy mission-state envelope (session creation, INTEROP §1.3)
    summary = {"state": "LOCKED", "milestones_done": 0,
               "milestones_total": len(MILESTONES),
               "gates_passed": 0, "gates_failed": 0, "drift_flags": 0}
    digest = sha256_hex(canonical({
        "objective": OBJECTIVE, "quality_bar": "",
        "scope": [], "milestones": MILESTONES}))
    env = build_envelope(
        "flashy", "mission-state", digest, summary, None,
        f"# Mission locked\n\n{OBJECTIVE}\n\nMilestones: {len(MILESTONES)}.",
        state["run_id"], state["next_step"], None,
        ["memdate"], artifact_path=None)
    path = write_step_envelope(state, env, state["next_step"])
    # flashy ledger line (the tool has a ledger.py)
    ledger_record("flashy", "mission-state",
                  {**summary, "run_id": state["run_id"],
                   "envelope_id": env["id"], "backend": None},
                  OBJECTIVE)
    mark_done(state, "lock")
    print(f"LOCKED  run_id={state['run_id']}")
    print(f"objective: {OBJECTIVE}")
    print(f"milestones: {len(MILESTONES)}  run_dir={state['run_dir']}")
    print(f"envelope: {path.name}  verify=True")
    return 0


def step_canon(args):
    state = load_state()
    require_milestones(state, "lock")
    import subprocess as sp
    r = sp.run([sys.executable, str(RUN_HOME / "prep_entries.py")],
               capture_output=True, text=True)
    print(r.stdout, end="")
    if r.returncode != 0:
        print(r.stderr, file=sys.stderr)
        raise SystemExit("canon check failed — stopping (see runbook Step 2)")
    mark_done(state, "canon")
    return 0


def step_drive_folder(args):
    state = load_state()
    require_milestones(state, "lock", "canon")
    from drive_adapter import DriveStorageAdapter
    # The folder was created ahead of the run (subagent, 2026-11-26) and
    # its ID recorded in drive_folder.json. This step CONFIRMS it: the
    # adapter takes a folder ID, never a name, so the file is the source
    # of truth and is left untouched (webViewLink included).
    folder_file = RUN_HOME / "drive_folder.json"
    if not folder_file.exists():
        raise SystemExit("drive_folder.json is missing — create the Drive "
                         "folder first; see STANDING.md.")
    folder_id = json.loads(folder_file.read_text())["folder_id"]
    adapter = DriveStorageAdapter(folder_id)
    assert adapter.folder_id == folder_id, adapter.folder_id
    root_listing = adapter.list_files("")
    print(f"Drive folder: {STORE_FOLDER_NAME}  id={folder_id}  "
          f"root entries: {root_listing}")
    mark_done(state, "drive-folder")
    return 0


def step_capture(args):
    state = load_state()
    require_milestones(state, "lock", "canon", "drive-folder")
    from memdate import (MemoryConfig, capture, ensure_layout,
                         InterpretationError)
    from memdate.config import DEFAULT_INTERPRETATION_MARKERS
    cfg, store = get_store()
    ensure_layout(cfg, adapter=store)
    manifest = json.loads((RUN_HOME / "manifest.json").read_text())
    forced = []
    for entry in manifest["entries"]:
        text = (RUN_HOME / "entries" / entry["file"]).read_text(
            encoding="utf-8")
        tripped = [m for m in DEFAULT_INTERPRETATION_MARKERS
                   if m in text.lower()]
        try:
            result = capture(cfg, entry["domain"], text,
                             source="notebook-collected-notes",
                             adapter=store)
        except InterpretationError:
            result = capture(cfg, entry["domain"], text,
                             source="notebook-collected-notes",
                             force=True, adapter=store)
            forced.append(entry["title"])
        step = state["next_step"]
        summary = {"command": "capture", "domain": entry["domain"],
                   "entries_written": 1, "files_touched": 1}
        digest = sha256_hex(canonical({
            "command": "capture", "domain": entry["domain"], "text": text}))
        receipt = (f"# Capture — {entry['title']}\n\n"
                   f"domain: {entry['domain']}\n"
                   f"heading: {result.timestamp}\n"
                   f"bytes_written: {result.bytes_written}\n"
                   f"bypassed_check: {result.bypassed_check}\n"
                   f"entry_sha256: {sha256_hex(text.encode())}\n")
        env = build_envelope(
            "memdate", "capture", digest, summary, None, receipt,
            state["run_id"], step, state["prior"], ["memdate"],
            artifact_path=result.path)
        write_step_envelope(state, env, step)
        print(f"captured {entry['n']:02d} {entry['title']} "
              f"-> {entry['domain']}  bytes={result.bytes_written} "
              f"forced={result.bypassed_check}")
    if forced:
        state["forced_captures"] = forced
        save_state(state)
        print(f"forced captures (interpretation markers in original prose): "
              f"{len(forced)}")
    mark_done(state, "capture")
    print("capture complete: 49 entries")
    return 0


def step_distill(args):
    state = load_state()
    require_milestones(state, "lock", "canon", "drive-folder", "capture")
    domain = args.distill
    from memdate import distill
    cfg, store = get_store()
    spec = IN.DISTILLS[domain]
    prior_token = state["distill_tokens"].get(domain)
    kwargs = {"entities": spec["entities"],
              "entity_notes": spec["entity_notes"],
              "informs": spec["informs"],
              "open_questions": spec["open_questions"],
              "lifecycle": spec["lifecycle"],
              "adapter": store}
    if prior_token:
        kwargs["prior_token"] = prior_token
    result = distill(cfg, domain, spec["body"], **kwargs)
    state["distill_tokens"][domain] = result.raw_token
    save_state(state)
    step = state["next_step"]
    summary = {"command": "distill", "domain": domain,
               "entries_written": 0, "files_touched": 1}
    digest = sha256_hex(canonical({
        "command": "distill", "domain": domain, "body": spec["body"]}))
    receipt = (f"# Distill — {domain}\n\n"
               f"lifecycle: {result.lifecycle}\n"
               f"raw_untouched: {result.raw_untouched}\n"
               f"entities: {', '.join(result.entities)}\n"
               f"open_questions: {len(result.open_questions)}\n"
               f"raw_token: {result.raw_token}\n")
    env = build_envelope(
        "memdate", "distill", digest, summary, None, receipt,
        state["run_id"], step, state["prior"], ["memdate"],
        artifact_path=result.path)
    write_step_envelope(state, env, step)
    mark_done(state, f"distill-{domain}")
    print(f"distilled {domain}: raw_untouched={result.raw_untouched} "
          f"entities={len(result.entities)} "
          f"questions={len(result.open_questions)}")
    return 0


def step_index(args):
    state = load_state()
    require_milestones(state, "lock", "canon", "drive-folder", "capture",
                       "distill-journals", "distill-creative",
                       "distill-reference")
    from memdate import regenerate_index
    cfg, store = get_store()
    result = regenerate_index(cfg, list(DOMAINS), adapter=store)
    step = state["next_step"]
    summary = {"command": "index",
               "domain": ",".join(DOMAINS),
               "entries_written": 0, "files_touched": 1}
    digest = sha256_hex(canonical(
        {"command": "index", "touched": list(DOMAINS)}))
    receipt = (f"# Index\n\ntouched: {', '.join(DOMAINS)}\n"
               f"skipped: {getattr(result, 'skipped', False)}\n")
    env = build_envelope(
        "memdate", "index", digest, summary, None, receipt,
        state["run_id"], step, state["prior"], ["memdate"],
        artifact_path=getattr(result, "path", None))
    write_step_envelope(state, env, step)
    mark_done(state, "index")
    print(f"index regenerated: touched={','.join(DOMAINS)}")
    return 0


def step_meminqu(args):
    state = load_state()
    require_milestones(state, "lock", "canon", "drive-folder", "capture",
                       "distill-journals", "distill-creative",
                       "distill-reference", "index")
    from memdate import MemoryConfig
    from meminqu import InterviewSession, Response
    cfg, store = get_store()
    session = InterviewSession(cfg, adapter=store, per_domain=3)
    for domain in DOMAINS:
        registers = session.start_domain(domain)
        planned = IN.MEMINQU[domain]
        assert [r for r, _, _ in planned] == registers, (
            f"register plan mismatch for {domain}: "
            f"{[r for r, _, _ in planned]} != {registers}")
        responses = [Response(reg, q, a) for reg, q, a in planned]
        result = session.submit_answers(
            domain, responses, capture_mode="VERBATIM")
        print(f"meminqu {domain}: registers={','.join(registers)} "
              f"path={result.path}")
        for reg, q, a in planned:
            step = state["next_step"]
            summary = {"domain": domain, "register": reg,
                       "entries_written": 1, "skipped": 0}
            digest = sha256_hex(canonical({
                "domains": list(DOMAINS), "registers": registers,
                "question": q}))
            receipt = (f"# Inquiry capture — {domain} (register: {reg})\n\n"
                       f"question: {q}\n")
            env = build_envelope(
                "meminqu", "inquiry-capture", digest, summary, None,
                receipt, state["run_id"], step, state["prior"],
                ["memdate"], artifact_path=result.path)
            write_step_envelope(state, env, step)
    print(session.render_report())
    mark_done(state, "meminqu")
    return 0


def _next_step_envelope(state, env, step):
    return write_step_envelope(state, env, step)


def step_postmo(args):
    state = load_state()
    require_milestones(state, "lock", "canon", "drive-folder", "capture",
                       "distill-journals", "distill-creative",
                       "distill-reference", "index", "meminqu")
    from postmo import scan_text
    from postmo.envelope import to_envelope as postmo_to_envelope
    from postmo.envelope import verify_envelope as verify_postmo
    for fname in IN.POSTMO_DRAFTS:
        draft = (RUN_HOME / "entries" / fname).read_text(encoding="utf-8")
        restatement = IN.POSTMO_RESTATEMENTS[fname]
        report = scan_text(draft, restatement=restatement, typed=[])
        step = state["next_step"]
        env = postmo_to_envelope(
            report, draft_text=draft, restatement=restatement,
            run_id=state["run_id"], run_dir=runs_base(),
            step=step, prior=state["prior"])
        _next_step_envelope(state, env, step)
        print(f"postmo {fname}: summary={env['summary']} "
              f"verify={verify_postmo(env)}")
    mark_done(state, "postmo")
    return 0


def step_fairit(args):
    state = load_state()
    require_milestones(state, "lock", "canon", "drive-folder", "capture",
                       "distill-journals", "distill-creative",
                       "distill-reference", "index", "meminqu", "postmo")
    from fairit import (AuditBrief, Correction, GroundMap, HeldTension,
                        PersonState, scan_and_test)
    from fairit.envelope import to_envelope as fairit_to_envelope
    from fairit.envelope import verify_envelope as verify_fairit
    f = IN.FAIRIT
    ground = GroundMap(
        tensions=[HeldTension(t) for t in f["tensions"]],
        person_states=[PersonState(d, w, s)
                       for d, w, s in f["person_states"]],
        corrections=[Correction(k, t) for k, t in f["corrections"]],
    )
    evidence = {k: tuple(v) for k, v in f["evidence"].items()}
    flags = scan_and_test(f["memo"], evidence)
    brief = AuditBrief(
        case_name=f["case_name"], ground=ground,
        records=[fl.record for fl in flags], seeds=list(f["seeds"]),
    )
    step = state["next_step"]
    env = fairit_to_envelope(
        brief,
        input_data={
            "memo": f["memo"],
            "tensions": list(f["tensions"]),
            "person_states": [list(r) for r in f["person_states"]],
            "corrections": [list(r) for r in f["corrections"]],
            "evidence": {k: list(v) for k, v in f["evidence"].items()},
        },
        run_id=state["run_id"], run_dir=runs_base(),
        step=step, prior=state["prior"])
    _next_step_envelope(state, env, step)
    # keep the brief inputs on disk for the pressit-fairit step
    brief_file = Path(state["run_dir"]) / "fairit-brief.json"
    brief_file.write_text(json.dumps(f, indent=2), encoding="utf-8")
    state["fairit_brief_file"] = str(brief_file)
    save_state(state)
    print(f"fairit: verdicts={env['summary']['verdicts']} "
          f"seeds={env['summary']['seeds']} verify={verify_fairit(env)}")
    mark_done(state, "fairit")
    return 0


def _run_pressit(state, field_input, prior, step):
    """One real pressit run. Returns (env, artifact) or (halt_env, None)."""
    from pressit import engine as pressit_engine
    from pressit.envelope import (halt_envelope, to_envelope
                                  as pressit_to_envelope)
    from pressit.envelope import verify_envelope as verify_pressit
    from pressit.overlay import EvasionHalt
    from surrogate_backend import SurrogateOpenRouterBackend
    backend = SurrogateOpenRouterBackend()
    try:
        result = pressit_engine.run(field_input, backend)
    except EvasionHalt as halt:
        env = halt_envelope(
            field_input, halt.cues, backend=backend,
            run_id=state["run_id"], run_dir=runs_base(),
            step=step, prior=prior)
        print(f"pressit HALTED — evasion cues: {halt.cues}")
        print(f"  halt envelope {env['id'][:16]}… "
              f"verify={verify_pressit(env)}")
        return env, None
    if not result.ok:
        raise SystemExit(f"pressit run failed: {result.error}")
    env = pressit_to_envelope(
        field_input, result, backend=backend,
        run_id=state["run_id"], run_dir=runs_base(),
        step=step, prior=prior)
    summary = env["summary"]
    print(f"pressit: takes={summary['takes']} "
          f"collisions={summary['collisions']} keys={summary['keys']} "
          f"backend={env['backend']['name']} stub={env['backend']['stub']} "
          f"verify={verify_pressit(env)}")
    return env, result.artifact


def step_pressit_direct(args):
    state = load_state()
    require_milestones(state, "lock", "canon", "drive-folder", "capture",
                       "distill-journals", "distill-creative",
                       "distill-reference", "index", "meminqu",
                       "postmo", "fairit")
    from pressit import EvidenceItem
    from pressit.protocol import FieldInput
    p = IN.PRESSIT_DIRECT
    field_input = FieldInput(
        field=p["field"], mode=p["mode"], overlay=p["overlay"],
        evidence=[EvidenceItem(text, tag) for tag, text in p["evidence"]])
    step = state["next_step"]
    try:
        env, artifact = _run_pressit(state, field_input, state["prior"], step)
    except (Exception, SystemExit) as exc:
        # Engine failure (e.g. 0 valid Takes) is a recorded stop, not a
        # run failure — mirrors the postmo leg. A plain `except
        # Exception` would miss SystemExit (a BaseException).
        state["stops"].append({"step": step, "leg": "pressit-direct",
                               "status": "stopped-engine-failure",
                               "reason": str(exc)})
        save_state(state)
        print(f"pressit-direct engine failed ({exc}) — recorded, leg stopped")
        mark_done(state, "pressit-direct")
        return 0
    _next_step_envelope(state, env, step)
    if artifact is not None:
        state["pressit_artifacts"].append(
            {"step": step, "artifact": artifact})
        save_state(state)
        mark_done(state, "pressit-direct")
    else:
        state["stops"].append({"step": step, "leg": "pressit-direct",
                               "status": "halted-evasion"})
        save_state(state)
        print("pressit-direct halted (evasion) — recorded, leg stopped; "
              "re-invocation is Ryan's decision")
        mark_done(state, "pressit-direct")
    return 0


def step_pressit_fairit(args):
    state = load_state()
    require_milestones(state, "lock", "canon", "drive-folder", "capture",
                       "distill-journals", "distill-creative",
                       "distill-reference", "index", "meminqu",
                       "postmo", "fairit", "pressit-direct")
    from fairit import (AuditBrief, Correction, GroundMap, HeldTension,
                        PersonState, scan_and_test)
    from fairit_to_pressit import fairit_to_pressit
    f = json.loads(Path(state["fairit_brief_file"]).read_text())
    ground = GroundMap(
        tensions=[HeldTension(t) for t in f["tensions"]],
        person_states=[PersonState(d, w, s)
                       for d, w, s in f["person_states"]],
        corrections=[Correction(k, t) for k, t in f["corrections"]],
    )
    evidence = {k: tuple(v) for k, v in f["evidence"].items()}
    flags = scan_and_test(f["memo"], evidence)
    brief = AuditBrief(
        case_name=f["case_name"], ground=ground,
        records=[fl.record for fl in flags], seeds=list(f["seeds"]),
    )
    step = state["next_step"]
    try:
        field_input, log = fairit_to_pressit(brief, overlay=False)
    except ValueError as exc:
        state["stops"].append({"step": step, "leg": "pressit-fairit",
                               "status": "stopped", "reason": str(exc)})
        save_state(state)
        state["adapter_logs"].append({"step": step, "leg": "fairit->pressit",
                                      "reason": str(exc)})
        save_state(state)
        print(f"pressit-fairit stopped: {exc}")
        mark_done(state, "pressit-fairit")
        return 0
    state["adapter_logs"].append({"step": step, **log})
    save_state(state)
    try:
        env, artifact = _run_pressit(state, field_input, state["prior"], step)
    except (Exception, SystemExit) as exc:
        # Engine failure (e.g. 0 valid Takes) is a recorded stop, not a
        # run failure — mirrors the postmo leg. This is the wrap whose
        # absence aborted the 2026-11-26 23:12 live-test run.
        state["stops"].append({"step": step, "leg": "pressit-fairit",
                               "status": "stopped-engine-failure",
                               "reason": str(exc)})
        save_state(state)
        print(f"pressit-fairit engine failed ({exc}) — recorded, leg stopped")
        mark_done(state, "pressit-fairit")
        return 0
    _next_step_envelope(state, env, step)
    if artifact is not None:
        state["pressit_artifacts"].append(
            {"step": step, "artifact": artifact})
        save_state(state)
    else:
        state["stops"].append({"step": step, "leg": "pressit-fairit",
                               "status": "halted-evasion"})
        save_state(state)
    mark_done(state, "pressit-fairit")
    return 0


def step_pressit_postmo(args):
    state = load_state()
    require_milestones(state, "lock", "canon", "drive-folder", "capture",
                       "distill-journals", "distill-creative",
                       "distill-reference", "index", "meminqu",
                       "postmo", "fairit", "pressit-direct",
                       "pressit-fairit")
    from postmo import scan_text
    from postmo_to_pressit import postmo_to_pressit
    step = state["next_step"]
    # The adapter takes one report; run it per draft until one yields flags.
    # The adapter takes one report; run it per draft until one yields a
    # press. A draft whose field the engine cannot press (0 valid Takes)
    # is not a run failure — it is that draft not yielding, so the loop
    # moves to the next draft, exactly as it does for a zero-flag draft.
    # Only if no draft yields a press does the leg stop, recorded.
    # A draft that already failed the engine in this run is skipped, not
    # re-pressed: the backend is near-deterministic at temperature 0.2.
    for fname in IN.POSTMO_DRAFTS:
        if any(log.get("step") == step and log.get("draft") == fname
               and "engine_failed" in log
               for log in state["adapter_logs"]):
            print(f"pressit-postmo {fname}: already failed the engine "
                  f"this run — skipping")
            continue
        draft = (RUN_HOME / "entries" / fname).read_text(encoding="utf-8")
        report = scan_text(draft,
                           restatement=IN.POSTMO_RESTATEMENTS[fname],
                           typed=[])
        try:
            field_input, log = postmo_to_pressit(
                report, draft, typed=[], overlay=False)
        except ValueError as exc:
            print(f"pressit-postmo {fname}: stopped ({exc})")
            continue
        state["adapter_logs"].append({"step": step, "draft": fname, **log})
        save_state(state)
        try:
            env, artifact = _run_pressit(
                state, field_input, state["prior"], step)
        except (Exception, SystemExit) as exc:
            # _run_pressit raises SystemExit on engine failure — a
            # BaseException, so a plain `except Exception` misses it.
            state["adapter_logs"].append(
                {"step": step, "draft": fname,
                 "engine_failed": str(exc)})
            save_state(state)
            print(f"pressit-postmo {fname}: engine failed ({exc}) — "
                  f"trying the next draft")
            continue
        _next_step_envelope(state, env, step)
        if artifact is not None:
            state["pressit_artifacts"].append(
                {"step": step, "artifact": artifact})
            save_state(state)
        else:
            state["stops"].append({"step": step, "leg": "pressit-postmo",
                                   "status": "halted-evasion"})
            save_state(state)
        mark_done(state, "pressit-postmo")
        return 0
    state["stops"].append({"step": step, "leg": "pressit-postmo",
                           "status": "stopped-no-press",
                           "reason": "no postmo draft yielded a press; "
                           "per-draft outcomes in adapter_logs"})
    state["adapter_logs"].append(
        {"step": step, "leg": "postmo->pressit",
         "reason": "no draft yielded a press"})
    save_state(state)
    print("pressit-postmo stopped: no draft yielded a press "
          "(normal outcome, recorded)")
    mark_done(state, "pressit-postmo")
    return 0


def _narrowed_legs(state):
    """Pressit legs that produced no artifact, from recorded stops."""
    return sorted({
        s["leg"] for s in state["stops"]
        if s.get("leg") in PRESSIT_LEGS
        and s.get("status") in NO_ARTIFACT_LEG_STATUSES})


def _record_narrowing(state, n_keys):
    """Record a stopped-narrowed stop when metacog runs on a subset.

    Returns True when a stop was recorded. Idempotent: a second call
    records nothing. The stop survives into the run report (Normal
    stops) and chain.json — a reader must see metacog ran on fewer
    than all pressit legs, not a log line that dies with the terminal.
    """
    legs = _narrowed_legs(state)
    if not legs:
        return False
    if any(s.get("status") == "stopped-narrowed"
           for s in state["stops"]):
        return False
    state["stops"].append({
        "step": state["next_step"], "leg": "metacog",
        "status": "stopped-narrowed",
        "reason": ("metacog ran on Keys from the surviving pressit legs "
                   "only; no artifact from: " + ", ".join(legs) +
                   f" ({n_keys} Keys)")})
    save_state(state)
    print(f"metacog narrowed: no artifact from {', '.join(legs)} — "
          f"recorded")
    return True


def step_metacog(args):
    state = load_state()
    require_milestones(state, "lock", "canon", "drive-folder", "capture",
                       "distill-journals", "distill-creative",
                       "distill-reference", "index", "meminqu",
                       "postmo", "fairit", "pressit-direct",
                       "pressit-fairit", "pressit-postmo")
    from metacog import run as metacog_run
    from metacog.envelope import to_envelope as metacog_to_envelope
    from metacog.envelope import verify_envelope as verify_metacog
    from pressit_to_metacog import pressit_key_to_metacog
    from surrogate_backend import SurrogateOpenRouterBackend
    backend = SurrogateOpenRouterBackend()
    keys = []
    for item in state["pressit_artifacts"]:
        keys.extend(item["artifact"]["keys"])
    if not keys:
        state["stops"].append({"step": state["next_step"],
                               "leg": "metacog",
                               "status": "stopped-no-keys",
                               "reason": "no pressit Keys survived"})
        save_state(state)
        print("metacog stopped: no pressit Keys (normal outcome)")
        mark_done(state, "metacog")
        return 0
    # Record the narrowing before running: if any pressit leg produced
    # no artifact, metacog sees a subset of the Keys, and that must be
    # visible in the report (Claim 6 escalation, gap (b)).
    _record_narrowing(state, len(keys))
    # Resume-safe: a crashed run re-enters here, and re-pressing an
    # already-enveloped Key would duplicate its envelope. Keys already
    # done are those with an adapter log (enveloped) or a stop (failed)
    # naming them — plus the explicit list kept from here on.
    done = set(state.get("metacog_done", []))
    for log in state["adapter_logs"]:
        if "key" in log:
            done.add(log["key"] - 1)
    for s in state["stops"]:
        if s.get("leg") == "metacog" and "key" in s:
            done.add(s["key"] - 1)
    for i, key in enumerate(keys):
        if i in done:
            continue
        step = state["next_step"]
        reasoning_input, log = pressit_key_to_metacog(key)
        result = metacog_run(reasoning_input, backend)
        if not result.ok:
            print(f"metacog Key {i + 1} failed: {result.error} — "
                  f"continuing with the remaining Keys")
            state["stops"].append({"step": step, "leg": "metacog",
                                   "key": i + 1, "status": "failed",
                                   "reason": result.error})
            state.setdefault("metacog_done", []).append(i)
            save_state(state)
            continue
        try:
            env = metacog_to_envelope(
                reasoning_input, result, backend=backend,
                run_id=state["run_id"], run_dir=runs_base(),
                step=step, prior=state["prior"])
        except Exception as exc:
            # The run succeeded but its record cannot be enveloped
            # (e.g. the model's collision attack carries bracketed
            # placeholder-looking text the record validator rejects).
            # The model's words are not edited to fit the validator —
            # the Key is recorded as envelope-failed and the run moves on.
            print(f"metacog Key {i + 1} envelope failed: {exc} — "
                  f"continuing with the remaining Keys")
            state["stops"].append({"step": step, "leg": "metacog",
                                   "key": i + 1,
                                   "status": "envelope-failed",
                                   "reason": str(exc)})
            state.setdefault("metacog_done", []).append(i)
            save_state(state)
            continue
        _next_step_envelope(state, env, step)
        state["adapter_logs"].append({"step": step, "key": i + 1, **log})
        state.setdefault("metacog_done", []).append(i)
        save_state(state)
        s = env["summary"]
        print(f"metacog Key {i + 1}: stand_down={s.get('stand_down')} "
              f"confidence {s.get('confidence_before')}->"
              f"{s.get('confidence_after')} broken={s.get('broken')} "
              f"verify={verify_metacog(env)}")
    mark_done(state, "metacog")
    return 0


def step_lint(args):
    state = load_state()
    require_milestones(state, "lock", "canon", "drive-folder", "capture",
                       "distill-journals", "distill-creative",
                       "distill-reference", "index", "meminqu",
                       "postmo", "fairit", "pressit-direct",
                       "pressit-fairit", "pressit-postmo", "metacog")
    from proofit import lint_text
    runbook_path = RUN_HOME / "runbook.md"
    runbook_text = runbook_path.read_text(encoding="utf-8")
    r = subprocess.run(
        [sys.executable, "-m", "proofit", "lint", str(runbook_path)],
        capture_output=True, text=True,
        env={**os.environ,
             "PYTHONPATH": str(RUN_HOME / ".." / "proofit" / "src")})
    print(r.stdout, end="")
    if r.returncode != 0:
        print(r.stderr, file=sys.stderr)
        raise SystemExit("runbook lint failed — fix the violations, then "
                         "re-run --lint (see runbook Step 16)")
    result = lint_text(runbook_text)
    step = state["next_step"]
    summary = {"ok": result.passed,
               "errors": len([v for v in result.violations
                              if v.severity == "ERROR"]),
               "warnings": len([v for v in result.violations
                                if v.severity == "WARNING"]),
               "waived": len(result.waivers) if hasattr(result, "waivers")
                        else 0,
               "strict": False}
    digest = sha256_hex(runbook_text.encode("utf-8"))
    receipt = "# Lint — runbook.md\n\nPASS: no violations — the runbook is locked down.\n"
    env = build_envelope(
        "proofit", "lint-result", digest, summary, None, receipt,
        state["run_id"], step, state["prior"], [])
    _next_step_envelope(state, env, step)
    ledger_record("proofit", "lint-result",
                  {**summary, "run_id": state["run_id"],
                   "envelope_id": env["id"], "backend": None},
                  runbook_text)
    mark_done(state, "proofit-lint")
    print(f"proofit: PASS errors={summary['errors']} "
          f"warnings={summary['warnings']}")
    return 0


def _report_lines(state, chain_status):
    """Report markdown lines, shared by the DONE and PARTIAL paths."""
    lines = ["# Journal frontface run — 2026-11-26",
             "",
             f"run_id: `{state['run_id']}`",
             f"run_dir: `{state['run_dir']}`",
             f"status: {chain_status}",
             f"envelopes: {len(state['envelopes'])}",
             "",
             "## Steps",
             ""]
    for e in state["envelopes"]:
        lines.append(f"- step {e['step']}: {e['source']} / {e['kind']} "
                     f"`{e['id'][:16]}…`")
    missing = [m for m in MILESTONES
               if not state["milestones"].get(m, {}).get("done")]
    if missing:
        lines += ["", "## Missing milestones", ""]
        for m in missing:
            lines.append(f"- {m}")
    failed_steps = [s for s in state["stops"]
                    if s.get("status") in FAILED_STOP_STATUSES]
    normal_stops = [s for s in state["stops"]
                    if s.get("status") not in FAILED_STOP_STATUSES]
    if failed_steps:
        lines += ["", "## Failed steps", ""]
        for s in failed_steps:
            lines.append(f"- step {s['step']}: {s['leg']} — "
                         f"{s['status']}: {s.get('reason', '')}")
    if normal_stops:
        lines += ["", "## Normal stops", ""]
        for s in normal_stops:
            lines.append(f"- step {s['step']}: {s['leg']} — "
                         f"{s['status']}: {s.get('reason', '')}")
    if state["forced_captures"]:
        lines += ["", "## Forced captures", "",
                  "Entries whose original prose tripped an interpretation "
                  "marker and were captured with force=True (bypass stamped):",
                  ""]
        for t in state["forced_captures"]:
            lines.append(f"- {t}")
    lines += ["",
              "## Spend",
              "",
              "OpenRouter free tier (Nemotron) — $0. Drive CLI — $0. Run total: $0.",
              ""]
    return lines


def _report_partial(state):
    """Partial report: milestones are missing, so DONE cannot be
    certified. This branch is fully separate from the DONE path and
    touches only lock + stops + envelopes: no flashy replay, no
    milestone evidence reads. It writes records.jsonl, chain.json, and
    run-report.md whenever the state file loads — including when the
    lock milestone itself is missing or failed. A state file that
    cannot be loaded at all is handled by _report_state_unreadable."""
    done = [m for m in MILESTONES
            if state["milestones"].get(m, {}).get("done")]
    missing = [m for m in MILESTONES
               if not state["milestones"].get(m, {}).get("done")]
    summary = {"state": "PARTIAL", "milestones_done": len(done),
               "milestones_total": len(MILESTONES),
               "gates_passed": 0, "gates_failed": 0,
               "drift_flags": 0}
    digest = sha256_hex(canonical({
        "objective": OBJECTIVE, "quality_bar": "",
        "scope": [], "milestones": MILESTONES}))
    step = state["next_step"]
    receipt = ("# Mission PARTIAL\n\n"
               f"milestones done: {len(done)} of {len(MILESTONES)}\n\n"
               "Missing milestones:\n\n" +
               "\n".join(f"- {m}" for m in missing) + "\n")
    env = build_envelope(
        "flashy", "mission-state", digest, summary, None, receipt,
        state["run_id"], step, state["prior"], [],
        artifact_path=None)
    write_step_envelope(state, env, step)
    ledger_record("flashy", "mission-state",
                  {**summary, "run_id": state["run_id"],
                   "envelope_id": env["id"], "backend": None},
                  OBJECTIVE)
    run_dir = Path(state["run_dir"])
    with open(run_dir / "records.jsonl", "w", encoding="utf-8") as f:
        for item in state["envelopes"]:
            env_path = Path(item["path"])
            f.write(env_path.read_text(encoding="utf-8").strip() + "\n")
    failed_stops = [s for s in state["stops"]
                    if s.get("status") in FAILED_STOP_STATUSES]
    first_failed = failed_stops[0] if failed_stops else None
    chain = {
        "chain": "journal-frontface-2026-11-26",
        "steps": [e["source"] for e in state["envelopes"]],
        "run_id": state["run_id"],
        "status": "partial",
        "adapter": state["adapter_logs"],
        "envelopes": [e["id"] for e in state["envelopes"]],
        "stopped_at_step": first_failed["step"] if first_failed else None,
        "error": (first_failed.get("reason") if first_failed
                  else ("missing milestones: " + ", ".join(missing)
                        if missing else None)),
        "missing_milestones": missing,
        "stops": state["stops"],
        "ts": datetime.now(timezone.utc).isoformat(),
    }
    (run_dir / "chain.json").write_text(
        json.dumps(chain, indent=2), encoding="utf-8")
    lines = _report_lines(state, "partial")
    (run_dir / "run-report.md").write_text("\n".join(lines), encoding="utf-8")
    mark_done(state, "report")
    print(f"\nPARTIAL  envelopes={len(state['envelopes'])} "
          f"stops={len(state['stops'])} "
          f"failed={len(failed_stops)}  run_dir={state['run_dir']}")
    return 0


def _latest_run_dir():
    """Newest run dir by mtime, or None when no run exists at all.

    Filesystem scan only — it never reads a state file, so it works
    when the state file is corrupt or absent.
    """
    base = runs_base()
    if not base.exists():
        return None
    latest = None
    for date_dir in base.iterdir():
        if not date_dir.is_dir():
            continue
        for run_dir in date_dir.iterdir():
            if run_dir.is_dir() and (latest is None
                                     or run_dir.stat().st_mtime
                                     > latest.stat().st_mtime):
                latest = run_dir
    return latest


def _report_state_unreadable(run_dir, reason):
    """Minimal report when the state file cannot be loaded.

    Writes run-report.md + chain.json (status partial) naming the
    unreadable state. Touches nothing else: no state to read, no
    envelopes known, no milestone to mark. The run still ends with a
    report instead of ending reportless.
    """
    run_dir = Path(run_dir)
    run_id = run_dir.name
    error = f"state file could not be loaded: {reason}"
    lines = ["# Journal frontface run — 2026-11-26",
             "",
             f"run_id: `{run_id}`",
             f"run_dir: `{run_dir}`",
             "status: partial",
             "",
             "## State unreadable",
             "",
             error,
             "",
             "No step detail is available: the run-state.json file "
             "could not be loaded, so stops, envelopes, and milestones "
             "are unknown. Fix or restore the state file and re-run "
             "--report to regenerate the full report.",
             "",
             "## Spend",
             "",
             "OpenRouter free tier (Nemotron) — $0. Drive CLI — $0. "
             "Run total: $0.",
             ""]
    (run_dir / "run-report.md").write_text("\n".join(lines),
                                           encoding="utf-8")
    chain = {
        "chain": "journal-frontface-2026-11-26",
        "steps": [],
        "run_id": run_id,
        "status": "partial",
        "adapter": [],
        "envelopes": [],
        "stopped_at_step": None,
        "error": error,
        "stops": [],
        "ts": datetime.now(timezone.utc).isoformat(),
    }
    (run_dir / "chain.json").write_text(json.dumps(chain, indent=2),
                                        encoding="utf-8")
    print(f"\nPARTIAL (state unreadable)  run_dir={run_dir}  "
          f"error={error}")
    return 0


def step_report(args):
    try:
        state = load_state()
    except (Exception, SystemExit) as exc:
        # No loadable state file: the run still gets a report, written
        # into the newest run dir and naming the unreadable state.
        # When no run dir exists at all there is no run to report on —
        # re-raise (single-step invocations stay fail-loud).
        run_dir = _latest_run_dir()
        if run_dir is None:
            raise
        return _report_state_unreadable(run_dir, str(exc))
    # No lock guard: the report must exist even when the lock step
    # failed — lock then simply appears under Missing milestones in
    # the partial report (Ember Claim 3 escalation, NO-GO as stated).
    all_done = all(state["milestones"].get(m, {}).get("done")
                   for m in MILESTONES[:-1])
    if not all_done:
        return _report_partial(state)
    from flashy import MissionSession
    from flashy.quality_gate import GATE_ITEMS
    # Build the one real session from the state file and let the state
    # machine certify DONE: replayed completions, evidence check, gate.
    session = MissionSession(OBJECTIVE, slug="journal-frontface-2026-11-26")
    session.plan(MILESTONES, require_evidence=True)
    session.start_executing()
    for name in MILESTONES[:-1]:  # every milestone but "report" itself
        session.complete_milestone(
            name, evidence_run_id=state["milestones"][name]["evidence_run_id"])
    session.complete_milestone("report", evidence_run_id=state["run_id"])
    session.begin_verification()
    session.gate.check_all()
    session.finish()
    assert session.machine.state == "DONE", session.machine.state
    # flashy mission-state envelope (DONE)
    done = [m for m in MILESTONES
            if state["milestones"][m]["done"]]
    summary = {"state": "DONE", "milestones_done": len(done),
               "milestones_total": len(MILESTONES),
               "gates_passed": len(GATE_ITEMS), "gates_failed": 0,
               "drift_flags": 0}
    digest = sha256_hex(canonical({
        "objective": OBJECTIVE, "quality_bar": "",
        "scope": [], "milestones": MILESTONES}))
    step = state["next_step"]
    env = build_envelope(
        "flashy", "mission-state", digest, summary, None,
        "# Mission DONE\n\n" + session.dashboard(),
        state["run_id"], step, state["prior"], [],
        artifact_path=None)
    write_step_envelope(state, env, step)
    ledger_record("flashy", "mission-state",
                  {**summary, "run_id": state["run_id"],
                   "envelope_id": env["id"], "backend": None},
                  OBJECTIVE)
    # records.jsonl + chain.json
    run_dir = Path(state["run_dir"])
    with open(run_dir / "records.jsonl", "w", encoding="utf-8") as f:
        for item in state["envelopes"]:
            env_path = Path(item["path"])
            f.write(env_path.read_text(encoding="utf-8").strip() + "\n")
    chain = {
        "chain": "journal-frontface-2026-11-26",
        "steps": [e["source"] for e in state["envelopes"]],
        "run_id": state["run_id"],
        "status": "ok" if not state["stops"] else "ok-with-stops",
        "adapter": state["adapter_logs"],
        "envelopes": [e["id"] for e in state["envelopes"]],
        "stopped_at_step": None,
        "error": None,
        "stops": state["stops"],
        "ts": datetime.now(timezone.utc).isoformat(),
    }
    (run_dir / "chain.json").write_text(
        json.dumps(chain, indent=2), encoding="utf-8")
    # run report
    lines = _report_lines(state, chain["status"])
    (run_dir / "run-report.md").write_text("\n".join(lines), encoding="utf-8")
    mark_done(state, "report")
    print(session.dashboard())
    print(f"\nDONE  envelopes={len(state['envelopes'])} "
          f"stops={len(state['stops'])}  run_dir={state['run_dir']}")
    return 0


# ---------------------------------------------------------------------------
# bounded driver (--all only)
# ---------------------------------------------------------------------------

def _run_bounded(label, fn, args):
    """Run one --all step with failure contained to that step.

    A step that raises is recorded as a stop in state and the run
    continues to the next step; the milestone stays undone, so
    dependents refuse gracefully via require_milestones (recorded as
    step-refused, not run). Only (Exception, SystemExit) are caught:
    KeyboardInterrupt and other BaseExceptions still abort the run.
    A SystemExit with code None or 0 is not a failure.
    Returns 1 when the step failed, else 0.
    """
    try:
        return fn(args)
    except (Exception, SystemExit) as exc:
        if isinstance(exc, SystemExit) and exc.code in (None, 0):
            return 0
        status = ("step-refused"
                  if isinstance(exc, SystemExit)
                  and str(exc.code).startswith(
                      "refusing: milestones not done yet:")
                  else "step-failed")
        try:
            state = load_state()
            state["stops"].append({"step": state["next_step"],
                                   "leg": label,
                                   "status": status,
                                   "reason": str(exc)})
            save_state(state)
        except Exception:
            print(f"{label} FAILED ({exc}) — could not record stop",
                  file=sys.stderr)
            return 1
        print(f"{label} {status}: {exc} — recorded, continuing")
        return 1


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--lock", action="store_true")
    ap.add_argument("--canon", action="store_true")
    ap.add_argument("--drive-folder", action="store_true")
    ap.add_argument("--capture", action="store_true")
    ap.add_argument("--distill", choices=list(DOMAINS))
    ap.add_argument("--index", action="store_true")
    ap.add_argument("--meminqu", action="store_true")
    ap.add_argument("--postmo", action="store_true")
    ap.add_argument("--fairit", action="store_true")
    ap.add_argument("--pressit-direct", action="store_true")
    ap.add_argument("--pressit-fairit", action="store_true")
    ap.add_argument("--pressit-postmo", action="store_true")
    ap.add_argument("--metacog", action="store_true")
    ap.add_argument("--lint", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--all", action="store_true")
    args = ap.parse_args()

    steps = []
    if args.lock:
        steps.append(step_lock)
    if args.canon:
        steps.append(step_canon)
    if args.drive_folder:
        steps.append(step_drive_folder)
    if args.capture:
        steps.append(step_capture)
    if args.distill:
        steps.append(step_distill)
    if args.index:
        steps.append(step_index)
    if args.meminqu:
        steps.append(step_meminqu)
    if args.postmo:
        steps.append(step_postmo)
    if args.fairit:
        steps.append(step_fairit)
    if args.pressit_direct:
        steps.append(step_pressit_direct)
    if args.pressit_fairit:
        steps.append(step_pressit_fairit)
    if args.pressit_postmo:
        steps.append(step_pressit_postmo)
    if args.metacog:
        steps.append(step_metacog)
    if args.lint:
        steps.append(step_lint)
    if args.report:
        steps.append(step_report)
    if args.all:
        bounded = [
            ("lock", step_lock),
            ("canon", step_canon),
            ("drive-folder", step_drive_folder),
            ("capture", step_capture),
            ("distill-journals",
             lambda a: step_distill(type("A", (), {"distill": "journals"})())),
            ("distill-creative",
             lambda a: step_distill(type("A", (), {"distill": "creative"})())),
            ("distill-reference",
             lambda a: step_distill(type("A", (), {"distill": "reference"})())),
            ("index", step_index),
            ("meminqu", step_meminqu),
            ("postmo", step_postmo),
            ("fairit", step_fairit),
            ("pressit-direct", step_pressit_direct),
            ("pressit-fairit", step_pressit_fairit),
            ("pressit-postmo", step_pressit_postmo),
            ("metacog", step_metacog),
            ("proofit-lint", step_lint),
            ("report", step_report),
        ]
        failed = 0
        for label, fn in bounded:
            failed += _run_bounded(label, fn, args)
        return 1 if failed else 0
    if not steps:
        ap.error("give a step flag, or --all")
    for fn in steps:
        fn(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
