"""The one door `dispatch`, `workspace` and `checkcmd` open into the provider choice (spec 6.5).

Every function here answers and never raises (spec 1.2 D16): a provider choice that fails costs
its own key in the answer, never a start, a dispatch or `workspace up`. The callers import this
module on the call, never at module level (spec 1.3). The hardening's block check runs BEFORE
any of it (D27) -- that stays with the callers.
"""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from lean_herdr.adapters import opencode, openrouter
from lean_herdr.adapters.bus import BusError, agents_in_registry, read_registry
from lean_herdr.adapters.herdr import Herdr
from lean_herdr.adapters.join import resolve_agent_id
from lean_herdr.providers import observe, rank, store
from lean_herdr.settings import (
    OPENROUTER,
    SETTINGS_PATH,
    LlmSettings,
    ProvidersSettings,
    SettingsError,
    llm_settings,
    llm_settings_layered,
    providers_settings,
    read_settings,
    settings_for,
    work_roles,
)

OPENROUTER_PREFIX = "openrouter/"


@dataclass(frozen=True)
class Consumer:
    """One user of a target order: an opencode role, or `llm:<slug>` (spec 6.2)."""

    consumer: str
    model: str
    role: str | None


@dataclass(frozen=True)
class Reuse:
    """What `reuse` did: the feedback, and the agent_id the waiter must pass over."""

    providers: dict[str, Any] | None
    exclude: str | None


def model_slug(model: str) -> str | None:
    """`openrouter/<slug>[#variant]` -> `<slug>`; any other model has no target order (spec 6.2).

    The variant opencode takes after `#` plays no role in the provider choice (spec 6.3):
    OpenRouter, opencode.db and `<role>.json` all name the model without it.
    """
    base = model.partition("#")[0]
    if base.startswith(OPENROUTER_PREFIX) and len(base) > len(OPENROUTER_PREFIX):
        return base[len(OPENROUTER_PREFIX) :]
    return None


def _llm_models(root: Path, data: dict[str, Any]) -> list[str]:
    """Both `[llm]` models at file level: config > overlay > built-in (spec 6.2).

    None while `claude` answers for both: no endpoint of OpenRouter serves them.
    """
    from lean_herdr.llm.llm import DEFAULT_MODEL

    try:
        cfg = llm_settings_layered(root, data)
    except SettingsError:
        try:
            cfg = llm_settings(data)
        except SettingsError:
            cfg = LlmSettings()
    if cfg.provider != OPENROUTER:
        return []
    generator = cfg.model or DEFAULT_MODEL
    return sorted({generator, cfg.prereview_model or generator})


def consumers(root: Path, data: Mapping[str, Any]) -> list[Consumer]:
    """This project's consumers: opencode roles with an `openrouter/` model, then `llm:`."""
    raw = dict(data)
    try:
        table = raw.get("roles")
        names = {
            "orchestrator",
            *(table if isinstance(table, dict) else {}),
            *work_roles(raw).values(),
        }
    except SettingsError:
        names = set()
    found: list[Consumer] = []
    for role in sorted(names):
        try:
            cfg = settings_for(role, raw)
        except SettingsError:
            continue
        slug = model_slug(cfg.model)
        if cfg.kind == "opencode" and slug is not None:
            found.append(Consumer(role, slug, role))
    found += [Consumer(f"{rank.LLM_PREFIX}{slug}", slug, None) for slug in _llm_models(root, raw)]
    return found


def _refresh(consumer: str, slug: str, cfg: ProvidersSettings, *, allowed: bool) -> str:
    if not allowed:
        return "skipped"
    if not cfg.auto:
        return "auto_off"
    try:
        return rank.refresh(consumer, slug, cfg)
    except Exception:  # noqa: BLE001 -- D16: a provider choice never costs a start
        return "error"


def _open_load(agent: str, role: str, slug: str) -> str | None:
    """Close the agent's open load row, open one with the target top of now (or NULL)."""
    try:
        con = store.connect()
    except Exception:  # noqa: BLE001 -- D16
        return None
    try:
        with store.transaction(con):
            target = store.consumer_row(con, role, slug)
            top = None if target is None else target["top_tag"]
            store.open_load(con, agent, role, slug, top, at=time.time())
        return top
    except Exception:  # noqa: BLE001 -- D16
        return None
    finally:
        con.close()


