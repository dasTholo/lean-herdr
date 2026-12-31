"""`.lean-ctx/lean-herdr/config.toml` -> RoleSettings. CLI > vault > file > default.

`tomllib` is stdlib since 3.11 -- no new runtime dependency.

Deliberately separate from config.py, which reads the HERDR_* environment
for the plugin handlers: different purpose, different lifetime. Without the
file the project behaves exactly as it does without this module; a file that
IS there but is wrong is an error and never stays silent.

`load_jsonc` at the bottom reads a SECOND configuration file in a second
format -- `opencode.jsonc`, which belongs to opencode and not to us. It sits
here because this is the module that owns reading configuration, and because
two copies of one comment stripper would drift (M3).
"""

from __future__ import annotations

import json
import os
import re
import tomllib
from collections.abc import Callable
from dataclasses import dataclass, field, fields, replace
from pathlib import Path
from typing import Any

#: RELATIVE to the repo root, not to $PWD. The caller joins it onto
#: canonical_root() -- otherwise the config silently fails to load as soon
#: as `lean-herdr dispatch` runs from a subdirectory, and the promise "a
#: wrong file never stays silent" would be broken.
#:
#: `.lean-ctx/<tool>/` is the convention of this tool family -- lean-md is
#: already there. Not `.config/`: that directory belongs to whoever else
#: writes into it, and `init` has to be able to write ours without
#: touching theirs.
SETTINGS_PATH = Path(".lean-ctx") / "lean-herdr" / "config.toml"

#: RELATIVE to the repo root, exactly like SETTINGS_PATH, and joined onto
#: canonical_root() by whoever reads it. Written by `lean-herdr models
#: apply` and by the daily check in `workspace up` -- never by hand.
#:
#: It sits BESIDE config.toml because that is where an operator looks for
#: configuration. That choice has a price the alternative would not have:
#: the file is machine-local and must never be shared, so a .gitignore
#: rule has to name it. A blanket `.lean-ctx/` would untrack the four
#: files in there that are tracked on purpose, so the rule has to hit this
#: one name (task 9).
OVERLAY_PATH = Path(".lean-ctx") / "lean-herdr" / "models.auto.toml"

#: RELATIVE to the repo root, like SETTINGS_PATH. `dispatch` joins them onto
#: canonical_root() before it checks a file or hands one to a pane: a relative
#: path would resolve in the pane's cwd -- the worktree, which need not carry it.
ROLE_PROMPTS = Path(".lean-ctx") / "lean-herdr" / "roles"
CLAUDE_SETTINGS = Path(".lean-ctx") / "lean-herdr" / "claude"

#: Per-role default -- measured fixed cost per step:
#: minimal 2,711 / standard 4,920 / power 11,559 tokens.
PROFILE_BY_ROLE = {"orchestrator": "minimal"}
DEFAULT_PROFILE = "standard"

#: The orchestrator's built-in runtime, so the keystroke route
#: (handlers.handle_bootstrap) keeps behaving exactly as it does today
#: without reading a thing. Workers have NO built-in kind: they say it,
#: by flag or by config, or `dispatch` refuses -- a worker started on the
#: wrong runtime resolves a role prompt that is not written for it.
KIND_BY_ROLE = {"orchestrator": "opencode"}

#: `herdr pane split --direction` knows exactly these two.
DIRECTIONS = ("right", "down")


class SettingsError(RuntimeError):
    """The config is present but unusable.

    Whoever writes `direction = "links"` and silently gets `right` will hunt
    the bug in the wrong place. A MISSING file is fine -- that is the normal
    case.
    """


class OverlayError(SettingsError):
    """`models.auto.toml` is unusable -- the file a machine wrote, not the operator.

    A SettingsError, so every loud path that catches one reports this one too.
    Its own class for the one reader that must tell the two apart:
    `llm.file_settings()` drops a broken overlay and keeps config.toml, instead
    of losing both.
    """


@dataclass(frozen=True)
class RoleSettings:
    direction: str = "right"
    ratio: float | None = None
    focus: bool = False
    name_template: str = "{role}-{branch}"
    profile: str = DEFAULT_PROFILE
    ready_timeout_s: float = 45.0
    #: "" is "not set", the same spelling LlmSettings uses, so a caller
    #: can fall through with a plain `or`. `None` would need a second
    #: spelling for one state and a second check at every level.
    model: str = ""
    kind: str = ""
    #: How hard the runtime thinks. Which values it takes is `dispatch.effort_problem`'s to say.
    effort: str = ""
    #: Only the role behind `review` has a reader for this one, and that is the
    #: same price `direction` already pays under [roles.orchestrator]: ALLOWED is
    #: built from these fields, so every key is legal under every role. Setting it
    #: elsewhere changes nothing -- it does not quietly change something else
    #: either. It was `shares_builder_model` and has no alias: the old name is an
    #: unknown key now, and says so.
    shares_reviewed_model: bool = False


_TYPES: dict[str, Any] = {
    "direction": str,
    "ratio": (float, int, type(None)),
    "focus": bool,
    "name_template": str,
    "profile": str,
    "ready_timeout_s": (float, int),
    "model": str,
    "kind": str,
    "effort": str,
    "shares_reviewed_model": bool,
}

#: Keys where a bool would slip through `_TYPES`: `isinstance(True, int)` is
#: True. `ready_timeout_s = true` would pass `float(True) == 1.0 > 0` too and
#: become a live one-second timeout -- a wrong value silently turned into a
#: working one. `ratio = true` its 0..1 bounds would catch, but the message
#: would blame the range instead of the type.
_NO_BOOL = ("ratio", "ready_timeout_s")

ALLOWED = frozenset(f.name for f in fields(RoleSettings))

#: The only eight keys the top level of the file may carry.
ROOT_KEYS = ("default", "roles", "llm", "workspace", "models", "routing", "providers", "await")

