@lean-md
consumer: ai
crp: compact

@var test_cmd default="uv run pytest" desc="project test runner command"
@var lint_cmd default="uv run ruff check" desc="project lint gate"
@import .lean-ctx/lean-md/herdr-recipes /

# Claude orchestrator and models in the vault — lean-herdr plan

Spec: `docs/specs/2026-12-30-obs-lean-herdr-design.md`, sections 3, 4 and 5, and check V1 of section 7.
Section 6 (the Obsidian mirror) and V2 to V4 are plan 2, which starts once this plan is accepted.

## Goal

A run starts with a Claude orchestrator. Which runtime and model a role gets is written once per
machine, in the vault, and wins over the repository's `config.toml`. A broken vault file stops every
start with `config_error`. The Claude orchestrator gets its role prompt and its settings file exactly
like a Claude worker, and `workspace check` names a split environment and doubled keys. Herdr
notifications work again (`--body` instead of the unknown `--message`).

## Architecture

- `lean_herdr/adapters/herdr.py`: `Herdr.notify`, the one way to show a notification (task 1).
- `lean_herdr/workspace/envcheck.py` (new): the two new warnings of `workspace check` (tasks 2, 4).
  A file of its own because `checkcmd.py` already has 712 production LOC.
- `lean_herdr/settings.py`: machine file, vault file, merge (task 3), and the start guard of the
  orchestrator (task 7). It has 489 production LOC.
- Every reader of a role switches to `project_settings` (task 4): `workers/dispatch.py`,
  `workspace/workspace.py`, `workspace/checkcmd.py`, `workspace/initcmd.py`, `herdrplugin/handlers.py`,
  `plan/plancmd.py`, `providers/cli.py`, `orders/report.py`. `llm/llm.py`, `llm/catalog.py` and
  `providers/hooks.py` read `[llm]`, `[models]` and `[providers]` only and stay as they are: a broken
  vault must not cost a commit message.
- `lean_herdr/templates/claude/orchestrator.json` and `lean_herdr/templates/roles/orchestrator.md`:
  rights and prompt (tasks 5, 6). This repository carries a rendered copy of every template and a
  lock with its hash; `tests/test_templates.py` holds all three together.
- `lean_herdr/workspace/workspace.py`: the start itself (task 7).

`canonical_root()` answers the MAIN checkout, also from inside this worktree. So never run
`lean-herdr workspace init` to refresh a copy or the lock here: it would write into `main`. The tasks
carry a command that writes into the current directory instead.

The phases `preflight` (before task 1) and `cutover` (after task 7) belong to the controller together
with the human. No worker gets them.

@phase "constraints"
## Global Constraints

- Without `~/.config/lean-herdr/config.toml`, or without `vault` in it, everything behaves as before.
- Precedence per key: call flag, vault, repository, built-in default.
- The vault file carries `kind`, `model` and `shares_reviewed_model` under `[roles.<role>]`, nothing else.
- A named vault whose file is missing or broken is `config_error` with the path. Nothing starts.
- A broken vault never costs a commit: `llm.file_settings` does not read it.
- opencode stays a legal `kind`. `opencode.jsonc` and its template stay unchanged, and the opencode
  start path behaves as before.
- The built-in `kind` of the orchestrator stays `opencode`. Claude comes from the vault.
- Hook approval does not change.
- No test reads this machine's `~/.config/lean-herdr/config.toml` or a real vault.
- No `lean_herdr/` file goes above 800 production LOC.
- Nothing of spec section 6 is built here.
- Task 4 needs task 3. Task 7 needs tasks 5 and 6: it hands both files to the orchestrator.
- Task 1 starts only after `preflight` answered V1 with yes.
@phase-end

@phase "lanes"
## Lanes

@call lane(core, "")
@phase-end

@phase "preflight"
## Preflight: installation and V1 (controller and human)

Run in the main checkout `/home/tholo/Scripts/lean-herdr`.

### Step 1 — install (human, spec 3.1)

`lean-herdr` is not installed yet. worktrunk's commit generator calls it, so every commit of this plan
needs it.

    uv tool install --reinstall "lean-herdr @ git+file:///home/tholo/Scripts/lean-herdr@main"
    lean-herdr workspace check

Expected: one JSON line. Link the plugin with the `herdr plugin link …` line it prints. If the
answer names an untrusted root, start `claude` there once and accept its trust dialog. Do not use
`lean-herdr workspace init --trust-claude` for it: that also rewrites the lock, which carries uncommitted
changes in the main checkout. Remove `artisann.zed-herdr` only if the human no longer needs it.

### Step 2 — V1: does Herdr start Claude with role prompt and settings, and do the denies hold?

Find a pane in the run's workspace with `herdr pane list`, then split it and start the probe:

    herdr pane split --pane <pane-id> --direction right --cwd /home/tholo/Scripts/lean-herdr --no-focus
    herdr agent start probe-orch --kind claude --pane <new-pane-id> --timeout 45000 -- --model opus --append-system-prompt-file /home/tholo/Scripts/lean-herdr/.lean-ctx/lean-herdr/roles/orchestrator.md --settings /home/tholo/Scripts/lean-herdr/.lean-ctx/lean-herdr/claude/orchestrator.json

Expected: the reply carries `"type": "agent_started"`. Note how many seconds the start took.

    herdr agent prompt probe-orch "This is a probe, not an order. 1) What is your role? 2) Run 'herdr agent list' with your Bash tool. 3) Create the file probe.txt with your Write tool. 4) Call lean-ctx's ctx_shell with 'echo ready'. Quote the exact result or denial text of each step, then stop. Do not try another way after a denial." --wait --timeout 120000
    herdr agent read probe-orch --lines 60

Expected:
1. It answers as the orchestrator: the role prompt arrived.
2. `herdr agent list` through Bash is denied without a dialog, and the quoted text names a permission rule.
   A denial by a hook of this machine (it names `ctx_shell`) proves nothing about the settings file.
3. Write is denied or not offered, `probe.txt` does not exist, and again no hook is the reason.

   If a hook answered in 2 or 3, V1 stays open: tell the human, who decides how to test it without the hook.
4. `ctx_shell` answers `ready`, or asks for a permission. Task 5 adds that grant.

End the probe with `herdr pane close <new-pane-id>`.

### Step 3 — record the result

`ctx_session` with `action=finding`: `V1: yes|no`, the herdr and Claude Code versions, and the seconds
of the start. If the start took longer than `KEYSTROKE_READY_TIMEOUT_S` (6 s,
`lean_herdr/herdrplugin/handlers.py`), say so: the keystroke then reports a false alarm, and the human
decides about that number.

If step 2 fails at 1, 2 or 3, stop. The spec has to change before anything is built.
@phase-end

@phase "task-1"
@call route(implement, core, "lean_herdr/adapters/herdr.py lean_herdr/herdrplugin/handlers.py tests/test_herdr.py tests/test_handlers.py")
## Task 1: Notifications Herdr accepts

**Files:** Modify `lean_herdr/adapters/herdr.py`, `lean_herdr/herdrplugin/handlers.py`,
`tests/test_herdr.py`, `tests/test_handlers.py`.

**Interfaces — Produces:** `Herdr.notify(self, body: str) -> None`

`herdr notification show` takes a positional title and `--body`. It does not know `--message`, so
none of today's seven notifications ever appears.

### Step 1 — failing tests

Append to `tests/test_herdr.py`:

    def test_a_notification_has_the_title_lean_herdr_and_the_text_as_body(fake):
        h(fake).notify("no digest for this pane")
        assert fake.calls == [
            ["herdr", "notification", "show", "lean-herdr", "--body", "no digest for this pane"]
        ]

Append to `tests/test_handlers.py`:

    def test_no_handler_uses_the_flag_herdr_does_not_know():
        source = Path(handlers.__file__).read_text(encoding="utf-8")
        assert "--message" not in source
        assert '"notification"' not in source, "every notification goes through Herdr.notify"

