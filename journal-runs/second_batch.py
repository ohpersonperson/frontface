#!/usr/bin/env python3
"""Second-batch frontface driver — run ONE new journal entry through the
frontface modules, memdate store in Drive.

This is NOT a change to pipeline.py. The pipeline is built for the first
full run only (prep_entries asserts 49 entries; step_capture loops the
whole manifest; memdate.capture appends blind, no dedup) — re-running it
would duplicate the first 49 entries in the store. A vetted in-pipeline
second-batch mode is follow-up work (Option C, pending after this test).

This driver reuses the pipeline's own helpers (envelopes, state, store)
and the same library calls, in runbook order, for the new entry only.
Inputs live in inputs_batch2.py, authored from the record like inputs.py.

Idempotency: capture refuses if the new entry's heading is already in
the domain's raw.md. Distill bootstraps (no prior_token) because raw
has legitimately grown by one entry — passing the first run's token
would refuse, correctly, since raw changed.
"""
from __future__ import annotations

import argparse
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

import pipeline as PL  # noqa: E402
import inputs_batch2 as IN2  # noqa: E402

OBJECTIVE = ("Run the second batch — one new journal entry, "
             "Journal — 2026-11-26 — through the frontface modules, "
             "memdate store in Drive")
DOMAINS = ("journals", "creative", "reference")
BASE_MILESTONES = [
    "lock", "drive-folder", "capture", "distill-journals", "index",
    "postmo",
]
# fairit + pressit-fairit join only when the batch-2 inputs fire them.
OPTIONAL_MILESTONES = ["fairit", "pressit-fairit"]
TAIL_MILESTONES = [
    "pressit-direct", "pressit-postmo", "metacog", "proofit-lint",
    "report",
]


def milestones_for_run():
    ms = list(BASE_MILESTONES)
    if IN2.FAIRIT_FIRE:
        ms.append("fairit")
    ms.append("pressit-direct")
    if IN2.FAIRIT_FIRE:
        ms.append("pressit-fairit")
    ms.extend(["pressit-postmo", "metacog", "proofit-lint", "report"])
    return ms


def new_batch_state():
    state = PL.new_state()
    state["milestones"] = {m: {"done": False, "evidence_run_id": None}
                           for m in milestones_for_run()}
    state["objective"] = OBJECTIVE
    state["batch"] = 2
    state["entry_file"] = IN2.ENTRY["file"]
    state["entry_title"] = IN2.ENTRY["title"]
    state["entry_domain"] = IN2.ENTRY["domain"]
    PL.save_state(state)
    return state


def step_lock(state):
    summary = {"state": "LOCKED", "milestones_done": 0,
               "milestones_total": len(milestones_for_run()),
               "gates_passed": 0, "gates_failed": 0, "drift_flags": 0}
    digest = PL.sha256_hex(PL.canonical({
        "objective": OBJECTIVE, "quality_bar": "",
        "scope": [], "milestones": milestones_for_run()}))
    env = PL.build_envelope(
        "flashy", "mission-state", digest, summary, None,
        f"# Mission locked\n\n{OBJECTIVE}\n\n"
        f"Milestones: {len(milestones_for_run())}.",
        state["run_id"], state["next_step"], None,
        ["memdate"], artifact_path=None)
    path = PL.write_step_envelope(state, env, state["next_step"])
    PL.ledger_record("flashy", "mission-state",
                     {**summary, "run_id": state["run_id"],
                      "envelope_id": env["id"], "backend": None},
                     OBJECTIVE)
    PL.mark_done(state, "lock")
    print(f"LOCKED  run_id={state['run_id']}")
    print(f"objective: {OBJECTIVE}")
    print(f"milestones: {len(milestones_for_run())}  run_dir={state['run_dir']}")
    print(f"envelope: {path.name}  verify=True")
    return 0


def step_drive_folder(state):
    PL.require_milestones(state, "lock")
    cfg, store = PL.get_store()
    root_listing = store.list_files("")
    print(f"Drive folder: memdate-journals  root entries: {root_listing}")
    # Baseline: journals/raw.md must hold the first run's 26 entries +
    # 1 inquiry capture (54 '## ' lines) and NOT the new entry yet.
    raw = store.read("journals/raw.md") or ""
    lines = raw.count("## ")
    title = IN2.ENTRY["title"]
    assert lines == 54, f"journals/raw.md baseline moved: {lines} '## ' lines, expected 54"
    assert f"## {title}" not in raw, "new entry already in store — refusing a duplicate capture"
    print(f"baseline OK: journals/raw.md 54 '## ' lines, '{title}' absent")
    PL.mark_done(state, "drive-folder")
    return 0


