@lean-md
consumer: ai
crp: compact

@var test_cmd default="uv run pytest -q" desc="project test runner command"
@var lint_cmd default="uv run ruff check ." desc="project lint gate"
@import .lean-ctx/lean-md/plan-recipes /

@define py_gate(paths)
<!-- Python pre-commit bar: import sort, ruff format, ruff check, ty check, index, collected count, full test suite -->
1. Run: `uv run ruff check --select I --fix {{ paths }}` — sortiert die Importe (I001); neue Pfade ändern die Reihenfolge.
2. Run: `uv run ruff format {{ paths }}`
3. Run: `uv run ruff check .` — Expected: keine Befunde.
4. Run: `uv run ruff format --check .` — Expected: keine Befunde.
5. Run: `uv run ty check` — Expected: keine Befunde.
6. Run: `git add --intent-to-add {{ paths }}` — `tests/test_language.py` liest `git ls-files`; neue Dateien müssen im Index stehen.
7. Run: `uv run pytest -q --co` — Expected, letzte Zeile: `2055/2067 tests collected (12 deselected)` (ab Task 9: `2059/2071`). Eine andere Zahl heißt: ein Test fehlt oder wird nicht mehr gesammelt → nicht committen, BLOCKED.
8. Run: `uv run pytest -q` — Expected: PASS.
@define-end

@define move(pkg, mods, files)
<!-- Move modules into a new subpackage: empty __init__, git mv, ONE anchored rewrite pass over every old reference -->
1. Die leere Datei `lean_herdr/{{ pkg }}/__init__.py` anlegen, 0 Bytes, ohne Docstring (P3, wie `lean_herdr/providers/__init__.py`), mit dem Werkzeug zum Anlegen von Dateien. Run: `git add lean_herdr/{{ pkg }}/__init__.py`
2. Run: `git mv {{ files }} lean_herdr/{{ pkg }}/`
3. Fundstellen suchen, VOR der ersten Änderung. Jetzt ist jeder Treffer ein alter Verweis, denn noch nennt niemand das neue Paket:
   `ctx_search` mit `anchored=true`, `paths=["lean_herdr", "tests"]`, `max_results=400`, Muster
   `lean_herdr[./]({{ mods }})\b|from lean_herdr import [^\n]*\b({{ mods }})\b`.
   Meldet das Ergebnis eine Kappung: getrennt über `lean_herdr` und `tests` suchen.
4. Jede Fundstelle genau einmal umschreiben, mit `ctx_patch` (`ops[]`, anker-basiert). Kein `replace_all`, kein `sed`:
   - `lean_herdr.X` → `lean_herdr.{{ pkg }}.X`. Das gilt für Kopf-Importe, Importe im Aufruf, `patch`- und `monkeypatch.setattr`-Ziele, `importlib.import_module`-Strings, Code-Strings in `subprocess`-Aufrufen, Docstrings und Kommentare.
   - `from lean_herdr import X` (auch `X as Y`) → `from lean_herdr.{{ pkg }} import X`. Nennt die Zeile auch Namen, die nicht zu diesem Paket gehören: nur die Namen dieses Pakets in eine eigene Zeile `from lean_herdr.{{ pkg }} import …` ziehen, der Rest bleibt stehen.
   - `lean_herdr/X.py` → `lean_herdr/{{ pkg }}/X.py`. Ausnahme sind die Testdaten `lean_herdr/llm.py` in `tests/test_llm.py` (:35, :366, :398, :552) und `lean_herdr/digest.py` in `tests/test_digest.py` (:17, :31). Das sind Diffstat-Zeilen, sie bleiben (Spec §3).
   Ein zweiter Durchlauf auf einer Datei beginnt mit `@call proof(...)`, nie mit `replace_all`. Bei `llm`, `plan`, `workspace` und `orders` ist der alte Pfad ein Präfix des neuen, eine zweite Ersetzung würde ihn verdoppeln.
5. Run: `git add -A lean_herdr tests`, dann `git diff --cached -M --summary`. Expected: je verschobenem Modul eine Zeile `rename lean_herdr/{ => {{ pkg }}}/<name>.py (NN%)` und `create mode 100644 lean_herdr/{{ pkg }}/__init__.py`. Keine Zeile `delete mode`.
@define-end

@define proof(mods)
<!-- The three searches after a move: no old dotted path, no import trap, no old slash path. git grep, since ctx_search has no look-around -->
Jede Suche über `ctx_shell` im Root des Worktrees. Expected je: keine Ausgabe, `[exit:1]`.
1. Punkt-Pfade, alte und halb umgeschriebene. Ein neuer Pfad `lean_herdr.orders.orderlog` ist ausgenommen, ein veralteter wie `lean_herdr.llm.prereview_result` nicht:
   Run: `git grep -nP 'lean_herdr\.({{ mods }})\b(?!\.({{ mods }})\b|\s+import\s+({{ mods }})\b)' -- lean_herdr tests`
2. Import-Falle:
   Run: `git grep -nE 'from lean_herdr import .*\b({{ mods }})\b' -- lean_herdr tests`
3. Schrägstrich-Pfade:
   Run: `git grep -nE 'lean_herdr/({{ mods }})\.py' -- lean_herdr tests`
   Ausnahme: Suche 3 findet genau die Testdaten aus `@call move` Schritt 4, sobald `llm` oder `digest` in der Liste steht. Suche 1 findet genau die Zeile `"lean_herdr.orders",` in `tests/test_opencode.py`, sobald `orders` in der Liste steht (der Paketname in der Menge geladener Module, Task 2).
@define-end

@define loc(names)
<!-- Production LOC (physical minus blank, comment and docstring lines); no names = every file under lean_herdr/ -->
Die Datei `/tmp/lh-a0/lh-loc.py` anlegen (eine vorhandene überschreiben), mit dem Werkzeug zum Anlegen von Dateien. Ein Skript statt `python -c` oder Heredoc, weil die Shell-Allowlist beides nicht durchlässt:

    """lh-loc.py [NAME...] -- production LOC of lean_herdr modules; without a NAME, of every file."""

    import ast
    import io
    import sys
    import tokenize
    from pathlib import Path


    def prod_loc(path):
        src = path.read_text(encoding="utf-8")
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


    names = sys.argv[1:]
    paths = [Path(f"lean_herdr/{name}.py") for name in names] or sorted(Path("lean_herdr").rglob("*.py"))
    for path in paths:
        print(path, prod_loc(path))

Run (im Root des Worktrees): `uv run python /tmp/lh-a0/lh-loc.py {{ names }}`
@define-end

@define copies()
<!-- Re-render the checked-in template copies and the lock in THIS worktree, without the opencode warm-up -->
Nicht `uv run lean-herdr workspace init --update`. Das findet seine Wurzel über `git rev-parse --git-common-dir`, würde also aus einem verknüpften Worktree in den Haupt-Checkout schreiben. Außerdem kann sein Aufwärmen unter opencode 2.0 den geteilten Hintergrund-Service starten.