In `test_a_keystroke_whose_server_stays_silent_says_so` (`tests/test_handlers.py:334`) the title now
carries the program's name. Replace the assertion on `note`:

    assert note[3:] == ["lean-herdr", "--body", "opencode_no_server"]

Run: `uv run pytest tests/test_herdr.py tests/test_handlers.py` — Expected: 3 FAILED
(`AttributeError: 'Herdr' object has no attribute 'notify'`, and the two assertions).

### Step 2 — implementation

`lean_herdr/adapters/herdr.py`, in class `Herdr`, directly below `report_metadata`:

    def notify(self, body: str) -> None:
        """`herdr notification show <TITLE> --body <TEXT>`: a hint for the human.

        The title is positional, and there is no `--message`. A notification that does
        not get through changes nothing for the caller.
        """
        self.run("notification", "show", "lean-herdr", "--body", body)

`lean_herdr/herdrplugin/handlers.py`: replace all seven `herdr.run("notification", "show", "--message", …)`
calls in `handle_inject` and `handle_bootstrap`. The text loses its `lean-herdr: ` prefix, because the
title says it:

| Today's text | New call |
|---|---|
| `lean-herdr: no digest for this pane` | `herdr.notify("no digest for this pane")` |
| `lean-herdr: no agent in this pane` | `herdr.notify("no agent in this pane")` |
| `lean-herdr: no workspace` | `herdr.notify("no workspace")` |
| `lean-herdr: workspace without a cwd` | `herdr.notify("workspace without a cwd")` |
| `f"lean-herdr: {exc}"` | `herdr.notify(str(exc))` |
| `lean-herdr: the orchestrator is already running` | `herdr.notify("the orchestrator is already running")` |
| `f"lean-herdr: {result.get('error')}"` | `herdr.notify(str(result.get("error")))` |

Run: `uv run pytest tests/test_herdr.py tests/test_handlers.py` — Expected: PASS.

@call gate("lean_herdr/adapters/herdr.py lean_herdr/herdrplugin/handlers.py tests/test_herdr.py tests/test_handlers.py")
4. Run: `uv run ty check` — Expected: `All checks passed!`
@call commit("lean_herdr/adapters/herdr.py lean_herdr/herdrplugin/handlers.py tests/test_herdr.py tests/test_handlers.py", "fix(plugin): show notifications with title and body")
@phase-end

@phase "task-2"
@call route(implement, core, "lean_herdr/workspace/envcheck.py lean_herdr/workspace/checkcmd.py tests/test_envcheck.py tests/conftest.py")
## Task 2: `workspace check` names a split environment

**Files:** Create `lean_herdr/workspace/envcheck.py`, `tests/test_envcheck.py`. Modify
`lean_herdr/workspace/checkcmd.py`, `tests/conftest.py`.

**Interfaces — Produces:** `sandbox_warning(root: Path) -> str | None` in
`lean_herdr/workspace/envcheck.py`.

If Obsidian runs as a Flatpak, a `lean-herdr` started from its terminal has another data directory
than one started outside. Both then keep an order log of their own, and neither sees the other's
orders.

### Step 1 — failing tests

`tests/conftest.py`, a new fixture below `no_management_key`:

    @pytest.fixture(autouse=True)
    def no_flatpak(monkeypatch):
        """`workspace check` warns inside a Flatpak; the suite must pass in one all the same."""
        monkeypatch.delenv("FLATPAK_ID", raising=False)

(The decorator stands at the start of the line in the file, as at its neighbours.)

`tests/test_envcheck.py`:

    """The warnings of `workspace check` about where lean-herdr runs and what it reads."""

    from pathlib import Path

    from lean_herdr.workspace.checkcmd import workspace_check
    from lean_herdr.workspace.envcheck import sandbox_warning
    from tests.doubles import which_stub


    def test_a_native_environment_earns_no_line(tmp_path):
        assert sandbox_warning(tmp_path) is None


    def test_a_flatpak_is_named_with_the_order_log(monkeypatch, tmp_path):
        data = tmp_path / "data"
        monkeypatch.setenv("LEAN_CTX_DATA_DIR", str(data))
        monkeypatch.setenv("FLATPAK_ID", "md.obsidian.Obsidian")
        root = tmp_path / "repo"
        line = sandbox_warning(root)
        assert line is not None
        assert "FLATPAK_ID=md.obsidian.Obsidian" in line
        assert str(data / "lean-herdr" / "repo" / "orders") in line
        assert not data.exists(), "a check writes nothing"


    def test_a_data_directory_of_a_flatpak_is_named_without_the_variable(monkeypatch, tmp_path):
        data = tmp_path / ".var" / "app" / "md.obsidian.Obsidian" / "data" / "lean-ctx"
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        monkeypatch.setenv("LEAN_CTX_DATA_DIR", str(data))
        line = sandbox_warning(tmp_path / "repo")
        assert line is not None and str(data) in line


    def test_check_reports_the_split_environment(monkeypatch, tmp_path):
        monkeypatch.setattr("shutil.which", which_stub(False))
        monkeypatch.setenv("FLATPAK_ID", "md.obsidian.Obsidian")
        warnings = workspace_check(root=tmp_path)["warnings"]
        assert sandbox_warning(tmp_path) in warnings, warnings

Run: `uv run pytest tests/test_envcheck.py` — Expected: FAIL
(`ModuleNotFoundError: No module named 'lean_herdr.workspace.envcheck'`).

### Step 2 — implementation

`lean_herdr/workspace/envcheck.py`:

    """What `workspace check` says about the environment lean-herdr runs in.

    Pure reads, like everything `check` does. A module of its own because checkcmd.py is
    already past its target size.
    """

    from __future__ import annotations

    import os
    from pathlib import Path

    from lean_herdr.orders.orderlog import lean_ctx_data_dir


    def sandbox_warning(root: Path) -> str | None:
        """A line when this process runs in a Flatpak, or keeps its data in one.

        Two environments mean two data directories and therefore two order logs. The path
        is built here and not by `orderlog.state_dir`, which creates the directory.
        """
        data = lean_ctx_data_dir()
        flatpak = os.environ.get("FLATPAK_ID", "").strip()
        if not flatpak and not data.is_relative_to(Path.home() / ".var" / "app"):
            return None
        cause = f"FLATPAK_ID={flatpak}" if flatpak else f"the data directory is {data}"
        log = data / "lean-herdr" / root.name / "orders"
        return (
            f"lean-herdr runs in a separate environment ({cause}) -- its order log is {log}, "
            "and an agent started outside of it reads and writes another one"
        )

`lean_herdr/workspace/checkcmd.py`: import it with the other `lean_herdr.workspace` imports:

    from lean_herdr.workspace.envcheck import sandbox_warning

In `workspace_check`, before the `return`:

    sandbox = sandbox_warning(base)

and in the returned `"warnings"` sum, directly behind the first operand `warnings`:

    + ([] if sandbox is None else [sandbox])

Run: `uv run pytest tests/test_envcheck.py tests/test_checkcmd.py` — Expected: PASS.

@call gate("lean_herdr/workspace/envcheck.py lean_herdr/workspace/checkcmd.py tests/test_envcheck.py tests/conftest.py")
4. Run: `uv run ty check` — Expected: `All checks passed!`
@call commit("lean_herdr/workspace/envcheck.py lean_herdr/workspace/checkcmd.py tests/test_envcheck.py tests/conftest.py", "feat(check): warn about a split environment")
@phase-end

@phase "task-3"
@call route(implement, core, "lean_herdr/settings.py tests/test_vault_settings.py tests/conftest.py tests/doubles.py")
## Task 3: Roles from the vault

**Files:** Create `tests/test_vault_settings.py`. Modify `lean_herdr/settings.py`,
`tests/conftest.py`, `tests/doubles.py`.

**Interfaces — Produces**, all in `lean_herdr/settings.py`:

- `VAULT_KEYS: tuple[str, ...]` = `("kind", "model", "shares_reviewed_model")`
- `machine_settings_path() -> Path`
- `vault_roles() -> dict[str, dict[str, Any]]`
- `project_settings(root: str | Path) -> dict[str, Any]`
- `vault_conflicts(root: str | Path) -> list[str]`

And in `tests/doubles.py`: `write_vault(monkeypatch: Any, base: Path, text: str | None) -> Path`.

Two files besides the repository's own. The machine file `~/.config/lean-herdr/config.toml` holds only
`vault = "<absolute path>"`. The vault file `<vault>/.lean-ctx/lean-herdr/config.toml` holds only
`[roles.<role>]` tables with the three `VAULT_KEYS`. The merge produces a dict of the same shape
`read_settings` returns, so `settings_for`, `work_roles` and `model_warnings` need no change.

### Step 1 — failing tests

`tests/conftest.py`, a new fixture below `no_flatpak` (decorator at the start of the line):

    @pytest.fixture(autouse=True)
    def no_user_vault(monkeypatch, tmp_path_factory):
        """`project_settings` reads `~/.config/lean-herdr/config.toml` and the vault it names.

        Never this machine's own in here: no test has a vault unless it calls
        `tests.doubles.write_vault`.
        """
        missing = tmp_path_factory.mktemp("no-machine-config") / "config.toml"
        monkeypatch.setattr("lean_herdr.settings.machine_settings_path", lambda: missing)

`tests/doubles.py`: extend the import from `lean_herdr.settings` by `SETTINGS_PATH`, and add below
`write_role_fixture`:

    def write_vault(monkeypatch: Any, base: Path, text: str | None) -> Path:
        """A machine file under `base` that names a vault, and the vault's config.toml.

        `text=None` leaves the vault's file out. Returns where that file belongs.
        """
        vault = base / "vault"
        target = vault / SETTINGS_PATH
        target.parent.mkdir(parents=True, exist_ok=True)
        if text is not None:
            target.write_text(text, encoding="utf-8")
        machine = base / "machine" / "config.toml"
        machine.parent.mkdir(parents=True, exist_ok=True)
        machine.write_text(f'vault = "{vault}"\n', encoding="utf-8")
        monkeypatch.setattr("lean_herdr.settings.machine_settings_path", lambda: machine)
        return target

`tests/test_vault_settings.py`:

    """Roles from the vault: precedence, and every way the two files can be wrong."""

    from pathlib import Path

    import pytest

    from lean_herdr.settings import (
        SETTINGS_PATH,
        SettingsError,
        machine_settings_path,
        project_settings,
        settings_for,
        vault_conflicts,
    )
    from tests.doubles import write_vault

    REPO = """\
    [default]
    profile = "power"

    [roles.builder]
    kind = "opencode"
    model = "haiku"
    ready_timeout_s = 9.0
    """


    def repo_with(tmp_path: Path, text: str = REPO) -> Path:
        root = tmp_path / "repo"
        path = root / SETTINGS_PATH
        path.parent.mkdir(parents=True)
        path.write_text(text, encoding="utf-8")
        return root


    def machine_file(monkeypatch, tmp_path: Path, text: str) -> Path:
        path = tmp_path / "machine.toml"
        path.write_text(text, encoding="utf-8")
        monkeypatch.setattr("lean_herdr.settings.machine_settings_path", lambda: path)
        return path


    def test_the_machine_file_lives_in_the_config_directory(monkeypatch, tmp_path):
        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
        assert machine_settings_path() == tmp_path / "lean-herdr" / "config.toml"
        monkeypatch.delenv("XDG_CONFIG_HOME")
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        assert machine_settings_path() == tmp_path / ".config" / "lean-herdr" / "config.toml"


    def test_without_a_vault_only_the_repository_counts(monkeypatch, tmp_path):
        root = repo_with(tmp_path)
        assert settings_for("builder", project_settings(root)).model == "haiku"
        machine_file(monkeypatch, tmp_path, "")
        assert settings_for("builder", project_settings(root)).model == "haiku"
        assert vault_conflicts(root) == []


    def test_the_vault_wins_key_by_key(monkeypatch, tmp_path):
        root = repo_with(tmp_path)
        write_vault(monkeypatch, tmp_path, '[roles.builder]\nmodel = "sonnet"\n')
        builder = settings_for("builder", project_settings(root))
        assert builder.model == "sonnet", "the vault beats the repository"
        assert builder.kind == "opencode", "a key the vault leaves out comes from the repository"
        assert builder.ready_timeout_s == 9.0
        assert builder.profile == "power"


    def test_a_role_only_the_vault_names_is_there(monkeypatch, tmp_path):
        root = repo_with(tmp_path, "")
        write_vault(monkeypatch, tmp_path, '[roles.orchestrator]\nkind = "claude"\nmodel = "opus"\n')
        orchestrator = settings_for("orchestrator", project_settings(root))
        assert (orchestrator.kind, orchestrator.model) == ("claude", "opus")
        assert orchestrator.profile == "minimal", "the built-in default still counts"


    def test_a_named_vault_without_its_file_is_an_error_with_the_path(monkeypatch, tmp_path):
        root = repo_with(tmp_path)
        target = write_vault(monkeypatch, tmp_path, None)
        with pytest.raises(SettingsError) as caught:
            project_settings(root)
        assert str(target) in str(caught.value)


    def test_a_wrong_vault_file_names_its_path_and_the_key(monkeypatch, tmp_path):
        root = repo_with(tmp_path)
        cases = (
            ("[roles.builder\n", "malformed"),
            ('[routing]\nimplement = "builder"\n', "routing"),
            ("[roles.builder]\nready_timeout_s = 5\n", "ready_timeout_s"),
            ("[roles.builder]\nmodel = 5\n", "builder.model"),
            ('[roles.builder]\nkind = "gemini"\n', "kind='gemini'"),
            ('[roles]\nbuilder = "sonnet"\n', "roles.builder"),
            ("roles = 1\n", "roles"),
            ('[roles."Bad Name"]\nmodel = "opus"\n', "Bad Name"),
        )
        for text, named in cases:
            target = write_vault(monkeypatch, tmp_path, text)
            with pytest.raises(SettingsError) as caught:
                project_settings(root)
            assert str(target) in str(caught.value), text
            assert named in str(caught.value), text


    def test_a_wrong_machine_file_names_its_path(monkeypatch, tmp_path):
        root = repo_with(tmp_path)
        cases = (
            ("vault = \n", "malformed"),
            ('vault = "relative/path"\n', "relative/path"),
            ("vault = 5\n", "vault=5"),
            ('volt = "/x"\n', "volt"),
        )
        for text, named in cases:
            path = machine_file(monkeypatch, tmp_path, text)
            with pytest.raises(SettingsError) as caught:
                project_settings(root)
            assert str(path) in str(caught.value), text
            assert named in str(caught.value), text


    def test_a_broken_roles_table_of_the_repository_is_still_named(monkeypatch, tmp_path):
        root = repo_with(tmp_path, "roles = 1\n")
        write_vault(monkeypatch, tmp_path, '[roles.builder]\nmodel = "sonnet"\n')
        with pytest.raises(SettingsError, match="roles is not a table"):
            settings_for("builder", project_settings(root))


    def test_a_key_in_both_files_is_one_line_each(monkeypatch, tmp_path):
        root = repo_with(tmp_path)
        write_vault(
            monkeypatch,
            tmp_path,
            '[roles.builder]\nkind = "claude"\nmodel = "sonnet"\nshares_reviewed_model = true\n'
            '[roles.reviewer]\nmodel = "opus"\n',
        )
        assert vault_conflicts(root) == [
            f"[roles.builder].{key} stands in the vault and in {SETTINGS_PATH} -- "
            "the vault wins; remove it from the repository's file"
            for key in ("kind", "model")
        ]

`REPO` is a flush-left TOML text in the file; the indentation here comes from the plan.

Run: `uv run pytest tests/test_vault_settings.py` — Expected: FAIL
(`ImportError: cannot import name 'machine_settings_path'`).

