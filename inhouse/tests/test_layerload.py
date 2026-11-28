"""Unit tests for the in-house layer-loading backend.

No model needed: prompt building, JSON extraction, thinking
stripping, and the job queue are all tested with fakes. Live
tests (real Heretic, real calls) are in test_live.py and gated
behind INHOUSE_LIVE=1 — they take minutes per call on this VM.
"""

import json
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from inhouse.layerload import (
    JobQueue, LayerLoadBackend, extract_json, strip_thinking,
)


def test_strip_thinking_removes_block():
    assert strip_thinking('{"a": 1}<think>reasoning</think>{"b": 2}') == \
        '{"a": 1}{"b": 2}'


def test_strip_thinking_unclosed_block_dropped():
    assert strip_thinking('{"a": 1}<think>never ends') == '{"a": 1}'


def test_strip_thinking_no_block_unchanged():
    assert strip_thinking('{"a": 1}') == '{"a": 1}'


def test_extract_json_plain():
    assert extract_json('{"a": 1}') == '{"a": 1}'


def test_extract_json_fenced_and_prose():
    out = extract_json('Here it is:\n```json\n{"a": 1}\n```\nDone.')
    assert json.loads(out) == {"a": 1}


def test_extract_json_strips_thinking_first():
    out = extract_json('<think>hmm</think>\n{"a": 1}')
    assert json.loads(out) == {"a": 1}


def test_extract_json_truncated_raises():
    try:
        extract_json('{"a": 1, "b": ')
    except ValueError:
        return
    raise AssertionError("truncated JSON must raise ValueError")


def test_extract_json_empty_raises():
    try:
        extract_json('no json here at all')
    except ValueError:
        return
    raise AssertionError("empty output must raise ValueError")


def test_extract_json_non_object_raises():
    try:
        extract_json('[1, 2, 3]')
    except ValueError:
        return
    raise AssertionError("non-object JSON must raise ValueError")


def test_backend_builds_no_think_message():
    backend = LayerLoadBackend(endpoint="http://127.0.0.1:1/v1/chat/completions")
    msg = backend.build_user_message("answer this")
    assert msg.startswith("/no_think\n"), msg
    assert "Return ONLY the JSON object" in msg


def test_backend_no_think_not_doubled():
    backend = LayerLoadBackend(endpoint="http://127.0.0.1:1/v1/chat/completions")
    msg = backend.build_user_message("/no_think\nanswer this")
    assert msg.count("/no_think") == 1


def test_backend_no_think_off():
    backend = LayerLoadBackend(
        endpoint="http://127.0.0.1:1/v1/chat/completions", no_think=False)
    assert not backend.build_user_message("answer").startswith("/no_think")


def test_backend_steelman_cue_only_for_metacog():
    backend = LayerLoadBackend(endpoint="http://127.0.0.1:1/v1/chat/completions")
    metacog = backend.build_user_message(
        "answer", system="You are a reasoning pressure-tester.")
    assert "state each premise explicitly" in metacog
    pressit = backend.build_user_message(
        "answer", system="You are IFS v1.0 (Iterative Field Synthesis).")
    assert "state each premise explicitly" not in pressit
    assert pressit.startswith("/no_think\n")


def test_queue_slow_call_not_killed(tmp_path):
    """A slow call is not killed by a short poll: the queue owns the
    wait, the caller only polls status."""
    queue = JobQueue(tmp_path / "jobs")
    slow = threading.Event()

    def work():
        time.sleep(3)
        slow.set()
        return {"ok": True}, {"wall_s": 3}

    job_id = queue.submit("slow", work)
    # Poll with a 1 s timeout: must return "running", not kill the job.
    data = queue.wait(job_id, timeout=1)
    assert data["status"] == "running"
    assert not slow.is_set()
    data = queue.wait(job_id, timeout=10)
    assert data["status"] == "done"
    assert data["result"] == {"ok": True}
    assert slow.is_set()


def test_queue_failure_recorded_not_lost(tmp_path):
    queue = JobQueue(tmp_path / "jobs")

    def boom():
        raise RuntimeError("boom")

    job_id = queue.submit("boom", boom)
    data = queue.wait(job_id, timeout=10)
    assert data["status"] == "failed"
    assert "boom" in data["error"]


def test_queue_jobs_persist_to_disk(tmp_path):
    queue = JobQueue(tmp_path / "jobs")
    job_id = queue.submit("x", lambda: ({"ok": True}, {}))
    data = queue.wait(job_id, timeout=10)
    assert data["status"] == "done"
    on_disk = json.loads((tmp_path / "jobs" / f"{job_id}.json").read_text())
    assert on_disk["status"] == "done"


def test_queue_unknown_job_raises(tmp_path):
    queue = JobQueue(tmp_path / "jobs")
    try:
        queue.status("nope-nope-nope")
    except KeyError:
        return
    raise AssertionError("unknown job must raise KeyError")