1. Die Datei `/tmp/lh-a0/lh-copies.py` anlegen (eine vorhandene überschreiben), mit dem Werkzeug zum Anlegen von Dateien:

       """Re-render this worktree's template copies and lock -- no warm-up, no main checkout."""

       import json
       from pathlib import Path

       from lean_herdr.workspace import initcmd

       initcmd._warm_opencode = lambda root, **_: False
       # No `lean-md skill install`: the seeds and `.lean-ctx/lean-md.lock` stay as committed.
       initcmd._install_lean_md = lambda root, **_: {"installed": [], "error": None}
       print(json.dumps(initcmd.workspace_init(root=Path.cwd(), update=True)))

2. Run (im Root des Worktrees): `uv run python /tmp/lh-a0/lh-copies.py`
3. Expected: eine JSON-Zeile mit `"ok": true` und `"root"` = `git rev-parse --show-toplevel` (dieser Worktree). Unter `templates` steht kein Eintrag `edited`, `diverged` oder `unknown`. Sonst den Eintrag im Bericht nennen und mit BLOCKED enden.
4. Run: `uv run pytest -q tests/test_templates.py` — Expected: PASS.
@define-end

# lean-herdr: Paketstruktur (Teil A0) — Implementierungsplan

Spec: `docs/specs/2026-09-27-lean-herdr-pakete-design.md` v1.0 (P1–P9, §2–§10).
Render je Task: `lean-md render docs/lean-md/plans/2026-09-27-lean-herdr-pakete.lmd.md --phase task-N`.

**Hinweis an den Controller:** Diese Plandatei wird auf `main` committet, bevor der Worktree des Plans entsteht
(Spec §0: A0 läuft in einem eigenen Worktree). Alle Tasks laufen in diesem Worktree, streng in ihrer
Nummernfolge, denn jede Task baut auf den Pfaden der vorigen auf. Task 10 führt der Controller selbst aus. Für
Schritt 7 von Task 10 muss die Session mit `PATH="$PWD/.lean-ctx/lean-herdr/bin:$PATH"` gestartet sein (Spec
§8.1).

## Goal

27 der 30 Module unter `lean_herdr/` ziehen per `git mv` in sieben neue Unterpakete. Dazu wandert der Warte-Modus
aus `dispatch.py` nach `workers/awaiting.py`. Das Verhalten ändert sich nicht, kein Test fällt weg, und die Zahl
der gesammelten Tests bleibt bis Task 8 gleich. Task 9 fügt vier Tests dazu, die die Struktur festhalten.

- **Task 1:** `adapters/`: herdr, opencode, export, openrouter, leanctx, bus, join, worktree, dialogs
- **Task 2:** `orders/`: orderlog, orders, ordercmd, report
- **Task 3:** `workers/`: dispatch (nur Umzug)
- **Task 4:** `workers/awaiting.py`: der Warte-Modus zieht aus `dispatch.py` aus (Spec §5)
- **Task 5:** `plan/`: plan, planrun, plancmd
- **Task 6:** `workspace/`: workspace, initcmd, checkcmd, templating, dazu `TEMPLATES` nach P6
- **Task 7:** `llm/`: llm, catalog, dazu der Kommentar im Config-Template
- **Task 8:** `herdrplugin/`: `__main__` → `main`, handlers, digest, config, dazu der Einzeiler `lean_herdr/__main__.py`
- **Task 9:** die neuen Tests aus Spec §7
- **Task 10:** Abnahme (Controller)

## Architecture

```
lean_herdr/adapters/{__init__,herdr,opencode,export,openrouter,leanctx,bus,join,worktree,dialogs}.py  (Task 1)
lean_herdr/orders/{__init__,orderlog,orders,ordercmd,report}.py                                      (Task 2)
lean_herdr/workers/{__init__,dispatch}.py                                                            (Task 3)
lean_herdr/workers/awaiting.py   + AwaitRequest, verdict, _worker_root, _result_for_state,
                                   await_task, POLL_INTERVAL_S, WAKE_PROMPT, VERDICT_RE              (Task 4)
lean_herdr/plan/{__init__,plan,planrun,plancmd}.py                                                   (Task 5)
lean_herdr/workspace/{__init__,workspace,initcmd,checkcmd,templating}.py  ~ TEMPLATES (P6)           (Task 6)
lean_herdr/llm/{__init__,llm,catalog}.py; templates/config.toml:71 + Kopie + Lock                    (Task 7)
lean_herdr/herdrplugin/{__init__,main,handlers,digest,config}.py; lean_herdr/__main__.py Einzeiler   (Task 8)
lean_herdr/cli.py                ~ VERBS (Tasks 2, 3, 5, 6, 7, 8)
lean_herdr/providers/*.py        ~ Importe (Tasks 1, 2, 3, 7)
tests/**                         ~ Importe und patch-Ziele (jede Task); tests/test_manifest.py + 4 Tests (Task 9)
```

Jeder Umzug läuft nach `@call move(...)` und `@call proof(...)`. Die Suche nach Fundstellen läuft nach dem
`git mv` und vor der ersten Änderung: In diesem Moment ist jeder Treffer ein alter Verweis. Deshalb braucht die
Suche fürs Umschreiben kein Look-around, und `ctx_impact` (Spec §8.1) ist nicht nötig, weil die Suche schon
vollständig ist.

**Beim Planen geprüft (2026-09-27):**

- `ctx_search` kann keinen Look-around (`regex parse error: look-around … is not supported`). Muster 2 der
  Spec §3 läuft deshalb als `git grep -P` über `ctx_shell` (`@call proof`). Die Ausnahme `\s+import\b` der Spec
  wird dabei zu `\s+import\s+(<Modulnamen>)\b` verschärft. So fällt auch `from lean_herdr.orders import fold` auf,
  denn nach dem Umzug meint `lean_herdr.orders` das Paket.
- **Stille Fallen**, bei denen ein alter Pfad keinen Fehler wirft, sondern einen Test leer laufen lässt. Muster 1
  der Proof-Suche findet alle drei, die Tasks nennen sie trotzdem ausdrücklich:
  - `tests/providers/test_imports.py`: `loaded_after("import lean_herdr.llm")` und der Parameter
    `"lean_herdr.workspace"` importieren nach dem Umzug nur das leere Paket, und der Test wäre grün, ohne
    etwas zu prüfen (Tasks 6 und 7).
  - `tests/test_handlers.py:448`: `'lean_herdr.workspace' in sys.modules` (Task 6).
  - `from lean_herdr.__main__ import main` liefe über den Einzeiler weiter. `tests/test_manifest.py` zieht
    trotzdem auf `lean_herdr.herdrplugin.main` um (Task 8, Spec §7).
