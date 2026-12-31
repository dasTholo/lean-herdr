"""What `workspace check` says about the environment lean-herdr runs in.

Pure reads, like everything `check` does. A module of its own because checkcmd.py is
already past its target size.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from lean_herdr.adapters import claude
from lean_herdr.orders.orderlog import lean_ctx_data_dir
from lean_herdr.settings import (
    CLAUDE,
    SettingsError,
    claude_settings_path,
    llm_settings,
    vault_conflicts,
)


def sandbox_warning(root: Path) -> str | None:
    """A line when this process runs in a Flatpak, or keeps its data in one.

    Two environments mean two data directories and therefore two order logs. The path
    is built here and not by `orderlog.state_dir`, which creates the directory.
    """
    data = lean_ctx_data_dir()
    flatpak = os.environ.get("FLATPAK_ID", "").strip()
    if not flatpak and not data.is_relative_to(Path.home() / ".var" / "app"):
        return None
    cause = f"FLATPAK_ID={flatpak}" if flatpak else f"the data directory is {data}"
    log = data / "lean-herdr" / root.name / "orders"
    return (
        f"lean-herdr runs in a separate environment ({cause}) -- its order log is {log}, "
        "and an agent started outside of it reads and writes another one"
    )


def vault_warnings(root: Path) -> list[str]:
    """Keys the vault and the repository both set. A broken file is `_config_errors`' line."""
    try:
        return vault_conflicts(root)
    except SettingsError:
        return []


def llm_warnings(data: dict[str, Any]) -> list[str]:
    """A line when `[llm]` asks the program `claude` and there is none. `data` is valid."""
    if llm_settings(data).provider != CLAUDE or shutil.which(claude.PROGRAM) is not None:
        return []
    line = (
        f"[llm].provider is 'claude', but {claude.PROGRAM} is not on PATH -- a commit message is "
        "then the builder's subject line or the file names, and a pre-review is `skipped`. "
        "Install Claude Code, or set provider = 'openrouter'"
    )
    return [line]


#: The tools that start a shell. The hook's matcher has to name every one.
GUARDED_TOOLS = (
    "Bash",
    "Monitor",
    "mcp__lean-ctx__ctx_shell",
    "mcp__lean-ctx__shell",
    "mcp__lean-ctx__ctx_execute",
    "mcp__lean-ctx__ctx_call",
)


def _guarded(data: Any) -> bool:
    """Whether every guarded tool runs into a hook that calls `lean-herdr guard`."""
    matchers = [
        entry.get("matcher", "")
        for entry in data["hooks"]["PreToolUse"]
        if any("lean-herdr guard" in hook.get("command", "") for hook in entry["hooks"])
    ]
    return all(
        any(matcher in ("", "*") or re.search(matcher, tool) for matcher in matchers)
        for tool in GUARDED_TOOLS
    )


def guard_warnings(root: Path, kinds: Mapping[str, str]) -> list[str]:
    """A line per claude role whose shells `lean-herdr guard` does not see.

    A role without a kind counts: it may still start as claude. A missing file is
    `role_problem`'s line, not this one.
    """
    lines: list[str] = []
    for role, kind in kinds.items():
        path = claude_settings_path(root, role)
        if kind == "opencode" or not path.is_file():
            continue
        try:
            guarded = _guarded(json.loads(path.read_text(encoding="utf-8")))
        except OSError, ValueError, LookupError, TypeError, AttributeError, RecursionError:
            guarded = False
        if not guarded:
            lines.append(
                f"claude/{role}.json runs no `lean-herdr guard` before every tool that starts a "
                "shell -- only its prompt keeps this role from pushing. Copy `hooks` from "
                "claude/builder.json"
            )
    return lines