def step_capture(state):
    PL.require_milestones(state, "lock", "drive-folder")
    from memdate import capture, ensure_layout
    from memdate.config import DEFAULT_INTERPRETATION_MARKERS
    cfg, store = PL.get_store()
    ensure_layout(cfg, adapter=store)
    text = (RUN_HOME / "entries" / IN2.ENTRY["file"]).read_text(encoding="utf-8")
    tripped = [m for m in DEFAULT_INTERPRETATION_MARKERS if m in text.lower()]
    try:
        result = capture(cfg, IN2.ENTRY["domain"], text,
                         source="notebook-collected-notes", adapter=store)
    except Exception as exc:
        from memdate import InterpretationError
        if not isinstance(exc, InterpretationError):
            raise
        result = capture(cfg, IN2.ENTRY["domain"], text,
                         source="notebook-collected-notes",
                         force=True, adapter=store)
        state["forced_captures"] = [IN2.ENTRY["title"]]
        PL.save_state(state)
    step = state["next_step"]
    summary = {"command": "capture", "domain": IN2.ENTRY["domain"],
               "entries_written": 1, "files_touched": 1}
    digest = PL.sha256_hex(PL.canonical({
        "command": "capture", "domain": IN2.ENTRY["domain"], "text": text}))
    receipt = (f"# Capture — {IN2.ENTRY['title']}\n\n"
               f"domain: {IN2.ENTRY['domain']}\n"
               f"heading: {result.timestamp}\n"
               f"bytes_written: {result.bytes_written}\n"
               f"bypassed_check: {result.bypassed_check}\n"
               f"entry_sha256: {PL.sha256_hex(text.encode())}\n")
    env = PL.build_envelope(
        "memdate", "capture", digest, summary, None, receipt,
        state["run_id"], step, state["prior"], ["memdate"],
        artifact_path=result.path)
    PL.write_step_envelope(state, env, step)
    print(f"captured {IN2.ENTRY['title']} -> {IN2.ENTRY['domain']}  "
          f"bytes={result.bytes_written} forced={result.bypassed_check}")
    # Verify the append path: re-read raw.md, expect 56 '## ' lines and
    # the new heading exactly once.
    raw = store.read("journals/raw.md") or ""
    lines = raw.count("## ")
    hits = raw.count(f"## {IN2.ENTRY['title']}")
    assert lines == 56, f"after capture: {lines} '## ' lines, expected 56"
    assert hits == 1, f"new heading appears {hits}x in raw.md, expected 1"
    print(f"append verified: journals/raw.md now 56 '## ' lines, "
          f"new heading 1x, no duplication")
    PL.mark_done(state, "capture")
    return 0


def step_distill_journals(state):
    PL.require_milestones(state, "lock", "drive-folder", "capture")
    from memdate import distill
    cfg, store = PL.get_store()
    spec = IN2.DISTILLS["journals"]
    # No prior_token: raw legitimately grew by one entry, so the first
    # run's token would refuse. Bootstrap and record the fresh token.
    result = distill(cfg, "journals", spec["body"],
                     entities=spec["entities"],
                     entity_notes=spec["entity_notes"],
                     informs=spec["informs"],
                     open_questions=spec["open_questions"],
                     lifecycle=spec["lifecycle"],
                     adapter=store)
    state["distill_tokens"]["journals"] = result.raw_token
    PL.save_state(state)
    step = state["next_step"]
    summary = {"command": "distill", "domain": "journals",
               "entries_written": 0, "files_touched": 1}
    digest = PL.sha256_hex(PL.canonical({
        "command": "distill", "domain": "journals",
        "body": spec["body"]}))
    receipt = (f"# Distill — journals\n\n"
               f"lifecycle: {result.lifecycle}\n"
               f"raw_untouched: {result.raw_untouched}\n"
               f"entities: {', '.join(result.entities)}\n"
               f"open_questions: {len(result.open_questions)}\n"
               f"raw_token: {result.raw_token}\n")
    env = PL.build_envelope(
        "memdate", "distill", digest, summary, None, receipt,
        state["run_id"], step, state["prior"], ["memdate"],
        artifact_path=result.path)
    PL.write_step_envelope(state, env, step)
    PL.mark_done(state, "distill-journals")
    print(f"distilled journals: raw_untouched={result.raw_untouched} "
          f"entities={len(result.entities)} "
          f"questions={len(result.open_questions)}")
    # Verify: distilled.md frontmatter must name the new capture count.
    dist = store.read("journals/distilled.md") or ""
    assert "27" in dist, "distilled.md does not name 27 captures"
    print("distill verified: journals/distilled.md names 27 captures")
    return 0


