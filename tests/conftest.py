"""Suite-wide fixtures."""

from collections.abc import Iterator

import pytest

from tests.doubles import StubServer, serve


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


@pytest.fixture
def opencode_server(monkeypatch) -> Iterator[StubServer]:
    """opencode 2.0's server for one test: every port `opencode.free_port` draws leads to it.

    A start then types `serve_line(<its port>)` into the pane, and `verify` and the
    first session reach this stub. It takes any password -- `prepare` draws its own.
    """
    with serve() as stub:
        monkeypatch.setattr("lean_herdr.opencode.free_port", lambda: stub.port)
        yield stub
