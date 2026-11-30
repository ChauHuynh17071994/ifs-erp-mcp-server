import tomllib
from pathlib import Path

import ifs_erp_mcp


def test_version_matches_pyproject():
    pyproject = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text())
    assert ifs_erp_mcp.__version__ == pyproject["project"]["version"]


def test_changelog_has_an_entry_for_the_current_version():
    changelog = (Path(__file__).parents[1] / "CHANGELOG.md").read_text()
    assert f"## {ifs_erp_mcp.__version__} - " in changelog
