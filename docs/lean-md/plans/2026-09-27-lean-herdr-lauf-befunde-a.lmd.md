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
7. Run: `uv run pytest -q --co` — Expected, letzte Zeile: `{{ count }}`. Eine andere Zahl: die Differenz gegen die Testliste dieser Task erklären; unerklärt → nicht committen, BLOCKED.
8. Run: `uv run pytest -q` — Expected: PASS.
@define-end

@define loc(names)
<!-- Measure production LOC (physical minus blank, comment and docstring lines) of lean_herdr modules -->
Die Datei `/tmp/lh-a/lh-loc.py` anlegen (eine vorhandene überschreiben), mit dem nativen Write-Werkzeug
(`ctx_patch` lehnt Pfade außerhalb des Projekts ab; `python -c` und Heredocs lässt die Shell-Allowlist nicht durch):

    import ast
    import io
    import sys
    import tokenize
    from pathlib import Path


    def prod_loc(path):
        src = Path(path).read_text()
        doc = set()
        for node in ast.walk(ast.parse(src)):
            if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
                first = node.body[0]
                if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                    doc.update(range(first.lineno, first.end_lineno + 1))
        code = set()
        for tok in tokenize.generate_tokens(io.StringIO(src).readline):
            if tok.type in (tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT, tokenize.ENDMARKER):
                continue
            code.update(range(tok.start[0], tok.end[0] + 1))
        return len(code - doc)


    total = 0
    for name in sys.argv[1:]:
        count = prod_loc(f"lean_herdr/{name}.py")
        total += count
        print(name, count)
    print("sum", total)

Run (im Root des Worktrees): `uv run python /tmp/lh-a/lh-loc.py {{ names }}`

Expected: jede Zahl ≤ 800; im Bericht nennen (die letzte Zeile ist die Summe).
@define-end

@define copies()
<!-- Re-render this worktree's template copies and lock -- no warm-up, no skill refresh -->
Nicht `uv run lean-herdr workspace init --update`: Es findet seine Wurzel über `git rev-parse --git-common-dir`
und schriebe aus dem Worktree in den Haupt-Checkout.

1. Die Datei `/tmp/lh-a/lh-copies.py` anlegen (eine vorhandene überschreiben), mit dem nativen Write-Werkzeug:

       """Re-render this worktree's template copies and lock -- no warm-up, no skill refresh."""

       import json
       from pathlib import Path

       from lean_herdr.workspace import initcmd

       initcmd._warm_opencode = lambda root, **_: False
       # No `lean-md skill install`: its refresh is not part of this change.
       initcmd._install_lean_md = lambda root, **_: {"installed": [], "error": None}
       print(json.dumps(initcmd.workspace_init(root=Path.cwd(), update=True)))

2. Run (im Root des Worktrees): `uv run python /tmp/lh-a/lh-copies.py`
3. Expected: eine JSON-Zeile mit `"ok": true`, `"root"` = `git rev-parse --show-toplevel`, `"removed": []`,
   `written` genau (Reihenfolge egal) `.lean-ctx/lean-herdr/config.toml`,
   `.lean-ctx/lean-herdr/roles/orchestrator.md`, `opencode.jsonc`. Unter `templates` kein Eintrag `edited`,
   `diverged` oder `unknown`. Sonst den Bericht nennen, BLOCKED.
4. Run: `git status --short -- .lean-ctx opencode.jsonc` — Expected genau (Reihenfolge egal):
   ` M .lean-ctx/lean-herdr/config.toml`, ` M .lean-ctx/lean-herdr/roles/orchestrator.md`,
   ` M .lean-ctx/lean-herdr/templates.lock.json`, ` M opencode.jsonc`. Weitere Zeilen → nicht committen,
   nennen, BLOCKED.
5. Run: `uv run pytest -q tests/test_templates.py` — Expected: PASS.
@define-end

# lean-herdr: Befunde des FastAPI-Laufs, Teil A — ein Workspace pro Lauf, Lebensdauer der Worker — Implementierungsplan

Spec: `docs/specs/2026-09-27-lean-herdr-lauf-befunde-a-design.md` v1.1 (A1–A8, A10, A11; A9 entfällt).
Render je Task: `lean-md render docs/lean-md/plans/2026-09-27-lean-herdr-lauf-befunde-a.lmd.md --phase task-N`.

**Hinweis an den Controller:** Die Plandatei wird auf `main` committet, bevor der Worktree des Plans entsteht.
Tasks 1–7 laufen in diesem Worktree, streng in Nummernfolge. Task 7 führt der Controller selbst aus: Sie startet
einen echten herdr-Workspace (Integrationstest) und gehört nicht in einen Subagenten. Task 8 führt der Controller
nach dem Merge auf `main` im Haupt-Checkout aus: Installation, `workspace init --update`, alte Workspaces schließen,
`workspace up`. Der Plan ist erst mit Task 8 fertig.

**Codeblöcke:** Ein Block mit vier Leerzeichen Einrückung statt Zaun ist verbatim ohne diese vier Leerzeichen zu
übernehmen. So steht kein Python-Dekorator (`@dataclass`, `@pytest.fixture`) am Zeilenanfang, wo lean-md ihn als
Direktive läse.

## Goal

Alle Agenten eines Laufs stehen in einem Workspace, in drei Spalten: links `orch`, in der Mitte die übrigen
Agenten, rechts die Reviewer. `dispatch --worktree` öffnet keinen Workspace pro Branch mehr, der Teardown
schließt die Panes eines Branches mit `lean-herdr dispatch close`, und `dispatch --await` meldet einen
verschwundenen Worker als `agent_gone`.

- **Task 1:** herdr-Adapter (`pane_layout/close/swap/rename`), `FakeLayout`, `workers/layout.py` Teil 1: Spalten,
  `place`, `release`, Sperre (A3–A6, §2.3–§2.5)
- **Task 2:** `build_skeleton`, `run_workspace`, `place_worker`; `anchor_pane`/`find_workspace`/`create_workspace`
  ziehen nach `layout.py`; `workspace up` und der Tastenweg bauen das Gerüst (A2, §2.2, §2.6); Integrationstest
- **Task 3:** `dispatch` landet im Workspace des Laufs, `ensure_worktree` liefert nur noch einen Pfad,
  `herdr worktree open` entfällt, `direction`/`ratio` wirken nicht mehr (A1, A10, §3.1)
- **Task 4:** `lean-herdr dispatch close --worktree <branch>` (A7, §3.3)
- **Task 5:** `agent_gone` in `await_task`, `blocked_dialog(listing=)` (A8, §4)
- **Task 6:** Templates (Teardown, Eskalation, Rechte, config.toml), `workspace check`-Warnung, README, INSTALL,
  Kopien dieses Repos (§3.4, §9, A10)
- **Task 7:** Abnahme (Controller, §10)
- **Task 8:** Nach dem Merge (Controller, Haupt-Checkout): `uv tool install --reinstall`, `workspace init --update`,
  `workspace check`, alte Projekt- und Branch-Workspaces schließen, `workspace up` baut das Gerüst (README „After an
  update“, Spec §6 „Workspace von vor dem Update“)

## Architecture

```
lean_herdr/adapters/herdr.py        + pane_layout, pane_close, pane_swap, pane_rename (T1); − worktree_open (T3)
lean_herdr/workers/layout.py        neu: column_for, locked, place, release (T1);
                                    + build_skeleton, run_workspace, place_worker, anchor_pane,
                                      find_workspace, create_workspace (T2)
tests/doubles.py                    + FakeLayout, FakeProc.layout (T1); + RUN_ORCH, run_layout (T3)
lean_herdr/adapters/worktree.py     − anchor_pane (T2); − WorktreeOpenFailed, WorktreeTarget,
                                      _open_workspace, _object; ensure_worktree → Path (T3)
lean_herdr/workspace/workspace.py   − find_workspace, create_workspace (→ layout); start_orchestrator
                                      baut das Gerüst unter der Sperre (T2)
lean_herdr/workers/dispatch.py      place_worker statt pane_split, works/workspace_cfg (T3);
                                      + close_worktree, _close_problem, CANCEL_HINT, LOG_COMMANDS += close (T4)
lean_herdr/workers/awaiting.py      + GONE_ROUNDS, _listing, agent_gone (T5)
lean_herdr/adapters/dialogs.py      blocked_dialog(listing=) (T5)
lean_herdr/workspace/checkcmd.py    + _layout_key_warnings (T6)
lean_herdr/templates/…              roles/orchestrator.md, opencode.jsonc, config.toml (T6)
README.md, INSTALL.md, Kopien       (T6)
```

**Beim Planen geprüft (2026-09-27, herdr 0.9.1):**

- Stand vor dem Plan: `2071/2083 tests collected (12 deselected)`. Ziel je Task (letzte Zeile von
  `pytest -q --co`): T1 `2093/2105 tests collected (12 deselected)`, T2 `2112/2125 tests collected (13 deselected)`,
  T3 `2113/2126 tests collected (13 deselected)`, T4 `2121/2134 tests collected (13 deselected)`,
  T5 `2128/2141 tests collected (13 deselected)`, T6 `2130/2143 tests collected (13 deselected)`.
- Produktionszeilen (gemessen, nicht `wc -l`): `dispatch.py` 541, `checkcmd.py` 608, `workspace.py` 307,
  `herdr.py` 247, `awaiting.py` 175, `worktree.py` 110, `dialogs.py` 87. `layout.py` wird etwa 200.
- herdr-CLI: `pane layout --pane <id>` (Antwort `result.layout`, PaneLayoutSnapshot: `workspace_id`, `tab_id`,
  `zoomed`, `panes[].rect{x,y,width,height}`, kein Label), `pane swap --source-pane --target-pane`,
  `pane rename <id> <label>`, `pane close <id>`, `pane split --direction right|down [--ratio]`.
  `pane list` liefert `label`, `agent list` je Agent `workspace_id` und `pane_id` (herdr-api.schema.json).
- `state_dir(root)` nennt `<data>/lean-herdr/<repo>/orders`, das beim ersten Dispatch noch fehlen kann. Die
  Sperre liegt deshalb im Zustandsverzeichnis des Repos daneben: `state_dir(root).parent / "layout.lock"`.
  `task_ids` liest nur Verzeichnisse, eine Datei dort stört nichts.
- `find_workspace` UND `create_workspace` ziehen nach `layout.py`: `run_workspace` braucht beide, und ein Import
  aus `workspace.py` schlösse den Zyklus `workspace → dispatch → layout → workspace`.
- `templates/claude/orchestrator.json` enthält kein `herdr workspace close` (nur `deny` für `herdr agent` und
  `herdr pane`): bleibt unverändert. `herdrplugin/handlers.py` braucht keine Änderung: der Tastenweg läuft durch
  `start_orchestrator`.
- `report.py` importiert `dispatch.py`: `close_worktree` faltet das Auftragsprotokoll selbst
  (`task_ids` + `read_events` + `fold`), statt `report._folded` zu importieren.
- `tests/test_dispatch_await.py`: das Fixture `herdr` listet heute `agents: []`. Nach A8 endet damit jedes
  zweirundige Warten in `agent_gone`; Task 5 listet den Worker im Fixture.
- Shell-Allowlist: kein `cat`, `sed`, `head`, `tail`, `ls`, `tr`, kein `python -c`. Hilfsskripte unter `/tmp/lh-a/`
  entstehen mit dem nativen Write-Werkzeug.

## Global Constraints

- Nur A1–A8, A10. A9 bleibt entfallen: keine Schutzzeile, keine `.pid`-Datei, kein `reap`. Nicht-Ziele (§11):
  keine Selbstheilung eines Layouts, kein Layout-Schlüssel in der Config, kein Neubau durch `orch`.
- Fehler- und Ergebnisnamen wörtlich: `layout_busy`, `layout_lock_failed: <Grund>`, `no_run_workspace`,
  `no_anchor_pane`, `pane_split_failed`, `"layout": "degraded"`, `layout_note`, `open_orders`, `agent_gone`,
  `detail`. Plan-Zusatz: `pane_close_failed`, wenn herdr ein `pane close` in `dispatch close` ablehnt.
- Kein `herdr worktree open`, kein `pane split --current`, kein `herdr workspace close` mehr in Code, Rollen-Prompt
  oder Rechten.
- Plan-Auslegungen, die der Reviewer gegen die Spec hält: Sperre unter `state_dir(root).parent`; auch das Gerüst von
  `workspace up` läuft unter der Sperre; `place` in einem fremden Layout, das nur den Pane von `orch` hat, antwortet
  `no_anchor_pane` statt `orch` zu teilen; ein nicht schließbarer Slot beim Start in einen Slot bleibt ohne
  Meldung stehen.
- Tests entfallen nur, wo Spec §8 es nennt; `anchor_pane`-Tests ziehen nach `tests/test_layout.py`. Jeder Commit,
  der einen Test entfernt, nennt ihn und das entfallene Verhalten im Body. Kein Test wird abgeschwächt.
- Keine Datei unter `lean_herdr/` über 800 Produktionszeilen.
- Ein Commit pro Task, jeder für sich grün; Tasks streng in Nummernfolge (T2 baut auf `place` aus T1, T3 auf
  `place_worker` aus T2, T4 auf `release`, T6 auf `dispatch close` aus T4).

@phase "task-1"
## Task 1: herdr-Adapter, `FakeLayout`, `workers/layout.py` Teil 1

**Files:** Modify `lean_herdr/adapters/herdr.py`, `tests/doubles.py`, `tests/test_herdr.py`.
Create `lean_herdr/workers/layout.py`, `tests/test_layout.py`.
Eingerückte Codeblöcke (vier Leerzeichen statt Zaun) sind verbatim ohne diese vier Leerzeichen zu übernehmen.

**Interfaces (Produces):**
`Herdr.pane_layout(pane: str) -> dict[str, Any] | None`, `Herdr.pane_close(pane: str) -> bool`,
`Herdr.pane_swap(source: str, target: str) -> bool`, `Herdr.pane_rename(pane: str, label: str) -> bool`;
`layout.column_for(role, works) -> "middle" | "right"`, `layout.locked(root)`, `layout.place(herdr, run, column, *, cwd, env, focus=False) -> PlaceResult`,
`layout.release(herdr, panes, *, cwd) -> ReleaseResult`, `RunWorkspace`, `PlaceResult`, `ReleaseResult`, `LayoutError`,
`ORCH_LABEL`, `LABELS`, `MIDDLE`, `RIGHT`, `LOCK_FILE`; `FakeLayout`, `FakeProc.layout`.

### Step 1: Adapter-Tests (rot)

In `tests/test_herdr.py`, direkt nach `test_worktree_open_takes_the_repo_root_as_cwd` (`tests/test_herdr.py:208`):

```python
def test_pane_layout_reads_the_snapshot_of_that_panes_tab(fake):
    snapshot = {"workspace_id": "w1", "tab_id": "w1:t1", "zoomed": False, "panes": []}
    fake.replies = {("pane", "layout"): {"result": {"type": "pane_layout", "layout": snapshot}}}
    assert h(fake).pane_layout("w1:p2") == snapshot
    assert fake.calls[0] == ["herdr", "pane", "layout", "--pane", "w1:p2"]


def test_pane_layout_without_a_snapshot_is_none(fake):
    assert h(fake).pane_layout("w1:p2") is None


def test_close_swap_and_rename_answer_with_the_exit_code(fake):
    herdr = h(fake)
    assert herdr.pane_close("w1:p2") is True
    assert herdr.pane_swap("w1:p3", "w1:p1") is True
    assert herdr.pane_rename("w1:p3", "lean-herdr: orch") is True
    assert fake.calls == [
        ["herdr", "pane", "close", "w1:p2"],
        ["herdr", "pane", "swap", "--source-pane", "w1:p3", "--target-pane", "w1:p1"],
        ["herdr", "pane", "rename", "w1:p3", "lean-herdr: orch"],
    ]
    fake.default = Completed(returncode=1, stderr="pane_not_found")
    assert herdr.pane_close("w1:p2") is False
    assert herdr.pane_swap("w1:p3", "w1:p1") is False
    assert herdr.pane_rename("w1:p3", "x") is False
```

Run: `uv run pytest -q tests/test_herdr.py -k "pane_layout or exit_code"` — Expected: FAIL (`AttributeError`).

### Step 2: Adapter (grün)

In `lean_herdr/adapters/herdr.py`, Klasse `Herdr`, direkt nach `pane_run` (`@symbol Herdr.pane_run`), verbatim:

```python
    def pane_layout(self, pane: str) -> dict[str, Any] | None:
        """`herdr pane layout --pane <PANE_ID>`: the tab of that pane as rectangles, or None.

        `result.layout` is a PaneLayoutSnapshot (herdr-api.schema.json): `workspace_id`,
        `tab_id`, `zoomed` and `panes`, each with `pane_id` and `rect` {x, y, width,
        height}. No label -- that is `pane list` (spec A, M8). A zoomed tab still reports
        the real rectangles (M9).
        """
        layout = self._result(self.run("pane", "layout", "--pane", pane), "layout")
        return layout if isinstance(layout, dict) else None

    def pane_close(self, pane: str) -> bool:
        """`herdr pane close <PANE_ID>`: True when herdr took it -- the exit code, as `pane_run`."""
        return self._run("pane", "close", pane)[1] == 0

    def pane_swap(self, source: str, target: str) -> bool:
        """`herdr pane swap --source-pane --target-pane`: both keep id, cwd and env (M3).

        herdr moves the focus onto `source`. True when herdr took it.
        """
        return self._run("pane", "swap", "--source-pane", source, "--target-pane", target)[1] == 0

    def pane_rename(self, pane: str, label: str) -> bool:
        """`herdr pane rename <PANE_ID> <LABEL>`: the label `pane list` reports (M8)."""
        return self._run("pane", "rename", pane, label)[1] == 0
```

Run: `uv run pytest -q tests/test_herdr.py` — Expected: PASS.

