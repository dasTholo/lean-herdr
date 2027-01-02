"""The words on a card about what it waits for, and how to find them again.

Pure: names and columns in, one line of text out. Which dependencies are open is
`columns.waiting`'s to say. The note on a card is known by its whole form alone, so what the
human writes in parentheses stays.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from functools import cache
from string import Formatter

from lean_herdr.board.texts import texts

#: How many blockers are named. The rest is a number.
NAMED_MAX = 5


def blocker_list(blockers: Sequence[tuple[str, str]]) -> str:
    """Blockers, each an id and its column, on one line."""
    words = texts()["waits"]
    # A dependency may be any text: only an id's own characters go onto the line.
    named = [
        words["blocker"].format(id=re.sub(r"[^\w-]", "?", task_id), column=column)
        for task_id, column in blockers[:NAMED_MAX]
    ]
    more = len(blockers) - NAMED_MAX
    return ", ".join(named) + (words["more"].format(count=more) if more > 0 else "")


def note(blockers: Sequence[tuple[str, str]], total: int) -> str:
    """What stands behind the title of a card with `total` dependencies. Empty: none is open."""
    if not blockers:
        return ""
    settled = total - len(blockers)
    return texts()["waits"]["note"].format(
        blockers=blocker_list(blockers), settled=settled, total=total
    )


def _shape(template: str, **parts: str) -> str:
    """A text of `de.toml` as a pattern, each `{name}` in it as the pattern given for it."""
    return "".join(
        re.escape(words) + (f"(?:{parts[name]})" if name else "")
        for words, name, _, _ in Formatter().parse(template)
    )


@cache
def _written() -> re.Pattern[str]:
    """A code span, which only quotes, or a whole note with the space before it."""
    words = texts()["waits"]
    columns = [*texts()["columns"].values(), words["missing"], words["unclear"]]
    column = "|".join([*map(re.escape, columns), r"\[.\]"])
    one = _shape(words["blocker"], id=r"[\w?-]+", column=column)
    more = _shape(words["more"], count=r"\d+")
    whole = _shape(
        words["note"], blockers=f"{one}(?:, {one})*(?:{more})?", settled=r"\d+", total=r"\d+"
    )
    return re.compile(rf"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)|\s*{whole}")


def without_note(text: str) -> str:
    """`text` without any note of ours in it."""
    return _written().sub(lambda found: found[0] if found[1] else "", text)