#: The two runtimes a role prompt is written for. `dispatch --kind` and
#: `[roles.<role>].kind` read the SAME tuple -- two lists would let a
#: value pass one gate and fail the other (M3).
KINDS = ("claude", "opencode")

#: The works lean-herdr builds in. `[routing]` lays itself over them, so a project
#: without the table dispatches exactly as it did by role name.
ROUTING_BUILTIN = {
    "implement": "builder",
    "review": "reviewer",
    "plan": "plan-writer",
    "plan-review": "plan-reviewer",
}

#: Works that are stages of a run, not work a plan hands out. `plan` and
#: `plan-review` have their built-in roles since TP2; `integrate` gets one with
#: TP3, and until then a call without a `[routing]` line for it is a
#: SettingsError. `model_warnings` pairs the role behind `review` with the role
#: behind every work that is NOT one of these, and the role behind `plan-review`
#: with the role behind `plan`.
STAGES = ("plan", "plan-review", "review", "integrate")

#: A work name, and a role name. The role becomes part of the herdr agent
#: name, so it is held to what that name may carry; its length is TP3's.
WORK_RE = re.compile(r"[a-z][a-z0-9-]*")
ROLE_RE = re.compile(r"[a-z][a-z0-9_-]*")

#: The herdr agent name of the orchestrator, and the sender the workers
#: trust. Deliberately NOT a config key: three places must agree on it --
#: this constant, the line `ORCHESTRATOR = orch` in both role prompts, and
#: test_roles.py::test_the_role_prompts_trust_the_name_dispatch_actually_stamps.
#: A key would break that triad without anyone asking for it.
#:
#: It lives HERE, in the leaf module, and not in handlers.py where it
#: started: `handlers` now imports `workspace`, `workspace` imports
#: `dispatch`, and `dispatch` reaches `ordercmd` -- which read this name at
#: IMPORT time. Left in handlers.py that chain closes into a cycle that
#: crashes on the first import, not in a test.
ORCHESTRATOR_AGENT = "orch"


