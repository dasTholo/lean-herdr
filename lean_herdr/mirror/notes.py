"""What stands in the notes. Pure: text in, text out, no file but the template.

What an agent wrote is data. It stands in a fenced text block and nowhere else, so it
cannot start a `dataviewjs` or `herdr` block, embed a note or forge the end marker.
"""

from __future__ import annotations

import json
import re
import tomllib
from collections import Counter
from collections.abc import Mapping, Sequence
from functools import cache
from typing import Any

from lean_herdr.mirror.overview import OrderView
from lean_herdr.orders.orders import is_terminal
from lean_herdr.workspace.templating import TEMPLATES

START = "<!-- lean-herdr:start -->"
END = "<!-- lean-herdr:end -->"

#: The frontmatter keys lean-herdr owns. Every other key belongs to the human.
OWNED = ("agent", "status", "state", "run", "task_id", "verdict", "updated_at")

#: Display only, never a state in the log: not finished, and its agent is gone.
INTERRUPTED = "interrupted"

_MARKER_IN_TEXT = re.compile(r"<!--(?=\s*lean-herdr:)")
_TICKS = re.compile(r"`+")


@cache
def texts() -> dict[str, dict[str, str]]:
    """`templates/notes/de.toml`: every German text, and the names of folders and notes."""
    return tomllib.loads((TEMPLATES / "notes" / "de.toml").read_text(encoding="utf-8"))


def fenced(text: str) -> str:
    """`text` in a text block whose fence is longer than any run of backticks in it.

    A lone carriage return ends a line in Markdown too, and a marker in the text would
    make the next write take it for its own.
    """
    body = text.replace("\r\n", "\n").replace("\r", "\n")
    body = _MARKER_IN_TEXT.sub("<! --", body)
    fence = "`" * max(3, 1 + max((len(run) for run in _TICKS.findall(body)), default=0))
    return f"{fence}text\n{body}\n{fence}"


def status_of(view: OrderView) -> str:
    """The state in the log -- or `interrupted`, when the agent of an open order is gone."""
    state = str(view.row["state"])
    gone = view.row["agent_alive"] is False
    return INTERRUPTED if gone and not is_terminal(state) else state


def run_label(view: OrderView) -> str:
    """The folder of an order: its plan slug, or the one for orders without a plan."""
    return view.order.plan or texts()["names"]["solo"]


def order_name(view: OrderView) -> str:
    """`<step>-<plan_task>-<task_id>`, without the parts the order does not have."""
    parts = (view.order.step, view.order.plan_task, view.order.id)
    return "-".join(part for part in parts if part)


def order_block(view: OrderView) -> str:
    words, order, row = texts()["order"], view.order, view.row
    facts = [
        f"{words[key]}: {value}"
        for key, value in (
            ("status", status_of(view)),
            ("state", order.state),
            ("to", order.to_agent),
            ("from", order.from_agent),
            ("after", order.after),
            ("spec", order.spec),
            ("verdict", row["verdict"]),
        )
        if value
    ]
    history = []
    for event in view.events:
        history.append(f"{event.at}  {event.kind}  {event.actor}")
        history.extend(f"    {line}" for line in event.message.splitlines())
    last = row["last_message"]
    return "\n\n".join(
        (
            words["facts"],
            fenced("\n".join(facts)),
            words["text"],
            fenced(order.description),
            words["last"],
            fenced(last) if last else words["none"],
            words["history"],
            fenced("\n".join(history)),
        )
    )


def order_values(view: OrderView) -> dict[str, Any]:
    row = view.row
    return {
        "agent": row["to_agent"],
        "status": status_of(view),
        "state": row["state"],
        "run": row["run"],
        "task_id": row["task_id"],
        "verdict": row["verdict"],
        "updated_at": row["updated_at"],
    }


def _question(view: OrderView) -> str:
    """What the worker asked. Not the newest message: a progress note may stand behind it."""
    asked = (e.message for e in reversed(view.events) if e.kind == "input-required")
    return next(asked, "")


def _link(view: OrderView, folder: str) -> str:
    name = order_name(view)
    return f"[[{folder}/{name}|{name}]]"


