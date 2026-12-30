"""The orders without a plan, one card each, in a note of their own (spec 6).

The note comes whole from the log. Moving a card in it changes nothing and is overwritten.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from lean_herdr.board.columns import DONE, DROPPED, WORKING
from lean_herdr.board.overview import OrderView
from lean_herdr.board.runs import question_of, trouble_of
from lean_herdr.board.texts import clean, texts
from lean_herdr.board.todo import TAG, untagged
from lean_herdr.board.vaultfs import VaultError, write_note

#: How much of an order's text its card shows.
TITLE_MAX = 100
#: Finished orders that stay in the note, the newest. Open ones all stay.
FINISHED_MAX = 20


def _card(view: OrderView, tag: str) -> list[str]:
    order, line = view.order, texts()["line"]
    # A failed order is dropped like a canceled one; the trouble below it tells them apart.
    mark = WORKING if order.is_open else DONE if order.state == "completed" else DROPPED
    step = clean(order.step or texts()["solo"]["no_step"])
    date = f"  [completion:: {view.events[-1].at[:10]}]" if mark == DONE else ""
    # An order may name another project's tag: its card belongs to this board alone.
    text = untagged(clean(order.description, TITLE_MAX))
    rows = [f"- [{mark}] {step}: {text} {tag}  [id:: {order.id}]{date}"]
    question, trouble = question_of(view), trouble_of(view)
    if question is not None:
        rows.append(f"\t- {line['question'].format(text=question)}")
    if trouble is not None:
        rows.append(f"\t- {line['trouble'].format(text=trouble)}")
    return rows


def solo_note(views: Sequence[OrderView], tag: str = TAG) -> str:
    """The whole note. `views` newest first, as `overview.all_views` hands them."""
    mine = [view for view in views if view.events and view.order.plan is None]
    finished = [view for view in mine if not view.order.is_open]
    finished.sort(key=lambda view: view.events[-1].at, reverse=True)
    shown = [view for view in mine if view.order.is_open] + finished[:FINISHED_MAX]
    rows = [row for view in shown for row in _card(view, tag)]
    return "\n".join([texts()["solo"]["intro"], "", *rows, ""])


def write_solo(path: Path, views: Sequence[OrderView], tag: str = TAG) -> bool:
    """Bring the note up to date. True: written.

    A note that does not start with our first line is somebody else's: a wrong `solo` in the
    vault's config.toml must not cost it.
    """
    text = solo_note(views, tag)

    def build(old: str | None) -> str:
        if old is not None and old.strip() and not old.startswith(texts()["solo"]["intro"]):
            raise VaultError(f"not_our_note: {path} was not written by lean-herdr")
        return text

    return write_note(path, build)
