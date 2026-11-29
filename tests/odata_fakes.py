"""Shared fakes for OData tests: a static token provider and a routing transport."""

from __future__ import annotations

import httpx

from ifs_erp_mcp.odata.client import ODataClient
from ifs_erp_mcp.odata.settings import IfsSettings

SETTINGS = IfsSettings(
    base_url="https://ifs.example.com", client_id="mcp-reader", client_secret="s3cr3t", max_rows=5
)


class StaticTokens:
    def __init__(self) -> None:
        self.invalidated = 0
        self.issued = 0

    def token(self) -> str:
        self.issued += 1
        return f"tok{self.invalidated}"

    def invalidate(self) -> None:
        self.invalidated += 1


def make_client(handler, settings: IfsSettings = SETTINGS) -> tuple[ODataClient, StaticTokens]:
    tokens = StaticTokens()
    http = httpx.Client(transport=httpx.MockTransport(handler))
    client = ODataClient(settings, http=http, tokens=tokens, sleep=lambda _s: None)
    return client, tokens
