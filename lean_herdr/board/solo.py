"""The orders without a plan, one card each, in a note of their own (spec 6).

The note comes whole from the log. Moving a card in it changes nothing and is overwritten. A board
with `solo_archive` has a second one like it, for those nobody has to look after any more.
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
#: Finished orders that stay in the note of a board without `solo_archive`, the newest. Open ones
#: all stay.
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


def _write(path: Path, intro: str, shown: Sequence[OrderView], tag: str) -> None:
    """Bring a note up to date.

    One that does not start with our first line is somebody else's: a wrong path in the vault's
    config.toml must not cost it.
    """
    rows = [row for view in shown for row in _card(view, tag)]
    text = "\n".join([intro, "", *rows, ""])

    def build(old: str | None) -> str:
        if old is not None and old.strip() and not old.startswith(intro):
            raise VaultError(f"not_our_note: {path} was not written by lean-herdr")
        return text

    write_note(path, build)


def write_solo(
    path: Path, views: Sequence[OrderView], tag: str = TAG, archive: Path | None = None
) -> None:
    """Bring the note up to date, and the one of the finished orders if the board has it.

    `views` newest first, as `overview.all_views` hands them.
    """
    words = texts()["solo"]
    mine = [view for view in views if view.events and view.order.plan is None]
    finished = [view for view in mine if not view.order.is_open]
    finished.sort(key=lambda view: view.events[-1].at, reverse=True)
    stay, failed = finished[:FINISHED_MAX], None
    if archive is not None:
        try:
            put_away = [view for view in finished if view.order.state != "failed"]
            _write(archive, words["archive_intro"], put_away, tag)
            # All of them: they stand nowhere else.
            stay = [view for view in finished if view.order.state == "failed"]
        except (VaultError, OSError, UnicodeError) as exc:
            # Then this note shows what it shows without an archive.
            failed = exc
    _write(path, words["intro"], [*(v for v in mine if v.order.is_open), *stay], tag)
    if failed is not None:
        raise failed
