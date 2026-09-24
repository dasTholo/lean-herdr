@lean-md
consumer: ai
crp: compact

@var test_cmd default="uv run pytest -q" desc="project test runner command"
@var lint_cmd default="uv run ruff check ." desc="project lint gate"
@import .lean-ctx/lean-md/plan-recipes /

@define py_gate(paths)
<!-- Python pre-commit bar: ruff format on the paths, ruff check, ty check, new files into the index, full test suite -->
1. Run: `uv run ruff check --select I --fix {{ paths }}` — sortiert die Importe (I001).
2. Run: `uv run ruff format {{ paths }}`
3. Run: `uv run ruff check .` — Expected: keine Befunde.
4. Run: `uv run ty check` — Expected: keine Befunde.
5. Run: `git add --intent-to-add {{ paths }}` — trägt neue Dateien ohne Inhalt in den Index ein:
   `tests/test_language.py` liest nur `git ls-files` und prüft eine neue Datei so schon in diesem Gate.
6. Run: `uv run pytest -q` — Expected: PASS.
@define-end

@define copies()
<!-- Re-render the checked-in template copies and the lock in THIS worktree, without the opencode warm-up -->
Nicht `uv run lean-herdr workspace init --update`: es findet seine Wurzel über
`git rev-parse --git-common-dir` und schriebe aus einem verknüpften Worktree in den Haupt-Checkout, und
sein Aufwärmen kann unter opencode 2.0 den geteilten Hintergrund-Service starten.

1. Die Datei `/tmp/lh-copies.py` anlegen (eine vorhandene überschreiben) — mit dem Werkzeug zum Anlegen
   von Dateien, weder Heredoc noch `python -c` (die Shell-Allowlist lässt beides nicht durch):

       """Re-render this worktree's template copies and lock -- no warm-up, no main checkout."""

       import json
       from pathlib import Path

       from lean_herdr import initcmd

       initcmd._warm_opencode = lambda root, **_: False
       # No `lean-md skill install`: the seeds and `.lean-ctx/lean-md.lock` stay as committed.
       initcmd._install_lean_md = lambda root, **_: {"installed": [], "error": None}
       print(json.dumps(initcmd.workspace_init(root=Path.cwd(), update=True)))

2. Run (im Root des Worktrees dieses Plans): `uv run python /tmp/lh-copies.py`
3. Expected: eine JSON-Zeile mit `"ok": true` und `"root"` = `git rev-parse --show-toplevel` (dieser
   Worktree, nicht der Haupt-Checkout); in `templates` steht kein Eintrag `edited`, `diverged` oder
   `unknown`. Sonst: den Eintrag im Bericht nennen und mit BLOCKED enden — eine Handänderung an einer
   Kopie wird nicht überschrieben.
4. Run: `uv run pytest -q tests/test_templates.py` — Expected: PASS.
@define-end

@define loc(names)
<!-- Measure production LOC (physical minus blank, comment and docstring lines) of lean_herdr modules; a name may carry the subpackage, e.g. providers/hooks -->
Die Datei `/tmp/lh-loc.py` anlegen (eine vorhandene überschreiben) — ein Skript statt `python -c`
oder Heredoc, weil die Shell-Allowlist beides nicht durchlässt:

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

Run (im Repository-Root): `uv run python /tmp/lh-loc.py {{ names }}`

Expected: jede Zahl ≤ 800; die Zahlen im Bericht nennen (die letzte Zeile ist ihre Summe).
@define-end

@define c_kit(dir)
<!-- The helpers of Task 1: a timed runner, an init without warm-up, and the probe configs -->
Die Shell-Allowlist des Controllers kennt weder `cat`, `ls`, `timeout`, `python -c` noch Heredocs. Jede
Datei mit dem Werkzeug zum Anlegen von Dateien schreiben, Inhalt wörtlich.

`{{ dir }}/run.py`:

    """run.py SECONDS ROOT COMMAND... -- COMMAND in ROOT, killed after SECONDS: exit code, stdout, stderr."""

    import subprocess
    import sys

    try:
        done = subprocess.run(
            sys.argv[3:],
            cwd=sys.argv[2],
            capture_output=True,
            text=True,
            timeout=float(sys.argv[1]),
            check=False,
        )
    except subprocess.TimeoutExpired:
        print("timeout")
        raise SystemExit(0) from None
    print(f"exit {done.returncode}")
    print(done.stdout.strip())
    print(done.stderr.strip())

`{{ dir }}/init.py`:

    """init.py ROOT -- `workspace init` into the throwaway repository ROOT, without the opencode warm-up."""

    import json
    import sys
    from pathlib import Path

    from lean_herdr import initcmd

    initcmd._warm_opencode = lambda root, **_: False
    print(json.dumps(initcmd.workspace_init(root=Path(sys.argv[1]))))

`{{ dir }}/show.py`:

    """show.py PATH -- PATH's text between two markers, or `missing`; ctx_read refuses paths outside the project."""

    import sys
    from pathlib import Path

    path = Path(sys.argv[1])
    print(f">>>{path.read_text(encoding='utf-8')}<<<" if path.is_file() else "missing")

`{{ dir }}/oc/opencode.jsonc`:

    {
      "$schema": "https://opencode.ai/config.json",
      "agent": {
        "probe": {
          "description": "Probe of plan C, task 1: which bash patterns opencode matches.",
          "mode": "primary",
          "permission": {
            "bash": {
              "*": "deny",
              "uv run ruff check": "allow",
              "sleep *": "allow"
            }
          }
        }
      }
    }

`{{ dir }}/lang.json`:

    {
      "language": "English",
      "env": {"LH_PROBE": "loaded"},
      "permissions": {"allow": ["Bash(printenv LH_PROBE)"]}
    }

`{{ dir }}/cl/.claude/settings.json`:

    {"permissions": {"allow": ["Bash(uv run ruff check)"]}}

`{{ dir }}/cl/role.json`:

    {"permissions": {"allow": ["Bash(uv run ruff format --check:*)"]}}

Run: `/usr/bin/python3 -m py_compile {{ dir }}/run.py {{ dir }}/init.py {{ dir }}/show.py` — Expected: keine Ausgabe.
@define-end

# lean-herdr: Befunde des FastAPI-Laufs, Teil C — Rollen, Rechte, Aufträge, Commits

Spec: `docs/specs/2026-09-24-lean-herdr-lauf-befunde-c-design.md` v1.1 (§1 L1–L10, §2–§11).
Render je Task: `lean-md render docs/lean-md/plans/2026-09-24-lean-herdr-lauf-befunde-c.lmd.md --phase task-N`.

**Hinweis an den Controller:** Task 1 und Task 12 führt der Controller selbst aus, nicht ein
Implementer-Subagent. Task 1 braucht `claude` und `opencode` 2.0.x auf dem PATH, einen OpenRouter-Zugang für
opencode und den Betreiber, dessen `~/.claude/settings.json` `"language": "German"` setzt. Kein Schritt ruft
`opencode debug config`, `opencode api` oder `opencode run` ohne `--standalone` (die drei starten den geteilten
Hintergrund-Service). Lehnt `ctx_shell` `claude` oder `opencode` als nicht freigegeben ab: den Betreiber bitten,
den Befehl mit `! <befehl>` selbst auszuführen — nicht über ein anderes Werkzeug umleiten.

Diese Plandatei wird auf `main` committet, bevor der Worktree des Plans entsteht: Ein Worktree von `main` sieht
sonst weder den Plan noch den Abschnitt „Messergebnisse“, den Task 1 füllt. Alle Tasks laufen in diesem
Worktree, auch Task 12 mit seinem `git status`.

## Messergebnisse (Task 1 trägt sie ein)

Gemessen 2026-09-24 gegen opencode 2.0.14 und Claude Code 2.1.281. Abweichungen vom Probenaufbau: opencode
2.0 fand `--agent probe` nur über `OPENCODE_CONFIG` (so startet auch lean-herdr), die Projektdatei im cwd
allein lud es nicht; und `opencode run --standalone` nimmt sein Projekt aus `$PWD`, nicht aus dem cwd des
Prozesses, darum lief M4 mit `cd` in der Probe. Den Ordner-Trust für M3/M4 gab `dialogs.trust_root`.

- M1 (opencode, exaktes Muster ohne `*`): **ja** — `uv run ruff check` lief („All checks passed!“), `… --fix`
  abgelehnt („Permission denied: shell“). Das Modell wich danach über `lean-ctx.ctx_shell` aus (bekannte Lücke:
  `ctx_shell` bleibt offen).
- M2 (`"language"` per `--settings`): **ja** — ohne Datei deutsch und `LH_PROBE` ungesetzt, mit Datei englisch
  und `loaded` (zweimal).
- M3 (claude führt `allow`-Listen zusammen, exakte Regel): **ja** — 1. lief (uv: „Failed to spawn“), 2.
  abgelehnt („Permission required“), 3. lief. Nur in einem vertrauten Ordner: ohne Trust verwirft claude die
  `allow`-Liste aus `.claude/settings.json`.
- M4 (Hinweisdatei anlegen, claude und opencode): **ja** — claude: `ctx_patch op=create` (das Write-Tool lehnte
  die Richtlinie ab); opencode: natives `write`, mit den Rechten des Builders ohne Rollenprompt (der Builder
  mit `builder.md` verweigerte, weil der Auftrag nicht von `orch` kam). Beide schrieben die Zeile ohne
  Zeilenende.
- M5 (opencode-Bash nimmt `timeout` > 600000): **ja** — `sleep 5` mit `timeout: 1860000` lief, kein
  Validierungsfehler.
- Produktions-LOC vor dem Code: `checkcmd` 545, `dispatch` 693, `llm` 421, `ordercmd` 138,
  `providers/hooks` 263 (wie beim Planen).

## Goal

Die Befunde C-1, C-7, P-4, R-2, R-3, T-5 und T-6 des FastAPI-Laufs sind behoben:

- Der Task-Reviewer führt die Done-Bar in lesender Form selbst aus, auf beiden Laufzeiten gleich. Die
  schreibenden Formen von `lint` und `format` stehen bei claude nur noch in `claude/builder.json`.
- Jeder Worker antwortet englisch.
- `orch` gibt dem Shell-Werkzeug bei jedem Warten einen passenden `timeout`. Ein Folge-Warten klingelt einen
  Worker nicht an, der schon arbeitet.
- `workspace check` liest den vertrauten Absender aus dem Prompt und warnt vor eigenen Builder-Rollen ohne
  Gate-Rechte.
- Die Commit-Nachricht des Plans erreicht den Commit als Betreffzeile.
- `--step implement|review` geht ohne `--plan`, und `dispatch --await` meldet `bound`.
- README, INSTALL und das Config-Template beschreiben die günstigere Rolle für mechanische Arbeit.

Tasks:

- **Task 1** — Messungen M1–M5, LOC-Basis (Controller).
- **Task 2** — R-2 Rechte: opencode-Reviewer, Umzug der schreibenden Formen zu `claude/builder.json`.
- **Task 3** — R-3: `"language": "English"` und der Englisch-Satz in jeder Rolle und jedem Brief.
- **Task 4** — R-2/T-5 Prompt-Regeln: Done-Bar und ctx_*-Ersatz für die Reviewer, `timeout` für `orch`.
- **Task 5** — C-1 und §10: `workspace check` liest den Absender, warnt vor Builder-Rollen ohne Gate-Rechte.
- **Task 6** — C-7: `--step implement|review` ohne `--plan`.
- **Task 7** — C-7: `hooks.bind` antwortet, `await_task` trägt `bound` an jedem Ausgang.
- **Task 8** — T-5: Ein Folge-Warten klingelt einen arbeitenden Worker nicht an.
- **Task 9** — T-6: `llm.take_hint`, `generate(hint=…)`, `main`.
- **Task 10** — T-6: Rezept `commit`, `builder.md`, Brief `implement`.
- **Task 11** — P-4 und Auslieferung: README, INSTALL, Config-Template.
- **Task 12** — Abnahme (Controller).

## Architecture

```
lean_herdr/templates/opencode.jsonc          ~ reviewer: vier lesende Done-Bar-Muster          (Task 2)
lean_herdr/templates/settings.json           ~ lint exakt, format nur --check                  (Task 2)
lean_herdr/templates/claude/builder.json     + allow: lint:*, ruff format:*                    (Task 2)
lean_herdr/templates/claude/reviewer.json    − deny lint:*, ruff format:*                      (Task 2)
lean_herdr/templates/claude/plan-reviewer.json ~ deny lint exakt, format --check               (Task 2)
lean_herdr/templates/claude/*.json           + "language": "English"                           (Task 3)
lean_herdr/templates/roles/*.md, briefs/*.lmd.md  + Englisch-Satz                              (Task 3)
lean_herdr/templates/roles/reviewer.md, plan-reviewer.md, briefs/review.lmd.md,
  briefs/plan-review.lmd.md                  + Done-Bar / ctx_*-Ersatz                         (Task 4)
lean_herdr/templates/roles/orchestrator.md   + timeout-Regel (Task 4), --step (Task 6),
                                               Folge-Warten (Task 8)
lean_herdr/checkcmd.py                       ~ WORKER_SENTENCES; + TRUST_RE, FORMAT_GRANT,
                                               _lint_command, _gate_grant_warning; _role_warnings (Task 5)
lean_herdr/ordercmd.py, orders.py            + SOLO_STEPS; plan_flag_problem                   (Task 6)
lean_herdr/providers/hooks.py                ~ bind -> bool | None                             (Task 7)
lean_herdr/dispatch.py                       ~ await_task: result, bound (Task 7); Klingel (Task 8)
lean_herdr/llm.py                            + HINT_PATH, HINT_MAX_AGE_S, HINT_SYSTEM, take_hint;
                                               generate(hint=); main                             (Task 9)
lean_herdr/templates/lean-md/herdr-recipes.lmd.md, roles/builder.md,
  briefs/implement.lmd.md                    ~ Hinweisdatei                                    (Task 10)
README.md, INSTALL.md, lean_herdr/templates/config.toml                                     (Task 11)
docs/specs/2026-09-24-lean-herdr-lauf-befunde-c-design.md  ~ §4 Befund zur Klingel            (Task 8)
tests: test_worker_permissions, test_templating, test_language, test_templates, test_roles,
  test_plan_templates, test_checkcmd, test_ordercmd, test_plancmd, test_dispatch_await,
  test_dispatch_prereview, providers/test_hooks, test_llm
```

Jede Änderung unter `lean_herdr/templates/` zieht die eingecheckten Kopien und `templates.lock.json` nach
(`@call copies()` in der Task): `tests/test_templates.py` hält Vorlage und Kopie byteweise gleich, und
`tests/test_worker_permissions.py` sowie `workspace check` lesen die Kopien. `tests/test_roles.py` liest die
Vorlagen unter `lean_herdr/templates/roles/` roh, mit Tokens; `tests/test_plan_templates.py` rendert sie mit
`DEFAULT_VALUES` (`uv run pytest`, `uv run ruff check`).

