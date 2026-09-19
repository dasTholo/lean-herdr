"""Fixtures for the provider choice. `LEAN_CTX_DATA_DIR` is set per test by tests/conftest.py."""

import os
from pathlib import Path

import pytest


@pytest.fixture
def data_dir() -> Path:
    """This test's lean-ctx data directory -- `no_user_lean_ctx_data` set it, not this."""
    return Path(os.environ["LEAN_CTX_DATA_DIR"])