def launch(
    root: Path,
    agent: str,
    role: str,
    model: str,
    providers_cfg: ProvidersSettings | None,
    *,
    refresh: bool = True,
) -> tuple[opencode.Launch, dict[str, Any] | None]:
    """A new opencode pane: refresh (with `auto`), prepare, open the agent's load row (spec 6.5).

    Without an `openrouter/` model: `prepare` alone -- no refresh, no load row, no feedback.
    `refresh=False` is the keystroke: it loads the target order there is and ranks nothing.
    `root` names the project whose pane this is. The load row opens even when `prepare`
    fell back to port 0 and the start then answers `opencode_no_server`: a row for a pane
    that never ran, which part D's cleanup ends.
    """
    cfg = providers_cfg or ProvidersSettings()
    slug = model_slug(model)
    feedback: dict[str, Any] | None = None
    if slug is not None:
        feedback = {
            "refresh": _refresh(role, slug, cfg, allowed=refresh),
            "reload": None,
            "top": None,
        }
    prepared = opencode.prepare(agent, opencode.config_path(role))
    if slug is not None and feedback is not None:
        feedback["top"] = _open_load(agent, role, slug)
    return prepared, feedback


def _agent_id(
    herdr: Herdr, entry: Mapping[str, Any], agent: str, registry_path: str | Path
) -> str | None:
    """The agent_id before the reload, resolved once (spec 6.5 step 2.3)."""
    pane = str(entry.get("pane_id") or "")
    if not pane:
        return None
    try:
        registry = read_registry(registry_path)
    except BusError:
        return None
    return resolve_agent_id(
        [dict(entry)], herdr.pane_process_info(pane), agents_in_registry(registry), name=agent
    )


def _switch(agent: str, role: str, slug: str, top: str) -> None:
    con = store.connect()
    try:
        with store.transaction(con):
            store.open_load(con, agent, role, slug, top, at=time.time())
    finally:
        con.close()


def _reload(
    herdr: Herdr,
    entry: Mapping[str, Any],
    agent: str,
    role: str,
    slug: str,
    feedback: dict[str, Any],
    registry_path: str | Path,
) -> Reuse:
    con = store.connect()
    try:
        target = store.consumer_row(con, role, slug)
        current = store.current_load(con, agent)
    finally:
        con.close()
    feedback["top"] = None if target is None else target["top_tag"]
    if target is None or (current is not None and current["top_tag"] == target["top_tag"]):
        return Reuse(feedback, None)
    server = opencode.server_for(herdr, agent, entry)
    if server is None:
        feedback["reload"] = "no_server"
        return Reuse(feedback, None)
    if current is not None and current["model"] != slug:
        feedback["reload"] = "model_changed"
        return Reuse(feedback, None)
    previous = _agent_id(herdr, entry, agent, registry_path)
    if not server.reload():
        feedback["reload"] = "reload_failed"
        return Reuse(feedback, None)
    # From here on the server HAS reloaded: whatever the record says, the waiter must pass
    # over `previous`. A failed record leaves the loaded top behind the target, and the next
    # dispatch reloads again.
    try:
        _switch(agent, role, slug, target["top_tag"])
        feedback["reload"] = "reloaded"
    except store.StoreBusy:
        feedback["reload"] = "store_busy"
    except Exception:  # noqa: BLE001 -- D16; the reload itself went through
        feedback["reload"] = "store_error"
    return Reuse(feedback, previous)


def reuse(
    herdr: Herdr,
    entry: Mapping[str, Any],
    role: str,
    model: str,
    providers_cfg: ProvidersSettings | None,
    *,
    registry_path: str | Path,
) -> Reuse:
    """A reused opencode pane: refresh (with `auto`), then reload when target and loaded differ.

    Called after the hardening's block check (D27), before `dispatch` types `/clear`. The
    reload runs whatever `auto` says (D10): `POST /api/location/reload` on the pane's own
    server, which answers once its locations are rebuilt -- the TUI, the server and the pane
    stay (D31). `exclude` is the agent_id before the reload: lean-ctx
    starts anew with it, and its old registry entry outlives the old process for a moment,
    so the waiter takes only another one. No session is bound here.
    """
    slug = model_slug(model)
    if slug is None:
        return Reuse(None, None)
    cfg = providers_cfg or ProvidersSettings()
    agent = str(entry.get("name") or "")
    feedback: dict[str, Any] = {
        "refresh": _refresh(role, slug, cfg, allowed=True),
        "reload": None,
        "top": None,
    }
    try:
        return _reload(herdr, entry, agent, role, slug, feedback, registry_path)
    except Exception:  # noqa: BLE001 -- D16: dispatch clears and carries on
        return Reuse(feedback, None)