### Step 3: `lean_herdr/workers/layout.py` (neu, verbatim)

    """One workspace per run: `orch` left, the other agents in the middle, the reviewers right.

    The operator's layout (spec A, 2026-09-24). A pane's column comes out of its geometry,
    never out of a name: a split down changes heights only (M4), so a column is a group of
    equal `x` in `herdr pane layout`. Only the placeholders carry a label anybody reads, and
    `pane layout` reports none -- the labels come out of `pane list` (M8). Reading and
    splitting runs under one lock per repository (`locked`), so two dispatches never split
    the same pane.
    """

    from __future__ import annotations

    import contextlib
    import fcntl
    import time
    from collections.abc import Callable, Iterable, Iterator, Mapping
    from dataclasses import dataclass, field
    from pathlib import Path

    from lean_herdr.adapters.herdr import Herdr
    from lean_herdr.orders.orderlog import OrderLogError, state_dir

    #: The label of the pane `orch` runs in, and of the slot a skeleton without `orch` keeps.
    ORCH_LABEL = "lean-herdr: orch"
    MIDDLE = "middle"
    RIGHT = "right"
    #: A placeholder holds its column open while no agent runs in it (A4).
    LABELS = {MIDDLE: "lean-herdr: agents", RIGHT: "lean-herdr: reviewers"}

    #: A column's tallest pane is split in half (A4).
    HALF = 0.5

    #: Beside the `orders` directory `state_dir()` names -- the repository's own state.
    LOCK_FILE = "layout.lock"
    #: Read on every call, so a test can shorten it.
    LOCK_TIMEOUT_S = 10.0
    LOCK_INTERVAL_S = 0.1


    class LayoutError(RuntimeError):
        """`layout_busy` or `layout_lock_failed: <why>`: nothing was read or split."""


    @dataclass(frozen=True)
    class RunWorkspace:
        """Where a run's panes go.

        `anchor` is the pane the tab is read through (`pane layout` knows only `--pane`);
        `left` the pane of `orch` or its slot, None when there is neither -- the layout then
        counts as foreign (spec A 2.3).
        """

        workspace_id: str | None
        anchor: str | None
        left: str | None = None
        error: str | None = None


    @dataclass(frozen=True)
    class PlaceResult:
        """The new pane, or the error; `degraded` in a foreign layout, `note` for a placeholder
        that would not close."""

        pane: str | None
        error: str | None = None
        degraded: bool = False
        note: str | None = None


    @dataclass(frozen=True)
    class ReleaseResult:
        closed: list[str] = field(default_factory=list)
        failed: list[str] = field(default_factory=list)


    @dataclass(frozen=True)
    class _Pane:
        id: str
        x: int
        y: int
        width: int
        height: int
        label: str


    def column_for(role: str, works: Mapping[str, str]) -> str:
        """RIGHT for a role behind a work that has `review` as one of its dash-separated parts --
        `review`, `plan-review`, `review-final` (A3) -- MIDDLE for every other role."""
        parts = [work.split("-") for work, owner in works.items() if owner == role]
        return RIGHT if any("review" in part for part in parts) else MIDDLE


    @contextlib.contextmanager
    def locked(
        root: Path,
        *,
        sleep: Callable[[float], None] = time.sleep,
        now: Callable[[], float] = time.monotonic,
    ) -> Iterator[None]:
        """Hold `<repository state>/layout.lock` for one read-and-split (A6) -- or LayoutError.

        `flock`: the kernel frees it when its holder dies. No longer than LOCK_TIMEOUT_S.
        """
        try:
            handle = (state_dir(root).parent / LOCK_FILE).open("a")
        except (OrderLogError, OSError) as exc:
            raise LayoutError(f"layout_lock_failed: {exc}") from exc
        with handle:
            deadline = now() + LOCK_TIMEOUT_S
            while True:
                try:
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if now() >= deadline:
                        raise LayoutError("layout_busy") from None
                    sleep(LOCK_INTERVAL_S)
            try:
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)


    def _read(herdr: Herdr, anchor: str) -> list[_Pane]:
        """The panes of the tab `anchor` stands in: rectangles from `pane layout`, labels from
        `pane list`. Empty when herdr knows no such pane."""
        snapshot = herdr.pane_layout(anchor)
        if snapshot is None:
            return []
        workspace = str(snapshot.get("workspace_id") or "") or None
        labels = {str(p.get("pane_id")): str(p.get("label") or "") for p in herdr.pane_list(workspace)}
        panes: list[_Pane] = []
        for entry in snapshot.get("panes") or ():
            rect = entry.get("rect") if isinstance(entry, dict) else None
            if not isinstance(rect, dict) or not entry.get("pane_id"):
                continue
            pane = str(entry["pane_id"])
            panes.append(
                _Pane(
                    pane,
                    int(rect.get("x") or 0),
                    int(rect.get("y") or 0),
                    int(rect.get("width") or 0),
                    int(rect.get("height") or 0),
                    labels.get(pane, ""),
                )
            )
        return panes


    def _columns(panes: Iterable[_Pane]) -> list[list[_Pane]]:
        """Groups of equal `x`, left to right."""
        by_x: dict[int, list[_Pane]] = {}
        for pane in panes:
            by_x.setdefault(pane.x, []).append(pane)
        return [by_x[x] for x in sorted(by_x)]


    def place(
        herdr: Herdr,
        run: RunWorkspace,
        column: str,
        *,
        cwd: str | Path,
        env: dict[str, str],
        focus: bool = False,
    ) -> PlaceResult:
        """A new pane with `cwd` and `env` in `column` of the run's tab (A4, A5). Under `locked`.

        Three groups with `run.left` in the left one: a column that holds only its placeholder
        has it split down and closed; any other column has its tallest pane split down in
        half, the lower one on a tie. Anything else is a foreign layout: its largest pane is
        split -- never the pane of `orch` -- to the right when it is more than twice as wide
        as high, else down, and the result is `degraded`.
        """
        panes = _read(herdr, run.anchor) if run.anchor else []
        groups = _columns(panes)
        if len(groups) == 3 and any(p.id == run.left for p in groups[0]):
            members = groups[1] if column == MIDDLE else groups[2]
            if len(members) == 1 and members[0].label == LABELS[column]:
                holder = members[0].id
                pane = herdr.pane_split(cwd, pane=holder, direction="down", env=env, focus=focus)
                if not pane:
                    return PlaceResult(None, error="pane_split_failed")
                if herdr.pane_close(holder):
                    return PlaceResult(pane)
                return PlaceResult(pane, note=f"placeholder {holder} could not be closed")
            top = max(members, key=lambda p: (p.height, p.y))
            pane = herdr.pane_split(
                cwd, pane=top.id, direction="down", ratio=HALF, env=env, focus=focus
            )
            return PlaceResult(pane) if pane else PlaceResult(None, error="pane_split_failed")
        others = [p for p in panes if p.id != run.left]
        if not others:
            return PlaceResult(None, error="no_anchor_pane")
        big = max(others, key=lambda p: p.width * p.height)
        direction = "right" if big.width > 2 * big.height else "down"
        pane = herdr.pane_split(cwd, pane=big.id, direction=direction, env=env, focus=focus)
        return PlaceResult(pane, degraded=True) if pane else PlaceResult(None, error="pane_split_failed")


    def release(herdr: Herdr, panes: Iterable[str], *, cwd: str | Path) -> ReleaseResult:
        """Close `panes` (A4). Under `locked`.

        The last pane of the middle or the right column is first split down into a new
        placeholder with that column's label, in `cwd` -- the repository root, never the
        worktree about to go. A pane herdr no longer knows counts as closed. Without three
        groups nothing is held open.
        """
        result = ReleaseResult()
        for pane in panes:
            groups = _columns(_read(herdr, pane))
            index = next((i for i, group in enumerate(groups) if any(p.id == pane for p in group)), None)
            if index is None:
                result.closed.append(pane)
                continue
            if len(groups) == 3 and index > 0 and len(groups[index]) == 1:
                holder = herdr.pane_split(cwd, pane=pane, direction="down")
                if holder:
                    herdr.pane_rename(holder, LABELS[(MIDDLE, RIGHT)[index - 1]])
            (result.closed if herdr.pane_close(pane) else result.failed).append(pane)
        return result

### Step 4: `FakeLayout` in `tests/doubles.py`

1. Import-Block ergänzen: `from itertools import pairwise` und
   `from lean_herdr.workers.layout import LABELS, MIDDLE, ORCH_LABEL, RIGHT`.
2. Direkt nach der Klasse `Completed` (`@symbol Completed`) und vor `FakeProc` einfügen, verbatim:

    @dataclass(frozen=True)
    class _Leaf:
        pane: str


    @dataclass(frozen=True)
    class _Split:
        direction: str
        ratio: float
        first: _Leaf | _Split
        second: _Leaf | _Split


    _Node = _Leaf | _Split

    #: pane -> (x, y, width, height)
    Rect = tuple[int, int, int, int]

    #: What herdr answers for a pane it does not know: exit 1, nothing on stdout.
    UNKNOWN_PANE = Completed(returncode=1, stderr="pane_not_found")


    def _keep(size: int, ratio: float) -> int:
        """The cells the split pane keeps, rounded half up: 0.5 of 323 keeps 162, 0.6 of 162
        keeps 97, 0.5 of 81 keeps 41 (spec A, M2 and M4)."""
        return int(size * ratio + 0.5)


    def _swapped(node: _Node, pane: str, new: _Node | None) -> _Node | None:
        """`node` with the leaf of `pane` replaced by `new`; None removes it, and its sibling
        takes the parent's place -- a closed pane's space goes to its neighbour."""
        if isinstance(node, _Leaf):
            return new if node.pane == pane else node
        first = _swapped(node.first, pane, new)
        second = _swapped(node.second, pane, new)
        if first is None:
            return second
        if second is None:
            return first
        return _Split(node.direction, node.ratio, first, second)


    def _renamed(node: _Node, names: dict[str, str]) -> _Node:
        if isinstance(node, _Leaf):
            return _Leaf(names.get(node.pane, node.pane))
        return _Split(
            node.direction, node.ratio, _renamed(node.first, names), _renamed(node.second, names)
        )


    def _rects(node: _Node, x: int, y: int, width: int, height: int, out: dict[str, Rect]) -> None:
        if isinstance(node, _Leaf):
            out[node.pane] = (x, y, width, height)
            return
        if node.direction == "right":
            keep = _keep(width, node.ratio)
            _rects(node.first, x, y, keep, height, out)
            _rects(node.second, x + keep, y, width - keep, height, out)
        else:
            keep = _keep(height, node.ratio)
            _rects(node.first, x, y, width, keep, out)
            _rects(node.second, x, y + keep, width, height - keep, out)


    def _flag(args: list[str], name: str) -> str | None:
        """The value after `name` in `args`, None when it is not there."""
        return args[args.index(name) + 1] if name in args[:-1] else None


    @dataclass
    class FakeLayout:
        """herdr's panes as one split tree per tab: a layout test checks geometry, not argv.

        Hung into a FakeProc (`FakeProc(layout=...)`) it answers `pane layout | list | split |
        close | swap | rename`, `workspace list | create` and -- with `agents` set -- `agent
        list`; `FakeProc.replies` still win over it. The geometry is herdr 0.9.1's as measured
        (spec A 7): `--ratio` is the share the split pane keeps, rounded half up; a closed
        pane's space goes to its sibling; a swap trades places, and each pane keeps its id,
        cwd and env. Ids count up across workspaces and panes: `w1`, `w1:p2`, `w1:p3`, ...
        """

        width: int = 323
        height: int = 81
        #: What `agent list` answers; None leaves it to FakeProc.
        agents: list[dict[str, Any]] | None = None
        #: tab id -> (workspace id, the tab's split tree)
        tabs: dict[str, tuple[str, _Node]] = field(default_factory=dict)
        #: pane id -> workspace_id, tab_id, label, cwd, env
        panes: dict[str, dict[str, Any]] = field(default_factory=dict)
        counter: int = 0

        def _new_pane(self, workspace: str, tab: str, cwd: str, env: dict[str, str]) -> str:
            self.counter += 1
            pane = f"{workspace}:p{self.counter}"
            self.panes[pane] = {
                "workspace_id": workspace,
                "tab_id": tab,
                "label": "",
                "cwd": cwd,
                "env": env,
            }
            return pane

        def add_workspace(self, cwd: str) -> tuple[str, str]:
            """A workspace as `workspace create` makes it: one tab, one pane -- (workspace, pane)."""
            self.counter += 1
            workspace = f"w{self.counter}"
            return workspace, self.add_tab(workspace, cwd)

        def add_tab(self, workspace: str, cwd: str) -> str:
            """One more tab in `workspace`, holding one pane -- that pane."""
            count = sum(1 for owner, _tree in self.tabs.values() if owner == workspace)
            tab = f"{workspace}:t{count + 1}"
            pane = self._new_pane(workspace, tab, cwd, {})
            self.tabs[tab] = (workspace, _Leaf(pane))
            return pane

        def three_columns(self, cwd: str) -> tuple[str, str, str, str]:
            """Spec A 2.2's skeleton, built the way `build_skeleton` builds it, no agent in it:
            (workspace, orch slot, middle placeholder, right placeholder) -- in a fresh
            FakeLayout `w1`, `w1:p4`, `w1:p2`, `w1:p3`, 97 / 65 / 161 columns wide."""
            workspace, root = self.add_workspace(cwd)
            right = self.split(root, "right", 0.5, cwd, {})
            orch = self.split(root, "right", 0.6, cwd, {})
            assert right is not None and orch is not None
            self.swap(orch, root)
            self.rename(orch, ORCH_LABEL)
            self.rename(root, LABELS[MIDDLE])
            self.rename(right, LABELS[RIGHT])
            return workspace, orch, root, right

        def split(
            self, pane: str, direction: str, ratio: float, cwd: str, env: dict[str, str]
        ) -> str | None:
            info = self.panes.get(pane)
            if info is None:
                return None
            new = self._new_pane(info["workspace_id"], info["tab_id"], cwd, env)
            workspace, tree = self.tabs[info["tab_id"]]
            grown = _swapped(tree, pane, _Split(direction, ratio, _Leaf(pane), _Leaf(new)))
            assert grown is not None
            self.tabs[info["tab_id"]] = (workspace, grown)
            return new

        def close(self, pane: str) -> bool:
            info = self.panes.pop(pane, None)
            if info is None:
                return False
            workspace, tree = self.tabs[info["tab_id"]]
            rest = _swapped(tree, pane, None)
            if rest is None:
                del self.tabs[info["tab_id"]]
            else:
                self.tabs[info["tab_id"]] = (workspace, rest)
            return True

        def swap(self, source: str, target: str) -> bool:
            first, second = self.panes.get(source), self.panes.get(target)
            if first is None or second is None or first["tab_id"] != second["tab_id"]:
                return False
            workspace, tree = self.tabs[first["tab_id"]]
            self.tabs[first["tab_id"]] = (workspace, _renamed(tree, {source: target, target: source}))
            return True

        def rename(self, pane: str, label: str) -> bool:
            if pane not in self.panes:
                return False
            self.panes[pane]["label"] = label
            return True

        def rects_of(self, pane: str) -> dict[str, Rect]:
            """pane -> (x, y, width, height) for every pane in the tab of `pane`."""
            out: dict[str, Rect] = {}
            _rects(self.tabs[self.panes[pane]["tab_id"]][1], 0, 0, self.width, self.height, out)
            return out

        def handle(self, args: list[str]) -> Any:
            """The reply to `herdr <args>`, or None when this is none of the commands above."""
            verb = tuple(args[:2])
            if verb == ("agent", "list"):
                return None if self.agents is None else {"result": {"agents": list(self.agents)}}
            if verb == ("workspace", "list"):
                owners = sorted({owner for owner, _tree in self.tabs.values()})
                return {"result": {"workspaces": [{"workspace_id": w, "worktree": None} for w in owners]}}
            if verb == ("workspace", "create"):
                workspace, _pane = self.add_workspace(_flag(args, "--cwd") or "")
                return {"result": {"workspace": {"workspace_id": workspace}}}
            if verb == ("pane", "list"):
                owner = _flag(args, "--workspace")
                panes = [
                    {
                        "pane_id": pane,
                        "workspace_id": info["workspace_id"],
                        "tab_id": info["tab_id"],
                        "label": info["label"] or None,
                        "cwd": info["cwd"],
                    }
                    for pane, info in self.panes.items()
                    if owner in (None, info["workspace_id"])
                ]
                return {"result": {"panes": panes}}
            if verb == ("pane", "layout"):
                return self._layout(_flag(args, "--pane") or "")
            if verb == ("pane", "split"):
                env = dict(pair.split("=", 1) for flag, pair in pairwise(args) if flag == "--env")
                new = self.split(
                    _flag(args, "--pane") or "",
                    _flag(args, "--direction") or "right",
                    float(_flag(args, "--ratio") or 0.5),
                    _flag(args, "--cwd") or "",
                    env,
                )
                return UNKNOWN_PANE if new is None else {"result": {"pane": {"pane_id": new}}}
            if verb == ("pane", "close"):
                done = self.close(args[2])
            elif verb == ("pane", "swap"):
                done = self.swap(_flag(args, "--source-pane") or "", _flag(args, "--target-pane") or "")
            elif verb == ("pane", "rename"):
                done = self.rename(args[2], " ".join(args[3:]))
            else:
                return None
            return {"result": {"type": "ok"}} if done else UNKNOWN_PANE

        def _layout(self, pane: str) -> Any:
            info = self.panes.get(pane)
            if info is None:
                return UNKNOWN_PANE
            rects = [
                {"pane_id": p, "focused": p == pane, "rect": {"x": x, "y": y, "width": w, "height": h}}
                for p, (x, y, w, h) in self.rects_of(pane).items()
            ]
            snapshot = {
                "workspace_id": info["workspace_id"],
                "tab_id": info["tab_id"],
                "zoomed": False,
                "area": {"x": 0, "y": 0, "width": self.width, "height": self.height},
                "focused_pane_id": pane,
                "panes": rects,
                "splits": [],
            }
            return {"result": {"type": "pane_layout", "layout": snapshot}}