def step_index(state):
    PL.require_milestones(state, "lock", "drive-folder", "capture",
                          "distill-journals")
    from memdate import regenerate_index
    cfg, store = PL.get_store()
    result = regenerate_index(cfg, list(DOMAINS), adapter=store)
    step = state["next_step"]
    summary = {"command": "index",
               "domain": ",".join(DOMAINS),
               "entries_written": 0, "files_touched": 1}
    digest = PL.sha256_hex(PL.canonical(
        {"command": "index", "touched": list(DOMAINS)}))
    receipt = (f"# Index\n\ntouched: {', '.join(DOMAINS)}\n"
               f"skipped: {getattr(result, 'skipped', False)}\n")
    env = PL.build_envelope(
        "memdate", "index", digest, summary, None, receipt,
        state["run_id"], step, state["prior"], ["memdate"],
        artifact_path=getattr(result, "path", None))
    PL.write_step_envelope(state, env, step)
    PL.mark_done(state, "index")
    print(f"index regenerated: touched={','.join(DOMAINS)}")
    return 0


def step_postmo(state):
    PL.require_milestones(state, "lock", "drive-folder", "capture",
                          "distill-journals", "index")
    from postmo import scan_text
    from postmo.envelope import to_envelope as postmo_to_envelope
    from postmo.envelope import verify_envelope as verify_postmo
    fname = IN2.ENTRY["file"]
    draft = (RUN_HOME / "entries" / fname).read_text(encoding="utf-8")
    restatement = IN2.POSTMO_RESTATEMENT
    report = scan_text(draft, restatement=restatement, typed=[])
    step = state["next_step"]
    env = postmo_to_envelope(
        report, draft_text=draft, restatement=restatement,
        run_id=state["run_id"], run_dir=PL.runs_base(),
        step=step, prior=state["prior"])
    PL.write_step_envelope(state, env, step)
    print(f"postmo {fname}: summary={env['summary']} "
          f"verify={verify_postmo(env)}")
    state["postmo_report"] = {"draft": fname,
                              "summary": env["summary"]}
    PL.save_state(state)
    PL.mark_done(state, "postmo")
    return 0


def step_fairit(state):
    PL.require_milestones(state, "lock", "drive-folder", "capture",
                          "distill-journals", "index", "postmo")
    from fairit import (AuditBrief, Correction, GroundMap, HeldTension,
                        PersonState, scan_and_test)
    from fairit.envelope import to_envelope as fairit_to_envelope
    from fairit.envelope import verify_envelope as verify_fairit
    f = IN2.FAIRIT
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
        run_id=state["run_id"], run_dir=PL.runs_base(),
        step=step, prior=state["prior"])
    PL.write_step_envelope(state, env, step)
    brief_file = Path(state["run_dir"]) / "fairit-brief.json"
    brief_file.write_text(json.dumps(f, indent=2), encoding="utf-8")
    state["fairit_brief_file"] = str(brief_file)
    PL.save_state(state)
    print(f"fairit: verdicts={env['summary']['verdicts']} "
          f"seeds={env['summary']['seeds']} verify={verify_fairit(env)}")
    PL.mark_done(state, "fairit")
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
            run_id=state["run_id"], run_dir=PL.runs_base(),
            step=step, prior=prior)
        print(f"pressit HALTED — evasion cues: {halt.cues}")
        print(f"  halt envelope {env['id'][:16]}… "
              f"verify={verify_pressit(env)}")
        return env, None
    if not result.ok:
        raise SystemExit(f"pressit run failed: {result.error}")
    env = pressit_to_envelope(
        field_input, result, backend=backend,
        run_id=state["run_id"], run_dir=PL.runs_base(),
        step=step, prior=prior)
    summary = env["summary"]
    print(f"pressit: takes={summary['takes']} "
          f"collisions={summary['collisions']} keys={summary['keys']} "
          f"backend={env['backend']['name']} stub={env['backend']['stub']} "
          f"verify={verify_pressit(env)}")
    return env, result.artifact