- `cli.py:19-20` bricht `` `lean_herdr.\nworkspace` `` um, und keine Zeilensuche findet das (Task 6).
- `tests/test_catalog.py:395` liest `Path(catalog.__file__).with_name("llm.py")`. Das bleibt richtig, weil
  `catalog` und `llm` in derselben Task umziehen.
- `lean_herdr/__main__.py` tut nichts außer `HANDLERS`, `main()` und dem `__main__`-Block (Spec §4).
- `awaiting.py` braucht aus `dispatch.py` nur `agent_name` und `DEFAULT_TIMEOUT_MS`. Danach meldet ruff in
  `dispatch.py` genau diese Importe als unbenutzt: `subprocess`, `llm`, `openrouter`, `parse_time`,
  `order_result`, `OrderLogError`, `read_events`, `state_dir`, `Order`, `fold`, `message_from`,
  `LlmSettings`, `find_worktree` (Task 4). Kein Test importiert einen davon aus `dispatch`.
- `tests/test_manifest.py::test_plugin_link_produces_no_warning` (`-m integration`) verlinkt das echte Plugin
  des Betreibers auf den Checkout um („never as part of a gate“). Spec §9 ruft dafür `-m integration
  tests/test_manifest.py` auf. Task 10 wählt deshalb nur `-k test_the_wheel_ships_the_templates`.
- Zwei Tests vergleichen im Subprozess genaue Listen geladener Module, `tests/test_openrouter.py:149` und
  `tests/test_opencode.py:924-931`. Nach dem Umzug lädt der Subprozess auch das Elternpaket, die Listen bekommen
  `lean_herdr.adapters` (Task 1) und `lean_herdr.orders` (Task 2). Der Eintrag `"lean_herdr.orders"` ist ein
  erwarteter Treffer von Suche 1 (`@call proof`), gefunden im Plan-Review.
- Die Hilfsskripte unter `/tmp/lh-a0/` entstehen mit dem nativen Write-Werkzeug, denn `ctx_patch` lehnt Pfade
  außerhalb des Projekts ab.
- Zeilennummern in `lean_herdr/` verschieben sich ab Task 1, denn `dispatch.py:22` wird geteilt. Die Tasks
  verankern deshalb über Namen und Suchen, nicht über Zeilen.
- Stand vor A0: `2055/2067 tests collected (12 deselected)`.

## Global Constraints

- Kein Verhalten ändert sich (P9). Kein Test wird entfernt, übersprungen oder abgeschwächt. Bis Task 8 gilt
  `2055/2067 tests collected (12 deselected)`, ab Task 9 `2059/2071`.
- Jedes Modul behält seinen Dateinamen (P1). Ausnahmen sind nur `herdrplugin/main.py` (P5) und
  `workers/awaiting.py` (P7). Umbenannt wird kein Modul, keine Funktion und keine Konstante.
- Jedes neue `__init__.py` bleibt leer, 0 Bytes (P3). Unter alten Pfaden gibt es keine Shims und keine
  Re-Exporte (P4).
- `lean_herdr/plugin/` enthält nur `herdr-plugin.toml`. `lean_herdr/templates/`, `lean_herdr/providers/`,
  `cli.py` und `settings.py` bleiben, wo sie sind. `checkcmd.py:501`, `INSTALL.md`, `README.md`, `AGENTS.md`
  und `docs/` bleiben unverändert (Spec §4, §6).
- Die Zyklen, die heute Importe im Aufruf umgehen, bleiben so. `dispatch.py` importiert `awaiting` nur in
  `main()`, nie im Kopf.
- In der Task `awaiting` ändert sich kein Zeichen der verschobenen Funktionskörper (`lh-same.py` → `same`).
- Ein Commit pro Task, jeder für sich grün. Der Diff zeigt außer `git mv` nur geänderte Modulpfade. Ausnahmen
  sind die Stellen, die die Spec nennt: §4 `TEMPLATES` und `__main__.py`, §5, §6 und §7. Dazu kommen die
  Elternpakete in den zwei Modul-Listen im Subprozess (Tasks 1 und 2, Architecture).
- Keine Datei unter `lean_herdr/` hat über 800 Produktionszeilen. `workers/dispatch.py` liegt danach unter
  seinem Stand vor A0.

@phase "task-1"
## Task 1: `adapters/`, die externen Systeme

**Files:** Create `lean_herdr/adapters/__init__.py`. Move `herdr`, `opencode`, `export`, `openrouter`,
`leanctx`, `bus`, `join`, `worktree`, `dialogs` nach `lean_herdr/adapters/`. Modify alle Importeure in
`lean_herdr/` (auch `providers/`) und `tests/`.

@call move("adapters", "herdr|opencode|export|openrouter|leanctx|bus|join|worktree|dialogs", "lean_herdr/herdr.py lean_herdr/opencode.py lean_herdr/export.py lean_herdr/openrouter.py lean_herdr/leanctx.py lean_herdr/bus.py lean_herdr/join.py lean_herdr/worktree.py lean_herdr/dialogs.py")

Stellen, die die Suche findet und die mehr als einen Präfix brauchen:
- `lean_herdr/dispatch.py`: `from lean_herdr import llm, opencode, openrouter` wird zu zwei Zeilen,
  `from lean_herdr import llm` und `from lean_herdr.adapters import opencode, openrouter`. `llm` zieht erst in
  Task 7 um.
- `tests/test_language.py:168`: `"lean_herdr/bus.py"` → `"lean_herdr/adapters/bus.py"` (Spec §3). Das ist
  kein Testdatum: Der Test prüft, dass sein Scan den Code erreicht.
- Docstring-Pfade wie `lean_herdr/orderlog.py` in `adapters/leanctx.py` oder `adapters/worktree.py` gehören
  zu Task 2 und bleiben hier stehen. Der Scan dieser Task sucht nur nach den Namen dieses Pakets.
- **Genaue Modul-Listen im Subprozess.** Ein Subprozess lädt jetzt auch das Elternpaket, das Umschreiben der
  Pfade allein lässt zwei Tests rot:
  - `tests/test_openrouter.py:149`: Expected wird `"['lean_herdr', 'lean_herdr.adapters', 'lean_herdr.adapters.openrouter']"`.
  - `tests/test_opencode.py` (`test_opencode_pulls_in_no_provider_choice`): Die Einträge `bus`, `export`,
    `herdr` und `opencode` der Menge bekommen den Präfix `lean_herdr.adapters.`, dazu **neu** der Eintrag
    `"lean_herdr.adapters"`. `"lean_herdr.orderlog"` bleibt bis Task 2. Im Docstring wird aus
    „outside the flat adapters“ „outside the adapters“.

@call proof("herdr|opencode|export|openrouter|leanctx|bus|join|worktree|dialogs")

### Verify & Close