3. `FakeProc` (`@symbol FakeProc`): neues letztes Feld `layout: FakeLayout | None = None`. In `FakeProc.__call__`
   ersetzt nach der `for prefix, reply in self.replies.items()`-Schleife die Zeile
   `return self._completed(self.default)` durch:

```python
        if self.layout is not None:
            answer = self.layout.handle(cmd[1:])
            if answer is not None:
                return self._completed(answer)
        return self._completed(self.default)
```

   Docstring von `FakeProc` um einen Satz ergänzen: „A `layout` answers what `replies` does not name of herdr's
   layout commands (FakeLayout).“

### Step 5: `tests/test_layout.py` (neu, verbatim)

```python
"""The run's layout: three columns in one workspace (spec A 2), checked on geometry."""

import fcntl

import pytest

from lean_herdr.adapters.herdr import Herdr
from lean_herdr.orders.orderlog import OrderLogError, state_dir
from lean_herdr.settings import ROUTING_BUILTIN, work_roles
from lean_herdr.workers import layout
from lean_herdr.workers.layout import (
    LABELS,
    LOCK_FILE,
    MIDDLE,
    RIGHT,
    LayoutError,
    PlaceResult,
    ReleaseResult,
    RunWorkspace,
    column_for,
    locked,
    place,
    release,
)
from tests.doubles import Completed, FakeLayout, FakeProc, which_stub


def world(monkeypatch, fake: FakeLayout | None = None) -> tuple[Herdr, FakeProc, FakeLayout]:
    """A herdr whose layout commands a FakeLayout answers."""
    monkeypatch.setattr("lean_herdr.adapters.herdr.shutil.which", which_stub(True))
    fake = fake if fake is not None else FakeLayout()
    proc = FakeProc(layout=fake)
    return Herdr(runner=proc), proc, fake


def run_of(fake: FakeLayout) -> tuple[RunWorkspace, str, str, str]:
    """`three_columns` in /repo, as the run with `orch` in its left pane: (run, orch, middle, right)."""
    workspace, orch, middle, right = fake.three_columns("/repo")
    return RunWorkspace(workspace, anchor=orch, left=orch), orch, middle, right


# -- columns --------------------------------------------------------------------------


def test_a_review_work_goes_right_every_other_work_in_the_middle():
    works = {**ROUTING_BUILTIN, "review-final": "final-reviewer", "implement-plus": "refactorer"}
    for role in ("reviewer", "plan-reviewer", "final-reviewer"):
        assert column_for(role, works) == RIGHT, role
    for role in ("builder", "plan-writer", "refactorer", "a-role-no-work-names"):
        assert column_for(role, works) == MIDDLE, role


def test_the_projects_routing_decides_the_column():
    works = work_roles({"routing": {"review": "auditor"}})
    assert column_for("auditor", works) == RIGHT
    assert column_for("reviewer", works) == MIDDLE, "no review work names it any more"


# -- place ----------------------------------------------------------------------------


def test_the_first_agent_of_a_column_takes_its_placeholders_place(monkeypatch):
    herdr, _, fake = world(monkeypatch)
    run, _, middle, _ = run_of(fake)
    env = {"LEAN_HERDR_AGENT": "builder-feat-x"}
    placed = place(herdr, run, MIDDLE, cwd="/repo.feat-x", env=env)
    assert placed.pane is not None and placed == PlaceResult(placed.pane)
    assert middle not in fake.panes, "the placeholder is closed"
    assert fake.rects_of(placed.pane)[placed.pane] == (97, 0, 65, 81), "the whole middle column"
    assert fake.panes[placed.pane]["cwd"] == "/repo.feat-x"
    assert fake.panes[placed.pane]["env"] == env


def test_further_agents_split_the_tallest_pane_of_their_column_in_half(monkeypatch):
    herdr, proc, fake = world(monkeypatch)
    run, *_ = run_of(fake)
    first = place(herdr, run, MIDDLE, cwd="/repo", env={}).pane
    second = place(herdr, run, MIDDLE, cwd="/repo", env={}).pane
    assert first is not None and second is not None and first != second
    split = [c for c in proc.calls if c[1:3] == ["pane", "split"]][-1]
    assert split[split.index("--pane") + 1] == first
    assert split[split.index("--direction") + 1] == "down"
    assert split[split.index("--ratio") + 1] == "0.5"
    rects = fake.rects_of(first)
    assert rects[first][0] == rects[second][0] == 97


def test_three_reviewers_stack_a_quarter_a_quarter_and_a_half(monkeypatch):
    herdr, _, fake = world(monkeypatch)
    run, *_ = run_of(fake)
    panes = [str(place(herdr, run, RIGHT, cwd="/repo", env={}).pane) for _ in range(3)]
    rects = fake.rects_of(panes[0])
    stack = sorted((rects[p][1], rects[p][3]) for p in panes)
    assert [height for _y, height in stack] == [21, 20, 40]
    assert {rects[p][0] for p in panes} == {162}


def test_a_placeholder_that_will_not_close_stays_and_is_noted(monkeypatch):
    herdr, proc, fake = world(monkeypatch)
    run, _, middle, _ = run_of(fake)
    proc.replies[("pane", "close")] = Completed(returncode=1, stderr="refused")
    placed = place(herdr, run, MIDDLE, cwd="/repo", env={})
    assert placed.pane is not None and middle in fake.panes
    assert placed.note == f"placeholder {middle} could not be closed"


def test_a_failed_split_is_pane_split_failed(monkeypatch):
    herdr, proc, fake = world(monkeypatch)
    run, *_ = run_of(fake)
    proc.replies[("pane", "split")] = {}
    assert place(herdr, run, RIGHT, cwd="/repo", env={}) == PlaceResult(
        None, error="pane_split_failed"
    )


# -- a foreign layout -----------------------------------------------------------------


def test_a_foreign_layout_splits_its_largest_pane_to_the_right_when_wide(monkeypatch):
    herdr, _, fake = world(monkeypatch)
    workspace, root = fake.add_workspace("/repo")
    placed = place(herdr, RunWorkspace(workspace, anchor=root), MIDDLE, cwd="/repo", env={})
    assert placed.degraded is True and placed.pane is not None
    rects = fake.rects_of(root)
    assert rects[root][1] == rects[placed.pane][1] == 0, "323 x 81 is wide: split to the right"


def test_a_foreign_layout_splits_a_narrow_largest_pane_down(monkeypatch):
    herdr, _, fake = world(monkeypatch, FakeLayout(width=100, height=81))
    workspace, root = fake.add_workspace("/repo")
    placed = place(herdr, RunWorkspace(workspace, anchor=root), MIDDLE, cwd="/repo", env={})
    assert placed.degraded is True and placed.pane is not None
    rects = fake.rects_of(root)
    assert rects[root][0] == rects[placed.pane][0] == 0, "100 x 81 is not wide: split down"


def test_three_groups_without_orch_on_the_left_count_as_foreign(monkeypatch):
    herdr, _, fake = world(monkeypatch)
    run, orch, middle, right = run_of(fake)
    fake.swap(orch, right)
    placed = place(herdr, run, MIDDLE, cwd="/repo", env={})
    assert placed.degraded is True
    assert middle in fake.panes, "no placeholder is replaced in a foreign layout"


def test_degraded_never_splits_the_pane_of_orch(monkeypatch):
    herdr, proc, fake = world(monkeypatch)
    workspace, orch = fake.add_workspace("/repo")
    other = fake.split(orch, "right", 0.7, "/repo", {})
    run = RunWorkspace(workspace, anchor=orch, left=orch)
    placed = place(herdr, run, MIDDLE, cwd="/repo", env={})
    assert placed.degraded is True
    split = next(c for c in proc.calls if c[1:3] == ["pane", "split"])
    assert split[split.index("--pane") + 1] == other


def test_the_layout_is_read_in_the_tab_of_orch_and_a_second_tab_stays_untouched(monkeypatch):
    herdr, proc, fake = world(monkeypatch)
    run, orch, _, _ = run_of(fake)
    other = fake.add_tab(str(run.workspace_id), "/elsewhere")
    place(herdr, run, MIDDLE, cwd="/repo", env={})
    reads = [c for c in proc.calls if c[1:3] == ["pane", "layout"]]
    assert reads and all(c[c.index("--pane") + 1] == orch for c in reads)
    assert fake.rects_of(other) == {other: (0, 0, 323, 81)}


# -- release --------------------------------------------------------------------------


def test_releasing_the_last_pane_of_a_column_leaves_a_placeholder(monkeypatch):
    herdr, _, fake = world(monkeypatch)
    run, *_ = run_of(fake)
    pane = str(place(herdr, run, RIGHT, cwd="/repo.feat-x", env={}).pane)
    assert release(herdr, [pane], cwd="/repo") == ReleaseResult(closed=[pane], failed=[])
    holders = [p for p, info in fake.panes.items() if info["label"] == LABELS[RIGHT]]
    assert len(holders) == 1 and pane not in fake.panes
    assert fake.rects_of(holders[0])[holders[0]] == (162, 0, 161, 81)
    assert fake.panes[holders[0]]["cwd"] == "/repo", "never the worktree about to go"


def test_releasing_one_of_two_leaves_no_placeholder(monkeypatch):
    herdr, _, fake = world(monkeypatch)
    run, *_ = run_of(fake)
    first = str(place(herdr, run, RIGHT, cwd="/repo", env={}).pane)
    second = str(place(herdr, run, RIGHT, cwd="/repo", env={}).pane)
    release(herdr, [first], cwd="/repo")
    assert second in fake.panes
    assert not any(info["label"] == LABELS[RIGHT] for info in fake.panes.values())


def test_a_pane_herdr_no_longer_knows_counts_as_closed(monkeypatch):
    herdr, proc, fake = world(monkeypatch)
    run_of(fake)
    assert release(herdr, ["w9:p9"], cwd="/repo") == ReleaseResult(closed=["w9:p9"], failed=[])
    assert not proc.called_with("pane", "close")


def test_without_three_groups_release_leaves_no_placeholder(monkeypatch):
    herdr, _, fake = world(monkeypatch)
    _workspace, root = fake.add_workspace("/repo")
    other = str(fake.split(root, "right", 0.5, "/repo", {}))
    assert release(herdr, [other], cwd="/repo") == ReleaseResult(closed=[other], failed=[])
    assert list(fake.panes) == [root]


# -- the lock -------------------------------------------------------------------------


def test_a_held_lock_is_layout_busy(monkeypatch, tmp_path):
    monkeypatch.setattr(layout, "LOCK_TIMEOUT_S", 0.0)
    with (state_dir(tmp_path).parent / LOCK_FILE).open("a") as holder:
        fcntl.flock(holder, fcntl.LOCK_EX)
        with pytest.raises(LayoutError, match="^layout_busy$"), locked(tmp_path):
            pass


def test_a_state_dir_that_cannot_resolve_is_layout_lock_failed(monkeypatch, tmp_path):
    def mismatch(_root):
        raise OrderLogError("state_root_mismatch: /data belongs to /elsewhere")

    monkeypatch.setattr(layout, "state_dir", mismatch)
    with (
        pytest.raises(LayoutError, match="^layout_lock_failed: state_root_mismatch"),
        locked(tmp_path),
    ):
        pass


def test_the_lock_is_free_again_after_its_block(tmp_path):
    with locked(tmp_path):
        pass
    with locked(tmp_path):
        pass
```

Run: `uv run pytest -q tests/test_layout.py tests/test_herdr.py` — Expected: PASS (19 + bisherige).
Schlägt ein Geometrie-Test fehl, zuerst `FakeLayout` gegen Spec §7 (M2, M4) prüfen, dann `layout.py`.

### Verify & Close

@call verify("lean_herdr/adapters/herdr.py lean_herdr/workers/layout.py tests/doubles.py tests/test_herdr.py tests/test_layout.py")
@call py_gate("lean_herdr/adapters/herdr.py lean_herdr/workers/layout.py tests/doubles.py tests/test_herdr.py tests/test_layout.py", "2093/2105 tests collected (12 deselected)")
@call commit("lean_herdr/adapters/herdr.py lean_herdr/workers/layout.py tests/doubles.py tests/test_herdr.py tests/test_layout.py", "feat(layout): place and release panes in three columns under a per-repo lock")
@phase-end

@phase "task-2"
## Task 2: Gerüst, Workspace des Laufs, `workspace up` und Tastenweg

**Files:** Modify `lean_herdr/workers/layout.py`, `lean_herdr/workspace/workspace.py`,
`lean_herdr/adapters/worktree.py`, `lean_herdr/workers/dispatch.py` (nur ein Import), `tests/test_layout.py`,
`tests/test_workspace.py`, `tests/test_handlers.py`, `tests/test_worktree.py`.
Eingerückte Codeblöcke (vier Leerzeichen statt Zaun) sind verbatim ohne diese vier Leerzeichen zu übernehmen.

**Consumes:** `place`, `release`, `locked`, `RunWorkspace`, `FakeLayout` aus Task 1.
**Produces:** `layout.build_skeleton(herdr, workspace_id, *, cwd, env, own_root) -> SkeletonResult`,
`layout.run_workspace(herdr, root, *, settings) -> RunWorkspace`,
`layout.place_worker(herdr, root, column, *, cwd, env, settings, focus=False) -> PlaceResult`,
`layout.anchor_pane`, `layout.find_workspace`, `layout.create_workspace`, `SkeletonResult`, `SKELETON_RATIOS`.

### Step 1: Umzug (reiner Move, grün vorher und nachher)

1. `anchor_pane` (`lean_herdr/adapters/worktree.py:190-203`) nach `lean_herdr/workers/layout.py`, ans Dateiende.
   Der Docstring wird genau:
   `"""The first pane of this workspace -- the one a foreign layout is split beside (spec A 2.2), and the anchor of a workspace found without `orch` or its slot (2.6)."""`
2. `find_workspace` und `create_workspace` (`@symbol find_workspace`, `@symbol create_workspace` in
   `lean_herdr/workspace/workspace.py`) unverändert nach `layout.py`, hinter `anchor_pane`. `layout.py` importiert
   dazu `from typing import Any` und `from lean_herdr.settings import ORCHESTRATOR_AGENT, WorkspaceSettings`
   (`ORCHESTRATOR_AGENT` braucht Step 3).
3. `workspace.py`: die beiden Funktionen löschen; `from lean_herdr.adapters.worktree import anchor_pane` ersetzen durch
   `from lean_herdr.workers.layout import LayoutError, build_skeleton, create_workspace, find_workspace, locked`
   (die ersten zwei Namen gibt es erst nach Step 3 — Import erst dort setzen, bis dahin nur
   `create_workspace, find_workspace`). `WorkspaceSettings` bleibt importiert (Signatur von `start_orchestrator`).
4. `dispatch.py`: `anchor_pane` aus dem `worktree`-Import nehmen und `from lean_herdr.workers.layout import anchor_pane`
   ergänzen (Task 3 ersetzt das).
5. `tests/test_worktree.py`: `test_anchor_pane_takes_a_pane_from_the_target_workspace` und
   `test_anchor_pane_is_none_when_the_workspace_is_empty` löschen, `anchor_pane` aus dem Import nehmen; sie ziehen
   mit Step 2 nach `tests/test_layout.py`.

Run: `uv run pytest -q tests/test_workspace.py tests/test_worktree.py tests/test_dispatch.py` — Expected: PASS.

### Step 2: Tests (rot)