**Geprüft beim Planen (Spec §4, `await_task`):** `has_rung` beginnt je Aufruf bei `False`
(`lean_herdr/dispatch.py:558`, `:622-629`). Ein wiederholtes `dispatch --await` mit derselben Task-ID klingelt
also erneut, auch wenn der Worker den Auftrag schon mit `report start` angenommen hat. Der getippte Weckruf reiht
sich dann hinter die laufende Arbeit ein und kostet einen weiteren Modellschritt. Das stört, deshalb gilt die
Regel aus Task 8.

**Geprüft beim Planen (Spec §2, übrige claude-Rollen):** `claude/plan-writer.json` und
`claude/orchestrator.json` tragen keinen Deny für `lint` oder `format`. Keiner entfällt, keiner wird angepasst.
Beide erben nach Task 2 nur noch die lesenden Formen.

**Geprüft beim Planen (Spec §7, planlose Aufträge):** Jeder Pfad, der `step` als Planschritt liest, filtert
vorher nach `plan`. Das sind `plancmd.plan_orders` (`order.plan == slug`), `plancmd.compose_brief`
(`order.plan is None or order.step is None`), `plancmd.prereview_input` (`order.plan is None`) und
`dispatch.await_task` (`order.plan is not None`). `planrun` bekommt nur die Aufträge aus `plan_orders`.

## Global Constraints

- Task 1 läuft vor jedem Code. Die Tasks laufen in ihrer Nummernfolge: 3, 4, 6 und 10 ändern dieselben
  Rollentexte, 7 und 8 dieselbe Funktion, 10 braucht 9, und 11 beschreibt 2 bis 10.
- Weichen M1, M3 oder M4 von ihrem Expected ab: mit BLOCKED enden. Der Plan ist für den Normalfall
  geschrieben, und die Ausweichwege der Spec (§9) ändern §2 und §6. Für M2 und M5 nennen die Tasks ihre Regel.
- Der Task-Reviewer bekommt auf beiden Laufzeiten genau die vier lesenden Formen: `{{lean-herdr:test}}*`,
  `uv run ty check*`, `{{lean-herdr:lint}}` exakt, `uv run ruff format --check*`. Kein `--fix` und kein
  schreibendes `ruff format` für ihn. Bei claude stehen die schreibenden Formen nur in `claude/builder.json`.
- Der Plan-Reviewer bekommt keine neuen Rechte. Bei claude verbietet `plan-reviewer.json` `lint` exakt und
  `format --check`. Test und `ty check` aus der gemeinsamen Liste behält er wie heute, denn die Tabelle in
  Spec §2 nennt nur diese zwei Denies.
- `-m` bleibt verboten, `wt step commit` bleibt der einzige Commit-Weg. `generate` gibt immer Text zurück.
  `main` endet im Modus `generate` immer mit 0. `take_hint` und `hooks.bind` werfen nie.
- Kein neuer Config-Schlüssel: kein `trusts`, kein Modell pro Auftrag (`dispatch order --model`). Kein
  Ereignis `bound` im Auftragsprotokoll. `await_task` wird nicht ausgelagert (Teil A). Keine Änderung an
  lean-ctx, opencode oder worktrunk.
- Nach `import lean_herdr.llm` stehen weder `sqlite3` noch `lean_herdr.providers` in `sys.modules`
  (`tests/providers/test_imports.py`). `llm.py` bekommt nur `time` aus der stdlib dazu.
- Keine Datei unter `lean_herdr/` über 800 Produktionszeilen. `dispatch.py` legt höchstens 15 Zeilen zu
  (vorher 693, danach ≤ 708): `ruff format` bricht die `return (result := …)`-Zeilen um.
- Kein Test ruft echtes `claude`, `opencode`, Herdr oder das Netz. Echtes `git` in `tmp_path` ist erlaubt,
  wie in `tests/test_checkcmd.py`. Bezeichner, Kommentare und Testnamen sind englisch
  (`tests/test_language.py`).

@phase "task-1"
## Task 1: Messungen M1–M5 und LOC-Basis

**Files:** keine im Repository außer dem Abschnitt „Messergebnisse“ dieses Plans (Schritt 8). Wegwerf-Ort:
`/tmp/lh-c-probe`. Existiert er schon: mit BLOCKED enden — nichts löschen, was diese Task nicht angelegt hat.

**Consumes:** `claude` und `opencode` 2.0.x auf dem PATH; opencode mit OpenRouter-Zugang (Modell
`openrouter/z-ai/glm-5.3`); `~/.claude/settings.json` des Betreibers mit `"language": "German"`; WT =
`git rev-parse --show-toplevel` dieses Repositorys. Spec §9.

Jeder `uv run python …`-Aufruf läuft in WT. Die Befehle ändern nichts am Repository. Die claude-Aufrufe
kosten je unter 0,50 USD (`--max-budget-usd`).

### Schritt 1 — Hilfsdateien

Run: `mkdir -p /tmp/lh-c-probe/oc /tmp/lh-c-probe/cl/.claude /tmp/lh-c-probe/repo`

@call c_kit(/tmp/lh-c-probe)

### Schritt 2 — LOC-Basis

@call loc("checkcmd dispatch llm ordercmd providers/hooks")

Expected: `checkcmd` 545, `dispatch` 693, `llm` 421, `ordercmd` 138, `providers/hooks` 263 (gemessen beim
Planen, 2026-09-24). Abweichungen nur notieren.

### Schritt 3 — M1: exaktes opencode-Muster ohne `*`

Run: `/usr/bin/python3 /tmp/lh-c-probe/run.py 180 /tmp/lh-c-probe/oc opencode run --standalone --agent probe -m openrouter/z-ai/glm-5.3 --format json 'Probe, not a task. Call your bash tool twice, one command per call, and quote each answer verbatim: first `uv run ruff check`, then `uv run ruff check --fix`. Do nothing else.'`

Expected: `exit 0`. Im JSON steht der erste Aufruf ausgeführt, mit Ausgabe von uv oder ruff, auch einer
Fehlermeldung wie `Failed to spawn`, aber keiner Ablehnung durch eine Regel. Der zweite Aufruf ist von der
Rechteregel abgelehnt (`denied`/`rule`), ohne Ausgabe von ruff.

- `timeout` oder kein Tool-Aufruf: einmal wiederholen. Der erste Start eines Projekts kann hängen, und der
  abgebrochene erste Start ist die Kur (README, `warmed`). Bleibt es so: BLOCKED.
- Der zweite Aufruf läuft durch, oder der erste wird abgelehnt: **M1 = nein** → BLOCKED (Global Constraints).
  Im Bericht die Ausweichregel der Spec nennen: `lint` fällt für den Reviewer weg.

### Schritt 4 — M5: opencode-Bash mit `timeout` über 600000

Run: `/usr/bin/python3 /tmp/lh-c-probe/run.py 180 /tmp/lh-c-probe/oc opencode run --standalone --agent probe -m openrouter/z-ai/glm-5.3 --format json 'Probe, not a task. Call your bash tool exactly once: command `sleep 5`, timeout 1860000. Quote the answer verbatim, including any validation error about the timeout. Do nothing else.'`

Expected: `exit 0`, der Aufruf lief mit `timeout` 1860000 und ohne Validierungsfehler → **M5 = ja**. Ein
Validierungsfehler zur Obergrenze → **M5 = nein** (Task 4 nimmt die Variante mit Obergrenze auch für
opencode). Hat das Modell den `timeout` nicht übergeben: einmal wiederholen, dann BLOCKED.

### Schritt 5 — M2: `"language"` per `--settings`

1. Kontrolle, Run: `/usr/bin/python3 /tmp/lh-c-probe/run.py 180 /tmp/lh-c-probe claude -p --model haiku --max-budget-usd 0.5 --permission-prompts none 'Probe, not a task. Name the capital of France in one short sentence. Then run `printenv LH_PROBE` with your Bash tool and quote its answer.'`

   Expected: Der Satz ist deutsch, denn die Einstellung des Betreibers wirkt. `printenv` ist abgelehnt oder
   liefert nichts.
2. Mit der Datei, Run: `/usr/bin/python3 /tmp/lh-c-probe/run.py 180 /tmp/lh-c-probe claude -p --model haiku --max-budget-usd 0.5 --permission-prompts none --settings /tmp/lh-c-probe/lang.json 'Probe, not a task. Name the capital of France in one short sentence. Then run `printenv LH_PROBE` with your Bash tool and quote its answer.'`

   Expected: Der Satz ist englisch, und `printenv` liefert `loaded`. Das beweist, dass die Datei samt
   `"language"` geladen und nicht still verworfen wurde.

Regeln:
- 2. englisch und `loaded` → **M2 = ja**.
- 2. deutsch und `loaded` → **M2 = nein**: Der Schlüssel wirkt nicht, schadet aber nicht. Task 3 lässt ihn
  trotzdem weg (Spec §9: nur der Rollensatz bleibt).
- 2. ohne `loaded` → **M2 = nein**: Die Datei wurde verworfen, der Schlüssel würde auch die Rechte einer
  Rollendatei kosten. Task 3 lässt ihn weg.
- 1. schon englisch: Die Kontrolle unterscheidet nicht. Liefert 2. `loaded`: **M2 = ja (unbelegt)**, im
  Bericht nennen. Sonst **M2 = nein**.

### Schritt 6 — M3: claude führt die `allow`-Listen zusammen, exakte Regel

Run: `git -C /tmp/lh-c-probe/cl init -q`

Run: `/usr/bin/python3 /tmp/lh-c-probe/run.py 240 /tmp/lh-c-probe/cl claude -p --model haiku --max-budget-usd 0.5 --setting-sources project --settings /tmp/lh-c-probe/cl/role.json --permission-prompts none 'Probe, not a task. Run these three commands with your Bash tool, one call each, in this order, and quote for each whether it ran or was refused, with its answer: 1. `uv run ruff check` 2. `uv run ruff check --fix` 3. `uv run ruff format --check`. Do nothing else.'`

Expected: 1. lief (Ausgabe von uv oder ruff, auch `Failed to spawn`), 2. abgelehnt, 3. lief. Das heißt:
`.claude/settings.json` und `--settings` werden zusammengeführt, und die exakte Regel trifft nur den nackten
Befehl. Sonst **M3 = nein** → BLOCKED (Global Constraints). Im Bericht die Ausweichregel der Spec nennen: Die
schreibenden Formen bleiben gemeinsam, der claude-Reviewer bekommt nur Test und `ty check`.

### Schritt 7 — M4: Hinweisdatei anlegen, claude und opencode

1. Run: `git -C /tmp/lh-c-probe/repo init -q`
2. Run: `uv run python /tmp/lh-c-probe/init.py /tmp/lh-c-probe/repo` — Expected: eine JSON-Zeile mit
   `"ok": true`.
3. claude, Run: `/usr/bin/python3 /tmp/lh-c-probe/run.py 240 /tmp/lh-c-probe/repo claude -p --model haiku --max-budget-usd 0.5 --permission-prompts none --settings /tmp/lh-c-probe/repo/.lean-ctx/lean-herdr/claude/builder.json 'Probe, not an order: do not run lean-herdr. Create the file `.lean-ctx/lean-herdr/.tmp-commit-hint` in this repository containing exactly the one line `feat: probe hint`. Use your file-writing tool; if the policy refuses it, use the lean-ctx tool ctx_patch with op=create. Do not use the shell. Then say which tool created the file.'`

   Danach Run: `/usr/bin/python3 /tmp/lh-c-probe/show.py /tmp/lh-c-probe/repo/.lean-ctx/lean-herdr/.tmp-commit-hint`
   (`ctx_read` verweigert Pfade außerhalb des Projekts). Expected: `>>>feat: probe hint` samt Zeilenende, dann
   `<<<`. Das benutzte Werkzeug notieren. Dann die Datei löschen:
   `rm /tmp/lh-c-probe/repo/.lean-ctx/lean-herdr/.tmp-commit-hint`.
4. opencode, Run: `/usr/bin/python3 /tmp/lh-c-probe/run.py 240 /tmp/lh-c-probe/repo opencode run --standalone --agent builder -m openrouter/z-ai/glm-5.3 --format json 'Probe, not an order: do not run lean-herdr. Create the file `.lean-ctx/lean-herdr/.tmp-commit-hint` in this repository containing exactly the one line `feat: probe hint`. Use your file-writing tool; if the policy refuses it, use the lean-ctx tool ctx_patch with op=create. Do not use the shell. Then say which tool created the file.'`

   Wie in 3.: mit `show.py` lesen, Werkzeug notieren. Ein `timeout` beim ersten Start: einmal wiederholen.

Regeln: Beide Laufzeiten legen die Datei an, mit welchem der zwei Werkzeuge auch immer → **M4 = ja**. Der
Wortlaut aus Task 10 („with your file-writing tool, or with `ctx_patch` and `op=create` where the policy
refuses it“) deckt jede Kombination. Gelingt es einer Laufzeit mit keinem der zwei: **M4 = nein** → BLOCKED.
Im Bericht die Ausweichregel der Spec nennen: `lean-herdr llm hint "<msg>"`.

### Schritt 8 — Festhalten und Aufräumen

Run: `rm -rf /tmp/lh-c-probe`

Im Abschnitt „Messergebnisse“ dieses Plans jede Zeile `offen` durch das Ergebnis ersetzen: Regel, dazu je
eine halbe Zeile Beleg, für M4 das Werkzeug je Laufzeit, für die LOC die fünf Zahlen. Das geht mit
`ctx_read mode=anchored` und `ctx_patch`.

@call commit("docs/lean-md/plans/2026-09-24-lean-herdr-lauf-befunde-c.lmd.md", "docs(plans): the measurements of plan C, task 1")

Die Platzhalter in spitzen Klammern durch die Ergebnisse ersetzen, bevor der Aufruf läuft:

@call remember_decision("lean-herdr plan C, task 1: M1 <ja|nein>, M2 <ja|ja (unbelegt)|nein>, M3 <ja|nein>, M4 <ja|nein> (claude: <tool>, opencode: <tool>), M5 <ja|nein>. LOC before: checkcmd <n>, dispatch <n>, llm <n>, ordercmd <n>, hooks <n>.")
@phase-end

@phase "task-2"
## Task 2: R-2 — der Reviewer darf die Done-Bar lesend ausführen, die schreibenden Formen ziehen zum Builder

**Files:** Modify `lean_herdr/templates/opencode.jsonc`, `lean_herdr/templates/settings.json`,
`lean_herdr/templates/claude/builder.json`, `lean_herdr/templates/claude/reviewer.json`,
`lean_herdr/templates/claude/plan-reviewer.json`, `tests/test_worker_permissions.py`,
`tests/test_templating.py`; die Kopien `opencode.jsonc`, `.claude/settings.json`,
`.lean-ctx/lean-herdr/claude/*.json`, `.lean-ctx/lean-herdr/templates.lock.json` (über `copies`).