@call verify("lean_herdr tests")
@call py_gate("lean_herdr tests")
@call commit("lean_herdr tests", "refactor(adapters): move the external-system modules into lean_herdr/adapters/")
@phase-end

@phase "task-2"
## Task 2: `orders/`, das Auftragsprotokoll

**Files:** Create `lean_herdr/orders/__init__.py`. Move `orderlog`, `orders`, `ordercmd`, `report` nach
`lean_herdr/orders/`. Modify `lean_herdr/cli.py` (`VERBS["report"]`), die übrigen Importeure und `tests/`.

`orders` ist Paket und Modul zugleich. `from lean_herdr.orders import Order, fold` ist nach dem `git mv` ein
alter Verweis und wird zu `from lean_herdr.orders.orders import Order, fold`. Nur Zeilen der Form
`from lean_herdr.orders import <Modul>` sind neu.

@call move("orders", "orderlog|orders|ordercmd|report", "lean_herdr/orderlog.py lean_herdr/orders.py lean_herdr/ordercmd.py lean_herdr/report.py")

Stellen, die die Suche findet:
- `lean_herdr/cli.py`: `"report": "lean_herdr.report"` → `"lean_herdr.orders.report"`.
- `tests/providers/test_imports.py:35`: `"lean_herdr.report"` → `"lean_herdr.orders.report"`.
- **Genaue Modul-Listen im Subprozess:** `tests/test_opencode.py` (`test_opencode_pulls_in_no_provider_choice`):
  `"lean_herdr.orderlog"` → `"lean_herdr.orders.orderlog"` (findet die Suche), dazu **neu** der Eintrag
  `"lean_herdr.orders"` in der Menge: `opencode` importiert `orderlog`, und damit lädt der Subprozess jetzt
  auch das Paket. Suche 1 von `@call proof` findet diese eine Zeile, sie ist die erwartete Ausnahme.
- Docstring-Pfade `lean_herdr/orderlog.py` und `lean_herdr/orders.py` in `adapters/leanctx.py`,
  `adapters/worktree.py`, `orders/orderlog.py` und `orders/orders.py` → `lean_herdr/orders/….py`.

@call proof("orderlog|orders|ordercmd|report")

### Verify & Close

@call verify("lean_herdr tests")
@call py_gate("lean_herdr tests")
@call commit("lean_herdr tests", "refactor(orders): move the order log and both its sides into lean_herdr/orders/")
@phase-end

@phase "task-3"
## Task 3: `workers/`, Umzug von `dispatch.py`

**Files:** Create `lean_herdr/workers/__init__.py`. Move `dispatch` nach `lean_herdr/workers/`. Modify
`lean_herdr/cli.py` (`VERBS["dispatch"]`, Docstrings), die Importeure (`catalog`, `checkcmd`, `plancmd`,
`planrun`, `providers/cli`, `orders/report`, `workspace`) und `tests/`. Noch keine Auslagerung, das ist Task 4.

@call move("workers", "dispatch", "lean_herdr/dispatch.py")

Stellen, die die Suche findet:
- `lean_herdr/cli.py`: `"dispatch": "lean_herdr.dispatch"` → `"lean_herdr.workers.dispatch"`, dazu der
  Verweis `` `lean_herdr.dispatch` `` im Modul-Docstring (`cli.py:20`). Der Docstring von `_crashed` nennt
  `lean_herdr.workspace` und gehört zu Task 6.
- `tests/test_dispatch.py:8`: `from lean_herdr import dispatch as dispatch_module` →
  `from lean_herdr.workers import dispatch as dispatch_module`.
- `tests/providers/test_imports.py:35`: `"lean_herdr.dispatch"` → `"lean_herdr.workers.dispatch"`.
- Die Spione `"lean_herdr.dispatch.await_task"` werden hier zu `"lean_herdr.workers.dispatch.await_task"`.
  Task 4 setzt sie auf `awaiting`.
- `tests/test_dispatch_uncovered_paths.py:1`: `lean_herdr/dispatch.py` → `lean_herdr/workers/dispatch.py`.

@call proof("dispatch")

### Verify & Close

@call verify("lean_herdr tests")
@call py_gate("lean_herdr tests")
@call commit("lean_herdr tests", "refactor(workers): move dispatch.py into lean_herdr/workers/")
@phase-end

@phase "task-4"
## Task 4: `workers/awaiting.py`, der Warte-Modus zieht aus `dispatch.py` aus

**Files:** Create `lean_herdr/workers/awaiting.py`. Modify `lean_herdr/workers/dispatch.py`,
`lean_herdr/planrun.py`, `lean_herdr/llm.py` (zwei Docstrings), `lean_herdr/orders/orders.py` (ein
Docstring), `tests/test_dispatch.py`, `tests/test_dispatch_await.py`, `tests/test_dispatch_prereview.py`,
`tests/test_language.py` (ein Kommentar).

**Interfaces:** `lean_herdr.workers.awaiting` stellt `AwaitRequest`, `verdict`, `_worker_root`,
`_result_for_state`, `await_task`, `POLL_INTERVAL_S`, `WAKE_PROMPT` und `VERDICT_RE` bereit, unverändert. In
`lean_herdr.workers.dispatch` gibt es keinen dieser Namen mehr. `DEFAULT_TIMEOUT_MS` und `agent_name` bleiben in
`dispatch` (Spec §5).

### Schritt 1 — LOC vorher

@call loc("workers/dispatch")

Expected: `lean_herdr/workers/dispatch.py 707` (Spec §2). Eine Abweichung nur notieren.

### Schritt 2 — `awaiting.py` anlegen

Die Datei `lean_herdr/workers/awaiting.py` mit diesem Kopf anlegen (neu, wörtlich):

```python
"""The wait mode: `lean-herdr dispatch <role> --await` waits for the event the worker writes itself.

Moved out of dispatch.py unchanged (spec A0 §5). This module imports from
dispatch; dispatch imports it only on the call, in main() -- a top-level
import there would close the cycle.
"""

from __future__ import annotations

import re
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from lean_herdr import llm
from lean_herdr.adapters import opencode, openrouter
from lean_herdr.adapters.bus import parse_time
from lean_herdr.adapters.dialogs import blocked_dialog
from lean_herdr.adapters.herdr import Herdr
from lean_herdr.adapters.worktree import find_worktree
from lean_herdr.orders.ordercmd import order_result
from lean_herdr.orders.orderlog import OrderLogError, read_events, state_dir
from lean_herdr.orders.orders import Order, fold, message_from
from lean_herdr.settings import LlmSettings, RoleSettings
from lean_herdr.workers.dispatch import DEFAULT_TIMEOUT_MS, agent_name
```

Dahinter, in dieser Reihenfolge, wörtlich aus `lean_herdr/workers/dispatch.py` herausgeschnitten, jeweils mit
den `#:`-Kommentarzeilen darüber:

1. die Konstante `POLL_INTERVAL_S` (`@symbol POLL_INTERVAL_S`),
2. die Konstante `WAKE_PROMPT` (`@symbol WAKE_PROMPT`),
3. die Konstante `VERDICT_RE` (`@symbol VERDICT_RE`),
4. der zusammenhängende Block von `@dataclass(frozen=True)` über `class AwaitRequest` bis zum Ende von
   `await_task` (`@symbol AwaitRequest` … `@symbol await_task`), also `AwaitRequest`, `verdict`,
   `_worker_root`, `_result_for_state` und `await_task`.

Lesen mit `ctx_read mode=lines:<von>-<bis>` und die Zeilen unverändert übernehmen. In `dispatch.py` löschen
mit `ctx_patch`, anker-basiert (`@read lean_herdr/workers/dispatch.py mode=anchored`). `DEFAULT_TIMEOUT_MS`
bleibt samt Kommentar in `dispatch.py`. Zwischen Konstanten eine Leerzeile, vor jeder Definition zwei.

### Schritt 3 — `dispatch.main()` importiert im Aufruf

In `main()` den Zweig `elif args.waiting:` so beginnen (neu, wörtlich, der Aufruf darunter bleibt):

```python
            elif args.waiting:
                # Imported on the call: awaiting imports this module (spec A0 §5).
                from lean_herdr.workers.awaiting import AwaitRequest, await_task

                result = await_task(
```

Run: `uv run ruff check --select F401 lean_herdr/workers/dispatch.py`

Expected: genau diese unbenutzten Importe: `subprocess`, `lean_herdr.llm`, `…adapters.openrouter`,
`…adapters.bus.parse_time`, `…ordercmd.order_result`, `…orderlog.OrderLogError`, `…orderlog.read_events`,
`…orderlog.state_dir`, `…orders.Order`, `…orders.fold`, `…orders.message_from`, `…settings.LlmSettings`,
`…adapters.worktree.find_worktree`. Ein weiterer Name ist ein Befund: BLOCKED. Dann entfernen:
`uv run ruff check --select F401 --fix lean_herdr/workers/dispatch.py`.

### Schritt 4 — Verweise umsetzen

- `lean_herdr/planrun.py`: `from lean_herdr.workers.dispatch import verdict` →
  `from lean_herdr.workers.awaiting import verdict`.
- `tests/test_dispatch.py` (4×) und `tests/test_dispatch_await.py` (1×):
  `"lean_herdr.workers.dispatch.await_task"` → `"lean_herdr.workers.awaiting.await_task"`. `main()` liest den
  Namen im Aufruf aus dem Modul und trifft so den Spion.
- `tests/test_dispatch_await.py`: Aus dem Import-Block `from lean_herdr.workers.dispatch import (…)` ziehen
  `AwaitRequest`, `await_task` und `verdict` in eine eigene Zeile
  `from lean_herdr.workers.awaiting import AwaitRequest, await_task, verdict`. Die übrigen Namen bleiben.
- `tests/test_dispatch_prereview.py:12`: `from lean_herdr.workers.awaiting import AwaitRequest, await_task` und
  `from lean_herdr.workers.dispatch import build_parser, main, missing_flags`.
- Docstrings und Kommentare: `` `dispatch.verdict()` `` → `` `awaiting.verdict()` `` (`lean_herdr/llm.py`),
  `` `dispatch._worker_root()` `` → `` `awaiting._worker_root()` `` (`lean_herdr/llm.py`),
  `` `dispatch._result_for_state()` `` → `` `awaiting._result_for_state()` `` (`lean_herdr/orders/orders.py`),
  `dispatch.VERDICT_RE` → `awaiting.VERDICT_RE` (`tests/test_language.py`, Kommentar zu `VERDIKT`).

Run: `git grep -nE 'workers\.dispatch\b.*\b(AwaitRequest|await_task|verdict|_worker_root|_result_for_state|POLL_INTERVAL_S|WAKE_PROMPT|VERDICT_RE)\b|\bdispatch\.(AwaitRequest|await_task|verdict|_worker_root|_result_for_state|POLL_INTERVAL_S|WAKE_PROMPT|VERDICT_RE)\b' -- lean_herdr tests`

Expected: keine Ausgabe, `[exit:1]`. Mehrzeilige Import-Blöcke `from lean_herdr.workers.dispatch import (`
findet diese Suche nicht. Einen vergessenen Namen darin meldet pytest als `ImportError`.

Run: `git grep -nE '^(def|class) (AwaitRequest|verdict|_worker_root|_result_for_state|await_task)\b|^(POLL_INTERVAL_S|WAKE_PROMPT|VERDICT_RE) =' -- lean_herdr/workers/dispatch.py`

Expected: keine Ausgabe, `[exit:1]`.

### Schritt 5 — Kein Zeichen der Körper hat sich geändert

Die Datei `/tmp/lh-a0/lh-same.py` anlegen (eine vorhandene überschreiben), mit dem Werkzeug zum Anlegen
von Dateien:

    """lh-same.py REV:PATH PATH NAME... -- each top-level NAME's source, byte for byte, before and after."""

    import ast
    import subprocess
    import sys
    from pathlib import Path


    def segments(src):
        found = {}
        for node in ast.parse(src).body:
            if isinstance(node, ast.FunctionDef | ast.ClassDef):
                found[node.name] = ast.get_source_segment(src, node)
            elif isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
                found[node.targets[0].id] = ast.get_source_segment(src, node)
        return found


    before = subprocess.run(["git", "show", sys.argv[1]], capture_output=True, text=True, check=True).stdout
    old, new = segments(before), segments(Path(sys.argv[2]).read_text(encoding="utf-8"))
    differ = [name for name in sys.argv[3:] if name not in old or old[name] != new.get(name)]
    print("same" if not differ else f"differ: {differ}")

Run: `uv run python /tmp/lh-a0/lh-same.py HEAD:lean_herdr/workers/dispatch.py lean_herdr/workers/awaiting.py POLL_INTERVAL_S WAKE_PROMPT VERDICT_RE AwaitRequest verdict _worker_root _result_for_state await_task`

Expected: `same`.

### Schritt 6 — LOC nachher

@call loc("workers/dispatch workers/awaiting")

Expected: `workers/dispatch.py` liegt unter dem Wert aus Schritt 1 (Spec: etwa 560), `workers/awaiting.py` bei
etwa 150. Beide Zahlen im Bericht nennen.

### Verify & Close

@call verify("lean_herdr tests")
@call py_gate("lean_herdr tests")
@call commit("lean_herdr tests", "refactor(workers): move the wait mode out of dispatch.py into awaiting.py")
@phase-end

@phase "task-5"
## Task 5: `plan/`, der Plan-Modus

**Files:** Create `lean_herdr/plan/__init__.py`. Move `plan`, `planrun`, `plancmd` nach `lean_herdr/plan/`.
Modify `lean_herdr/cli.py` (`VERBS["plan"]`), `lean_herdr/workers/awaiting.py` (Import im Aufruf) und die
übrigen Importeure und `tests/`.

