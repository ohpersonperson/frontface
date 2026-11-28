"""Live tests: real Heretic calls through the in-house backend.

Gated behind INHOUSE_LIVE=1 and skipped otherwise — each call
takes minutes on this VM (~1-3 tok/s). Run them when the server
is up:

    INHOUSE_LIVE=1 python3 -m pytest inhouse/tests/test_live.py -q

The server is started by the test session (HereticServer on
port 18080) and left running; stop it by hand afterwards.
"""

import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from inhouse.layerload import HereticServer, LayerLoadBackend  # noqa: E402

LIVE = os.environ.get("INHOUSE_LIVE") == "1"
REPO = Path(__file__).resolve().parent.parent.parent


@pytest.fixture(scope="module")
def server():
    if not LIVE:
        pytest.skip("live tests need INHOUSE_LIVE=1")
    srv = HereticServer()
    srv.start()
    yield srv


@pytest.fixture(scope="module")
def backend(server):
    return LayerLoadBackend(max_tokens=1024)


def test_smoke_no_thinking(backend):
    out = backend.complete(
        "You are a helpful assistant. Answer in one short sentence.",
        "Say hello in one word.")
    assert out.strip()
    # /no_think kills thinking in practice (0 reasoning chars in the
    # probe runs), but a stray fragment can leak — one smoke run showed
    # 22 chars. The invariant that matters is that thinking does not
    # burn the budget: reasoning stays a fragment, content is present,
    # and the call finishes in a handful of tokens.
    assert backend.last_stats["reasoning_chars"] <= 50
    assert backend.last_stats["completion_tokens"] < 30


def test_pressit_valid_json(backend):
    sys.path.insert(0, str(REPO / "ifs" / "src"))
    from pressit import FieldInput, run
    field = FieldInput(field=(REPO / "ollama-field.txt").read_text().strip())
    result = run(field, backend)
    assert result.ok, result.error
    assert 2 <= len(result.artifact["takes"]) <= 3
    assert 3 <= len(result.artifact["keys"]) <= 5
    assert len(result.artifact["collisions"]) >= 1
    assert backend.last_stats["reasoning_chars"] == 0


def test_metacog_valid_json(backend):
    sys.path.insert(0, str(REPO / "metacog" / "src"))
    from metacog import ReasoningInput, run
    inp = ReasoningInput(
        conclusion="The morning standup brief is always delivered by 07:39 ET.",
        reasoning=("The standup cron runs daily at 07:39 ET and has run "
                   "every day this month. No brief was ever late or "
                   "withheld, so the delivery is reliable."),
        evidence=["The standup cron is scheduled daily at 07:39 ET."],
        stated_confidence=90,
    )
    result = run(inp, backend)
    assert result.ok, result.error
    assert result.record["countermodel"]["text"]
    assert backend.last_stats["reasoning_chars"] == 0
