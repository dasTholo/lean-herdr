@lean-md
consumer: ai
crp: compact

@var test_cmd default="uv run pytest -q" desc="project test runner command"
@var lint_cmd default="uv run ruff check ." desc="project lint gate"
@import .lean-ctx/lean-md/plan-recipes /

@define py_gate(paths, count)
<!-- Python pre-commit bar: import sort, format, lint, types, index, collected count, full suite -->
1. Run: `uv run ruff check --select I --fix {{ paths }}`
2. Run: `uv run ruff format {{ paths }}`
3. Run: `uv run ruff check .` — Expected: keine Befunde.
4. Run: `uv run ruff format --check .` — Expected: keine Befunde.
5. Run: `uv run ty check` — Expected: keine Befunde.
6. Jede in dieser Task neu angelegte Datei: `git add --intent-to-add <datei>` — `tests/test_language.py` liest `git ls-files`. Keine neue Datei: Schritt entfällt.
7. Run: `uv run pytest -q --co` — Expected, letzte Zeile: `{{ count }} tests collected (12 deselected)`. Eine andere Zahl: die Differenz gegen die Testliste dieser Task erklären; unerklärt → nicht committen, BLOCKED.
8. Run: `uv run pytest -q` — Expected: PASS.
@define-end

@define copies()
<!-- Re-render this worktree's template copies and lock, retire bin/pylsp -- no warm-up, no skill refresh -->
Nicht `uv run lean-herdr workspace init --update`: Es findet seine Wurzel über `git rev-parse --git-common-dir` und schriebe aus dem Worktree in den Haupt-Checkout.

1. Die Datei `/tmp/lh-ty/lh-copies.py` anlegen (eine vorhandene überschreiben), mit dem nativen Write-Werkzeug (`ctx_patch` lehnt Pfade außerhalb des Projekts ab):

       """Re-render this worktree's template copies and lock -- no warm-up, no skill refresh."""

       import json
       from pathlib import Path

       from lean_herdr.workspace import initcmd

       initcmd._warm_opencode = lambda root, **_: False
       # No `lean-md skill install`: its refresh is not part of this change.
       initcmd._install_lean_md = lambda root, **_: {"installed": [], "error": None}
       print(json.dumps(initcmd.workspace_init(root=Path.cwd(), update=True)))

2. Run (im Root des Worktrees): `uv run python /tmp/lh-ty/lh-copies.py`
3. Expected: eine JSON-Zeile mit `"ok": true`, `"root"` = `git rev-parse --show-toplevel`,
   `"removed": [".lean-ctx/lean-herdr/bin/pylsp"]`, `"written": [".lean-ctx/lean-md/lang/python.lmd.md"]`.
   Unter `templates` kein Eintrag `edited`, `diverged` oder `unknown`. Sonst den Bericht nennen, BLOCKED.
4. Run: `git status --short -- .lean-ctx` — Expected genau:
   ` D .lean-ctx/lean-herdr/bin/pylsp`, ` M .lean-ctx/lean-herdr/templates.lock.json`,
   ` M .lean-ctx/lean-md/lang/python.lmd.md`. Weitere Zeilen → nicht committen, nennen, BLOCKED.
5. Run: `uv run pytest -q tests/test_templates.py` — Expected: PASS.
@define-end

# lean-herdr: ty als `pylsp` über den uv-Einstiegspunkt — Implementierungsplan

Spec: `docs/specs/2026-09-27-lean-herdr-ty-pylsp-design.md` v1.0 (Y1–Y8, §2–§7).
Render je Task: `lean-md render docs/lean-md/plans/2026-09-27-lean-herdr-ty-pylsp.lmd.md --phase task-N`.

**Hinweis an den Controller:** Die Plandatei wird auf `main` committet, bevor der Worktree des Plans entsteht.
Alle Tasks laufen in diesem Worktree, streng in Nummernfolge. Task 5 führt der Controller selbst aus. Dieser
Plan läuft vor dem Plan von Teil A (Spec §0).

## Goal

`uv tool install lean-herdr` bringt ein `pylsp` mit, das das mitinstallierte, gepinnte `ty` als Server startet.
`dispatch` stellt dem PATH keiner Pane mehr etwas voran, `bin/pylsp` wird als Template stillgelegt, und
`workspace check` prüft den Einstiegspunkt statt `ty` im PATH.

- **Task 1:** Einstiegspunkt `pylsp`, `ty` als Laufzeit-Abhängigkeit, `INSTALL.md` (Y1–Y4, §2, §5)
- **Task 2:** `dispatch` ohne PATH-Zeile (Y5)
- **Task 3:** Stilllegung von `bin/pylsp`: `RETIRED`, `read_lock`, `init --update/--force`, Template-Text,
  `README.md`, die Kopien dieses Repos (Y6, Y7, §3, §5)
- **Task 4:** `check`: `install_report`, `lean_md_warnings`, `_template_report` (Y8, §3, §4)
- **Task 5:** Abnahme (Controller, §7)

## Architecture

```
lean_herdr/adapters/pylsp.py        + main()                                          (Task 1)
pyproject.toml, uv.lock             ~ [project.scripts] pylsp, ty==0.0.80 → dependencies (Task 1)
lean_herdr/workers/dispatch.py      − WORKER_BIN, path_line, import shlex               (Task 2)
lean_herdr/workspace/templating.py  − LAYOUT["bin/pylsp"], EXECUTABLE; + RETIRED; ~ read_lock (Task 3)
lean_herdr/workspace/initcmd.py     − chmod in _place; + _retire; ~ workspace_init ("removed") (Task 3)
lean_herdr/templates/bin/pylsp      − (git rm)                                          (Task 3)
lean_herdr/templates/lean-md/lang/python.lmd.md ~ Zeile 9–10                             (Task 3)
.lean-ctx/…                         ~ Kopien und Lock dieses Repos über @call copies()   (Task 3)
lean_herdr/workspace/checkcmd.py    ~ install_report, lean_md_warnings, _template_report; + _retired_line (Task 4)
```

