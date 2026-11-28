#!/usr/bin/env python3
"""Dry-run the offline pipeline steps against a LOCAL store.

Proves the machinery (memdate capture/distill/index, meminqu, postmo,
fairit, proofit lint, envelope building/verification) before the real
run touches Drive or spends a model call. No engine steps run here:
pressit/metacog run once, in the real run only.

- Ledger lines go to a temp dir (FRONTFACE_LEDGER_DIR), never the real
  ~/.frontface ledgers.
- The run dir gets a DRY_RUN marker; no run report is written, so this
  run can never be mistaken for the real one.
- The memdate store is a temp local directory, discarded after.
"""
import json
import os
import sys
import tempfile
from types import SimpleNamespace

RUN_HOME = os.path.expanduser("~/workspace/frontface/journal-runs")
sys.path.insert(0, RUN_HOME)
sys.path.insert(0, os.path.expanduser("~/workspace/frontface/memdate/src"))

TMP = tempfile.mkdtemp(prefix="journal-dryrun-")
os.environ["FRONTFACE_LEDGER_DIR"] = os.path.join(TMP, "ledger")

import pipeline as P  # noqa: E402
from memdate import MemoryConfig, default_adapter  # noqa: E402


def local_store():
    cfg = MemoryConfig(root=os.path.join(TMP, "store"),
                       domains=P.DOMAINS)
    return cfg, default_adapter(cfg.root)


P.get_store = local_store

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail else ""))
    if not cond:
        failures.append(name)