`tests/test_layout.py`: Import-Block erweitern um `import shutil`, `from pathlib import Path`,
`from lean_herdr.settings import WorkspaceSettings` und aus `lean_herdr.workers.layout`:
`ORCH_LABEL, SkeletonResult, anchor_pane, build_skeleton, place_worker, run_workspace`. Ans Dateiende, verbatim:

    # -- the skeleton ---------------------------------------------------------------------


    def test_the_skeleton_is_three_columns_with_orch_left(monkeypatch):
        herdr, _, fake = world(monkeypatch)
        workspace, root = fake.add_workspace("/repo")
        env = {"LEAN_CTX_ROLE": "orchestrator"}
        built = build_skeleton(herdr, workspace, cwd=Path("/repo"), env=env, own_root=True)
        assert built.pane is not None and built == SkeletonResult(built.pane)
        by_label = {fake.panes[p]["label"]: rect for p, rect in fake.rects_of(root).items()}
        assert by_label == {
            ORCH_LABEL: (0, 0, 97, 81),
            LABELS[MIDDLE]: (97, 0, 65, 81),
            LABELS[RIGHT]: (162, 0, 161, 81),
        }
        assert fake.panes[built.pane]["label"] == ORCH_LABEL
        assert fake.panes[built.pane]["env"] == env
        assert fake.panes[root]["label"] == LABELS[MIDDLE], "lean-herdr's own root shell"


    def test_a_foreign_root_pane_gets_no_label_and_is_never_closed(monkeypatch):
        herdr, _, fake = world(monkeypatch)
        workspace, root = fake.add_workspace("/repo")
        built = build_skeleton(herdr, workspace, cwd=Path("/repo"), env={}, own_root=False)
        assert fake.panes[root]["label"] == ""
        run = RunWorkspace(workspace, anchor=built.pane, left=built.pane)
        agent = str(place(herdr, run, MIDDLE, cwd="/repo", env={}).pane)
        release(herdr, [agent], cwd="/repo")
        assert root in fake.panes
        assert not any(info["label"] == LABELS[MIDDLE] for info in fake.panes.values())


    def test_a_free_slot_takes_orch_split_with_its_env_and_closed(monkeypatch):
        herdr, _, fake = world(monkeypatch)
        workspace, slot, _middle, _right = fake.three_columns("/repo")
        env = {"LEAN_CTX_ROLE": "orchestrator"}
        built = build_skeleton(herdr, workspace, cwd=Path("/repo"), env=env, own_root=False)
        assert built.pane is not None and built.degraded is False
        assert slot not in fake.panes
        assert fake.panes[built.pane]["label"] == ORCH_LABEL
        assert fake.panes[built.pane]["env"] == env
        assert fake.rects_of(built.pane)[built.pane] == (0, 0, 97, 81)


    def test_a_slot_with_an_agent_in_it_is_no_free_slot(monkeypatch):
        herdr, proc, fake = world(monkeypatch)
        workspace, slot, _middle, _right = fake.three_columns("/repo")
        proc.replies[("agent", "list")] = {"result": {"agents": [{"name": "stray", "pane_id": slot}]}}
        built = build_skeleton(herdr, workspace, cwd=Path("/repo"), env={}, own_root=False)
        assert built.degraded is True and slot in fake.panes


    def test_several_panes_without_a_slot_split_the_first_degraded(monkeypatch):
        herdr, proc, fake = world(monkeypatch)
        workspace, root = fake.add_workspace("/repo")
        fake.split(root, "right", 0.5, "/repo", {})
        built = build_skeleton(herdr, workspace, cwd=Path("/repo"), env={}, own_root=False)
        assert built.pane is not None and built.degraded is True
        split = next(c for c in proc.calls if c[1:3] == ["pane", "split"])
        assert split[split.index("--pane") + 1] == root


    def test_a_failed_swap_leaves_orch_in_the_middle_degraded(monkeypatch):
        herdr, proc, fake = world(monkeypatch)
        proc.replies[("pane", "swap")] = Completed(returncode=1, stderr="refused")
        workspace, _root = fake.add_workspace("/repo")
        built = build_skeleton(herdr, workspace, cwd=Path("/repo"), env={}, own_root=True)
        assert built.pane is not None and built.degraded is True
        assert fake.rects_of(built.pane)[built.pane][0] == 97


    def test_a_workspace_without_a_pane_is_no_anchor_pane(monkeypatch):
        herdr, proc, _ = world(monkeypatch)
        proc.replies[("pane", "list")] = {"result": {"panes": []}}
        built = build_skeleton(herdr, "w7", cwd=Path("/repo"), env={}, own_root=True)
        assert built == SkeletonResult(None, error="no_anchor_pane")


    # -- the run's workspace --------------------------------------------------------------


    def test_a_running_orch_decides_the_workspace(monkeypatch):
        herdr, proc, fake = world(monkeypatch)
        fake.add_workspace("/repo")
        workspace, orch, _middle, _right = fake.three_columns("/elsewhere")
        proc.replies[("agent", "list")] = {
            "result": {"agents": [{"name": "orch", "workspace_id": workspace, "pane_id": orch}]}
        }
        run = run_workspace(herdr, Path("/repo"), settings=WorkspaceSettings())
        assert run == RunWorkspace(workspace, anchor=orch, left=orch)


    def test_without_orch_the_workspace_of_the_root_through_its_slot(monkeypatch):
        herdr, _, fake = world(monkeypatch)
        workspace, slot, _middle, _right = fake.three_columns("/repo")
        run = run_workspace(herdr, Path("/repo"), settings=WorkspaceSettings())
        assert run == RunWorkspace(workspace, anchor=slot, left=slot)


    def test_a_workspace_of_the_root_without_a_slot_is_read_through_its_first_pane(monkeypatch):
        herdr, _, fake = world(monkeypatch)
        workspace, root = fake.add_workspace("/repo")
        run = run_workspace(herdr, Path("/repo"), settings=WorkspaceSettings())
        assert run == RunWorkspace(workspace, anchor=root, left=None)


    def test_with_no_workspace_a_new_one_gets_the_skeleton_and_an_empty_slot(monkeypatch):
        herdr, proc, fake = world(monkeypatch)
        run = run_workspace(herdr, Path("/repo"), settings=WorkspaceSettings())
        assert run.error is None and run.anchor is not None and run.anchor == run.left
        assert proc.called_with("workspace", "create", "--cwd", "/repo")
        labels = sorted(info["label"] for info in fake.panes.values())
        assert labels == sorted([ORCH_LABEL, *LABELS.values()])
        assert fake.panes[run.anchor]["label"] == ORCH_LABEL and fake.panes[run.anchor]["env"] == {}
        assert fake.rects_of(run.anchor)[run.anchor] == (0, 0, 97, 81)


    def test_a_workspace_herdr_would_not_create_is_no_run_workspace(monkeypatch):
        herdr, proc, _ = world(monkeypatch)
        proc.replies[("workspace", "create")] = {}
        run = run_workspace(herdr, Path("/repo"), settings=WorkspaceSettings())
        assert run == RunWorkspace(None, anchor=None, error="no_run_workspace")


    def test_anchor_pane_takes_a_pane_from_the_target_workspace(monkeypatch):
        herdr, proc, _ = world(monkeypatch)
        proc.replies[("pane", "list")] = {
            "result": {"panes": [{"pane_id": "w2:p1", "workspace_id": "w2"}]}
        }
        assert anchor_pane(herdr, "w2") == "w2:p1"
        assert proc.called_with("--workspace", "w2")


    def test_anchor_pane_is_none_when_the_workspace_is_empty(monkeypatch):
        herdr, proc, _ = world(monkeypatch)
        proc.replies[("pane", "list")] = {"result": {"panes": []}}
        assert anchor_pane(herdr, "w2") is None


    def test_place_worker_places_in_the_run_workspace_under_the_lock(monkeypatch, tmp_path):
        herdr, _, fake = world(monkeypatch)
        _workspace, _slot, _middle, right = fake.three_columns(str(tmp_path))
        placed = place_worker(herdr, tmp_path, RIGHT, cwd="/wt", env={}, settings=WorkspaceSettings())
        assert placed.pane is not None and right not in fake.panes
        assert (state_dir(tmp_path).parent / LOCK_FILE).is_file()


    def test_place_worker_under_a_held_lock_splits_nothing(monkeypatch, tmp_path):
        monkeypatch.setattr(layout, "LOCK_TIMEOUT_S", 0.0)
        herdr, proc, fake = world(monkeypatch)
        fake.three_columns(str(tmp_path))
        with (state_dir(tmp_path).parent / LOCK_FILE).open("a") as holder:
            fcntl.flock(holder, fcntl.LOCK_EX)
            placed = place_worker(
                herdr, tmp_path, MIDDLE, cwd="/wt", env={}, settings=WorkspaceSettings()
            )
        assert placed == PlaceResult(None, error="layout_busy")
        assert not proc.called_with("pane", "split")


    # -- against a real herdr (-m integration) --------------------------------------------


    @pytest.mark.integration
    def test_skeleton_place_and_release_against_a_real_herdr(tmp_path):
        """Spec A 8: a throwaway workspace, two agents in the middle, three on the right, all released."""
        if shutil.which("herdr") is None:
            pytest.skip("herdr not installed")
        herdr = Herdr()
        if not herdr.run("workspace", "list"):
            pytest.skip("no herdr server")
        created = herdr.run(
            "workspace", "create", "--cwd", str(tmp_path), "--label", "lean-herdr layout probe", "--no-focus"
        )
        workspace = ((created.get("result") or {}).get("workspace") or {}).get("workspace_id")
        assert workspace, created
        try:
            built = build_skeleton(herdr, workspace, cwd=tmp_path, env={}, own_root=True)
            assert built.pane is not None and built == SkeletonResult(built.pane), built
            run = RunWorkspace(workspace, anchor=built.pane, left=built.pane)
            middle = [str(place(herdr, run, MIDDLE, cwd=tmp_path, env={}).pane) for _ in range(2)]
            right = [str(place(herdr, run, RIGHT, cwd=tmp_path, env={}).pane) for _ in range(3)]
            snapshot = herdr.pane_layout(built.pane)
            assert snapshot is not None
            rects = {entry["pane_id"]: entry["rect"] for entry in snapshot["panes"]}
            columns = sorted({rect["x"] for rect in rects.values()})
            assert len(columns) == 3, rects
            assert {rects[p]["x"] for p in middle} == {columns[1]}
            assert {rects[p]["x"] for p in right} == {columns[2]}
            heights = [rects[p]["height"] for p in sorted(right, key=lambda p: rects[p]["y"])]
            assert abs(heights[0] - heights[1]) <= 1, heights
            assert abs(heights[2] - heights[0] - heights[1]) <= 1, heights
            released = release(herdr, [*middle, *right], cwd=tmp_path)
            assert released.failed == [] and len(released.closed) == 5
            labels = sorted(str(p.get("label") or "") for p in herdr.pane_list(workspace))
            assert labels == sorted([ORCH_LABEL, *LABELS.values()])
        finally:
            herdr.workspace_close(workspace)

`tests/test_workspace.py`:
1. `herdr_with` bekommt `layout=None` und reicht es durch:

```python
def herdr_with(monkeypatch, replies, *, available=True, layout=None):
    monkeypatch.setattr("shutil.which", which_stub(available))
    proc = FakeProc(replies={**STARTED, **replies}, layout=layout)
    return Herdr(runner=proc), proc
```

2. Importe: `FakeLayout` aus `tests.doubles`; `from lean_herdr.workers.layout import LABELS, ORCH_LABEL, RIGHT`.
3. Direkt nach `test_a_failed_split_says_so` (`tests/test_workspace.py:197`), verbatim:

```python
def test_up_builds_the_skeleton_and_starts_orch_left(monkeypatch):
    fake = FakeLayout()
    workspace, _root = fake.add_workspace(str(ROOT))
    herdr, proc = herdr_with(monkeypatch, {("agent", "list"): NO_AGENTS}, layout=fake)
    answer = core(herdr)
    assert answer["ok"] is True and "layout" not in answer, answer
    assert answer["workspace"] == workspace
    pane = answer["pane"]
    assert fake.panes[pane]["label"] == ORCH_LABEL
    assert fake.rects_of(pane)[pane] == (0, 0, 97, 81)
    assert fake.panes[pane]["env"]["LEAN_CTX_ROLE"] == "orchestrator"
    start = next(c for c in proc.calls if c[1:3] == ["agent", "start"])
    assert start[start.index("--pane") + 1] == pane


def test_a_failed_swap_still_starts_orch_and_says_degraded(monkeypatch):
    fake = FakeLayout()
    fake.add_workspace(str(ROOT))
    replies = {("agent", "list"): NO_AGENTS, ("pane", "swap"): Completed(returncode=1)}
    herdr, _ = herdr_with(monkeypatch, replies, layout=fake)
    answer = core(herdr)
    assert answer["ok"] is True and answer["layout"] == "degraded", answer


def test_several_panes_without_a_slot_start_orch_beside_the_first_degraded(monkeypatch):
    fake = FakeLayout()
    _workspace, root = fake.add_workspace(str(ROOT))
    fake.split(root, "right", 0.5, str(ROOT), {})
    herdr, _ = herdr_with(monkeypatch, {("agent", "list"): NO_AGENTS}, layout=fake)
    answer = core(herdr)
    assert answer["ok"] is True and answer["layout"] == "degraded", answer


def test_up_into_a_skeleton_without_orch_takes_its_slot(monkeypatch):
    fake = FakeLayout()
    _workspace, slot, _middle, _right = fake.three_columns(str(ROOT))
    herdr, _ = herdr_with(monkeypatch, {("agent", "list"): NO_AGENTS}, layout=fake)
    answer = core(herdr)
    assert answer["ok"] is True and "layout" not in answer, answer
    assert slot not in fake.panes and fake.panes[answer["pane"]]["label"] == ORCH_LABEL


def test_the_keystroke_builds_the_same_skeleton_in_its_own_workspace(monkeypatch):
    fake = FakeLayout()
    workspace, pressed = fake.add_workspace("/somewhere")
    herdr, proc = herdr_with(monkeypatch, {("agent", "list"): NO_AGENTS}, layout=fake)
    answer = core(herdr, workspace_id=workspace, retry_on_hang=False)
    assert answer["ok"] is True and answer["workspace"] == workspace, answer
    assert fake.panes[pressed]["label"] == "", "the pane the key was pressed in stays unlabelled"
    labels = sorted(info["label"] for info in fake.panes.values())
    assert labels == sorted(["", ORCH_LABEL, LABELS[RIGHT]])
    assert not proc.called_with("workspace", "create")
```

Run: `uv run pytest -q tests/test_layout.py tests/test_workspace.py` — Expected: FAIL (`ImportError`
`build_skeleton`/…, danach die fünf neuen Workspace-Tests).

### Step 3: Gerüst, Workspace des Laufs, `place_worker` (grün)

In `lean_herdr/workers/layout.py`, nach `HALF` die Konstante, nach `ReleaseResult` die Klasse, und ans Dateiende
(hinter `create_workspace`) die drei Funktionen samt Helfer, verbatim:

```python
#: `pane split --ratio` is the share the split pane keeps (M2): R keeps 0.5, then 0.6 of
#: that -- `orch` 30 %, the middle 20 %, the right 50 % of the width.
SKELETON_RATIOS = (0.5, 0.6)
```

    @dataclass(frozen=True)
    class SkeletonResult:
        """The pane `orch` starts in, or the error; `degraded` when `orch` does not end up left."""

        pane: str | None
        error: str | None = None
        degraded: bool = False

```python
def build_skeleton(
    herdr: Herdr,
    workspace_id: str,
    *,
    cwd: str | Path,
    env: dict[str, str],
    own_root: bool,
) -> SkeletonResult:
    """`[orch | agents | reviewers]`, about 30/20/50, and the pane `orch` starts in (spec A 2.2).

    Only in a workspace with exactly one pane, R: R is split right twice -- 0.5, then 0.6
    of what it kept (M2) -- the second split carrying `orch`'s cwd and env, and the two
    shells swap (M3), so `orch` stands left. R becomes the middle placeholder only with
    `own_root`, when lean-herdr just created the workspace and R is its empty root shell;
    a foreign R -- the shell `up` was typed in, the pane the key was pressed in -- stays
    unlabelled in the middle and is never closed. A failed swap leaves `orch` in the
    middle, `degraded`.

    More than one pane: a slot labelled ORCH_LABEL with no agent in it is split down with
    `orch`'s env and closed -- `pane split --env` is the only way into a pane's
    environment -- else the first pane is split, `degraded`. Call it under `locked`.
    """
    panes = [p for p in herdr.pane_list(workspace_id) if p.get("pane_id")]
    if not panes:
        return SkeletonResult(None, error="no_anchor_pane")
    if len(panes) > 1:
        return _into_slot(herdr, panes, cwd=cwd, env=env)
    root = str(panes[0]["pane_id"])
    right = herdr.pane_split(cwd, pane=root, direction="right", ratio=SKELETON_RATIOS[0])
    if not right:
        return SkeletonResult(None, error="pane_split_failed")
    orch = herdr.pane_split(
        cwd, pane=root, direction="right", ratio=SKELETON_RATIOS[1], env=env
    )
    if not orch:
        return SkeletonResult(None, error="pane_split_failed")
    swapped = herdr.pane_swap(orch, root)
    herdr.pane_rename(orch, ORCH_LABEL)
    herdr.pane_rename(right, LABELS[RIGHT])
    if own_root:
        herdr.pane_rename(root, LABELS[MIDDLE])
    return SkeletonResult(orch, degraded=not swapped)


def _into_slot(
    herdr: Herdr, panes: list[dict[str, Any]], *, cwd: str | Path, env: dict[str, str]
) -> SkeletonResult:
    """`orch` into a free slot, else beside the first pane, `degraded` (spec A 2.2)."""
    busy = {str(a.get("pane_id")) for a in herdr.agent_list()}
    slot = next(
        (
            str(p["pane_id"])
            for p in panes
            if p.get("label") == ORCH_LABEL and str(p["pane_id"]) not in busy
        ),
        None,
    )
    if slot is None:
        pane = herdr.pane_split(cwd, pane=str(panes[0]["pane_id"]), env=env)
        if not pane:
            return SkeletonResult(None, error="pane_split_failed")
        return SkeletonResult(pane, degraded=True)
    pane = herdr.pane_split(cwd, pane=slot, direction="down", env=env)
    if not pane:
        return SkeletonResult(None, error="pane_split_failed")
    herdr.pane_rename(pane, ORCH_LABEL)
    herdr.pane_close(slot)
    return SkeletonResult(pane)


def run_workspace(herdr: Herdr, root: Path, *, settings: WorkspaceSettings) -> RunWorkspace:
    """The workspace of this run (spec A 2.6), in this order. Call it under `locked`.

    1. `orch` runs: its workspace, read through its pane -- wherever the key was pressed.
    2. A workspace for `root` (`find_workspace`): read through the slot ORCH_LABEL, else
       through its first pane -- a layout nobody built for this run.
    3. Neither: a new workspace with the skeleton and no `orch`; the slot stays a shell a
       later `workspace up` splits (2.2). `no_run_workspace` when herdr made none.
    """
    orch = next((a for a in herdr.agent_list() if a.get("name") == ORCHESTRATOR_AGENT), None)
    if orch is not None and orch.get("workspace_id") and orch.get("pane_id"):
        pane = str(orch["pane_id"])
        return RunWorkspace(str(orch["workspace_id"]), anchor=pane, left=pane)
    found = find_workspace(herdr, root, herdr.run("workspace", "list"))
    if found is not None:
        slot = next(
            (
                str(p["pane_id"])
                for p in herdr.pane_list(found)
                if p.get("label") == ORCH_LABEL and p.get("pane_id")
            ),
            None,
        )
        if slot is not None:
            return RunWorkspace(found, anchor=slot, left=slot)
        first = anchor_pane(herdr, found)
        if first is None:
            return RunWorkspace(found, anchor=None, error="no_anchor_pane")
        return RunWorkspace(found, anchor=first)
    created = create_workspace(herdr, root, settings=settings, env={})
    if created is None:
        return RunWorkspace(None, anchor=None, error="no_run_workspace")
    skeleton = build_skeleton(herdr, created, cwd=root, env={}, own_root=True)
    if skeleton.pane is None:
        return RunWorkspace(created, anchor=None, error=skeleton.error)
    return RunWorkspace(created, anchor=skeleton.pane, left=skeleton.pane)


def place_worker(
    herdr: Herdr,
    root: Path,
    column: str,
    *,
    cwd: str | Path,
    env: dict[str, str],
    settings: WorkspaceSettings,
    focus: bool = False,
) -> PlaceResult:
    """`dispatch`'s one call: the run's workspace, then a pane in `column` -- one lock for
    both, so two dispatches into a repository without a workspace create one, not two."""
    try:
        with locked(root):
            run = run_workspace(herdr, root, settings=settings)
            if run.error is not None:
                return PlaceResult(None, error=run.error)
            return place(herdr, run, column, cwd=cwd, env=env, focus=focus)
    except LayoutError as exc:
        return PlaceResult(None, error=str(exc))
```