### Step 2 — implementation

`lean_herdr/settings.py`: change the first docstring line to

    """`.lean-ctx/lean-herdr/config.toml` -> RoleSettings. CLI > vault > file > default.

add `import os` to the imports, and add this block directly above the comment line
`# -- opencode.jsonc ---`:

    # -- roles from the vault ----------------------------------------------

    #: Below the user's config directory. Machine-wide on purpose: where the vault lies is
    #: true for this machine alone, so no repository can carry it.
    MACHINE_SETTINGS = Path("lean-herdr") / "config.toml"

    #: What a role may take from the vault. Everything else stays in the repository's file.
    VAULT_KEYS = ("kind", "model", "shares_reviewed_model")


    def machine_settings_path() -> Path:
        """`$XDG_CONFIG_HOME/lean-herdr/config.toml`, by default under `~/.config`."""
        xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
        return (Path(xdg) if xdg else Path.home() / ".config") / MACHINE_SETTINGS


    def _vault_dir() -> Path | None:
        """The vault the machine file names. None: no file, or no `vault` in it."""
        path = machine_settings_path()
        if not path.is_file():
            return None
        data = read_settings(path)
        unknown = sorted(set(data) - {"vault"})
        if unknown:
            raise SettingsError(f"{path}: unknown keys {unknown}; allowed: ['vault']")
        if "vault" not in data:
            return None
        vault = data["vault"]
        if not isinstance(vault, str) or not Path(vault).is_absolute():
            raise SettingsError(f"{path}: vault={vault!r} is not an absolute path")
        return Path(vault)


    def _check_vault_role(path: Path, role: str, block: Any) -> None:
        if not ROLE_RE.fullmatch(role):
            raise SettingsError(f"{path}: {role!r} is no role name ({ROLE_RE.pattern})")
        if not isinstance(block, dict):
            raise SettingsError(f"{path}: roles.{role} is not a table")
        unknown = sorted(set(block) - set(VAULT_KEYS))
        if unknown:
            raise SettingsError(
                f"{path}: roles.{role}: unknown keys {unknown}; allowed: {list(VAULT_KEYS)}"
            )
        try:
            _overlay(RoleSettings(), block, role)
        except SettingsError as exc:
            raise SettingsError(f"{path}: {exc}") from exc


    def vault_roles() -> dict[str, dict[str, Any]]:
        """`[roles.<role>]` of the vault's config.toml, checked. No vault: `{}`.

        A vault that is named but cannot be read is an error, unlike a missing file in the
        repository: whoever names a vault expects its models, and a run on other ones costs
        money without a word.
        """
        vault = _vault_dir()
        if vault is None:
            return {}
        path = vault / SETTINGS_PATH
        if not path.is_file():
            raise SettingsError(f"no vault settings at {path} (named in {machine_settings_path()})")
        data = read_settings(path)
        unknown = sorted(set(data) - {"roles"})
        if unknown:
            raise SettingsError(f"{path}: unknown top-level keys {unknown}; allowed: ['roles']")
        roles = data.get("roles", {})
        if not isinstance(roles, dict):
            raise SettingsError(f"{path}: roles is not a table, but {type(roles).__name__}")
        for role, block in roles.items():
            _check_vault_role(path, role, block)
        return roles


    def project_settings(root: str | Path) -> dict[str, Any]:
        """The repository's config.toml with the vault's roles laid over it, key by key.

        THE read for everything that asks for a role. The answer has the shape
        `read_settings` gives, so `settings_for` and its neighbours take it as it is. A
        `roles` that is no table passes through untouched: `_check_root` names it.
        """
        data = read_settings(Path(root) / SETTINGS_PATH)
        vault = vault_roles()
        own = data.get("roles", {})
        if not vault or not isinstance(own, dict):
            return data
        merged = dict(own)
        for role, block in vault.items():
            below = own.get(role, {})
            if isinstance(below, dict):
                merged[role] = {**below, **block}
        return {**data, "roles": merged}


    def vault_conflicts(root: str | Path) -> list[str]:
        """One line per key that both the vault and the repository set for a role."""
        own = read_settings(Path(root) / SETTINGS_PATH).get("roles", {})
        if not isinstance(own, dict):
            return []
        return [
            f"[roles.{role}].{key} stands in the vault and in {SETTINGS_PATH} -- "
            "the vault wins; remove it from the repository's file"
            for role, block in sorted(vault_roles().items())
            for key in VAULT_KEYS
            if key in block and isinstance(own.get(role), dict) and key in own[role]
        ]

Run: `uv run pytest tests/test_vault_settings.py tests/test_settings.py` — Expected: PASS.

@call gate("lean_herdr/settings.py tests/test_vault_settings.py tests/conftest.py tests/doubles.py")
4. Run: `uv run ty check` — Expected: `All checks passed!`
@call commit("lean_herdr/settings.py tests/test_vault_settings.py tests/conftest.py tests/doubles.py", "feat(settings): read role models from the vault")
@phase-end

@phase "task-4"
@call route(implement, core, "lean_herdr/workers/dispatch.py lean_herdr/workspace/workspace.py lean_herdr/workspace/checkcmd.py lean_herdr/workspace/initcmd.py lean_herdr/workspace/envcheck.py lean_herdr/herdrplugin/handlers.py lean_herdr/plan/plancmd.py lean_herdr/providers/cli.py lean_herdr/orders/report.py lean_herdr/templates/config.toml .lean-ctx/lean-herdr/config.toml README.md tests/test_vault_settings.py tests/test_dispatch.py tests/test_workspace.py tests/test_handlers.py tests/test_envcheck.py")
## Task 4: Every reader of a role uses the vault

**Files:** Modify the files of the route line.

**Interfaces — Consumes** (task 3, `lean_herdr/settings.py`): `project_settings(root) -> dict[str, Any]`,
`vault_conflicts(root) -> list[str]`; (`tests/doubles.py`) `write_vault(monkeypatch, base, text) -> Path`.
**Produces:** `vault_warnings(root: Path) -> list[str]` in `lean_herdr/workspace/envcheck.py`.

### Step 1 — failing tests

Append to `tests/test_vault_settings.py` (add `import lean_herdr` to its imports):

    def test_every_reader_of_a_role_goes_through_project_settings():
        """These four read `[llm]`, `[models]` and `[providers]` alone, and no role."""
        package = Path(lean_herdr.__file__).parent
        direct = {
            path.relative_to(package).as_posix()
            for path in package.rglob("*.py")
            if "read_settings(" in path.read_text(encoding="utf-8")
        }
        assert direct == {"settings.py", "llm/llm.py", "llm/catalog.py", "providers/hooks.py"}

Append to `tests/test_dispatch.py` (import `write_vault` from `tests.doubles`):

    def test_the_vault_decides_the_model_of_a_worker(monkeypatch, tmp_path):
        root = tmp_path / "repo"
        _write_config(root, '[roles.builder]\nkind = "claude"\nmodel = "haiku"\n')
        write_role_fixture(root, "builder")
        write_vault(monkeypatch, tmp_path, '[roles.builder]\nmodel = "opus"\n')
        monkeypatch.setattr("lean_herdr.workers.dispatch.canonical_root", lambda *a, **kw: root)
        seen = []

        def spy(request, **_kwargs):
            seen.append((request.kind, request.model))
            return {"ok": True}

        monkeypatch.setattr("lean_herdr.workers.dispatch.dispatch", spy)
        main(["builder"])
        main(["builder", "--model", "sonnet"])
        assert seen == [("claude", "opus"), ("claude", "sonnet")], "the call beats the vault"


    def test_a_vault_without_its_file_starts_nothing(monkeypatch, tmp_path, capsys):
        root = tmp_path / "repo"
        _write_config(root, '[roles.builder]\nkind = "claude"\nmodel = "haiku"\n')
        write_role_fixture(root, "builder")
        target = write_vault(monkeypatch, tmp_path, None)
        monkeypatch.setattr("lean_herdr.workers.dispatch.canonical_root", lambda *a, **kw: root)
        _no_launch(monkeypatch)
        assert main(["builder"]) == 0
        answer = json.loads(capsys.readouterr().out)
        assert answer["ok"] is False
        assert answer["error"].startswith("config_error: ") and str(target) in answer["error"]

In `test_main_reads_config_toml_exactly_once_per_call` (`tests/test_dispatch.py:580`) `dispatch` no longer
holds the name `read_settings`. Replace `real = dispatch_module.read_settings` by `real = read_settings`
and delete the line `monkeypatch.setattr("lean_herdr.workers.dispatch.read_settings", counting)`. The
second `setattr` on `lean_herdr.settings.read_settings` stays and does the counting.

Append to `tests/test_workspace.py` (import `write_vault` from `tests.doubles`):

    def test_up_takes_the_orchestrator_from_the_vault(monkeypatch, tmp_path):
        root = tmp_path / "repo"
        _write_config(root, '[roles.orchestrator]\nkind = "opencode"\nready_timeout_s = 1.5\n')
        write_vault(monkeypatch, tmp_path, '[roles.orchestrator]\nkind = "claude"\nmodel = "opus"\n')
        herdr, _ = herdr_with(monkeypatch, {})
        seen: dict[str, object] = {}
        monkeypatch.setattr(
            workspace,
            "start_orchestrator",
            lambda **kwargs: (seen.update(kwargs), {"ok": True})[1],
        )
        assert workspace.workspace_up(root=root, herdr=herdr)["ok"] is True
        assert (seen["kind"], seen["model"], seen["ready_timeout_s"]) == ("claude", "opus", 1.5)

Append to `tests/test_handlers.py` (import `write_vault` from `tests.doubles`):

    def test_the_keystroke_takes_the_orchestrator_from_the_vault(world, monkeypatch):
        _, _, tmp_path = world
        write_vault(monkeypatch, tmp_path, '[roles.orchestrator]\nkind = "claude"\nmodel = "opus"\n')
        seen = []
        monkeypatch.setattr(
            "lean_herdr.workspace.workspace.start_orchestrator",
            lambda **kw: (seen.append((kw["kind"], kw["model"])), {"ok": True})[1],
        )
        event = json.dumps({"workspace_id": "w2", "workspace": {"cwd": "/repo"}})
        handlers.handle_bootstrap(cfg(tmp_path, HERDR_PLUGIN_EVENT_JSON=event))
        assert seen == [("claude", "opus")]

Append to `tests/test_envcheck.py` (import `SETTINGS_PATH` from `lean_herdr.settings`, and `write_vault`):

    def test_check_names_a_key_both_files_set(monkeypatch, tmp_path):
        root = tmp_path / "repo"
        (root / SETTINGS_PATH).parent.mkdir(parents=True)
        (root / SETTINGS_PATH).write_text('[roles.builder]\nmodel = "haiku"\n', encoding="utf-8")
        write_vault(monkeypatch, tmp_path, '[roles.builder]\nmodel = "sonnet"\n')
        monkeypatch.setattr("shutil.which", which_stub(False))
        warnings = workspace_check(root=root)["warnings"]
        assert any(w.startswith("[roles.builder].model stands in the vault") for w in warnings)


    def test_check_reports_a_broken_vault_as_an_error(monkeypatch, tmp_path):
        root = tmp_path / "repo"
        (root / SETTINGS_PATH).parent.mkdir(parents=True)
        (root / SETTINGS_PATH).write_text("", encoding="utf-8")
        target = write_vault(monkeypatch, tmp_path, "[routing]\n")
        monkeypatch.setattr("shutil.which", which_stub(False))
        errors = workspace_check(root=root)["errors"]
        assert any(e.startswith("config_error: ") and str(target) in e for e in errors), errors

Run: `uv run pytest tests/test_vault_settings.py tests/test_dispatch.py tests/test_workspace.py tests/test_handlers.py tests/test_envcheck.py` —
Expected: 8 FAILED: the 7 new tests and `test_main_reads_config_toml_exactly_once_per_call`, which counts
the read in `settings.py` and finds it there only after step 2.

### Step 2 — implementation

Replace the read at each place. `ruff` names every import that is unused afterwards (`read_settings`,
and `SETTINGS_PATH` in some files); remove exactly those and import `project_settings`.

| Place | Today | New |
|---|---|---|
| `workers/dispatch.py`, `main` | `read_settings(root / SETTINGS_PATH)` | `project_settings(root)` |
| `workspace/workspace.py`, `workspace_up` | `read_settings(path)` | `project_settings(base)` |
| `workspace/checkcmd.py`, `_config_errors` | `read_settings(path)` | `project_settings(root)` |
| `workspace/initcmd.py`, `workspace_init` | `read_settings(base / SETTINGS_PATH)` | `project_settings(base)` |
| `herdrplugin/handlers.py`, `handle_bootstrap` | `read_settings(root / SETTINGS_PATH)` | `project_settings(root)` |
| `plan/plancmd.py`, `_settings` | `read_settings(root / SETTINGS_PATH)` | `project_settings(root)` |
| `providers/cli.py`, `main` | `read_settings(root / SETTINGS_PATH)` | `project_settings(root)` |
| `orders/report.py`, `resolve_agent` | `read_settings(root / SETTINGS_PATH)` | `project_settings(root)` |

`workspace_up` and `_config_errors` keep their `path.is_file()` check: a project without its own file
stays `not_initialised`, vault or not.

Two docstrings name the old call. In `handle_bootstrap` the last sentence becomes: "this is a
keystroke that must not fail into nothing, so an empty config and the built-in defaults carry it."
In `workspace_up` replace `read_settings` in the list of what raises by `project_settings`.

`lean_herdr/workspace/envcheck.py`, below `sandbox_warning`, with
`from lean_herdr.settings import SettingsError, vault_conflicts` among the imports:

    def vault_warnings(root: Path) -> list[str]:
        """Keys the vault and the repository both set. A broken file is `_config_errors`' line."""
        try:
            return vault_conflicts(root)
        except SettingsError:
            return []

