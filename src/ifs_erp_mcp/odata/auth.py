"""OAuth2 client-credentials flow against IFS Cloud IAM, with token caching."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

import httpx

from .settings import IfsSettings

# Refresh this many seconds before the token actually expires.
EXPIRY_MARGIN_S = 30.0


class AuthError(RuntimeError):
    """Token request failed. The message never contains the client secret."""


class TokenProvider:
    def __init__(
        self,
        settings: IfsSettings,
        http: httpx.Client,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._settings = settings
        self._http = http
        self._clock = clock
        self._token: str | None = None
        self._expires_at = 0.0
        self._lock = threading.Lock()

    def token(self) -> str:
        with self._lock:
            if self._token is None or self._clock() >= self._expires_at:
                self._refresh()
            assert self._token is not None
            return self._token

    def invalidate(self) -> None:
        """Forget the cached token, e.g. after a 401 from the API."""
        with self._lock:
            self._token = None

    def _refresh(self) -> None:
        s = self._settings
        try:
            resp = self._http.post(
                s.resolved_token_url,
                data={
                    "grant_type": "client_credentials",
                    "client_id": s.client_id,
                    "client_secret": s.client_secret.get_secret_value(),
                    "scope": "openid",
                },
                timeout=s.timeout_s,
            )
        except httpx.HTTPError as exc:
            raise AuthError(f"token request failed: {type(exc).__name__}") from None
        if resp.status_code != 200:
            raise AuthError(f"token request failed with HTTP {resp.status_code}")
        body = resp.json()
        if "access_token" not in body:
            raise AuthError("token response has no access_token")
        self._token = body["access_token"]
        ttl = float(body.get("expires_in", 300))
        self._expires_at = self._clock() + max(ttl - EXPIRY_MARGIN_S, 0.0)
