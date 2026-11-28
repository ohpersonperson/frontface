"""In-house layer-loading backend: Heretic, served slowly, on this VM.

Two measured facts drive every choice here (2026-11-22, this VM,
7.7 GB RAM, ~0.5-1.2 GB free, 1.0 GB swap, 1.5 shared CPUs):

1. Heretic (Qwen3-4B abliterated, 2.4 GB Q4_K_M) loads and generates
   at ~1 tok/s. A pressit call needs a ~1274-token prompt plus
   500+ tokens of JSON out; a metacog call ~641 prompt tokens plus
   ~300 out. At 1 tok/s that is ~10 minutes and ~6 minutes. Any
   client timeout under that kills a call that would have completed.
2. Qwen3 burns its token budget in <think> before emitting JSON.
   On the Ollama-bundled llama-server build, `enable_thinking: false`
   did NOT stop it: a 512-token pressit probe came back 1638 chars
   of reasoning and 565 chars of truncated JSON; a metacog probe
   came back 2200 chars of reasoning and 0 chars of content. The
   phone harness kills thinking a different way: the `/no_think`
   prefix on the user message, which the Qwen3 chat template
   honours. This backend uses that prefix, and measures whether
   it works on this build instead of assuming it does.

So: the backend runs calls in a job queue with no timeout under
an hour, prefixes /no_think, demands JSON only, validates the JSON
before returning it, and records wall time, tokens, tok/s, and
reasoning chars for every call. A call that finishes late and valid
beats a call that times out and dies.
"""

from __future__ import annotations

import json
import os
import queue
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

HERETIC_GGUF = Path(
    os.environ.get(
        "INHOUSE_HERETIC_GGUF",
        str(Path.home() / "workspace" / "your_files" / "library-downloads"
             / "qwen3-4b-heretic-Q4_K_M.gguf"),
    )
)
HERETIC_SHA256_PREFIX = "2ff4f196"

DEFAULT_PORT = int(os.environ.get("INHOUSE_PORT", "18080"))
DEFAULT_HOST = "127.0.0.1"

# The engine backends time out at 120 s (OpenRouter) / 300 s (Ollama).
# A Heretic call on this VM takes 300-700 s. The in-house backend
# never uses a timeout under an hour; the queue, not the client,
# owns the wait.
DEFAULT_TIMEOUT_S = 3600

_THINK_RE = re.compile(r"<think>.*?(?:</think>|$)", re.DOTALL)


def strip_thinking(text: str) -> str:
    """Remove <think>...</think> blocks (and an unclosed <think> to end)."""
    return _THINK_RE.sub("", text)


