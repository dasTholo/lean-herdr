"""The German texts of the vault's notes, and what makes an agent's text safe to stand there."""

from __future__ import annotations

import re
import tomllib
from functools import cache

from lean_herdr.workspace.templating import TEMPLATES

#: The longest text of an agent on one line of a note (spec 5.3).
TEXT_MAX = 200

#: What would build a link, an embed, a field, a tag of HTML or a code block. Replaced by a
#: look-alike rather than escaped: a backslash does not stop the Tasks plugin or Dataview.
_HARMLESS = str.maketrans({"[": "(", "]": ")", "`": "'", "<": "‹", ">": "›"})
_COLONS = re.compile(r":{2,}")
_COMMENT = re.compile(r"%{2,}")


@cache
def texts() -> dict[str, dict[str, str]]:
    """`templates/notes/de.toml`: every German text of the notes, and what the todo writes."""
    return tomllib.loads((TEMPLATES / "notes" / "de.toml").read_text(encoding="utf-8"))


def clean(text: str, limit: int = TEXT_MAX) -> str:
    """`text` on one line of at most `limit` characters that Obsidian reads as plain words."""
    line = " ".join(text.split()).translate(_HARMLESS)
    line = _COMMENT.sub("%", _COLONS.sub(":", line)).replace("://", ": //")
    return line if len(line) <= limit else line[: limit - 1].rstrip() + "…"