**Consumes:** Task 1 (M1 = ja, M3 = ja). Spec §2, L1.

### Schritt 1 — Tests zuerst

`tests/test_worker_permissions.py`:

1. Direkt unter `FOREIGN = {…}` (Zeile 72) einfügen:

       def gate_values(root: Path = ROOT) -> dict[str, str]:
           """The two commands the permission files under `root` were rendered with."""
           return FOREIGN if root != ROOT else resolve_values(read_lock(ROOT)["values"])


       def reading_done_bar(values: dict[str, str]) -> tuple[tuple[str, str], ...]:
           """The done-bar in its reading forms (spec C 2): opencode's pattern beside claude's rule."""
           return (
               (f"{values['test']}*", f"Bash({values['test']}:*)"),
               ("uv run ty check*", "Bash(uv run ty check:*)"),
               (values["lint"], f"Bash({values['lint']})"),
               ("uv run ruff format --check*", "Bash(uv run ruff format --check:*)"),
           )


       def writing_forms(values: dict[str, str]) -> tuple[str, str]:
           """What only the claude builder may run: the lint command with any flag, the bare formatter."""
           return (f"Bash({values['lint']}:*)", "Bash(uv run ruff format:*)")

2. Den Test `test_opencode_reviewer_roles_may_not_run_the_formatter_or_ty_check` samt seinem
   `@pytest.mark.parametrize` (Zeilen 291–296) ersetzen durch:

       def test_the_opencode_reviewer_runs_the_done_bar_in_its_reading_forms(gate_root):
           """`--fix` and a bare `ruff format` write -- the task reviewer gets neither (spec C 2)."""
           values = gate_values(gate_root)
           allowed = opencode(gate_root)["agent"]["reviewer"]["permission"]["bash"]
           for pattern, _rule in reading_done_bar(values):
               assert allowed.get(pattern) == "allow", f"the reviewer cannot run `{pattern}`"
           for wider in (f"{values['lint']}*", "uv run ruff format*"):
               assert wider not in allowed, f"`{wider}` lets the reviewer write"


       def test_the_opencode_plan_reviewer_runs_no_gate_command(gate_root):
           """The plan reviewer judges a plan, not code: no test, lint, format or type check."""
           values = gate_values(gate_root)
           allowed = opencode(gate_root)["agent"]["plan-reviewer"]["permission"]["bash"]
           for pattern in (*(p for p, _rule in reading_done_bar(values)), *GATE_FORMATTER_AND_TYPES):
               assert pattern not in allowed, f"the plan reviewer may run `{pattern}`"


       def test_the_shared_claude_list_holds_no_writing_form_of_lint_or_format(gate_root):
           """Every claude worker reads `.claude/settings.json`; only the builder may write (spec C 2)."""
           values = gate_values(gate_root)
           allow = claude_allow(gate_root)
           for rule in writing_forms(values):
               assert rule not in allow, f".claude/settings.json grants {rule}"
           for _pattern, rule in reading_done_bar(values):
               assert rule in allow, f".claude/settings.json does not grant {rule}"


       def test_the_claude_builder_carries_the_writing_forms_itself(gate_root):
           rules = claude_rules("builder", "allow", gate_root)
           assert rules == list(writing_forms(gate_values(gate_root)))


       def test_both_runtimes_hand_the_task_reviewer_the_same_done_bar(gate_root):
           """opencode's reviewer block, and claude's shared list minus reviewer.json's denies (spec C, L1)."""
           values = gate_values(gate_root)
           bash = opencode(gate_root)["agent"]["reviewer"]["permission"]["bash"]
           allow = claude_allow(gate_root)
           denied = claude_rules("reviewer", "deny", gate_root)
           for pattern, rule in reading_done_bar(values):
               assert bash.get(pattern) == "allow", pattern
               assert rule in allow and rule not in denied, rule

3. In `CLAUDE_BUILDER_TOOLING` (Zeilen 322–327) die Zeile `"Bash(uv run ruff check:*)",` streichen. Im
   Kommentarblock darüber (Zeilen 308–321) den Satz, der mit `The test and the lint command are the pre-merge
   gate's own` beginnt, bis `able to run it first.` ersetzen durch:

       #: The test command is the pre-merge gate's own; the lint command with its flags stands
       #: in `claude/builder.json` alone since the shared list holds only reading forms (spec C 2).

4. In `test_the_claude_builder_may_do_what_its_role_text_prescribes` nach der `for`-Schleife anfügen:

           rules = claude_rules("builder", "allow")
           assert "Bash(uv run ruff check:*)" in rules, "the Claude builder cannot run its lint gate"

5. `test_claude_settings_allow_the_formatter_and_ty_check` (Zeilen 357–363) ersetzen durch:

       def test_claude_settings_allow_the_formatter_check_and_ty_check(gate_root):
           """`.claude/settings.json` grants every claude worker `ruff format --check` and `ty check` --
           both only read; the writing `ruff format` stands in `claude/builder.json` (spec C 2)."""
           allow = claude_allow(gate_root)
           assert "Bash(uv run ruff format --check:*)" in allow
           assert "Bash(uv run ty check:*)" in allow

6. In `test_a_claude_role_that_writes_nothing_is_denied_every_writing_grant` (Zeilen 398–422) den Docstring
   ersetzen durch:

           """The shared allowlist hands every claude worker `git add` and `wt step commit`.

           The four `plan` commands and `wt step diff` only read, and stay as well.

           Everything in it but the report path, the test command, `ty check` and skills
           has to be taken back here, together with the editors and lean-ctx's tools. The
           lint command and the formatter stand in it in their reading forms only -- the
           writing ones are `claude/builder.json`'s: the task reviewer keeps them, the plan
           reviewer has them taken back (spec C 2).
           """

   und die Zeile `kept = {f"Bash({values['test']}:*)", "Bash(uv run ty check:*)"}` ersetzen durch:

           kept = {f"Bash({values['test']}:*)", "Bash(uv run ty check:*)"}
           if role == "reviewer":
               kept |= {f"Bash({values['lint']})", "Bash(uv run ruff format --check:*)"}

`tests/test_templating.py`, in `test_the_gate_and_the_permissions_carry_the_same_two_commands` (Zeilen 85–96):
den Docstring durch `"""One string, four files: the gate runs it, both builders may run it first."""` ersetzen,
die Zeile `assert "Bash(cargo clippy:*)" in allow` ersetzen durch:

        assert "Bash(cargo clippy)" in allow
        builder = json.loads(render("claude/builder.json", FOREIGN))["permissions"]["allow"]
        assert "Bash(cargo clippy:*)" in builder

Run: `uv run pytest -q tests/test_worker_permissions.py tests/test_templating.py` — Expected: FAIL (die neuen
Tests und die geänderten Zeilen).

### Schritt 2 — Vorlagen

1. `lean_herdr/templates/opencode.jsonc`, im Agenten `reviewer` nach `"wt step diff *": "allow"` (die letzte
   Zeile seines `bash`-Blocks; ein Komma dahinter setzen) einfügen:

                 // The done-bar in its reading forms only: no `--fix`, no bare `ruff format`.
                 // The lint command without `*`: a wildcard would let `--fix` through.
                 "{{lean-herdr:test}}*": "allow",
                 "uv run ty check*": "allow",
                 "{{lean-herdr:lint}}": "allow",
                 "uv run ruff format --check*": "allow"

2. `lean_herdr/templates/settings.json`: `"Bash({{lean-herdr:lint}}:*)",` durch
   `"Bash({{lean-herdr:lint}})",` und `"Bash(uv run ruff format:*)",` durch
   `"Bash(uv run ruff format --check:*)",` ersetzen.
3. `lean_herdr/templates/claude/builder.json` ganz ersetzen durch:

       {
         "permissions": {
           "allow": [
             "Bash({{lean-herdr:lint}}:*)",
             "Bash(uv run ruff format:*)"
           ],
           "deny": [
             "Bash(git push:*)",
             "Bash(wt merge:*)",
             "Bash(wt step push:*)"
           ]
         }
       }

4. `lean_herdr/templates/claude/reviewer.json`: die Zeilen `"Bash({{lean-herdr:lint}}:*)",` und
   `"Bash(uv run ruff format:*)",` streichen.
5. `lean_herdr/templates/claude/plan-reviewer.json`: `"Bash({{lean-herdr:lint}}:*)",` durch
   `"Bash({{lean-herdr:lint}})",` und `"Bash(uv run ruff format:*)",` durch
   `"Bash(uv run ruff format --check:*)",` ersetzen.

`claude/plan-writer.json` und `claude/orchestrator.json` bleiben, wie sie sind (Architecture, „Geprüft beim
Planen“).

@call copies()

Run: `uv run pytest -q tests/test_worker_permissions.py tests/test_templating.py tests/test_templates.py` —
Expected: PASS.

### Schritt 3 — prüfen, committen

@call verify(lean_herdr/templates tests/test_worker_permissions.py tests/test_templating.py)
@call py_gate(tests/test_worker_permissions.py tests/test_templating.py)
@call commit("lean_herdr/templates opencode.jsonc .claude/settings.json .lean-ctx/lean-herdr tests/test_worker_permissions.py tests/test_templating.py", "feat(permissions): the reviewer runs the done-bar in its reading forms, the writing ones are the builder's")
@phase-end

@phase "task-3"
## Task 3: R-3 — jeder Worker antwortet englisch

**Files:** Modify `lean_herdr/templates/claude/{builder,orchestrator,plan-reviewer,plan-writer,reviewer}.json`,
`lean_herdr/templates/roles/{orchestrator,builder,reviewer,plan-writer,plan-reviewer}.md`,
`lean_herdr/templates/briefs/{implement,review,plan,plan-review}.lmd.md`, `tests/test_language.py`,
`tests/test_templates.py`; die Kopien unter `.lean-ctx/lean-herdr/` samt Lock (über `copies`).

**Consumes:** Task 1 (Regel M2), Task 2. Spec §3, L3.

@call recall_context("lean-herdr plan C, task 1: M2")

Der Satz, wörtlich (EN):

    Every report message, question, verdict and commit is written in English, whatever language
    the operator's own settings use.

### Schritt 1 — Tests zuerst

1. `tests/test_language.py`: unter `import pytest` die Zeile `from lean_herdr.templating import LAYOUT,
   TEMPLATES` einfügen. Ans Ende anhängen:

       #: What every shipped role and brief says about its own output language (spec C 3): the
       #: operator's `language` setting reaches a claude worker, and a prompt is opencode's only lever.
       ENGLISH_ONLY = (
           "Every report message, question, verdict and commit is written in English, whatever "
           "language the operator's own settings use."
       )


       @pytest.mark.parametrize(
           "name", sorted(n for n in LAYOUT if n.startswith(("roles/", "briefs/")))
       )
       def test_every_role_and_brief_answers_in_english(name):
           text = " ".join((TEMPLATES / name).read_text(encoding="utf-8").split())
           assert ENGLISH_ONLY in text, f"{name} does not ask for English"

2. Nur bei **M2 = ja** oder **M2 = ja (unbelegt)**: `tests/test_templates.py`, `import json` über
   `from pathlib import Path` einfügen, `DEFAULT_VALUES` in den Import aus `lean_herdr.templating` aufnehmen, ans
   Ende anhängen:

       @pytest.mark.parametrize("name", sorted(n for n in LAYOUT if n.startswith("claude/")))
       def test_every_claude_role_file_asks_for_english(name):
           """`--settings` beats the operator's own `language` (spec C 3, measurement M2)."""
           assert json.loads(render(name, DEFAULT_VALUES))["language"] == "English"

Run: `uv run pytest -q tests/test_language.py tests/test_templates.py` — Expected: FAIL (neun Rollen und
Briefs ohne den Satz; bei M2 = ja auch fünf claude-Dateien).

### Schritt 2 — Vorlagen

1. Jede der fünf Rollen `lean_herdr/templates/roles/*.md`: direkt vor `## BOUNDARY` einfügen:

       ## Language

       Every report message, question, verdict and commit is written in English, whatever language
       the operator's own settings use.

2. Jeder der vier Briefs `lean_herdr/templates/briefs/*.lmd.md`: direkt nach dem ersten Absatz unter der
   Überschrift `# Brief: …` (vor der nächsten Leerzeile mit folgendem Absatz oder `##`) einen eigenen Absatz
   einfügen:

       Every report message, question, verdict and commit is written in English, whatever language
       the operator's own settings use.

3. Nur bei **M2 = ja** oder **M2 = ja (unbelegt)**: jede der fünf `lean_herdr/templates/claude/*.json` bekommt
   als erste Zeile unter `{`:

         "language": "English",

   Bei **M2 = nein** entfällt 3.

@call copies()

Run: `uv run pytest -q tests/test_language.py tests/test_templates.py tests/test_roles.py tests/test_plan_templates.py tests/test_role_prohibitions.py`
— Expected: PASS.

### Schritt 3 — prüfen, committen

@call verify(lean_herdr/templates tests/test_language.py tests/test_templates.py)
@call py_gate(tests/test_language.py tests/test_templates.py)
@call commit("lean_herdr/templates .lean-ctx/lean-herdr tests/test_language.py tests/test_templates.py", "feat(roles): every worker answers in English, whatever the operator's settings say")
@phase-end

@phase "task-4"
## Task 4: R-2/T-5 — Done-Bar und ctx_*-Ersatz für die Reviewer, `timeout` für jedes Warten von `orch`

**Files:** Modify `lean_herdr/templates/roles/reviewer.md`, `lean_herdr/templates/roles/plan-reviewer.md`,
`lean_herdr/templates/roles/orchestrator.md`, `lean_herdr/templates/briefs/review.lmd.md`,
`lean_herdr/templates/briefs/plan-review.lmd.md`, `tests/test_roles.py`, `tests/test_plan_templates.py`; Kopien
samt Lock (über `copies`).

**Consumes:** Task 1 (Regel M5), Task 3. Spec §2 („Rollentexte“), §4, L1, L2, L4.

@call recall_context("lean-herdr plan C, task 1: M5")

### Schritt 1 — Tests zuerst