`plan` ist Paket und Modul zugleich. `from lean_herdr import plan` wird zu `from lean_herdr.plan import plan`,
`from lean_herdr.plan import Task` zu `from lean_herdr.plan.plan import Task`.

@call move("plan", "plan|planrun|plancmd", "lean_herdr/plan.py lean_herdr/planrun.py lean_herdr/plancmd.py")

Stellen, die die Suche findet:
- `lean_herdr/cli.py`: `"plan": "lean_herdr.plancmd"` → `"lean_herdr.plan.plancmd"`.
- `lean_herdr/workers/awaiting.py`, in `await_task`: `from lean_herdr.plancmd import prereview_input` →
  `from lean_herdr.plan.plancmd import prereview_input`. Das ist eine Pfadänderung und kein Bruch von P7
  (Spec §5). Es ist der einzige Import von `plancmd` im Aufruf unter `workers/` (beim Planen geprüft).

@call proof("plan|planrun|plancmd")

### Verify & Close

@call verify("lean_herdr tests")
@call py_gate("lean_herdr tests")
@call commit("lean_herdr tests", "refactor(plan): move the plan mode into lean_herdr/plan/")
@phase-end

@phase "task-6"
## Task 6: `workspace/`, dazu `TEMPLATES` am Paket verankert

**Files:** Create `lean_herdr/workspace/__init__.py`. Move `workspace`, `initcmd`, `checkcmd`, `templating`
nach `lean_herdr/workspace/`. Modify `lean_herdr/workspace/templating.py` (`TEMPLATES`, P6),
`lean_herdr/cli.py` (`VERBS["workspace"]`, Docstrings), die übrigen Importeure und `tests/`.

`workspace` ist Paket und Modul zugleich (wie in Task 5).

@call move("workspace", "workspace|initcmd|checkcmd|templating", "lean_herdr/workspace.py lean_herdr/initcmd.py lean_herdr/checkcmd.py lean_herdr/templating.py")

### `TEMPLATES` (P6)

Ohne diese Änderung zeigt `TEMPLATES` auf `lean_herdr/workspace/templates`, das es nicht gibt. Rot sind dann
`tests/test_templates.py`, `tests/test_templating.py` und `tests/test_initcmd.py`.

In `lean_herdr/workspace/templating.py` die Zeile `TEMPLATES = Path(__file__).resolve().parent / "templates"`
(`@symbol TEMPLATES`) ersetzen durch (neu, wörtlich):

```python
#: Anchored at the package, not at this file: templates/ stays at lean_herdr/templates/
#: while this module lives in workspace/ (spec A0 P6) -- as checkcmd.install_report does.
TEMPLATES = Path(lean_herdr.__file__).resolve().parent / "templates"
```

Dazu im Import-Block `import lean_herdr` (eigene Zeile vor `from collections.abc import Mapping`; ruff sortiert).

### Stellen, die die Suche findet oder nicht findet

- `lean_herdr/cli.py`: `"workspace": "lean_herdr.workspace"` → `"lean_herdr.workspace.workspace"`, dazu der
  Docstring von `_crashed` (`` `lean_herdr.workspace` reaches dispatch ``).
- **Nicht gefunden, weil umbrochen:** Im Modul-Docstring von `cli.py` steht `` `lean_herdr.`` am Zeilenende
  und `` workspace` reaches `lean_herdr.workers.dispatch` `` in der nächsten Zeile. Daraus wird
  `` `lean_herdr.workspace.workspace` `` (umbrechen, wo ruff oder die Zeilenlänge es verlangt). Das findet
  `git grep -n 'lean_herdr\.$' -- lean_herdr tests`. Expected danach: keine Ausgabe.
- **Stille Fallen:** `tests/providers/test_imports.py:35` `"lean_herdr.workspace"` →
  `"lean_herdr.workspace.workspace"`, und `tests/test_handlers.py:448`
  `'lean_herdr.workspace' in sys.modules` → `'lean_herdr.workspace.workspace' in sys.modules`. Mit dem
  alten Pfad importieren beide nur das leere Paket, und ihr Test wäre grün, ohne etwas zu prüfen.
- `tests/test_handlers.py`: `patch`-Ziele `"lean_herdr.workspace.start_orchestrator"` →
  `"lean_herdr.workspace.workspace.start_orchestrator"`, dazu die Kommentare um `:290-295`.
- `lean_herdr/workspace/checkcmd.py`: `import lean_herdr` und `Path(lean_herdr.__file__ …)` in
  `install_report` bleiben, denn sie meinen das Paket (Spec §4).

@call proof("workspace|initcmd|checkcmd|templating")

### Verify & Close

@call verify("lean_herdr tests")
@call py_gate("lean_herdr tests")
@call commit("lean_herdr tests", "refactor(workspace): move up, init, check and templating into lean_herdr/workspace/")
@phase-end

@phase "task-7"
## Task 7: `llm/`, dazu der Kommentar im Config-Template

**Files:** Create `lean_herdr/llm/__init__.py`. Move `llm`, `catalog` nach `lean_herdr/llm/`. Modify
`lean_herdr/cli.py` (`VERBS["llm"]`, `VERBS["models"]`), `lean_herdr/templates/config.toml:71`,
`.lean-ctx/lean-herdr/config.toml`, `.lean-ctx/lean-herdr/templates.lock.json`, die übrigen Importeure
(`workers/awaiting`, `providers/*`) und `tests/`.

`llm` ist Paket und Modul zugleich (wie in Task 5).

@call move("llm", "llm|catalog", "lean_herdr/llm.py lean_herdr/catalog.py")

Stellen, die die Suche findet:
- `lean_herdr/cli.py`: `"llm": "lean_herdr.llm"` → `"lean_herdr.llm.llm"`, `"models": "lean_herdr.catalog"` →
  `"lean_herdr.llm.catalog"`.
- `lean_herdr/workers/awaiting.py`: `from lean_herdr import llm` → `from lean_herdr.llm import llm`.
- Import-Falle (Spec §3): `lean_herdr/llm/catalog.py:34` `from lean_herdr import llm` → `from lean_herdr.llm import llm`;
  `tests/test_catalog.py:8` → `from lean_herdr.llm import catalog, llm`; `tests/test_llm.py:23` und
  `tests/providers/test_hooks.py:14` → `from lean_herdr.llm import llm` (je mit den übrigen Namen der Zeile).
- `tests/test_cli.py`: `"lean_herdr.llm.main"` → `"lean_herdr.llm.llm.main"`, `"lean_herdr.catalog.main"` →
  `"lean_herdr.llm.catalog.main"`.
