"""Native session export → error object.

The only reliable place for 'did the turn fail?'. Herdr's
agent_status doesn't encode failure (H1).
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable
from pathlib import Path
from typing import Any

#: Keys under which the agents store their error object.
ERROR_KEYS = ("error", "lastError", "last_error")

#: opencode stores its sessions in exactly one SQLite file.
OPENCODE_DB = Path.home() / ".local" / "share" / "opencode" / "opencode.db"


def _format(err: dict[str, Any]) -> str:
    name = err.get("name") or err.get("type") or "error"
    raw = err.get("data")
    data: dict[str, Any] = raw if isinstance(raw, dict) else {}
    message = data.get("message") or err.get("message") or ""
    status = data.get("statusCode") or data.get("status_code") or err.get("statusCode")
    parts = [str(name)]
    if message:
        parts.append(str(message))
    text = ": ".join(parts)
    return f"{text} ({status})" if status else text


def find_error(export: Any) -> str | None:
    """First error object anywhere in the export, as plain text.

    Recursive, because the nesting differs by agent and version.
    An empty or null-valued error field counts as 'no error'.
    """
    if isinstance(export, dict):
        for key in ERROR_KEYS:
            err = export.get(key)
            if isinstance(err, dict) and err:
                return _format(err)
            if isinstance(err, str) and err.strip():
                return err.strip()
        for value in export.values():
            found = find_error(value)
            if found is not None:
                return found
        return None
    if isinstance(export, list):
        for item in export:
            found = find_error(item)
            if found is not None:
                return found
    return None


def find_entry_error(entries: Iterable[dict[str, Any]]) -> str | None:
    """The first TOP-LEVEL error among opencode 2.0 entries, as plain text.

    opencode 2.0 puts a STEP's own failure at the entry's top level
    (`finish: "error"`, `error: {...}`, measured M14). A failed TOOL CALL
    sits nested inside `content[].state.error` instead, and is an everyday
    failure, not the agent's own -- `find_error`'s recursion cannot tell
    the two apart, since both are dicts under an `error` key somewhere.
    Reducing each entry to just its own ERROR_KEYS before handing the list
    to `find_error` keeps the search from ever wandering into `content`.
    """
    reduced = [
        {key: entry[key] for key in ERROR_KEYS if key in entry}
        for entry in entries
        if isinstance(entry, dict)
    ]
    return find_error(reduced)


def session_id_from_agent_list(agent_list: Iterable[dict[str, Any]], name: str) -> str | None:
    """agent_session.value from `herdr agent list`.

    Never cache: the session ID changes on every /clear.
    """
    for entry in agent_list:
        if entry.get("name") != name:
            continue
        session = entry.get("agent_session")
        if isinstance(session, dict):
            value = session.get("value")
            return str(value) if value else None
        if isinstance(session, str) and session:
            return session
    return None


# -- The two stores --------------------------------------------------


def claude_session_path(session_id: str, project_root: str | Path) -> Path:
    """~/.claude/projects/<slug>/<session_id>.jsonl — slug = path with / → -."""
    slug = str(Path(project_root).resolve()).replace("/", "-")
    return Path.home() / ".claude" / "projects" / slug / f"{session_id}.jsonl"


def read_jsonl(path: str | Path) -> list[dict[str, Any]]:
    """Read JSONL lines. If the file is missing or a line is broken: skip it."""
    try:
        raw = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    lines: list[dict[str, Any]] = []
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict):
            lines.append(data)
    return lines


def opencode_messages(session_id: str, db_path: str | Path | None = None) -> list[dict[str, Any]]:
    """The entries of this session from opencode's SQLite store, newest first.

    opencode 2.0 keeps them in `session_message`: `type` in a column of its
    own, the rest of the entry in `data`. Put back together they have the
    shape of the server's `GET /api/session/{S}/message` entries, and in its
    order too (Plan AB, Task 1, M14): `find_error` takes the first error it
    meets, so `opencode.last_error` names the same -- the newest -- error
    whether the server answers or this store stands in. 1.x's `message` table
    is no longer written.

    Read-only, without `immutable`: opencode keeps its newest writes in the
    WAL, and `immutable=1` would hide exactly the session that just failed
    (reproduced 2026-09-18). In WAL mode a reader never blocks the writer.
    """
    path = Path(db_path) if db_path is not None else OPENCODE_DB
    if not path.is_file():
        return []
    try:
        con = sqlite3.connect(f"{path.absolute().as_uri()}?mode=ro", uri=True, timeout=2.0)
    except sqlite3.Error:
        return []
    try:
        rows = con.execute(
            "SELECT type, data FROM session_message WHERE session_id = ? ORDER BY seq DESC",
            (session_id,),
        ).fetchall()
    except sqlite3.Error:
        return []
    finally:
        con.close()
    messages: list[dict[str, Any]] = []
    for kind, raw in rows:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError, TypeError:
            continue
        if isinstance(data, dict):
            messages.append({"type": kind, **data})
    return messages


def session_error(
    kind: str,
    session_id: str | None,
    project_root: str | Path,
    *,
    db_path: str | Path | None = None,
) -> str | None:
    """The error of this session, no matter which agent ran it.

    None means: no error found — even when the store is missing.
    The caller doesn't distinguish between the two, because both have the
    same consequence: there's no evidence of failure, so it stays `no_reply`.
    """
    if not session_id:
        return None
    if kind == "claude":
        return find_error(read_jsonl(claude_session_path(session_id, project_root)))
    if kind == "opencode":
        return find_entry_error(opencode_messages(session_id, db_path))
    return None