Den Modul-Docstring von `layout.py` um einen Absatz ergänzen: „`build_skeleton` lays the columns out before
`orch` starts, `run_workspace` finds the run's workspace, `place_worker` is `dispatch`'s one entry.“

### Step 4: `start_orchestrator` baut das Gerüst

1. `workspace.py`: Import aus Step 1.3 jetzt vollständig:
   `from lean_herdr.workers.layout import LayoutError, build_skeleton, create_workspace, find_workspace, locked`.
2. In `start_orchestrator` (`@symbol start_orchestrator`) den Block von
   `env = {"LEAN_CTX_TOOL_PROFILE": profile, "LEAN_CTX_ROLE": "orchestrator"}` bis einschließlich
   `if not pane: return {"ok": False, "error": "pane_split_failed", "workspace": target}` ersetzen durch
   (der `hooks.launch`-Block mit seinem Kommentar bleibt wörtlich, nur seine Stelle wandert vor das Gerüst):

```python
    env = {"LEAN_CTX_TOOL_PROFILE": profile, "LEAN_CTX_ROLE": "orchestrator"}
    target = workspace_id or find_workspace(herdr, root, listing)
    # A workspace made right here: its root pane is lean-herdr's own empty shell and
    # becomes the skeleton's middle placeholder (spec A 2.2).
    created = False
    if not target:
        target = create_workspace(herdr, root, settings=settings, env=env)
        created = target is not None
    if not target:
        return {"ok": False, "error": "no_workspace"}

    # opencode only: a password and a port for the pane's server. The config path
    # rides on the split's env; `create_workspace` above got neither -- its env is
    # workspace-wide -- and the password reaches no env at all.
    launch = opencode.NO_SERVER
    feedback: dict[str, Any] | None = None
    if kind == "opencode":
        # On the call (spec 1.3): the keystroke imports this module for every press.
        from lean_herdr.providers import hooks

        launch, feedback = hooks.launch(
            root,
            ORCHESTRATOR_AGENT,
            "orchestrator",
            model,
            providers_cfg,
            refresh=refresh_providers,
        )
    extra = {} if feedback is None else {"providers": feedback}
    # Never the workspace's root pane: `orch` starts in a pane split for it -- the left
    # column of a fresh skeleton, a free slot, or beside the first pane (spec A 2.2). A
    # workspace without a pane -- possible after a server restart -- is `no_anchor_pane`.
    try:
        with locked(root):
            skeleton = build_skeleton(
                herdr, target, cwd=root, env={**env, **launch.env}, own_root=created
            )
    except LayoutError as exc:
        return {"ok": False, "error": str(exc), "workspace": target}
    if skeleton.pane is None:
        return {"ok": False, "error": skeleton.error, "workspace": target}
    pane = skeleton.pane
    if skeleton.degraded:
        extra = {**extra, "layout": "degraded"}
```

3. Docstring von `start_orchestrator`: der Satz „`workspace_id=None` means "find the workspace for `root`, or create
   one" …“ bleibt; dahinter ergänzen: „Either way the pane `orch` starts in comes from
   `layout.build_skeleton`, under the layout lock.“

`herdrplugin/handlers.py` bleibt unverändert: `handle_bootstrap` gibt `workspace_id` an `start_orchestrator`, das
Gerüst entsteht dort.

### Step 5: bestehende Tests, die den ersten Split lesen

Das Gerüst teilt zweimal; der Pane von `orch` ist der zweite Split. Genau diese zwei Stellen lesen „den“ Split:
- `tests/test_workspace.py:443` (`test_an_opencode_orchestrator_gets_its_config_on_the_split_only`) wird
  `split = next(c for c in proc.calls if c[1:3] == ["pane", "split"] and "LEAN_CTX_ROLE=orchestrator" in c)`.
- `tests/test_handlers.py:318` (`test_bootstrap_starts_the_orchestrator_in_its_own_workspace`) wird
  `split = next(c for c in h_proc.calls if c[1:3] == ["pane", "split"] and "LEAN_CTX_TOOL_PROFILE=minimal" in c)`.

Run: `uv run pytest -q tests/test_layout.py tests/test_workspace.py tests/test_handlers.py` — Expected: PASS.
Ein weiterer roter Test in diesen Dateien: nicht anpassen, im Bericht nennen, BLOCKED.

### Verify & Close

@call verify("lean_herdr/workers/layout.py lean_herdr/workspace/workspace.py lean_herdr/adapters/worktree.py lean_herdr/workers/dispatch.py tests/test_layout.py tests/test_workspace.py tests/test_handlers.py tests/test_worktree.py")
@call py_gate("lean_herdr/workers/layout.py lean_herdr/workspace/workspace.py lean_herdr/adapters/worktree.py lean_herdr/workers/dispatch.py tests/test_layout.py tests/test_workspace.py tests/test_handlers.py tests/test_worktree.py", "2112/2125 tests collected (13 deselected)")

Commit (zwei `-m`: der Body nennt die umgezogenen Tests):

    git add lean_herdr/workers/layout.py lean_herdr/workspace/workspace.py lean_herdr/adapters/worktree.py lean_herdr/workers/dispatch.py tests/test_layout.py tests/test_workspace.py tests/test_handlers.py tests/test_worktree.py
    git commit -m "feat(layout): build the three-column skeleton before orch starts" -m "anchor_pane, find_workspace and create_workspace move to workers/layout.py. test_anchor_pane_takes_a_pane_from_the_target_workspace and test_anchor_pane_is_none_when_the_workspace_is_empty move from tests/test_worktree.py to tests/test_layout.py unchanged in what they check. start_orchestrator now prepares the opencode launch before the skeleton, so a workspace without a pane (no_anchor_pane) has its password file and port drawn first."
@phase-end

@phase "task-3"
## Task 3: `dispatch` landet im Workspace des Laufs

**Files:** Modify `lean_herdr/workers/dispatch.py`, `lean_herdr/adapters/worktree.py`, `lean_herdr/adapters/herdr.py`,
`lean_herdr/workers/awaiting.py` (Docstring), `tests/doubles.py`, `tests/test_dispatch.py`,
`tests/test_dispatch_uncovered_paths.py`, `tests/test_worktree.py`, `tests/test_herdr.py`,
`tests/test_dispatch_await.py` (Fixture-Schlüssel).
Eingerückte Codeblöcke (vier Leerzeichen statt Zaun) sind verbatim ohne diese vier Leerzeichen zu übernehmen.

**Consumes:** `layout.place_worker`, `layout.column_for` (Task 1/2).
**Produces:** `dispatch(..., works: Mapping[str, str] | None = None, workspace_cfg: WorkspaceSettings | None = None)`;
`ensure_worktree(...) -> Path`; `tests.doubles.RUN_ORCH`, `tests.doubles.run_layout(root) -> FakeLayout`.

### Step 1: Test-Doppel für den Workspace des Laufs

`tests/doubles.py`, direkt nach `FakeLayout`, verbatim:

```python
#: `orch` as `run_layout` has it running: the left pane of w1.
RUN_ORCH = {"name": "orch", "workspace_id": "w1", "pane_id": "w1:p4"}


def run_layout(root: str) -> FakeLayout:
    """The run's workspace a build lands in: `three_columns(root)` with `orch` running in
    its left pane (RUN_ORCH). w1:p2 is the middle placeholder, w1:p3 the right one, and
    the next pane a split makes is w1:p6 -- the pane the dispatch tests have always seen."""
    fake = FakeLayout(agents=[dict(RUN_ORCH)])
    fake.three_columns(root)
    fake.counter += 1
    return fake
```

### Step 2: Tests (rot)

`tests/test_dispatch.py`:
1. Importe: `import fcntl`; `from lean_herdr.orders.orderlog import state_dir`;
   `from lean_herdr.settings import work_roles` (in den bestehenden `settings`-Import);
   `from lean_herdr.workers import layout as layout_module`; `from lean_herdr.workers.layout import LOCK_FILE`;
   aus `tests.doubles` zusätzlich `RUN_ORCH, FakeLayout, run_layout`.
2. Fixture `world` (`tests/test_dispatch.py:81-89`) wird:

    @pytest.fixture
    def world(monkeypatch, tmp_path):
        monkeypatch.setattr("lean_herdr.adapters.herdr.shutil.which", which_stub(True))
        # The run's workspace answers the layout commands itself; a new worker's pane is w1:p6.
        h_proc = FakeProc(replies=dict(STARTED), layout=run_layout(str(ROOT)))
        return h_proc, tmp_path / "registry.json"

3. `test_layout_from_the_config_reaches_herdr` (`:269-274`) ersetzen durch:

```python
def test_direction_and_ratio_no_longer_reach_herdr(world):
    """A10: the run's layout places every pane; the two keys stay valid and do nothing."""
    h_proc, _ = world
    run_dispatch(world, reg=registry(), settings=RoleSettings(direction="right", ratio=0.3))
    split = next(c for c in h_proc.calls if c[1:3] == ["pane", "split"])
    assert split[split.index("--direction") + 1] == "down"
    assert "--ratio" not in split
```

4. `test_without_a_config_file_the_split_is_the_one_from_before` (`:313-341`) heißt
   `test_without_a_config_file_the_split_takes_the_middle_placeholder`; Docstring: „Global constraint: no
   config.toml -- the argv is the placeholder's split, and nothing sneaks in.“; die erwartete Liste wird:

```python
    assert split == [
        "herdr",
        "pane",
        "split",
        "--pane",
        "w1:p2",
        "--direction",
        "down",
        "--cwd",
        "/repo",
        "--no-focus",
        "--env",
        "LEAN_CTX_TOOL_PROFILE=standard",
        "--env",
        "LEAN_CTX_ROLE=builder",
        "--env",
        "LEAN_HERDR_AGENT=builder",
    ]
```

5. `test_a_worktree_dispatch_splits_a_pane_of_that_workspace` (`:1370-1389`) ersetzen durch:

```python
def test_a_worktree_worker_gets_the_worktree_as_cwd_and_no_workspace_of_its_own(world):
    h_proc, _ = world
    h_proc.replies[("worktree", "list")] = {
        "result": {
            "source": {"repo_root": "/repo"},
            "worktrees": [{"branch": "feat/auth", "path": "/repo.feat-auth"}],
        }
    }
    result = run_dispatch(world, reg=registry(), request=req(worktree="feat/auth"))
    assert result["ok"] is True, result
    split = next(c for c in h_proc.calls if c[1:3] == ["pane", "split"])
    assert split[split.index("--cwd") + 1] == "/repo.feat-auth"
    assert split[split.index("--pane") + 1] == "w1:p2", "the run's middle placeholder"
    assert not h_proc.called_with("worktree", "open")
    assert not h_proc.called_with("workspace", "create")
```

6. `test_a_worktree_without_an_anchor_pane_aborts` (`:1441-1455`) löschen: der Worktree-Workspace, dessen Anker
   fehlen konnte, existiert nicht mehr (Spec §8).
7. In den Worktree-Tests `:190`, `:218`, `:1348`, `:1392`, `:1628` fallen aus den Replies die Schlüssel
   `("pane", "list")` und `("pane", "split")` sowie in jedem `worktrees`-Eintrag `"open_workspace_id": "w2"` weg.
   `test_a_worktree_dispatch_hands_the_roots_claude_settings_not_the_worktrees` (`:1392`) baut seinen `FakeProc`
   selbst: dort zusätzlich `layout=run_layout(str(tmp_path))`.
8. Neu, direkt nach dem neuen Test aus 5., verbatim:

```python
def test_a_new_worker_lands_in_the_runs_workspace_whatever_its_cwd(monkeypatch, tmp_path):
    """Spec A 1: not the caller's workspace (`--current` is gone), not one per branch."""
    monkeypatch.setattr("lean_herdr.adapters.herdr.shutil.which", which_stub(True))
    fake = FakeLayout()
    workspace, _slot, _middle, _right = fake.three_columns(str(ROOT))
    fake.add_workspace("/repo.feat-x")
    h_proc = FakeProc(replies=dict(STARTED), layout=fake)
    result = run_dispatch(
        (h_proc, tmp_path / "registry.json"), reg=registry(), cwd=Path("/repo.feat-x")
    )
    assert result["ok"] is True, result
    assert fake.panes[result["pane"]]["workspace_id"] == workspace
    assert fake.panes[result["pane"]]["cwd"] == "/repo.feat-x"


def test_reusing_a_worker_leaves_the_layout_alone(world):
    h_proc, _ = world
    idle = {"name": "builder", "pane_id": "w1:p6", "agent_status": "idle"}
    h_proc.replies[("agent", "list")] = {"result": {"agents": [RUN_ORCH, idle]}}
    result = run_dispatch(world, reg=registry())
    assert result["ok"] is True, result
    touched = [c[1:3] for c in h_proc.calls if c[1] == "pane"]
    for verb in (["pane", "split"], ["pane", "layout"], ["pane", "close"]):
        assert verb not in touched, touched


def test_a_reviewer_goes_right_a_builder_in_the_middle(world):
    h_proc, _ = world
    run_dispatch(world, reg=registry(), request=req(role="reviewer"))
    run_dispatch(world, reg=registry())
    targets = [c[c.index("--pane") + 1] for c in h_proc.calls if c[1:3] == ["pane", "split"]]
    assert targets == ["w1:p3", "w1:p2"]


def test_the_projects_routing_puts_its_review_role_right(world):
    h_proc, _ = world
    works = work_roles({"routing": {"review": "auditor"}})
    run_dispatch(world, reg=registry(), request=req(role="auditor"), works=works)
    split = next(c for c in h_proc.calls if c[1:3] == ["pane", "split"])
    assert split[split.index("--pane") + 1] == "w1:p3"


def test_a_held_layout_lock_builds_no_pane(world, monkeypatch):
    monkeypatch.setattr(layout_module, "LOCK_TIMEOUT_S", 0.0)
    h_proc, _ = world
    with (state_dir(ROOT).parent / LOCK_FILE).open("a") as holder:
        fcntl.flock(holder, fcntl.LOCK_EX)
        result = run_dispatch(world, reg=registry())
    assert result == {"ok": False, "pane": None, "agent_id": None, "error": "layout_busy"}
    assert not h_proc.called_with("pane", "split")


def test_a_foreign_layout_is_named_degraded_in_the_answer(monkeypatch, tmp_path):
    monkeypatch.setattr("lean_herdr.adapters.herdr.shutil.which", which_stub(True))
    fake = FakeLayout()
    fake.add_workspace(str(ROOT))
    h_proc = FakeProc(replies=dict(STARTED), layout=fake)
    result = run_dispatch((h_proc, tmp_path / "registry.json"), reg=registry())
    assert result["ok"] is True and result["layout"] == "degraded", result


def test_main_hands_dispatch_the_routing_and_the_workspace_table(monkeypatch, tmp_path, capsys):
    root = tmp_path / "repo"
    write_role_fixture(root, "auditor")
    _write_config(root, '[routing]\nreview = "auditor"\n\n[workspace]\nlabel = "lh {repo}"\n')
    seen: list[dict] = []

    def spy(_request, **kwargs):
        seen.append(kwargs)
        return {"ok": True, "pane": "w1:p6", "agent_id": AGENT_ID}

    monkeypatch.setattr("lean_herdr.workers.dispatch.dispatch", spy)
    _line(["--work", "review", "--kind", "claude", "--model", "sonnet"], root, monkeypatch, capsys)
    assert seen[0]["works"]["review"] == "auditor"
    assert seen[0]["workspace_cfg"].label == "lh {repo}"
```

`tests/test_dispatch_uncovered_paths.py`:
- Fixture `world` (`:58-66`): `h_proc = FakeProc(replies=dict(STARTED), layout=run_layout(str(ROOT)))`, die
  `("pane", "split")`-Reply entfällt; Import `run_layout` aus `tests.doubles`.
- `test_dispatch_reports_worktree_open_failed_and_splits_no_pane` (`:314-358`, samt Abschnittskommentar „Gap 5“)
  löschen: `worktree_open_failed` gibt es nicht mehr (Spec §8).
- `test_dispatch_reports_pane_split_failed_when_herdr_gives_no_pane` (`:280`) baut seinen `FakeProc` selbst: dort
  `layout=run_layout(str(ROOT))` ergänzen, sonst antwortet er `no_run_workspace` statt `pane_split_failed`. Keine
  Assertion ändert sich.

`tests/test_worktree.py`:
- `MEASURED_WORKTREE_OPEN_REPLY` und `real_worktree_open_reply` löschen; aus dem Import `WorktreeOpenFailed`,
  `WorktreeTarget`, `_open_workspace`, dazu `from typing import Any`, sofern ungenutzt.
- In `LISTING_WITH_WORKTREES` fällt `"open_workspace_id"` aus beiden Einträgen.
- Löschen: `test_failed_worktree_open_is_an_error_not_a_target`, `test_open_workspace_reads_the_measured_reply_shape`,
  `test_open_workspace_tab_only_response_names_what_it_got` (Spec §8: `_open_workspace`/`worktree_open` entfallen).
- `test_existing_worktree_is_reused` wird:

```python
def test_existing_worktree_is_reused(h):
    herdr, proc = h
    proc.replies = {("worktree", "list"): LISTING_WITH_WORKTREES}
    assert ensure_worktree("feat/auth", herdr=herdr, cwd="/repo") == Path("/repo.feat-auth")
    assert proc.calls == [["herdr", "worktree", "list", "--cwd", "/repo"]], "nothing opened"
```

- `test_new_worktree_is_created_and_registered_at_repo_root` heißt
  `test_new_worktree_is_created_at_repo_root_and_opens_no_workspace`: die Reply `("worktree", "open")` entfällt;
  `target = …` bleibt, danach `assert target == Path("/repo.feat-auth")`; die letzte Assertion
  (`proc.called_with("worktree", "open", "--cwd", "/repo")`) wird
  `assert not proc.called_with("worktree", "open"), "wt switch alone makes the tree (M7)"`.
