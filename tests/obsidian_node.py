"""Runs the Obsidian plugin with node, in the Obsidian of tests/obsidian_harness.js."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "lean_herdr" / "obsidian"
HARNESS = ROOT / "tests" / "obsidian_harness.js"


def node(tmp_path: Path, body: str) -> None:
    """`body` is JavaScript with `assert`, `obsidian`, `Terminal`, `Window` and `tmp` in reach."""
    program = shutil.which("node")
    if program is None:
        pytest.skip("node is missing -- the Obsidian plugin stays UNCHECKED in this run")
    driver = tmp_path / "driver.cjs"
    driver.write_text(
        f"""
        const assert = require("node:assert/strict");
        const fs = require("node:fs");
        const {{ obsidian, Terminal, Window }} = require({json.dumps(str(HARNESS))});
        const tmp = {json.dumps(str(tmp_path))};
        (async () => {{
        {body}
        }})().then(() => console.log("done"));
        """,
        encoding="utf-8",
    )
    done = subprocess.run(
        [program, str(driver)], capture_output=True, text=True, timeout=60, check=False
    )
    # "done" as well: a promise nobody settles ends node with 0.
    assert (done.returncode, done.stdout) == (0, "done\n"), done.stdout + done.stderr