**Beim Planen geprüft (2026-09-27):**

- Stand vor dem Plan: `2059/2071 tests collected (12 deselected)`. Ziel je Task: 2062/2074, 2061/2073,
  2062/2074, 2068/2080.
- Produktionszeilen (gemessen, nicht `wc -l`): `checkcmd.py` 580, `dispatch.py` 546, `initcmd.py` 224,
  `templating.py` 137. Kein Risiko für die 800-Grenze.
- `shlex` braucht in `dispatch.py` nur die PATH-Zeile; der Import geht mit ihr. `tests/test_dispatch.py`
  braucht `shlex` weiter (Passwort-Zeile).
- `tests/test_templates.py` parametrisiert zwei Tests über `LAYOUT`, `tests/test_templating.py` einen über
  `LAYOUT` × zwei Wertesätze (`test_no_token_survives_rendering`): Task 3 sammelt dadurch vier Tests weniger. `test_this_repository_carries_its_lock` verlangt Lock-Schlüssel =
  `LAYOUT`-Ziele, deshalb laufen Template-Entfernung und `@call copies()` im selben Commit.
- Der Test-Helfer `report(...)` in `tests/test_checkcmd.py` beantwortet `which` für jeden Namen gleich. Die
  bestehenden Install-Tests prüfen mit `any(...)` oder (Symlink-Test) `lines == []`; letzterer bleibt grün,
  weil `prefix_with` künftig `bin/pylsp` und `bin/ty` anlegt und `which("pylsp")` dort in die Tool-venv zeigt.
- `@call copies()` ersetzt das `init --update` aus Spec §3 für dieses Repo: `init` findet aus dem Worktree den
  Haupt-Checkout. `lean-md skill install` ist darin abgeschaltet; die Skill-Auffrischung gehört nicht zu diesem
  Wechsel und läuft beim nächsten `init --update` des Betreibers auf `main`.
- Shell-Allowlist: kein `cat`, `sed`, `head`, `tail`, `ls`, kein `python -c`. Hilfsskripte unter `/tmp/lh-ty/`
  entstehen mit dem nativen Write-Werkzeug.

## Global Constraints

- Nur Y1–Y8. Kein anderes Verhalten ändert sich; kein Test wird abgeschwächt. Entfallen dürfen genau die Tests,
  die Spec §6 nennt.
- `ty` ist genau einmal gepinnt: `ty==0.0.80` unter `[project].dependencies`, nicht mehr in der Dev-Gruppe.
- `lean_herdr/adapters/pylsp.py` importiert nichts aus `lean_herdr`. `lean_herdr/adapters/__init__.py` bleibt 0 Bytes.
- `pylsp` startet `ty` aus `sysconfig.get_path("scripts")`, nie aus dem PATH.
- `init` ohne Flag rührt stillgelegte Einträge und Dateien nicht an. `init` löscht nie durch einen Symlink
  hindurch und nie eine Datei, deren sha256 vom Lock abweicht.
- `removed` steht in jeder `workspace_init`-Antwort, die `written` trägt (Erfolg und `init_stopped`).
- Alle Warn- und Fehlertexte wörtlich wie in Spec §2–§4.
- Ein Commit pro Task, jeder für sich grün; Tasks streng in Nummernfolge (Task 2 setzt `pylsp` aus Task 1
  voraus, Task 4 `RETIRED` aus Task 3).
- Außerhalb: der Vermerk in der A-Spec (§5.2) — Sache des Plans von A; M2 (nach Merge, Betreiber).

@phase "task-1"
## Task 1: Einstiegspunkt `pylsp` und `ty` als Laufzeit-Abhängigkeit

**Files:** Create `lean_herdr/adapters/pylsp.py`, `tests/test_pylsp.py`. Modify `pyproject.toml`, `uv.lock`
(über `uv`), `tests/test_manifest.py`, `tests/test_config_files.py`, `INSTALL.md`.

### Step 1: `tests/test_pylsp.py` (neu, verbatim)

    """`pylsp`: the entry point lean-ctx starts as its Python language server, handed to `ty server`."""

    import sys

    import pytest

    from lean_herdr.adapters import pylsp


    @pytest.fixture
    def scripts(monkeypatch, tmp_path):
        """The install's scripts directory is `tmp_path`; `os.execv` records instead of replacing us."""
        calls = []
        monkeypatch.setattr(
            pylsp.sysconfig, "get_path", lambda name: str(tmp_path) if name == "scripts" else None
        )
        monkeypatch.setattr(pylsp.os, "execv", lambda path, argv: calls.append((path, argv)))
        monkeypatch.setattr(sys, "argv", ["pylsp", "--stdio"])
        return tmp_path, calls


    def test_pylsp_becomes_the_ty_of_its_own_install(scripts):
        root, calls = scripts
        ty = root / "ty"
        ty.write_text("", encoding="utf-8")
        pylsp.main()
        assert calls == [(ty, [str(ty), "server", "--stdio"])]


    def test_without_ty_pylsp_exits_127_and_names_it(scripts, capsys):
        root, calls = scripts
        with pytest.raises(SystemExit) as stop:
            pylsp.main()
        assert stop.value.code == 127
        assert capsys.readouterr().err == (
            f"pylsp: {root / 'ty'} is missing -- reinstall lean-herdr, see INSTALL.md\n"
        )
        assert calls == []

