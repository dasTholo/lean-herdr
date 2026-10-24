"""Evaluate an opencode v2 `permissions` array the way opencode does (spec opencode-v2, 8).

The last rule whose action and resource both match wins. `*` matches any run of
characters, `?` one character, and a pattern ending in ` *` also matches the bare
command in front of it. No rule matching at all is None: every shipped role starts
with `* * deny`, so None means a role without it.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Sequence
from functools import cache
from typing import Any

DENY_ALL = {"action": "*", "resource": "*", "effect": "deny"}
NO_EXTERNAL = {"action": "external_directory", "resource": "*", "effect": "deny"}


def _translate(pattern: str) -> str:
    return "".join(".*" if ch == "*" else "." if ch == "?" else re.escape(ch) for ch in pattern)


@cache
def _compile(pattern: str) -> re.Pattern[str]:
    if pattern.endswith(" *"):
        return re.compile(_translate(pattern[:-2]) + "(?: .*)?", re.DOTALL)
    return re.compile(_translate(pattern), re.DOTALL)


def matches(pattern: str, value: str) -> bool:
    return _compile(pattern).fullmatch(value) is not None


def effect(rules: Sequence[Mapping[str, Any]], action: str, resource: str = "*") -> str | None:
    found = None
    for rule in rules:
        if matches(rule["action"], action) and matches(rule["resource"], resource):
            found = rule["effect"]
    return found


def allows(rules: Sequence[Mapping[str, Any]], action: str, resource: str = "*") -> bool:
    return effect(rules, action, resource) == "allow"


def shell_patterns(rules: Sequence[Mapping[str, Any]]) -> list[str]:
    """Every `resource` an allow rule for `shell` names, in file order."""
    return [r["resource"] for r in rules if r["action"] == "shell" and r["effect"] == "allow"]


def keys(node: Any) -> Iterator[str]:
    """Every object key anywhere below `node`."""
    if isinstance(node, dict):
        for key, value in node.items():
            yield key
            yield from keys(value)
    elif isinstance(node, list):
        for item in node:
            yield from keys(item)
