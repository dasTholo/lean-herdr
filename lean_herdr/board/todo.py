"""The todo as cards: read its tasks, change one of them, leave every other line alone.

Pure: text in, text out. A card is a task on the top level with an `[id:: …]`. Tasks without
an id, subtasks and everything in a code block are the human's and are never touched.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from functools import cache

from lean_herdr.board.blockers import without_note
from lean_herdr.board.texts import texts

#: The tag a board filters on, unless its project has one of its own below it: `#lh/<name>`.
#: Subtasks do not carry it and are no cards.
TAG = "#lh"
#: The mark of a task that is done: what a dependency on it asks for.
_SETTLED = "x"
#: The marks of a subtask nobody has to do any more: done, as people type it, or dropped.
_CLOSED = "xX-"

_TASK = re.compile(r"([-*+] \[)(.)(\] )(.*)")
#: A task wherever the Tasks plugin sees one: below another one and in a quote as well.
_ANY_TASK = re.compile(r"[\s>]*(?:[-*+]|\d+[.)]) \[(.)\] (.*)")
_LIST_ITEM = re.compile(r"(?:[-*+]|\d+[.)]) ")
_LINE_END = re.compile(r"(\r?\n)")
_ID = re.compile(r"\[id:: *([A-Za-z0-9-]+) *\]")
_DEPENDS = re.compile(r"\[dependsOn:: *([^\]]*)\]")
#: A date and nothing else: an archive gives no other text away.
_COMPLETION = re.compile(r"\[completion:: *(\d{4}-\d{2}-\d{2}) *\]")
_PRIORITY = re.compile(r"\[priority:: *([^\[\]]*?) *\]")
#: One `[name:: value]`; the value may hold a wiki link.
_ONE_FIELD = r"\[[A-Za-z][\w-]*:: *(?:[^\[\]]|\[\[[^\[\]]*\]\])*\]"
_FIELD = re.compile(rf"\s*{_ONE_FIELD},?")
#: What may stand last on a task's line, as the Tasks plugin reads it: field, tag or block link.
_LAST = re.compile(rf"\s*(?:{_ONE_FIELD}|(?<!\S)#[^\s#\[\]`]+|(?<!\S)\^[A-Za-z0-9-]+) *,? *$")
#: What only quotes: a code span, or text in double quote marks of any kind. Single quotes do
#: not: apostrophes around an id would silence the warning that its task is no card.
_QUOTED = re.compile(r"""(`+).*?\1|(?<!\w)"[^"]*"(?!\w)|„.*?[“”]|“.*?”|«.*?»|».*?«""")
#: A code span, which only quotes, or a tag of our family with the space before it: `#lh` and the
#: `/` parts below it, made of letters, digits, `-` and `_` as Obsidian allows them. The first
#: other character ends the tag and stays. A tag directly behind an opening parenthesis or quote
#: is not recognised: only space or the start of the line may stand before it.
_FAMILY = re.compile(
    r"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)"
    rf"|(\s*)(?<!\S){TAG}(?![\w-])(?:/[\w-]+)*"
)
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
    #: The human accepts this one: the push alone does not make it done.
    by_hand: bool
    #: The day it was done, if the line says so.
    completion: str | None
    #: The value of every priority field of the line, as it stands there.
    priorities: tuple[str, ...]
    #: The task's own line, and the first line behind everything indented below it.
    start: int
    end: int


class Cards(dict[str, Card]):
    """The cards by id, and what a dependency asks of the whole note."""

    def __init__(
        self,
        cards: Mapping[str, Card],
        open_marks: Mapping[str, str],
        lost: Iterable[str],
        unclear: Iterable[str],
    ) -> None:
        super().__init__(cards)
        #: The mark of every task that is not done, by its id: those of this note, and those of the
        #: other todos whose id this note does not have. Subtasks count, though no cards.
        self.open_marks = dict(open_marks)
        self.unsettled = frozenset(open_marks)
        #: The dependencies whose id no note of the vault has.
        self.lost = frozenset(lost)
        #: Those another todo may have as open: one could not be read, and neither this note nor the
        #: board's own archive has them.
        self.unclear = frozenset(unclear)


@dataclass(frozen=True)
class _Section:
    title: str
    start: int
    end: int


class Todo:
    """The lines of one note. `cards` is current after every change.

    `read_tags`: a title leaves out the tags below these, `<tag>/<name>`. `elsewhere`: every id
    in the other notes of the vault; None while one of them cannot be read, and then no
    dependency counts as lost. `open_elsewhere`: the `open_marks` of the other todos.
    `todos_unread`: one of those could not be read, so these marks may lack some. `own_archive`:
    the ids in the board's own archive, which count as done even then.
    """

    def __init__(
        self,
        text: str,
        read_tags: Sequence[str] = (),
        elsewhere: Collection[str] | None = None,
        open_elsewhere: Mapping[str, str] | None = None,
        todos_unread: bool = False,
        own_archive: Collection[str] = (),
    ) -> None:
        self._read_tags = tuple(read_tags)
        self._elsewhere = elsewhere
        self._open_elsewhere = dict(open_elsewhere or {})
        self._todos_unread = todos_unread
        self._own_archive = own_archive
        # Each line keeps its own end: a note may mix them.
        parts = _LINE_END.split(text)
        self._lines = parts[::2]
        self._ends = [*parts[1::2], ""]
        self._parse()

    @property
    def text(self) -> str:
        return "".join(line + end for line, end in zip(self._lines, self._ends, strict=True))

    def _parse(self) -> None:
        #: Every card of an id, in the note's order. More than one is a mistake of the human's.
        self._twins: dict[str, list[Card]] = {}
        self._sections: list[tuple[int, str, int]] = []
        #: The ids of every task line that has several id fields: none of them is a card.
        self.ambiguous: list[tuple[str, ...]] = []
        #: The id and line number of every task line whose id has text behind it: no card either.
        self.misplaced: list[tuple[str, int]] = []
        for number, line in _outside_code(self._lines):
            heading = _HEADING.fullmatch(line)
            if heading is not None:
                self._sections.append((len(heading[1]), heading[2], number))
                continue
            task = _TASK.fullmatch(line)
            if task is None:
                continue
            ids = _own_ids(task[4])
            if len(ids) == 1:
                card = self._card(ids[0], task[2], task[4], number)
                self._twins.setdefault(ids[0], []).append(card)
            elif ids:
                self.ambiguous.append(tuple(ids))
            self.misplaced += [(i, number + 1) for i in _misplaced_ids(task[4])]
        used = Counter(task_ids(self.text))
        others = {i: mark for i, mark in self._open_elsewhere.items() if i not in used}
        cards = {i: twins[0] for i, twins in self._twins.items()}
        wanted = {task_id for card in cards.values() for task_id in card.depends}
        unclear = wanted.difference(used, self._own_archive) if self._todos_unread else ()
        marks = others | open_marks(self.text)
        self.cards = Cards(cards, marks, self._lost(wanted), unclear)
        #: Cards whose id another task of this note carries too: nobody can tell which is meant.
        self.duplicates: set[str] = {task_id for task_id in self.cards if used[task_id] > 1}

    def _lost(self, wanted: set[str]) -> set[str]:
        if self._elsewhere is None:
            return set()
        return wanted.difference(self._elsewhere, ids_in(self.text))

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
        at = _fields_at(body)
        depends, completion = _DEPENDS.search(body, at), _COMPLETION.search(body, at)
        return Card(
            id=task_id,
            mark=mark,
            title=self._title(body[:at] + _FIELD.sub("", body[at:])),
            depends=tuple(filter(None, re.split(r"[,\s]+", depends[1]))) if depends else (),
            done_when=self._behind(words["done_when"], start + 1, end),
            dropped=self._behind(words["dropped"], start + 1, end),
            by_hand=any(
                line.strip().startswith(f"- {words['by_hand']}")
                for line in self._lines[start + 1 : end]
            ),
            completion=completion[1] if completion else None,
            priorities=tuple(_PRIORITY.findall(body, at)),
            start=start,
            end=end,
        )

    def _title(self, text: str) -> str:
        text = without_note(text)
        if self._read_tags:
            text = _below(*self._read_tags).sub(lambda tag: tag[0] if tag[1] else "", text)
        return " ".join(untagged(text).split())

    def _behind(self, prefix: str, start: int, end: int) -> str:
        """The text of the first line of a block that starts with `- <prefix>`."""
        lead = f"- {prefix}"
        rows = (line.strip() for line in self._lines[start:end])
        return next((row[len(lead) :].strip() for row in rows if row.startswith(lead)), "")

    # -- changes of one card -------------------------------------------------------

    def branch_tags(self, prefix: str) -> dict[str, tuple[str, ...]]:
        """The branches each card's tags `<prefix>/<branch>` name."""
        return {
            task_id: tuple(sorted({n for card in twins for n in self.tag_names(card, prefix)}))
            for task_id, twins in self._twins.items()
        }

    def tag_names(self, card: Card, prefix: str) -> tuple[str, ...]:
        """What the tags `<prefix>/<name>` of a card name, each once, in the line's order."""
        return tag_names(self._lines[card.start], prefix)

    def _line(self, task_id: str) -> str:
        return self._lines[self.cards[task_id].start]

    def set_mark(self, task_id: str, mark: str) -> None:
        start = self.cards[task_id].start
        self._lines[start] = _TASK.sub(lambda m: m[1] + mark + m[3] + m[4], self._lines[start])
        self._parse()

    def tag(self, task_id: str, tag: str = TAG) -> None:
        """Make `tag` the one tag of our family on the line.

        It takes the place of the first one there; without one it goes behind the text and
        before the fields. On every task with this id, like `put_lines`."""
        for card in self._twins[task_id]:
            line = self._lines[card.start]
            if any(not found[1] for found in _FAMILY.finditer(line)):
                self._lines[card.start] = _retagged(line, tag)
                continue
            first = _FIELD.search(line, _fields_at(line))
            at = first.start() if first is not None else len(line)
            tagged = f"{line[:at].rstrip()} {tag}  {line[at:].lstrip()}".rstrip()
            self._lines[card.start] = tagged
        self._parse()

    def set_note(self, task_id: str, note: str) -> None:
        """Make `note` the one note behind the task's text, before its tags and fields.

        One that stands there already is found wherever the human's typing has left it."""
        line = self._line(task_id)
        at = _fields_at(line)
        plain = without_note(line[:at]) + line[at:]
        at = _fields_at(plain)
        noted = f"{plain[:at].rstrip()} {note}{plain[at:]}" if note else plain
        if noted != line:
            self._lines[self.cards[task_id].start] = noted
            self._parse()

    def set_field(self, task_id: str, name: str, value: str) -> None:
        """Write `[name:: value]` at the end of the line, unless the field is there."""
        line = self._line(task_id)
        if f"[{name}::" not in line[_fields_at(line) :]:
            self._lines[self.cards[task_id].start] = f"{line.rstrip()}  [{name}:: {value}]"
            self._parse()

    def drop_field(self, task_id: str, name: str) -> None:
        line = self._line(task_id)
        at = _fields_at(line)
        fields = re.sub(rf"\s*\[{name}:: *[^\[\]]*\],?", "", line[at:])
        self._lines[self.cards[task_id].start] = line[:at] + fields
        self._parse()

    def put_lines(self, task_id: str, old: Sequence[str], new: Sequence[str]) -> None:
        """Replace our lines `old` below the task by `new`, right below the task's own line.

        A line is ours when its text is exactly one we wrote. Whatever else stands there,
        a line that merely starts like ours included, belongs to the human.
        """
        for twin in range(len(self._twins[task_id])):
            self._put(self._twins[task_id][twin], old, new)

    def _put(self, card: Card, old: Sequence[str], new: Sequence[str]) -> None:
        block = range(card.start + 1, card.end)
        ours = {f"- {text}" for text in (*old, *new)}
        wanted = [f"- {text}" for text in new]
        theirs = [self._lines[n].strip() for n in block]
        if [line for line in theirs if line in ours] == wanted:
            return
        child = next((self._lines[n] for n in block if self._lines[n].strip()), "\t")
        indent = child[: len(child) - len(child.lstrip())] or "\t"
        kept = [
            (self._lines[n], self._ends[n]) for n in block if self._lines[n].strip() not in ours
        ]
        end = self._end(card.start)
        rows = [(f"{indent}{line}", end) for line in wanted] + kept
        self._splice(card.start + 1, card.end, rows)

    def add_line(self, task_id: str, text: str) -> None:
        """One more line at the end of the task's block. It is not ours afterwards."""
        self._insert(self.cards[task_id].end, [f"\t- {text}"])

    # -- a card that goes to another note ---------------------------------------------

    def block(self, task_id: str) -> tuple[str, ...]:
        """The card as it stands: its line and everything indented below, without the line ends."""
        card = self.cards[task_id]
        return tuple(self._lines[card.start : card.end])

    def has_open_subtask(self, task_id: str) -> bool:
        """Whether a task below the card is neither done nor dropped."""
        found = map(_ANY_TASK.fullmatch, self.block(task_id)[1:])
        return any(task[1] not in _CLOSED for task in found if task)

    def cut(self, task_id: str) -> None:
        """Take the card out. Every other line keeps its end, the one before the card as well."""
        card = self.cards[task_id]
        del self._lines[card.start : card.end], self._ends[card.start : card.end]
        if not self._ends or self._ends[-1]:
            self._lines.append("")
            self._ends.append("")
        self._parse()

    def take_over(self, other: Todo, card: Card) -> None:
        """Put a card of another note, char for char, at the end of the section with its heading's
        name. Without one that heading comes last, on the same level. A card below no heading
        goes above the first one."""
        tail, above = self._settings(), other._above(card)
        found = [s for s in self._sections if s[2] < tail]
        start, new = -1, []
        if above is not None:
            level, name, _ = above
            # Of two with this name the one on the same level.
            named = [s for s in found if s[1].casefold() == name.casefold()]
            named.sort(key=lambda s: s[0] != level)
            start = named[0][2] if named else tail
            new = [] if named else [f"{'#' * level} {name}"]
        # Up to the next heading of any level: what stands deeper is another section.
        stop = tail if new else next((at for _, _, at in found if at > start), tail)
        at = next((n + 1 for n in range(stop - 1, -1, -1) if self._full(n)), 0)
        before = self._lines[at - 1] if at else ""
        gap = not new and (_LIST_ITEM.match(before) or before[:1].isspace())
        lines = [*([""] if at and not gap else []), *(line for name in new for line in (name, ""))]
        end = self._end(max(at - 1, 0))
        rows = [(line, end) for line in lines]
        rows += [(other._lines[n], other._ends[n] or end) for n in range(card.start, card.end)]
        rows += [("", end)] if at < len(self._lines) and self._full(at) else []
        self._splice(at, at, rows)

    def _settings(self) -> int:
        """Where the comment `%% … %%` begins that ends the note: a plugin keeps its settings there,
        and they stay last. Without one, behind the last line."""
        lines = [line.strip() for line in self._lines]
        last = next((n for n in range(len(lines) - 1, -1, -1) if lines[n]), None)
        if last is None or not lines[last].endswith("%%"):
            return len(lines)
        # A line that is `%%` alone closes; the comment opens further up.
        opens = (n for n in range(last, -1, -1) if lines[n].startswith("%%"))
        return next((n for n in opens if n < last or lines[n] != "%%"), len(lines))

    # -- the lines and their ends ----------------------------------------------------

    def _end(self, number: int) -> str:
        """The line end a line has, or the note's first one if it is the last and has none."""
        return self._ends[number] or self._ends[0] or "\n"

    def _insert(self, at: int, lines: Sequence[str]) -> None:
        """New lines before line `at`, each with the end of the line above them."""
        end = self._end(at - 1)
        self._splice(at, at, [(line, end) for line in lines])

    def _splice(self, start: int, stop: int, rows: Sequence[tuple[str, str]]) -> None:
        """Replace the lines of a range by `rows`, each a line and its end."""
        usual = self._end(0)
        self._lines[start:stop] = [line for line, _ in rows]
        self._ends[start:stop] = [end for _, end in rows]
        # Only the last line goes without an end, as the note had it.
        self._ends = [end or usual for end in self._ends[:-1]] + [""]
        self._parse()

    # -- a new card ----------------------------------------------------------------

    def _section(self, title: str) -> _Section:
        for position, (level, name, start) in enumerate(self._sections):
            if name.casefold() == title.strip().casefold():
                later = self._sections[position + 1 :]
                end = next((at for deep, _, at in later if deep <= level), len(self._lines))
                return _Section(name, start, end)
        raise TodoError(f"unknown_section: {title!r} is no heading of the todo")

    def inside(self, section: str) -> list[Card]:
        """The cards below this heading, those below its deeper headings included."""
        found = self._section(section)
        return [c for c in self.cards.values() if found.start < c.start < found.end]

    def heading(self, card: Card) -> str | None:
        """The nearest heading above a card."""
        above = self._above(card)
        return None if above is None else above[1]

    def _above(self, card: Card) -> tuple[int, str, int] | None:
        return next((s for s in reversed(self._sections) if s[2] < card.start), None)

    def next_id(self, section: str, taken: Iterable[str], prefix: str | None = None) -> str:
        """The next free id of a section. `taken`: every id in use outside this note.

        The section's own tasks name the prefix, unless the caller does.
        """
        inside = self.inside(section)
        if prefix is None:
            named = {card.id.rpartition("-")[0] for card in inside}
            if len(named) != 1 or "" in named:
                raise TodoError(f"no_id_prefix: the ids of {section!r} name no single one")
            (prefix,) = named
        numbers = [
            int(number)
            for name, _, number in (i.rpartition("-") for i in (*ids_in(self.text), *taken))
            if name == prefix and number.isdecimal()
        ]
        return f"{prefix}-{max(numbers, default=0) + 1}"

    def add(
        self,
        section: str,
        task_id: str,
        title: str,
        done_when: str,
        tag: str = TAG,
        priority: str | None = None,
    ) -> None:
        """An open task at the end of the section."""
        found = self._section(section)
        last = max(n for n in range(found.start, found.end) if n == found.start or self._full(n))
        lines = [
            f"- [ ] {title}  [id:: {task_id}]"
            + (f"  [priority:: {priority}]" if priority is not None else ""),
            f"\t- {texts()['todo']['done_when']} {done_when}",
        ]
        self._insert(last + 1, ["", *lines] if last == found.start else lines)
        # Not written above: the title may carry a tag of the family already.
        self.tag(task_id, tag)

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


def _retagged(text: str, tag: str | None) -> str:
    """`text` with `tag` in the place of the first tag of our family and without any other."""
    left = [] if tag is None else [tag]

    def put(found: re.Match[str]) -> str:
        if found[1]:
            return found[0]
        return found[2] + left.pop() if left else ""

    return _FAMILY.sub(put, text)


def untagged(text: str) -> str:
    """`text` without any tag of our family. What a code span quotes stays."""
    return _retagged(text, None)


@cache
def _below(*prefixes: str) -> re.Pattern[str]:
    """A code span, which only quotes, or a tag `<prefix>/<name>` with the space before it.

    The case of the prefix does not count, as in Obsidian."""
    any_of = "|".join(map(re.escape, prefixes))
    span = r"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)"
    return re.compile(rf"{span}|\s*(?<!\S)(?:{any_of})/([\w/-]+)", re.IGNORECASE)


def tag_names(text: str, prefix: str) -> tuple[str, ...]:
    """What the tags `<prefix>/<name>` in `text` name, each once. A code span only quotes."""
    names = (found[2].strip("/") for found in _below(prefix).finditer(text) if found[2])
    return tuple(dict.fromkeys(filter(None, names)))


def _fields_at(body: str) -> int:
    """Where the task's own fields start: the run of fields, tags and a block link that ends
    the line. What has words or a backtick behind it is quoted text, not a field."""
    at = len(body)
    while (last := _LAST.search(body, 0, at)) is not None:
        at = last.start()
    return at


def _own_ids(body: str) -> list[str]:
    """What the task's own id fields say. More than one, and nobody can tell which counts."""
    return _ID.findall(body, _fields_at(body))


def _misplaced_ids(body: str) -> list[str]:
    """The ids of a task line that has none at its end and yet names one, unquoted."""
    return [] if _own_ids(body) else _ID.findall(_QUOTED.sub(" ", body))


def _marked_ids(text: str) -> Iterator[tuple[str, str]]:
    """Mark and id of every task of a note that carries an id, subtasks included.

    A misplaced id counts too: its task is open, and its number is not free for a twin."""
    for _, line in _outside_code(_LINE_END.split(text)[::2]):
        task = _ANY_TASK.fullmatch(line)
        if task is not None:
            for task_id in _own_ids(task[2]) or _misplaced_ids(task[2]):
                yield task[1], task_id


def task_ids(text: str) -> list[str]:
    """The id of every task of a note that carries one, subtasks included."""
    return [task_id for _, task_id in _marked_ids(text)]


def open_marks(text: str) -> dict[str, str]:
    """The mark of every task of a note that is not done, by its id; the first of twins counts."""
    found: dict[str, str] = {}
    for mark, task_id in _marked_ids(text):
        if mark != _SETTLED:
            found.setdefault(task_id, mark)
    return found


def ids_in(text: str) -> list[str]:
    """Every id a note gives away, wherever it stands. Nothing else of the note leaves here."""
    return _ID.findall(text)
