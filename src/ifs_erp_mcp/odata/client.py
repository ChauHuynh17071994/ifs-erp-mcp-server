"""Read-only HTTP client for IFS Cloud OData projections.

* Bearer token from :class:`TokenProvider`; on a 401 the token is refreshed once.
* Follows server-driven paging (``@odata.nextLink``) until ``max_rows`` is reached.
* Only GET requests are ever issued.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx

from .auth import TokenProvider
from .query import Query
from .settings import IfsSettings


class ODataError(RuntimeError):
    """An OData request failed. Safe to show to the model (no tokens or bodies)."""

    def __init__(self, status: int | None, message: str) -> None:
        super().__init__(message)
        self.status = status


@dataclass
class Page:
    rows: list[dict[str, Any]]
    truncated: bool


class ODataClient:
    def __init__(
        self,
        settings: IfsSettings,
        http: httpx.Client | None = None,
        tokens: TokenProvider | None = None,
    ) -> None:
        self.settings = settings
        self.http = http or httpx.Client(timeout=settings.timeout_s)
        self.tokens = tokens or TokenProvider(settings, self.http)

    def get(self, service: str, entity_set: str, query: Query, max_rows: int | None = None) -> Page:
        cap = min(max_rows or self.settings.max_rows, self.settings.max_rows)
        url: str | None = self.settings.projection_url(service, entity_set)
        params: dict[str, str] | None = query.params()
        rows: list[dict[str, Any]] = []
        while url is not None:
            body = self._get_json(url, params)
            rows.extend(body.get("value", []))
            if len(rows) > cap:
                return Page(rows[:cap], truncated=True)
            url = body.get("@odata.nextLink")
            params = None  # nextLink already carries the query
        return Page(rows, truncated=False)

    def _get_json(self, url: str, params: dict[str, str] | None) -> dict[str, Any]:
        resp = self._send(url, params)
        if resp.status_code == 401:
            self.tokens.invalidate()
            resp = self._send(url, params)
        if resp.status_code != 200:
            raise ODataError(resp.status_code, f"IFS OData request failed: HTTP {resp.status_code}")
        try:
            return resp.json()
        except ValueError:
            raise ODataError(resp.status_code, "IFS OData response is not JSON") from None

    def _send(self, url: str, params: dict[str, str] | None) -> httpx.Response:
        headers = {
            "Authorization": f"Bearer {self.tokens.token()}",
            "Accept": "application/json",
            "OData-MaxVersion": "4.0",
        }
        try:
            return self.http.get(url, params=params, headers=headers)
        except httpx.HTTPError as exc:
            raise ODataError(None, f"IFS OData request failed: {type(exc).__name__}") from None

    def close(self) -> None:
        self.http.close()