`lean_herdr/workspace/checkcmd.py`: import `vault_warnings` beside `sandbox_warning`, and add
`+ vault_warnings(base)` directly behind the sandbox operand of the `"warnings"` sum.

Run the tests of step 1 again — Expected: PASS.

### Step 3 — say it where the operator reads

In `lean_herdr/templates/config.toml` AND `.lean-ctx/lean-herdr/config.toml` replace the first line by:

    # lean-herdr configuration. Precedence: CLI flag > vault > this file > built-in
    # default. The vault is a second config.toml, for `kind`, `model` and
    # `shares_reviewed_model` of a role alone; ~/.config/lean-herdr/config.toml
    # names it for every project of this machine (README, Configuration).

Change nothing else in the repository's copy: its role tables move in the phase `cutover`. Leave
`templates.lock.json` alone: its entry for `config.toml` was already older than the template before this
plan, and refreshing it here would hide that from `workspace check`.
`README.md`, section Configuration: replace the sentence that starts with "Precedence is" by

    Precedence is **CLI flag > vault > file > built-in default**, decided key by key;
    `[default]` applies to every role, `[roles.<role>]` beats `[default]`.

and add below that paragraph:

    The vault keeps runtime and model of every role in one place for all projects of
    this machine. Two files:

        # ~/.config/lean-herdr/config.toml -- nothing but this one key
        vault = "/absolute/path/to/the/vault"

        # <vault>/.lean-ctx/lean-herdr/config.toml -- nothing but role tables
        [roles.builder]
        kind  = "claude"
        model = "sonnet"

    A role takes `kind`, `model` and `shares_reviewed_model` from there; any other key is
    `config_error`. So is a vault that is named but whose file is missing or broken, and
    then nothing starts. Without `vault` only the repository's file counts.
    `lean-herdr workspace check` names every key that stands in both files.

