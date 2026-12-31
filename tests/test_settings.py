import re
import subprocess
import tomllib
from pathlib import Path

import pytest

from lean_herdr.settings import (
    AWAIT_ALLOWED,
    KINDS,
    ROOT_KEYS,
    AwaitSettings,
    RoleSettings,
    SettingsError,
    WorkspaceSettings,
    await_settings,
    claude_settings_path,
    load_jsonc,
    missing_agent_config,
    model_warnings,
    read_settings,
    role_for_work,
    role_problem,
    role_prompt_path,
    settings_for,
    work_roles,
    workspace_settings,
)
from lean_herdr.workspace.templating import TEMPLATES


def test_without_a_file_the_defaults_apply(tmp_path):
    """The config is an option, not an obligation."""
    assert read_settings(tmp_path / "does-not-exist.toml") == {}
    assert settings_for("builder") == RoleSettings(profile="standard")


def test_the_profile_follows_the_role():
    assert settings_for("orchestrator").profile == "minimal"
    assert settings_for("builder").profile == "standard"
    assert settings_for("reviewer").profile == "standard"


def test_every_allowed_role_key_has_a_type():
    """`ALLOWED` comes from the RoleSettings fields, `_TYPES` is written by hand.

    `_check_types` lets a key through on `ALLOWED` and then indexes `_TYPES[key]`:
    a field added to the dataclass and forgotten in the table is not a SettingsError
    but a KeyError, where every caller expects a SettingsError.
    """
    from lean_herdr import settings

    assert set(settings._TYPES) == settings.ALLOWED


def test_default_overlays_the_builtin_and_roles_overlays_default():
    data = {
        "default": {"direction": "down", "ratio": 0.4},
        "roles": {"builder": {"ratio": 0.7}},
    }
    builder = settings_for("builder", data)
    assert builder.direction == "down", "[default] applies to every role"
    assert builder.ratio == 0.7, "[roles.builder] beats [default]"
    assert settings_for("reviewer", data).ratio == 0.4


def test_default_also_beats_the_builtin_role_default():
    data = {"default": {"profile": "power"}}
    assert settings_for("orchestrator", data).profile == "power"


def test_broken_toml_does_not_stay_silent(tmp_path):
    path = tmp_path / "lean-herdr.toml"
    path.write_text("[default\n", encoding="utf-8")
    with pytest.raises(SettingsError, match="malformed"):
        read_settings(path)


def test_unknown_keys_do_not_stay_silent():
    """A typo that quietly evaporates is worse than a crash."""
    with pytest.raises(SettingsError, match="direktion"):
        settings_for("builder", {"default": {"direktion": "down"}})


def test_a_wrong_direction_does_not_stay_silent():
    with pytest.raises(SettingsError, match="direction"):
        settings_for("builder", {"default": {"direction": "links"}})


def test_a_wrong_type_does_not_stay_silent():
    with pytest.raises(SettingsError, match="ratio"):
        settings_for("builder", {"default": {"ratio": "half"}})


@pytest.mark.parametrize("value", [0.0, 1.0, 1.5, -0.2])
def test_ratio_must_lie_between_zero_and_one(value):
    with pytest.raises(SettingsError, match="ratio"):
        settings_for("builder", {"default": {"ratio": value}})


@pytest.mark.parametrize("key", ["ratio", "ready_timeout_s"])
@pytest.mark.parametrize("value", [True, False])
def test_a_bool_is_not_a_number(key, value):
    """`isinstance(True, int)` is True -- so a bool slips through the type
    check unless it is rejected by name.

    `ready_timeout_s = true` would then pass `float(True) == 1.0 > 0` as well
    and become a live one-second agent-ready timeout: a wrong value silently
    turned into a working one, which is exactly what a present-but-wrong file
    must never do. `ratio = true` is caught by its 0..1 bounds anyway -- but
    then the message blames the range instead of the type, so both keys are
    rejected by name and the message says `is bool`.
    """
    with pytest.raises(SettingsError, match=rf"{key}: {value} is bool"):
        settings_for("builder", {"default": {key: value}})


def test_ready_timeout_must_be_positive():
    with pytest.raises(SettingsError, match="ready_timeout_s"):
        settings_for("builder", {"default": {"ready_timeout_s": 0}})


@pytest.mark.parametrize("template", ["{branch}", "{role}", "worker", "{role}-{twig}"])
def test_a_name_template_missing_either_placeholder_is_rejected(template):
    """The reuse key is (branch, role) -- otherwise a reviewer dispatch hits
    the running builder of that branch."""
    with pytest.raises(SettingsError, match="name_template"):
        settings_for("builder", {"default": {"name_template": template}})


@pytest.mark.parametrize(
    "text, offender",
    [
        ('direction = "down"\n', "'direction'"),
        ('[defaults]\ndirection = "down"\n', "'defaults'"),
        ('[role.builder]\ndirection = "down"\n', "'role'"),
    ],
    ids=["no-section-header", "defaults-typo", "role-typo"],
)
def test_misplaced_top_level_content_does_not_stay_silent(tmp_path, text, offender):
    """A typo one level up evaporates just as quietly as one inside a section
    -- and hands the operator plain defaults instead of an error."""
    path = tmp_path / "lean-herdr.toml"
    path.write_text(text, encoding="utf-8")
    data = read_settings(path)
    with pytest.raises(SettingsError, match=re.escape(offender)):
        settings_for("builder", data)


