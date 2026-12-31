"""Type, priority and areas of a card, as its own line names them, and which card comes next.

Pure and read-only: no card's type, priority or area is ever changed here.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from lean_herdr.board.columns import DONE, DROPPED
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
    #: In lower case: two spellings are one area.
    areas: tuple[str, ...]


def no_type(name: str, types: Sequence[str]) -> str:
    """The refusal of a type the board does not have."""
    return f"unknown_type: {name!r} is none of {', '.join(types)}"


def no_priority(name: str) -> str:
    """The refusal of a priority nobody knows."""
    return f"unknown_priority: {name!r} is none of {', '.join(PRIORITIES)}"


def own_types(names: Iterable[str], types: Sequence[str]) -> list[str]:
    """These types as the board's table spells them, each once. One it does not have stays as it is.

    Obsidian ignores the case of a tag, so `#Typ/Bug` is the type `bug`.
    """
    own = {one.casefold(): one for one in types}
    return list({name.casefold(): own.get(name.casefold(), name) for name in names}.values())


def refusal(kind: str | None, priority: str | None, types: Sequence[str]) -> str | None:
    """What is wrong with the type and the priority a command names. None: nothing."""
    if kind is not None and kind not in types:
        return no_type(kind, types)
    if priority is not None and priority not in PRIORITIES:
        return no_priority(priority)
    return None


def read_traits(todo: Todo, paths: BoardPaths) -> tuple[dict[str, Traits], list[str]]:
    """The traits of every card by its id, and what is wrong with them. No type is no mistake."""
    found: dict[str, Traits] = {}
    warnings: list[str] = []
    for card in todo.cards.values():
        kinds = own_types(todo.tag_names(card, paths.type_tag), paths.types)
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
        # Not `casefold`, which makes `ss` of an `ß`: the name is told to the reader.
        areas = (area.lower() for area in todo.tag_names(card, paths.area_tag))
        found[card.id] = Traits(kind, priority, tuple(dict.fromkeys(areas)))
    return found, warnings


@dataclass(frozen=True)
class Rank:
    """What a card's place among the others is made of."""

    #: The highest priority of the card and of every open one that waits for it.
    priority: str
    #: How many open cards wait for it, over every step.
    holds_up: int


def read_ranks(
    todo: Todo, traits: Mapping[str, Traits], blocks_all: Mapping[str, Sequence[str]]
) -> dict[str, Rank]:
    """The rank of every card. `blocks_all`: the cards that wait for it, over every step.

    A card that is done or dropped hands nothing on. One behind it does: it waits all the same.
    """
    ranks = {}
    for task_id in todo.cards:
        held = [i for i in blocks_all[task_id] if todo.cards[i].mark not in (DONE, DROPPED)]
        wanted = [traits[i].priority for i in (task_id, *held)]
        ranks[task_id] = Rank(min(wanted, key=PRIORITIES.index), len(held))
    return ranks


def order_key(rank: Rank, traits: Traits, types: Sequence[str]) -> tuple[int, int, int]:
    """What `--ranked` sorts by. Cards that are equal in it keep the order of the todo."""
    kind = len(types) if traits.type is None else types.index(traits.type)
    return PRIORITIES.index(rank.priority), kind, -rank.holds_up