def read_settings(path: str | Path | None = None) -> dict[str, Any]:
    """The file as a raw dict. Missing: {}. Broken: SettingsError."""
    p = Path(path) if path is not None else SETTINGS_PATH
    try:
        raw = p.read_bytes()
    except FileNotFoundError:
        return {}
    except OSError as exc:
        raise SettingsError(f"settings unreadable at {p}: {exc}") from exc
    try:
        return tomllib.loads(raw.decode("utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise SettingsError(f"settings malformed at {p}: {exc}") from exc


def _check_types(block: dict[str, Any], role: str) -> None:
    unknown = sorted(set(block) - ALLOWED)
    if unknown:
        raise SettingsError(f"{role}: unknown keys {unknown}; allowed: {sorted(ALLOWED)}")
    for key, value in block.items():
        sneaky_bool = key in _NO_BOOL and isinstance(value, bool)
        if sneaky_bool or not isinstance(value, _TYPES[key]):
            raise SettingsError(f"{role}.{key}: {value!r} is {type(value).__name__}")


def _validate(values: RoleSettings, role: str) -> None:
    if values.direction not in DIRECTIONS:
        raise SettingsError(f"{role}: direction={values.direction!r}, allowed: {list(DIRECTIONS)}")
    if values.kind and values.kind not in KINDS:
        raise SettingsError(f"{role}: kind={values.kind!r}, allowed: {list(KINDS)}")
    if values.ratio is not None and not 0.0 < float(values.ratio) < 1.0:
        raise SettingsError(f"{role}: ratio={values.ratio!r} is not between 0 and 1")
    if float(values.ready_timeout_s) <= 0:
        raise SettingsError(f"{role}: ready_timeout_s={values.ready_timeout_s!r} <= 0")
    # The reuse key is (branch, role). Drop either placeholder and a reviewer
    # dispatch hits the running builder of that branch -- or two branches
    # end up sharing one worker.
    if "{role}" not in values.name_template or "{branch}" not in values.name_template:
        raise SettingsError(
            f"{role}: name_template={values.name_template!r} must contain {{role}} AND {{branch}}"
        )
    try:
        values.name_template.format(role="r", branch="b")
    except (KeyError, IndexError, ValueError) as exc:
        raise SettingsError(
            f"{role}: name_template={values.name_template!r} is not formattable: {exc}"
        ) from exc


def _overlay(base: RoleSettings, block: Any, role: str) -> RoleSettings:
    if not isinstance(block, dict):
        raise SettingsError(f"{role}: section is not a table, but {type(block).__name__}")
    _check_types(block, role)
    merged = replace(base, **block)
    _validate(merged, role)
    return merged


def _check_routing(routing: Any) -> None:
    """`[routing]`: work name -> role name, each spelled the way its pattern allows.

    Called from `_check_root`, so EVERY reader of the file meets a broken line --
    a call by role name as much as `--work`.
    """
    if not isinstance(routing, dict):
        raise SettingsError(f"routing: section is not a table, but {type(routing).__name__}")
    for work, role in routing.items():
        if not WORK_RE.fullmatch(work):
            raise SettingsError(f"routing: work {work!r} does not match {WORK_RE.pattern}")
        if not isinstance(role, str) or not ROLE_RE.fullmatch(role):
            raise SettingsError(f"routing.{work}: {role!r} is no role name ({ROLE_RE.pattern})")


def _check_root(table: Any) -> dict[str, Any]:
    """Top level: everything in `ROOT_KEYS`, `roles` a table, `routing` checked line by line.

    Reading just the known sections would let `[defaults]`, `[role.x]` or
    a key without any section header evaporate in silence -- the operator gets
    plain defaults and never learns that the file did nothing. The type check
    keeps a wrong `roles` an error the caller can catch, not an AttributeError.
    """
    if not isinstance(table, dict):
        raise SettingsError(f"settings: root is not a table, but {type(table).__name__}")
    if "land" in table:
        raise SettingsError("settings: [land] belongs into the vault's config.toml, not here")
    unknown = sorted(set(table) - set(ROOT_KEYS))
    if unknown:
        raise SettingsError(
            f"settings: unknown top-level keys {unknown}; allowed: {sorted(ROOT_KEYS)}"
        )
    roles = table.get("roles")
    if roles is not None and not isinstance(roles, dict):
        raise SettingsError(f"settings: roles is not a table, but {type(roles).__name__}")
    routing = table.get("routing")
    if routing is not None:
        _check_routing(routing)
    return table


def settings_for(role: str, data: dict[str, Any] | None = None) -> RoleSettings:
    """Default -> `[default]` -> `[roles.<role>]`. Each layer may override.

    `[default]` in the file beats the built-in per-role default too: to
    change only the builder, write it under `[roles.builder]`.
    """
    table = _check_root({} if data is None else data)
    values = RoleSettings(
        profile=PROFILE_BY_ROLE.get(role, DEFAULT_PROFILE),
        kind=KIND_BY_ROLE.get(role, ""),
    )
    for block in (table.get("default"), (table.get("roles") or {}).get(role)):
        if block is not None:
            values = _overlay(values, block, role)
    return values


def work_roles(data: dict[str, Any] | None = None) -> dict[str, str]:
    """Every work that has a role: the built-in ones, `[routing]` laid over them."""
    table = _check_root({} if data is None else data)
    return {**ROUTING_BUILTIN, **(table.get("routing") or {})}


def role_for_work(work: str, data: dict[str, Any] | None = None) -> str:
    """`[routing]` > built-in > SettingsError -- one resolution for dispatch and check."""
    role = work_roles(data).get(work)
    if role is None:
        raise SettingsError(f"no role for work {work!r}")
    return role


def _shared_model(checker: str, checked: list[str], data: dict[str, Any] | None) -> list[str]:
    """One line per role in `checked` that runs on the checker's own, non-empty model."""
    judge = settings_for(checker, data)
    if not judge.model or judge.shares_reviewed_model:
        return []
    return [
        (
            f"{role} and {checker} both run on {judge.model!r} -- the {checker} "
            "earns its keep by having different blind spots. Set "
            f"[roles.{checker}].shares_reviewed_model = true if this is meant."
        )
        for role in sorted(set(checked))
        if role != checker and settings_for(role, data).model == judge.model
    ]


def model_warnings(data: dict[str, Any] | None = None) -> list[str]:
    """What a config earns without being wrong. A list, empty is normal.

    The review's value is that it runs on a DIFFERENT model -- different blind
    spots. So the role behind `review` is compared with the role behind every
    work that is not a stage: `implement` and every work of the project's own.
    One line per role on the same, non-empty model; none where both works name
    one role, none when the reviewing role sets `shares_reviewed_model`. A
    warning, never a refusal: two workers on one model is a legitimate thing to
    want, it just must not happen by accident.

    Raises whatever `settings_for()` raises. Both callers read the file once and
    validated already; a second, quieter error path here would be a second rule
    for one thing (M3).

    The role behind `plan-review` is compared with the role behind `plan` the same way.
    """
    routes = work_roles(data)
    reviewed = [role for work, role in routes.items() if work not in STAGES]
    return _shared_model(routes["review"], reviewed, data) + _shared_model(
        routes["plan-review"], [routes["plan"]], data
    )


#: OpenRouter's reasoning levels. A typo would otherwise reach the
#: endpoint verbatim, come back as an HTTP error, and be swallowed into
#: a fallback commit message -- a wrong value that looks exactly like a
#: missing key.
EFFORTS = ("minimal", "low", "medium", "high")

#: Who answers for both jobs of `[llm]`: the program `claude`, or OpenRouter over HTTP.
CLAUDE, OPENROUTER = "claude", "openrouter"
LLM_PROVIDERS = (CLAUDE, OPENROUTER)


@dataclass(frozen=True)
class LlmSettings:
    """`[llm]` -- the commit generator and the pre-review judge.

    Deliberately NOT part of RoleSettings. Those describe how a pane is
    split and what a worker is called, and dispatch.py reads every one
    of them. These are read by llm.py -- and by a process worktrunk
    starts in repositories this project does not own. `provider` also
    decides whether anything else may ask OpenRouter for these two jobs.

    The empty string means "not set", so the resolution chain in llm.py
    stays a plain first-non-empty. `None` would need a second spelling
    for the same state and a second check at every level.
    """

    model: str = ""
    prereview_model: str = ""
    effort: str = ""
    prereview_effort: str = ""
    provider: str = CLAUDE


LLM_ALLOWED = frozenset(f.name for f in fields(LlmSettings))


def llm_settings(data: dict[str, Any] | None = None) -> LlmSettings:
    """`[llm]` out of the settings file. No section: every default.

    Same strictness as settings_for(): an unknown key, a wrong type or
    a provider or an effort level nobody knows is a SettingsError, never a
    silent fallback. Whoever writes `effort = "mininal"` must not go
    hunting for the bug in the model.

    Note who catches it, because the two consumers differ on purpose:
    `llm.file_settings()` swallows this and asks no provider at all -- it
    serves `lean-herdr llm generate`, where a raise would abort the
    commit worktrunk is in the middle of. `dispatch.main()` calls this
    function directly and lets it through as `config_error:` -- there
    the orchestrator reads the complaint. Without that second call site
    a typo in `[llm]` would be silent everywhere.
    """
    table = _check_root({} if data is None else data)
    block = table.get("llm")
    if block is None:
        return LlmSettings()
    if not isinstance(block, dict):
        raise SettingsError(f"llm: section is not a table, but {type(block).__name__}")
    unknown = sorted(set(block) - LLM_ALLOWED)
    if unknown:
        raise SettingsError(f"llm: unknown keys {unknown}; allowed: {sorted(LLM_ALLOWED)}")
    for key, value in block.items():
        if not isinstance(value, str):
            raise SettingsError(f"llm.{key}: {value!r} is {type(value).__name__}, not str")
    values = LlmSettings(**block)
    if values.provider not in LLM_PROVIDERS:
        raise SettingsError(f"llm.provider={values.provider!r}, allowed: {list(LLM_PROVIDERS)}")
    for key in ("effort", "prereview_effort"):
        level = getattr(values, key)
        if level and level not in EFFORTS:
            raise SettingsError(f"llm.{key}={level!r}, allowed: {list(EFFORTS)}")
    return values


def llm_settings_layered(root: str | Path, data: dict[str, Any] | None = None) -> LlmSettings:
    """`models.auto.toml` UNDER `config.toml`. One function, both consumers.

    The overlay is what the daily check wrote; `[llm]` in config.toml is
    what the operator wrote, and the operator wins. That order is the
    whole reason the overlay is a second FILE and not surgery on the
    first: an explicit `model` in config.toml survives every check, and
    no automatic run has to parse and preserve a human's line.

    The overlay gives `model` and NOTHING else. The daily check writes that
    one key, and the THE TWO CHAINS block in llm.py knows the overlay as a
    level for `model` only. Any other `[llm]` field comes out of config.toml
    or stays "" -- whatever else a hand put into the overlay has no effect.

    A broken OVERLAY raises OverlayError, a SettingsError: every loud caller
    reports it as before, and `llm.file_settings()` alone can tell it apart and
    keep config.toml. config.toml is read first, so a file that is broken in
    both places names the operator's own file.

    An empty string in the foreground still means "not set" -- the same
    rule `llm._first()` follows -- so `model = ""` in config.toml lets the
    overlay through instead of blanking it.

    With `provider = "claude"` the overlay does not count and is not even read:
    it names a model out of OpenRouter's catalogue.

    `data` is config.toml ALREADY READ. `dispatch.main()` hands it in
    because it read the file for its RoleSettings anyway, and
    `test_main_reads_config_toml_exactly_once_per_call` counts that read.

    BOTH consumers must call this -- `llm.file_settings()` and
    `dispatch.main()`. If only one read the overlay, the commit generator
    and the pre-review judge would run on different models the moment one
    exists: exactly the drift the THE TWO CHAINS block exists to prevent.
    """
    base = Path(root)
    above = llm_settings(read_settings(base / SETTINGS_PATH) if data is None else data)
    if above.provider == CLAUDE:
        return above
    try:
        below = llm_settings(read_settings(base / OVERLAY_PATH))
    except SettingsError as exc:
        raise OverlayError(
            f"{OVERLAY_PATH}: {exc} -- `lean-herdr models apply` rewrites it"
        ) from exc
    # The overlay went through `llm_settings()` WHOLE above: an unknown
    # key, a wrong type or an invalid value is already a SettingsError.
    # Only now is `model` lifted out of it. A valid foreign field is
    # ignored, not refused -- refusing it would fail `dispatch` over a
    # file that says nothing wrong, only nothing that counts.
    return replace(above, model=above.model or below.model)


@dataclass(frozen=True)
class ModelsSettings:
    """`[models]` -- what the daily catalogue check is allowed to do.

    `auto = false` is the default and it is the whole safety: without
    that one box ticked, nothing is fetched and nothing is written, and
    `workspace up` does exactly what it does today. `models check` and
    `models apply` are express commands and run regardless.

    Every threshold defaults to "no threshold". `max_prompt_price = 0.0`
    therefore means NO LIMIT, not "free models only" -- the reading that
    would be a nasty surprise, and the one an operator has to be told
    about in the template comment.

    `requires` goes to the endpoint's `supported_parameters` filter and
    deliberately does NOT carry `tools`: `[llm].model` serves two pure
    completion jobs without a single tool, and demanding tool support
    would rule out cheap candidates for no gain. `reasoning` is in there
    because `complete()` always sends a reasoning block and the endpoint
    refuses to have it switched off.
    """

    auto: bool = False
    max_age_h: float = 24.0
    min_coding_index: float = 0.0
    min_intelligence_index: float = 0.0
    max_prompt_price: float = 0.0
    min_context: int = 0
    requires: tuple[str, ...] = ("reasoning",)


MODELS_ALLOWED = frozenset(f.name for f in fields(ModelsSettings))

#: `[models]` numbers where a bool must not slip through: `isinstance(True,
#: int)` is True, so `min_context = true` would become a live threshold of
#: 1. Same defect `_NO_BOOL` catches for the role table, same cure.
_MODELS_NUMBERS = (
    "max_age_h",
    "min_coding_index",
    "min_intelligence_index",
    "max_prompt_price",
    "min_context",
)


def models_settings(data: dict[str, Any] | None = None) -> ModelsSettings:
    """`[models]` out of the settings file. No section: every default.

    Same strictness as everywhere in this module: an unknown key, a wrong
    type or a negative threshold is a SettingsError, never a silent
    fallback. A threshold nobody meant is worse than no threshold -- it
    would quietly pick a different model and cost money for a reason
    nobody can find.
    """
    table = _check_root({} if data is None else data)
    block = table.get("models")
    if block is None:
        return ModelsSettings()
    if not isinstance(block, dict):
        raise SettingsError(f"models: section is not a table, but {type(block).__name__}")
    unknown = sorted(set(block) - MODELS_ALLOWED)
    if unknown:
        raise SettingsError(f"models: unknown keys {unknown}; allowed: {sorted(MODELS_ALLOWED)}")
    values = dict(block)
    if "auto" in values and not isinstance(values["auto"], bool):
        raise SettingsError(
            f"models.auto: {values['auto']!r} is {type(values['auto']).__name__}, not bool"
        )
    for key in _MODELS_NUMBERS:
        if key not in values:
            continue
        number = values[key]
        if isinstance(number, bool) or not isinstance(number, (int, float)):
            raise SettingsError(
                f"models.{key}: {number!r} is {type(number).__name__}, not a number"
            )
        if number < 0:
            raise SettingsError(f"models.{key}={number!r} is negative")
    if "min_context" in values and not isinstance(values["min_context"], int):
        raise SettingsError(f"models.min_context={values['min_context']!r} is not a whole number")
    if "requires" in values:
        wanted = values["requires"]
        if not isinstance(wanted, list) or not all(isinstance(item, str) for item in wanted):
            raise SettingsError(f"models.requires={wanted!r} is not a list of strings")
        # A tuple, because the dataclass is frozen and a list in a frozen
        # dataclass is a mutable field on an immutable object -- the sort
        # of thing that works until somebody appends to it.
        values["requires"] = tuple(wanted)
    return ModelsSettings(**values)


#: OpenRouter's quantization values -- what `[providers].quantizations` may name. The
#: documented list plus `mxfp8`, which endpoints serve live (spec 1.2 D4).
QUANTIZATIONS = ("int4", "int8", "fp4", "fp6", "fp8", "mxfp8", "fp16", "bf16", "fp32", "unknown")


#: `[providers].speed_weight` built in: how much tok/s count against the price, per consumer
#: (spec B 2). A key is a role name, `llm` for every `[llm]` model, or `default`. Sorted by key;
#: the operator's table is laid over it key by key.
SPEED_WEIGHTS: tuple[tuple[str, float], ...] = (
    ("default", 0.5),
    ("llm", 0.0),
    ("orchestrator", 1.0),
)


@dataclass(frozen=True)
class ProvidersSettings:
    """`[providers]` -- which OpenRouter endpoint serves each opencode role and `[llm]` model.

    Needs an OpenRouter key. `auto = false` is the default and the whole safety: without it
    neither a start nor `workspace up` fetches or ranks anything; `lean-herdr providers
    apply` runs either way, and a pane whose target order changed reloads it on its next
    reuse regardless (spec 1.2 D10). Every threshold's 0 means NO threshold. The last five
    keys belong to the observed values (spec 7) and are validated here like the rest.
    """

    auto: bool = False
    max_age_min: float = 10.0
    min_uptime: float = 0.0
    min_throughput_p50: float = 0.0
    max_latency_p50_s: float = 0.0
    quantizations: tuple[str, ...] = ("fp8", "mxfp8", "fp16", "bf16", "fp32", "unknown")
    switch_tolerance: float = 0.25
    speed_weight: tuple[tuple[str, float], ...] = SPEED_WEIGHTS
    mix_sessions: int = 20
    mix_input: float = 0.30
    mix_cache_read: float = 0.69
    mix_cache_write: float = 0.0
    mix_output: float = 0.01
    llm_mix_input: float = 0.97
    llm_mix_output: float = 0.03
    default_prompt_tokens: int = 20000
    max_price_factor: float = 0.0
    history_days: int = 30
    min_samples: int = 20
    cost_factor_cap: float = 2.0
    drift_warn: float = 0.2
    fallback_warn: float = 0.1


PROVIDERS_ALLOWED = frozenset(f.name for f in fields(ProvidersSettings))


def _share(value: float) -> bool:
    return 0.0 <= value <= 1.0


#: `[providers]` numbers that take a fraction: key -> (holds, what it has to be).
_PROVIDER_FLOATS: dict[str, tuple[Callable[[float], bool], str]] = {
    "max_age_min": (lambda x: x > 0, "> 0"),
    "min_uptime": (lambda x: 0 <= x <= 100, "between 0 and 100"),
    "min_throughput_p50": (lambda x: x >= 0, ">= 0"),
    "max_latency_p50_s": (lambda x: x >= 0, ">= 0"),
    "switch_tolerance": (lambda x: 0 <= x < 1, "at least 0 and below 1"),
    "mix_input": (_share, "between 0 and 1"),
    "mix_cache_read": (_share, "between 0 and 1"),
    "mix_cache_write": (_share, "between 0 and 1"),
    "mix_output": (_share, "between 0 and 1"),
    "llm_mix_input": (lambda x: 0 < x <= 1, "above 0 and at most 1"),
    "llm_mix_output": (_share, "between 0 and 1"),
    "max_price_factor": (lambda x: x == 0 or x >= 1, "0 (off) or >= 1"),
    "cost_factor_cap": (lambda x: x >= 1, ">= 1"),
    "drift_warn": (lambda x: 0 < x < 1, "above 0 and below 1"),
    "fallback_warn": (_share, "between 0 and 1"),
}

#: `[providers]` whole numbers: key -> (holds, what it has to be).
_PROVIDER_INTS: dict[str, tuple[Callable[[int], bool], str]] = {
    "mix_sessions": (lambda n: n >= 1, ">= 1"),
    "default_prompt_tokens": (lambda n: n >= 0, ">= 0"),
    "history_days": (lambda n: n >= 1, ">= 1"),
    "min_samples": (lambda n: n >= 1, ">= 1"),
}


def _speed_weights(table: Any) -> tuple[tuple[str, float], ...]:
    """`[providers].speed_weight` laid over `SPEED_WEIGHTS`, sorted by key (spec B 2)."""
    if not isinstance(table, dict):
        raise SettingsError(f"providers.speed_weight={table!r} is not a table")
    merged = dict(SPEED_WEIGHTS)
    for key, number in table.items():
        # `default` and `llm` are spelled like a role, so the one pattern covers all three.
        if not ROLE_RE.fullmatch(key):
            raise SettingsError(
                f"providers.speed_weight: {key!r} is not `default`, `llm` or a role name"
            )
        # `inf` and `nan` fail `< inf`; a bool never passes for a number.
        if isinstance(number, bool) or not isinstance(number, (int, float)):
            raise SettingsError(f"providers.speed_weight.{key}={number!r} is not a number")
        if not 0 <= number < float("inf"):
            raise SettingsError(f"providers.speed_weight.{key}={number!r} is not >= 0")
        merged[key] = float(number)
    return tuple(sorted(merged.items()))


def providers_settings(data: dict[str, Any] | None = None) -> ProvidersSettings:
    """`[providers]` out of the settings file. No section: every default.

    Same strictness as `models_settings()`: an unknown key, a wrong type or a value
    outside its range is a SettingsError. A bool never passes for a number --
    `isinstance(True, int)` is True, and `mix_sessions = true` would become 1.
    """
    table = _check_root({} if data is None else data)
    block = table.get("providers")
    if block is None:
        return ProvidersSettings()
    if not isinstance(block, dict):
        raise SettingsError(f"providers: section is not a table, but {type(block).__name__}")
    unknown = sorted(set(block) - PROVIDERS_ALLOWED)
    if unknown:
        raise SettingsError(
            f"providers: unknown keys {unknown}; allowed: {sorted(PROVIDERS_ALLOWED)}"
        )
    values = dict(block)
    if "auto" in values and not isinstance(values["auto"], bool):
        raise SettingsError(
            f"providers.auto: {values['auto']!r} is {type(values['auto']).__name__}, not bool"
        )
    for key, (holds, bound) in _PROVIDER_FLOATS.items():
        if key not in values:
            continue
        number = values[key]
        if isinstance(number, bool) or not isinstance(number, (int, float)):
            raise SettingsError(
                f"providers.{key}: {number!r} is {type(number).__name__}, not a number"
            )
        if not holds(float(number)):
            raise SettingsError(f"providers.{key}={number!r} is not {bound}")
        values[key] = float(number)
    for key, (holds, bound) in _PROVIDER_INTS.items():
        if key not in values:
            continue
        number = values[key]
        if isinstance(number, bool) or not isinstance(number, int):
            raise SettingsError(f"providers.{key}={number!r} is not a whole number")
        if not holds(number):
            raise SettingsError(f"providers.{key}={number!r} is not {bound}")
    if "quantizations" in values:
        wanted = values["quantizations"]
        if (
            not isinstance(wanted, list)
            or not wanted
            or not all(isinstance(item, str) for item in wanted)
        ):
            raise SettingsError(
                f"providers.quantizations={wanted!r} is not a non-empty list of strings"
            )
        strange = sorted(set(wanted) - set(QUANTIZATIONS))
        if strange:
            raise SettingsError(
                f"providers.quantizations: unknown {strange}; allowed: {list(QUANTIZATIONS)}"
            )
        values["quantizations"] = tuple(wanted)
    if "speed_weight" in values:
        values["speed_weight"] = _speed_weights(values["speed_weight"])
    result = ProvidersSettings(**values)
    if result.mix_input + result.mix_cache_read + result.mix_cache_write <= 0:
        raise SettingsError(
            "providers: mix_input + mix_cache_read + mix_cache_write must be above 0"
        )
    return result


@dataclass(frozen=True)
class WorkspaceSettings:
    """`[workspace]` -- what `lean-herdr workspace up` needs to start.

    One key, and that is the whole table now: `kind` and `model` moved to
    `[roles.orchestrator]`, where the other two things
    `start_orchestrator` reads already live (`profile`,
    `ready_timeout_s`). Splitting one pane's settings across two tables
    was the accident; the label is a caption for the workspace, not for
    the agent, and stays.

    What is NOT here: `direction`, `ratio` and `focus`. The orchestrator
    pane takes `pane_split`'s own defaults. That is what the keystroke
    does today and the one path both callers share; naming it here keeps
    it a decision rather than an oversight, in a module whose whole
    purpose is that a wrong file never stays silent.
    """

    label: str = "{repo}"


WORKSPACE_ALLOWED = frozenset(f.name for f in fields(WorkspaceSettings))

#: Keys that USED to live under `[workspace]`. The generic complaint --
#: "unknown keys ['model']; allowed: ['label']" -- is true and useless:
#: it sends the reader hunting for a typo instead of to the new home.
#: This is the sort of message this module writes anyway; whoever writes
#: `direction = "links"` and silently gets `right` will hunt the bug in
#: the wrong place.
MOVED_TO_ORCHESTRATOR = ("model", "kind")


def workspace_settings(data: dict[str, Any] | None = None) -> WorkspaceSettings:
    """`[workspace]` out of the settings file. No section: every default.

    Same strictness as settings_for(): an unknown key, a wrong type, or a
    label carrying a placeholder nothing fills is a SettingsError --
    never a silent fallback.
    """
    table = _check_root({} if data is None else data)
    block = table.get("workspace")
    if block is None:
        return WorkspaceSettings()
    if not isinstance(block, dict):
        raise SettingsError(f"workspace: section is not a table, but {type(block).__name__}")
    moved = [key for key in MOVED_TO_ORCHESTRATOR if key in block]
    if moved:
        raise SettingsError(
            "; ".join(f"workspace.{key} has moved to [roles.orchestrator].{key}" for key in moved)
        )
    unknown = sorted(set(block) - WORKSPACE_ALLOWED)
    if unknown:
        raise SettingsError(
            f"workspace: unknown keys {unknown}; allowed: {sorted(WORKSPACE_ALLOWED)}"
        )
    for key, value in block.items():
        if not isinstance(value, str):
            raise SettingsError(f"workspace.{key}: {value!r} is {type(value).__name__}, not str")
    values = WorkspaceSettings(**block)
    # `{repo}` is OPTIONAL here, unlike name_template's {role}/{branch}:
    # the label is a caption, not a reuse key, so a literal `label =
    # "work"` is valid. An UNKNOWN placeholder is not -- it would surface
    # as a KeyError deep inside `up`, far from the line that caused it.
    try:
        values.label.format(repo="r")
    except (KeyError, IndexError, ValueError) as exc:
        raise SettingsError(f"workspace.label={values.label!r} is not formattable: {exc}") from exc
    return values


@dataclass(frozen=True)
class AwaitSettings:
    """`[await]` -- when `dispatch --await` without `--timeout-ms` stops waiting.

    `note_max_age_min`: minutes without a new event in the order, a progress note included.
    Above the 10 minutes a worker may take between two notes, so a late one does not escalate.
    `max_wait_min`: minutes one call waits at most, however fresh the notes are.
    """

    note_max_age_min: int = 12
    max_wait_min: int = 55


AWAIT_ALLOWED = frozenset(f.name for f in fields(AwaitSettings))

#: `ctx_shell` ends a background command after 60 minutes, and a pre-review may still run
#: once the wait is over.
MAX_WAIT_LIMIT_MIN = 55


def await_settings(data: dict[str, Any] | None = None) -> AwaitSettings:
    """`[await]` out of the settings file. No section: every default.

    Same strictness as workspace_settings(): an unknown key, a value that is no whole
    number of at least 1 -- a bool included -- or a `max_wait_min` above
    MAX_WAIT_LIMIT_MIN is a SettingsError.
    """
    table = _check_root({} if data is None else data)
    block = table.get("await")
    if block is None:
        return AwaitSettings()
    if not isinstance(block, dict):
        raise SettingsError(f"await: section is not a table, but {type(block).__name__}")
    unknown = sorted(set(block) - AWAIT_ALLOWED)
    if unknown:
        raise SettingsError(f"await: unknown keys {unknown}; allowed: {sorted(AWAIT_ALLOWED)}")
    for key, value in block.items():
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise SettingsError(f"await.{key}: {value!r} is not a whole number >= 1")
        if key == "max_wait_min" and value > MAX_WAIT_LIMIT_MIN:
            raise SettingsError(f"await.{key}: {value!r} is above {MAX_WAIT_LIMIT_MIN}")
    return AwaitSettings(**block)


# -- roles from the vault ----------------------------------------------

#: Below the user's config directory. Machine-wide on purpose: where the vault lies is
#: true for this machine alone, so no repository can carry it.
MACHINE_SETTINGS = Path("lean-herdr") / "config.toml"

#: What a role may take from the vault. Everything else stays in the repository's file.
VAULT_KEYS = ("kind", "model", "effort", "profile", "shares_reviewed_model")

#: The tables of the vault's file. `board` is checked where the board is read
#: (`board.config`): a broken one must not stop a dispatch.
VAULT_TABLES = ("board", "land", "roles")


def machine_settings_path() -> Path:
    """`$XDG_CONFIG_HOME/lean-herdr/config.toml`, by default under `~/.config`."""
    xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
    return (Path(xdg) if xdg else Path.home() / ".config") / MACHINE_SETTINGS


def vault_dir() -> Path | None:
    """The vault the machine file names. None: no file, or no `vault` in it.

    Only a path that does not exist means "no file". One that is there and cannot be
    read is an error, or the repository's models would run without a word.
    """
    path = machine_settings_path()
    try:
        path.lstat()
    except FileNotFoundError, NotADirectoryError:
        return None
    except OSError as exc:
        raise SettingsError(f"settings unreadable at {path}: {exc}") from exc
    if not path.is_file():
        raise SettingsError(f"{path}: is no readable file")
    data = read_settings(path)
    # `scan` is `safety.scan`'s table: private words, and so in no repository and no vault.
    unknown = sorted(set(data) - {"vault", "scan"})
    if unknown:
        raise SettingsError(f"{path}: unknown keys {unknown}; allowed: ['scan', 'vault']")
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


def vault_tables() -> tuple[Path, dict[str, Any]] | None:
    """The vault's config.toml with its path. None: this machine names no vault.

    A vault that is named but cannot be read is an error, unlike a missing file in the
    repository: whoever names a vault expects its models, and a run on other ones costs
    money without a word.
    """
    vault = vault_dir()
    if vault is None:
        return None
    path = vault / SETTINGS_PATH
    if not path.is_file():
        raise SettingsError(f"no vault settings at {path} (named in {machine_settings_path()})")
    data = read_settings(path)
    unknown = sorted(set(data) - set(VAULT_TABLES))
    if unknown:
        allowed = list(VAULT_TABLES)
        raise SettingsError(f"{path}: unknown top-level keys {unknown}; allowed: {allowed}")
    return path, data


def vault_roles() -> dict[str, dict[str, Any]]:
    """`[roles.<role>]` of the vault's config.toml, checked. No vault: `{}`."""
    tables = vault_tables()
    if tables is None:
        return {}
    path, data = tables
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


# -- opencode.jsonc ----------------------------------------------------


@dataclass(frozen=True)
class JsoncFile:
    """One JSONC file, read TOTAL: `load_jsonc` never raises out of it.

    Three states, kept apart because each one is a different repair and
    the operator has to be told which:

    * `found=False`, `error=""` -- there is no file at that path. The
      answer is `workspace init`.
    * `found=True`, `error` non-empty -- the file is there and unusable:
      undecodable bytes, JSON the comment strip could not save, or a top
      level that is not an object. The answer is an editor, and `data`
      stays `{}` so a caller that ignores `error` reads nothing rather
      than something wrong. Every `error` is phrased to follow the word
      "is", so a caller can name the file and paste this behind it.
    * `found=True`, `error=""` -- `data` is what the file says.

    A bare `dict | None` would collapse the first two onto one answer, and
    a raise would hand every caller an except ladder for a file that is
    simply not there -- which is the normal case in a project `init` never
    touched.
    """

    data: dict[str, Any] = field(default_factory=dict)
    found: bool = False
    error: str = ""


#: A JSON string literal with its escapes. Blanked before the `//` search,
#: so a URL inside a value keeps everything behind its own `//`.
_JSON_STRING = re.compile(r'"(?:[^"\\]|\\.)*"')


def _blank_strings(line: str) -> str:
    """Every string literal on the line, hollowed out but the SAME length.

    The length is the point. The `//` is searched for in this line and the
    cut is made in the original one, so the two must share a coordinate
    system. The predecessor of this function replaced each literal with
    `""` and then sliced the original at an index taken from the shorter
    string -- on any line carrying a literal AND a trailing comment it cut
    into the value, and the file failed to parse. No file in this repo has
    such a line, which is why it stayed green until this function moved
    into production.
    """
    return _JSON_STRING.sub(lambda m: '"' + " " * (len(m.group()) - 2) + '"', line)


def load_jsonc(path: str | Path) -> JsoncFile:
    """JSON with `//` line comments -> JsoncFile. Never raises.

    Block comments are deliberately NOT handled: no file this project
    reads or writes carries one, and a `/* */` scanner that has to respect
    string literals is a parser rather than the six lines below.
    """
    p = Path(path)
    try:
        text = p.read_text(encoding="utf-8")
    except FileNotFoundError:
        return JsoncFile()
    except (OSError, UnicodeDecodeError) as exc:
        return JsoncFile(found=True, error=f"unreadable: {exc}")
    stripped: list[str] = []
    for line in text.splitlines():
        hit = _blank_strings(line).find("//")
        stripped.append(line[:hit] if hit != -1 else line)
    try:
        data: Any = json.loads("\n".join(stripped))
    except json.JSONDecodeError as exc:
        return JsoncFile(found=True, error=f"not valid JSONC: {exc}")
    if not isinstance(data, dict):
        return JsoncFile(
            found=True,
            error=f"not an object at the top level, but a {type(data).__name__}",
        )
    return JsoncFile(data=data, found=True)


# -- role files --------------------------------------------------------

#: opencode reads its project configuration from this file, at the repo
#: root. Not configurable: opencode looks for exactly this name.
OPENCODE_CONFIG = "opencode.jsonc"

#: What a guard says about an opencode.jsonc still in opencode 1's shape -- `agent`, not `agents`.
OPENCODE_V1 = (
    f"{OPENCODE_CONFIG} is still in the v1 format -- run: lean-herdr workspace init --update"
)


def role_prompt_path(root: Path, role: str) -> Path:
    """The prompt a role brings along when `--role-file` names none."""
    return root / ROLE_PROMPTS / f"{role}.md"


def claude_settings_path(root: Path, role: str) -> Path:
    """The file a claude worker of this role gets as `--settings`."""
    return root / CLAUDE_SETTINGS / f"{role}.json"


def missing_agent_config(root: Path, kind: str, agent: str) -> str | None:
    """Why opencode could not resolve this agent name. None: it can.

    Measured 2026-09-04, against opencode's then `--agent <agent>` TUI flag;
    under opencode 2.0 the agent travels with the first session instead
    (opencode.start, role), never as a TUI flag. The agent is a NAME, and
    opencode resolves it out of the project's own `opencode.jsonc`. Where
    that file or its block is missing, opencode starts, prints "Agent not
    found", never becomes an agent and never registers its MCP server --
    and the caller sat out the full `ready_timeout_s` for an agent id that
    could not arrive, then answered the misleading `no_agent_id`. Look
    first instead.

    Only opencode resolves a project-level agent name, so only opencode is
    checked; a claude worker's role travels as files (dispatch.agent_args).

    Four answers, because they are four repairs: absent (init has not run),
    present but unparseable (an editor), still in the v1 format (init --update),
    parsed without this agent (a config written for other roles).

    It lives here and not in workspace.py, where it started: `workspace`
    imports `dispatch`, and `dispatch` needs this guard for every role.
    """
    if kind != "opencode":
        return None
    config = load_jsonc(root / OPENCODE_CONFIG)
    if not config.found:
        return f"no {OPENCODE_CONFIG} in {root}"
    if config.error:
        return f"{OPENCODE_CONFIG} in {root} is {config.error}"
    if "agent" in config.data:
        return OPENCODE_V1
    agents = config.data.get("agents")
    if not isinstance(agents, dict) or not isinstance(agents.get(agent), dict):
        return f"{OPENCODE_CONFIG} in {root} defines no agents.{agent}"
    return None


def role_problem(root: Path, role: str, kind: str, prompt: Path) -> str | None:
    """Why a worker of this role could not run here. None: nothing found.

    The three checks `dispatch` makes before it splits a pane, in this order and
    each in its own words: the prompt, then the artefact of the runtime --
    opencode's agent block or claude's settings file. `workspace check` reads
    the same answer as a warning; one producer for both (M3).
    """
    if not prompt.is_file():
        return f"no role prompt at {prompt}"
    problem = missing_agent_config(root, kind, role)
    if problem:
        return problem
    claude = claude_settings_path(root, role)
    if kind == "claude" and not claude.is_file():
        return f"no claude settings at {claude}"
    return None


def orchestrator_problem(root: Path, kind: str) -> str | None:
    """Why the orchestrator could not start here. None: nothing found.

    A claude orchestrator travels as files, like every claude worker: prompt and
    settings. opencode resolves its name out of `opencode.jsonc`, which names the prompt.
    `workspace up`, the keystroke and `workspace check` ask this one function.
    """
    if kind == "claude":
        return role_problem(root, "orchestrator", kind, role_prompt_path(root, "orchestrator"))
    return missing_agent_config(root, kind, "orchestrator")
