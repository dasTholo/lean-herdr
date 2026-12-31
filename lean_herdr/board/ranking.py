"""Type, priority and areas of a card, as its own line names them.

Pure and read-only: no card's type, priority or area is ever changed here.
"""

from __future__ import annotations

from dataclasses import dataclass

from lean_herdr.board.config import BoardPaths
from lean_herdr.board.todo import Todo

#: What a card without a priority field has. The Tasks plugin has no word for it in a field.
NORMAL = "normal"
#: The Tasks plugin's priorities, the highest first.
PRIORITIES = ("highest", "high", "medium", NORMAL, "low", "lowest")


@dataclass(frozen=True)
class Traits:
    #: None: the card names no type, or none that can be told.
    type: str | None
    priority: str
    areas: tuple[str, ...]


def read_traits(todo: Todo, paths: BoardPaths) -> tuple[dict[str, Traits], list[str]]:
    """The traits of every card by its id, and what is wrong with them. No type is no mistake."""
    found: dict[str, Traits] = {}
    warnings: list[str] = []
    for card in todo.cards.values():
        kinds = todo.tag_names(card, paths.type_tag)
        kind = kinds[0] if len(kinds) == 1 else None
        if len(kinds) > 1:
            warnings.append(f"ambiguous_type: {card.id}: {', '.join(kinds)}")
        elif kind is not None and kind not in paths.types:
            warnings.append(f"unknown_type: {card.id}: {paths.type_tag}/{kind}")
            kind = None
        priority = card.priorities[0] if len(card.priorities) == 1 else NORMAL
        if len(card.priorities) > 1:
            warnings.append(f"ambiguous_priority: {card.id}: {', '.join(card.priorities)}")
        elif card.priorities and (priority == NORMAL or priority not in PRIORITIES):
            warnings.append(f"unknown_priority: {card.id}: {priority}")
            priority = NORMAL
        found[card.id] = Traits(kind, priority, todo.tag_names(card, paths.area_tag))
    return found, warnings