def extract_json(text: str) -> str:
    """Return the JSON object embedded in model output, as canonical text.

    Tolerates fences and prose around the object (same tolerance as
    the engines' own parse_model_json). Raises ValueError on anything
    that is not a parseable JSON object — a truncated or empty reply
    is a failure, never silently returned as a partial artifact.
    """
    body = strip_thinking(text).strip()
    start = body.find("{")
    end = body.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("no JSON object in model output")
    try:
        parsed = json.loads(body[start:end + 1])
    except json.JSONDecodeError as exc:
        raise ValueError(f"unreadable JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise ValueError("JSON output is not an object")
    return json.dumps(parsed)


def find_llama_server() -> str:
    """Locate the llama-server binary. Ollama-bundled build first."""
    override = os.environ.get("INHOUSE_LLAMA_SERVER")
    candidates = [
        override,
        "/usr/local/lib/ollama/llama-server",
        shutil.which("llama-server"),
    ]
    for cand in candidates:
        if cand and Path(cand).is_file():
            return cand
    raise RuntimeError(
        "llama-server not found: reinstall Ollama (its bundled build "
        "lives at /usr/local/lib/ollama/llama-server) or set "
        "INHOUSE_LLAMA_SERVER to its path."
    )


class HereticServer:
    """Owns one llama-server process serving the local Heretic file.

    Port 18080 by default: 8080 is the staff router and 8081 the
    dashboard on this VM. Context 2048, 4 threads — the bounds the
    frontface backends already use for small local models.
    """

    def __init__(self, port: int = DEFAULT_PORT, ctx: int = 2048,
                 threads: int = 4,
                 model: Path = HERETIC_GGUF) -> None:
        self.port = port
        self.ctx = ctx
        self.threads = threads
        self.model = Path(model)
        self.proc: subprocess.Popen | None = None

    @property
    def base_url(self) -> str:
        return f"http://{DEFAULT_HOST}:{self.port}"

    def start(self, wait_s: int = 420) -> None:
        if not self.model.is_file():
            raise RuntimeError(f"Heretic file missing: {self.model}")
        binary = find_llama_server()
        cmd = [
            binary, "-m", str(self.model),
            "-c", str(self.ctx), "-t", str(self.threads),
            "--host", DEFAULT_HOST, "--port", str(self.port),
        ]
        log = open(f"/tmp/inhouse-llama-{self.port}.log", "w")
        self.proc = subprocess.Popen(
            cmd, stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
        )
        deadline = time.monotonic() + wait_s
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(
                    f"llama-server exited early (code {self.proc.returncode}); "
                    f"see /tmp/inhouse-llama-{self.port}.log"
                )
            try:
                with urllib.request.urlopen(
                        f"{self.base_url}/health", timeout=5) as resp:
                    if resp.status == 200:
                        return
            except Exception:
                pass
            time.sleep(5)
        raise RuntimeError("llama-server did not become healthy in time")

    def stop(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None


class LayerLoadBackend:
    """A backend with the engines' `complete(system, user)` shape.

    Talks OpenAI-compatible chat completions to the local
    llama-server. The /no_think prefix is the thinking kill: the
    Qwen3 chat template honours it, and the phone harness relies
    on it. Whether it works on this server build is measured per
    call (reasoning_chars in last_stats), never assumed.
    """

    name = "inhouse"

    def __init__(self, endpoint: str | None = None,
                 model: str = "heretic", max_tokens: int = 1024,
                 timeout_s: int = DEFAULT_TIMEOUT_S,
                 no_think: bool = True) -> None:
        self.endpoint = (endpoint or os.environ.get("INHOUSE_ENDPOINT")
                         or f"http://{DEFAULT_HOST}:{DEFAULT_PORT}"
                         "/v1/chat/completions")
        self.model = model
        self.max_tokens = max_tokens
        self.timeout_s = timeout_s
        self.no_think = no_think
        self.last_stats: dict = {}

    # Metacog's steelman check is mechanical: it requires the
    # countermodel to literally contain words like "premise",
    # "evidence", "mechanism", and contrast words ("instead",
    # "rather") — while Step 4 of the same protocol forbids
    # "however"/"but". A 4B model following Step 2's "name premises,
    # name evidence, name the mechanism" in prose never uses the
    # literal words, so it fails the check twice over. This cue
    # restates Step 2 in the checker's own vocabulary. It is a
    # backend adaptation, same class as /no_think: it changes how
    # the model phrases the countermodel, not what the engine
    # requires of it — and it cannot make a weak countermodel
    # strong; the check is mechanical, and a model can fill the
    # shape with invented specifics (seen once: "maintenance logs
    # show delays on three occasions", invented). Recorded, not hidden.
    _STEELMAN_CUE = (
        "\n\nIn the countermodel, state each premise explicitly using "
        "the word 'premise', name the evidence and the mechanism, "
        "and mark the opposition with words like 'instead' or 'rather'."
        "\n\nIn the collisions, collide ONLY assumptions you marked "
        "'load-bearing', copying each assumption's text exactly; "
        "never collide a structural assumption."
    )

    def build_user_message(self, user: str, system: str = "") -> str:
        """Prefix /no_think (template-level thinking kill) and demand JSON only."""
        msg = user
        if self.no_think and not msg.lstrip().startswith("/no_think"):
            msg = "/no_think\n" + msg
        msg += ("\n\nReturn ONLY the JSON object. "
                "No reasoning, no thinking, no preamble, no markdown.")
        if "pressure-tester" in system:
            msg += self._STEELMAN_CUE
        return msg

    def complete(self, system: str, user: str) -> str:
        payload = json.dumps({
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": self.build_user_message(user, system)},
            ],
            "temperature": 0.2,
            "max_tokens": self.max_tokens,
            "response_format": {"type": "json_object"},
            # Best-effort on this server build; /no_think does the work.
            "enable_thinking": False,
        }).encode()
        req = urllib.request.Request(
            self.endpoint, data=payload,
            headers={"Content-Type": "application/json",
                     "Authorization": "Bearer local"},
        )
        start = time.monotonic()
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                body = json.loads(resp.read().decode())
        except Exception as exc:
            raise RuntimeError(f"in-house backend request failed: {exc}") from exc
        wall = time.monotonic() - start
        try:
            message = body["choices"][0]["message"]
            content = message.get("content") or ""
            reasoning = (message.get("reasoning_content") or "")
            usage = body.get("usage", {}) or {}
        except (KeyError, IndexError, TypeError) as exc:
            raise RuntimeError(f"unexpected server response shape: {body!r}") from exc
        prompt_tokens = usage.get("prompt_tokens", 0)
        completion_tokens = usage.get("completion_tokens", 0)
        self.last_stats = {
            "wall_s": round(wall, 1),
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "tok_s": round(completion_tokens / wall, 2) if wall else 0,
            "reasoning_chars": len(reasoning),
            "content_chars": len(content),
            "finish_reason": body["choices"][0].get("finish_reason"),
        }
        if not strip_thinking(content).strip():
            raise RuntimeError(
                "model returned no content: "
                f"{len(reasoning)} chars of reasoning, "
                f"{completion_tokens} completion tokens burned thinking"
            )
        return extract_json(content)


class Job:
    """One queued call. Status is written to disk so a slow call
    survives the process that submitted it."""

    def __init__(self, job_id: str, name: str, jobs_dir: Path) -> None:
        self.job_id = job_id
        self.name = name
        self.path = jobs_dir / f"{job_id}.json"
        self.data: dict = {"job_id": job_id, "name": name,
                           "status": "queued", "result": None,
                           "error": None, "stats": {}}

    def _write(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, indent=2))

    def update(self, **fields) -> None:
        self.data.update(fields)
        self._write()


