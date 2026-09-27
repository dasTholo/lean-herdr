"""What an import drags in -- each in a fresh interpreter, because this one has imported everything."""

import subprocess
import sys

import pytest


def loaded_after(statement: str) -> set[str]:
    code = f"{statement}\nimport sys\nprint(' '.join(sorted(sys.modules)))"
    proc = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, timeout=60, check=True
    )
    return set(proc.stdout.split())


def of_the_package(modules: set[str]) -> set[str]:
    return {
        name
        for name in modules
        if name == "lean_herdr.providers" or name.startswith("lean_herdr.providers.")
    }


def test_the_store_pulls_no_other_module_of_the_package():
    """`llm.py` imports the store on the commit path, and nothing more (spec 1.3)."""
    assert of_the_package(loaded_after("import lean_herdr.providers.store")) == {
        "lean_herdr.providers",
        "lean_herdr.providers.store",
    }


@pytest.mark.parametrize(
    "module",
    [
        "lean_herdr.orders.report",
        "lean_herdr.workers.dispatch",
        "lean_herdr.workspace.workspace",
        "lean_herdr.herdrplugin.handlers",
    ],
)
def test_the_worker_path_loads_nothing_of_the_package(module):
    """`report` runs on every worker step and imports `dispatch` at module level (spec 1.3).

    `workspace` (`up`) and `handlers` (every keystroke) reach `hooks` on the call alone, too.
    """
    assert of_the_package(loaded_after(f"import {module}")) == set()


def test_llm_loads_neither_sqlite3_nor_the_package():
    """The commit path starts in every repository on this machine (spec 1.3, 13)."""
    loaded = loaded_after("import lean_herdr.llm.llm")
    assert "sqlite3" not in loaded
    assert of_the_package(loaded) == set()


def test_opencode_imports_nothing_of_the_package():
    """The dependency runs `providers -> opencode`, never back (spec 1.2 D26)."""
    assert of_the_package(loaded_after("import lean_herdr.adapters.opencode")) == set()