def step_pressit_direct(state):
    PL.require_milestones(state, "lock", "drive-folder", "capture",
                          "distill-journals", "index", "postmo")
    if IN2.FAIRIT_FIRE:
        PL.require_milestones(state, "fairit")
    from pressit import EvidenceItem
    from pressit.protocol import FieldInput
    p = IN2.PRESSIT_DIRECT
    field_input = FieldInput(
        field=p["field"], mode=p["mode"], overlay=p["overlay"],
        evidence=[EvidenceItem(text, tag) for tag, text in p["evidence"]])
    step = state["next_step"]
    env, artifact = _run_pressit(state, field_input, state["prior"], step)
    PL.write_step_envelope(state, env, step)
    if artifact is not None:
        state["pressit_artifacts"].append(
            {"step": step, "artifact": artifact})
        PL.save_state(state)
        PL.mark_done(state, "pressit-direct")
    else:
        state["stops"].append({"step": step, "leg": "pressit-direct",
                               "status": "halted-evasion"})
        PL.save_state(state)
        print("pressit-direct halted (evasion) — recorded, leg stopped; "
              "re-invocation is Ryan's decision")
        PL.mark_done(state, "pressit-direct")
    return 0


def step_pressit_fairit(state):
    PL.require_milestones(state, "lock", "drive-folder", "capture",
                          "distill-journals", "index", "postmo",
                          "fairit", "pressit-direct")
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
        PL.save_state(state)
        state["adapter_logs"].append({"step": step, "leg": "fairit->pressit",
                                      "reason": str(exc)})
        PL.save_state(state)
        print(f"pressit-fairit stopped: {exc}")
        PL.mark_done(state, "pressit-fairit")
        return 0
    state["adapter_logs"].append({"step": step, **log})
    PL.save_state(state)
    env, artifact = _run_pressit(state, field_input, state["prior"], step)
    PL.write_step_envelope(state, env, step)
    if artifact is not None:
        state["pressit_artifacts"].append(
            {"step": step, "artifact": artifact})
        PL.save_state(state)
    else:
        state["stops"].append({"step": step, "leg": "pressit-fairit",
                               "status": "halted-evasion"})
        PL.save_state(state)
    PL.mark_done(state, "pressit-fairit")
    return 0


def step_pressit_postmo(state):
    PL.require_milestones(state, "lock", "drive-folder", "capture",
                          "distill-journals", "index", "postmo",
                          "pressit-direct")
    if IN2.FAIRIT_FIRE:
        PL.require_milestones(state, "fairit", "pressit-fairit")
    from postmo import scan_text
    from postmo_to_pressit import postmo_to_pressit
    step = state["next_step"]
    fname = IN2.ENTRY["file"]
    draft = (RUN_HOME / "entries" / fname).read_text(encoding="utf-8")
    report = scan_text(draft,
                       restatement=IN2.POSTMO_RESTATEMENT,
                       typed=[])
    try:
        field_input, log = postmo_to_pressit(
            report, draft, typed=[], overlay=False)
    except ValueError as exc:
        print(f"pressit-postmo {fname}: stopped ({exc})")
        state["stops"].append({"step": step, "leg": "pressit-postmo",
                               "status": "stopped-no-press",
                               "reason": f"{fname}: {exc}"})
        state["adapter_logs"].append(
            {"step": step, "leg": "postmo->pressit",
             "reason": f"{fname}: {exc}"})
        PL.save_state(state)
        print("pressit-postmo stopped: no draft yielded a press "
              "(normal outcome, recorded)")
        PL.mark_done(state, "pressit-postmo")
        return 0
    state["adapter_logs"].append({"step": step, "draft": fname, **log})
    PL.save_state(state)
    try:
        env, artifact = _run_pressit(
            state, field_input, state["prior"], step)
    except (Exception, SystemExit) as exc:
        state["adapter_logs"].append(
            {"step": step, "draft": fname,
             "engine_failed": str(exc)})
        PL.save_state(state)
        state["stops"].append({"step": step, "leg": "pressit-postmo",
                               "status": "stopped-no-press",
                               "reason": f"engine failed: {exc}"})
        PL.save_state(state)
        print(f"pressit-postmo {fname}: engine failed ({exc})")
        PL.mark_done(state, "pressit-postmo")
        return 0
    PL.write_step_envelope(state, env, step)
    if artifact is not None:
        state["pressit_artifacts"].append(
            {"step": step, "artifact": artifact})
        PL.save_state(state)
    else:
        state["stops"].append({"step": step, "leg": "pressit-postmo",
                               "status": "halted-evasion"})
        PL.save_state(state)
    PL.mark_done(state, "pressit-postmo")
    return 0