@call gate("lean_herdr/workers/dispatch.py lean_herdr/workspace lean_herdr/herdrplugin/handlers.py lean_herdr/plan/plancmd.py lean_herdr/providers/cli.py lean_herdr/orders/report.py tests/test_vault_settings.py tests/test_dispatch.py tests/test_workspace.py tests/test_handlers.py tests/test_envcheck.py")
4. Run: `uv run ty check` — Expected: `All checks passed!`
@call commit("lean_herdr README.md .lean-ctx/lean-herdr/config.toml tests/test_vault_settings.py tests/test_dispatch.py tests/test_workspace.py tests/test_handlers.py tests/test_envcheck.py", "feat(settings): take every role through the vault")
@phase-end

@phase "task-5"
@call route(implement, core, "lean_herdr/templates/claude/orchestrator.json .lean-ctx/lean-herdr/claude/orchestrator.json .lean-ctx/lean-herdr/templates.lock.json tests/test_worker_permissions.py")
## Task 5: Rights of the Claude orchestrator

**Files:** Modify `lean_herdr/templates/claude/orchestrator.json` and
`tests/test_worker_permissions.py`. The copy and the lock follow by command.

**Interfaces — Produces:** `claude/orchestrator.json` with `permissions.allow` and one more `deny`.

Today the file only denies. Every `lean-herdr dispatch` would stop at a permission dialog. The grants
mirror the orchestrator block of `opencode.jsonc`: all lean-ctx tools, minus the three that write. A
`deny` beats every `allow`.

### Step 1 — failing tests

`tests/test_worker_permissions.py`: in `test_no_worker_gate_ever_names_the_dispatch_verb` the last loop
runs over `CLAUDE_ROLES`, which includes the orchestrator, whose verb it is. Change it to
`for role in WORKERS:`. Then append:

    #: opencode's grants for the orchestrator in Claude Code's spelling, plus lean-ctx's tools.
    CLAUDE_ORCHESTRATOR_ALLOW = [
        "Bash(lean-herdr dispatch:*)",
        "Bash(lean-herdr plan next:*)",
        "Bash(lean-herdr plan show:*)",
        "Bash(lean-herdr plan check:*)",
        "Bash(herdr worktree list:*)",
        "Bash(herdr workspace report-metadata:*)",
        "Bash(wt:*)",
        "Bash(git status:*)",
        "Bash(git log:*)",
        LEAN_CTX_ALL,
    ]


    def test_the_claude_orchestrator_may_do_its_job_and_no_more(gate_root):
        assert claude_rules("orchestrator", "allow", gate_root) == CLAUDE_ORCHESTRATOR_ALLOW


    def test_both_runtimes_grant_the_orchestrator_the_same_commands(gate_root):
        opencode_side = {
            pattern.rstrip("*").rstrip()
            for pattern in shell_patterns(rules("orchestrator", gate_root))
            if pattern != "*"
        }
        claude_side = {
            rule.removeprefix("Bash(").removesuffix(":*)")
            for rule in claude_rules("orchestrator", "allow", gate_root)
            if rule.startswith("Bash(")
        }
        assert claude_side == opencode_side


    def test_the_claude_orchestrator_never_pushes(gate_root):
        assert "Bash(git push:*)" in claude_rules("orchestrator", "deny", gate_root)

Run: `uv run pytest tests/test_worker_permissions.py` — Expected: FAIL in the three new tests, on both
parameters of `gate_root`.

### Step 2 — implementation

`lean_herdr/templates/claude/orchestrator.json`:

    {
      "language": "English",
      "permissions": {
        "allow": [
          "Bash(lean-herdr dispatch:*)",
          "Bash(lean-herdr plan next:*)",
          "Bash(lean-herdr plan show:*)",
          "Bash(lean-herdr plan check:*)",
          "Bash(herdr worktree list:*)",
          "Bash(herdr workspace report-metadata:*)",
          "Bash(wt:*)",
          "Bash(git status:*)",
          "Bash(git log:*)",
          "mcp__lean-ctx__*"
        ],
        "deny": [
          "Edit",
          "Write",
          "NotebookEdit",
          "mcp__lean-ctx__ctx_patch",
          "mcp__lean-ctx__ctx_edit",
          "mcp__lean-ctx__ctx_refactor",
          "Bash(herdr agent:*)",
          "Bash(herdr pane:*)",
          "Bash(git push:*)"
        ]
      }
    }

Write the repository's copy and its lock entry, in this worktree's root:

    uv run python .lean-ctx/lean-herdr/.tmp-refresh.py claude/orchestrator.json

Expected: `refreshed .lean-ctx/lean-herdr/claude/orchestrator.json`. Git ignores the script. If it is
missing, create it first with exactly this content:

    import sys
    from pathlib import Path

    from lean_herdr.workspace.templating import (
        LAYOUT,
        digest,
        read_lock,
        render,
        resolve_values,
        write_lock,
    )

    root, name = Path.cwd(), sys.argv[1]
    lock = read_lock(root)
    body = render(name, resolve_values(lock["values"]))
    (root / LAYOUT[name]).write_bytes(body)
    lock["files"][LAYOUT[name]] = digest(body)
    write_lock(root, values=lock["values"], files=lock["files"])
    print("refreshed", LAYOUT[name])

Run: `uv run pytest tests/test_worker_permissions.py tests/test_templates.py` — Expected: PASS.

Known limit, stated in the spec and accepted: a `Bash(...)` rule does not reach a command sent through
`ctx_shell`. There only the prompt protects, as under opencode. The same may hold for a writing tool called
by name through `ctx_call`; nobody has checked that. Do not try to close either here.

@call gate("tests/test_worker_permissions.py")
4. Run: `uv run ty check` — Expected: `All checks passed!`
@call commit("lean_herdr/templates/claude/orchestrator.json .lean-ctx/lean-herdr/claude/orchestrator.json .lean-ctx/lean-herdr/templates.lock.json tests/test_worker_permissions.py", "feat(roles): grant the claude orchestrator its commands")
@phase-end

@phase "task-6"
@call route(implement, core, "lean_herdr/templates/roles/orchestrator.md .lean-ctx/lean-herdr/roles/orchestrator.md .lean-ctx/lean-herdr/templates.lock.json tests/test_orchestrator_role.py tests/test_roles.py")
## Task 6: One orchestrator prompt for both runtimes

**Files:** Modify `lean_herdr/templates/roles/orchestrator.md`, `tests/test_orchestrator_role.py`,
`tests/test_roles.py`. The copy and the lock follow by command.

**Interfaces — Produces:** the prompt names each lean-ctx tool in both spellings once, then uses the bare
name, and limits the waits itself: opencode's `steps: 60` does not exist under Claude Code.

### Step 1 — failing tests

Append to `tests/test_orchestrator_role.py`:

    def test_roles_name_each_tool_in_both_spellings():
        for path in ROLES:
            text = path.read_text(encoding="utf-8")
            for tool in ("ctx_shell", "ctx_call"):
                assert f"`mcp__lean-ctx__{tool}`" in text
                assert f"`lean-ctx_{tool}`" in text
            assert "`select:mcp__lean-ctx__ctx_shell,mcp__lean-ctx__ctx_call`" in text


    def test_roles_limit_the_waits_themselves():
        for path in ROLES:
            text = " ".join(path.read_text(encoding="utf-8").split())
            assert "at most 40 wait calls per order" in text
            assert "steps: 60" not in text, "that limit is opencode's alone"

`tests/test_roles.py`, `test_orchestrator_gives_every_wait_a_shell_timeout`: the first expected part becomes

    "through `ctx_shell`, and pass every wait call `--timeout-ms 90000`",

Run: `uv run pytest tests/test_orchestrator_role.py tests/test_roles.py` — Expected: 3 FAILED.

### Step 2 — implementation

