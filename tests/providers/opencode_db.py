"""A fixture opencode.db in the shape opencode 2.0 writes (measured 2026-09-19, opencode 2.0.8).

Only what lean-herdr reads: `session_v2` (`agent`, `model` as JSON with `id` and `providerID`,
`time_updated`) and `session_message` (`session_id`, `type`, `seq`, `time_created` in ms, `data`
as JSON). Each session opens with a `user` entry; each step after it is one `assistant` entry,
and one request. Its `data` carries `time` {created, completed}, `tokens` {input, output,
reasoning, cache {read, write}} -- `input` excludes the cached tokens -- and `content`, whose
reasoning and tool items have a `time` of their own; a text item has none. A step still
running has neither `time.completed` nor `tokens`.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SCHEMA = (
    (
        "CREATE TABLE session_v2 (id TEXT PRIMARY KEY, directory TEXT NOT NULL, agent TEXT, "
        "model TEXT, time_created INTEGER NOT NULL, time_updated INTEGER NOT NULL)"
    ),
    (
        "CREATE TABLE session_message (id TEXT PRIMARY KEY, session_id TEXT NOT NULL, "
        "type TEXT NOT NULL, seq INTEGER NOT NULL, time_created INTEGER NOT NULL, "
        "time_updated INTEGER NOT NULL, data TEXT NOT NULL)"
    ),
    "CREATE UNIQUE INDEX session_message_session_seq_idx ON session_message (session_id, seq)",
)


@dataclass
class Step:
    """One model step, begun at `at_ms` -- the entry's `time_created` and `time.created`.

    `completed_ms` None is the latest time the step knows: `at_ms`, `streamed_ms`, the
    reasoning's end or `tool_at_ms`. `finished=False` is a step still running: no
    `time.completed`, no `tokens`.
    """

    at_ms: int
    input: int
    output: int
    reasoning: int = 0
    cache_read: int = 0
    cache_write: int = 0
    reasoning_ms: tuple[int, int] | None = None
    tool_at_ms: int | None = None
    streamed_ms: int | None = None
    completed_ms: int | None = None
    finished: bool = True


@dataclass
class Session:
    id: str
    agent: str
    model: str
    provider: str = "openrouter"
    updated_ms: int = 0
    steps: list[Step] = field(default_factory=list)


def _completed_ms(step: Step) -> int:
    if step.completed_ms is not None:
        return step.completed_ms
    known = [step.at_ms]
    if step.streamed_ms is not None:
        known.append(step.streamed_ms)
    if step.reasoning_ms is not None:
        known.append(step.reasoning_ms[1])
    if step.tool_at_ms is not None:
        known.append(step.tool_at_ms)
    return max(known)


def _assistant(session: Session, step: Step, seq: int) -> dict[str, Any]:
    """The `data` of the `assistant` entry of `step`."""
    completed = _completed_ms(step)
    content: list[dict[str, Any]] = []
    if step.reasoning_ms is not None:
        start, end = step.reasoning_ms
        content.append(
            {
                "type": "reasoning",
                "text": "...",
                "state": {},
                "time": {"created": start, "completed": end},
            }
        )
    content.append({"type": "text", "text": "..."})
    if step.tool_at_ms is not None:
        tool_time = {"created": step.tool_at_ms}
        if step.finished:
            tool_time["completed"] = completed
        content.append(
            {
                "type": "tool",
                "id": f"call_{seq}",
                "name": "bash",
                "state": {"status": "completed" if step.finished else "running", "input": {}},
                "time": tool_time,
            }
        )
    when = {"created": step.at_ms}
    if step.streamed_ms is not None:
        when["streamed"] = step.streamed_ms
    data: dict[str, Any] = {
        "agent": session.agent,
        "model": {"id": session.model, "providerID": session.provider},
        "content": content,
        "time": when,
    }
    if step.finished:
        when["completed"] = completed
        data["tokens"] = {
            "input": step.input,
            "output": step.output,
            "reasoning": step.reasoning,
            "cache": {"read": step.cache_read, "write": step.cache_write},
        }
        data["cost"] = 0.0
        data["finish"] = "stop" if step.tool_at_ms is None else "tool-calls"
    return data


def make_opencode_db(path: Path, sessions: list[Session]) -> Path:
    con = sqlite3.connect(path)
    for statement in SCHEMA:
        con.execute(statement)
    for session in sessions:
        model = json.dumps({"id": session.model, "providerID": session.provider})
        con.execute(
            "INSERT INTO session_v2 VALUES (?, ?, ?, ?, ?, ?)",
            (session.id, "/repo", session.agent, model, session.updated_ms, session.updated_ms),
        )
        # The prompt at seq 0 is an entry of the session, but no request.
        opened = min((step.at_ms for step in session.steps), default=session.updated_ms)
        entries: list[tuple[str, int, int, dict[str, Any]]] = [
            ("user", opened, opened, {"text": "...", "time": {"created": opened}})
        ]
        for seq, step in enumerate(session.steps, start=1):
            data = _assistant(session, step, seq)
            updated = data["time"].get("completed", step.at_ms)
            entries.append(("assistant", step.at_ms, updated, data))
        for seq, (kind, created, updated, data) in enumerate(entries):
            message = f"{session.id}-msg-{seq}"
            con.execute(
                "INSERT INTO session_message VALUES (?, ?, ?, ?, ?, ?, ?)",
                (message, session.id, kind, seq, created, updated, json.dumps(data)),
            )
    con.commit()
    con.close()
    return path
