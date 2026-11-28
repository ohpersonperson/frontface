"""OpenRouter backend for the frontface engines, authenticated by surrogate.

Mirrors the shipped ``OpenRouterBackend.complete`` exactly — same endpoint
(https://openrouter.ai/api/v1/chat/completions), same payload (model,
system+user messages, temperature 0.2, response_format json_object),
same response parsing — but it never touches a raw API key. The
credential is attached by ``dynamic_credentials`` from the Muse
connector store: ``add_surrogate_to_request`` puts an ``hsurr:``
surrogate on the request and Sentinel swaps it for the real key on
approved egress to openrouter.ai only. No key is read from the
environment, written to a file, or logged.

Model: the free-tier Nemotron named in the metacog README example,
``nvidia/nemotron-3-ultra-550b-a55b:free`` — $0. If OpenRouter rejects
the model, the call fails loudly; there is no silent fallback to the
stub backend. A stub must never pass as a real interrogation.
"""
from __future__ import annotations

import json
import sys
import urllib.request

sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")

from dynamic_credentials import (  # noqa: E402
    add_surrogate_to_request,
    dynamic_credential_entry,
    url_with_surrogate_query_param,
)

CREDENTIAL = "custom.openrouter"
ALLOWED_HOSTS = ("openrouter.ai",)
DEFAULT_MODEL = "nvidia/nemotron-3-ultra-550b-a55b:free"


class SurrogateOpenRouterBackend:
    """OpenRouter chat completions via the stored connector credential."""

    name = "openrouter"
    ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"

    def __init__(self, model: str | None = None,
                 endpoint: str | None = None) -> None:
        self.model = model or DEFAULT_MODEL
        self.endpoint = endpoint or self.ENDPOINT
        # Learn the credential placement once, up front, so a bad
        # placement fails before any engine work starts.
        entry = dynamic_credential_entry(CREDENTIAL)
        self._placement = entry.get("placement")

    def complete(self, system: str, user: str) -> str:
        payload = json.dumps({
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
        }).encode()
        url = self.endpoint
        headers = {"Content-Type": "application/json"}
        if self._placement == "bearer_header":
            req = urllib.request.Request(url, data=payload, headers=headers)
            add_surrogate_to_request(
                req, CREDENTIAL, allowed_hosts=ALLOWED_HOSTS)
        elif (isinstance(self._placement, dict)
              and isinstance(self._placement.get("query_param"), str)):
            url = url_with_surrogate_query_param(
                url, CREDENTIAL, allowed_hosts=ALLOWED_HOSTS)
            req = urllib.request.Request(url, data=payload, headers=headers)
        else:
            raise RuntimeError(
                f"unsupported OpenRouter credential placement: "
                f"{self._placement!r}")
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                body = json.loads(resp.read().decode())
        except Exception as exc:
            raise RuntimeError(f"OpenRouter request failed: {exc}") from exc
        try:
            return body["choices"][0]["message"]["content"]
        except (KeyError, IndexError) as exc:
            raise RuntimeError(
                f"Unexpected OpenRouter response shape: {body!r}") from exc