@pytest.mark.parametrize("roles", ["builder", [1, 2], 3])
def test_a_non_table_roles_does_not_raise_attribute_error(roles):
    """The caller catches SettingsError -- an AttributeError slips past it."""
    with pytest.raises(SettingsError, match="roles is not a table"):
        settings_for("builder", {"roles": roles})


@pytest.mark.parametrize("data", [["x"], "x", 3, ("default", {})])
def test_non_mapping_settings_data_does_not_raise_attribute_error(data):
    with pytest.raises(SettingsError, match="root is not a table"):
        settings_for("builder", data)


def test_a_valid_file_survives_the_top_level_check(tmp_path):
    """Guard against over-correcting: role names stay free-form, and a file
    that only uses [default] and [roles.*] behaves exactly as before."""
    path = tmp_path / "lean-herdr.toml"
    path.write_text(
        '[default]\ndirection = "down"\n\n[roles.whatever]\nratio = 0.3\n',
        encoding="utf-8",
    )
    data = read_settings(path)
    assert settings_for("whatever", data) == RoleSettings(
        direction="down", ratio=0.3, profile="standard"
    )
    assert settings_for("builder", data).direction == "down"
    assert settings_for("builder", data).ratio is None


def test_the_shipped_template_changes_nothing(tmp_path):
    """As SHIPPED the file is fully commented out -- that is its purpose.

    Read the TEMPLATE from git, not the working tree and not this repo's
    own copy: the template is what `lean-herdr workspace init` writes into
    a stranger's project, and the first operator who uncomments a line
    must not get a red suite plus a dirty tree. If git cannot answer,
    skip -- a skip is honest, a false pass is not.
    """
    root = Path(__file__).resolve().parents[1]
    template = Path("lean_herdr") / "templates" / "config.toml"
    try:
        shipped = subprocess.run(
            ["git", "show", f"HEAD:{template.as_posix()}"],
            cwd=root,
            capture_output=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        pytest.skip(f"git is unavailable: {exc}")
    if shipped.returncode != 0:
        pytest.skip(f"{template} is not in HEAD yet")
    path = tmp_path / template.name
    path.write_bytes(shipped.stdout)
    data = read_settings(path)
    assert data == {}, f"{template} carries active values: {sorted(data)}"
    assert settings_for("builder", data) == RoleSettings(profile="standard")
    assert settings_for("reviewer", data) == RoleSettings(profile="standard")
    assert settings_for("orchestrator", data) == RoleSettings(profile="minimal", kind="opencode")


def test_the_llm_section_is_read_and_defaults_to_empty():
    from lean_herdr.settings import LlmSettings, llm_settings

    assert llm_settings({}) == LlmSettings()
    assert llm_settings({"llm": {"model": "a/b"}}).model == "a/b"
    assert llm_settings({"llm": {"prereview_effort": "medium"}}).effort == ""


def test_the_llm_section_no_longer_breaks_the_whole_file():
    """Before this task `[llm]` made EVERY lean-herdr dispatch call fail."""
    from lean_herdr.settings import settings_for

    assert settings_for("builder", {"llm": {"model": "a/b"}}).profile == "standard"


@pytest.mark.parametrize(
    "block",
    [
        {"modell": "a/b"},
        {"model": 5},
        {"effort": "mininal"},
        {"prereview_effort": "enormous"},
    ],
    ids=["unknown-key", "wrong-type", "typo-in-effort", "unknown-effort"],
)
def test_a_wrong_llm_value_is_loud(block):
    from lean_herdr.settings import SettingsError, llm_settings

    with pytest.raises(SettingsError):
        llm_settings({"llm": block})


def test_the_llm_section_must_be_a_table():
    from lean_herdr.settings import SettingsError, llm_settings

    with pytest.raises(SettingsError, match="not a table"):
        llm_settings({"llm": "a/b"})


def _write_llm_files(root, *, config=None, overlay=None):
    """Both files where settings.py says they live, never at a literal.

    A fixture that spells the path out itself tests the missing-file path
    under a name that promises the opposite the day one of them moves.
    """
    from lean_herdr.settings import OVERLAY_PATH, SETTINGS_PATH

    for relative, text in ((SETTINGS_PATH, config), (OVERLAY_PATH, overlay)):
        if text is None:
            continue
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def test_claude_is_the_provider_nobody_has_to_name():
    from lean_herdr.settings import llm_settings

    assert llm_settings({}).provider == "claude"
    assert llm_settings({"llm": {"model": "sonnet"}}).provider == "claude"
    assert llm_settings({"llm": {"provider": "openrouter"}}).provider == "openrouter"


@pytest.mark.parametrize("value", ["openai", "Claude", ""])
def test_a_provider_nobody_knows_is_refused_with_the_known_ones(value):
    from lean_herdr.settings import SettingsError, llm_settings

    with pytest.raises(SettingsError, match=r"llm.provider=.*'claude', 'openrouter'"):
        llm_settings({"llm": {"provider": value}})


@pytest.mark.parametrize(
    "overlay", ['[llm]\nmodel = "auto/pick"\n', '[llm]\nmodel = "auto"\n', "[llm]\nmodel = 5\n"]
)
def test_with_claude_the_overlay_does_not_count(tmp_path, overlay):
    """It names a model out of OpenRouter's catalogue. A broken one stops nothing, either."""
    from lean_herdr.settings import LlmSettings, llm_settings_layered

    _write_llm_files(tmp_path, overlay=overlay)
    assert llm_settings_layered(tmp_path) == LlmSettings()


def test_neither_file_is_every_default(tmp_path):
    """Both files are optional, exactly like the single one was."""
    from lean_herdr.settings import LlmSettings, llm_settings_layered

    assert llm_settings_layered(tmp_path) == LlmSettings()


def test_the_overlay_alone_reaches_the_caller(tmp_path):
    from lean_herdr.settings import llm_settings_layered

    _write_llm_files(
        tmp_path, config='[llm]\nprovider = "openrouter"\n', overlay='[llm]\nmodel = "auto/pick"\n'
    )
    assert llm_settings_layered(tmp_path).model == "auto/pick"


def test_config_toml_alone_reaches_the_caller(tmp_path):
    from lean_herdr.settings import llm_settings_layered

    _write_llm_files(tmp_path, config='[llm]\nmodel = "by/hand"\n')
    assert llm_settings_layered(tmp_path).model == "by/hand"


def test_the_overlay_gives_model_and_nothing_else(tmp_path):
    """The check writes one key, and the chain in llm.py knows the overlay for one key.

    A valid `effort` or `prereview_model` in the overlay is IGNORED, not refused:
    refusing it would fail `dispatch` over a file that says nothing wrong. An invalid
    one still raises -- `test_a_broken_overlay_is_a_config_error_too` holds that.
    """
    from lean_herdr.settings import LlmSettings, llm_settings_layered

    _write_llm_files(
        tmp_path,
        config='[llm]\nprovider = "openrouter"\nprereview_effort = "high"\n',
        overlay='[llm]\nmodel = "auto/pick"\neffort = "low"\nprereview_model = "auto/judge"\n',
    )
    got = llm_settings_layered(tmp_path)
    assert got == LlmSettings("auto/pick", prereview_effort="high", provider="openrouter")


def test_config_toml_beats_the_overlay_where_it_speaks(tmp_path):
    """The operator's hand survives every daily check.

    The overlay is what a machine wrote. Where config.toml names `model`, the
    overlay's `model` is gone -- and the three other keys it carries here never
    arrive at all, spoken over or not.
    """
    from lean_herdr.settings import LlmSettings, llm_settings_layered

    _write_llm_files(
        tmp_path,
        config='[llm]\nprovider = "openrouter"\nmodel = "by/hand"\nprereview_effort = "high"\n',
        overlay=(
            '[llm]\nmodel = "auto/pick"\nprereview_model = "auto/judge"\n'
            'effort = "low"\nprereview_effort = "minimal"\n'
        ),
    )
    got = llm_settings_layered(tmp_path)
    assert got == LlmSettings("by/hand", prereview_effort="high", provider="openrouter")


def test_an_empty_value_in_the_foreground_lets_the_overlay_through(tmp_path):
    """`model = ""` is "not set" here too -- the rule `llm._first()` follows.

    Blanking the key instead would leave the operator no way back to the
    overlay short of deleting the line.
    """
    from lean_herdr.settings import llm_settings_layered

    _write_llm_files(
        tmp_path,
        config='[llm]\nprovider = "openrouter"\nmodel = ""\n',
        overlay='[llm]\nmodel = "auto/pick"\n',
    )
    assert llm_settings_layered(tmp_path).model == "auto/pick"


def test_handed_in_data_beats_the_file_on_disk(tmp_path):
    """`data` is config.toml ALREADY READ -- dispatch.main() hands it in.

    Precedence only, and the name says so now: the file says one thing,
    `data` says another, and `data` wins. This would stay green against an
    implementation that read the file anyway and then discarded it, so it
    is NOT the proof that the read is spared --
    `test_main_reads_config_toml_exactly_once_per_call` in
    tests/test_dispatch.py counts the reads and is.
    """
    from lean_herdr.settings import llm_settings_layered

    _write_llm_files(
        tmp_path,
        config='[llm]\nmodel = "from/disk"\n',
        overlay='[llm]\nmodel = "auto/pick"\n',
    )
    got = llm_settings_layered(tmp_path, {"llm": {"model": "from/data"}})
    assert got.model == "from/data"


@pytest.mark.parametrize(
    "text",
    ["[llm]\nmodel = 5\n", '[llm]\nmodel = "unclosed\n'],
    ids=["wrong-type", "malformed-toml"],
)
def test_a_broken_overlay_is_loud_here(tmp_path, text):
    """Loud in settings.py. `llm.file_settings()` is the one place that
    swallows it, and it does so for both files at once."""
    from lean_herdr.settings import SettingsError, llm_settings_layered

    _write_llm_files(tmp_path, config='[llm]\nprovider = "openrouter"\n', overlay=text)
    with pytest.raises(SettingsError):
        llm_settings_layered(tmp_path)


@pytest.mark.parametrize(
    "text",
    ["[llm]\nmodel = 5\n", '[llm]\nmodel = "unclosed\n'],
    ids=["wrong-type", "malformed-toml"],
)
def test_a_broken_overlay_is_an_overlay_error_and_still_a_settings_error(tmp_path, text):
    """Its own class for the one reader that must tell it apart, and a
    SettingsError for every loud path that already catches one."""
    from lean_herdr.settings import (
        OVERLAY_PATH,
        OverlayError,
        SettingsError,
        llm_settings_layered,
    )

    _write_llm_files(
        tmp_path, config='[llm]\nprovider = "openrouter"\nmodel = "by/hand"\n', overlay=text
    )
    with pytest.raises(OverlayError, match="lean-herdr models apply") as caught:
        llm_settings_layered(tmp_path)
    assert isinstance(caught.value, SettingsError)
    assert str(OVERLAY_PATH) in str(caught.value)


def test_a_broken_config_toml_is_not_an_overlay_error(tmp_path):
    """config.toml is read first: a file broken in both places names the operator's."""
    from lean_herdr.settings import OverlayError, SettingsError, llm_settings_layered

    _write_llm_files(tmp_path, config="[llm]\nmodel = 5\n", overlay="[llm]\nmodel = 6\n")
    with pytest.raises(SettingsError) as caught:
        llm_settings_layered(tmp_path)
    assert not isinstance(caught.value, OverlayError)


def test_an_unknown_workspace_key_does_not_stay_silent():
    with pytest.raises(SettingsError, match="unknown keys"):
        workspace_settings({"workspace": {"labl": "x"}})


def test_a_workspace_key_under_roles_is_still_unknown():
    """[workspace] is its own dataclass, not a widened RoleSettings."""
    with pytest.raises(SettingsError, match="unknown keys"):
        settings_for("builder", {"roles": {"builder": {"label": "x"}}})


def test_a_kind_no_role_prompt_is_written_for_is_rejected():
    """The check moved with the key: `kind` is a role setting now."""
    with pytest.raises(SettingsError, match="builder: kind="):
        settings_for("builder", {"roles": {"builder": {"kind": "codex"}}})


def test_a_role_carries_its_own_model_and_kind():
    values = settings_for("builder", {"roles": {"builder": {"kind": "claude", "model": "sonnet"}}})
    assert values.kind == "claude"
    assert values.model == "sonnet"


def test_only_the_orchestrator_has_a_built_in_kind():
    """A worker says it -- by flag or by config -- or `dispatch` refuses.

    Started on the wrong runtime it resolves a role prompt that is not
    written for it, so there is nothing sensible to fall back to.
    """
    assert settings_for("orchestrator").kind == "opencode"
    assert settings_for("builder").kind == ""
    assert settings_for("reviewer").kind == ""


def test_workspace_model_names_its_new_home():
    """ "unknown keys ['model']" is true and useless -- it sends the reader
    hunting for a typo instead of to the new home.
    """
    with pytest.raises(SettingsError, match=r"\[roles.orchestrator\].model"):
        workspace_settings({"workspace": {"model": "x"}})
    with pytest.raises(SettingsError, match=r"\[roles.orchestrator\].kind"):
        workspace_settings({"workspace": {"kind": "claude"}})
    with pytest.raises(SettingsError) as both:
        workspace_settings({"workspace": {"model": "x", "kind": "claude"}})
    assert "workspace.model has moved" in str(both.value)
    assert "workspace.kind has moved" in str(both.value)


def test_a_literal_label_is_valid_but_an_unknown_placeholder_is_not():
    assert workspace_settings({"workspace": {"label": "work"}}).label == "work"
    with pytest.raises(SettingsError, match="not formattable"):
        workspace_settings({"workspace": {"label": "{branch}"}})


def test_no_workspace_section_means_every_default():
    assert workspace_settings({}) == WorkspaceSettings()


def test_a_default_model_reaches_every_role():
    """The mechanics of `ALLOWED`, held down so nobody reads it as an accident.

    `[default]` is overlaid onto every role, the orchestrator included --
    one line sets the model for the whole project.
    """
    data = {"default": {"model": "sonnet"}}
    assert [settings_for(role, data).model for role in ("builder", "reviewer", "orchestrator")] == [
        "sonnet",
        "sonnet",
        "sonnet",
    ]


@pytest.mark.parametrize(
    ("data", "pairs"),
    [
        pytest.param(
            {"roles": {"builder": {"model": "sonnet"}, "reviewer": {"model": "opus"}}},
            [],
            id="two models, nothing to say",
        ),
        pytest.param(
            {"roles": {"builder": {"model": "sonnet"}, "reviewer": {"model": "sonnet"}}},
            ["builder"],
            id="one model, and nobody said so",
        ),
        pytest.param(
            {
                "roles": {
                    "builder": {"model": "sonnet"},
                    "reviewer": {"model": "sonnet", "shares_reviewed_model": True},
                }
            },
            [],
            id="one model, and it is meant",
        ),
        pytest.param({}, [], id="no model at all is not a shared model"),
        pytest.param(
            {
                "routing": {"rename": "refactorer"},
                "roles": {"refactorer": {"model": "sonnet"}, "reviewer": {"model": "sonnet"}},
            },
            ["refactorer"],
            id="a work of the project's own is paired too",
        ),
        pytest.param(
            {"routing": {"implement": "reviewer"}, "roles": {"reviewer": {"model": "sonnet"}}},
            [],
            id="one role behind both works is no pair",
        ),
        pytest.param(
            {
                "routing": {"review": "auditor"},
                "roles": {"builder": {"model": "sonnet"}, "auditor": {"model": "sonnet"}},
            },
            ["builder"],
            id="the checker is whoever stands behind review",
        ),
    ],
)
def test_the_role_behind_review_warns_about_each_role_on_its_model(data, pairs):
    """A warning, never a refusal: two workers on one model is legitimate."""
    lines = model_warnings(data)
    assert [line.split(" and ", 1)[0] for line in lines] == pairs
    assert all("'sonnet'" in line and "different blind spots" in line for line in lines)


@pytest.mark.parametrize(
    ("data", "pairs"),
    [
        pytest.param(
            {"roles": {"plan-writer": {"model": "opus"}, "plan-reviewer": {"model": "opus"}}},
            ["plan-writer"],
            id="plan writer and plan reviewer on one model",
        ),
        pytest.param(
            {
                "roles": {
                    "plan-writer": {"model": "opus"},
                    "plan-reviewer": {"model": "opus", "shares_reviewed_model": True},
                }
            },
            [],
            id="one model, and it is meant",
        ),
        pytest.param(
            {"roles": {"builder": {"model": "opus"}, "plan-reviewer": {"model": "opus"}}},
            [],
            id="the plan reviewer judges the plan writer alone",
        ),
        pytest.param(
            {"roles": {"plan-writer": {"model": "opus"}, "reviewer": {"model": "opus"}}},
            [],
            id="plan is a stage, so the task reviewer does not judge it",
        ),
    ],
)
def test_the_role_behind_plan_review_warns_about_the_plan_writer(data, pairs):
    lines = model_warnings(data)
    assert [line.split(" and ", 1)[0] for line in lines] == pairs
    assert all("'opus'" in line and "[roles.plan-reviewer]" in line for line in lines)


def test_the_old_opt_out_key_is_unknown_now():
    """Renamed without an alias -- a file carrying it says so instead of going quiet."""
    with pytest.raises(SettingsError, match=r"unknown keys \['shares_builder_model'\]"):
        settings_for("reviewer", {"roles": {"reviewer": {"shares_builder_model": True}}})


# -- models: [models] ---------------------------------------------------


def test_models_block_is_a_known_root_key():
    """Without "models" in ROOT_KEYS every config carrying the block fails."""
    assert settings_for("builder", {"models": {"auto": True}}).profile == "standard"


def test_no_models_section_means_every_default():
    from lean_herdr.settings import ModelsSettings, models_settings

    assert models_settings({}) == ModelsSettings()
    assert models_settings({}).auto is False


def test_a_negative_threshold_is_a_settings_error():
    from lean_herdr.settings import models_settings

    with pytest.raises(SettingsError, match="max_prompt_price"):
        models_settings({"models": {"max_prompt_price": -1.0}})


@pytest.mark.parametrize(
    "block",
    [
        {"auto": "yes"},
        {"max_age_h": "24"},
        {"min_coding_index": -1},
        {"min_context": True},
        {"min_context": 1.5},
        {"requires": "reasoning"},
        {"requires": [1]},
        {"strict": True},
    ],
    ids=[
        "auto-not-bool",
        "max_age_h-not-number",
        "min_coding_index-negative",
        "min_context-bool",
        "min_context-not-whole",
        "requires-not-a-list",
        "requires-not-strings",
        "unknown-key",
    ],
)
def test_a_wrong_models_value_is_loud(block):
    from lean_herdr.settings import models_settings

    with pytest.raises(SettingsError):
        models_settings({"models": block})


def test_the_models_section_must_be_a_table():
    from lean_herdr.settings import models_settings

    with pytest.raises(SettingsError, match="not a table"):
        models_settings({"models": "a/b"})


def test_requires_arrives_as_a_tuple():
    from lean_herdr.settings import models_settings

    values = models_settings({"models": {"requires": ["reasoning", "tools"]}})
    assert values.requires == ("reasoning", "tools")
    assert isinstance(values.requires, tuple)


# -- load_jsonc: opencode's own configuration --------------------------


def test_a_missing_jsonc_file_is_absent_rather_than_broken(tmp_path):
    """Absent and present-but-unusable are two different repairs."""
    result = load_jsonc(tmp_path / "opencode.jsonc")
    assert result.found is False
    assert result.error == ""
    assert result.data == {}


def test_a_comment_inside_a_string_literal_survives_the_strip(tmp_path):
    """The whole reason this is not `json.loads` on a `//`-split line."""
    path = tmp_path / "opencode.jsonc"
    path.write_text(
        "{\n"
        "  // a real comment\n"
        '  "schema": "https://opencode.ai/config.json", // and a trailing one\n'
        '  "agent": {"orchestrator": {"mode": "primary"}}\n'
        "}\n",
        encoding="utf-8",
    )
    result = load_jsonc(path)
    assert result.found is True and result.error == ""
    assert result.data["schema"] == "https://opencode.ai/config.json"
    assert "orchestrator" in result.data["agent"]


def test_broken_json_is_present_and_named_never_raised(tmp_path):
    path = tmp_path / "opencode.jsonc"
    path.write_text('{"agent": {\n', encoding="utf-8")
    result = load_jsonc(path)
    assert result.found is True, "the file IS there -- that is not `absent`"
    assert "not valid JSONC" in result.error
    assert result.data == {}


def test_a_top_level_that_is_not_an_object_is_no_configuration(tmp_path):
    path = tmp_path / "opencode.jsonc"
    path.write_text("[1, 2]\n", encoding="utf-8")
    assert "list" in load_jsonc(path).error


def test_undecodable_bytes_do_not_escape_as_an_exception(tmp_path):
    path = tmp_path / "opencode.jsonc"
    path.write_bytes(b'{"agent": "\xff\xfe"}')
    result = load_jsonc(path)
    assert result.found is True and "unreadable" in result.error


def test_a_directory_where_the_file_belongs_is_not_an_exception_either(tmp_path):
    """The OSError that is not FileNotFoundError -- total means total."""
    (tmp_path / "opencode.jsonc").mkdir()
    assert "unreadable" in load_jsonc(tmp_path / "opencode.jsonc").error


# -- routing: [routing] -------------------------------------------------


def test_routing_is_a_known_root_key():
    assert "routing" in ROOT_KEYS
    assert settings_for("builder", {"routing": {"rename": "refactorer"}}).profile == "standard"


def test_routing_without_a_table_keeps_the_built_in_works():
    """Without `[routing]` the project dispatches exactly as it did by role name."""
    assert role_for_work("implement", {}) == "builder"
    assert role_for_work("review", None) == "reviewer"


def test_routing_overrides_a_built_in_work_and_adds_its_own():
    data = {"routing": {"implement": "coder", "rename": "refactorer"}}
    assert role_for_work("implement", data) == "coder"
    assert role_for_work("rename", data) == "refactorer"
    assert role_for_work("review", data) == "reviewer"


def test_routing_lists_the_built_in_works_under_the_table():
    assert work_roles({"routing": {"rename": "refactorer"}}) == {
        "implement": "builder",
        "review": "reviewer",
        "plan": "plan-writer",
        "plan-review": "plan-reviewer",
        "rename": "refactorer",
    }


@pytest.mark.parametrize("work", ["integrate", "deploy"])
def test_routing_knows_no_role_for_a_work_nobody_named(work):
    """`integrate` gets its built-in role with TP3 -- until then, no guess."""
    with pytest.raises(SettingsError) as caught:
        role_for_work(work, {})
    assert str(caught.value) == f"no role for work {work!r}"


def test_the_plan_stages_have_built_in_roles():
    assert role_for_work("plan", {}) == "plan-writer"
    assert role_for_work("plan-review", {}) == "plan-reviewer"
    assert role_for_work("plan", {"routing": {"plan": "architect"}}) == "architect"


@pytest.mark.parametrize(
    "routing",
    [
        pytest.param({"Rename": "refactorer"}, id="work with a capital"),
        pytest.param({"re_name": "refactorer"}, id="work with an underscore"),
        pytest.param({"1st": "refactorer"}, id="work starting with a digit"),
        pytest.param({"rename": "Refactorer"}, id="role with a capital"),
        pytest.param({"rename": "re factorer"}, id="role with a space"),
        pytest.param({"rename": ""}, id="empty role"),
        pytest.param({"rename": 5}, id="role not a string"),
    ],
)
def test_routing_with_a_malformed_line_fails_every_reader(routing):
    """Checked in `_check_root`: a call by role name meets the broken line too."""
    with pytest.raises(SettingsError, match="routing"):
        settings_for("builder", {"routing": routing})


def test_routing_that_is_no_table_is_a_settings_error():
    with pytest.raises(SettingsError, match="routing: section is not a table"):
        settings_for("builder", {"routing": "builder"})


# -- role files ----------------------------------------------------------


def test_the_opencode_guard_asks_for_the_agent_it_is_given(tmp_path):
    """One guard for every role now, not only the orchestrator."""
    (tmp_path / "opencode.jsonc").write_text('{"agents": {"refactorer": {}}}\n', encoding="utf-8")
    assert missing_agent_config(tmp_path, "opencode", "refactorer") is None
    assert missing_agent_config(tmp_path, "opencode", "orchestrator") == (
        f"opencode.jsonc in {tmp_path} defines no agents.orchestrator"
    )
    assert missing_agent_config(tmp_path, "claude", "orchestrator") is None


def test_a_role_problem_is_named_in_the_order_dispatch_checks(tmp_path):
    """Prompt first, then the artefact of the runtime -- each in its own words."""
    prompt = role_prompt_path(tmp_path, "refactorer")
    claude = claude_settings_path(tmp_path, "refactorer")
    assert prompt == tmp_path / ".lean-ctx" / "lean-herdr" / "roles" / "refactorer.md"
    assert claude == tmp_path / ".lean-ctx" / "lean-herdr" / "claude" / "refactorer.json"
    for kind in KINDS:
        assert role_problem(tmp_path, "refactorer", kind, prompt) == f"no role prompt at {prompt}"

    prompt.parent.mkdir(parents=True)
    prompt.write_text("# Role: refactorer\n", encoding="utf-8")
    assert role_problem(tmp_path, "refactorer", "claude", prompt) == (
        f"no claude settings at {claude}"
    )
    assert role_problem(tmp_path, "refactorer", "opencode", prompt) == (
        f"no opencode.jsonc in {tmp_path}"
    )

    claude.parent.mkdir(parents=True)
    claude.write_text("{}\n", encoding="utf-8")
    (tmp_path / "opencode.jsonc").write_text('{"agents": {"refactorer": {}}}\n', encoding="utf-8")
    for kind in KINDS:
        assert role_problem(tmp_path, "refactorer", kind, prompt) is None


def test_a_v1_opencode_config_is_named_as_such(tmp_path):
    """`agent` at the top level is opencode 1's shape: init --update is the repair (spec opencode-v2, 2)."""
    (tmp_path / "opencode.jsonc").write_text('{"agent": {"orchestrator": {}}}\n', encoding="utf-8")
    assert missing_agent_config(tmp_path, "opencode", "orchestrator") == (
        "opencode.jsonc is still in the v1 format -- run: lean-herdr workspace init --update"
    )


# -- providers: [providers] ------------------------------------------------


def test_providers_block_is_a_known_root_key():
    """Without "providers" in ROOT_KEYS every config carrying the block fails."""
    assert "providers" in ROOT_KEYS
    assert settings_for("builder", {"providers": {"auto": True}}).profile == "standard"


def test_no_providers_section_means_every_default():
    from lean_herdr.settings import ProvidersSettings, providers_settings

    values = providers_settings({})
    assert values == ProvidersSettings()
    assert values.auto is False
    assert values.quantizations == ("fp8", "mxfp8", "fp16", "bf16", "fp32", "unknown")


def test_a_valid_providers_block_arrives_typed():
    """Whole numbers where a float is meant become floats; the list becomes a tuple."""
    from lean_herdr.settings import providers_settings

    values = providers_settings(
        {
            "providers": {
                "auto": True,
                "max_age_min": 5,
                "min_uptime": 95,
                "switch_tolerance": 0,
                "max_price_factor": 1.5,
                "quantizations": ["fp8", "bf16"],
                "mix_sessions": 5,
                "default_prompt_tokens": 0,
            }
        }
    )
    assert values.auto is True
    assert values.max_age_min == 5.0 and isinstance(values.max_age_min, float)
    assert values.min_uptime == 95.0
    assert values.switch_tolerance == 0.0
    assert values.max_price_factor == 1.5
    assert values.quantizations == ("fp8", "bf16")
    assert values.mix_sessions == 5 and values.default_prompt_tokens == 0


@pytest.mark.parametrize(
    "block",
    [
        {"auto": "yes"},
        {"max_age_min": 0},
        {"max_age_min": True},
        {"min_uptime": 101},
        {"min_uptime": -1},
        {"min_throughput_p50": -0.5},
        {"max_latency_p50_s": "3"},
        {"quantizations": "fp8"},
        {"quantizations": []},
        {"quantizations": ["fp7"]},
        {"quantizations": [8]},
        {"switch_tolerance": 1},
        {"switch_tolerance": -0.1},
        {"mix_sessions": 0},
        {"mix_sessions": 1.5},
        {"mix_sessions": True},
        {"mix_input": 1.5},
        {"mix_output": -0.1},
        {"llm_mix_input": 0},
        {"llm_mix_output": 2},
        {"default_prompt_tokens": -1},
        {"default_prompt_tokens": 1.5},
        {"max_price_factor": 0.5},
        {"history_days": 0},
        {"min_samples": 0},
        {"cost_factor_cap": 0.5},
        {"drift_warn": 0},
        {"drift_warn": 1},
        {"fallback_warn": 1.5},
        {"speed_weight": 1.0},
        {"speed_weight": {"builder": True}},
        {"speed_weight": {"builder": -0.5}},
        {"speed_weight": {"builder": "1"}},
        {"speed_weight": {"builder": float("inf")}},
        {"speed_weight": {"Builder": 1.0}},
        {"strict": True},
    ],
    ids=[
        "auto-not-bool",
        "max_age_min-zero",
        "max_age_min-bool",
        "min_uptime-over-100",
        "min_uptime-negative",
        "min_throughput_p50-negative",
        "max_latency_p50_s-string",
        "quantizations-not-a-list",
        "quantizations-empty",
        "quantizations-unknown-value",
        "quantizations-not-strings",
        "switch_tolerance-one",
        "switch_tolerance-negative",
        "mix_sessions-zero",
        "mix_sessions-not-whole",
        "mix_sessions-bool",
        "mix_input-over-one",
        "mix_output-negative",
        "llm_mix_input-zero",
        "llm_mix_output-over-one",
        "default_prompt_tokens-negative",
        "default_prompt_tokens-not-whole",
        "max_price_factor-between-zero-and-one",
        "history_days-zero",
        "min_samples-zero",
        "cost_factor_cap-under-one",
        "drift_warn-zero",
        "drift_warn-one",
        "fallback_warn-over-one",
        "speed_weight-not-a-table",
        "speed_weight-bool",
        "speed_weight-negative",
        "speed_weight-string",
        "speed_weight-infinite",
        "speed_weight-no-role-name",
        "unknown-key",
    ],
)
def test_a_wrong_providers_value_is_loud(block):
    from lean_herdr.settings import providers_settings

    with pytest.raises(SettingsError, match="providers"):
        providers_settings({"providers": block})


def test_speed_weight_defaults_to_the_built_in_table():
    """No key and an empty block give the same table as `ProvidersSettings()` (spec B 2)."""
    from lean_herdr.settings import SPEED_WEIGHTS, ProvidersSettings, providers_settings

    assert dict(SPEED_WEIGHTS) == {"orchestrator": 1.0, "default": 0.5, "llm": 0.0}
    assert ProvidersSettings().speed_weight == SPEED_WEIGHTS
    assert providers_settings({"providers": {}}).speed_weight == SPEED_WEIGHTS


def test_a_speed_weight_entry_replaces_one_value_and_keeps_the_rest():
    """The operator's table is laid over the built-in one key by key, sorted by key."""
    from lean_herdr.settings import providers_settings

    values = providers_settings({"providers": {"speed_weight": {"reviewer": 1, "default": 0}}})
    assert values.speed_weight == (
        ("default", 0.0),
        ("llm", 0.0),
        ("orchestrator", 1.0),
        ("reviewer", 1.0),
    )
    assert all(isinstance(weight, float) for _key, weight in values.speed_weight)


def test_the_prompt_shares_must_not_all_be_zero():
    """A default request without a prompt token has no price at all (spec 6.1)."""
    from lean_herdr.settings import providers_settings

    with pytest.raises(SettingsError, match="mix_input"):
        providers_settings(
            {"providers": {"mix_input": 0.0, "mix_cache_read": 0.0, "mix_cache_write": 0.0}}
        )


def test_the_providers_section_must_be_a_table():
    from lean_herdr.settings import providers_settings

    with pytest.raises(SettingsError, match="not a table"):
        providers_settings({"providers": "on"})


def test_the_template_documents_every_providers_key_at_its_default():
    """Uncommented, the template's `[providers]` block is exactly the built-in defaults."""
    import tomllib

    from lean_herdr.settings import PROVIDERS_ALLOWED, ProvidersSettings, providers_settings

    template = Path(__file__).resolve().parents[1] / "lean_herdr" / "templates" / "config.toml"
    lines = template.read_text(encoding="utf-8").splitlines()
    block = []
    for line in lines[lines.index("# [providers]") :]:
        if not line.startswith("# "):
            break
        block.append(line[2:])
    data = tomllib.loads("\n".join(block))
    assert set(data["providers"]) == set(PROVIDERS_ALLOWED)
    assert providers_settings(data) == ProvidersSettings()


def test_the_template_suggests_one_model_per_role():
    """Commented out: without a config every role keeps the server's default (spec B 10, opencode-v2 V8)."""
    template = Path(__file__).resolve().parents[1] / "lean_herdr" / "templates" / "config.toml"
    blocks = template.read_text(encoding="utf-8").split("\n\n")

    def suggested(line: str) -> list[str]:
        return sorted(block.splitlines()[0] for block in blocks if line in block)

    assert suggested('# model = "openrouter/xiaomi/mimo-v2.6-flash"') == ["# [roles.orchestrator]"]
    assert suggested('# model = "openrouter/xiaomi/mimo-v2.6-pro"') == ["# [roles.plan-reviewer]"]
    reviewer = next(block for block in blocks if block.startswith("# [roles.reviewer]"))
    assert '# kind  = "claude"' in reviewer and '# model = "opus"' in reviewer


def test_await_defaults_without_the_table():
    assert await_settings({}) == AwaitSettings(note_max_age_min=12, max_wait_min=55)


def test_await_reads_its_keys():
    data = {"await": {"note_max_age_min": 5, "max_wait_min": 30}}
    assert await_settings(data) == AwaitSettings(note_max_age_min=5, max_wait_min=30)


@pytest.mark.parametrize("minutes", [1, 55])
def test_max_wait_min_takes_both_ends_of_its_range(minutes):
    assert await_settings({"await": {"max_wait_min": minutes}}).max_wait_min == minutes


def test_the_template_shows_the_await_defaults():
    text = (TEMPLATES / "config.toml").read_text(encoding="utf-8")
    block = text.split("# [await]\n", 1)[1].split("\n\n", 1)[0]
    shown = tomllib.loads("[await]\n" + "\n".join(x.removeprefix("# ") for x in block.splitlines()))
    assert await_settings(shown) == AwaitSettings()
    assert set(shown["await"]) == AWAIT_ALLOWED


def test_await_rejects_max_cycles():
    with pytest.raises(SettingsError, match="unknown keys"):
        await_settings({"await": {"max_cycles": 3}})


def test_await_is_a_known_root_key():
    assert "await" in ROOT_KEYS


@pytest.mark.parametrize(
    ("block", "error"),
    [
        ({"note_max_age_min": 0}, "await.note_max_age_min: 0 is not a whole number >= 1"),
        ({"note_max_age_min": True}, "await.note_max_age_min: True is not a whole number >= 1"),
        ({"note_max_age_min": 2.5}, "await.note_max_age_min: 2.5 is not a whole number >= 1"),
        (
            {"cycles": 3},
            "await: unknown keys ['cycles']; allowed: ['max_wait_min', 'note_max_age_min']",
        ),
        ({"max_wait_min": 0}, "await.max_wait_min: 0 is not a whole number >= 1"),
        ({"max_wait_min": 56}, "await.max_wait_min: 56 is above 55"),
        ({"max_wait_min": "55"}, "await.max_wait_min: '55' is not a whole number >= 1"),
        ({"max_wait_min": 5.5}, "await.max_wait_min: 5.5 is not a whole number >= 1"),
    ],
)
def test_a_wrong_await_table_is_a_settings_error(block, error):
    with pytest.raises(SettingsError) as exc:
        await_settings({"await": block})
    assert str(exc.value) == error


def test_an_await_value_that_is_no_table_is_a_settings_error():
    with pytest.raises(SettingsError, match="await: section is not a table, but int"):
        await_settings({"await": 3})
