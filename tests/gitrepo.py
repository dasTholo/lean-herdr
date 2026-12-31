"""A real git repository under a temporary directory, with a plan branch. lean-md is replaced."""

import json
import os
import subprocess
from pathlib import Path

from lean_herdr.plan.plan import BRANCH_FILES
from tests.doubles import Completed
from tests.test_plancmd import BROKEN, CLEAN, PLAN_FILE

SPEC = "docs/specs/shop-design.md"

#: No setting of this machine, and none of the hook the tests may run in: `GIT_DIR` would
#: point every call at the repository whose commit started them.
ENV = {
    **{key: value for key, value in os.environ.items() if not key.startswith("GIT_")},
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
}


class GitRepo:
    """`root` on `main` with the spec and the tooling; `plan/shop` carries the plan `clean`."""

    def __init__(self, root: Path, *, tasks: str = "[b-1]") -> None:
        self.root = root
        root.mkdir(parents=True, exist_ok=True)
        self.git("init", "-q", "-b", "main")
        self.write(SPEC, f"---\ntasks: {tasks}\n---\n# Shop\n")
        for path in BRANCH_FILES:
            self.write(path, "tooling\n")
        self.commit()
        self.git("switch", "-q", "-c", "plan/shop")
        self.write(PLAN_FILE, "clean")
        self.commit()
        self.git("switch", "-q", "main")

    def git(self, *args: str) -> str:
        who = ("-c", "user.name=test", "-c", "user.email=test@example.invalid")
        proc = subprocess.run(
            ["git", *who, *args],
            cwd=self.root,
            env=ENV,
            check=True,
            capture_output=True,
            text=True,
        )
        return proc.stdout.strip()

    def write(self, path: str, text: str) -> None:
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def commit(self) -> str:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "test")
        return self.git("rev-parse", "HEAD")

    def on_branch(self, path: str, text: str | None) -> str:
        """`path` with `text` as a new commit on `plan/shop`; None deletes the file."""
        self.git("switch", "-q", "plan/shop")
        if text is None:
            (self.root / path).unlink()
        else:
            self.write(path, text)
        head = self.commit()
        self.git("switch", "-q", "main")
        return head

    def __call__(self, cmd, **kwargs):
        """`subprocess.run` for the code under test: git is real, lean-md is not."""
        if cmd[:2] == ["lean-md", "render"]:
            return Completed(stdout="rendered\n")
        if cmd[0] == "lean-md":
            data = BROKEN if kwargs["input"] == "broken" else CLEAN
            return Completed(stdout=json.dumps(data))
        assert cmd[0] == "git", cmd
        # Every caller passes `capture_output` and `text`.
        return subprocess.run(
            cmd,
            cwd=kwargs.get("cwd"),
            timeout=kwargs.get("timeout"),
            env=ENV,
            check=False,
            capture_output=True,
            text=True,
        )