Run: `uv run pytest -q tests/test_pylsp.py` — Expected: FAIL (`ImportError`, kein Modul `pylsp`).

### Step 2: `lean_herdr/adapters/pylsp.py` (neu, verbatim)

```python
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
```

Run: `uv run pytest -q tests/test_pylsp.py` — Expected: `2 passed`.

### Step 3: Manifest-Tests (rot)

`tests/test_manifest.py`:
- `ENTRY_POINT` wird `{"lean-herdr": "lean_herdr.cli:main", "pylsp": "lean_herdr.adapters.pylsp:main"}`.
  Kommentar darüber: „The two lines that turn this package into the `lean-herdr` an operator and every role
  prompt type, and into the `pylsp` lean-ctx starts.“
- Neu, direkt nach `test_the_entry_point_still_points_at_a_callable_main`:

```python
def test_ty_is_a_runtime_dependency_pinned_once():
    """`pylsp` starts the `ty` of its own install, so `uv tool install` has to bring it."""
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert "ty==0.0.80" in project["project"]["dependencies"]
    dev = project["dependency-groups"]["dev"]
    assert not any(dep.partition("=")[0] == "ty" for dep in dev), dev
```

Run: `uv run pytest -q tests/test_manifest.py` — Expected: FAIL in beiden Tests.

### Step 4: `pyproject.toml` und `uv.lock`

1. Run: `uv remove --dev ty`
2. Run: `uv add "ty==0.0.80"`
3. In `pyproject.toml` unter `[project.scripts]` nach `lean-herdr = …` die Zeile
   `pylsp = "lean_herdr.adapters.pylsp:main"` einfügen (`ctx_read mode=anchored` → `ctx_patch`).
4. Run: `uv sync` — Expected: ohne Fehler; `.venv/bin/ty --version` meldet `ty 0.0.80`.
5. Run: `uv run pytest -q tests/test_manifest.py` — Expected: PASS.

### Step 5: `INSTALL.md` (§ Runtime dependencies, Tabelle)

- Zeile `lean-herdr` (heute :14) wird genau:

      | `lean-herdr` (this project) | two entry points: `lean-herdr`, one binary with eight verbs (dispatch, llm, models, plan, plugin, providers, report, workspace), and `pylsp`, lean-ctx's Python language server, which starts `ty server`; `ty` comes as a dependency, no `uv tool install ty` of its own | `uv tool install --reinstall "lean-herdr @ git+file:///home/tholo/Scripts/lean-herdr@main"` — a snapshot of `main`, see [Updating](#updating). A python-lsp-server installed as a uv tool owns `pylsp` and makes this install refuse: `uv tool uninstall python-lsp-server` first |

- Zeile `ty` (heute :18) entfällt.

`tests/test_config_files.py`, `test_install_names_every_runtime_dependency`: die Anforderung
`"uv tool install ty",` wird `"pylsp",`; der Kommentar darüber endet statt „ty serves Python workers“ auf
„pylsp serves Python workers“. Run: `uv run pytest -q tests/test_config_files.py` — Expected: PASS.

### Verify & Close

@call verify("lean_herdr/adapters/pylsp.py tests/test_pylsp.py tests/test_manifest.py tests/test_config_files.py pyproject.toml INSTALL.md")
@call py_gate("lean_herdr/adapters/pylsp.py tests/test_pylsp.py tests/test_manifest.py tests/test_config_files.py", "2062/2074")
@call commit("lean_herdr/adapters/pylsp.py tests/test_pylsp.py tests/test_manifest.py tests/test_config_files.py pyproject.toml uv.lock INSTALL.md", "feat(adapters): ship pylsp as an entry point that starts the bundled ty")
@phase-end

@phase "task-2"
## Task 2: `dispatch` ohne PATH-Zeile

**Files:** Modify `lean_herdr/workers/dispatch.py`, `tests/test_dispatch.py`.

### Step 1: Tests (rot)

In `tests/test_dispatch.py`:
- `test_the_worker_bin_is_exported_in_the_pane_before_the_agent_starts` ersetzen durch:

```python
def test_a_worker_bin_directory_types_no_path_line(world, tmp_path):
    """`pylsp` comes with the install now: the pane's PATH stays what its shell built."""
    h_proc, path = world
    (tmp_path / ".lean-ctx" / "lean-herdr" / "bin").mkdir(parents=True)
    path.write_text(json.dumps(registry()), encoding="utf-8")
    dispatch(
        req(),
        herdr=Herdr(runner=h_proc),
        root=tmp_path,
        registry_path=path,
        waiter=lambda *a, **kw: AGENT_ID,
    )
    assert not any(call[1:3] == ["pane", "run"] for call in h_proc.calls)
    split = h_proc.calls[[call[1:3] for call in h_proc.calls].index(["pane", "split"])]
    assert not any(arg.startswith("PATH=") for arg in split)
```

- `test_a_failed_path_export_starts_no_agent` löschen (`pane_run_failed` deckt weiter
  `test_a_failed_password_line_starts_no_server_and_no_agent`).
- `test_the_path_line_comes_first_then_the_password_then_the_server` ersetzen durch:

```python
def test_the_password_line_comes_first_then_the_server(world, opencode_server, tmp_path):
    h_proc, path = world
    (tmp_path / ".lean-ctx" / "lean-herdr" / "bin").mkdir(parents=True)
    path.write_text(json.dumps(registry()), encoding="utf-8")
    dispatch(
        oc_req(),
        herdr=Herdr(runner=h_proc),
        root=tmp_path,
        registry_path=path,
        waiter=lambda *a, **kw: AGENT_ID,
    )
    lines = pane_lines(h_proc)
    assert lines[0].startswith(f"export {PASSWORD_ENV}=")
    assert lines[1:] == [serve_line(opencode_server.port)]
    verbs = [c[1:3] for c in h_proc.calls]
    runs = [i for i, verb in enumerate(verbs) if verb == ["pane", "run"]]
    assert verbs.index(["pane", "split"]) < runs[0] and runs[-1] < verbs.index(["agent", "start"])
```

Run: `uv run pytest -q tests/test_dispatch.py -k "worker_bin_directory or password_line_comes_first"` —
Expected: FAIL (die PATH-Zeile wird noch getippt).

### Step 2: `lean_herdr/workers/dispatch.py`

- `import shlex` entfällt.
- `WORKER_BIN` samt seinem `#:`-Kommentar („A project's own binaries …“) entfällt.
- In `dispatch()` (Zweig ohne vorhandenen Agenten) entfällt der Block von `bin_dir = root / WORKER_BIN` bis zur
  `for line in (path_line, launch.setup):`-Schleife samt Kommentar. An seine Stelle:

```python
        # The password line, typed before the server starts; failing, it starts nothing.
        if launch.setup and not herdr.pane_run(pane, launch.setup):
            return _result(False, pane, None, error="pane_run_failed")
```

Run: `uv run pytest -q tests/test_dispatch.py` — Expected: PASS.
Run: `git grep -nw -e WORKER_BIN -e path_line -- lean_herdr tests` — Expected: keine Ausgabe, `[exit:1]`.

### Verify & Close

@call verify("lean_herdr/workers/dispatch.py tests/test_dispatch.py")
@call py_gate("lean_herdr/workers/dispatch.py tests/test_dispatch.py", "2061/2073")
@call commit("lean_herdr/workers/dispatch.py tests/test_dispatch.py", "refactor(dispatch): stop prepending the worker bin to a pane's PATH")
@phase-end

@phase "task-3"
## Task 3: Stilllegung von `bin/pylsp`

**Files:** Modify `lean_herdr/workspace/templating.py`, `lean_herdr/workspace/initcmd.py`,
`lean_herdr/templates/lean-md/lang/python.lmd.md`, `README.md`, `tests/test_templating.py`,
`tests/test_initcmd.py`, `tests/test_plan_templates.py`. Delete `lean_herdr/templates/bin/pylsp`. Über
`@call copies()`: `.lean-ctx/lean-herdr/bin/pylsp` (weg), `.lean-ctx/lean-herdr/templates.lock.json`,
`.lean-ctx/lean-md/lang/python.lmd.md`.

### Step 1: Tests (rot)

`tests/test_templating.py`: `RETIRED` in den Import aus `lean_herdr.workspace.templating` aufnehmen. Neu nach
`test_a_missing_lock_is_no_values_and_no_entries`:

```python
def test_the_lock_may_still_name_a_retired_template(tmp_path):
    """A project set up before `pylsp` came with the install still carries its entry."""
    assert RETIRED == {".lean-ctx/lean-herdr/bin/pylsp"}
    assert not RETIRED & set(LAYOUT.values())
    files = {".lean-ctx/lean-herdr/bin/pylsp": digest(b"x")}
    write_lock(tmp_path, values=DEFAULT_VALUES, files=files)
    assert read_lock(tmp_path)["files"] == files
```

Ein anderer fremder Schlüssel bleibt `LockError`: Das deckt der vorhandene Parameter `key-outside-layout` von
`test_a_broken_lock_is_a_lock_error_naming_its_path`.

`tests/test_initcmd.py`:
- `test_init_makes_pylsp_executable` löschen; danach `import os` entfernen, falls ungenutzt (ruff meldet es).
- Am Dateiende anfügen:

    #: The one retired template, and the wrapper init wrote there before `pylsp` came with the install.
    PYLSP = ".lean-ctx/lean-herdr/bin/pylsp"
    OLD_PYLSP = b'#!/bin/sh\nexec ty server "$@"\n'


    def plant_pylsp(repo, *, on_disk: bytes | None, locked: bytes = OLD_PYLSP) -> None:
        """An older project: the lock names the wrapper, and `on_disk` is what lies there."""
        lock = _lock(repo)
        lock["files"][PYLSP] = digest(locked)
        (repo / LOCK_PATH).write_text(json.dumps(lock), encoding="utf-8")
        if on_disk is not None:
            (repo / PYLSP).parent.mkdir(parents=True, exist_ok=True)
            (repo / PYLSP).write_bytes(on_disk)


    @pytest.mark.parametrize("flag", ["update", "force"])
    def test_a_retired_template_nobody_touched_goes_with_its_entry(monkeypatch, repo, flag):
        quiet(monkeypatch)
        workspace_init(root=repo)
        plant_pylsp(repo, on_disk=OLD_PYLSP)
        answer = workspace_init(root=repo, **{flag: True})
        assert answer["removed"] == [PYLSP]
        assert PYLSP not in answer["skipped"]
        assert not (repo / PYLSP).exists()
        assert (repo / PYLSP).parent.is_dir(), "an emptied bin/ stays"
        assert PYLSP not in _lock(repo)["files"]


    def test_an_edited_retired_template_stays_and_loses_its_entry(monkeypatch, repo):
        quiet(monkeypatch)
        workspace_init(root=repo)
        plant_pylsp(repo, on_disk=b"#!/bin/sh\nexec my-lsp\n")
        answer = workspace_init(root=repo, update=True)
        assert answer["removed"] == []
        assert PYLSP in answer["skipped"]
        assert (repo / PYLSP).read_bytes() == b"#!/bin/sh\nexec my-lsp\n"
        assert PYLSP not in _lock(repo)["files"]


    def test_without_a_flag_a_retired_template_and_its_entry_stay(monkeypatch, repo):
        quiet(monkeypatch)
        workspace_init(root=repo)
        plant_pylsp(repo, on_disk=OLD_PYLSP)
        answer = workspace_init(root=repo)
        assert answer["ok"] is True, answer
        assert answer["removed"] == []
        assert (repo / PYLSP).read_bytes() == OLD_PYLSP
        assert _lock(repo)["files"][PYLSP] == digest(OLD_PYLSP)


    def test_a_retired_template_already_gone_only_loses_its_entry(monkeypatch, repo):
        quiet(monkeypatch)
        workspace_init(root=repo)
        plant_pylsp(repo, on_disk=None)
        answer = workspace_init(root=repo, update=True)
        assert answer["removed"] == []
        assert PYLSP not in answer["skipped"]
        assert PYLSP not in _lock(repo)["files"]


    def test_a_retired_template_behind_a_symlinked_parent_is_never_deleted(
        monkeypatch, repo, tmp_path_factory
    ):
        quiet(monkeypatch)
        workspace_init(root=repo)
        outside = tmp_path_factory.mktemp("outside-bin")
        (outside / "pylsp").write_bytes(OLD_PYLSP)
        (repo / PYLSP).parent.symlink_to(outside, target_is_directory=True)
        plant_pylsp(repo, on_disk=None)
        answer = workspace_init(root=repo, update=True)
        assert PYLSP in answer["skipped"]
        assert (outside / "pylsp").read_bytes() == OLD_PYLSP
        assert PYLSP not in _lock(repo)["files"]


    def test_a_run_stopped_mid_loop_still_retires(monkeypatch, repo):
        quiet(monkeypatch)
        workspace_init(root=repo)
        plant_pylsp(repo, on_disk=OLD_PYLSP)
        blocker = repo / ".opencode" / "plugins" / "lean-ctx-policy.js"
        blocker.unlink()
        blocker.mkdir()
        answer = workspace_init(root=repo, update=True)
        assert answer["error"].startswith("init_stopped: "), answer
        assert answer["removed"] == [PYLSP]
        assert PYLSP not in _lock(repo)["files"]

Run: `uv run pytest -q tests/test_templating.py tests/test_initcmd.py -k "retire or the_lock_may_still"` —
Expected: FAIL (`RETIRED` fehlt).

### Step 2: `lean_herdr/workspace/templating.py`

- `LAYOUT`: der Eintrag `"bin/pylsp": ".lean-ctx/lean-herdr/bin/pylsp",` entfällt.
- `EXECUTABLE` samt `#:`-Kommentar entfällt. An seine Stelle:

```python
#: Targets `init` wrote once and writes no more. A lock may still name one: `read_lock`
#: accepts the entry, `init --update` and `--force` clear it (`initcmd._retire`), and
#: `check` names a file that is still there. `bin/pylsp` left when `pylsp` came with the
#: install.
RETIRED = frozenset({".lean-ctx/lean-herdr/bin/pylsp"})
```

- `read_lock`: `targets = set(LAYOUT.values())` → `targets = set(LAYOUT.values()) | RETIRED`. Im Docstring
  „or a file key outside LAYOUT“ → „or a file key neither in LAYOUT nor in RETIRED“.

### Step 3: `lean_herdr/workspace/initcmd.py`

- Import aus `lean_herdr.workspace.templating`: `EXECUTABLE` raus, `RETIRED` rein (alphabetisch nach `LOCK_PATH`).
- `_place`: die zwei Zeilen `if relative in EXECUTABLE:` / `target.chmod(0o755)` entfallen.
- Neu, direkt nach `_lay_templates`:

```python
def _retire(base: Path, files: dict[str, str]) -> tuple[list[str], list[str], dict[str, str]]:
    """Clear the retired templates the lock still names: (removed, skipped, files).

    Every such entry goes. The file goes with it only when nobody touched it since init
    wrote it: no symlink on the way or at it, and its sha256 still the lock's. Any other
    stays and is named under `skipped`, as a hand edit is everywhere else; one that is
    gone already costs nothing but its entry. An emptied directory stays -- git does
    not know it.
    """
    removed: list[str] = []
    skipped: list[str] = []
    entries = dict(files)
    for relative in sorted(RETIRED.intersection(entries)):
        locked = entries.pop(relative)
        if blocked(base, relative):
            skipped.append(relative)
            continue
        target = base / relative
        try:
            if digest(target.read_bytes()) != locked:
                skipped.append(relative)
                continue
            target.unlink()
        except FileNotFoundError:
            continue
        except OSError:
            # A directory in its place, a file nobody may delete: it stays, like an edit.
            skipped.append(relative)
            continue
        removed.append(relative)
    return removed, skipped, entries
```

- `workspace_init`, direkt nach dem Aufruf von `_lay_templates(...)` und vor `if not lock_blocked:`:

```python
    removed: list[str] = []
    if update or force:
        # Before the lock is written, after a stop mid-loop as well: a cleared entry
        # must not come back with `write_lock`.
        removed, retired, files = _retire(base, files)
        skipped += retired
```

- Beide Antworten mit `"written"` (Zweig `init_stopped` und Erfolg) bekommen nach `"skipped"` den Schlüssel
  `"removed": sorted(removed),`.
- Docstring von `workspace_init`, am Ende des Absatzes „Three modes …“ ergänzen: „`--update` and `--force` also
  clear the retired templates (`templating.RETIRED`) the lock names: an untouched file is deleted and listed
  under `removed`, any other stays under `skipped`, and both lose their entry.“

Run: `uv run pytest -q tests/test_templating.py tests/test_initcmd.py` — Expected: PASS.

### Step 4: Template, Tests der Plan-Templates, README

1. Run: `git rm lean_herdr/templates/bin/pylsp`
2. `lean_herdr/templates/lean-md/lang/python.lmd.md` Zeilen 9–10 werden:

```
- Find references and definitions with `ctx_refactor` (`references`, `definition`): lean-ctx
  starts `pylsp`, which comes with the lean-herdr install and starts `ty server`.
```

3. `tests/test_plan_templates.py`: `test_pylsp_hands_the_language_server_to_ty` und
   `test_the_checked_in_pylsp_is_executable` löschen; aus dem Import `EXECUTABLE` streichen; `import os`,
   `from pathlib import Path` und `ROOT = …` entfallen (nur dort genutzt). Modul-Docstring, erste Zeile:
   „The files a plan run renders: the plan template, the recipes, the Python pack, the briefs.“
4. `README.md`:
   - Absatz „For plan runs:“ (heute :398–402) wird:

```
- For plan runs: `.lean-ctx/lean-md/herdr-plan-template.lmd.md` and
  `.lean-ctx/lean-md/herdr-recipes.lmd.md` (the macros `route`, `lane`, `commit` and `gate`),
  `.lean-ctx/lean-md/lang/python.lmd.md` for the plan writer, and four briefs under
  `.lean-ctx/lean-herdr/briefs/`. lean-ctx's Python language server, `pylsp`, comes with the
  lean-herdr install and starts `ty server`.
```

   - „Setting up a project“ (heute :410–411): „It writes twenty-three files -- the config, five role prompts,
     five claude role settings, four briefs and `bin/pylsp` under `.lean-ctx/lean-herdr/`,“ →
     „It writes twenty-two files -- the config, five role prompts, five claude role settings and four briefs
     under `.lean-ctx/lean-herdr/`,“ (Rest des Satzes unverändert).

### Step 5: Kopien und Lock dieses Repos

@call copies()

### Verify & Close

@call verify("lean_herdr/workspace tests/test_templating.py tests/test_initcmd.py tests/test_plan_templates.py README.md .lean-ctx/lean-md/lang/python.lmd.md .lean-ctx/lean-herdr/templates.lock.json")
@call py_gate("lean_herdr/workspace tests/test_templating.py tests/test_initcmd.py tests/test_plan_templates.py", "2062/2074")
@call commit("lean_herdr/workspace lean_herdr/templates tests/test_templating.py tests/test_initcmd.py tests/test_plan_templates.py README.md .lean-ctx/lean-herdr/bin/pylsp .lean-ctx/lean-herdr/templates.lock.json .lean-ctx/lean-md/lang/python.lmd.md", "feat(templates): retire bin/pylsp -- init --update removes an untouched copy")
@phase-end

@phase "task-4"
## Task 4: `check` prüft den Einstiegspunkt

**Files:** Modify `lean_herdr/workspace/checkcmd.py`, `tests/test_checkcmd.py`, `tests/test_checkcmd_lean_md.py`,
`README.md`.

### Step 1: Tests (rot)

`tests/test_checkcmd.py`:
- Import `from lean_herdr.workspace.templating import LAYOUT, LOCK_PATH` → `…import LAYOUT, LOCK_PATH, digest`.
- `prefix_with`: nach `(prefix / "bin" / "lean-herdr").write_text(...)` zwei Zeilen, die `bin/pylsp` und
  `bin/ty` ebenso leer anlegen.
- Neu, nach `test_no_binary_on_path_is_named`:

```python
def pylsp_lines(prefix, package, found):
    """The install lines when `which` answers from `found`; `lean-herdr` is the snapshot's own."""
    paths = {"lean-herdr": prefix / "bin" / "lean-herdr", **found}
    _, lines = install_report(
        prefix=prefix,
        package=package,
        which=lambda name: None if paths.get(name) is None else str(paths[name]),
        direct_url=lambda: None,
        environ={},
    )
    return lines


def test_the_snapshots_own_pylsp_and_ty_warn_about_nothing(tmp_path):
    prefix, package = prefix_with(tmp_path)
    assert pylsp_lines(prefix, package, {"pylsp": prefix / "bin" / "pylsp"}) == []


def test_no_pylsp_on_path_is_named(tmp_path):
    prefix, package = prefix_with(tmp_path)
    assert pylsp_lines(prefix, package, {}) == [
        "pylsp is not on PATH -- lean-ctx has no Python language server; "
        "reinstall lean-herdr, see INSTALL.md"
    ]


def test_a_pylsp_outside_the_prefix_shadows_the_snapshots_ty(tmp_path):
    prefix, package = prefix_with(tmp_path)
    other = tmp_path / "tools" / "python-lsp-server" / "bin" / "pylsp"
    other.parent.mkdir(parents=True)
    other.write_text("", encoding="utf-8")
    assert pylsp_lines(prefix, package, {"pylsp": other}) == [
        f"`pylsp` on PATH resolves to {other.resolve()}, outside {prefix.resolve()} -- "
        "another language server shadows lean-herdr's ty"
    ]


def test_a_tool_venv_without_ty_is_named(tmp_path):
    prefix, package = prefix_with(tmp_path)
    (prefix / "bin" / "ty").unlink()
    assert pylsp_lines(prefix, package, {"pylsp": prefix / "bin" / "pylsp"}) == [
        f"ty is missing from {prefix.resolve() / 'bin'} -- pylsp cannot start; reinstall lean-herdr"
    ]


def test_a_dev_venv_is_not_asked_about_pylsp_or_ty(tmp_path):
    """A development venv already reads `no uv tool venv`."""
    prefix, package = prefix_with(tmp_path, receipt=False)
    (prefix / "bin" / "ty").unlink()
    lines = pylsp_lines(prefix, package, {})
    # Prefixes, not substrings: the `no uv tool venv` line names the prefix, and pytest
    # names `tmp_path` after the test.
    own = ("pylsp is not on PATH", "`pylsp` on PATH", "ty is missing")
    assert not any(line.startswith(own) for line in lines), lines
```

- Neu, nach `test_an_outdated_template_names_init_update`:

```python
#: The one retired template, and the wrapper init wrote there before `pylsp` came with the install.
PYLSP = ".lean-ctx/lean-herdr/bin/pylsp"
OLD_PYLSP = b'#!/bin/sh\nexec ty server "$@"\n'


def plant_pylsp(repo, *, locked: bytes) -> None:
    """An older project: the wrapper on disk, and a lock entry for `locked`."""
    (repo / PYLSP).parent.mkdir(parents=True, exist_ok=True)
    (repo / PYLSP).write_bytes(OLD_PYLSP)
    lock = json.loads((repo / LOCK_PATH).read_text(encoding="utf-8"))
    lock["files"][PYLSP] = digest(locked)
    (repo / LOCK_PATH).write_text(json.dumps(lock), encoding="utf-8")


def test_a_retired_template_init_still_owns_names_init_update(monkeypatch, repo, snapshot):
    initialised(monkeypatch, repo)
    monkeypatch.setattr("shutil.which", which_stub(False))
    assert not any("is retired" in w for w in workspace_check(root=repo)["warnings"])
    plant_pylsp(repo, locked=OLD_PYLSP)
    warnings = workspace_check(root=repo)["warnings"]
    assert f"{PYLSP} is retired: lean-herdr workspace init --update removes it" in warnings, warnings


def test_an_edited_retired_template_is_left_to_the_operator(monkeypatch, repo, snapshot):
    initialised(monkeypatch, repo)
    monkeypatch.setattr("shutil.which", which_stub(False))
    plant_pylsp(repo, locked=b"what init wrote back then\n")
    warnings = workspace_check(root=repo)["warnings"]
    line = f"{PYLSP} is retired and was edited or is unknown -- delete it by hand"
    assert line in warnings, warnings
```

`tests/test_checkcmd_lean_md.py`: `test_no_ty` löschen.

Run: `uv run pytest -q tests/test_checkcmd.py -k "pylsp or ty_is or retired or tool_venv_without"` —
Expected: FAIL.

### Step 2: `lean_herdr/workspace/checkcmd.py`

- Import aus `lean_herdr.workspace.templating`: `RETIRED` (nach `LOCK_PATH`) und `digest` (nach `blocked`) aufnehmen.
- `install_report`: Docstring, erster Satz → „Where this `lean-herdr` runs from, what shadows it, and whether
  its `pylsp` can start its `ty`. Pure reads.“ Vor `return install, lines`:

```python
    if tool:
        # `pylsp` comes with this install and starts the `ty` beside it; `which` is asked for
        # it as for `lean-herdr`. In a development venv the line above already said enough.
        found_lsp = which("pylsp")
        lsp = Path(found_lsp).resolve() if found_lsp else None
        if lsp is None:
            lines.append(
                "pylsp is not on PATH -- lean-ctx has no Python language server; "
                "reinstall lean-herdr, see INSTALL.md"
            )
        elif not lsp.is_relative_to(base):
            lines.append(
                f"`pylsp` on PATH resolves to {lsp}, outside {base} -- "
                "another language server shadows lean-herdr's ty"
            )
        if not (base / "bin" / "ty").is_file():
            lines.append(
                f"ty is missing from {base / 'bin'} -- pylsp cannot start; reinstall lean-herdr"
            )
```

- Neu, direkt vor `_template_report`:

```python
def _retired_line(root: Path, relative: str, locked: str | None) -> str | None:
    """A retired template still on disk: `init --update` removes it, or the operator does."""
    target = root / relative
    if not (target.is_symlink() or target.exists()):
        return None
    try:
        untouched = not blocked(root, relative) and digest(target.read_bytes()) == locked
    except OSError:
        untouched = False
    if untouched:
        return f"{relative} is retired: lean-herdr workspace init --update removes it"
    return f"{relative} is retired and was edited or is unknown -- delete it by hand"
```

- `_template_report`: die letzte Zeile `return templates, state_warnings(...) + unreadable` wird:

```python
    retired = [_retired_line(root, relative, lock["files"].get(relative)) for relative in sorted(RETIRED)]
    lines = state_warnings({**templates, **lock_state}) + unreadable
    return templates, lines + [line for line in retired if line is not None]
```

- `lean_md_warnings`: der Block `ty = (...)` und der Eintrag `ty,` in `checks` entfallen.

### Step 3: `README.md`

Absatz „For plan runs it also names …“ (heute :487–489): „a missing `lmd-writing-plans` stub, a missing `ty`, and
every file“ → „a missing `lmd-writing-plans` stub, and every file“. Neuer Absatz direkt danach:

    In a uv tool install it names a `pylsp` missing from PATH or resolving outside the install,
    a `ty` missing beside it, and a retired template still on disk (`bin/pylsp`).

Run: `uv run pytest -q tests/test_checkcmd.py tests/test_checkcmd_lean_md.py` — Expected: PASS.
Run: `git grep -n "ty is not on PATH" -- lean_herdr tests` — Expected: keine Ausgabe, `[exit:1]`.

### Verify & Close

@call verify("lean_herdr/workspace/checkcmd.py tests/test_checkcmd.py tests/test_checkcmd_lean_md.py README.md")
@call py_gate("lean_herdr/workspace/checkcmd.py tests/test_checkcmd.py tests/test_checkcmd_lean_md.py", "2068/2080")
@call commit("lean_herdr/workspace/checkcmd.py tests/test_checkcmd.py tests/test_checkcmd_lean_md.py README.md", "feat(check): check the pylsp entry point instead of ty on PATH")
@phase-end

@phase "task-5"
## Task 5: Abnahme (Controller)

**Files:** keine. Alles im Worktree des Plans, auf dem Stand nach Task 4. Hilfsdateien unter `/tmp/lh-ty/`
(natives Write-Werkzeug).

1. Run: `uv run pytest -q --co` — Expected, letzte Zeile: `2068/2080 tests collected (12 deselected)`.
2. Run: `uv run pytest -q`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run ty check` —
   Expected: alle grün.
3. Run: `uv run pytest -q -m integration tests/test_manifest.py -k test_the_wheel_ships_the_templates` —
   Expected: `1 passed`. Nur dieser Integrationstest: `test_plugin_link_produces_no_warning` verlinkt das echte
   Plugin des Betreibers um.
4. Run: `git grep -n "bin/pylsp\|WORKER_BIN\|EXECUTABLE\|uv tool install ty" -- ':!docs'` — Expected: nur
   `lean_herdr/workspace/templating.py` (`RETIRED` und sein Kommentar), `INSTALL.md` (der Satz „no `uv tool
   install ty` of its own“) und die Tests, die den Eintrag pflanzen (`tests/test_templating.py`,
   `tests/test_initcmd.py`, `tests/test_checkcmd.py`: `PYLSP = …` bzw. `RETIRED == {…}`).
5. **M1, frische Installation ohne System-`ty`:**
   Run (im Root des Worktrees, `ctx_shell` mit
   `env={"UV_TOOL_DIR": "/tmp/lh-ty/tools", "UV_TOOL_BIN_DIR": "/tmp/lh-ty/bin"}`): `uv tool install --reinstall .`
   Run: `/tmp/lh-ty/tools/lean-herdr/bin/ty --version` — Expected: `ty 0.0.80`.
   Die Datei `/tmp/lh-ty/lh-lsp.py` anlegen:

       """lh-lsp.py PYLSP -- send one LSP `initialize` to PYLSP, print what came back."""

       import json
       import subprocess
       import sys

       params = {"processId": None, "rootUri": None, "capabilities": {}}
       body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": params}).encode()
       proc = subprocess.Popen([sys.argv[1]], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
       proc.stdin.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
       proc.stdin.flush()
       answer = {}
       while answer.get("id") != 1:  # ty may log (window/logMessage) before it answers
           length = 0
           while line := proc.stdout.readline().strip():
               name, _, value = line.partition(b":")
               if name.lower() == b"content-length":
                   length = int(value)
           answer = json.loads(proc.stdout.read(length))
       proc.kill()
       result = answer.get("result", {})
       print(json.dumps(result.get("serverInfo")), "capabilities" in result)

   Run (`timeout_ms=30000`): `uv run python /tmp/lh-ty/lh-lsp.py /tmp/lh-ty/bin/pylsp` — Expected: Zeile endet
   auf `True`; `serverInfo`, falls vorhanden, nennt `ty`.
6. **Keine Warnung aus §3/§4 in diesem Repo.** Die Datei `/tmp/lh-ty/lh-check.py` anlegen:

       """The warnings of `workspace check` for THIS worktree that name pylsp, ty or a retired template."""

       import json
       import re
       from pathlib import Path

       from lean_herdr.workspace.checkcmd import workspace_check

       found = workspace_check(root=Path.cwd())["warnings"]
       print(json.dumps([w for w in found if re.search(r"pylsp|\bty\b|retired", w)]))

   Run: `uv run python /tmp/lh-ty/lh-check.py` — Expected: `[]`. (Aus der Entwicklungs-venv laufen die
   Prüfungen aus §4 nicht; sie deckt M2.)
7. Übergabe an den Betreiber, nach Merge (M2, Spec §7): `uv tool install --reinstall "lean-herdr @ git+file:///home/tholo/Scripts/lean-herdr@main"`,
   dann `lean-ctx doctor` (unter „LSP“ für Python `~/.local/bin/pylsp`), `lean-herdr workspace check` ohne
   Warnung zu `pylsp`/`ty`, und in einer ohne `PATH=…` gestarteten Session liefert `ctx_refactor references`
   Fundstellen.
@phase-end
