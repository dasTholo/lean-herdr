"""Suite-wide fixtures."""

import pytest


@pytest.fixture(autouse=True)
def no_user_claude_state(monkeypatch, tmp_path_factory):
    """claude's state file is read by `workspace check` and written by `init --trust-claude`.

    Never this machine's own in here: every test, in every module, starts with an
    empty CLAUDE_CONFIG_DIR. A test that sets the variable itself overrides this one.
    """
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path_factory.mktemp("no-claude")))


@pytest.fixture(autouse=True)
def no_user_lean_ctx_data(monkeypatch, tmp_path_factory):
    """`opencode.prepare` writes a password file under the lean-ctx data directory.

    Never this machine's own in here: every test starts with an empty
    LEAN_CTX_DATA_DIR, so no test leaves a secret, a session id, an order log or a
    registry lookup behind in the operator's install. A test that sets the variable
    itself overrides this one; a test that deletes it gets the XDG fallback it asked for.
    """
    monkeypatch.setenv("LEAN_CTX_DATA_DIR", str(tmp_path_factory.mktemp("lean-ctx-data")))