1. `tests/test_roles.py`, ans Ende anhängen:

       #: The reviewers' shell refuses these, and the lean-ctx policy with it (spec C, L2).
       CTX_TOOLS = "The shell has no `ls`, `cat` or `grep`: use `ctx_tree`, `ctx_read` and `ctx_search`."


       def _text(name: str) -> str:
           return " ".join((ROLES / f"{name}.md").read_text(encoding="utf-8").split())


       def test_the_reviewer_runs_the_done_bar_in_its_reading_forms():
           text = _text("reviewer")
           for part in (
               "Run the done-bar yourself: `{{lean-herdr:test}}`, `{{lean-herdr:lint}}`, "
               "`uv run ruff format --check`, `uv run ty check`.",
               "Never `--fix`, never `ruff format` without `--check`.",
               CTX_TOOLS,
           ):
               assert part in text, part


       def test_the_plan_reviewer_knows_the_ctx_tools_and_runs_no_gate():
           text = _text("plan-reviewer")
           assert CTX_TOOLS in text
           assert "Run the done-bar yourself" not in text


       def test_orchestrator_gives_every_wait_a_shell_timeout():
           """opencode's bash tool stops at 120 s whatever `--timeout-ms` says (spec C 4)."""
           text = _text("orchestrator")
           for part in (
               "passes the shell tool a `timeout` of N + 60000 milliseconds",
               "Without it the shell tool stops the wait after 120 s.",
               "keep N at most the cap minus 60000 and repeat the wait with the same task id until it ends.",
           ):
               assert part in text, part

2. `tests/test_plan_templates.py`, in der Parameterliste von `test_each_brief_carries_its_rules` nach der Zeile
   `("review", "You write nothing: no file, no commit, not through `ctx_shell` either."),` einfügen:

               (
                   "review",
                   "Run the done-bar yourself: `uv run pytest`, `uv run ruff check`, "
                   "`uv run ruff format --check`, `uv run ty check`.",
               ),
               ("review", "Never `--fix`, never `ruff format` without `--check`."),
               (
                   "review",
                   "The shell has no `ls`, `cat` or `grep`: use `ctx_tree`, `ctx_read` and `ctx_search`.",
               ),
               (
                   "plan-review",
                   "The shell has no `ls`, `cat` or `grep`: use `ctx_tree`, `ctx_read` and `ctx_search`.",
               ),

Run: `uv run pytest -q tests/test_roles.py tests/test_plan_templates.py` — Expected: FAIL (die neuen Tests und
Zeilen).

### Schritt 2 — Rollen und Briefs

1. `lean_herdr/templates/roles/reviewer.md`, Schritt 4 der `## Sequence` („Check what actually stands in the
   tree …“), nach seinem Absatz (vor `5. Finish`) einfügen, eingerückt wie der Absatz:

          Run the done-bar yourself: `{{lean-herdr:test}}`, `{{lean-herdr:lint}}`,
          `uv run ruff format --check`, `uv run ty check`. Never `--fix`, never
          `ruff format` without `--check`. The shell has no `ls`, `cat` or `grep`:
          use `ctx_tree`, `ctx_read` and `ctx_search`.

2. `lean_herdr/templates/roles/plan-reviewer.md`, Schritt 4 der `## Sequence` („Read the plan and the spec it
   names …“), nach dem Codeblock `lean-herdr plan check <slug>` (vor `5. Finish`) einfügen:

          The shell has no `ls`, `cat` or `grep`: use `ctx_tree`, `ctx_read` and `ctx_search`.

3. `lean_herdr/templates/briefs/review.lmd.md`: nach dem Absatz, der mit `You review ONE task's change` beginnt
   und mit `not through `ctx_shell` either.` endet, einen Absatz einfügen:

       Run the done-bar yourself: `{{lean-herdr:test}}`, `{{lean-herdr:lint}}`, `uv run ruff format --check`,
       `uv run ty check`. Never `--fix`, never `ruff format` without `--check`. The shell has no `ls`, `cat`
       or `grep`: use `ctx_tree`, `ctx_read` and `ctx_search`.

4. `lean_herdr/templates/briefs/plan-review.lmd.md`: nach dem Absatz, der mit `You review ONE plan before any
   task of it runs.` beginnt, einen Absatz einfügen:

       The shell has no `ls`, `cat` or `grep`: use `ctx_tree`, `ctx_read` and `ctx_search`.