- `test_existing_worktree_without_workspace_is_reopened` wird:

```python
def test_a_worktree_herdr_lists_without_a_workspace_is_just_its_path(h):
    """M6: `worktree list` names the path of a tree only `wt switch` made."""
    herdr, proc = h
    proc.replies = {
        ("worktree", "list"): {
            "result": {
                "source": {"repo_root": "/repo"},
                "worktrees": [{"branch": "feat/auth", "path": "/repo.feat-auth"}],
            }
        }
    }
    assert ensure_worktree("feat/auth", herdr=herdr, cwd="/repo") == Path("/repo.feat-auth")
    assert not proc.called_with("worktree", "open")
```

`tests/test_herdr.py`: `test_worktree_open_takes_the_repo_root_as_cwd` löschen (Spec §8).
`tests/test_dispatch_await.py:277`: `"open_workspace_id": "w2"` aus dem Eintrag nehmen.

Run: `uv run pytest -q tests/test_dispatch.py tests/test_worktree.py` — Expected: FAIL (u. a. `works`,
`ensure_worktree` liefert noch `WorktreeTarget`).

### Step 3: Produktion (grün)

`lean_herdr/adapters/worktree.py`:
- Löschen: `WorktreeOpenFailed`, `WorktreeTarget`, `_open_workspace`, `_object`; Import `dataclass` entfällt.
- Modul-Docstring wird:
  `"""Worktree resolution: worktrunk creates, Herdr lists.\n\nNo registry of its own -- `herdr worktree list` names every tree, and `wt switch --format json` returns the path directly. A worktree is only a pane's directory (spec A 1): it gets no workspace of its own.\n"""`
- `wt_switch`-Docstring: die Klammer „(H8 — `--cwd`/`cwd` MUST be the repo root, or the later `worktree open` is
  rejected with `linked_worktree_source`)“ wird „(H8)“.
- `ensure_worktree` wird:

```python
def ensure_worktree(
    branch: str, *, herdr: Herdr, cwd: str | Path, runner: Any = subprocess.run
) -> Path:
    """The branch's worktree path -- reuse an existing one, otherwise create it.

    Herdr first: `worktree list` names a tree `wt switch` made too (M6), then worktrunk
    creates one. No workspace: the pane lands in the run's workspace (spec A 1), and the
    worktree is only its cwd.
    """
    listing = herdr.worktree_list(cwd)
    repo_root = repo_root_from(listing) or Path(cwd)
    existing = find_worktree(listing, branch)
    if existing and existing.get("path"):
        return Path(existing["path"])
    path = wt_switch(branch, cwd=repo_root, runner=runner)
    if path is None:
        raise WorktrunkMissing(f"wt switch returned no path for {branch}")
    return path
```

`lean_herdr/adapters/herdr.py`: `worktree_open` löschen (`@symbol Herdr.worktree_open`). Im Docstring von
`pane_split` wird der Absatz „`pane` selects the pane being split … would not terminate it.“ zu:
„`pane` selects the pane being split -- and thus the workspace the new one lands in. Without it, Herdr splits
`--current`, the caller's workspace; lean-herdr always names the pane (spec A 2).“

`lean_herdr/workers/dispatch.py`:
1. Importe: aus `lean_herdr.adapters.worktree` nur noch `WorktrunkMissing, ensure_worktree`; der Import
   `from lean_herdr.workers.layout import anchor_pane` (Task 2) wird `from lean_herdr.workers import layout`;
   `from collections.abc import Callable, Mapping`; aus `lean_herdr.settings` zusätzlich
   `WorkspaceSettings, work_roles, workspace_settings`.
2. Signatur von `dispatch` (`@symbol dispatch`): nach `providers_cfg` zwei Keyword-Parameter
   `works: Mapping[str, str] | None = None,` und `workspace_cfg: WorkspaceSettings | None = None,`.
   Docstring ergänzen: „`works` maps every work to its role (`work_roles`) and decides the column; `workspace_cfg`
   labels a workspace the run has to create.“
3. Der Block von `target_cwd = cwd if cwd is not None else root` bis vor
   `# On the call, never at module level (spec 1.3)` wird:

```python
    target_cwd = cwd if cwd is not None else root
    if req.worktree:
        # Only a directory now: the pane lands in the run's workspace (spec A 1).
        try:
            target_cwd = ensure_worktree(req.worktree, herdr=herdr, cwd=root)
        except WorktrunkMissing:
            return _result(False, None, None, error="worktrunk_missing")
```

4. Direkt vor `existing = next(…)`: `shape: dict[str, Any] = {}`.
5. Im `else`-Zweig ersetzt der Aufruf `pane = (herdr.pane_split(target_cwd, pane=target_pane, direction=…, ratio=…,
   focus=…, env={…}) or "")` samt `if not pane: return _result(False, None, None, error="pane_split_failed")`
   folgenden Code; das `env`-Dict mit seinem Kommentar zu `AGENT_ENV` bleibt wörtlich:

```python
        # The run's workspace and the agent's column (spec A 2): `direction` and `ratio`
        # no longer reach herdr (A10), `focus` still does.
        placed = layout.place_worker(
            herdr,
            root,
            layout.column_for(req.role, work_roles() if works is None else works),
            cwd=target_cwd,
            env={
                "LEAN_CTX_TOOL_PROFILE": profile_for(req.role, req.profile, settings=cfg),
                ROLE_ENV: req.role,
                # The worker's own name, so `lean-herdr report` does not have to
                # derive it. Derivation from role plus branch disagrees with
                # this side whenever the dispatch carried no `--worktree`:
                # here the agent is `builder`, there it would be
                # `builder-feat-x`, and an order under the wrong name
                # reaches nobody.
                AGENT_ENV: name,
                **launch.env,
            },
            settings=workspace_cfg or WorkspaceSettings(),
            focus=cfg.focus,
        )
        if placed.pane is None:
            return _result(False, None, None, error=placed.error or "pane_split_failed")
        pane = placed.pane
        if placed.degraded:
            shape["layout"] = "degraded"
        if placed.note:
            shape["layout_note"] = placed.note
```

6. `extra = {} if feedback is None else {"providers": feedback}` wird
   `extra = {**shape, **({} if feedback is None else {"providers": feedback})}`.
7. `_build` (`@symbol _build`): im `dispatch(...)`-Aufruf nach `providers_cfg=providers_settings(raw),` die Zeilen
   `works=work_roles(raw),` und `workspace_cfg=workspace_settings(raw),`.
8. `--worktree`-Hilfe im Parser bleibt.

`lean_herdr/workers/awaiting.py`, Docstring von `_worker_root`: „`ensure_worktree(...).path`“ wird
„`ensure_worktree(...)`“.

`lean_herdr/workers/layout.py`, Docstring von `create_workspace`: „The id ladder mirrors worktree._open_workspace():“
wird „The id ladder:“ (`_open_workspace` gibt es nicht mehr); der Rest des Satzes bleibt.

Run: `uv run pytest -q tests/test_dispatch.py tests/test_dispatch_uncovered_paths.py tests/test_worktree.py tests/test_herdr.py tests/test_dispatch_await.py` — Expected: PASS.

Ein weiterer Test in `tests/test_dispatch.py` oder `tests/test_dispatch_uncovered_paths.py`, der einen neuen
Worker baut und rot wird: Baut er mit eigenem `FakeProc`, bekommt dieser `layout=run_layout(<sein root>)`; ersetzt
er die Replies um `("agent", "list")` ohne `orch`, kommt `RUN_ORCH` in diese Liste. Keine Assertion ändert sich
dabei; jede so geänderte Stelle im Bericht nennen. Alles andere: BLOCKED.

@call verify("lean_herdr/workers/dispatch.py lean_herdr/adapters/worktree.py lean_herdr/adapters/herdr.py")
@call review_change()

### Verify & Close

@call loc("workers/dispatch adapters/worktree adapters/herdr workers/layout")
@call py_gate("lean_herdr/workers/dispatch.py lean_herdr/adapters/worktree.py lean_herdr/adapters/herdr.py lean_herdr/workers/awaiting.py tests/doubles.py tests/test_dispatch.py tests/test_dispatch_uncovered_paths.py tests/test_worktree.py tests/test_herdr.py tests/test_dispatch_await.py", "2113/2126 tests collected (13 deselected)")

Commit (der Body nennt die entfernten Tests):

    git add lean_herdr/workers/dispatch.py lean_herdr/adapters/worktree.py lean_herdr/adapters/herdr.py lean_herdr/workers/awaiting.py tests/doubles.py tests/test_dispatch.py tests/test_dispatch_uncovered_paths.py tests/test_worktree.py tests/test_herdr.py tests/test_dispatch_await.py
    git commit -m "feat(dispatch): place every worker in the run's workspace, open no workspace per branch" -m "Removed with the behaviour they covered: test_worktree_open_takes_the_repo_root_as_cwd (Herdr.worktree_open is gone), test_failed_worktree_open_is_an_error_not_a_target, test_open_workspace_reads_the_measured_reply_shape and test_open_workspace_tab_only_response_names_what_it_got (_open_workspace is gone), test_dispatch_reports_worktree_open_failed_and_splits_no_pane (worktree_open_failed is gone), test_a_worktree_without_an_anchor_pane_aborts (no worktree workspace whose anchor could be missing). Replaced: test_layout_from_the_config_reaches_herdr by test_direction_and_ratio_no_longer_reach_herdr (A10)."
@phase-end

@phase "task-4"
## Task 4: `lean-herdr dispatch close --worktree <branch>`

**Files:** Modify `lean_herdr/workers/dispatch.py`, `tests/test_dispatch.py`.

**Consumes:** `layout.locked`, `layout.release` (Task 1), `RUN_ORCH`, `run_layout` (Task 3).
**Produces:** `close_worktree(branch, *, herdr, root, raw, orders_dir=None) -> dict`, `CANCEL_HINT`,
`LOG_COMMANDS` mit `close`, Antwort `{"ok": true, "closed": [{"agent": …, "pane": …}]}`.

### Step 1: Tests (rot)

`tests/test_dispatch.py`: Importe `from lean_herdr.orders.orderlog import append` (zum `state_dir`-Import),
aus `lean_herdr.workers.dispatch` zusätzlich `CANCEL_HINT, close_worktree`, aus `lean_herdr.workers.layout`
zusätzlich `LABELS, MIDDLE, ORCH_LABEL, RIGHT, RunWorkspace, place`. Ans Dateiende, verbatim:

```python
# -- dispatch close (spec A 3.3) ------------------------------------------------------


def closing(monkeypatch, fake: FakeLayout, agents: dict[str, str]) -> tuple[Herdr, FakeProc]:
    """A herdr over `fake` whose `agent list` names `orch` and every name -> pane in `agents`."""
    monkeypatch.setattr("lean_herdr.adapters.herdr.shutil.which", which_stub(True))
    listing = [RUN_ORCH, *({"name": name, "pane_id": pane} for name, pane in agents.items())]
    proc = FakeProc(replies={("agent", "list"): {"result": {"agents": listing}}}, layout=fake)
    return Herdr(runner=proc), proc


def test_close_takes_exact_names_never_a_suffix(monkeypatch, tmp_path):
    fake = run_layout(str(ROOT))
    mine = str(fake.split("w1:p2", "down", 0.5, "/repo.x", {}))
    other = str(fake.split("w1:p3", "down", 0.5, "/repo.feat-x", {}))
    herdr, _ = closing(monkeypatch, fake, {"builder-x": mine, "builder-feat-x": other})
    answer = close_worktree("x", herdr=herdr, root=ROOT, raw={}, orders_dir=tmp_path)
    assert answer == {"ok": True, "closed": [{"agent": "builder-x", "pane": mine}]}
    assert mine not in fake.panes and other in fake.panes


def test_close_finds_a_role_known_only_from_its_roles_table(monkeypatch, tmp_path):
    fake = run_layout(str(ROOT))
    pane = str(fake.split("w1:p2", "down", 0.5, "/repo.feat-x", {}))
    herdr, _ = closing(monkeypatch, fake, {"refactorer-feat-x": pane})
    raw = {"roles": {"refactorer": {"kind": "claude"}}}
    answer = close_worktree("feat/x", herdr=herdr, root=ROOT, raw=raw, orders_dir=tmp_path)
    assert answer == {"ok": True, "closed": [{"agent": "refactorer-feat-x", "pane": pane}]}


def test_close_with_an_open_order_closes_nothing_and_names_cancel(monkeypatch, tmp_path):
    fake = run_layout(str(ROOT))
    pane = str(fake.split("w1:p2", "down", 0.5, "/repo.feat-x", {}))
    herdr, proc = closing(monkeypatch, fake, {"builder-feat-x": pane})
    order = {"to_agent": "builder-feat-x", "description": "d"}
    append("o-open", "created", "orch", order, orders=tmp_path)
    append("o-done", "created", "orch", order, orders=tmp_path)
    append("o-done", "completed", "builder-feat-x", {"message": "done"}, orders=tmp_path)
    answer = close_worktree("feat/x", herdr=herdr, root=ROOT, raw={}, orders_dir=tmp_path)
    assert answer == {
        "ok": False,
        "error": "open_orders",
        "task_ids": ["o-open"],
        "hint": CANCEL_HINT,
    }
    assert "lean-herdr dispatch cancel" in CANCEL_HINT
    assert pane in fake.panes and not proc.called_with("pane", "close")


def test_close_without_agents_is_ok_and_can_run_twice(monkeypatch, tmp_path):
    herdr, proc = closing(monkeypatch, run_layout(str(ROOT)), {})
    first = close_worktree("feat/x", herdr=herdr, root=ROOT, raw={}, orders_dir=tmp_path)
    second = close_worktree("feat/x", herdr=herdr, root=ROOT, raw={}, orders_dir=tmp_path)
    assert first == second == {"ok": True, "closed": []}
    assert not proc.called_with("pane", "close")


def test_close_releases_its_agents_panes_and_leaves_the_placeholders(monkeypatch, tmp_path):
    fake = run_layout(str(ROOT))
    herdr, proc = closing(monkeypatch, fake, {})
    run = RunWorkspace("w1", anchor="w1:p4", left="w1:p4")
    builder = str(place(herdr, run, MIDDLE, cwd="/repo.feat-x", env={}).pane)
    reviewer = str(place(herdr, run, RIGHT, cwd="/repo.feat-x", env={}).pane)
    listing = [
        RUN_ORCH,
        {"name": "builder-feat-x", "pane_id": builder},
        {"name": "reviewer-feat-x", "pane_id": reviewer},
    ]
    proc.replies[("agent", "list")] = {"result": {"agents": listing}}
    answer = close_worktree("feat/x", herdr=herdr, root=ROOT, raw={}, orders_dir=tmp_path)
    assert answer["ok"] is True, answer
    assert sorted(entry["agent"] for entry in answer["closed"]) == [
        "builder-feat-x",
        "reviewer-feat-x",
    ]
    labels = sorted(info["label"] for info in fake.panes.values())
    assert labels == sorted([ORCH_LABEL, *LABELS.values()])


def test_a_pane_that_will_not_close_is_pane_close_failed(monkeypatch, tmp_path):
    fake = run_layout(str(ROOT))
    pane = str(fake.split("w1:p2", "down", 0.5, "/repo.feat-x", {}))
    herdr, proc = closing(monkeypatch, fake, {"builder-feat-x": pane})
    proc.replies[("pane", "close")] = Completed(returncode=1, stderr="refused")
    answer = close_worktree("feat/x", herdr=herdr, root=ROOT, raw={}, orders_dir=tmp_path)
    assert answer == {
        "ok": False,
        "error": "pane_close_failed",
        "closed": [],
        "failed": [{"agent": "builder-feat-x", "pane": pane}],
    }


def test_close_needs_worktree_and_takes_no_flag_of_another_mode(monkeypatch, tmp_path, capsys):
    root = tmp_path / "repo"
    root.mkdir()
    assert _line(["close"], root, monkeypatch, capsys) == {
        "ok": False,
        "error": "usage_error: close needs --worktree",
    }
    assert _line(["close", "--worktree", "feat/x", "--kind", "claude"], root, monkeypatch, capsys) == {
        "ok": False,
        "error": "usage_error: `close` does not take --kind",
    }
    assert _line(["close", "--worktree", "feat/x", "--await"], root, monkeypatch, capsys) == {
        "ok": False,
        "error": "usage_error: `close` does not take --await",
    }


def test_main_routes_close_into_close_worktree(monkeypatch, tmp_path, capsys):
    root = tmp_path / "repo"
    root.mkdir()
    seen: list[tuple[str, Path]] = []

    def spy(branch, **kwargs):
        seen.append((branch, kwargs["root"]))
        return {"ok": True, "closed": []}

    monkeypatch.setattr("lean_herdr.workers.dispatch.close_worktree", spy)
    assert _line(["close", "--worktree", "feat/x"], root, monkeypatch, capsys) == {
        "ok": True,
        "closed": [],
    }
    assert seen == [("feat/x", root)]
```

Run: `uv run pytest -q tests/test_dispatch.py -k close` — Expected: FAIL (`ImportError` `close_worktree`).

### Step 2: Produktion (grün)

`lean_herdr/workers/dispatch.py`:
1. Importe: `from lean_herdr.orders.orderlog import OrderLogError, lean_ctx_data_dir, read_events, state_dir, task_ids`
   (ersetzt den Einzelimport von `lean_ctx_data_dir`); `from lean_herdr.orders.orders import fold`.
2. `LOG_COMMANDS` und sein Kommentar werden:

```python
#: Words the positional slot takes INSTEAD of a role: no worker, no kind, no model. The
#: first four write into the log; `close` closes the panes of a branch (spec A 3.3).
#: Every other value is a role and builds one or waits for one.
LOG_COMMANDS = ("order", "answer", "cancel", "remember", "close")
```

3. Nach `LOG_COMMANDS`:

```python
#: What a teardown blocked by an open order runs first (spec A 3.3).
CANCEL_HINT = "close each with: lean-herdr dispatch cancel --task-id <id> --message <why>"
```

