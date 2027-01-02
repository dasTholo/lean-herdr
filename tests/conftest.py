"""Suite-wide fixtures."""

import json
import os
from collections.abc import Iterator

import pytest

from lean_herdr.workspace.checkcmd import SHELL_REQUIRED
from tests.doubles import StubServer, serve

# pytest 9 hands a conftest's fixtures to the FIRST node of its directory only. One call that
# names a tests/providers module, then one out here, then tests/providers again collects a
# second `providers` package node without them ("fixture 'data_dir' not found"). Imported here
# they hang on `tests`, which one call never splits; they stay defined in tests/providers.
from tests.providers.conftest import data_dir, no_auth, no_opencode_db  # noqa: F401


@pytest.fixture(autouse=True)
def no_integration_under_karva(request):
    """karva ignores `addopts` of pyproject.toml and would run the integration tests, which change
    the herdr of whoever runs them. It sets KARVA in its workers."""
    if "KARVA" in os.environ and request.node.get_closest_marker("integration"):
        pytest.skip("integration tests run with pytest -m integration alone")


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


@pytest.fixture(autouse=True)
def no_user_lean_ctx_config(monkeypatch, tmp_path_factory):
    """`workspace check` reads lean-ctx's config: the shell allowlist and the lean-md gateway.

    Never this machine's own in here: every test starts with a config that permits exactly
    SHELL_REQUIRED and names no gateway entry. A test that sets LEAN_CTX_CONFIG_DIR itself
    overrides this one.
    """
    config = tmp_path_factory.mktemp("lean-ctx-config")
    (config / "config.toml").write_text(
        f"shell_allowlist = {json.dumps(list(SHELL_REQUIRED))}\n", encoding="utf-8"
    )
    monkeypatch.setenv("LEAN_CTX_CONFIG_DIR", str(config))


@pytest.fixture(autouse=True)
def no_real_claude(monkeypatch, tmp_path_factory):
    """`llm.py` starts the program `claude`, on the login of whoever runs the suite.

    Never from a test: every test starts with a program that fails like a claude nobody is
    logged in to. A test that wants an answer puts a program or a function of its own there.
    """
    program = tmp_path_factory.mktemp("no-real-claude") / "claude"
    program.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    program.chmod(0o755)
    monkeypatch.setattr("lean_herdr.adapters.claude.PROGRAM", str(program))


@pytest.fixture(autouse=True)
def no_management_key(monkeypatch):
    """`observe.collect` asks OpenRouter's `/activity` with `$OPENROUTER_MANAGEMENT_KEY`.

    Never from a test: the operator's key stays out of the suite, so no collection in here
    reaches the network. A test that wants a key hands it in through `env=`.
    """
    monkeypatch.delenv("OPENROUTER_MANAGEMENT_KEY", raising=False)


@pytest.fixture(autouse=True)
def no_flatpak(monkeypatch):
    """`workspace check` warns inside a Flatpak; the suite must pass in one all the same."""
    monkeypatch.delenv("FLATPAK_ID", raising=False)


@pytest.fixture(autouse=True)
def no_user_vault(monkeypatch, tmp_path_factory):
    """`project_settings` reads `~/.config/lean-herdr/config.toml` and the vault it names.

    Never this machine's own in here: no test has a vault unless it calls
    `tests.doubles.write_vault`.
    """
    missing = tmp_path_factory.mktemp("no-machine-config") / "config.toml"
    monkeypatch.setattr("lean_herdr.settings.machine_settings_path", lambda: missing)


@pytest.fixture
def opencode_server(monkeypatch) -> Iterator[StubServer]:
    """opencode 2.0's server for one test: every port `opencode.free_port` draws leads to it.

    A start then types `serve_line(<its port>)` into the pane, and `verify` and the
    first session reach this stub. It takes any password -- `prepare` draws its own.
    """
    with serve() as stub:
        monkeypatch.setattr("lean_herdr.adapters.opencode.free_port", lambda: stub.port)
        yield stub
