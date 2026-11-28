"""CLI for the in-house layer-loading backend.

    python3 -m inhouse.cli serve            # start Heretic + HTTP job queue on 18081
    python3 -m inhouse.cli smoke            # tiny prompt: does /no_think kill thinking?
    python3 -m inhouse.cli run-pressit field.txt
    python3 -m inhouse.cli run-metacog reasoning.txt

Every engine run goes through the JobQueue in a worker thread, so
the caller never sits on a socket waiting 10 minutes: submit, poll,
collect valid JSON when it finishes. The HTTP service is the same
queue over localhost (127.0.0.1:18081): POST /jobs, GET /jobs/<id>.

No model is downloaded here. The Heretic file must already be on
disk (see inhouse.layerload.HERETIC_GGUF) and llama-server must be
findable (Ollama's bundled build, or INHOUSE_LLAMA_SERVER).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "ifs" / "src"))
sys.path.insert(0, str(REPO / "metacog" / "src"))

from inhouse.layerload import (  # noqa: E402
    DEFAULT_PORT, HereticServer, JobQueue, LayerLoadBackend,
)

JOBS_DIR = REPO / "inhouse" / "runs"
HTTP_PORT = 18081


def ensure_server() -> HereticServer:
    """Reuse a healthy server on the default port, else start one."""
    server = HereticServer(port=DEFAULT_PORT)
    try:
        with urllib.request.urlopen(f"{server.base_url}/health",
                                    timeout=5) as resp:
            if resp.status == 200:
                print(f"reusing Heretic server at {server.base_url}")
                return server
    except Exception:
        pass
    print(f"starting Heretic server at {server.base_url} ...", flush=True)
    server.start()
    print("server healthy", flush=True)
    return server


def pressit_job(field_file: Path, backend: LayerLoadBackend):
    from pressit import FieldInput, run
    field = FieldInput(field=field_file.read_text().strip())
    result = run(field, backend)
    if not result.ok:
        raise RuntimeError(result.error)
    a = result.artifact
    return a, {
        "takes": len(a["keys"]) and len(a["takes"]),
        "collisions": len(a["collisions"]),
        "keys": len(a["keys"]),
        "backend": backend.last_stats,
    }


def metacog_job(reasoning_file: Path, backend: LayerLoadBackend):
    from metacog import ReasoningInput, run, to_collision_record
    text = reasoning_file.read_text()
    conclusion, reasoning, evidence, confidence = "", "", [], None
    section = None
    for line in text.splitlines():
        upper = line.strip().upper()
        if upper.startswith("CONCLUSION:"):
            conclusion = line.split(":", 1)[1].strip()
            section = "conclusion"
        elif upper.startswith("REASONING:"):
            reasoning = line.split(":", 1)[1].strip()
            section = "reasoning"
        elif upper.startswith("EVIDENCE:"):
            section = "evidence"
        elif upper.startswith("CONFIDENCE:"):
            try:
                confidence = int(line.split(":", 1)[1].strip())
            except ValueError:
                confidence = None
            section = None
        elif section == "evidence" and line.strip():
            evidence.append(line.strip().lstrip("- "))
        elif section == "reasoning" and line.strip():
            reasoning += " " + line.strip()
        elif section == "conclusion" and line.strip():
            conclusion += " " + line.strip()
    inp = ReasoningInput(conclusion=conclusion, reasoning=reasoning,
                         evidence=evidence, stated_confidence=confidence)
    result = run(inp, backend)
    if not result.ok:
        raise RuntimeError(result.error)
    rec = result.record
    rendered = None if rec.get("stand_down") else to_collision_record(rec).render()
    return {"record": rec, "rendered": rendered}, {
        "stand_down": rec.get("stand_down", False),
        "triggers": rec.get("triggers", []),
        "assumptions": len(rec.get("assumptions", [])),
        "collisions": len(rec.get("collisions", [])),
        "confidence_before": rec.get("confidence_before"),
        "confidence_after": rec.get("confidence_after"),
        "backend": backend.last_stats,
    }


def cmd_smoke(args) -> int:
    server = ensure_server()
    try:
        backend = LayerLoadBackend(max_tokens=60)
        out = backend.complete(
            "You are a helpful assistant. Answer in one short sentence.",
            "Say hello in one word.")
        print(f"content: {out!r}")
        print(f"stats: {json.dumps(backend.last_stats)}")
        return 0
    finally:
        pass  # server stays up for the next call; stop it by hand


def cmd_run(args, tool: str) -> int:
    server = ensure_server()
    queue = JobQueue(JOBS_DIR)
    backend = LayerLoadBackend(
        max_tokens=1024 if tool == "pressit" else 768)
    path = Path(args.input)
    if tool == "pressit":
        job_id = queue.submit(f"pressit:{path.name}",
                              lambda: pressit_job(path, backend))
    else:
        job_id = queue.submit(f"metacog:{path.name}",
                              lambda: metacog_job(path, backend))
    print(f"job {job_id} queued ({tool}); polling every 30 s ...", flush=True)
    started = time.monotonic()
    while True:
        data = queue.wait(job_id, timeout=30)
        elapsed = time.monotonic() - started
        print(f"[{elapsed:.0f}s] {data['status']}", flush=True)
        if data["status"] in ("done", "failed"):
            print(json.dumps(data, indent=2, default=str))
            return 0 if data["status"] == "done" else 1


class Handler(BaseHTTPRequestHandler):
    queue: JobQueue | None = None
    backend: LayerLoadBackend | None = None

    def _send(self, code: int, payload: dict) -> None:
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):  # noqa: N802
        if self.path != "/jobs":
            self._send(404, {"error": "unknown path"})
            return
        try:
            spec = json.loads(self.rfile.read(
                int(self.headers.get("Content-Length", "0"))))
            tool, path = spec["tool"], Path(spec["input_file"])
            if tool == "pressit":
                job_id = self.queue.submit(
                    f"pressit:{path.name}",
                    lambda: pressit_job(path, self.backend))
            elif tool == "metacog":
                job_id = self.queue.submit(
                    f"metacog:{path.name}",
                    lambda: metacog_job(path, self.backend))
            else:
                self._send(400, {"error": f"unknown tool {tool!r}"})
                return
            self._send(202, {"job_id": job_id})
        except Exception as exc:
            self._send(400, {"error": str(exc)})

    def do_GET(self):  # noqa: N802
        parts = self.path.strip("/").split("/")
        if len(parts) == 2 and parts[0] == "jobs":
            try:
                self._send(200, self.queue.status(parts[1]))
            except KeyError:
                self._send(404, {"error": "unknown job"})
            return
        self._send(404, {"error": "unknown path"})

    def log_message(self, *args):  # keep the console clean
        pass


def cmd_serve(args) -> int:
    ensure_server()
    queue = JobQueue(JOBS_DIR)
    backend = LayerLoadBackend(max_tokens=1024)
    Handler.queue = queue
    Handler.backend = backend
    httpd = ThreadingHTTPServer(("127.0.0.1", HTTP_PORT), Handler)
    print(f"in-house queue on http://127.0.0.1:{HTTP_PORT} "
          f"(POST /jobs, GET /jobs/<id>). Ctrl-C to stop.")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="In-house layer-loading backend.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("serve")
    sub.add_parser("smoke")
    p = sub.add_parser("run-pressit")
    p.add_argument("input")
    p = sub.add_parser("run-metacog")
    p.add_argument("input")
    args = ap.parse_args()
    if args.cmd == "serve":
        return cmd_serve(args)
    if args.cmd == "smoke":
        return cmd_smoke(args)
    return cmd_run(args, args.cmd.replace("run-", ""))


if __name__ == "__main__":
    sys.exit(main())
