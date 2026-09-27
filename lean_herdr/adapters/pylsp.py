"""`pylsp`: lean-ctx's Python language server, handed to the `ty` of this install.

lean-ctx starts a server named `pylsp` without arguments; ty needs `server`. `ty` is a
dependency of lean-herdr and sits in the scripts directory of this very interpreter --
that one, never the first `ty` on PATH, which may be another version. No import from
the rest of the package: this runs on every code navigation.
"""

from __future__ import annotations

import os
import sys
import sysconfig
from pathlib import Path


def main() -> None:
    ty = Path(sysconfig.get_path("scripts")) / "ty"
    if not ty.is_file():
        print(f"pylsp: {ty} is missing -- reinstall lean-herdr, see INSTALL.md", file=sys.stderr)
        raise SystemExit(127)
    os.execv(ty, [str(ty), "server", *sys.argv[1:]])