4. Direkt nach `remember_branch` (`@symbol remember_branch`), verbatim:

```python
def close_worktree(
    branch: str,
    *,
    herdr: Herdr,
    root: Path,
    raw: dict[str, Any],
    orders_dir: str | Path | None = None,
) -> dict[str, Any]:
    """`dispatch close --worktree <branch>`: close the panes of the branch's agents (spec A 3.3).

    The teardown's step between the merge and `wt remove`. The candidates are exact names,
    `agent_name(role, branch)` for every routed role and every `[roles.<role>]` table --
    never a suffix, which would hit `builder-x` and `builder-feat-x` alike. An open order
    to any of them closes nothing: `open_orders` names it, and `dispatch cancel` ends it.
    A pane's opencode server dies with the pane (M1). Idempotent. Raises only the
    SettingsError of a broken role table, which `main` answers as `config_error`.
    """
    roles = set(work_roles(raw).values()) | set(raw.get("roles") or {})
    names = {agent_name(role, branch, settings=settings_for(role, raw)) for role in roles}
    hits = {
        str(a["pane_id"]): str(a["name"])
        for a in herdr.agent_list()
        if a.get("name") in names and a.get("pane_id")
    }
    if not hits:
        return {"ok": True, "closed": []}
    try:
        directory = orders_dir if orders_dir is not None else state_dir(root)
        orders = [fold(read_events(t, orders=directory)) for t in task_ids(orders=directory)]
    except OrderLogError as exc:
        return {"ok": False, "error": str(exc)}
    agents = set(hits.values())
    blocking = sorted(o.id for o in orders if o.to_agent in agents and o.is_open)
    if blocking:
        return {"ok": False, "error": "open_orders", "task_ids": blocking, "hint": CANCEL_HINT}
    try:
        with layout.locked(root):
            released = layout.release(herdr, list(hits), cwd=root)
    except layout.LayoutError as exc:
        return {"ok": False, "error": str(exc)}
    closed = [{"agent": hits[pane], "pane": pane} for pane in released.closed]
    if released.failed:
        failed = [{"agent": hits[pane], "pane": pane} for pane in released.failed]
        return {"ok": False, "error": "pane_close_failed", "closed": closed, "failed": failed}
    return {"ok": True, "closed": closed}
```

5. Direkt vor `missing_flags`, verbatim:

```python
def _close_problem(args: argparse.Namespace) -> str | None:
    """`close` takes `--worktree` and nothing else (spec A 3.3)."""
    stray = _given(
        ("--kind", args.kind),
        ("--model", args.model),
        ("--role-file", args.role_file),
        ("--profile", args.profile),
        ("--timeout-ms", args.timeout_ms),
        ("--prereview", args.prereview or None),
        ("--task-id", args.task_id),
        ("--to", args.to),
        ("--after", args.after),
        ("--message", args.message),
        ("--from", args.from_agent),
        ("--key", args.key),
        ("--plan", args.plan),
        ("--step", args.step),
        ("--plan-task", args.plan_task),
        ("--spec", args.spec),
    )
    if stray:
        return f"`close` does not take {stray}"
    return None if args.worktree else "close needs --worktree"
```

6. In `missing_flags`, im `LOG_COMMANDS`-Zweig direkt nach dem `if args.waiting:`-Return:

```python
        if args.command == "close":
            return _close_problem(args)
```

7. In `main`, vor `elif args.waiting:`:

```python
            elif args.command == "close":
                result = close_worktree(args.worktree, herdr=Herdr(), root=root, raw=raw)
```

8. Parser: Hilfe von `command` endet auf `-- or order | answer | cancel | remember | close`; Hilfe von
   `--worktree` wird `"branch; the pane runs in its worktree -- with `close`, the branch whose panes close"`.

Run: `uv run pytest -q tests/test_dispatch.py tests/test_checkcmd.py` — Expected: PASS.

### Verify & Close

@call verify("lean_herdr/workers/dispatch.py tests/test_dispatch.py")
@call loc("workers/dispatch")
@call py_gate("lean_herdr/workers/dispatch.py tests/test_dispatch.py", "2121/2134 tests collected (13 deselected)")
@call commit("lean_herdr/workers/dispatch.py tests/test_dispatch.py", "feat(dispatch): close a branch's panes with dispatch close --worktree")
@phase-end

@phase "task-5"
## Task 5: `agent_gone`

**Files:** Modify `lean_herdr/workers/awaiting.py`, `lean_herdr/adapters/dialogs.py`,
`tests/test_dispatch_await.py`, `tests/test_dialogs.py`.

**Produces:** `blocked_dialog(herdr, *, pane=None, name=None, listing=None)`; `awaiting.GONE_ROUNDS = 2`;
Ergebnis `order_result(False, task_id, state=…, error="agent_gone"[, detail=…])` mit `bound`.

### Step 1: Tests (rot)

`tests/test_dialogs.py`, ans Dateiende:

```python
def test_a_listing_in_hand_is_read_instead_of_asking_herdr(herdr):
    h, proc = herdr
    proc.replies = {("agent", "read"): "Allow this command?\n"}
    listing = [{"name": "builder-feat", "pane_id": "w2:p2", "agent_status": "blocked"}]
    assert blocked_dialog(h, name="builder-feat", listing=listing) == "Allow this command?"
    assert not proc.called_with("agent", "list")
```

`tests/test_dispatch_await.py`:
1. Import `Completed` aus `tests.doubles`.
2. Fixture `herdr` (`:47-52`): die Reply wird
   `proc.replies = {("agent", "list"): {"result": {"agents": [{"name": WORKER, "pane_id": "w1:p6"}]}}}`, mit dem
   Kommentar darüber: `# The worker is listed: two answered rounds without it end in agent_gone (spec A 4).`
3. `test_timeout_for_a_gone_worktree_creates_nothing` (`:503-504`): `("agent", "list")` wird
   `{"result": {"agents": [{"name": WORKER, "pane_id": "w1:p6"}]}}` — der Test prüft die Diagnose nach der Frist,
   nicht einen verschwundenen Worker.
4. Ans Dateiende, verbatim:

```python
# -- agent_gone (spec A 4) ------------------------------------------------------------

GONE = {"result": {"agents": [{"name": "orch", "pane_id": "w1:p4"}]}}


def test_a_worker_missing_from_two_answered_rounds_is_agent_gone(herdr, tmp_path):
    _, proc = herdr
    proc.replies = {("agent", "list"): GONE}
    clock = iter([0.0, 0.0, 99.0])
    result = wait(
        herdr,
        tmp_path,
        created(),
        ("working", WORKER, {}),
        timeout_ms=1_000,
        now=lambda: next(clock),
    )
    assert result["ok"] is False and result["error"] == "agent_gone"
    assert result["state"] == "working" and "detail" not in result
    assert "bound" in result and result["bound"] is None


def test_one_round_without_the_worker_is_not_yet_agent_gone(monkeypatch, tmp_path):
    monkeypatch.setattr("lean_herdr.adapters.herdr.shutil.which", which_stub(True))
    back = {"result": {"agents": [{"name": WORKER, "pane_id": "w1:p6"}]}}
    proc = ScriptedProc(script={("agent", "list"): (0.0, [GONE, back, GONE])})
    clock = iter([0.0, 0.0, 0.0, 99.0])
    result = wait(
        (Herdr(runner=proc), proc), tmp_path, created(), timeout_ms=1_000, now=lambda: next(clock)
    )
    assert result["error"] == "no_reply"


def test_a_round_herdr_did_not_answer_counts_for_nothing(monkeypatch, tmp_path):
    monkeypatch.setattr("lean_herdr.adapters.herdr.shutil.which", which_stub(True))
    silent = Completed(returncode=1, stderr="server_not_running")
    proc = ScriptedProc(script={("agent", "list"): (0.0, [GONE, silent])})
    clock = iter([0.0, 0.0, 99.0])
    result = wait(
        (Herdr(runner=proc), proc), tmp_path, created(), timeout_ms=1_000, now=lambda: next(clock)
    )
    assert result["error"] == "no_reply"


def test_the_dialog_check_reads_the_rounds_listing(herdr, tmp_path):
    _, proc = herdr
    clock = iter([0.0, 0.0, 0.0, 99.0])
    wait(herdr, tmp_path, created(), timeout_ms=1_000, now=lambda: next(clock))
    lists = [c for c in proc.calls if c[1:3] == ["agent", "list"]]
    assert len(lists) == 4, "one per round, three rounds, and one after the deadline"


def test_agent_gone_carries_the_sessions_error_as_detail(herdr, tmp_path, monkeypatch):
    _, proc = herdr
    proc.replies = {("agent", "list"): GONE}
    monkeypatch.setattr(
        opencode_module, "last_error", lambda *a, **kw: "APIError: User not found. (401)"
    )
    clock = iter([0.0, 0.0, 99.0])
    result = wait(herdr, tmp_path, created(), timeout_ms=1_000, now=lambda: next(clock))
    assert result["error"] == "agent_gone"
    assert result["detail"] == "APIError: User not found. (401)"


def test_a_worker_that_was_never_built_ends_in_agent_gone_not_at_the_deadline(herdr, tmp_path):
    _, proc = herdr
    clock = iter([0.0, 0.0, 99.0])
    result = wait(
        herdr,
        tmp_path,
        created(to_agent="builder-never-built"),
        timeout_ms=300_000,
        now=lambda: next(clock),
    )
    assert result["error"] == "agent_gone"
    assert len([c for c in proc.calls if c[1:3] == ["agent", "prompt"]]) == 1
```

Run: `uv run pytest -q tests/test_dispatch_await.py tests/test_dialogs.py` — Expected: FAIL (u. a.
`blocked_dialog() got an unexpected keyword argument 'listing'`, `agent_gone`-Tests).

### Step 2: Produktion (grün)

`lean_herdr/adapters/dialogs.py`, `blocked_dialog` (`@symbol blocked_dialog`) wird:

```python
def blocked_dialog(
    herdr: Herdr,
    *,
    pane: str | None = None,
    name: str | None = None,
    listing: list[dict[str, Any]] | None = None,
) -> str | None:
    """The last screen lines of an agent that waits for a human -- None for every other state.

    Found by `pane` at the start, where the pane is all there is, and by `name`
    while waiting, where the order names the worker. `blocked` is herdr's own
    verdict (`agent list`); the text comes from `agent read --source detection`,
    the snapshot that verdict was made on. `listing` is an `agent list` the caller
    already holds -- the wait reads one per round and hands it on, so no second one
    is asked for. Reads only: the dialog is reported, never answered.
    """
    if pane is None and name is None:
        return None
    for agent in herdr.agent_list() if listing is None else listing:
        hit = agent.get("pane_id") == pane if pane is not None else agent.get("name") == name
        if not hit:
            continue
        if agent.get("agent_status") != BLOCKED:
            return None
        return dialog_text(herdr, str(agent.get("pane_id") or pane or ""))
    return None
```

`lean_herdr/workers/awaiting.py`:
1. Nach `POLL_INTERVAL_S`:

```python
#: `agent_gone` after this many answered rounds in a row without the worker (spec A 4).
GONE_ROUNDS = 2
```

2. Nach `verdict`, verbatim:

```python
def _listing(herdr: Herdr) -> list[dict[str, Any]] | None:
    """This round's `herdr agent list` -- None when herdr did not answer (M5).

    Raw, like `start_orchestrator`'s `workspace list`: `Herdr.agent_list()` turns a dead
    socket into `[]`, which would read as every agent gone.
    """
    result = herdr.run("agent", "list").get("result")
    agents = result.get("agents") if isinstance(result, dict) else None
    return [a for a in agents if isinstance(a, dict)] if isinstance(agents, list) else None
```

3. In `await_task`: `has_rung, captured, rang_at = False, False, 0.0` wird
   `has_rung, captured, rang_at, missing = False, False, 0.0, 0`.
4. Die Zeile `dialog = blocked_dialog(herdr, name=name)` samt ihrem `if dialog is not None:`-Block wird ersetzt
   durch (der Return für `agent_blocked` bleibt wörtlich):

```python
            # One `agent list` per round, read raw: a round herdr did not answer counts for
            # nothing, two answered rounds in a row without the worker end the wait (spec
            # A 4) -- a pane closed by hand, a crash, a worker never built. The same listing
            # tells a dialog, BEFORE the bell: `agent prompt` types into the pane, and typed
            # into a dialog it would answer it.
            listing = _listing(herdr)
            if listing is not None:
                missing = 0 if any(a.get("name") == name for a in listing) else missing + 1
                if missing >= GONE_ROUNDS:
                    worker = _worker_root(req.worktree, herdr=herdr, root=root)
                    detail = opencode.last_error(
                        herdr, req.kind, name, listing, worker, role=req.role, rang_at=rang_at
                    )
                    gone = {"detail": detail} if detail else {}
                    return (
                        result := order_result(
                            False, req.task_id, state=state, error="agent_gone", **gone
                        )
                    )
            dialog = blocked_dialog(herdr, name=name, listing=listing or [])
            if dialog is not None:
                return (
                    result := order_result(
                        False, req.task_id, state=state, error="agent_blocked", dialog=dialog
                    )
                )
```

5. Docstring von `await_task`, letzter Absatz ergänzen: „A worker missing from two answered rounds of `agent list`
   in a row ends the wait with `agent_gone` -- `detail` carries its session's error when there is one.“

Run: `uv run pytest -q tests/test_dispatch_await.py tests/test_dialogs.py tests/test_dispatch_prereview.py` — Expected: PASS.

Ein weiterer Test in `tests/test_dispatch_await.py`, der jetzt `agent_gone` statt seiner Erwartung bekommt, weil
sein Fake den Worker nicht listet: der Worker (`{"name": <to_agent der Order>, "pane_id": "w1:p6"}`) kommt in
diese Liste; keine Erwartung ändert sich; im Bericht nennen. Alles andere: BLOCKED.

### Verify & Close

@call verify("lean_herdr/workers/awaiting.py lean_herdr/adapters/dialogs.py")
@call py_gate("lean_herdr/workers/awaiting.py lean_herdr/adapters/dialogs.py tests/test_dispatch_await.py tests/test_dialogs.py", "2128/2141 tests collected (13 deselected)")
@call commit("lean_herdr/workers/awaiting.py lean_herdr/adapters/dialogs.py tests/test_dispatch_await.py tests/test_dialogs.py", "feat(await): end the wait with agent_gone once the worker is missing twice")
@phase-end

@phase "task-6"
## Task 6: Templates, `workspace check`, README, INSTALL, Kopien

**Files:** Modify `lean_herdr/templates/roles/orchestrator.md`, `lean_herdr/templates/opencode.jsonc`,
`lean_herdr/templates/config.toml`, `lean_herdr/workspace/checkcmd.py`, `README.md`, `INSTALL.md`,
`tests/test_role_prohibitions.py`, `tests/test_config_files.py`, `tests/test_worker_permissions.py`,
`tests/test_checkcmd.py`; die Kopien `.lean-ctx/lean-herdr/roles/orchestrator.md`,
`.lean-ctx/lean-herdr/config.toml`, `opencode.jsonc`, `.lean-ctx/lean-herdr/templates.lock.json` über `@call copies()`.
`lean_herdr/templates/claude/orchestrator.json` bleibt: es enthält kein `herdr workspace close`.
Eingerückte Codeblöcke (vier Leerzeichen statt Zaun) sind verbatim ohne diese vier Leerzeichen zu übernehmen.

Alle Textänderungen: `ctx_read mode=anchored` → `ctx_patch`.

### Step 1: Tests (rot)

`tests/test_role_prohibitions.py`:
1. Der Eintrag `:349-353` (``"`<id>` is the worker's `open_workspace_id` …"``) wird durch zwei Einträge ersetzt:

```python
    (
        "orchestrator.md",
        "`<id>` is `$HERDR_WORKSPACE_ID`, the run's workspace: herdr sets it in every pane, yours included.",
        "A 3.4: the escalation token lands on the run's workspace",
    ),
    (
        "orchestrator.md",
        "`agent_gone` means the worker's pane is gone",
        "A 4: a vanished worker is an escalation, never a rebuild",
    ),
```

2. Beschreibung des Eintrags `:339-343`: `"E4: the worktree goes only once its workspace is closed"` wird
   `"A 3.4: the worktree goes only once its panes are closed"`.
3. `test_the_teardown_merges_with_the_workspace_open_and_removes_after_closing_it` (`:427-451`) wird:

    @pytest.mark.parametrize(
        ("start", "end", "close", "remove"),
        [
            pytest.param(
                "## Teardown and merge",
                "## Plan mode",
                "lean-herdr dispatch close --worktree <branch>",
                "wt -C <repo_root> remove <branch> --yes",
                id="single task",
            ),
            pytest.param(
                "**Teardown for a plan -- no squash.**",
                "## Termination",
                "lean-herdr dispatch close --worktree plan/<slug>",
                "wt -C <repo_root> remove plan/<slug> --yes",
                id="plan",
            ),
        ],
    )
    def test_the_teardown_merges_with_the_panes_standing_and_removes_after_closing_them(
        start, end, close, remove
    ):
        """A 3.4: merge with `--no-remove`, `dispatch close`, only then `wt remove` -- in both."""
        section = _normalized("orchestrator.md").split(start, 1)[1].split(end, 1)[0]
        merge = section.index("wt -C <path> merge main --yes --no-commit --no-remove")
        assert merge < section.index(close) < section.index(remove), section
        assert "herdr workspace close" not in section

`tests/test_config_files.py`, `test_orchestrator_may_dispatch_wt_and_three_herdr_subcommands` (`:45-55`) wird:

```python
def test_orchestrator_may_dispatch_wt_and_two_herdr_subcommands():
    bash = opencode()["agent"]["orchestrator"]["permission"]["bash"]
    assert bash["lean-herdr dispatch *"] == "allow"
    assert bash["wt *"] == "allow"
    assert "herdr *" not in bash, "E3: no herdr agent, no herdr pane"
    assert "herdr workspace close *" not in bash, "A 3.4: dispatch close closes a branch's panes"
    for pattern in ("herdr worktree list *", "herdr workspace report-metadata *"):
        assert bash[pattern] == "allow", pattern
```