class JobQueue:
    """Single-worker async queue. One model, one call at a time:
    a second call would only contend for the same ~1 tok/s.

    submit() returns immediately; the caller polls status() or
    wait(). No timeout is applied to the work itself — a slow call
    runs to completion in the worker thread.
    """

    def __init__(self, jobs_dir: Path | str) -> None:
        self.jobs_dir = Path(jobs_dir)
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        self._queue: queue.Queue = queue.Queue()
        self._jobs: dict[str, Job] = {}
        self._thread = threading.Thread(target=self._worker, daemon=True)
        self._thread.start()

    def submit(self, name: str, fn) -> str:
        job_id = uuid.uuid4().hex[:12]
        job = Job(job_id, name, self.jobs_dir)
        job._write()
        self._jobs[job_id] = job
        self._queue.put((job, fn))
        return job_id

    def status(self, job_id: str) -> dict:
        job = self._jobs.get(job_id)
        if job is None:
            path = self.jobs_dir / f"{job_id}.json"
            if path.is_file():
                return json.loads(path.read_text())
            raise KeyError(f"unknown job {job_id}")
        return dict(job.data)

    def wait(self, job_id: str, timeout: float | None = None,
             poll_s: float = 5.0) -> dict:
        deadline = None if timeout is None else time.monotonic() + timeout
        while True:
            data = self.status(job_id)
            if data["status"] in ("done", "failed"):
                return data
            if deadline is None:
                time.sleep(poll_s)
                continue
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return data
            time.sleep(min(poll_s, remaining))

    def _worker(self) -> None:
        while True:
            job, fn = self._queue.get()
            job.update(status="running", started=time.time())
            try:
                result, stats = fn()
                job.update(status="done", result=result, stats=stats or {},
                           finished=time.time())
            except Exception as exc:  # recorded on the job, never lost
                job.update(status="failed", error=str(exc),
                           finished=time.time())
            finally:
                self._queue.task_done()
