import ifs_erp_mcp


def test_version_is_set():
    assert ifs_erp_mcp.__version__.startswith("0.1")