`tests/test_worker_permissions.py:56-61`: der Kommentar wird
`#: What the orchestrator may run of herdr: find the worktree, set `esc=`.`; `"herdr workspace close *",` entfällt.

`tests/test_checkcmd.py`, direkt nach `test_what_stops_up_or_dispatch_is_an_error`:

```python
def test_direction_and_ratio_are_named_as_keys_without_effect(monkeypatch, repo, snapshot):
    initialised(monkeypatch, repo)
    monkeypatch.setattr("shutil.which", which_stub(False))
    (repo / SETTINGS_PATH).write_text(
        '[default]\nratio = 0.4\n\n[roles.reviewer]\ndirection = "down"\n', encoding="utf-8"
    )
    warnings = workspace_check(root=repo)["warnings"]
    tail = "has no effect any more -- the run's layout places every pane (README: One workspace per run)"
    assert f"[default].ratio {tail}" in warnings
    assert f"[roles.reviewer].direction {tail}" in warnings
```

Run: `uv run pytest -q tests/test_role_prohibitions.py tests/test_config_files.py tests/test_worker_permissions.py tests/test_checkcmd.py` — Expected: FAIL.

### Step 2: `workspace check` (A10)

`lean_herdr/workspace/checkcmd.py`, direkt nach `_claude_trust_warnings` (`@symbol _claude_trust_warnings`):

```python
def _layout_key_warnings(data: dict[str, Any]) -> list[str]:
    """`direction` and `ratio` wherever config.toml sets them: still valid, no longer read (A10).

    `dispatch` places every pane by the run's layout and `workspace up` builds it; a key
    that silently does nothing is what `check` exists to name.
    """
    roles = data.get("roles") or {}
    blocks = [("default", data.get("default"))]
    blocks += [(f"roles.{role}", block) for role, block in sorted(roles.items())]
    return [
        f"[{where}].{key} has no effect any more -- the run's layout places every pane "
        "(README: One workspace per run)"
        for where, block in blocks
        if isinstance(block, dict)
        for key in ("direction", "ratio")
        if key in block
    ]
```

In `workspace_check` nach `+ _claude_trust_warnings(base, data)` die Zeile `+ _layout_key_warnings(data)`.

### Step 3: Templates

`lean_herdr/templates/opencode.jsonc:45`: die Zeile `"herdr workspace close *": "allow",` entfällt.

`lean_herdr/templates/config.toml`:
- `:10` wird `# direction = "right"          # no effect since one workspace per run (README)`
- `:11` wird `# ratio = 0.5                  # no effect since one workspace per run (README)`
- `:25` (`# direction = "down"` unter `[roles.builder]`) und `:30` (`# ratio = 0.3` unter `[roles.reviewer]`)
  entfallen.

`lean_herdr/templates/roles/orchestrator.md`:

1. Der Abschnitt von `## Teardown and merge — this order, not another` bis vor `**`--no-commit` skips the commit AND
   the squash.**` wird:

```
## Teardown and merge — this order, not another

Merge while the worker's panes still stand, close them, and only then remove
the worktree. `--no-remove` keeps the checkout standing through the merge, so
no pane loses its cwd: the worktree goes only once no pane runs in it any more.
An agent whose cwd disappears leaves a pane in an undefined state -- a mistake
you only notice in operation.

    1. Check: verdict=result, not reject
    2. Resolve the path WHILE the worktree still exists:
         herdr worktree list --cwd <repo_root>
       Read the JSON answer yourself: under `result.worktrees`, find the
       entry whose `branch` is your branch and take its `path`. Do not pipe
       the answer through another program.
       Of `herdr` you run `worktree list` and `workspace report-metadata`,
       nothing else; beyond that only `wt`, `git`, `lean-herdr dispatch` and
       `lean-herdr plan next | show`.
    3. wt -C <path> step squash --stage none --yes
    4. wt -C <path> merge main --yes --no-commit --no-remove
    5. lean-herdr dispatch close --worktree <branch>
    6. wt -C <repo_root> remove <branch> --yes

```

2. Die zwei Absätze `**If step 3 or step 4 fails, the teardown ends there.** …` und
   `**If step 5 fails, `main` is merged and the workspace is still open.** …` werden:

```
**If step 3 or step 4 fails, the teardown ends there.** You close NO pane and
you remove NOTHING: set `esc=` on the run's workspace and escalate with `wt`'s
own error text. The panes still standing are wanted: they are exactly the
state in which a human can look at what the squash or the merge would not take.

**If step 5 fails, `main` is merged and the worker's panes still stand.** Do
not run step 6 -- the panes would lose their cwd. Set `esc=` and escalate with
the answer's own text. `open_orders` names orders still open to the branch's
workers: name them and `lean-herdr dispatch cancel` in the escalation -- the
human decides whether they end.
```

3. Im Plan-Teardown werden Schritt 1 und 3:

```
    1. herdr worktree list --cwd <repo_root> -> `path` of plan/<slug>
```

```
    3. lean-herdr dispatch close --worktree plan/<slug>
```

4. Der Abschnitt `## Escalation`: der erste Absatz wird

```
Escalate on: twice `reject`, `agent_error` (no retry — a 401 is a 401 the
second time too), `agent_blocked`, `agent_gone`, a second `no_reply`, a failed
`pre-merge` hook, a failed `wt step squash`, `✗ Cannot merge with --no-commit`,
and a failed `lean-herdr dispatch close`.
```

   Nach dem Absatz über `agent_blocked` (endet „the dialog is the human's to answer.“) neu:

```
`agent_gone` means the worker's pane is gone -- almost always a human closed
it. You build no new worker for that order and you do not wait again: the
human decides. `detail`, when the answer carries it, is the error the worker's
session ended on; put it into the escalation verbatim. Name the way back too:
`lean-herdr dispatch --work <work> --worktree <branch>` builds a worker of the
same name, and `lean-herdr report next` hands it the open order.
```

   Die zwei Zeilen „`<id>` is the worker's `open_workspace_id` from `herdr worktree list --cwd <repo_root>`, the
   entry whose `branch` is the worker's branch.“ werden:

```
`<id>` is `$HERDR_WORKSPACE_ID`, the run's workspace: herdr sets it in every pane, yours included.
```

   `Last state: <no_reply | agent_error | agent_blocked | reject×2>` wird
   `Last state: <no_reply | agent_error | agent_blocked | agent_gone | reject×2>`.

Run: `uv run pytest -q tests/test_role_prohibitions.py tests/test_config_files.py tests/test_worker_permissions.py tests/test_checkcmd.py tests/test_roles.py` — Expected: PASS
(`test_config_files` und `test_worker_permissions` lesen die Kopie `opencode.jsonc` erst nach Step 5 richtig —
rot bis dahin ist erwartet, danach nicht mehr).

### Step 4: README und INSTALL

`README.md`:
- „How it works“, Schritt 2 (`:26-29`): „worktrunk creates the worktree, Herdr opens a workspace on it, and the agent
  starts in a pane there.“ wird „worktrunk creates the worktree, and the agent starts in a pane of the run's
  workspace with the worktree as its directory (see [One workspace per run](#one-workspace-per-run)).“
- Schritt 5 (`:40-42`): „Only then does it close the worktree's workspace, and only after that does `wt remove` take
  the worktree -- no pane ever loses its directory, and a merge that fails leaves the workspace open for you to look
  at.“ wird „Only then does `lean-herdr dispatch close --worktree <branch>` close the branch's panes, and only after
  that does `wt remove` take the worktree -- no pane ever loses its directory, and a merge that fails leaves the
  panes standing for you to look at.“
- Plan-Modus, Punkt 5 (`:65-66`): „merge, close the workspace, remove the worktree.“ wird „merge, close the branch's
  panes, remove the worktree.“
- „Dialogs in worker panes“ (`:84-85`): „`worktree list`, `workspace close` and `workspace report-metadata`“ wird
  „`worktree list` and `workspace report-metadata`“.
- Neuer Abschnitt direkt vor `### A server in each opencode pane`:

```markdown
### One workspace per run

Every agent of a run shares one Herdr workspace, in three columns:

    +------------+----------+------------------------+
    |            | agent    | reviewer               |
    |   orch     +----------+                        |
    |            | agent    +------------------------+
    |            |          | reviewer               |
    +------------+----------+------------------------+
        ~30 %       ~20 %            ~50 %

`lean-herdr workspace up` -- and the keystroke -- builds this skeleton before the orchestrator
starts, in a workspace with exactly one pane: `orch` left, a placeholder `lean-herdr: agents` in
the middle and `lean-herdr: reviewers` on the right. The right column takes every role behind a
work whose name has `review` as a dash-separated part (`review`, `plan-review`, `review-final`);
every other role goes in the middle. The first agent of a column takes its placeholder's place,
every further one splits the column's tallest pane in half; when the last one goes, a placeholder
holds the column open again. A worker with `--worktree` runs in this workspace with the worktree
as its directory -- `dispatch` opens no workspace per branch any more.

`dispatch` finds the run's workspace in this order: the one `orch` runs in, else the one of the
repository, else a new one with the skeleton and an empty slot `lean-herdr: orch` that a later
`workspace up` fills. A layout rebuilt by hand is not repaired: `dispatch` then splits the largest
pane and answers `"layout": "degraded"`, and `workspace up` in a workspace of several panes and no
free slot does the same. `direction` and `ratio` in the config have no effect any more; `focus`
still does.

Worker panes stay until the teardown and take the next order after `/clear`.
`lean-herdr dispatch close --worktree <branch>` closes the panes of that branch's agents, and an
opencode server dies with its pane; while one of them holds an open order it closes nothing and
answers `open_orders` -- `lean-herdr dispatch cancel` ends such an order. A worker whose pane is
gone -- closed by hand, crashed -- ends `dispatch --await` with `agent_gone` once it is missing
from two rounds of `herdr agent list` in a row, with `detail` when its session left an error; the
orchestrator escalates it and builds nothing anew.
```

- „After an update“ (`:516-541`), neuer letzter Absatz:

```markdown
One workspace per run: after `workspace init --update` the orchestrator's prompt tears down with
`lean-herdr dispatch close --worktree <branch>` instead of `herdr workspace close`. Close the
project's old workspace and every branch workspace, then run `lean-herdr workspace up`: the
skeleton is only built in a workspace with exactly one pane, and in any other the layout runs
`degraded`. `direction` and `ratio` in `config.toml` have no effect any more; `workspace check`
names every place they are set.
```

`INSTALL.md:21` wird:

```markdown
| Herdr plugin `devashish2203/herdr-worktrunk` | optional: `dispatch` needs it no longer -- lean-herdr runs no `herdr worktree open`, and `wt switch` opens no workspace (measured); it needs `fzf` and `jq` | `herdr plugin install devashish2203/herdr-worktrunk` |
```

### Step 5: Kopien dieses Repos

@call copies()

Run: `uv run pytest -q tests/test_role_prohibitions.py tests/test_config_files.py tests/test_worker_permissions.py tests/test_checkcmd.py tests/test_templates.py` — Expected: PASS.

### Verify & Close

@call verify("lean_herdr/templates/roles/orchestrator.md lean_herdr/templates/opencode.jsonc lean_herdr/templates/config.toml lean_herdr/workspace/checkcmd.py README.md INSTALL.md")
@call loc("workspace/checkcmd")
@call py_gate("lean_herdr/workspace/checkcmd.py tests/test_role_prohibitions.py tests/test_config_files.py tests/test_worker_permissions.py tests/test_checkcmd.py", "2130/2143 tests collected (13 deselected)")
@call commit("lean_herdr/templates/roles/orchestrator.md lean_herdr/templates/opencode.jsonc lean_herdr/templates/config.toml lean_herdr/workspace/checkcmd.py README.md INSTALL.md tests/test_role_prohibitions.py tests/test_config_files.py tests/test_worker_permissions.py tests/test_checkcmd.py .lean-ctx/lean-herdr/roles/orchestrator.md .lean-ctx/lean-herdr/config.toml .lean-ctx/lean-herdr/templates.lock.json opencode.jsonc", "feat(templates): tear down with dispatch close, escalate agent_gone, name layout keys without effect")
@phase-end

@phase "task-7"
## Task 7: Abnahme (Controller, Spec §10)

Führt der Controller im Worktree des Plans selbst aus, nicht als Subagent.

1. Run: `uv run pytest -q` — Expected: PASS.
2. Run: `uv run ruff check .` und `uv run ruff format --check .` — Expected: keine Befunde.
3. Run: `uv run ty check` — Expected: keine Befunde.
4. Run: `uv run pytest -q --co` — Expected, letzte Zeile: `2130/2143 tests collected (13 deselected)`.
5. Integration (echter herdr, legt einen Wegwerf-Workspace an und schließt ihn wieder): vorher dem Operator sagen, dass
   kurz ein Workspace „lean-herdr layout probe“ erscheint. Run:
   `uv run pytest -q -m integration tests/test_layout.py` — Expected: `1 passed`. Ein `skipped` (kein herdr-Server)
   zählt nicht als bestanden: dem Operator melden.
6. @call loc("workers/layout workers/dispatch workers/awaiting adapters/worktree adapters/herdr adapters/dialogs workspace/workspace workspace/checkcmd herdrplugin/handlers")
7. Run: `git grep -n -e "worktree open" -e "workspace close" -e "--current" -e "open_workspace_id" -- lean_herdr .lean-ctx/lean-herdr opencode.jsonc`
   — Expected: nur `lean_herdr/adapters/herdr.py` (`workspace_close`-Methode, `--current` im `pane_split`-Docstring
   und -Code) und nichts in Rollen-Prompts oder Rechten. Jede andere Fundstelle nennen.
8. Bericht an den Operator: Testzahlen, LOC, Integrationsergebnis. Danach der Merge nach `main`
   (lmd-finishing-a-development-branch), dann Task 8.
@phase-end

@phase "task-8"
## Task 8: Nach dem Merge — Installation, `init --update`, neues Gerüst (Controller)

Führt der Controller selbst aus, erst wenn der Branch in `main` gemergt ist, im Haupt-Checkout
(`/home/tholo/Scripts/lean-herdr`, `git rev-parse --abbrev-ref HEAD` = `main`), nicht im Worktree des Plans und nicht
als Subagent. Schritte 4 bis 7 greifen in den herdr des Operators ein: vorher fragen, mit der Liste aus Schritt 5.

1. Installation auf den Stand von `main` (INSTALL.md, „Updating“). Run:
   `uv tool install --reinstall "lean-herdr @ git+file:///home/tholo/Scripts/lean-herdr@main"`
   — Expected: ohne Fehler. Danach `lean-herdr dispatch close --worktree x` — Expected: eine JSON-Zeile mit
   `"ok": true` (der neue Befehl ist installiert; ohne Agent `closed: []`).
2. Run (Haupt-Checkout): `lean-herdr workspace init --update` — Expected: `"ok": true`; unter `written` stehen
   `.lean-ctx/lean-herdr/roles/orchestrator.md` und `opencode.jsonc`, sofern Task 6 sie nicht schon auf `main`
   gebracht hat (dann `current`). Ein Eintrag `edited`, `diverged` oder `unknown`: nicht überschreiben, dem Operator
   nennen. Geänderte Dateien sind Teil des Stands auf `main`: `git status --short` prüfen und, falls etwas geändert
   wurde, mit `git commit -m "chore(templates): refresh copies after workspace init --update"` committen.
3. Run: `lean-herdr workspace check` — Expected: `"ok": true`; keine Zeile `… has no effect any more …`. Steht eine
   da, dem Operator die Stelle in `.lean-ctx/lean-herdr/config.toml` nennen (Schlüssel `direction`/`ratio`
   entfernen ist seine Entscheidung).
4. Laufenden Orchestrator prüfen. Run: `herdr agent list` — steht dort `orch`, fragen, ob er beendet werden darf:
   Schritt 5 schließt seinen Workspace, und `workspace up` startet sonst keinen neuen (`already_running`).
5. Alte Workspaces bestimmen. Run: `herdr workspace list` und `herdr pane list`. Kandidaten sind der Workspace des
   Projekts (`worktree.checkout_path` = Haupt-Checkout oder ein Pane mit diesem `cwd`) und jeder Branch-Workspace
   (Label ist ein Branch, `worktree.checkout_path` liegt unter einem Worktree dieses Repos laut
   `herdr worktree list --cwd /home/tholo/Scripts/lean-herdr`). Die Liste dem Operator zeigen und seine Freigabe
   abwarten. **Nie** den Workspace schließen, in dem diese Sitzung selbst läuft (`$HERDR_WORKSPACE_ID` der eigenen
   Shell): Ist er ein Kandidat, macht der Operator Schritt 7 selbst (siehe dort).
6. Nach Freigabe je Kandidat: `herdr workspace close <id>` — Expected: kein Fehler. Danach `herdr workspace list`:
   keiner der Kandidaten steht mehr da.
7. Steht diese Sitzung selbst in einem Kandidaten-Workspace, fände `workspace up` ihn wieder (Pane mit dem `cwd` des
   Repos) und liefe `degraded`: dann dem Operator übergeben — eigenen Workspace schließen, in einer Shell außerhalb
   `cd /home/tholo/Scripts/lean-herdr && lean-herdr workspace up`, Prüfung wie unten — und Schritt 8 mit diesem
   Hinweis abschließen. Sonst Run (Haupt-Checkout): `lean-herdr workspace up` — Expected: `"ok": true`, `"workspace"` ist ein neuer Workspace,
   kein Schlüssel `"layout"` (ein `"layout": "degraded"` heißt: der gefundene Workspace hatte mehr als einen Pane —
   Schritt 5 prüfen). `herdr pane list --workspace <workspace>` zeigt genau drei Panes mit den Labels
   `lean-herdr: orch`, `lean-herdr: agents`, `lean-herdr: reviewers`.
8. Bericht an den Operator: installierte Version, Ergebnis von `init --update` und `check`, geschlossene Workspaces,
   neuer Workspace mit Gerüst. Die Praxis zeigt der nächste Lauf (Spec §10, letzte vier Punkte).
@phase-end
