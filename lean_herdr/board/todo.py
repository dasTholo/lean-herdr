"""The todo as cards: read its tasks, change one of them, leave every other line alone.

Pure: text in, text out. A card is a task on the top level with an `[id:: …]`. Tasks without
an id, subtasks and everything in a code block are the human's and are never touched.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass

from lean_herdr.board.texts import texts

#: The tag the board filters on: subtasks do not carry it and are no cards (spec 3).
TAG = "#lh"
#: The mark of a task that is done: what a dependency on it asks for.
_SETTLED = "x"

_TASK = re.compile(r"([-*+] \[)(.)(\] )(.*)")
#: A task wherever the Tasks plugin sees one: below another one and in a quote as well.
_ANY_TASK = re.compile(r"[\s>]*(?:[-*+]|\d+[.)]) \[(.)\] .*")
_ID = re.compile(r"\[id:: *([A-Za-z0-9-]+) *\]")
_DEPENDS = re.compile(r"\[dependsOn:: *([^\]]*)\]")
_FIELD = re.compile(r"\s*\[[A-Za-z][\w-]*:: *[^\[\]]*\]")
_TAGGED = re.compile(rf"(?<!\S){TAG}(?!\S)")
_HEADING = re.compile(r"(#{1,6}) +(.*?)\s*")
_FENCE = re.compile(r"(`{3,}|~{3,})")


class TodoError(ValueError):
    """What a caller asked of the todo cannot be done. The message starts with a code."""


@dataclass(frozen=True)
class Card:
    id: str
    mark: str
    title: str
    depends: tuple[str, ...]
    #: What stands behind the prefix of "done when", and behind that of a dropped task.
    done_when: str
    dropped: str
    #: The task's own line, and the first line behind everything indented below it.
    start: int
    end: int


class Cards(dict[str, Card]):
    """The cards by id, and what a dependency asks of the whole note."""

    def __init__(self, cards: Mapping[str, Card], unsettled: Iterable[str]) -> None:
        super().__init__(cards)
        #: The id of every task that is not done, subtasks included, though they are no cards.
        self.unsettled = frozenset(unsettled)


@dataclass(frozen=True)
class _Section:
    title: str
    start: int
    end: int


class Todo:
    """The lines of one note. `cards` is current after every change."""

    def __init__(self, text: str) -> None:
        self._newline = "\r\n" if "\r\n" in text else "\n"
        self._lines = text.split(self._newline)
        self._parse()

    @property
    def text(self) -> str:
        return self._newline.join(self._lines)

    def _parse(self) -> None:
        #: Every card of an id, in the note's order. More than one is a mistake of the human's.
        self._twins: dict[str, list[Card]] = {}
        self._sections: list[tuple[int, str, int]] = []
        for number, line in _outside_code(self._lines):
            heading = _HEADING.fullmatch(line)
            if heading is not None:
                self._sections.append((len(heading[1]), heading[2], number))
                continue
            task = _TASK.fullmatch(line)
            hit = _ID.search(task[4]) if task is not None else None
            if task is not None and hit is not None:
                card = self._card(hit[1], task[2], task[4], number)
                self._twins.setdefault(hit[1], []).append(card)
        self.cards = Cards(
            {i: twins[0] for i, twins in self._twins.items()},
            (task_id for mark, task_id in _marked_ids(self.text) if mark != _SETTLED),
        )
        used = Counter(task_ids(self.text))
        #: Cards whose id another task of this note carries too: nobody can tell which is meant.
        self.duplicates: set[str] = {task_id for task_id in self.cards if used[task_id] > 1}

    def _card(self, task_id: str, mark: str, body: str, start: int) -> Card:
        end = start + 1
        for number in range(start + 1, len(self._lines)):
            line = self._lines[number]
            if not line.strip():
                continue
            if not line[0].isspace():
                break
            end = number + 1
        words = texts()["todo"]
        depends = _DEPENDS.search(body)
        return Card(
            id=task_id,
            mark=mark,
            title=" ".join(_TAGGED.sub("", _FIELD.sub("", body)).split()),
            depends=tuple(filter(None, re.split(r"[,\s]+", depends[1]))) if depends else (),
            done_when=self._behind(words["done_when"], start + 1, end),
            dropped=self._behind(words["dropped"], start + 1, end),
            start=start,
            end=end,
        )

    def _behind(self, prefix: str, start: int, end: int) -> str:
        """The text of the first line of a block that starts with `- <prefix>`."""
        lead = f"- {prefix}"
        rows = (line.strip() for line in self._lines[start:end])
        return next((row[len(lead) :].strip() for row in rows if row.startswith(lead)), "")

    # -- changes of one card -------------------------------------------------------

    def _line(self, task_id: str) -> str:
        return self._lines[self.cards[task_id].start]

    def set_mark(self, task_id: str, mark: str) -> None:
        start = self.cards[task_id].start
        self._lines[start] = _TASK.sub(lambda m: m[1] + mark + m[3] + m[4], self._lines[start])
        self._parse()

    def tag(self, task_id: str) -> None:
        """Set the tag behind the text and before the fields, unless the line carries it.

        On every task with this id, like `put_lines`."""
        for card in self._twins[task_id]:
            line = self._lines[card.start]
            if _TAGGED.search(line):
                continue
            first = _FIELD.search(line)
            at = first.start() if first is not None else len(line)
            tagged = f"{line[:at].rstrip()} {TAG}  {line[at:].lstrip()}".rstrip()
            self._lines[card.start] = tagged
        self._parse()

    def set_field(self, task_id: str, name: str, value: str) -> None:
        """Write `[name:: value]` at the end of the line, unless the field is there."""
        line = self._line(task_id)
        if f"[{name}::" not in line:
            self._lines[self.cards[task_id].start] = f"{line.rstrip()}  [{name}:: {value}]"
            self._parse()

    def drop_field(self, task_id: str, name: str) -> None:
        line = self._line(task_id)
        self._lines[self.cards[task_id].start] = re.sub(rf"\s*\[{name}:: *[^\[\]]*\]", "", line)
        self._parse()

    def put_lines(self, task_id: str, old: Sequence[str], new: Sequence[str]) -> None:
        """Replace our lines `old` below the task by `new`, right below the task's own line.

        A line is ours when its text is exactly one we wrote. Whatever else stands there,
        a line that merely starts like ours included, belongs to the human.
        """
        for twin in range(len(self._twins[task_id])):
            self._put(self._twins[task_id][twin], old, new)

    def _put(self, card: Card, old: Sequence[str], new: Sequence[str]) -> None:
        block = self._lines[card.start + 1 : card.end]
        ours = {f"- {text}" for text in (*old, *new)}
        wanted = [f"- {text}" for text in new]
        if [line.strip() for line in block if line.strip() in ours] == wanted:
            return
        child = next((line for line in block if line.strip()), "\t")
        indent = child[: len(child) - len(child.lstrip())] or "\t"
        kept = [line for line in block if line.strip() not in ours]
        self._lines[card.start + 1 : card.end] = [f"{indent}{line}" for line in wanted] + kept
        self._parse()

    def add_line(self, task_id: str, text: str) -> None:
        """One more line at the end of the task's block. It is not ours afterwards."""
        self._lines.insert(self.cards[task_id].end, f"\t- {text}")
        self._parse()

    # -- a new card ----------------------------------------------------------------

    def _section(self, title: str) -> _Section:
        for position, (level, name, start) in enumerate(self._sections):
            if name.casefold() == title.strip().casefold():
                later = self._sections[position + 1 :]
                end = next((at for deep, _, at in later if deep <= level), len(self._lines))
                return _Section(name, start, end)
        raise TodoError(f"unknown_section: {title!r} is no heading of the todo")

    def next_id(self, section: str, taken: Iterable[str], prefix: str | None = None) -> str:
        """The next free id of a section. `taken`: every id in use outside this note.

        The section's own tasks name the prefix, unless the caller does.
        """
        found = self._section(section)
        if prefix is None:
            inside = (c.id for c in self.cards.values() if found.start < c.start < found.end)
            named = {task_id.rpartition("-")[0] for task_id in inside}
            if len(named) != 1 or "" in named:
                raise TodoError(f"no_id_prefix: the ids of {section!r} name no single one")
            (prefix,) = named
        numbers = [
            int(number)
            for name, _, number in (i.rpartition("-") for i in (*ids_in(self.text), *taken))
            if name == prefix and number.isdecimal()
        ]
        return f"{prefix}-{max(numbers, default=0) + 1}"

    def add(self, section: str, task_id: str, title: str, done_when: str) -> None:
        """An open task at the end of the section."""
        found = self._section(section)
        last = max(n for n in range(found.start, found.end) if n == found.start or self._full(n))
        lines = [
            f"- [ ] {title} {TAG}  [id:: {task_id}]",
            f"\t- {texts()['todo']['done_when']} {done_when}",
        ]
        self._lines[last + 1 : last + 1] = ["", *lines] if last == found.start else lines
        self._parse()

    def _full(self, number: int) -> bool:
        return bool(self._lines[number].strip())


def _outside_code(lines: Iterable[str]) -> Iterator[tuple[int, str]]:
    """The lines outside of code blocks, with their numbers."""
    fence = ""
    for number, line in enumerate(lines):
        opened = _FENCE.match(line)
        if fence:
            closes = opened is not None and opened[1].startswith(fence)
            fence = "" if closes and not line.strip(fence[0] + " \t") else fence
        elif opened is not None:
            fence = opened[1]
        else:
            yield number, line


def _marked_ids(text: str) -> Iterator[tuple[str, str]]:
    """Mark and id of every task of a note that carries an id, subtasks included."""
    for _, line in _outside_code(text.splitlines()):
        task, hit = _ANY_TASK.fullmatch(line), _ID.search(line)
        if task is not None and hit is not None:
            yield task[1], hit[1]


def task_ids(text: str) -> list[str]:
    """The id of every task of a note that carries one, subtasks included."""
    return [task_id for _, task_id in _marked_ids(text)]


def ids_in(text: str) -> list[str]:
    """Every id a note gives away, wherever it stands. Nothing else of the note leaves here."""
    return _ID.findall(text)
