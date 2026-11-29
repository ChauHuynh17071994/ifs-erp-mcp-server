"""Connection settings for IFS Cloud, read from environment variables only.

No credentials live in the repository. The client secret is wrapped in
:class:`pydantic.SecretStr` so it never shows up in ``repr()``, logs or tracebacks.
"""

from __future__ import annotations

import os
from collections.abc import Mapping

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

ENV_PREFIX = "IFS_"
REQUIRED = ("BASE_URL", "CLIENT_ID", "CLIENT_SECRET")


class MissingSettingsError(RuntimeError):
    """Raised when required IFS_* variables are not set."""


class IfsSettings(BaseModel):
    model_config = ConfigDict(frozen=True)

    base_url: str
    client_id: str = Field(min_length=1)
    client_secret: SecretStr
    realm: str = Field(default="ifs", min_length=1)
    token_url: str | None = None
    projection_path: str = "/main/ifsapplications/projection/v1"
    timeout_s: float = Field(default=30.0, gt=0)
    max_rows: int = Field(default=1000, ge=1)
    rate_per_s: float = Field(default=5.0, gt=0)
    burst: int = Field(default=10, ge=1)

    @field_validator("base_url")
    @classmethod
    def _https(cls, v: str) -> str:
        v = v.rstrip("/")
        if not v.startswith("https://"):
            raise ValueError("IFS_BASE_URL must use https://")
        return v

    @property
    def resolved_token_url(self) -> str:
        """IFS Cloud IAM (Keycloak) token endpoint unless overridden."""
        return self.token_url or (
            f"{self.base_url}/auth/realms/{self.realm}/protocol/openid-connect/token"
        )

    def projection_url(self, service: str, entity_set: str) -> str:
        return f"{self.base_url}{self.projection_path}/{service}.svc/{entity_set}"

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> IfsSettings:
        env = os.environ if env is None else env
        missing = [ENV_PREFIX + k for k in REQUIRED if not env.get(ENV_PREFIX + k)]
        if missing:
            raise MissingSettingsError(f"missing environment variables: {', '.join(missing)}")
        optional = {
            "realm": env.get("IFS_REALM"),
            "token_url": env.get("IFS_TOKEN_URL"),
            "timeout_s": env.get("IFS_TIMEOUT_S"),
            "max_rows": env.get("IFS_MAX_ROWS"),
            "rate_per_s": env.get("IFS_RATE_PER_S"),
            "burst": env.get("IFS_BURST"),
        }
        return cls(
            base_url=env["IFS_BASE_URL"],
            client_id=env["IFS_CLIENT_ID"],
            client_secret=env["IFS_CLIENT_SECRET"],
            **{k: v for k, v in optional.items() if v},
        )
