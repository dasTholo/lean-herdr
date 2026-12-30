"""What `workspace check` says about the environment lean-herdr runs in.

Pure reads, like everything `check` does. A module of its own because checkcmd.py is
already past its target size.
"""

from __future__ import annotations

import os
from pathlib import Path

from lean_herdr.orders.orderlog import lean_ctx_data_dir
from lean_herdr.settings import SettingsError, vault_conflicts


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