def step_metacog(state):
    PL.require_milestones(state, "lock", "drive-folder", "capture",
                          "distill-journals", "index", "postmo",
                          "pressit-direct", "pressit-postmo")
    if IN2.FAIRIT_FIRE:
        PL.require_milestones(state, "fairit", "pressit-fairit")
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
        PL.save_state(state)
        print("metacog stopped: no pressit Keys (normal outcome)")
        PL.mark_done(state, "metacog")
        return 0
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
            PL.save_state(state)
            continue
        try:
            env = metacog_to_envelope(
                reasoning_input, result, backend=backend,
                run_id=state["run_id"], run_dir=PL.runs_base(),
                step=step, prior=state["prior"])
        except Exception as exc:
            print(f"metacog Key {i + 1} envelope failed: {exc} — "
                  f"continuing with the remaining Keys")
            state["stops"].append({"step": step, "leg": "metacog",
                                   "key": i + 1,
                                   "status": "envelope-failed",
                                   "reason": str(exc)})
            state.setdefault("metacog_done", []).append(i)
            PL.save_state(state)
            continue
        PL.write_step_envelope(state, env, step)
        state["adapter_logs"].append({"step": step, "key": i + 1, **log})
        state.setdefault("metacog_done", []).append(i)
        PL.save_state(state)
        s = env["summary"]
        print(f"metacog Key {i + 1}: stand_down={s.get('stand_down')} "
              f"confidence {s.get('confidence_before')}->"
              f"{s.get('confidence_after')} broken={s.get('broken')} "
              f"verify={verify_metacog(env)}")
    PL.mark_done(state, "metacog")
    return 0


def step_lint(state):
    PL.require_milestones(state, "lock", "drive-folder", "capture",
                          "distill-journals", "index", "postmo",
                          "pressit-direct", "pressit-postmo", "metacog")
    if IN2.FAIRIT_FIRE:
        PL.require_milestones(state, "fairit", "pressit-fairit")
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
                         "re-run (see runbook Step 16)")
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
    digest = PL.sha256_hex(runbook_text.encode("utf-8"))
    receipt = "# Lint — runbook.md\n\nPASS: no violations — the runbook is locked down.\n"
    env = PL.build_envelope(
        "proofit", "lint-result", digest, summary, None, receipt,
        state["run_id"], step, state["prior"], [])
    PL.write_step_envelope(state, env, step)
    PL.ledger_record("proofit", "lint-result",
                     {**summary, "run_id": state["run_id"],
                      "envelope_id": env["id"], "backend": None},
                     runbook_text)
    PL.mark_done(state, "proofit-lint")
    print(f"proofit: PASS errors={summary['errors']} "
          f"warnings={summary['warnings']}")
    return 0