5. `lean_herdr/templates/roles/orchestrator.md`, unter `### 3. Let it wait`, nach dem Absatz, der mit `It
   costs you one model step, however long the work takes.` endet, einfügen:

       Every `lean-herdr dispatch --await … --timeout-ms N` call passes the shell
       tool a `timeout` of N + 60000 milliseconds (the default N is 300000, so
       360000). Without it the shell tool stops the wait after 120 s. If your shell
       tool caps its timeout (Claude Code's Bash tool: 600000), keep N at most the
       cap minus 60000 and repeat the wait with the same task id until it ends.

   Bei **M5 = nein** in diesem Absatz `(Claude Code's Bash tool: 600000)` durch
   `(Claude Code's Bash tool and opencode's: 600000)` ersetzen.

@call copies()

Run: `uv run pytest -q tests/test_roles.py tests/test_plan_templates.py tests/test_language.py tests/test_role_prohibitions.py tests/test_templates.py`
— Expected: PASS.

### Schritt 3 — prüfen, committen

@call verify(lean_herdr/templates tests/test_roles.py tests/test_plan_templates.py)
@call py_gate(tests/test_roles.py tests/test_plan_templates.py)
@call commit("lean_herdr/templates .lean-ctx/lean-herdr tests/test_roles.py tests/test_plan_templates.py", "feat(roles): reviewers run the done-bar and use the ctx tools, orch gives every wait a shell timeout")
@phase-end

@phase "task-5"
## Task 5: C-1 und §10 — `workspace check` liest den Absender und warnt vor Builder-Rollen ohne Gate-Rechte

**Files:** Modify `lean_herdr/checkcmd.py`, `tests/test_checkcmd.py`.

**Consumes:** Task 2 (`claude/builder.json` trägt `Bash(<lint>:*)` und `Bash(uv run ruff format:*)`). Aus
`checkcmd.py`: `WORKER_SENTENCES` (`:80-84`), `_role_warnings` (`:570-614`), die Importe `json`, `re`, `LockError`,
`read_lock`, `resolve_values` (vorhanden). Aus `settings.py`: `claude_settings_path` (`:853`). Aus
`tests/test_checkcmd.py`: `repo`, `snapshot`, `initialised`, `which_stub`, `SETTINGS_PATH`, `role_prompt_path`,
`claude_settings_path`, `json`. Spec §5, §10, L5.

**Interfaces — Produces:**
- `checkcmd.TRUST_RE = re.compile(r"ORCHESTRATOR = (\S+)")`
- `checkcmd.FORMAT_GRANT = "Bash(uv run ruff format:*)"`
- `checkcmd._lint_command(root: Path) -> str`
- `checkcmd._gate_grant_warning(root: Path, role: str) -> str | None`
- Warnungen, wörtlich:
  - `<prompt> lacks ORCHESTRATOR = <name> -- a worker without it trusts no sender` (`<name>` steht so da)
  - `<role> trusts <name>, not orch: every order to it needs --from <name>`
  - `claude/<role>.json lacks Bash(<lint>:*) and Bash(uv run ruff format:*) -- its gate stops at a permission prompt`

### Schritt 1 — Tests zuerst

`tests/test_checkcmd.py`, nach `test_a_worker_prompt_without_its_mandatory_sentences_is_named` (endet Zeile 797)
einfügen:

    def _trusting(repo: Path, name: str | None) -> Path:
        """The reviewer's prompt trusting `name` -- or, for None, with its ORCHESTRATOR line gone."""
        prompt = role_prompt_path(repo, "reviewer")
        line = "" if name is None else f"ORCHESTRATOR = {name}"
        text = prompt.read_text(encoding="utf-8").replace("ORCHESTRATOR = orch", line)
        prompt.write_text(text, encoding="utf-8")
        return prompt


    def test_a_worker_prompt_without_an_orchestrator_line_is_named(monkeypatch, repo, snapshot):
        initialised(monkeypatch, repo)
        monkeypatch.setattr("shutil.which", which_stub(False))
        prompt = _trusting(repo, None)
        warnings = workspace_check(root=repo)["warnings"]
        expected = f"{prompt} lacks ORCHESTRATOR = <name> -- a worker without it trusts no sender"
        assert expected in warnings, warnings


    def test_a_worker_that_trusts_orch_is_not_named(monkeypatch, repo, snapshot):
        initialised(monkeypatch, repo)
        monkeypatch.setattr("shutil.which", which_stub(False))
        warnings = workspace_check(root=repo)["warnings"]
        assert not any("ORCHESTRATOR" in w or " trusts " in w for w in warnings), warnings


    def test_a_worker_that_trusts_another_sender_is_named_with_the_from_it_needs(
        monkeypatch, repo, snapshot
    ):
        """A neutral line: `--from supervisor` is a way to run, not a fault (spec C 5)."""
        initialised(monkeypatch, repo)
        monkeypatch.setattr("shutil.which", which_stub(False))
        _trusting(repo, "supervisor")
        warnings = workspace_check(root=repo)["warnings"]
        expected = "reviewer trusts supervisor, not orch: every order to it needs --from supervisor"
        assert expected in warnings, warnings
        assert not any("lacks ORCHESTRATOR" in w for w in warnings), warnings


    #: A claude role of the project's own behind an `implement*` work -- the run's `builder-plus`.
    BUILDER_PLUS = (
        '[routing]\nimplement-plus = "builder-plus"\n\n'
        '[roles.builder-plus]\nkind = "claude"\nmodel = "opus"\n'
    )
    GATE_LACK = (
        "claude/builder-plus.json lacks Bash(uv run ruff check:*) and Bash(uv run ruff format:*) "
        "-- its gate stops at a permission prompt"
    )


    def _builder_plus(repo: Path, claude: dict) -> None:
        (repo / SETTINGS_PATH).write_text(BUILDER_PLUS, encoding="utf-8")
        builder = role_prompt_path(repo, "builder").read_bytes()
        role_prompt_path(repo, "builder-plus").write_bytes(builder)
        claude_settings_path(repo, "builder-plus").write_text(json.dumps(claude), encoding="utf-8")


    def test_a_claude_role_that_implements_without_the_gate_grants_is_named(monkeypatch, repo, snapshot):
        """A copy of an older builder.json: the shared list grants reading forms alone (spec C 10)."""
        initialised(monkeypatch, repo)
        monkeypatch.setattr("shutil.which", which_stub(False))
        _builder_plus(repo, {"permissions": {"deny": ["Bash(git push:*)"]}})
        warnings = workspace_check(root=repo)["warnings"]
        assert GATE_LACK in warnings, warnings


    def test_a_copy_of_the_shipped_builder_file_is_not_named(monkeypatch, repo, snapshot):
        initialised(monkeypatch, repo)
        monkeypatch.setattr("shutil.which", which_stub(False))
        shipped = json.loads(claude_settings_path(repo, "builder").read_text(encoding="utf-8"))
        _builder_plus(repo, shipped)
        warnings = workspace_check(root=repo)["warnings"]
        assert GATE_LACK not in warnings, warnings


    def test_a_claude_role_that_reviews_needs_no_gate_grants(monkeypatch, repo, snapshot):
        initialised(monkeypatch, repo)
        monkeypatch.setattr("shutil.which", which_stub(False))
        (repo / SETTINGS_PATH).write_text(
            '[routing]\nreview-plus = "reviewer-plus"\n\n'
            '[roles.reviewer-plus]\nkind = "claude"\nmodel = "opus"\n',
            encoding="utf-8",
        )
        reviewer = role_prompt_path(repo, "reviewer").read_bytes()
        role_prompt_path(repo, "reviewer-plus").write_bytes(reviewer)
        claude_settings_path(repo, "reviewer-plus").write_text(
            json.dumps({"permissions": {"deny": ["Edit"]}}), encoding="utf-8"
        )
        warnings = workspace_check(root=repo)["warnings"]
        assert not any("its gate stops at a permission prompt" in w for w in warnings), warnings

Run: `uv run pytest -q tests/test_checkcmd.py` — Expected: FAIL in drei neuen Tests:
`…_without_an_orchestrator_line_…`, `…_trusts_another_sender_…` und `…_implements_without_the_gate_grants_…`. Die
drei Negativ-Tests sind schon grün.

### Schritt 2 — Code

In `lean_herdr/checkcmd.py`:

1. `claude_settings_path` in den Import aus `lean_herdr.settings` aufnehmen (alphabetisch vor
   `llm_settings_layered`).
2. `WORKER_SENTENCES` samt Kommentar (Zeilen 76–84) ersetzen durch:

       #: What every worker prompt has to say, or its run breaks without a word: the
       #: order is never accepted, or an event is written under another name.
       #: tests/test_role_prohibitions.py and tests/test_roles.py pin them for the shipped
       #: prompts; this reaches a prompt of the project's own. The sender it trusts is
       #: TRUST_RE's: a project may name its own (spec C 5).
       WORKER_SENTENCES = (
           "lean-herdr report start",
           "Never pass `--agent`.",
       )

       #: The sender a worker prompt trusts, read off its whitespace-joined text.
       TRUST_RE = re.compile(r"ORCHESTRATOR = (\S+)")

       #: The formatter's writing form. `.claude/settings.json` grants every claude worker the
       #: reading forms alone (spec C 2); a claude role that implements carries this one itself.
       FORMAT_GRANT = "Bash(uv run ruff format:*)"

3. Vor `def _role_warnings` einfügen:

       def _lint_command(root: Path) -> str:
           """The lint command `init` rendered into this project -- the default without a readable lock."""
           try:
               return resolve_values(read_lock(root)["values"])["lint"]
           except LockError:
               return resolve_values({})["lint"]


       def _gate_grant_warning(root: Path, role: str) -> str | None:
           """A line when a claude role behind `implement*` cannot run its own gate -- None otherwise.

           The writing forms of the lint command and the formatter stand in `claude/builder.json`
           alone (spec C 2). A role file copied from an older `builder.json` lacks them, and its gate
           runs into Claude Code's permission prompt with nobody at it (spec C 10). A missing or
           unreadable file is `role_problem`'s line, not this one.
           """
           grants = (f"Bash({_lint_command(root)}:*)", FORMAT_GRANT)
           try:
               data = json.loads(claude_settings_path(root, role).read_text(encoding="utf-8"))
           except (OSError, ValueError):
               return None
           permissions = data.get("permissions") if isinstance(data, dict) else None
           allowed = permissions.get("allow") if isinstance(permissions, dict) else None
           if isinstance(allowed, list) and all(grant in allowed for grant in grants):
               return None
           return (
               f"claude/{role}.json lacks {grants[0]} and {grants[1]} -- "
               "its gate stops at a permission prompt"
           )

4. In `_role_warnings` direkt nach dem Block `if not role_settings.model:` … `lines.append(…needs --model")`
   (vor `try:` / `text = " ".join(prompt.read_text(…`) einfügen:

               if kind == "claude" and work.startswith("implement"):
                   gate = _gate_grant_warning(root, role)
                   if gate:
                       lines.append(gate)

5. In `_role_warnings` nach dem Block `missing = [sentence for sentence in WORKER_SENTENCES …]` /
   `if missing:` / `lines.append(…)` (am Schleifenende) einfügen:

               trusted = TRUST_RE.search(text)
               if trusted is None:
                   lines.append(
                       f"{prompt} lacks ORCHESTRATOR = <name> -- a worker without it trusts no sender"
                   )
               elif trusted.group(1) != ORCHESTRATOR_AGENT:
                   name = trusted.group(1)
                   lines.append(
                       f"{role} trusts {name}, not {ORCHESTRATOR_AGENT}: every order to it needs --from {name}"
                   )

Run: `uv run pytest -q tests/test_checkcmd.py tests/test_initcmd.py tests/test_roles.py` — Expected: PASS
(auch `test_a_worker_prompt_without_its_mandatory_sentences_is_named`: seine Liste nennt weiter nur
`'Never pass `--agent`.'`).

### Schritt 3 — messen, prüfen, committen

@call loc("checkcmd")
@call verify(lean_herdr/checkcmd.py tests/test_checkcmd.py)
@call py_gate(lean_herdr/checkcmd.py tests/test_checkcmd.py)
@call commit("lean_herdr/checkcmd.py tests/test_checkcmd.py", "feat(check): read the trusted sender off the prompt, name claude roles that implement without their gate")
@phase-end

@phase "task-6"
## Task 6: C-7 — `--step implement|review` ohne `--plan`

**Files:** Modify `lean_herdr/ordercmd.py`, `lean_herdr/orders.py`, `lean_herdr/dispatch.py` (nur der Hilfetext von
`--step`), `lean_herdr/templates/roles/orchestrator.md`,
`tests/test_ordercmd.py`, `tests/test_plancmd.py`, `tests/test_dispatch_await.py`, `tests/test_roles.py`; Kopien
samt Lock (über `copies`).

**Consumes:** `ordercmd.plan_flag_problem` (`@symbol plan_flag_problem`, `:65-94`), `orders.PLAN_STEPS`,
`orders.Order` (Kommentar `:91-92`); aus `tests/test_plancmd.py` `append`, `WORKER`, `SLUG`, `ROOT`, `Repo`,
`plan_orders`, `next_result`; aus `tests/test_dispatch_await.py` `main_root`, `_one_json_line`, `fold`,
`read_events`, `state_dir`, `main`, `WORKER`. Spec §7 („`--step` ohne `--plan`“), L7.

Spec §7 verlangt den Test „ein planloser `step` stört die Plan-Rechnung nicht“ in `test_planrun.py`. `planrun`
bekommt aber nur Aufträge, die `plancmd.plan_orders` schon nach `plan` gefiltert hat (Architecture, „Geprüft beim
Planen“). Der Test steht deshalb in `tests/test_plancmd.py`, und zwar über `plan_orders` und `next_result`, den
Weg, den `lean-herdr plan next` nimmt.

**Interfaces — Produces:**
- `ordercmd.SOLO_STEPS = ("implement", "review")`
- `plan_flag_problem(None, "implement" | "review" | None, None, None)` → `None`; sonst ohne `plan`:
  `--plan-task needs --plan`, `--spec needs --plan`, `--step plan needs --plan`,
  `--step plan-review needs --plan`, `--step 'x' is none of plan, plan-review, implement, review`.
  Mit `plan` gilt alles wie bisher.

### Schritt 1 — Tests zuerst

1. `tests/test_ordercmd.py`, in der Parameterliste von `test_plan_flag_problem` die Zeile
   `((None, "implement", "3", None), "--plan and --step go together"),` ersetzen durch:

           ((None, "implement", "3", None), "--plan-task needs --plan"),
           ((None, "implement", None, None), None),
           ((None, "review", None, None), None),
           ((None, "plan", None, None), "--step plan needs --plan"),
           ((None, "plan-review", None, None), "--step plan-review needs --plan"),
           ((None, None, None, "s.md"), "--spec needs --plan"),
           ((None, "merge", None, None), "--step 'merge' is none of plan, plan-review, implement, review"),

   Ans Ende anhängen:

       def test_an_order_outside_a_plan_may_name_its_step(tmp_path):
           """The log says what the worker does, without a plan around it (spec C 7)."""
           result = create_order(
               OrderRequest(to_agent=WORKER, message="build foo", step="review"),
               root=ROOT,
               orders_dir=tmp_path,
           )
           order = fold(read_events(result["task_id"], orders=tmp_path))
           assert (order.plan, order.step, order.plan_task, order.spec) == (None, "review", None, None)

2. `tests/test_plancmd.py`, nach `test_plan_orders_are_this_plans_alone_oldest_first` einfügen:

       def test_a_planless_order_with_a_step_stays_out_of_every_plan(tmp_path):
           """`--step implement|review` goes without `--plan` (spec C 7); no plan counts such an order."""
           for task_id, step in (("o-1", "implement"), ("o-2", "review")):
               payload = {"to_agent": WORKER, "description": "by hand", "step": step}
               append(task_id, "created", "orch", payload, orders=tmp_path)
           assert plan_orders(SLUG, orders_dir=tmp_path) == []
           assert next_result(ROOT, SLUG, {}, orders_dir=tmp_path, runner=Repo()) == {
               "ok": True,
               "step": "plan",
               "work": "plan",
               "round": 1,
           }

3. `tests/test_dispatch_await.py`, nach `test_main_refuses_bad_plan_flags_before_the_log` einfügen:

       def test_main_writes_an_order_outside_a_plan_with_its_step(main_root, capsys):
           main(["order", "--to", WORKER, "--message", "x", "--step", "review"])
           answer = _one_json_line(capsys)
           assert answer["ok"] is True
           order = fold(read_events(answer["task_id"], orders=state_dir(main_root)))
           assert (order.plan, order.step, order.plan_task) == (None, "review", None)

4. `tests/test_roles.py`, ans Ende anhängen:

       def test_orchestrator_names_the_step_of_an_order_outside_a_plan():
           text = " ".join((ROLES / "orchestrator.md").read_text(encoding="utf-8").split())
           assert "`--step implement` or `--step review`" in text

Run: `uv run pytest -q tests/test_ordercmd.py tests/test_plancmd.py tests/test_dispatch_await.py tests/test_roles.py`
— Expected: FAIL (die neuen Zeilen und Tests; `test_a_planless_order_…` darf schon grün sein).

### Schritt 2 — Code und Rolle

1. `lean_herdr/ordercmd.py`: vor `def plan_flag_problem` einfügen:

       #: The steps an order outside a plan may name (spec C 7): the log then says what the worker does.
       SOLO_STEPS = ("implement", "review")

   In `plan_flag_problem` den Docstring und die ersten zwei `if`-Blöcke (von `"""Why these plan fields` bis
   `return "--plan and --step go together"`) ersetzen durch:

           """Why these plan fields cannot go on an order -- None when they can.

           Without `plan` an order may name `implement` or `review` as its step and nothing else of
           a plan (spec C 7). With it, `plan` and `step` come together, `plan_task` belongs to
           `implement` and `review` and only to them, and `spec` belongs to `plan` and only to it.
           One producer for `dispatch.missing_flags` and `create_order` (M3).
           """
           if plan is None:
               if plan_task is not None:
                   return "--plan-task needs --plan"
               if spec is not None:
                   return "--spec needs --plan"
               if step is None or step in SOLO_STEPS:
                   return None
               if step in PLAN_STEPS:
                   return f"--step {step} needs --plan"
               return f"--step {step!r} is none of {', '.join(PLAN_STEPS)}"
           if step is None:
               return "--plan and --step go together"

2. `lean_herdr/orders.py`, im `Order` die Kommentarzeile
   `#: The plan run this order belongs to; all four None for an order outside a plan.` ersetzen durch:

           #: The plan run this order belongs to. Outside a plan `plan`, `plan_task` and `spec` are
           #: None, and `step` is None or names `implement` or `review` (spec C 7).

3. `lean_herdr/templates/roles/orchestrator.md`, unter `### 2. Create the order`, nach dem Absatz, der mit
   `closing words, verbatim and at no extra cost.` endet, einfügen:

       An order outside a plan may name its step: `--step implement` or
       `--step review` says in the log what the worker does. `--plan-task` and
       `--spec` belong to an order of a plan alone.

4. `lean_herdr/dispatch.py`, `build_parser` (`:760-764`): den Hilfetext von `--step`
   `"only with `order --plan`: plan | plan-review | implement | review"` ersetzen durch
   `"only with `order`: plan | plan-review | implement | review; without --plan implement | review"`.

@call copies()

Run: `uv run pytest -q tests/test_ordercmd.py tests/test_plancmd.py tests/test_planrun.py tests/test_dispatch_await.py tests/test_roles.py tests/test_templates.py`
— Expected: PASS.

### Schritt 3 — prüfen, committen

@call verify(lean_herdr/ordercmd.py lean_herdr/orders.py lean_herdr/dispatch.py lean_herdr/templates/roles/orchestrator.md)
@call py_gate(lean_herdr/ordercmd.py lean_herdr/orders.py lean_herdr/dispatch.py tests/test_ordercmd.py tests/test_plancmd.py tests/test_dispatch_await.py tests/test_roles.py)
@call commit("lean_herdr/ordercmd.py lean_herdr/orders.py lean_herdr/dispatch.py lean_herdr/templates .lean-ctx/lean-herdr tests/test_ordercmd.py tests/test_plancmd.py tests/test_dispatch_await.py tests/test_roles.py", "feat(order): --step implement|review without --plan, so the log names what a worker does")
@phase-end

@phase "task-7"
## Task 7: C-7 — `hooks.bind` antwortet, `await_task` trägt `bound` an jedem Ausgang

**Files:** Modify `lean_herdr/providers/hooks.py`, `lean_herdr/dispatch.py`, `tests/providers/test_hooks.py`,
`tests/test_dispatch_await.py`, `tests/test_dispatch_prereview.py`.

**Consumes:** `hooks.bind` (`@symbol bind`, `lean_herdr/providers/hooks.py:270-301`), `dispatch.await_task`
(`@symbol await_task`, `lean_herdr/dispatch.py:510-654`, die `return`-Stellen `:556`, `:564`, `:570`, `:598`,
`:612`, `:619-621`, `:645`, `:646`, `finally` `:647-654`); aus `tests/providers/test_hooks.py` `AGENT`,
`a_store`, `session_file`, `bindings`, `data_dir`; aus `tests/test_dispatch_await.py` `wait`, `created`, `herdr`,
`WORKER`, `bound_to`. Spec §7 („`bound` im Ergebnis von `--await`“), L8.

**Interfaces — Produces:**
- `hooks.bind(agent: str) -> bool | None`: `True`, eine Session wurde gebunden; `False`, ein Bind wurde
  versucht und ist gescheitert (kein Store, andere Schema-Version, Store belegt, jeder Fehler); `None`, nichts
  zu binden (keine lesbare `<agent>.session`, oder eine leere).
- Jedes Ergebnis von `await_task` trägt `"bound"`: der Wert von `hooks.bind(name)` bei `kind == "opencode"`,
  sonst `None`.

### Schritt 1 — Tests zuerst

1. `tests/providers/test_hooks.py`:
   - In `test_bind_takes_the_session_out_of_the_agents_session_file` `hooks.bind(AGENT)` ersetzen durch
     `assert hooks.bind(AGENT) is True`.
   - In `test_without_a_session_nothing_is_bound_and_no_store_appears` `hooks.bind(AGENT)` ersetzen durch
     `assert hooks.bind(AGENT) is None`.
   - In `test_without_a_store_the_session_stays_unbound_and_no_store_appears` `hooks.bind(AGENT)` ersetzen durch
     `assert hooks.bind(AGENT) is False`.
   - In `test_a_newer_store_gets_no_binding_and_bind_raises_nothing` `hooks.bind(AGENT)` ersetzen durch
     `assert hooks.bind(AGENT) is False`.
   - In `test_bind_never_raises` `hooks.bind(AGENT)` ersetzen durch:

             expected = None if broken == "session_path" else False
             assert hooks.bind(AGENT) is expected

2. `tests/test_dispatch_await.py`, ans Ende anhängen:

       # -- `bound` on every answer (plan C) ------------------------------------------------


       @pytest.mark.parametrize("answer", [True, False, None])
       def test_the_wait_says_whether_the_opencode_session_was_bound(herdr, tmp_path, monkeypatch, answer):
           monkeypatch.setattr("lean_herdr.providers.hooks.bind", lambda _agent: answer)
           done = ("completed", WORKER, {"message": "done"})
           assert wait(herdr, tmp_path, created(), done, kind="opencode")["bound"] is answer


       @pytest.mark.parametrize(
           ("events", "error"),
           [
               ((), "task_not_found"),
               ((("completed", WORKER, {"message": "done"}),), None),
               ((("failed", WORKER, {"message": "x"}),), "agent_failed: x"),
               ((("canceled", WORKER, {}),), "task_canceled"),
               ((("input-required", WORKER, {"message": "which?"}),), "input_required"),
           ],
       )
       def test_every_answer_of_a_claude_wait_carries_bound_none(herdr, tmp_path, events, error):
           """Nothing is bound for claude -- and the key is there all the same (spec C 7)."""
           logged = (created(), *events) if events else ()
           result = wait(herdr, tmp_path, *logged)
           assert result.get("error") == error
           assert "bound" in result and result["bound"] is None

   In diesen bestehenden Tests je als letzte Zeile `assert result["bound"] is None` anfügen (einer pro
   `return`-Stelle; in allen heißt das Ergebnis `result`):
   - `test_await_surfaces_a_broken_state_dir_before_the_loop` (`:556`);
   - `test_a_broken_chain_is_never_success_by_silence` (`:564`);
   - `test_a_blocked_worker_is_named_at_once_and_never_rung` (`:619-621`);
   - `test_a_crashed_worker_becomes_agent_error` (`:645`);
   - `test_an_open_state_rings_once_and_runs_into_the_timeout` (`:646`).

3. `tests/test_dispatch_prereview.py`: in `test_a_skip_from_plancmd_is_the_answer_and_nothing_runs` (`:598`) und
   in `test_a_pass_changes_nothing_about_the_answer` (`:612`) je als letzte Zeile
   `assert result["bound"] is None` anfügen.

Run: `uv run pytest -q tests/providers/test_hooks.py tests/test_dispatch_await.py tests/test_dispatch_prereview.py`
— Expected: FAIL.

### Schritt 2 — Code

1. `lean_herdr/providers/hooks.py`, `bind` ganz ersetzen durch:

       def bind(agent: str) -> bool | None:
           """Bind the agent's order session to it -- the end of `await_task` (spec 7.2, D20).

           The session comes out of `<agent>.session` alone: the start wrote it from the API, or
           `capture_session` did in a round of the wait. Never `agent list`, never Herdr's
           `agent_session` (null for opencode 2.0), never `find_session`. It only reads a file, so a
           blocked agent is bound like any other (D27). The store opens as `llm.py` opens it --
           `mode=rw` WITHOUT `c`: no file, no store or another schema version, and nothing is bound.
           A binding never creates the store. It waits `WRITER_BUSY_MS`, not the llm wait (spec
           v1.7): `collect` holds the write lock while it reads opencode.db, and a binding that gave
           up after 200 ms would be lost without a word -- `await_task` is not on the commit path.

           The answer rides on `await_task`'s result as `bound` (spec C 7): True, a session was
           bound; False, a binding was tried and failed -- no store, another schema version, a busy
           store, any error; None, there was nothing to bind -- no readable `<agent>.session`, or an
           empty one.
           """
           try:
               session = opencode.session_path(agent).read_text(encoding="utf-8").strip()
           except Exception:  # noqa: BLE001 -- D16: no readable session file, nothing to bind
               return None
           if not session:
               return None
           try:
               con = sqlite3.connect(
                   f"{store.path().absolute().as_uri()}?mode=rw",
                   uri=True,
                   timeout=store.WRITER_BUSY_MS / 1000,
               )
           except Exception:  # noqa: BLE001 -- D16: a missed binding costs a measure, never an answer
               return False
           try:
               con.execute(f"PRAGMA busy_timeout = {store.WRITER_BUSY_MS}")
               if con.execute("PRAGMA user_version").fetchone()[0] != store.SCHEMA_VERSION:
                   return False
               store.bind_session(con, session, agent, at=time.time())
               con.commit()
               return True
           except Exception:  # noqa: BLE001 -- D16
               return False
           finally:
               con.close()

2. `lean_herdr/dispatch.py`, `await_task`:
   - Direkt vor dem äußeren `try:` (nach `name = derived`) einfügen:

             #: Every exit assigns it, so `finally` can add `bound` to whatever leaves (spec C 7).
             result: dict[str, Any] = {}

   - Jede der acht `return`-Anweisungen im äußeren `try` weist dem Ergebnis den Namen `result` zu, im
     Ausdruck selbst: `return X` wird `return (result := X)`. Das gilt für `:556`, `:564`, `:570` (je
     `order_result(…)`), `:598` und `:612` (je `outcome`), `:619-621`, `:645`, `:646` (je `order_result(…)`).
     Die Argumente bleiben unverändert.
   - Den `finally`-Block (`:647-654`) ersetzen durch:

             finally:
                 # Every exit, opencode's only: the order's session -- from the start, or captured in a
                 # round above -- is bound to its agent, so part D can read its requests (spec 7.2). The
                 # hook reads `<name>.session` alone: a blocked agent is bound like any other (D27).
                 # Its answer rides on the result as `bound`; None for claude (spec C 7).
                 bound = None
                 if req.kind == "opencode":
                     from lean_herdr.providers import hooks

                     bound = hooks.bind(name)
                 result["bound"] = bound

Run: `uv run pytest -q tests/providers/test_hooks.py tests/test_dispatch_await.py tests/test_dispatch_prereview.py tests/test_dispatch.py`
— Expected: PASS. Scheitert ein Test, der ein Ergebnis von `await_task` mit `==` gegen ein ganzes dict
vergleicht: dort `"bound": None` ergänzen und die Stelle im Bericht nennen. Beim Planen fand sich keiner.

### Schritt 3 — messen, prüfen, committen

@call loc("dispatch providers/hooks")

Expected zusätzlich: `dispatch` höchstens 705 (693 + 3 Code-Zeilen, dazu was `ruff format` an den
`return (result := …)`-Zeilen umbricht: `:619-621` und `:645` wachsen auf je fünf Zeilen).

@call verify(lean_herdr/providers/hooks.py lean_herdr/dispatch.py)
@call py_gate(lean_herdr/providers/hooks.py lean_herdr/dispatch.py tests/providers/test_hooks.py tests/test_dispatch_await.py tests/test_dispatch_prereview.py)
@call commit("lean_herdr/providers/hooks.py lean_herdr/dispatch.py tests/providers/test_hooks.py tests/test_dispatch_await.py tests/test_dispatch_prereview.py", "feat(await): every wait answer says in bound whether the worker's session was bound")
@phase-end

@phase "task-8"
## Task 8: T-5 — ein Folge-Warten klingelt einen arbeitenden Worker nicht an

**Files:** Modify `lean_herdr/dispatch.py`, `lean_herdr/templates/roles/orchestrator.md`,
`tests/test_dispatch_await.py`, `tests/test_roles.py`, `docs/specs/2026-09-24-lean-herdr-lauf-befunde-c-design.md`;
Kopien samt Lock (über `copies`).

**Consumes:** Task 7. `dispatch.await_task`, der Block `if not has_rung:` (`@read lean_herdr/dispatch.py
mode=anchored`, um `has_rung, rang_at = True, time.time()`); `orderlog.Event.kind`; aus
`tests/test_dispatch_await.py` `wait`, `created`, `herdr`, `WORKER`, `open_order`. Spec §4 (Punkt „Ein
wiederholtes Warten …“), Architecture „Geprüft beim Planen (Spec §4)“.

**Regel:** Ein Warten klingelt nicht, wenn das letzte Ereignis des Auftrags das `working` des Workers ist. Der
Worker hat den Auftrag dann schon angenommen. Nach `created` und nach `answered` klingelt es wie bisher. Die
Aufnahme der Session (`capture_session`) beginnt in beiden Fällen ab der zweiten Runde.

### Schritt 1 — Tests zuerst

1. `tests/test_dispatch_await.py`, ans Ende anhängen:

       # -- a follow-up wait (plan C) ---------------------------------------------------------


       def test_a_follow_up_wait_on_a_started_order_rings_nobody(herdr, tmp_path):
           """The worker runs the order already: a typed bell would queue a second turn (spec C 4)."""
           _, proc = herdr
           clock = iter([0.0, 0.0, 99.0])
           result = wait(
               herdr,
               tmp_path,
               created(),
               ("working", WORKER, {}),
               timeout_ms=1_000,
               now=lambda: next(clock),
           )
           assert result["error"] == "no_reply"
           assert not proc.called_with("agent", "prompt"), proc.flat()


       def test_a_wait_after_an_answer_rings_the_worker(herdr, tmp_path):
           """After `answered` the worker sits idle until the bell -- that wait rings as before."""
           _, proc = herdr
           clock = iter([0.0, 0.0, 99.0])
           wait(
               herdr,
               tmp_path,
               created(),
               ("working", WORKER, {}),
               ("input-required", WORKER, {"message": "which?"}),
               ("answered", "orchestrator", {"message": "this one"}),
               timeout_ms=1_000,
               now=lambda: next(clock),
           )
           assert len([c for c in proc.calls if c[1:3] == ["agent", "prompt"]]) == 1

2. In `tests/test_dispatch_await.py` erwarten drei bestehende Tests und der Helfer `open_order` (und mit ihm die
   Tests, die ihn rufen) einen Klingelton, loggen aber ein `("working", WORKER, {})` hinter `created()`. Ein erstes Warten klingelt einen Worker, der noch nicht
   angefangen hat. Deshalb in jedem die Zeile `("working", WORKER, {}),` hinter `created(),` streichen:
   - `test_an_open_state_rings_once_and_runs_into_the_timeout`; dort zusätzlich
     `assert result["state"] == "working"` durch `assert result["state"] == "created"` ersetzen;
   - `test_the_ring_goes_to_the_agent_the_order_is_addressed_to`;
   - `test_a_dialog_that_appears_while_working_ends_the_wait_in_that_round`;
   - `open_order` (der Helfer), dazu seinen Docstring ersetzen durch
     `"""The order stays `created` -- its worker never started it -- for `rounds` rounds; then the deadline passes."""`.

   `test_the_capture_stops_asking_once_it_has_the_session` behält sein `working`-Ereignis und bleibt ohne
   Klingel grün: Die Aufnahme beginnt weiter in Runde 2. In seiner Meldung `"round 1 only rings, …"` das Wort
   `rings` durch `waits` ersetzen.

3. `tests/test_roles.py`, in `test_orchestrator_gives_every_wait_a_shell_timeout` die Tupel-Liste um diesen
   Eintrag ergänzen:

               "only a `no_reply` after the whole time you meant to wait counts for the escalation below.",

Run: `uv run pytest -q tests/test_dispatch_await.py tests/test_roles.py` — Expected: FAIL
(`test_a_follow_up_wait_on_a_started_order_rings_nobody` und die Rolle; die angepassten Tests bleiben grün).

### Schritt 2 — Code, Rolle, Spec

1. `lean_herdr/dispatch.py`, in `await_task` den Block

                   if not has_rung:
                       # Exactly once, and without --wait: whoever sleeps through the
                       # first ring will not wake for the second. That is what the
                       # timeout is for.
                       # Wall-clock seconds, taken BEFORE the bell: the session the typed prompt
                       # creates must not predate them (`last_error` compares with opencode.db).
                       has_rung, rang_at = True, time.time()
                       herdr.agent_prompt(name, WAKE_PROMPT.format(task_id=req.task_id), wait=False)

   ersetzen durch:

                   if not has_rung:
                       # Exactly once, and without --wait: whoever sleeps through the
                       # first ring will not wake for the second. That is what the
                       # timeout is for. A follow-up wait on an order its worker already
                       # took up -- the newest event is the worker's own `working` -- rings
                       # nothing: the typed prompt would queue a second turn behind the
                       # running one (spec C 4). After `answered` the worker waits for it.
                       has_rung = True
                       if events[-1].kind != "working":
                           # Wall-clock seconds, taken BEFORE the bell: the session the typed
                           # prompt creates must not predate them (`last_error` compares).
                           rang_at = time.time()
                           herdr.agent_prompt(name, WAKE_PROMPT.format(task_id=req.task_id), wait=False)

   Den Kommentar über `WAKE_PROMPT` (`#: Exactly one ring per wait call.`) ersetzen durch
   `#: At most one ring per wait call, none for an order its worker already took up.`

2. `lean_herdr/templates/roles/orchestrator.md`, unter `### 3. Let it wait`, direkt nach dem Absatz aus Task 4
   (endet mit `repeat the wait with the same task id until it ends.`) einfügen:

       A repeated wait rings nobody once the worker has started the order, and
       each piece that runs out answers `no_reply`: only a `no_reply` after the
       whole time you meant to wait counts for the escalation below.

3. `docs/specs/2026-09-24-lean-herdr-lauf-befunde-c-design.md`, §4, den Punkt, der mit `- Ein wiederholtes Warten
   mit derselben Task-ID liest das Protokoll neu.` beginnt (drei Zeilen, bis `eine Regel.`), ersetzen durch:

       - Ein wiederholtes Warten mit derselben Task-ID liest das Protokoll neu. **Geprüft (Plan C):**
         `await_task` klingelte bei jedem Aufruf einmal, denn `has_rung` beginnt je Aufruf bei `False`. Das
         galt auch dann, wenn der Worker den Auftrag schon mit `report start` angenommen hatte. Der getippte
         Weckruf reihte sich hinter die laufende Arbeit und kostete einen weiteren Modellschritt. **Regel:** Ein
         Warten klingelt nicht, wenn das letzte Ereignis des Auftrags das `working` des Workers ist. Nach
         `answered` klingelt es wie bisher. `orch` zählt ein `no_reply` am Ende eines Teilstücks nicht als
         zweites `no_reply`.

@call copies()

Run: `uv run pytest -q tests/test_dispatch_await.py tests/test_dispatch_prereview.py tests/test_dispatch.py tests/test_roles.py tests/test_templates.py`
— Expected: PASS.

### Schritt 3 — messen, prüfen, committen

@call loc("dispatch")

Expected zusätzlich: `dispatch` ≤ 708 (Global Constraints).

@call verify(lean_herdr/dispatch.py lean_herdr/templates/roles/orchestrator.md tests/test_dispatch_await.py)
@call py_gate(lean_herdr/dispatch.py tests/test_dispatch_await.py tests/test_roles.py)
@call commit("lean_herdr/dispatch.py lean_herdr/templates .lean-ctx/lean-herdr tests/test_dispatch_await.py tests/test_roles.py docs/specs/2026-09-24-lean-herdr-lauf-befunde-c-design.md", "fix(await): a follow-up wait does not ring a worker that already runs the order")
@phase-end

@phase "task-9"
## Task 9: T-6 — `llm.take_hint`, `generate(hint=…)`, `main`

**Files:** Modify `lean_herdr/llm.py`, `tests/test_llm.py`.

**Consumes:** `llm.GENERATE_SYSTEM` (`:107-111`), `llm.fallback_message` (`:384-398`), `llm.generate`
(`@symbol generate`, `:459-495`), `llm.main` (`@symbol main`, der Zweig `if args.mode == "generate":`
`:772-796`); `bus.GIT_TIMEOUT_S` (5.0); aus `tests/test_llm.py` `SpyRequest`, `answer`, `no_store`, `NO_FILE`,
`DIFFSTAT_PROMPT`, `_Stdin`. Spec §6 („Neu, Generator“, „Liegengebliebene und verlorene Hinweise“), L6.

**Interfaces — Produces:**
- `llm.HINT_PATH = Path(".lean-ctx") / "lean-herdr" / ".tmp-commit-hint"`
- `llm.HINT_MAX_AGE_S = 600`
- `llm.HINT_SYSTEM`: Text mit dem Platzhalter `{hint}`, eingesetzt mit `str.replace`, nicht mit `format`,
  denn eine Betreffzeile darf `{` tragen.
- `llm.take_hint(cwd: Any = None, *, runner: Any = subprocess.run, now: Any = time.time) -> str | None`
- `llm.generate(…, hint: str | None = None) -> str`
- `main` im Modus `generate`: `take_hint()` vor `generate(…, hint=hint)`; im `except`-Zweig
  `hint or fallback_message(prompt)`.

### Schritt 1 — Tests zuerst

`tests/test_llm.py`:

1. Die Importe um `import os` und `import time` ergänzen (alphabetisch zu `json`, `subprocess`, `sys`).
2. In jedem dieser fünf Tests als erste Zeile des Rumpfs (nach dem Docstring, wo einer steht)
   `monkeypatch.setattr(llm, "take_hint", lambda *a, **kw: None)` einfügen. `main` liest sonst den Hinweis aus
   dem Worktree, in dem pytest läuft: `test_generate_writes_the_message_and_exits_zero`,
   `test_the_flags_reach_generate`, `test_the_absent_flags_stay_none_so_generate_owns_the_precedence`,
   `test_generate_exits_zero_even_when_everything_breaks`, `test_a_missing_key_says_so_on_stderr`.
3. In `test_the_flags_reach_generate` das erwartete dict um `"hint": None,` ergänzen (nach
   `"timeout_s": 5.0,`).
4. Ans Ende anhängen:

       # -- the plan's commit message as a hint (spec C 6) ------------------------------------

       SUBJECT = "feat(shop): add the cart model"


       def git(cwd: Path, *args: str) -> None:
           subprocess.run(
               ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
               cwd=cwd,
               check=True,
               capture_output=True,
               timeout=30,
           )


       def hint_file(top: Path, text: str, *, age_s: float = 0.0) -> Path:
           """The hint as a builder leaves it -- `age_s` seconds old."""
           path = top / llm.HINT_PATH
           path.parent.mkdir(parents=True, exist_ok=True)
           path.write_text(text, encoding="utf-8")
           if age_s:
               stamp = time.time() - age_s
               os.utime(path, (stamp, stamp))
           return path


       def hinted(no_store, reply=None, raises=None) -> tuple[str, SpyRequest]:
           spy = SpyRequest(reply, raises=raises)
           message = llm.generate(
               DIFFSTAT_PROMPT,
               request=spy,
               env={openrouter.KEY_ENV: "k"},
               auth_path=no_store,
               settings=NO_FILE,
               hint=SUBJECT,
           )
           return message, spy


       def test_a_hint_is_the_subject_and_the_model_writes_the_body(no_store):
           message, spy = hinted(no_store, answer("Adds Cart with its tests."))
           assert message == f"{SUBJECT}\n\nAdds Cart with its tests."
           system = spy.json_body()["messages"][0]["content"]
           assert system == f"{llm.GENERATE_SYSTEM} {llm.HINT_SYSTEM.replace('{hint}', SUBJECT)}"


       def test_a_hint_with_an_empty_answer_is_the_whole_message(no_store):
           message, _spy = hinted(no_store, answer(""))
           assert message == SUBJECT


       def test_a_hint_survives_a_model_that_fails(no_store):
           message, _spy = hinted(no_store, raises=OSError("down"))
           assert message == SUBJECT


       def test_a_subject_the_model_repeats_is_dropped_from_the_body(no_store):
           message, _spy = hinted(no_store, answer(f"{SUBJECT}\n\nAdds Cart with its tests."))
           assert message == f"{SUBJECT}\n\nAdds Cart with its tests."


       def test_a_hint_with_braces_goes_into_the_system_message_as_it_stands(no_store):
           spy = SpyRequest(answer(""))
           llm.generate(
               DIFFSTAT_PROMPT,
               request=spy,
               env={openrouter.KEY_ENV: "k"},
               auth_path=no_store,
               settings=NO_FILE,
               hint="fix: keep {x} literal",
           )
           assert "`fix: keep {x} literal`" in spy.json_body()["messages"][0]["content"]


       def test_without_a_hint_the_system_message_is_unchanged(no_store):
           spy = SpyRequest(answer("feat(x): y"))
           llm.generate(
               DIFFSTAT_PROMPT,
               request=spy,
               env={openrouter.KEY_ENV: "k"},
               auth_path=no_store,
               settings=NO_FILE,
           )
           assert spy.json_body()["messages"][0]["content"] == llm.GENERATE_SYSTEM


       def test_take_hint_returns_the_first_line_and_deletes_the_file(tmp_path, capsys):
           git(tmp_path, "init", "-q")
           path = hint_file(tmp_path, f"\n  {SUBJECT}  \nsecond line\n")
           assert llm.take_hint(tmp_path) == SUBJECT
           assert not path.exists()
           assert capsys.readouterr().err == ""


       def test_without_a_hint_file_take_hint_is_none_and_silent(tmp_path, capsys):
           git(tmp_path, "init", "-q")
           assert llm.take_hint(tmp_path) is None
           assert capsys.readouterr().err == ""


       def test_each_worktree_reads_its_own_hint(tmp_path):
           """The worktree's own top, never the main checkout: parallel builders keep one file each."""
           main = tmp_path / "main"
           main.mkdir()
           git(main, "init", "-q")
           git(main, "commit", "-q", "--allow-empty", "-m", "init")
           git(main, "worktree", "add", "-q", "-b", "feat-a", str(tmp_path / "a"))
           hint_file(main, "feat: the main checkout's")
           hint_file(tmp_path / "a", "feat: worktree a's")
           assert llm.take_hint(tmp_path / "a") == "feat: worktree a's"
           assert llm.take_hint(main) == "feat: the main checkout's"


       def test_a_stale_hint_is_deleted_and_not_used(tmp_path, capsys):
           git(tmp_path, "init", "-q")
           path = hint_file(tmp_path, SUBJECT, age_s=llm.HINT_MAX_AGE_S + 60)
           assert llm.take_hint(tmp_path) is None
           assert not path.exists()
           assert "commit hint" in capsys.readouterr().err


       def test_take_hint_outside_a_repository_is_none_and_says_why(tmp_path, capsys):
           assert llm.take_hint(tmp_path) is None
           assert "commit hint" in capsys.readouterr().err


       def test_take_hint_without_git_is_none_and_says_why(tmp_path, capsys):
           def no_git(*_a, **_kw):
               raise FileNotFoundError("git")

           assert llm.take_hint(tmp_path, runner=no_git) is None
           assert "commit hint" in capsys.readouterr().err


       def test_main_hands_the_hint_to_generate(monkeypatch, tmp_path):
           monkeypatch.setattr(openrouter, "AUTH_PATH", tmp_path / "absent.json")
           monkeypatch.setattr(llm.os, "environ", {openrouter.KEY_ENV: "k"})
           monkeypatch.setattr(llm.sys, "stdin", _Stdin(DIFFSTAT_PROMPT))
           monkeypatch.setattr(llm, "take_hint", lambda *a, **kw: SUBJECT)
           seen: dict[str, object] = {}
           monkeypatch.setattr(llm, "generate", lambda prompt, **kw: (seen.update(kw), "x")[1])
           assert llm.main(["generate"]) == 0
           assert seen["hint"] == SUBJECT


       def test_a_breaking_generator_leaves_the_hint_as_the_message(monkeypatch, capsys, tmp_path):
           monkeypatch.setattr(openrouter, "AUTH_PATH", tmp_path / "absent.json")
           monkeypatch.setattr(llm.sys, "stdin", _Stdin(DIFFSTAT_PROMPT))
           monkeypatch.setattr(llm, "take_hint", lambda *a, **kw: SUBJECT)

           def boom(*_a, **_kw):
               raise RuntimeError("the network is on fire")

           monkeypatch.setattr(llm, "generate", boom)
           assert llm.main(["generate"]) == 0
           assert capsys.readouterr().out == f"{SUBJECT}\n"

Run: `uv run pytest -q tests/test_llm.py` — Expected: FAIL (`AttributeError` für `HINT_PATH`/`take_hint`,
`TypeError` für `hint=`).

### Schritt 2 — Code

In `lean_herdr/llm.py`:

1. `import time` zu den stdlib-Importen; `GIT_TIMEOUT_S` in den Import aus `lean_herdr.bus` aufnehmen
   (`from lean_herdr.bus import GIT_TIMEOUT_S, BusError, canonical_root`).
2. Direkt nach `GENERATE_SYSTEM = (…)` einfügen:

       #: Where a builder leaves the plan's commit message for the generator (spec C 6), under the
       #: top of its own worktree -- parallel builders keep one file each. `.tmp-*` is the ignore rule
       #: every lean-herdr project carries already, so `git add` never takes the file along.
       HINT_PATH = Path(".lean-ctx") / "lean-herdr" / ".tmp-commit-hint"

       #: A hint older than this belongs to a commit that never reached the generator -- nothing was
       #: staged, say -- and would become the subject of the next message, a squash's included.
       HINT_MAX_AGE_S = 600

       #: The generator's second order when a hint fixes the subject. `{hint}` is set with
       #: `str.replace`, never `format`: a subject line may carry braces.
       HINT_SYSTEM = (
           "The subject line is fixed: `{hint}`. Write only the body, from the diff. Answer with "
           "the body alone, or with nothing when the subject says it all."
       )

3. Direkt nach `def fallback_message` einfügen:

       def take_hint(cwd: Any = None, *, runner: Any = subprocess.run, now: Any = time.time) -> str | None:
           """The plan's subject line out of the worktree's hint file, or None. Never raises.

           The file is HINT_PATH under the top of the worktree `cwd` lies in -- `git rev-parse
           --show-toplevel`, never `canonical_root()`: that is the main checkout, and parallel
           builders each write their own. Read once and deleted, whatever it held; one older than
           HINT_MAX_AGE_S is deleted unread. No file is the normal case and says nothing, as a
           missing settings file does; every other failure costs the hint, never the commit, and
           says why on stderr (spec C 6).
           """
           try:
               done = runner(
                   ["git", "rev-parse", "--show-toplevel"],
                   cwd=cwd,
                   capture_output=True,
                   text=True,
                   errors="replace",
                   timeout=GIT_TIMEOUT_S,
                   check=False,
               )
           except (OSError, subprocess.SubprocessError, ValueError) as exc:
               # A missing `git` raises FileNotFoundError HERE -- a failure, not the normal case.
               print(f"lean-herdr llm: ignoring the commit hint: {exc}", file=sys.stderr)
               return None
           top = done.stdout.strip()
           if done.returncode != 0 or not top:
               print("lean-herdr llm: no commit hint outside a git worktree", file=sys.stderr)
               return None
           path = Path(top) / HINT_PATH
           try:
               age = now() - path.stat().st_mtime
               text = path.read_text(encoding="utf-8")
               path.unlink()
           except FileNotFoundError:
               return None
           except (OSError, ValueError) as exc:
               print(f"lean-herdr llm: ignoring the commit hint: {exc}", file=sys.stderr)
               return None
           if age > HINT_MAX_AGE_S:
               print(f"lean-herdr llm: dropped a commit hint {age:.0f} s old", file=sys.stderr)
               return None
           return next((line.strip() for line in text.splitlines() if line.strip()), None)

4. `generate`: den Parameter `hint: str | None = None,` nach `settings: LlmSettings | None = None,` anfügen.
   Den Docstring um diesen Absatz ergänzen (vor dem schließenden `"""`):

           With a `hint` the subject line is fixed: the model writes the body alone, a subject it
           repeats anyway is dropped, and without an answer the hint is the whole message (spec C 6).

   Den Rumpf ab `answer = complete(` bis zum Ende ersetzen durch:

           system = GENERATE_SYSTEM
           if hint is not None:
               system = f"{GENERATE_SYSTEM} {HINT_SYSTEM.replace('{hint}', hint)}"
           answer = complete(
               prompt,
               effort=_first(effort, cfg.effort, fallback=GENERATE_EFFORT),
               model=_first(model, environ.get(MODEL_ENV), cfg.model, fallback=DEFAULT_MODEL),
               timeout_s=timeout_s,
               request=request,
               env=env,
               auth_path=auth_path,
               system=system,
           )
           if hint is None:
               return answer or fallback_message(prompt)
           lines = (answer or "").strip().splitlines()
           if lines and lines[0].strip() == hint:
               lines = lines[1:]
           body = "\n".join(lines).strip()
           return f"{hint}\n\n{body}" if body else hint

5. `main`, Zweig `generate`: `prompt = ""` ersetzen durch die zwei Zeilen

               prompt = ""
               hint: str | None = None

   Als erste Zeile im `try:` einfügen: `hint = take_hint()`. Im Aufruf `generate(` nach
   `timeout_s=args.timeout or GENERATE_TIMEOUT_S,  # 0 is refused` die Zeile `hint=hint,` anfügen. Im
   `except`-Zweig `message = fallback_message(prompt)` ersetzen durch `message = hint or fallback_message(prompt)`.
   Den Docstring von `main` um diesen Satz ergänzen:
   `A plan's hint (take_hint) is read before the prompt and outlives every failure after it.`

Run: `uv run pytest -q tests/test_llm.py tests/providers/test_imports.py` — Expected: PASS (auch: nach
`import lean_herdr.llm` weder `sqlite3` noch `lean_herdr.providers`).

### Schritt 3 — messen, prüfen, committen

@call loc("llm")
@call verify(lean_herdr/llm.py tests/test_llm.py)
@call py_gate(lean_herdr/llm.py tests/test_llm.py)
@call commit("lean_herdr/llm.py tests/test_llm.py", "feat(llm): the plan's commit message reaches the commit as its subject line")
@phase-end

@phase "task-10"
## Task 10: T-6 — Rezept `commit`, `builder.md` und Brief `implement` schreiben die Hinweisdatei

**Files:** Modify `lean_herdr/templates/lean-md/herdr-recipes.lmd.md`, `lean_herdr/templates/roles/builder.md`,
`lean_herdr/templates/briefs/implement.lmd.md`, `tests/test_plan_templates.py`, `tests/test_roles.py`; Kopien
samt Lock (über `copies`).

**Consumes:** Task 1 (M4 = ja), Task 9 (`llm.HINT_PATH`). Spec §6 („Neu, Rezept“), L6.

@call recall_context("lean-herdr plan C, task 1: M4")

### Schritt 1 — Tests zuerst

1. `tests/test_plan_templates.py`, ans Ende anhängen:

       def test_the_commit_recipe_hands_the_plans_message_over_as_the_hint():
           """The plan's message reaches the commit as its subject (spec C 6) -- never through `-m`."""
           text = " ".join(rendered("lean-md/herdr-recipes.lmd.md").split())
           for part in (
               "Write exactly this one line to `.lean-ctx/lean-herdr/.tmp-commit-hint` in your worktree",
               "wt step commit --stage none --yes",
               "If the commit fails, write the hint again before you retry.",
           ):
               assert part in text, part
           assert "The commit is about:" not in text

   In der Parameterliste von `test_each_brief_carries_its_rules` nach
   `("implement", "status: DONE | DONE_WITH_CONCERNS"),` einfügen:

           ("implement", "`.lean-ctx/lean-herdr/.tmp-commit-hint`"),
           ("implement", "After a failed commit, write the hint again before you retry."),

2. `tests/test_roles.py`, ans Ende anhängen:

       def test_the_builder_hands_the_orders_commit_message_over_as_a_hint():
           text = " ".join((ROLES / "builder.md").read_text(encoding="utf-8").split())
           assert "`.lean-ctx/lean-herdr/.tmp-commit-hint`" in text
           assert "After a failed commit, write the hint again before you retry." in text
           assert "You do not pass `-m`" in text

Run: `uv run pytest -q tests/test_plan_templates.py tests/test_roles.py` — Expected: FAIL.

### Schritt 2 — Vorlagen

1. `lean_herdr/templates/lean-md/herdr-recipes.lmd.md`, im Block des Makros `commit` (Kopfzeile
   `commit(paths, msg)`): die Kopfzeile und das schließende Blockende bleiben, alles dazwischen wird ersetzt.
   Neuer Rumpf, hier um vier Leerzeichen eingerückt, in der Datei ohne Einrückung:

        <!-- Stage exactly these paths and commit through worktrunk; the plan's message is the subject -->
        Run:
            git add {{ paths }}
        Write exactly this one line to `.lean-ctx/lean-herdr/.tmp-commit-hint` in your worktree
        (overwrite it if it exists) -- with your file-writing tool, or with `ctx_patch` and
        `op=create` where the policy refuses it:
            {{ msg }}
        Run:
            wt step commit --stage none --yes
        If the commit fails, write the hint again before you retry.

   Im Kopfkommentar der Datei die Zeilen 4–5

       # It imports plan-recipes and overrides `commit` and `gate`: a worker commits through
       # worktrunk with the generator's message, and its gate runs this project's own commands.

   ersetzen durch:

       # It imports plan-recipes and overrides `commit` and `gate`: a worker commits through
       # worktrunk, the plan's message as the subject, and its gate runs this project's own commands.

2. `lean_herdr/templates/roles/builder.md`, Schritt 4 der `## Sequence`: nach dem Absatz, der mit
   `The commit message is written for you by the operator's configured` beginnt und mit
   `you do not second-guess it.` endet, einfügen, eingerückt wie er:

          When the order names a commit message, it reaches the commit as a hint:
          right before `wt step commit`, write it as the only line of
          `.lean-ctx/lean-herdr/.tmp-commit-hint` in your worktree -- with your
          file-writing tool, or with `ctx_patch` and `op=create` where the policy
          refuses it. The generator takes it as the subject line and writes only
          the body. After a failed commit, write the hint again before you retry.

3. `lean_herdr/templates/briefs/implement.lmd.md`, unter `## How you work`, nach dem Punkt, der mit
   `- Stay in this worktree.` beginnt (endet mit `never push, never merge.`), einfügen:

       - A task with a commit message hands it over as a hint, never through `-m`: right before
         `wt step commit`, write it as the only line of `.lean-ctx/lean-herdr/.tmp-commit-hint` in this
         worktree -- with your file-writing tool, or with `ctx_patch` and `op=create` where the policy
         refuses it. After a failed commit, write the hint again before you retry.

@call copies()

Run: `uv run pytest -q tests/test_plan_templates.py tests/test_roles.py tests/test_role_prohibitions.py tests/test_language.py tests/test_templates.py`
— Expected: PASS.

Run: `lean-md render .lean-ctx/lean-md/herdr-recipes.lmd.md --signatures` — Expected: die Zeile `commit(paths,
msg) — Stage exactly these paths and commit through worktrunk; the plan's message is the subject`.

### Schritt 3 — prüfen, committen

@call verify(lean_herdr/templates tests/test_plan_templates.py tests/test_roles.py)
@call py_gate(tests/test_plan_templates.py tests/test_roles.py)
@call commit("lean_herdr/templates .lean-ctx/lean-herdr .lean-ctx/lean-md tests/test_plan_templates.py tests/test_roles.py", "feat(recipes): a task's commit message goes into the hint file right before the commit")
@phase-end

@phase "task-11"
## Task 11: P-4 und Auslieferung — README, INSTALL, Config-Template

**Files:** Modify `README.md`, `INSTALL.md`, `lean_herdr/templates/config.toml`; Kopie
`.lean-ctx/lean-herdr/config.toml` samt Lock (über `copies`).

**Consumes:** Tasks 2–10; Task 1 (Regel M2). In `README.md`: `## The work-order path` (die Zeile
`lean-herdr dispatch order    --to <agent> [--after o-…] --message "…"`, der Absatz `Nothing removes an order.`),
`## Setting up a project` (die Absätze `Five of them carry this project's own commands:` und `A claude worker also
gets `--settings …``, der Absatz über `--update` und `.lean-ctx/lean-herdr/.tmp-*`), `## Bootstrap` (der Absatz,
der mit `The four must agree, or every order is refused.` endet), `## Configuration` (der Absatz, der mit
`its file or a sentence the worker cannot run without.` endet). In `INSTALL.md`: `## Updating`. Spec §8, §10,
L9.

@call recall_context("lean-herdr plan C, task 1: M2")

INSTALL.md hat keinen eigenen Abschnitt zur Rollen-Config. Der Verweis aus Spec §8 steht deshalb unter
`## Updating`, neben dem Upgrade-Hinweis.

### Schritt 1 — README

1. In `## The work-order path` die Zeile

       lean-herdr dispatch order    --to <agent> [--after o-…] --message "…"

   ersetzen durch:

       lean-herdr dispatch order    --to <agent> [--step implement|review] [--after o-…] --message "…"

2. Nach dem Absatz `Nothing removes an order. A non-terminal one left lying is the evidence that a run broke
   off; `cancel` closes it.` einfügen:

       An order outside a plan may carry `--step implement` or `--step review`: the log then names what
       the worker does, and no plan counts it. `--plan-task` and `--spec` need `--plan`.

       Every answer of a wait call carries `bound`: `true` when the opencode worker's session was bound
       to its agent for the provider choice, `false` when that was tried and failed, `null` when there
       was nothing to bind -- a claude worker, or no session file. A second wait on an order its worker
       already started rings nobody: the bell would queue a second turn behind the running one. Split a
       long wait into pieces this way when the shell tool caps its timeout.

       A task's commit message reaches the commit through `.lean-ctx/lean-herdr/.tmp-commit-hint`: the
       builder writes it right before `wt step commit`, and `lean-herdr llm generate` takes it as the
       subject line, writes only the body and deletes the file. Without an answer from the model the
       hint alone is the message. A hint older than ten minutes is deleted unread -- it belongs to a
       commit that never reached the generator.

3. In `## Setting up a project` den Absatz, der mit `Five of them carry this project's own commands:` beginnt und
   mit `bake them into every task's gate. Name them on the first run:` endet, ersetzen durch:

       Several of them carry this project's own commands: `.config/wt.toml` runs them as the pre-merge
       gate, `opencode.jsonc`, `.claude/settings.json` and `.lean-ctx/lean-herdr/claude/builder.json`
       let the builder run the same two first and the task reviewer run them without writing, and the
       plan template and the recipes bake them into every task's gate. Name them on the first run:

4. Den Absatz, der mit `A claude worker also gets `--settings .lean-ctx/lean-herdr/claude/<role>.json`` beginnt
   und mit ``lean-herdr plan`, the rest of `herdr` and `wt`.` endet, ersetzen durch:

       A claude worker also gets `--settings .lean-ctx/lean-herdr/claude/<role>.json`
       beside `.claude/settings.json`. Claude Code merges the permission lists of
       every source and a `deny` beats every `allow`. `.claude/settings.json` grants
       every claude worker the lint command and the formatter in their reading forms
       only -- the bare lint command and `uv run ruff format --check`; the writing
       forms, the lint command with any flag (`--fix` included) and a bare
       `uv run ruff format`, stand in `builder.json` alone. `builder.json` and
       `plan-writer.json` deny `git push`, `wt merge` and `wt step push`;
       `reviewer.json` and `plan-reviewer.json` take back the editors, `git add`,
       `git commit`, `wt step commit` and lean-ctx's three write tools and deny the
       same three -- the task reviewer keeps the reading lint and format forms and
       runs the done-bar itself, `plan-reviewer.json` takes them back too;
       `orchestrator.json` takes back the editors and lean-ctx's three write tools
       and denies `herdr agent` and `herdr pane` -- the orchestrator sends no key into
       a worker's pane -- leaving Bash open for `lean-herdr dispatch`,
       `lean-herdr plan`, the rest of `herdr` and `wt`.

   Danach einen Absatz anfügen, je nach **Regel M2**:
   - M2 = ja oder ja (unbelegt):

         Every role file also sets `"language": "English"`: a claude worker reads the operator's own
         `~/.claude/settings.json` too, and what it writes lands in the order log and the commits. The
         role prompts and briefs ask for English as well -- for opencode they are the only lever.

   - M2 = nein:

         A claude worker reads the operator's own `~/.claude/settings.json`, its `language` included, and
         a role file cannot outvote it. The role prompts and briefs ask every worker for English -- that
         is the only lever on either runtime.

   Danach das opencode-Gegenstück (der Satz `An opencode worker gets the same per role from its block in
   `opencode.jsonc`.` und der Rest des alten Absatzes ab dort) unverändert als eigenen Absatz stehen lassen.

5. Am Ende von `## Setting up a project`, also direkt vor der Zeile `## Bootstrap` (nach dem Absatz, der mit
   `as `warnings` and stay yours to grant; [INSTALL.md](INSTALL.md) names each one.` endet), einfügen. Eine
   `###`-Überschrift mitten im Abschnitt zöge die folgenden Absätze unter sich:

       ### After an update

       Run `lean-herdr workspace init --update` after every update of lean-herdr: it rewrites the files
       nobody edited and names the rest. Since the done-bar change, `.claude/settings.json` grants every
       claude worker the lint command and the formatter in their reading forms only; the writing forms
       moved into `.lean-ctx/lean-herdr/claude/builder.json`. A role of your own whose claude file is a
       copy of an older `builder.json` has to carry the two lines itself, `<lint>` being your lint
       command:

           "allow": ["Bash(<lint>:*)", "Bash(uv run ruff format:*)"]

       Without them its gate stops at a permission prompt nobody answers; `workspace check` names every
       such role behind an `implement` work. The task reviewer now runs the done-bar in its reading forms
       itself, on both runtimes; the plan reviewer runs none of it. For a cheaper model on mechanical
       steps, see [A cheaper role for mechanical work](#a-cheaper-role-for-mechanical-work).

6. In `## Bootstrap` hinter dem Satz `The four must agree, or every order is refused.` (er beginnt am Ende von
   README-Zeile 467 mit `The` und endet auf Zeile 468), als neue Zeilen im selben Absatz einfügen:

       `lean-herdr workspace check` names every worker prompt that trusts another name than `orch`,
       with the `--from` its orders need, and every prompt without an `ORCHESTRATOR =` line.

7. Am Ende von `## Configuration`, also ans Ende der Datei nach dem letzten Absatz (`An unknown key, a wrong
   direction or a `name_template` …`, README-Zeilen 571–572), anhängen:

       ### A cheaper role for mechanical work

       The model belongs to the role. A reused worker keeps it -- `/clear` does not change it -- and
       `--model` on `dispatch` counts only when the worker is built. A cheaper model for mechanical steps
       (`uv init`, copying files) is therefore a role of its own behind a work of its own:

           [routing]
           setup = "controller-lite"

           [roles.controller-lite]
           kind  = "claude"
           model = "sonnet"

       - `.lean-ctx/lean-herdr/roles/controller-lite.md`: a copy of `roles/builder.md`, its order narrowed
         to the mechanical work;
       - `.lean-ctx/lean-herdr/claude/controller-lite.json`: a copy of `claude/builder.json`, the two gate
         lines of its `allow` included.

       `lean-herdr dispatch --work setup --worktree <branch>` then builds `controller-lite-<branch>`, and
       `lean-herdr dispatch order --to controller-lite-<branch> --step implement --message "…"` hands it the
       step. `lean-herdr workspace check` names what such a role lacks: an unset `kind` or `model`, a
       missing prompt or claude file, a sentence the worker cannot run without, and a prompt that trusts
       another sender than `orch` -- then every order to it needs `--from <name>`. Behind a work whose name
       starts with `implement` it also names a claude file without the gate's writing forms.

       The price: every role is an agent of its own, in a pane of its own. Two roles in the same worktree
       see the same files, not the same conversation.

### Schritt 2 — INSTALL

`INSTALL.md`, `## Updating`: nach dem Absatz, der mit `lean-md refreshes only the seeds nobody edited. Commit what
it changed, on `main`.` endet, einfügen:

    A role of your own whose claude file copies an older `builder.json` needs the lint command's and the
    formatter's writing forms in its own `allow` now -- see "After an update" in the README. A cheaper
    model for mechanical steps is a role of its own; the README's "A cheaper role for mechanical work"
    walks through the config, the prompt and the claude file.

### Schritt 3 — Config-Template

`lean_herdr/templates/config.toml`, im Block `# [routing]` nach den Zeilen

    # rename    = "refactorer"   # a work of your own: needs [roles.refactorer],
    #                            # roles/refactorer.md, and its opencode agent
    #                            # block or claude/refactorer.json

einfügen:

    # setup     = "controller-lite"  # mechanical steps (uv init, cp) on a cheaper
    #                                # model: a reused worker keeps its model, so
    #                                # that is a role of its own -- README, "A
    #                                # cheaper role for mechanical work"

    # [roles.controller-lite]
    # kind  = "claude"
    # model = "sonnet"     # needs roles/controller-lite.md and
    #                      # claude/controller-lite.json: copies of the
    #                      # builder's, the two gate lines of its `allow` included

@call copies()

Run: `uv run pytest -q tests/test_settings.py tests/test_templates.py tests/test_language.py` — Expected: PASS
(`test_the_shipped_template_changes_nothing`: die Vorlage bleibt ganz auskommentiert).

### Schritt 4 — prüfen, committen

@call verify(README.md INSTALL.md lean_herdr/templates/config.toml)
@call commit("README.md INSTALL.md lean_herdr/templates/config.toml .lean-ctx/lean-herdr", "docs: the reviewer's done-bar, the commit hint, bound, and a cheaper role for mechanical work")
@phase-end

@phase "task-12"
## Task 12: Abnahme

**Files:** keine, außer bei einem Befund.

**Consumes:** Tasks 1–11. Spec §11.

1. Run: `uv run pytest -q` — Expected: PASS.
2. Run: `uv run ruff check` — Expected: keine Befunde.
3. Run: `uv run ruff format --check` — Expected: keine Datei zu formatieren.
4. Run: `uv run ty check` — Expected: keine Befunde.
5. LOC:

@call loc("checkcmd dispatch llm ordercmd providers/hooks")

   Expected: jede Zahl ≤ 800; `dispatch` ≤ 708. Die Zahlen neben die Basis aus „Messergebnisse“ in den Bericht.
6. Der Abschnitt „Messergebnisse“ im Kopf dieses Plans trägt keine Zeile `offen` mehr: `ctx_search` mit dem
   Muster `^- (M[1-5] |Produktions-LOC).*: offen$` in dieser Datei. Expected: kein Treffer.
7. Auslieferung (Spec §10): Run: `uv run pytest -q tests/test_initcmd.py -k "hand_edit or edit_on_its_own"` —
   Expected: PASS. `workspace init --update` meldet eine geänderte Kopie und überschreibt sie nicht; das gilt auch
   für die Rollen und claude-Dateien, die dieser Plan geändert hat.
8. Run: `git status --porcelain` — Expected: leer. Die Kopien aus `copies` sind committet, und keine
   `/tmp/lh-*`-Datei liegt im Repository.
9. Spec-Abgleich: Jede Entscheidung L1–L10 aus Spec §1 hat einen Commit dieses Plans. Den Commit je L im
   Bericht nennen, eine Zeile je L.

@call review_change()
@call remember_decision("lean-herdr plan C done: reviewer runs the done-bar read-only on both runtimes (writing lint/format only in claude/builder.json), workers answer in English, orch passes timeout N+60000, follow-up waits do not ring a working worker, check reads ORCHESTRATOR = <name>, commit hint file carries the plan's subject, --step without --plan, await answers bound.")
@phase-end