def main():
    P.step_lock(None)
    state = P.load_state()
    Path = __import__("pathlib").Path
    (Path(state["run_dir"]) / "DRY_RUN").write_text(
        "dry run — local store, no Drive, no model calls; "
        "drive-folder and engine milestones stubbed\n")
    P.step_canon(None)
    # The Drive folder is replaced by the local store in this run.
    # Reload first: step_canon saved state after our earlier load.
    state = P.load_state()
    P.mark_done(state, "drive-folder")
    P.step_capture(None)
    for d in P.DOMAINS:
        P.step_distill(SimpleNamespace(distill=d))
    P.step_index(None)
    P.step_meminqu(None)
    P.step_postmo(None)
    P.step_fairit(None)
    # Engine steps (pressit/metacog) are real-run only; stub their
    # milestones so --lint's guard can be exercised in this run.
    state = P.load_state()
    for m in ("pressit-direct", "pressit-fairit", "pressit-postmo",
              "metacog"):
        P.mark_done(state, m)
    P.step_lint(None)

    state = P.load_state()
    # -- verify the store --
    # Each capture writes TWO "## " lines: memdate's own timestamp
    # heading plus the entry's title heading. Reference carries 9 more
    # inside the Standard. meminqu adds 1 per domain.
    cfg, store = local_store()
    for domain, want in (("journals", 26 * 2 + 1),
                         ("creative", 19 * 2 + 1),
                         ("reference", 4 * 2 + 9 + 1)):
        raw = store.read(f"{domain}/raw.md") or ""
        heads = [l for l in raw.split("\n") if l.startswith("## ")]
        check(f"{domain}/raw.md headings == {want}", len(heads) == want,
              f"got {len(heads)}")
        check(f"{domain}/distilled.md exists",
              store.exists(f"{domain}/distilled.md"))
    # Every entry title must appear as its own heading in the right domain.
    import json as _json
    from pathlib import Path as _Path
    manifest = _json.loads((_Path(RUN_HOME) / "manifest.json").read_text())
    for entry in manifest["entries"]:
        raw = store.read(f"{entry['domain']}/raw.md") or ""
        check(f"title present: {entry['title']}",
              f"## {entry['title']}" in raw)
    check("INDEX exists", store.exists("INDEX-cross-domain.md"))
    check("forced captures == 1 (Journal 2026-11-16, 'overall,')",
          state["forced_captures"] == ["Journal — 2026-11-16"],
          str(state["forced_captures"]))
    # meminqu entries landed: 3 more headings per raw (one per domain)
    raw_j = store.read("journals/raw.md")
    check("meminqu entry in journals/raw.md",
          "### Inquiry capture — journals" in raw_j)
    # -- verify envelopes --
    from fairit.envelope import verify_envelope as v_fairit
    from postmo.envelope import verify_envelope as v_postmo
    n_hand = 0
    for item in state["envelopes"]:
        env = json.loads(Path(item["path"]).read_text())
        # recompute id per INTEROP 1.2
        recomputed = P.envelope_id(
            env["v"], env["ts"], env["source"], env["kind"],
            env["run_id"], env["input_digest"], env["summary"])
        if env["source"] in ("memdate", "meminqu", "proofit", "flashy"):
            n_hand += 1
            check(f"envelope {item['step']} {env['source']} id recomputes",
                  recomputed == env["id"])
        elif env["source"] == "fairit":
            check(f"envelope {item['step']} fairit verifies",
                  v_fairit(env))
        elif env["source"] == "postmo":
            check(f"envelope {item['step']} postmo verifies",
                  v_postmo(env))
    print(f"hand-built envelopes verified: {n_hand}")
    print(f"total envelopes: {len(state['envelopes'])}")
    print(f"run_dir: {state['run_dir']}")
    print(f"temp store: {TMP}")
    # -- bounding checks (2026-11-26) --
    # A simulated 0-Takes engine failure must be a recorded stop, not a
    # run abort — the failure class that killed the 23:12 live-test run.
    _orig_run_pressit = P._run_pressit

    def _raise_takes(state, field_input, prior, step):
        raise SystemExit("pressit run failed: 0 valid Takes")

    P._run_pressit = _raise_takes
    try:
        ret = P.step_pressit_direct(None)
        state = P.load_state()
        check("bounding: direct leg returns 0 on engine failure",
              ret == 0, f"got {ret}")
        check("bounding: direct leg records stopped-engine-failure",
              any(s.get("leg") == "pressit-direct"
                  and s.get("status") == "stopped-engine-failure"
                  and "0 valid Takes" in s.get("reason", "")
                  for s in state["stops"]))
        check("bounding: direct milestone done after engine failure",
              state["milestones"]["pressit-direct"]["done"])
        ret = P.step_pressit_fairit(None)
        state = P.load_state()
        check("bounding: fairit leg returns 0 on engine failure",
              ret == 0, f"got {ret}")
        check("bounding: fairit leg records stopped-engine-failure",
              any(s.get("leg") == "pressit-fairit"
                  and s.get("status") == "stopped-engine-failure"
                  and "0 valid Takes" in s.get("reason", "")
                  for s in state["stops"]))
        check("bounding: fairit milestone done after engine failure",
              state["milestones"]["pressit-fairit"]["done"])
    finally:
        P._run_pressit = _orig_run_pressit

    def _boom(args):
        raise SystemExit("boom")

    def _refuse(args):
        raise SystemExit("refusing: milestones not done yet: ['canon']")

    def _clean_exit(args):
        raise SystemExit(0)

    n_before = len(P.load_state()["stops"])
    ret = P._run_bounded("test-boom", _boom, None)
    state = P.load_state()
    check("bounding: driver returns 1 on a raising step", ret == 1,
          f"got {ret}")
    check("bounding: driver records step-failed",
          any(s.get("leg") == "test-boom"
              and s.get("status") == "step-failed"
              for s in state["stops"]))
    ret = P._run_bounded("test-refuse", _refuse, None)
    state = P.load_state()
    check("bounding: driver returns 1 on a refusal", ret == 1,
          f"got {ret}")
    check("bounding: driver records step-refused, not step-failed",
          any(s.get("leg") == "test-refuse"
              and s.get("status") == "step-refused"
              for s in state["stops"]))
    n_before = len(P.load_state()["stops"])
    ret = P._run_bounded("test-clean", _clean_exit, None)
    check("bounding: SystemExit(0) is not a failure",
          ret == 0 and len(P.load_state()["stops"]) == n_before,
          f"ret={ret}")
    # A run with a missing milestone must still produce a report.
    state = P.load_state()
    state["milestones"]["metacog"] = {"done": False,
                                      "evidence_run_id": None}
    P.save_state(state)
    ret = P.step_report(None)
    state = P.load_state()
    run_dir = Path(state["run_dir"])
    report_text = (run_dir / "run-report.md").read_text()
    check("bounding: partial run-report.md exists with status partial",
          (run_dir / "run-report.md").exists()
          and "status: partial" in report_text)
    chain = json.loads((run_dir / "chain.json").read_text())
    check("bounding: partial chain.json status == partial",
          chain["status"] == "partial", chain["status"])
    check("bounding: partial chain names the root failure",
          chain["stopped_at_step"] is not None
          and chain["error"] is not None)
    check("bounding: partial report milestone done",
          state["milestones"]["report"]["done"])
    last_env = json.loads(
        Path(state["envelopes"][-1]["path"]).read_text())
    check("bounding: partial mission-state envelope id recomputes",
          P.envelope_id(last_env["v"], last_env["ts"],
                        last_env["source"], last_env["kind"],
                        last_env["run_id"], last_env["input_digest"],
                        last_env["summary"]) == last_env["id"])
    # -- bounding checks, council build orders (2026-11-28) --
    # Order 1: a failed lock step must still produce a report naming
    # the lock failure — the report step no longer guards on lock.
    state = P.load_state()
    state["milestones"]["lock"] = {"done": False,
                                   "evidence_run_id": None}
    P.save_state(state)
    ret = P.step_report(None)
    state = P.load_state()
    run_dir = Path(state["run_dir"])
    report_text = (run_dir / "run-report.md").read_text()
    check("bounding: lock-failure still writes run-report.md",
          ret == 0 and (run_dir / "run-report.md").exists()
          and "status: partial" in report_text,
          f"ret={ret}")
    check("bounding: lock-failure report names the failed lock",
          "- lock" in report_text)
    chain = json.loads((run_dir / "chain.json").read_text())
    check("bounding: lock-failure chain.json names the missing lock",
          chain["status"] == "partial"
          and "lock" in chain.get("missing_milestones", []),
          str(chain.get("missing_milestones")))
    # Order 2(a): a failed pressit leg appears under Failed steps, not
    # Normal stops. The stopped-engine-failure stops recorded above
    # (direct + fairit legs) are the test data.
    failed_section = report_text.split("## Failed steps")[1].split("## ")[0] \
        if "## Failed steps" in report_text else ""
    check("bounding: failed leg appears under Failed steps",
          "pressit-direct" in failed_section
          and "pressit-fairit" in failed_section
          and "stopped-engine-failure" in failed_section,
          failed_section[:200])
    # Order 2(b): metacog narrowing is a recorded stop, not a log line
    # — and recording it twice does not duplicate it.
    state = P.load_state()
    recorded = P._record_narrowing(state, 4)
    state = P.load_state()
    check("bounding: narrowing stop recorded",
          recorded and any(s.get("status") == "stopped-narrowed"
                           and "pressit-fairit" in s.get("reason", "")
                           for s in state["stops"]))
    recorded_again = P._record_narrowing(state, 4)
    state = P.load_state()
    check("bounding: narrowing stop is not duplicated",
          recorded_again is False
          and sum(1 for s in state["stops"]
                  if s.get("status") == "stopped-narrowed") == 1)
    ret = P.step_report(None)
    report_text = (Path(state["run_dir"]) / "run-report.md").read_text()
    check("bounding: narrowing stop visible in the report",
          "stopped-narrowed" in report_text)
    # Order 1: a corrupt state file must still produce a report naming
    # the unreadable state. Restore the state file afterwards.
    state = P.load_state()
    state_path = Path(state["run_dir"]) / "run-state.json"
    saved_state_text = state_path.read_text()
    state_path.write_text("{corrupt json", encoding="utf-8")
    try:
        ret = P.step_report(None)
        report_text = (Path(state["run_dir"]) / "run-report.md").read_text()
        check("bounding: corrupt state still writes run-report.md",
              ret == 0 and "state file could not be loaded" in report_text,
              f"ret={ret}")
        chain = json.loads(
            (Path(state["run_dir"]) / "chain.json").read_text())
        check("bounding: corrupt-state chain.json names the failure",
              chain["status"] == "partial"
              and "could not be loaded" in (chain.get("error") or ""))
    finally:
        state_path.write_text(saved_state_text, encoding="utf-8")
    # Order 1: the state-unreadable writer itself. The absent-state
    # end-to-end path cannot be exercised in dry_run — load_state()
    # falls back to the previous run's state file when only the newest
    # is absent — so test the writer directly.
    ret = P._report_state_unreadable(Path(state["run_dir"]),
                                     "no run-state.json found")
    report_text = (Path(state["run_dir"]) / "run-report.md").read_text()
    check("bounding: state-unreadable writer names the failure",
          ret == 0 and "state file could not be loaded" in report_text
          and "no run-state.json found" in report_text,
          f"ret={ret}")
    chain = json.loads((Path(state["run_dir"]) / "chain.json").read_text())
    check("bounding: state-unreadable chain.json is partial",
          chain["status"] == "partial"
          and "could not be loaded" in (chain.get("error") or ""))
    if failures:
        print(f"DRY RUN FAILED: {len(failures)} checks")
        sys.exit(1)
    print("DRY RUN PASSED")


if __name__ == "__main__":
    main()