def bind(agent: str) -> bool | None:
    """Bind the agent's order session to it -- the end of `await_task` (spec 7.2, D20).

    The session comes out of `<agent>.session` alone: the start wrote it from the API, or
    `capture_session` did in a round of the wait. Never `agent list`, never Herdr's
    `agent_session` (null for opencode 2.0), never `find_session`. It only reads a file, so a
    blocked agent is bound like any other (D27). The store opens as `llm.py` opens it --
    `mode=rw` WITHOUT `c`: no file, no store or another schema version, and nothing is bound.
    A binding never creates the store. It waits `WRITER_BUSY_MS`, not the llm wait (spec
    v1.7): `collect` holds the write lock while it reads opencode.db, and a binding that gave
    up after 200 ms would be lost without a word -- `await_task` is not on the commit path.

    The answer rides on `await_task`'s result as `bound` (spec C 7): True, a session was
    bound; False, a binding was tried and failed -- no store, another schema version, a busy
    store, any error; None, there was nothing to bind -- no readable `<agent>.session`, or an
    empty one.
    """
    try:
        session = opencode.session_path(agent).read_text(encoding="utf-8").strip()
    except Exception:  # noqa: BLE001 -- D16: no readable session file, nothing to bind
        return None
    if not session:
        return None
    try:
        con = sqlite3.connect(
            f"{store.path().absolute().as_uri()}?mode=rw",
            uri=True,
            timeout=store.WRITER_BUSY_MS / 1000,
        )
    except Exception:  # noqa: BLE001 -- D16: a missed binding costs a measure, never an answer
        return False
    try:
        con.execute(f"PRAGMA busy_timeout = {store.WRITER_BUSY_MS}")
        if con.execute("PRAGMA user_version").fetchone()[0] != store.SCHEMA_VERSION:
            return False
        store.bind_session(con, session, agent, at=time.time())
        con.commit()
        return True
    except Exception:  # noqa: BLE001 -- D16
        return False
    finally:
        con.close()


def _collect(cfg: ProvidersSettings) -> None:
    """`observe.collect` with `/activity` -- `workspace up`, after ranking the `[llm]` models."""
    try:
        con = store.connect()
    except Exception:  # noqa: BLE001 -- D16
        return
    try:
        observe.collect(con, cfg, with_activity=True)
    except Exception:  # noqa: BLE001 -- D16
        return
    finally:
        con.close()


def refresh_llm(root: Path, providers_cfg: ProvidersSettings) -> dict[str, str]:
    """`refresh` for every `llm:` consumer of this project -- `workspace up` (spec 6.5).

    A project without any consumer asks OpenRouter nothing, its bill included.
    """
    try:
        data = read_settings(Path(root) / SETTINGS_PATH)
    except SettingsError:
        return {}
    found = consumers(root, data)
    if not found:
        return {}
    answers = {
        c.consumer: _refresh(c.consumer, c.model, providers_cfg, allowed=True)
        for c in found
        if c.role is None
    }
    _collect(providers_cfg)
    return answers


def check(root: Path, data: Mapping[str, Any]) -> list[str]:
    """`workspace check`'s lines while `[providers].auto` is on: no key, a newer store (spec 8).

    Reads, writes nothing: the store's version comes out of the file header. A broken
    `[providers]` block is `_config_errors`' to report, not this. No key is missing while
    nothing in this project asks OpenRouter.
    """
    try:
        cfg = providers_settings(dict(data))
    except SettingsError:
        return []
    if not cfg.auto:
        return []
    lines = []
    if consumers(root, data) and not openrouter.api_key():
        lines.append(
            "[providers].auto is on but there is no OpenRouter key -- set $OPENROUTER_API_KEY "
            "or log opencode in to OpenRouter; until then nothing is ranked (no_key)"
        )
    version = store.stored_version()
    if version is not None and version > store.SCHEMA_VERSION:
        lines.append(
            f"store_version: {store.path()} has schema version {version}, this lean-herdr "
            f"knows {store.SCHEMA_VERSION} -- every reader takes its fallback until lean-herdr "
            "is updated"
        )
    return lines
