"""Record and replay OData HTTP exchanges as JSON "cassettes".

* :class:`RecordingTransport` wraps a real transport, stores every API exchange and
  never writes the token request, the ``Authorization`` header or any credential.
* :class:`ReplayTransport` serves a cassette strictly: a request that is not in the
  cassette fails the test instead of silently hitting the network.

Requests are matched on method, path and the sorted query string.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode

import httpx


def request_key(request: httpx.Request) -> str:
    query = urlencode(sorted(parse_qsl(request.url.query.decode(), keep_blank_values=True)))
    return f"{request.method} {request.url.path}?{query}"


class UnmatchedRequestError(AssertionError):
    pass


class ReplayTransport(httpx.BaseTransport):
    def __init__(self, path: str | Path) -> None:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        self.interactions: dict[str, dict[str, Any]] = {
            i["request"]: i["response"] for i in data["interactions"]
        }
        self.served: list[str] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/openid-connect/token"):
            return httpx.Response(200, json={"access_token": "replay", "expires_in": 3600})
        key = request_key(request)
        if key not in self.interactions:
            raise UnmatchedRequestError(f"no recorded response for {key}")
        self.served.append(key)
        resp = self.interactions[key]
        return httpx.Response(resp["status"], json=resp.get("json"))


class RecordingTransport(httpx.BaseTransport):
    def __init__(self, inner: httpx.BaseTransport, path: str | Path) -> None:
        self.inner = inner
        self.path = Path(path)
        self.interactions: list[dict[str, Any]] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        response = self.inner.handle_request(request)
        if request.url.path.endswith("/openid-connect/token"):
            return response  # never persist credentials or tokens
        response.read()
        self.interactions.append(
            {
                "request": request_key(request),
                "response": {"status": response.status_code, "json": response.json()},
            }
        )
        return response

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"interactions": self.interactions}
        self.path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