def _listed(views: Sequence[OrderView], folder: str) -> str:
    return "\n".join(f"- {_link(view, folder)}" for view in views)


def run_block(views: Sequence[OrderView], *, folder: str, done_note: str) -> str:
    """`views`: the readable orders of one run, oldest first. Finished ones are embedded."""
    words = texts()["run"]
    spec = next((view.order.spec for view in views if view.order.spec), None)
    counts = Counter(status_of(view) for view in views)
    asking = [view for view in views if view.order.state == "input-required"]
    unfinished = [view for view in views if view.order.is_open]
    parts = [
        words["spec"],
        fenced(spec) if spec else words["no_spec"],
        words["counts"],
        fenced("\n".join(f"{status}: {count}" for status, count in sorted(counts.items()))),
        words["questions"],
    ]
    for view in asking:
        parts += [f"- {_link(view, folder)}", fenced(_question(view))]
    if not asking:
        parts.append(words["no_questions"])
    parts += [words["open"], _listed(unfinished, folder) or words["no_open"]]
    if len(unfinished) < len(views):
        parts += [words["done"], f"![[{folder}/{done_note}]]"]
    return "\n\n".join(parts)


def done_block(views: Sequence[OrderView], *, folder: str) -> str:
    return _listed([view for view in views if not view.order.is_open], folder)


def run_values(views: Sequence[OrderView]) -> dict[str, Any]:
    """No `task_id`: that key is what the board filters on."""
    return {
        "run": views[0].row["run"],
        "updated_at": max(view.row["updated_at"] for view in views),
    }


def _yaml(key: str, value: Any) -> str:
    """One frontmatter line. A JSON string is a valid YAML string, whatever stands in it."""
    return f"{key}:" if value is None else f"{key}: {json.dumps(str(value), ensure_ascii=False)}"


def _frontmatter_end(lines: Sequence[str]) -> int | None:
    """The index of the closing `---`, None without a frontmatter."""
    if lines[0].rstrip() != "---":
        return None
    return next((i for i, line in enumerate(lines) if i and line.rstrip() == "---"), None)


def _merge_values(lines: Sequence[str], values: Mapping[str, Any]) -> list[str]:
    """`lines` of a frontmatter with our keys set in place; what they do not name stays."""
    left = dict(values)
    merged: list[str] = []
    #: Blank lines behind a dropped value: its own if it goes on after them, else they stay.
    blanks: list[str] = []
    dropping = False
    for line in lines:
        if dropping and not line.strip():
            blanks.append(line)
            continue
        # A value over several lines goes on indented or as a list.
        if dropping and line[:1] in (" ", "\t", "-"):
            blanks.clear()
            continue
        merged += blanks
        blanks.clear()
        key = line.partition(":")[0].strip() if ":" in line and not line[:1].isspace() else ""
        dropping = key in values
        if not dropping:
            merged.append(line)
        elif key in left:
            merged.append(_yaml(key, left.pop(key)))
    return [*merged, *blanks, *(_yaml(key, value) for key, value in left.items())]


def merge(old: str | None, values: Mapping[str, Any], block: str) -> tuple[str, bool]:
    """The note with our values and our block in it, everything else as it was.

    False: `old` does not carry each marker exactly once, in order. Then only the
    frontmatter is ours, and the caller says so. A BOM at the start goes: before the
    opening `---` it would hide the frontmatter.
    """
    old = None if old is None else old.removeprefix("\ufeff")
    own = [START, *block.split("\n"), END]
    if old is None or not old.strip():
        head = ["---", *_merge_values([], values), "---", ""]
        return "\n".join([*head, *own, ""]), True
    lines = old.split("\n")
    end = _frontmatter_end(lines)
    head = [] if end is None else lines[1:end]
    body = lines if end is None else lines[end + 1 :]
    closing = "---" if end is None else lines[end]
    starts = [i for i, line in enumerate(body) if line.rstrip() == START]
    ends = [i for i, line in enumerate(body) if line.rstrip() == END]
    found = len(starts) == len(ends) == 1 and starts[0] < ends[0]
    if found:
        body = [*body[: starts[0]], *own, *body[ends[0] + 1 :]]
    return "\n".join(["---", *_merge_values(head, values), closing, *body]), found