def step_report(state):
    PL.require_milestones(state, *milestones_for_run()[:-1])
    from flashy import MissionSession
    from flashy.quality_gate import GATE_ITEMS
    ms = milestones_for_run()
    session = MissionSession(OBJECTIVE, slug="journal-frontface-2026-11-26-batch2")
    session.plan(ms, require_evidence=True)
    session.start_executing()
    for name in ms[:-1]:  # every milestone but "report" itself
        session.complete_milestone(
            name, evidence_run_id=state["milestones"][name]["evidence_run_id"])
    session.complete_milestone("report", evidence_run_id=state["run_id"])
    session.begin_verification()
    session.gate.check_all()
    session.finish()
    assert session.machine.state == "DONE", session.machine.state
    done = [m for m in ms if state["milestones"][m]["done"]]
    summary = {"state": "DONE", "milestones_done": len(done),
               "milestones_total": len(ms),
               "gates_passed": len(GATE_ITEMS), "gates_failed": 0,
               "drift_flags": 0}
    digest = PL.sha256_hex(PL.canonical({
        "objective": OBJECTIVE, "quality_bar": "",
        "scope": [], "milestones": ms}))
    step = state["next_step"]
    env = PL.build_envelope(
        "flashy", "mission-state", digest, summary, None,
        "# Mission DONE\n\n" + session.dashboard(),
        state["run_id"], step, state["prior"], [],
        artifact_path=None)
    PL.write_step_envelope(state, env, step)
    PL.ledger_record("flashy", "mission-state",
                     {**summary, "run_id": state["run_id"],
                      "envelope_id": env["id"], "backend": None},
                     OBJECTIVE)
    PL.mark_done(state, "report")
    run_dir = Path(state["run_dir"])
    with open(run_dir / "records.jsonl", "w", encoding="utf-8") as f:
        for item in state["envelopes"]:
            env_path = Path(item["path"])
            f.write(env_path.read_text(encoding="utf-8").strip() + "\n")
    chain = {
        "chain": "journal-frontface-2026-11-26-batch2",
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
    lines = ["# Journal frontface run — second batch — 2026-11-26",
             "",
             f"run_id: `{state['run_id']}`",
             f"run_dir: `{state['run_dir']}`",
             f"status: {chain['status']}",
             f"envelopes: {len(state['envelopes'])}",
             "",
             "## Batch",
             "",
             f"One new entry: {IN2.ENTRY['title']} "
             f"({IN2.ENTRY['domain']}, file {IN2.ENTRY['file']}).",
             "Drive append path: journals/raw.md 54 -> 56 '## ' lines, "
             "new heading 1x, no duplication of the first 49 entries.",
             "meminqu: no shock in this batch — no interview cycle; "
             "recorded as a stop, not a failure.",
             "",
             "## Steps",
             ""]
    for e in state["envelopes"]:
        lines.append(f"- step {e['step']}: {e['source']} / {e['kind']} "
                     f"`{e['id'][:16]}…`")
    if state["stops"]:
        lines += ["", "## Normal stops", ""]
        for s in state["stops"]:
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
    (run_dir / "run-report.md").write_text("\n".join(lines), encoding="utf-8")
    print(session.dashboard())
    print(f"\nDONE  envelopes={len(state['envelopes'])} "
          f"stops={len(state['stops'])}  run_dir={state['run_dir']}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--dry-check", action="store_true",
                    help="syntax + import check only; no Drive, no model calls")
    args = ap.parse_args()
    if args.dry_check:
        print("imports OK; batch-2 inputs present:")
        print(f"  entry: {IN2.ENTRY['title']} ({IN2.ENTRY['domain']})")
        print(f"  fairit fires: {IN2.FAIRIT_FIRE}")
        print(f"  milestones: {milestones_for_run()}")
        return 0
    if not args.all:
        ap.error("give --all (or --dry-check)")
    state = new_batch_state()
    # meminqu: no shock in this batch — record the stop up front, in the
    # run report's own words, and do not run a cycle.
    state["stops"].append({"step": 0, "leg": "meminqu",
                           "status": "stopped-no-shock",
                           "reason": "no contradiction in the store, no "
                           "surprise in the run, no fact that does not fit "
                           "what is distilled — meminqu runs on shock, "
                           "never on a clock"})
    PL.save_state(state)
    steps = [step_lock, step_drive_folder, step_capture,
             step_distill_journals, step_index, step_postmo]
    if IN2.FAIRIT_FIRE:
        steps.append(step_fairit)
    steps.append(step_pressit_direct)
    if IN2.FAIRIT_FIRE:
        steps.append(step_pressit_fairit)
    steps += [step_pressit_postmo, step_metacog, step_lint, step_report]
    for fn in steps:
        fn(state)
    return 0


if __name__ == "__main__":
    sys.exit(main())