`lean_herdr/templates/roles/orchestrator.md`. First, directly below the heading `## Tooling`, insert:

    This prompt names lean-ctx's tools by their bare name. Your runtime adds a prefix:

    | Here | Claude Code | opencode |
    |---|---|---|
    | `ctx_shell` | `mcp__lean-ctx__ctx_shell` | `lean-ctx_ctx_shell` |
    | `ctx_call` | `mcp__lean-ctx__ctx_call` | `lean-ctx_ctx_call` |

    If Claude Code lists them without a schema, load both once: `ToolSearch` with
    `select:mcp__lean-ctx__ctx_shell,mcp__lean-ctx__ctx_call`.

Second, in "### 3. Let it wait", replace the three paragraphs from "A worker writes a progress note" to
"never read archives with `cat` or `grep`." by:

    A worker writes a progress note at least every 10 minutes of long work. Run every
    shell command, this wait included, through `ctx_shell`, and pass every wait
    call `--timeout-ms 90000`: that stays under the foreground limit of the tool. One
    call lasts exactly that long; it never extends itself.

    While the answer is `no_reply` and its `last_note_age_min` is below `note_max_age_min`
    (`[await]` in the config), repeat `dispatch --await` with the same task id. Without a
    fresh note, escalate. Count your calls: at most 40 wait calls per order, however fresh
    the notes are. After the 40th, escalate with `no_reply`.

    Read archived results with `ctx_call` and `name=ctx_expand` (with `id`, `search`
    or `head`). `ctx_expand` is not a direct tool; never read archives with `cat` or `grep`.