- `tests/test_dispatch_prereview.py`: `"lean_herdr.llm.os.environ"` → `"lean_herdr.llm.llm.os.environ"`.
- **Stille Falle:** `tests/providers/test_imports.py`: `loaded_after("import lean_herdr.llm")` →
  `loaded_after("import lean_herdr.llm.llm")`. Mit dem alten Pfad lädt der Test nur das leere Paket und
  prüft nichts mehr.
- `lean_herdr/templates/config.toml:71`: `# Read by lean_herdr/llm.py alone: …` →
  `# Read by lean_herdr/llm/llm.py alone: …` (Spec §6). Die Testdaten in `tests/test_llm.py` bleiben.
- `tests/test_catalog.py:395` (`with_name("llm.py")`) bleibt, denn `catalog.py` und `llm.py` liegen weiter
  nebeneinander.

### Kopie und Lock des Templates

@call copies()

Expected zusätzlich: `git diff --stat .lean-ctx/` zeigt genau `.lean-ctx/lean-herdr/config.toml` (eine Zeile)
und `.lean-ctx/lean-herdr/templates.lock.json`.

@call proof("llm|catalog")

### Verify & Close

@call verify("lean_herdr tests .lean-ctx/lean-herdr")
@call py_gate("lean_herdr tests")
@call commit("lean_herdr tests .lean-ctx/lean-herdr/config.toml .lean-ctx/lean-herdr/templates.lock.json", "refactor(llm): move llm.py and the catalogue into lean_herdr/llm/")
@phase-end

@phase "task-8"
## Task 8: `herdrplugin/`, dazu der Einzeiler `lean_herdr/__main__.py`

**Files:** Create `lean_herdr/herdrplugin/__init__.py`. Move `lean_herdr/__main__.py` →
`lean_herdr/herdrplugin/main.py`, dazu `handlers`, `digest`, `config` nach `lean_herdr/herdrplugin/`. Create
`lean_herdr/__main__.py` (neu, Einzeiler). Modify `lean_herdr/cli.py` (`VERBS["plugin"]`),
`tests/test_manifest.py` und die übrigen Importeure und `tests/`.

### Schritt 1 — `__main__.py` zuerst verschieben

1. Die leere Datei `lean_herdr/herdrplugin/__init__.py` anlegen (0 Bytes), mit dem Werkzeug zum Anlegen von
   Dateien. Run: `git add lean_herdr/herdrplugin/__init__.py`
2. Run: `git mv lean_herdr/__main__.py lean_herdr/herdrplugin/main.py`
3. Die Datei `lean_herdr/__main__.py` neu anlegen (wörtlich, Spec §4):

```python
"""`python -m lean_herdr` -- the plugin handlers, as before the move to herdrplugin/."""

from lean_herdr.herdrplugin.main import main

if __name__ == "__main__":
    raise SystemExit(main())
```

   Run: `git add lean_herdr/__main__.py`

4. Fundstellen von `__main__`, anker-basiert: `ctx_search` mit `anchored=true`, `paths=["lean_herdr", "tests"]`,
   Muster `lean_herdr\.__main__`. Jede umschreiben zu `lean_herdr.herdrplugin.main`:
   - `lean_herdr/cli.py`: `"plugin": "lean_herdr.__main__"` → `"plugin": "lean_herdr.herdrplugin.main"`.
   - `tests/test_manifest.py` (drei Stellen, `HANDLERS` und zweimal `main`) und `tests/test_handlers.py:545`:
     `from lean_herdr.__main__ import …` → `from lean_herdr.herdrplugin.main import …`. Das ist auch nötig, wo
     der Einzeiler `main` noch mitliefert (Spec §7).
   - Die Treffer im neuen Einzeiler selbst (`from lean_herdr.herdrplugin.main import main`) sind schon richtig.

### Schritt 2 — handlers, digest, config

Schritt 1 von `@call move` entfällt hier: `lean_herdr/herdrplugin/__init__.py` gibt es seit Schritt 1 dieser Task.

@call move("herdrplugin", "handlers|digest|config", "lean_herdr/handlers.py lean_herdr/digest.py lean_herdr/config.py")

Stellen, die die Suche findet:
- `lean_herdr/herdrplugin/main.py`: `from lean_herdr.config import Config` →
  `from lean_herdr.herdrplugin.config import Config`, `importlib.import_module("lean_herdr.handlers")` →
  `importlib.import_module("lean_herdr.herdrplugin.handlers")`, dazu der `HANDLERS`-Kommentar
  (`function name in lean_herdr.herdrplugin.handlers`) und die Kommentare in `main()`.
- `tests/test_handlers.py:9` (Import-Falle) und die `patch`-Ziele `"lean_herdr.handlers.…"`.
- `tests/providers/test_imports.py:35`: `"lean_herdr.handlers"` → `"lean_herdr.herdrplugin.handlers"`, dazu der
  Code-String in `tests/test_handlers.py:448` (`import lean_herdr.handlers, sys; …`).
- Docstring-Pfad `lean_herdr/digest.py` in `lean_herdr/adapters/leanctx.py` → `lean_herdr/herdrplugin/digest.py`.
  Die Testdaten in `tests/test_digest.py` (:17, :31) bleiben.
- Abweichung zu Schritt 5 von `@call move`: `__main__.py` erscheint als geändert und
  `herdrplugin/main.py` als `create mode`, denn unter dem alten Pfad liegt wieder eine Datei. Das ist die
  Wahl von P5, kein Befund.

@call proof("handlers|digest|config")

Run: `git grep -n 'lean_herdr\.__main__' -- lean_herdr tests` — Expected: keine Ausgabe, `[exit:1]`.

Run: `uv run python -m lean_herdr does-not-exist` — Expected: `[lean.herdr] unknown subcommand: ['does-not-exist']` auf
stderr, exit 0.

### Verify & Close

@call verify("lean_herdr tests")
@call py_gate("lean_herdr tests")
@call commit("lean_herdr tests", "refactor(herdrplugin): move the plugin handlers into lean_herdr/herdrplugin/")
@phase-end

@phase "task-9"
## Task 9: Tests, die die Struktur festhalten (Spec §7)

**Files:** Modify `tests/test_manifest.py`.

Die Tests halten den Endstand fest und laufen deshalb sofort grün. Dass sie greifen, zeigt die Gegenprobe in
Schritt 3.

### Schritt 1 — vier neue Tests

In `tests/test_manifest.py` zu den Importen `import ast` (ruff sortiert). Hinter `MANIFEST = …` (neu, wörtlich):

```python
#: The only modules left flat in lean_herdr/ (spec A0 §2). Every other module lives in a subpackage.
FLAT = {"__init__.py", "__main__.py", "cli.py", "settings.py"}

#: Every Python package under lean_herdr/. Named, not globbed: templates/ and plugin/ are data.
PACKAGES = {"adapters", "orders", "workers", "plan", "workspace", "llm", "herdrplugin", "providers"}
```

