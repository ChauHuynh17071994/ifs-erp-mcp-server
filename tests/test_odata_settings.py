import pytest
from pydantic import ValidationError

from ifs_erp_mcp.odata.settings import IfsSettings, MissingSettingsError

ENV = {
    "IFS_BASE_URL": "https://ifs.example.com/",
    "IFS_CLIENT_ID": "mcp-reader",
    "IFS_CLIENT_SECRET": "s3cr3t-value",
}


def test_from_env_reads_required_and_defaults():
    s = IfsSettings.from_env(ENV)
    assert s.base_url == "https://ifs.example.com"
    assert s.realm == "ifs"
    assert s.max_rows == 1000
    assert s.client_secret.get_secret_value() == "s3cr3t-value"


def test_secret_never_in_repr():
    s = IfsSettings.from_env(ENV)
    assert "s3cr3t-value" not in repr(s)
    assert "s3cr3t-value" not in str(s.model_dump())


def test_missing_vars_are_listed():
    with pytest.raises(MissingSettingsError, match="IFS_CLIENT_ID, IFS_CLIENT_SECRET"):
        IfsSettings.from_env({"IFS_BASE_URL": "https://x.example.com"})


def test_plain_http_rejected():
    with pytest.raises(ValidationError, match="https"):
        IfsSettings.from_env({**ENV, "IFS_BASE_URL": "http://ifs.example.com"})


def test_urls():
    s = IfsSettings.from_env({**ENV, "IFS_REALM": "prod", "IFS_MAX_ROWS": "250"})
    assert s.resolved_token_url == (
        "https://ifs.example.com/auth/realms/prod/protocol/openid-connect/token"
    )
    assert s.projection_url("CustomerOrderHandling", "CustomerOrderSet") == (
        "https://ifs.example.com/main/ifsapplications/projection/v1/"
        "CustomerOrderHandling.svc/CustomerOrderSet"
    )
    assert s.max_rows == 250


def test_token_url_override():
    s = IfsSettings.from_env({**ENV, "IFS_TOKEN_URL": "https://iam.example.com/token"})
    assert s.resolved_token_url == "https://iam.example.com/token"