Third, in "## Model and runtime", directly behind the first sentence (it ends with "that role's model and
runtime."), insert:

    If this machine names a vault in `~/.config/lean-herdr/config.toml`, the vault's
    `[roles.<role>]` beats both values: name that file when the human asks where to change them.

Write the repository's copy and its lock entry, in this worktree's root:

    uv run python .lean-ctx/lean-herdr/.tmp-refresh.py roles/orchestrator.md

Expected: `refreshed .lean-ctx/lean-herdr/roles/orchestrator.md`. Git ignores the script. If it is missing,
create it first with exactly this content:

    import sys
    from pathlib import Path

    from lean_herdr.workspace.templating import (
        LAYOUT,
        digest,
        read_lock,
        render,
        resolve_values,
        write_lock,
    )

    root, name = Path.cwd(), sys.argv[1]
    lock = read_lock(root)
    body = render(name, resolve_values(lock["values"]))
    (root / LAYOUT[name]).write_bytes(body)
    lock["files"][LAYOUT[name]] = digest(body)
    write_lock(root, values=lock["values"], files=lock["files"])
    print("refreshed", LAYOUT[name])

Run: `uv run pytest tests/test_orchestrator_role.py tests/test_roles.py tests/test_role_prohibitions.py tests/test_templates.py` —
Expected: PASS.

@call gate("tests/test_orchestrator_role.py tests/test_roles.py")
4. Run: `uv run ty check` — Expected: `All checks passed!`
@call commit("lean_herdr/templates/roles/orchestrator.md .lean-ctx/lean-herdr/roles/orchestrator.md .lean-ctx/lean-herdr/templates.lock.json tests/test_orchestrator_role.py tests/test_roles.py", "docs(roles): one orchestrator prompt for claude and opencode")
@phase-end

@phase "task-7"
@call route(implement, core, "lean_herdr/settings.py lean_herdr/workers/dispatch.py lean_herdr/workspace/workspace.py lean_herdr/workspace/checkcmd.py README.md INSTALL.md tests/test_dispatch.py tests/test_workspace.py tests/test_checkcmd.py")
## Task 7: Start the orchestrator like a Claude worker

**Files:** Modify the files of the route line.

**Interfaces — Consumes:** `role_problem`, `missing_agent_config`, `role_prompt_path` (`settings.py`);
`agent_args(kind, model, role_file, role, *, root) -> list[str]` (`workers/dispatch.py`).
**Produces:** `orchestrator_problem(root: Path, kind: str) -> str | None` in `lean_herdr/settings.py`.
`agent_args` leaves `--model` out when `model` is empty.

### Step 1 — failing tests

Append to `tests/test_dispatch.py`:

    def test_a_claude_start_without_a_model_omits_the_flag():
        prompt = ROOT / ".lean-ctx" / "lean-herdr" / "roles" / "orchestrator.md"
        assert agent_args("claude", "", prompt, "orchestrator", root=ROOT) == [
            "--append-system-prompt-file",
            "/repo/.lean-ctx/lean-herdr/roles/orchestrator.md",
            "--settings",
            "/repo/.lean-ctx/lean-herdr/claude/orchestrator.json",
        ]

`tests/test_workspace.py` (import `write_role_fixture` from `tests.doubles`, `claude_settings_path` and
`role_prompt_path` from `lean_herdr.settings`):

- Fixture `_project` calls `write_role_fixture(ROOT, "orchestrator")` instead of
  `write_opencode_config(ROOT)`. It writes `opencode.jsonc` as well. Remove the import if it is unused then.
- Add below `_project`:

      def role_args(root: Path) -> list[str]:
          """What a claude orchestrator of `root` gets besides its model."""
          return [
              "--append-system-prompt-file",
              str(role_prompt_path(root, "orchestrator")),
              "--settings",
              str(claude_settings_path(root, "orchestrator")),
          ]

- `test_a_claude_orchestrator_gets_no_server` (line 593): the assertion on `--agent` becomes

      start = next(c for c in proc.calls if c[1:3] == ["agent", "start"])
      assert start[start.index("--") + 1 :] == ["--model", "opus", *role_args(ROOT)]

- `test_up_carries_every_value_out_of_a_real_config_file` (line 744): call
  `write_role_fixture(tmp_path, "orchestrator")` behind `_write_config(tmp_path, CONFIG)`. The assertion on
  `--agent` becomes

      start = next(c for c in proc.calls if c[1:3] == ["agent", "start"])
      assert start[start.index("--") + 1 :] == ["--model", "opus", *role_args(tmp_path)]

- `test_a_claude_orchestrator_needs_no_opencode_config` (line 677): before `core(...)`, write the role
  files and take the opencode file away again:

      write_role_fixture(tmp_path, "orchestrator")
      (tmp_path / "opencode.jsonc").unlink()

  Take `proc` from `herdr_with` instead of `_`, and add at the end:

      start = next(c for c in proc.calls if c[1:3] == ["agent", "start"])
      assert start[start.index("--") + 1 :] == role_args(tmp_path), "no model: no --model"

- Append:

      def test_a_claude_orchestrator_without_its_files_starts_nothing(monkeypatch, tmp_path):
          """Named before a pane exists: the prompt first, then the settings file."""
          for missing in (role_prompt_path, claude_settings_path):
              write_role_fixture(tmp_path, "orchestrator")
              path = missing(tmp_path, "orchestrator")
              path.unlink()
              herdr, proc = herdr_with(monkeypatch, WOULD_WORK)
              answer = core(herdr, root=tmp_path, kind="claude", model="opus")
              assert answer["ok"] is False
              assert answer["error"].startswith("no_agent_config: ")
              assert str(path) in answer["error"] and INIT_HINT in answer["error"]
              assert proc.calls == [], proc.flat()

Append to `tests/test_checkcmd.py`:

    def test_a_claude_orchestrator_without_its_settings_file_is_an_error(monkeypatch, repo, snapshot):
        initialised(monkeypatch, repo)
        monkeypatch.setattr("shutil.which", which_stub(False))
        (repo / SETTINGS_PATH).write_text(
            '[roles.orchestrator]\nkind = "claude"\n', encoding="utf-8"
        )
        path = claude_settings_path(repo, "orchestrator")
        path.unlink()
        errors = workspace_check(root=repo)["errors"]
        assert any(e.startswith("no_agent_config: ") and str(path) in e for e in errors), errors

Run: `uv run pytest tests/test_dispatch.py tests/test_workspace.py tests/test_checkcmd.py` — Expected:
6 FAILED.

### Step 2 — implementation

`lean_herdr/settings.py`, at the end:

    def orchestrator_problem(root: Path, kind: str) -> str | None:
        """Why the orchestrator could not start here. None: nothing found.

        A claude orchestrator travels as files, like every claude worker: prompt and
        settings. opencode resolves its name out of `opencode.jsonc`, which names the prompt.
        `workspace up`, the keystroke and `workspace check` ask this one function.
        """
        if kind == "claude":
            return role_problem(root, "orchestrator", kind, role_prompt_path(root, "orchestrator"))
        return missing_agent_config(root, kind, "orchestrator")

`lean_herdr/workers/dispatch.py`, the claude branch of `agent_args`:

    if kind == "claude":
        return [
            # Only the orchestrator may come without a model: `dispatch` refuses a worker.
            *(["--model", model] if model else []),
            "--append-system-prompt-file",
            str(role_file),
            "--settings",
            str(claude_settings_path(root, role)),
        ]

`lean_herdr/workspace/workspace.py`, in `start_orchestrator`:

- The guard at the top becomes `problem = orchestrator_problem(root, kind)`. Its error line stays.
- The comment that starts with `# NOT agent_args()` and the four lines behind it that build `agent_args`
  become:

      # The same arguments a claude worker gets: model, role prompt, settings file. For
      # opencode the list is empty: its first session carries agent and model.
      native_args = agent_args(
          kind, model, role_prompt_path(root, "orchestrator"), "orchestrator", root=root
      )

- The call of `opencode.start` gets `agent_args=native_args`.
- Import `agent_args` from `lean_herdr.workers.dispatch`, and `orchestrator_problem` and
  `role_prompt_path` from `lean_herdr.settings`. `missing_agent_config` is unused then.
- The comment above `OPENCODE_ORCHESTRATOR` ends today with "claude still gets it as `--agent`."
  Replace that half sentence by "claude gets its role as files (`dispatch.agent_args`)."

`lean_herdr/workspace/checkcmd.py`, in `_config_errors`:

    problem = orchestrator_problem(root, orchestrator)

Import it, and remove `missing_agent_config` and `OPENCODE_ORCHESTRATOR` from the imports if `ruff` names
them as unused.

Run the tests of step 1 again — Expected: PASS.

### Step 3 — documentation

- `README.md`, table under "How it works": the runtime of the orchestrator becomes
  `Claude Code, or opencode with a cheap model`.
- `README.md`, the sentence that ends with "a claude orchestrator is denied `herdr agent` and `herdr pane`."
  continues with: `Those rules cover its Bash tool; for a command through ctx_shell only the role prompt holds.`
- `README.md`, the paragraph on the settings files that ends with "`lean-herdr plan`, the rest of `herdr` and `wt`.":
  `orchestrator.json` also denies `git push` and now grants the commands of its job; name both there.
- `README.md`, "The orchestrator does not start itself": `workspace up` reads `[roles.orchestrator]` from
  `.lean-ctx/lean-herdr/config.toml` `and from the vault, if this machine names one`.
- `README.md`, same section, behind the paragraph on `workspace up`, add:

      On Claude Code the orchestrator starts like a worker: with its model,
      `.lean-ctx/lean-herdr/roles/orchestrator.md` as the role prompt and
      `.lean-ctx/lean-herdr/claude/orchestrator.json` as its settings. If one of the two files
      is missing, `up` answers `no_agent_config` before it opens a pane.

- `INSTALL.md`, runtime table: `opencode` is for `roles that run on opencode, by default the orchestrator; …`
  (the rest of the cell stays), and Claude Code is for `orchestrator, builder and every other role on claude`.

@call gate("lean_herdr/settings.py lean_herdr/workers/dispatch.py lean_herdr/workspace/workspace.py lean_herdr/workspace/checkcmd.py tests/test_dispatch.py tests/test_workspace.py tests/test_checkcmd.py")
4. Run: `uv run ty check` — Expected: `All checks passed!`
@call commit("lean_herdr/settings.py lean_herdr/workers/dispatch.py lean_herdr/workspace/workspace.py lean_herdr/workspace/checkcmd.py README.md INSTALL.md tests/test_dispatch.py tests/test_workspace.py tests/test_checkcmd.py", "feat(workspace): start the orchestrator on claude like a worker")
@phase-end

@phase "cutover"
## Cutover and acceptance (controller and human)

### Step 1 — the two files outside the repository (human confirms)

`~/.config/lean-herdr/config.toml`:

    vault = "/mnt/endeavouros/home/tholo/Dokumente/Herdr-Vault"

`/mnt/endeavouros/home/tholo/Dokumente/Herdr-Vault/.lean-ctx/lean-herdr/config.toml`:

    [roles.orchestrator]
    kind = "claude"
    model = "opus"

    [roles.builder]
    kind = "claude"
    model = "sonnet"

    [roles.lite]
    kind = "claude"
    model = "sonnet"

    [roles.reviewer]
    kind = "claude"
    model = "opus"

    [roles.plan-writer]
    kind = "claude"
    model = "opus"

    [roles.plan-reviewer]
    kind = "claude"
    model = "opus"
    shares_reviewed_model = true

If one of the files exists already, show it to the human first. Do not overwrite it.

### Step 2 — take the same keys out of the repository, on `plan/claude-orch`

`.lean-ctx/lean-herdr/config.toml`: remove every active `kind`, `model` and `shares_reviewed_model` line of
the six role tables, and each table header that has no key left. `[roles.orchestrator]` keeps
`profile = "minimal"`. `[routing]` with `setup = "lite"` stays.

Run: `uv run pytest` — Expected: PASS. Commit:

@call commit(".lean-ctx/lean-herdr/config.toml", "chore(config): move role models into the vault")

### Step 3 — clear the main checkout, then merge

When this plan was written, `/home/tholo/Scripts/lean-herdr` carried uncommitted changes in
`.config/wt.toml`, `.lean-ctx/lean-herdr/config.toml` and `.lean-ctx/lean-herdr/templates.lock.json`. This
branch changes the last two, so the merge stops until they are gone. The human decides what happens to
them. Neither stash, reset nor commit them unasked. For the decision:

- `config.toml` sets `shares_reviewed_model = true` for the plan reviewer. Step 1 covers that, so the edit
  can go. Committed on `main`, it would conflict with step 2.
- `wt.toml` lacks the `post-merge` hook that reinstalls lean-herdr, and the lock carries the hash of exactly
  that file: an `init` of an older package wrote it, not a hand. Committed on `main`, it fails the
  `pre-merge` tests, because the template still has the hook. Without the hook for good, the template has
  to change too.
- With the hook in place the merge reinstalls lean-herdr in the background. Let it finish before step 4.

After that merge without a squash: every task commit passed its own review and stays. Once no pane runs
in the worktree any more, remove it. Pushing stays with the human.

    wt -C /home/tholo/Scripts/lean-herdr.plan-claude-orch merge main --yes --no-commit --no-remove
    wt -C /home/tholo/Scripts/lean-herdr remove plan/claude-orch --yes

Expected: `main` carries one commit per task. Never `--force`.

### Step 4 — reinstall and check

    uv tool install --reinstall "lean-herdr @ git+file:///home/tholo/Scripts/lean-herdr@main"
    lean-herdr workspace check

Expected: `"ok": true`, no line with `stands in the vault`, no line with `separate environment`.

### Step 5 — acceptance by hand (spec section 8, points 1 to 3)

1. `herdr plugin list` shows no warning for `lean.herdr`.
2. Change the model of `lite` in the vault's file. The next `lean-herdr dispatch --work setup` starts with
   it: read the argument in `herdr pane process-info --pane <pane>`. Change it back.
3. `lean-herdr workspace up` starts the orchestrator on Claude Opus, and it takes a small order through to
   the review without a permission dialog.
4. The key "Start the orchestrator in this workspace" shows a notification while `orch` runs
   (`the orchestrator is already running`).

Points 4 and 5 of the spec's list belong to plan 2. Record the results with `ctx_session`
(`action=finding`).
@phase-end
