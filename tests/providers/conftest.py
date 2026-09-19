"""Fixtures for the provider choice. `LEAN_CTX_DATA_DIR` is set per test by tests/conftest.py."""

import os
from pathlib import Path

import pytest


@pytest.fixture
def data_dir() -> Path:
    """This test's lean-ctx data directory -- `no_user_lean_ctx_data` set it, not this."""
    return Path(os.environ["LEAN_CTX_DATA_DIR"])


@pytest.fixture
def no_auth(tmp_path) -> Path:
    """opencode's auth.json that does not exist -- no key but the one a test hands in."""
    return tmp_path / "absent" / "auth.json"


@pytest.fixture
def no_opencode_db(tmp_path) -> Path:
    """An opencode.db that does not exist -- never the operator's own."""
    return tmp_path / "absent" / "opencode.db"
