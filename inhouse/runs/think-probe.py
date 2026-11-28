"""Thinking-kill probe: does /no_think stop Qwen3 thinking on this build?

Variants, same tiny prompt, max_tokens 60:
  A: no prefix, enable_thinking False (replicates the earlier failure)
  B: /no_think prefix only
  C: /no_think + enable_thinking False (what LayerLoadBackend does)
Writes results to think-probe.json next to this file.
"""
import json
import time
import urllib.request
from pathlib import Path

URL = "http://127.0.0.1:18080/v1/chat/completions"
SYSTEM = "You are a helpful assistant. Answer in one short sentence."
USER = "Say hello in one word."


def call(name, user, enable_thinking):
    payload = json.dumps({
        "model": "heretic",
        "messages": [{"role": "system", "content": SYSTEM},
                     {"role": "user", "content": user}],
        "temperature": 0.2,
        "max_tokens": 60,
        "enable_thinking": enable_thinking,
    }).encode()
    req = urllib.request.Request(URL, data=payload,
                                 headers={"Content-Type": "application/json",
                                          "Authorization": "Bearer local"})
    start = time.monotonic()
    with urllib.request.urlopen(req, timeout=600) as resp:
        body = json.loads(resp.read().decode())
    wall = time.monotonic() - start
    msg = body["choices"][0]["message"]
    usage = body.get("usage", {})
    return {
        "variant": name,
        "wall_s": round(wall, 1),
        "prompt_tokens": usage.get("prompt_tokens"),
        "completion_tokens": usage.get("completion_tokens"),
        "tok_s": round(usage.get("completion_tokens", 0) / wall, 2) if wall else 0,
        "reasoning_chars": len(msg.get("reasoning_content") or ""),
        "content": msg.get("content") or "",
        "finish_reason": body["choices"][0].get("finish_reason"),
    }


results = [
    call("A baseline (no prefix, enable_thinking False)", USER, False),
    call("B /no_think only", "/no_think\n" + USER, True),
    call("C /no_think + enable_thinking False", "/no_think\n" + USER, False),
]
for r in results:
    print(f"{r['variant']}: wall={r['wall_s']}s tokens={r['completion_tokens']} "
          f"tok/s={r['tok_s']} reasoning_chars={r['reasoning_chars']} "
          f"content={r['content']!r}")
Path(__file__).with_name("think-probe.json").write_text(
    json.dumps(results, indent=2))