Hinter `test_python_m_from_the_checkout_still_reaches_the_handlers` (neu, wörtlich):

```python
def test_the_plugin_directory_holds_the_manifest_and_nothing_else():
    """herdr links this directory: no `__init__.py`, no module, no `__pycache__` in it (spec A0 P5)."""
    assert sorted(path.name for path in MANIFEST.parent.iterdir()) == ["herdr-plugin.toml"]


def test_no_module_lies_flat_in_the_package_but_four():
    """The layout of spec A0 §2: a new module goes into its subpackage."""
    assert {path.name for path in (ROOT / "lean_herdr").glob("*.py")} == FLAT


def test_the_packages_are_named_and_the_new_ones_import_nothing():
    """One `__init__.py` per package, and the new ones stay empty (P3): a package loads no module."""
    package = ROOT / "lean_herdr"
    assert {path.parent.name for path in package.glob("*/__init__.py")} == PACKAGES
    for name in sorted(PACKAGES - {"providers"}):
        tree = ast.parse((package / name / "__init__.py").read_text(encoding="utf-8"))
        imports = [node for node in ast.walk(tree) if isinstance(node, ast.Import | ast.ImportFrom)]
        assert not imports, name


def test_the_templates_resolve_from_the_package_root():
    """`TEMPLATES` hangs on lean_herdr/, not on templating.py's own directory (spec A0 P6)."""
    from lean_herdr.workspace.templating import TEMPLATES

    assert TEMPLATES == ROOT / "lean_herdr" / "templates"
    assert (TEMPLATES / "config.toml").is_file()
```

### Schritt 2 — das Wheel liefert unter `plugin/` keinen Python-Code

In `test_the_wheel_ships_the_templates` hinter `assert wanted <= shipped, sorted(wanted - shipped)` (neu,
wörtlich):

```python
    plugin_code = sorted(
        name for name in shipped if name.startswith("lean_herdr/plugin/") and name.endswith(".py")
    )
    assert not plugin_code, plugin_code
```

Der Docstring des Tests bekommt am Ende des ersten Absatzes den Satz: `It also holds that plugin/ ships no
Python: herdr links that directory (spec A0 P5).`

### Schritt 3 — Gegenprobe

1. Die leere Datei `lean_herdr/plugin/__init__.py` anlegen, mit dem Werkzeug zum Anlegen von Dateien.
2. Run: `uv run pytest -q tests/test_manifest.py -k "plugin_directory or packages_are_named"` — Expected: 2 failed.
3. Run: `rm lean_herdr/plugin/__init__.py`. Lehnt `ctx_shell` `rm` ab: die Datei mit dem nativen Löschwerkzeug entfernen.
4. Run: `uv run pytest -q tests/test_manifest.py` — Expected: PASS.
5. Run: `uv run pytest -q -m integration tests/test_manifest.py -k test_the_wheel_ships_the_templates` —
   Expected: `1 passed`. Nie ohne `-k`: `test_plugin_link_produces_no_warning` verlinkt das echte Plugin des
   Betreibers um.

### Verify & Close

@call verify("tests/test_manifest.py")
@call py_gate("tests/test_manifest.py")
@call commit("tests/test_manifest.py", "test(manifest): pin the package layout and a plugin directory without Python")
@phase-end

@phase "task-10"
## Task 10: Abnahme (Controller)

**Files:** keine. Alles läuft im Worktree des Plans, auf dem Stand nach Task 9.

1. Run: `uv run pytest -q --co` — Expected, letzte Zeile: `2059/2071 tests collected (12 deselected)`.
2. Run: `uv run pytest -q`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run ty check` —
   Expected: alle grün.
3. Run: `uv run pytest -q -m integration tests/test_manifest.py -k test_the_wheel_ships_the_templates` —
   Expected: `1 passed`. Abweichung von Spec §9: nur dieser Test, siehe Architecture.
4. Die Suchen aus Spec §3 über alle verschobenen Module:

@call proof("herdr|opencode|export|openrouter|leanctx|bus|join|worktree|dialogs|orderlog|orders|ordercmd|report|dispatch|awaiting|plan|planrun|plancmd|workspace|initcmd|checkcmd|templating|llm|catalog|handlers|digest|config")

   Expected für Suche 3: genau die sechs Testdaten-Zeilen, `tests/test_llm.py:35`, `:366`, `:398`, `:552` und
   `tests/test_digest.py:17`, `:31`. Dazu:
   Run: `git grep -nE 'lean_herdr\.__main__|lean_herdr\.$' -- lean_herdr tests` — Expected: keine Ausgabe.
5. LOC:

@call loc("")

   Expected: jede Zahl ≤ 800. `lean_herdr/workers/dispatch.py` liegt unter 707. Die Zahlen von
   `workers/dispatch.py`, `workers/awaiting.py` und der größten Datei im Bericht nennen.
6. Run: `git ls-files lean_herdr/plugin` — Expected: genau `lean_herdr/plugin/herdr-plugin.toml`.
7. `ctx_refactor action=references` auf `await_task`, `verdict` und `AwaitRequest` (je an ihrer Definition in
   `lean_herdr/workers/awaiting.py`). Expected: Jede Fundstelle liegt in `awaiting.py` selbst oder in einer Datei,
   die den Namen aus `lean_herdr.workers.awaiting` importiert (`workers/dispatch.py` im Aufruf,
   `plan/planrun.py`, `tests/test_dispatch_await.py`, `tests/test_dispatch_prereview.py`). Meldet das Werkzeug
   `BACKEND_REQUIRED` oder keinen Server, ist die Session ohne den `PATH` aus der Controller-Notiz gestartet:
   BLOCKED und den Betreiber um einen Neustart bitten.
8. Run: `git log --follow --oneline -- lean_herdr/workers/dispatch.py` — Expected: auch Commits aus der Zeit
   vor A0, die Geschichte ist erhalten.
9. Run: `uv run lean-herdr report --help` und `uv run lean-herdr plan show --help` — Expected: je ein
   Hilfetext mit `usage`, kein `cli_crashed`.
10. Run: `git status --short` — Expected: sauber.

@call remember_decision("lean-herdr A0 done: 27 modules moved into adapters/orders/workers/plan/workspace/llm/herdrplugin; await_task lives in lean_herdr/workers/awaiting.py; TEMPLATES anchored at lean_herdr.__file__. Plan A anchors on these paths.")

**Nach dem Merge auf `main` (Betreiber, Spec §9):**
- `uv tool install --reinstall "lean-herdr @ git+file:///home/tholo/Scripts/lean-herdr@main"`
- `lean-herdr workspace check` meldet keine Plugin-Warnung, der Link bleibt unverändert.
- `herdr plugin list` zeigt keine Zeile mit `warning:`.
- `lean-herdr report --help` und `lean-herdr plan show --help` antworten aus dem Snapshot.
@phase-end
