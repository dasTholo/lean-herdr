"""A finished run in real git: a bare `origin` beside it, a worktree, and a scripted `wt`.

Everything lies in one temporary directory. `origin` is a path in it, so a push leaves
nothing but that directory changed.
"""

import subprocess
import sys
from typing import Any

from lean_herdr.orders.orderlog import state_dir
from lean_herdr.plan.land import land
from lean_herdr.plan.landcfg import LandSettings
from tests.gitrepo import SPEC, GitRepo
from tests.test_plancmd import order

BRANCH = "plan/shop"
BOTH = LandSettings(work="dev", merge=True, push=True)
RESULT = "VERDIKT: result"

#: What `wt` does as far as `plan land` can see it. `break-<verb>` beside it makes one fail, with
#: its own text behind the error,
#: `before-merge` for what happens between the last check and the merge, `after-merge` for the
#: project's post-merge hook.
WT = """#!{python}
import pathlib, subprocess, sys
here = pathlib.Path(__file__).parent
args, cwd = sys.argv[1:], None
with (here / "wt.log").open("a") as log:
    log.write(" ".join(args) + "\\n")
if args[0] == "-C":
    cwd, args = args[1], args[2:]
verb = args[1] if args[0] == "step" else args[0]
if (broken := here / f"break-{{verb}}").exists():
    sys.exit(f"{{verb}} is broken{{broken.read_text()}}")
def git(*cmd, cwd=cwd):
    return subprocess.run(["git", *cmd], cwd=cwd, check=True, capture_output=True, text=True).stdout
rows = git("worktree", "list", "--porcelain").splitlines()
if verb == "rebase":
    git("rebase", args[2])
elif verb == "merge":
    if (here / "before-merge").exists():
        subprocess.run(["sh", here / "before-merge"], check=True)
    tip = git("rev-parse", "HEAD").strip()
    git("merge", "--ff-only", tip, cwd=rows[0].split()[1])
    if (here / "after-merge").exists():
        subprocess.run(["sh", here / "after-merge"])
elif verb == "remove":
    at = rows.index(f"branch refs/heads/{{args[1]}}")
    git("worktree", "remove", rows[at - 2].split()[1])
    # Like the real one: the branch goes only once the default branch has it.
    had = ["git", "merge-base", "--is-ancestor", args[1], "main"]
    if subprocess.run(had, cwd=cwd).returncode == 0:
        git("branch", "-D", args[1])
"""

HOOK = '#!/bin/sh\nexec lean-herdr scan --push "$@"\n'


def private_word(tmp_path, word):
    """`[scan] private` of the machine's file, which `World` moved into `tmp_path`."""
    machine = tmp_path / "xdg/lean-herdr/config.toml"
    machine.parent.mkdir(parents=True, exist_ok=True)
    machine.write_text(f'[scan]\nprivate = ["{word}"]\n', encoding="utf-8")


class World(GitRepo):
    """`plan/shop` has two reviewed task commits, and its target is checked out.

    `dev`, `main` and both on origin stand together.
    """

    def __init__(self, tmp_path, monkeypatch, target="dev"):
        super().__init__(tmp_path / "repo")
        for key, value in (("user.name", "test"), ("user.email", "test@example.invalid")):
            self.git("config", key, value)
        self.origin = tmp_path / "origin.git"
        self.git("init", "-q", "--bare", "-b", "main", str(self.origin))
        self.git("branch", "dev")
        self.git("switch", "-q", target)
        self.to_origin("main", "main")
        self.to_origin("dev")
        self.git("remote", "add", "origin", str(self.origin))
        self.git("fetch", "-q", "origin")
        self.worktree = tmp_path / "repo.plan-shop"
        self.git("worktree", "add", "-q", str(self.worktree), BRANCH)

        self.bin = tmp_path / "bin"
        self.script(self.bin / "wt", WT.format(python=sys.executable))
        self.script(
            self.bin / "lean-herdr",
            f'#!/bin/sh\nexec "{sys.executable}" -m lean_herdr.cli "$@"\n',
        )
        self.hook = self.root / ".git" / "hooks" / "pre-push"
        self.script(self.hook, HOOK)
        monkeypatch.setenv("PATH", str(self.bin), prepend=":")
        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))

        self.orders = state_dir(self.root)
        self.closed = []
        self.close_answer = {"ok": True, "closed": []}
        order(self.orders, "o-1", "plan", spec=SPEC, done=self.tip(), target=target)
        order(self.orders, "o-2", "plan-review", done=self.tip(), message=RESULT)
        for number in ("1", "2"):
            head = self.work(f"app/{number}.py", f"task = {number}\n")
            order(self.orders, f"o-{number}a", "implement", task=number, done=head)
            order(self.orders, f"o-{number}b", "review", task=number, done=head, message=RESULT)
        self.review("o-3")

    def script(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        path.chmod(0o755)

    def to_origin(self, name, branch="dev"):
        """What stands under `name` becomes origin's `branch`, without a push."""
        refs = f"+{name}:refs/heads/{branch}"
        self.git("-C", str(self.origin), "fetch", "-q", str(self.root), refs)

    def tip(self, name=BRANCH):
        return self.git("rev-parse", name)

    def on_origin(self, name="dev"):
        return self.git("-C", str(self.origin), "rev-parse", name)

    def work(self, path, text):
        """One commit on the plan branch, in its worktree."""
        target = self.worktree / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        self.git("-C", str(self.worktree), "add", "-A")
        self.git("-C", str(self.worktree), "commit", "-q", "-m", f"work on {path}")
        return self.tip()

    def on_target(self, path, text):
        self.write(path, text)
        return self.commit()

    def review(self, task_id, *, start=None):
        """The review of the whole branch says `result` on what stands there now."""
        tip = self.tip()
        order(
            self.orders, task_id, "review",
            task="branch", start=start or tip, done=tip, message=RESULT,
        )  # fmt: skip

    def close(self, branch):
        self.closed.append(branch)
        return self.close_answer

    def __call__(self, cmd, **kwargs):
        if cmd[0] != "wt":
            return super().__call__(cmd, **kwargs)
        options: Any = {**kwargs, "check": False}
        return subprocess.run(cmd, **options)  # noqa: PLW1510

    def land(self, cfg=BOTH, **more):
        return land(
            self.root, "shop", cfg, {},
            orders_dir=self.orders, close=self.close, runner=self, **more,
        )  # fmt: skip

    def verbs(self):
        """What `wt` was called for, without the worktree's path."""
        log = self.bin / "wt.log"
        lines = log.read_text().splitlines() if log.exists() else []
        return [line.replace(f"-C {self.worktree} ", "") for line in lines]
