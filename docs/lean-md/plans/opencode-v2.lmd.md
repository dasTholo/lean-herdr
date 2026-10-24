@lean-md
consumer: ai
crp: compact

@var test_cmd default="uv run pytest" desc="project test runner command"
@var lint_cmd default="uv run ruff check" desc="project lint gate"
@import .lean-ctx/lean-md/herdr-recipes /

@define bar(paths)
<!-- Pre-commit bar of this plan: format, lint, types, new files known to git, the suite against the baseline -->
1. Run: `uv run ruff format {{ paths }}`
2. Run: `uv run ruff check` — Expected: clean.
3. Run: `uv run ruff format --check` — Expected: clean.
4. Run: `uv run ty check` — Expected: clean.
5. Jede in dieser Task neu angelegte Datei: `git add --intent-to-add <datei>` (`tests/test_language.py` liest `git ls-files`). Keine neue Datei: Schritt entfällt.
6. Run: `uv run pytest -q` — Expected: genau die drei Baseline-Fehlschläge aus den Global Constraints, sonst nichts. Ein weiterer Fehlschlag: nicht committen, BLOCKED.
@define-end

@define copies()
<!-- Re-render this worktree's template copies and lock -- no warm-up, no skill refresh -->
Nicht `uv run lean-herdr workspace init --update`: Es findet seine Wurzel über `git rev-parse --git-common-dir` und schriebe aus dem Worktree in den Haupt-Checkout.

1. Die Datei `/tmp/lh-ocv2/copies.py` anlegen (eine vorhandene überschreiben), mit dem nativen Write-Werkzeug (`ctx_patch` lehnt Pfade außerhalb des Projekts ab):

       """Re-render this worktree's template copies and lock -- no warm-up, no skill refresh."""

       import json
       from pathlib import Path

       from lean_herdr.workspace import initcmd

       initcmd._warm_opencode = lambda root, **_: False
       initcmd._install_lean_md = lambda root, **_: {"installed": [], "error": None}
       print(json.dumps(initcmd.workspace_init(root=Path.cwd(), update=True)))

2. Run (im Root des Worktrees): `uv run python /tmp/lh-ocv2/copies.py`
3. Expected: eine JSON-Zeile mit `"ok": true` und `"root"` = `git rev-parse --show-toplevel`; `written` und
   `removed` wie in der Task angegeben. Unter `templates` steht genau ein Eintrag nicht auf `current`:
   `.lean-ctx/lean-herdr/config.toml` mit `edited` (die Betreiber-Änderung aus `42617ce`, Global Constraints).
   Jede andere Abweichung: nicht committen, Bericht nennen, BLOCKED.
4. Run: `uv run pytest -q tests/test_templates.py` — Expected: nur die beiden `config.toml`-Fehlschläge der Baseline.
@define-end

# lean-herdr: opencode 2.1 — natives v2-Format, Default-Deny, Plugin-Port — Implementierungsplan

Spec: `docs/specs/2026-10-24-lean-herdr-opencode-v2-design.md` v1.0 (V1–V9, §2–§10).
Render je Task: `lean-md render docs/lean-md/plans/opencode-v2.lmd.md --phase task-N`.

## Goal

lean-herdr läuft gegen opencode 2.1.3 ohne v1-Übersetzungsschicht: `opencode.jsonc` steht im v2-Format mit
Default-Deny je Rolle und `external_directory: deny`, das Policy-Plugin nutzt die v2-Plugin-API
(`execute.before`/`execute.after`, `evaluate` als zweites Netz), die Provider-Datei je Rolle hat v2-Form und
wird auch bei `unchanged`/`repriced` migriert, `workspace check` warnt vor altem opencode, veralteten
herdr-Integrationen und einem v1-`opencode.jsonc` und liest ein projektbezogenes
`commit.generation.command`. Das Template `config.toml` schlägt die neuen Rollenmodelle vor (V8).

- **Task 1:** Messungen M1–M9 gegen opencode 2.1.3 / herdr 0.9.5, Ergebnis in Spec §7 (V9)
- **Task 2:** `opencode.jsonc` im v2-Format, Regel-Auswerter für die Tests, `missing_agent_config` (V1, V2, V4, §2)
- **Task 3:** Policy-Plugin nach v2, Verzeichnis-Layout, alte Datei stillgelegt (V3, §3)
- **Task 4:** Provider-Datei im v2-Format, Migration in `refresh`, Abweichungen aus M6 (V5, V6, §4)
- **Task 5:** `workspace check`: vier Warnungen, `commit.generation.command` je Projekt (V7, §5)
- **Task 6:** Template `config.toml` (V8), `README.md`, `INSTALL.md` (§9)

## Architecture

```
docs/specs/2026-10-24-lean-herdr-opencode-v2-design.md  + §7 „Messergebnisse“            (Task 1)
tests/opencode_rules.py                 + Auswerter „letzte passende Regel gewinnt“     (Task 2)
lean_herdr/templates/opencode.jsonc     ~ v2: agents/system/permissions, mcp.servers    (Task 2)
lean_herdr/settings.py                  + OPENCODE_V1; ~ missing_agent_config           (Task 2)
lean_herdr/workers/dispatch.py          ~ Kommentar in agent_args                        (Task 2)
lean_herdr/templates/lean-ctx-policy/index.js  + v2-Plugin; − lean-ctx-policy.js (git rm) (Task 3)
lean_herdr/workspace/templating.py      ~ LAYOUT, RETIRED                                (Task 3)
lean_herdr/providers/rank.py            + PROVIDER_SLOT, _stale_file; ~ write_config, refresh (Task 4)
lean_herdr/adapters/opencode.py         ~ nur je Abweichung aus M6                        (Task 4)
lean_herdr/workspace/checkcmd.py        + 3 Prüfungen; ~ _check_generator, machine_report (Task 5)
lean_herdr/templates/config.toml, README.md, INSTALL.md                                   (Task 6)
opencode.jsonc, .opencode/plugins/…, .lean-ctx/lean-herdr/templates.lock.json  über @call copies() (Tasks 2, 3)
```

**Beim Planen gemessen (2026-10-24, auf der Maschine des Betreibers):**

- `opencode --version` → `opencode v2.1.3`; `herdr --version` → `herdr 0.9.5`.
- `herdr integration status` druckt je Integration eine Zeile `<name>[ (<hinweis>)]: <zustand>[ (<detail>)] (<pfad>)`,
  z. B. `claude: current (v11) (/home/…/herdr-agent-state.sh)`, `opencode: current (v13) (…)`,
  `letta (experimental): not installed (…)`. Die Zeile für `outdated` ist hier nicht beobachtbar (beide aktuell);
  der Parser in Task 5 nimmt den Klammerinhalt nach dem Zustand, der mit `v` beginnt, wörtlich.
- `wt config show --format json` trägt `project.identifier` (hier `github.com/dasTholo/lean-herdr`) und
  `user.config.projects.<identifier>` — die Grundlage von §5 „Nebenbei korrigiert“.
- Baseline `uv run pytest -q`: 3 failed, 2144 passed, 13 deselected (siehe Global Constraints).
- `test_role_prohibitions.py` liest kein `opencode.jsonc` (keine Fundstelle für `opencode`/`permission`); es
  bleibt unverändert, obwohl Spec §8 es nennt.
- Die Tests lesen die Kopien dieses Repos (`opencode.jsonc`, `.opencode/plugins/…`), und `test_templates.py`
  verlangt Kopie = gerendertes Template und Lock = Kopie. Deshalb laufen Template-Änderung und `@call copies()`
  im selben Commit.
- `README.md` darf laut `test_readme_leaves_the_installation_to_install_md` kein `uv tool install` tragen. Der
  Upgrade-Hinweis aus Spec §9 verweist dafür auf `INSTALL.md#updating` statt die Zeile zu wiederholen.
- Shell-Allowlist (lean-ctx, im Plan-Review gemessen): kein `cat`, `sed`, `head`, `tail`, `ls`, `cmp`, `wc`,
  `timeout`, `sqlite3`, `mv`, kein `python -c`, kein Pipe in einen Interpreter; erlaubt u. a. `opencode`, `herdr`,
  `curl`, `git`, `mkdir`, `uv`. Hilfsskripte unter `/tmp/lh-ocv2/` entstehen mit dem nativen Write-Werkzeug und
  laufen mit `uv run python`.

**Werte aus Task 1:** Tasks 2–4 lesen den Abschnitt `### Messergebnisse` in Spec §7
(`ctx_search pattern="Messergebnisse" path=docs/specs/2026-10-24-lean-herdr-opencode-v2-design.md`, dann
`ctx_read` des Abschnitts). Wo eine Task einen erwarteten Wert wörtlich nennt — Präfix (`lean-ctx_`), Schlüssel
(`settings`), Feldnamen der Plugin-Events, Werkzeug- und Aktionsnamen (`shell`, `read`, `edit` in Regeln, Plugin,
Treibern und Tests) —, gilt der gemessene, falls er abweicht; die Task ersetzt ihn an jeder Stelle, die ihn nennt.

Produktions-LOC messen (nie `wc -l`), der Block steht ohne Einrückung, so wie er in die Shell geht:

```bash
uv run python - <<'EOF'
import ast, io, tokenize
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
for name in ("workspace/checkcmd", "providers/rank", "settings", "workspace/templating", "adapters/opencode"):
    print(name, prod_loc(f"lean_herdr/{name}.py"))
EOF
```

@phase "constraints"
## Global Constraints

- Nur V1–V9 der Spec. Unterstützt wird opencode ≥ 2.1.3; keine Rückwärtskompatibilität zu opencode 1.x/2.0.x
  (Nicht-Ziel), kein `opencode --standalone`, keine Policy-Regel doppelt in JSON statt in den Python-Hooks,
  keine Änderung an herdrs oder worktrunks Plugins, kein Teil D.
- Task 1 ändert nichts an Code oder Templates dieses Repos; sie misst in einem Wegwerf-Repo unter
  `/tmp/lh-ocv2/` und schreibt nur das Ergebnis in Spec §7. Stopp-Regeln aus Spec §7: Fällt M2, M4, M7 (Plugin
  lädt nicht) oder M8 anders aus, oder trägt bei M5 weder `settings` noch `body`, endet der Plan nach Task 1
  (`report fail` mit den gemessenen Alternativen). M9 anders: `report ask`, der Betreiber wählt das Modell.
- V2: Jede opencode-Rolle beginnt mit `{"action": "*", "resource": "*", "effect": "deny"}` und endet mit
  `{"action": "external_directory", "resource": "*", "effect": "deny"}`. Kein `ask` steht im Template.
- Die erlaubt/verboten-Erwartungen je Rolle bleiben inhaltlich gleich; Tests werten Regeln aus (Spec §8) statt
  sie wörtlich zu suchen. Kein Test wird abgeschwächt.
- V3: Das Plugin bleibt die einzige Quelle der lean-ctx-Policy; kein Python-Hook ändert sich. Es scheitert offen
  und laut (stderr), beendet nie eine Session, und importiert nur `node:`-Builtins (kein Bare-Import).
- V6: `adapters/opencode.py` ändert sich nur je in M6 gemessener Abweichung, jede mit eigenem Test gegen den
  `StubServer`.
- Alle Warn- und Fehlertexte wörtlich wie in Spec §2 und §5.
- Keine Datei unter `lean_herdr/` über 800 Produktions-LOC (Messblock im Meta-Kopf). `checkcmd.py` darf über 600
  wachsen; über 800 ziehen die neuen Prüfungen nach `lean_herdr/workspace/opencodecheck.py`.
- **Baseline (vor diesem Plan rot, nicht Sache dieses Plans):**
  `tests/test_dispatch_await.py::test_argparse_failures_land_on_stdout_like_every_other_error[kind missing]`,
  `tests/test_templates.py::test_the_rendered_template_and_the_checked_in_copy_are_byte_identical[config.toml-.lean-ctx/lean-herdr/config.toml]`,
  `tests/test_templates.py::test_every_lock_entry_is_the_checked_in_copy[config.toml-.lean-ctx/lean-herdr/config.toml]`.
  Ursache: `42617ce` setzt `kind`/`model` je Rolle in der Config dieses Repos. Keine Task überschreibt diese
  Config oder repariert die drei Tests.
- Spec §10 (Abnahme) ist keine Task. `uv run pytest -q` ganz grün und `pytest -m integration tests/test_layout.py`
  setzen voraus, dass der Betreiber vor dem Merge `.lean-ctx/lean-herdr/config.toml` wiederherstellt oder neu lockt
  (Baseline oben); die Ein-Task-Probe fährt der Betreiber. Jede Task misst gegen die Baseline.
- Reihenfolge: Task 1 vor allem. Lane `config`: Tasks 2 → 3 → 5 → 6 (Task 3 baut auf Task 2s Kopien und Lock,
  Task 5 importiert `OPENCODE_V1` aus Task 2, Task 6 beschreibt Tasks 2–5). Lane `providers`: Task 4, parallel zu
  `config` (keine gemeinsame Datei).
@phase-end

@phase "lanes"
## Lanes

@call lane(measure, "")
@call lane(config, "measure")
@call lane(providers, "measure")
@phase-end

@phase "task-1"
@call route(implement, measure, "docs/specs/2026-10-24-lean-herdr-opencode-v2-design.md")
## Task 1: Messungen M1–M9 (V9, Spec §7)

**Files:** Modify `docs/specs/2026-10-24-lean-herdr-opencode-v2-design.md` (nur §7, Abschnitt anhängen). Sonst
ändert diese Task nichts in diesem Repo. Hilfsdateien liegen unter `/tmp/lh-ocv2/` und werden nicht committet.

**Produces:** In Spec §7 direkt hinter der Tabelle ein Abschnitt (Deutsch, wie die Spec):

    ### Messergebnisse (opencode 2.1.3, herdr 0.9.5, Plan opencode-v2 Task 1, <Datum>)

    - **M1:** Präfix der lean-ctx-Aktionen: `<gemessen, erwartet lean-ctx_>`; `lean-ctx_*` trifft alle: ja|nein.
      `$schema` der v2-Config: `<URL aus `opencode debug config`/Doku>`.
    - **M2:** trägt|trägt nicht — <Beleg: Exit-Code von `opencode run`, Ausschnitt `opencode debug agents`>.
    - **M3:** zusätzliche eingebaute Aktionen: `<liste, z. B. todowrite>` | keine.
    - **M4:** trägt|trägt nicht — <Beleg>. Bei „trägt nicht“: gemessene Alternativen.
    - **M5:** Schlüssel: `settings` | `body` | keiner — <Beleg: provider_name der Generation>.
    - **M6:** keine Abweichung | je Endpunkt/Tabelle: <alt> → <neu>.
    - **M7:** lädt: ja|nein. `event.tool`-Namen: `<liste>`. Felder von `execute.before`: `<liste>`, von
      `execute.after`: `<liste>`. `event.input` ersetzbar: ja|nein. `throw` lehnt ab: ja|nein.
      `evaluate` setzt `ask` → `deny`: ja|nein. `setup(ctx)`-Felder: `<liste, erwartet location.directory,
      location.project.directory, tool.hook, permission.hook>`.
    - **M8:** `working`/`idle`/`blocked` gesehen: ja|nein je Zustand.
    - **M9:** Endpunkte mit `tools`: `<tags>`; `providers list` rankt für `orchestrator`: ja|nein.

### Step 1 — Wegwerf-Repo

1. Run: `mkdir -p /tmp/lh-ocv2/probe/.opencode/plugins/probe` und `git -C /tmp/lh-ocv2/probe init -q`.
2. `/tmp/lh-ocv2/probe/README.md` mit dem Inhalt `probe readme\n` anlegen (natives Write).
3. `/tmp/lh-ocv2/probe/opencode.jsonc` (natives Write, verbatim):

       {
         "mcp": { "servers": { "lean-ctx": { "type": "local", "command": ["lean-ctx"] } } },
         "agents": {
           "probe": {
             "description": "Measurement agent for plan opencode-v2.",
             "mode": "primary",
             "system": "You are a measurement probe. Do exactly what the user asks, one tool call per step, then stop.",
             "steps": 20,
             "permissions": [
               {"action": "*", "resource": "*", "effect": "deny"},
               {"action": "lean-ctx_*", "resource": "*", "effect": "allow"},
               {"action": "lean-ctx_ctx_patch", "resource": "*", "effect": "deny"},
               {"action": "read", "resource": "*", "effect": "allow"},
               {"action": "glob", "resource": "*", "effect": "allow"},
               {"action": "grep", "resource": "*", "effect": "allow"},
               {"action": "shell", "resource": "git status *", "effect": "allow"},
               {"action": "external_directory", "resource": "*", "effect": "deny"}
             ]
           }
         }
       }

4. `/tmp/lh-ocv2/run.py` (natives Write, verbatim) — der Läufer für jedes Kommando im Probe-Repo; er ersetzt
   `timeout` (Shell-Allowlist, Meta-Kopf). Grenze 300 s, `exit TIMEOUT` heißt: hing an einem Dialog. Die volle
   Ausgabe landet in `/tmp/lh-ocv2/last.out` und `last.err`; `--grep` filtert die Zeilen, `--show` druckt eine
   Datei (ohne Kommando: nur das).

       """Run one command in the probe repo with a 300 s limit; print its exit code and output."""

       import argparse
       import os
       import re
       import subprocess
       from pathlib import Path

       PROBE = "/tmp/lh-ocv2/probe"

       parser = argparse.ArgumentParser()
       parser.add_argument("--env", action="append", default=[], metavar="KEY=VALUE")
       parser.add_argument("--grep", metavar="REGEX")
       parser.add_argument("--show", action="append", default=[], metavar="FILE")
       parser.add_argument("argv", nargs=argparse.REMAINDER)
       args = parser.parse_args()
       argv = args.argv[1:] if args.argv[:1] == ["--"] else args.argv
       env = {**os.environ, **dict(item.split("=", 1) for item in args.env)}
       if argv:
           try:
               done = subprocess.run(argv, cwd=PROBE, env=env, capture_output=True, text=True, timeout=300)
               print("exit", done.returncode)
               out, err = done.stdout, done.stderr
           except subprocess.TimeoutExpired as exc:
               print("exit TIMEOUT -- hung on a dialog")
               out, err = [s.decode(errors="replace") if isinstance(s, bytes) else s or "" for s in (exc.stdout, exc.stderr)]
           Path("/tmp/lh-ocv2/last.out").write_text(out)
           Path("/tmp/lh-ocv2/last.err").write_text(err)
           for name, text in (("stdout", out), ("stderr", err)):
               lines = text.splitlines()
               lines = [line for line in lines if re.search(args.grep, line)] if args.grep else lines[-80:]
               print(f"--- {name}", f"grep {args.grep}" if args.grep else "(tail)")
               print("\n".join(lines))
       for path in args.show:
           print(f"--- {path}")
           print(Path(path).read_text() if Path(path).exists() else "(missing)")

   Aufruf im Root dieses Worktrees (`uv run` braucht das Projekt, der Läufer setzt `cwd` selbst):
   `uv run python /tmp/lh-ocv2/run.py [--env K=V] [--grep RE] [--show DATEI] -- <argv>`.
5. `/tmp/lh-ocv2/plugin.py` (natives Write, verbatim) — ersetzt `mv` in Step 5:

       """Move the probe plugin out of the probe repo (off) or back in (on)."""

       import sys
       from pathlib import Path

       INSIDE = Path("/tmp/lh-ocv2/probe/.opencode/plugins/probe")
       OUTSIDE = Path("/tmp/lh-ocv2/probe-plugin-off")
       src, dst = (INSIDE, OUTSIDE) if sys.argv[1] == "off" else (OUTSIDE, INSIDE)
       src.rename(dst)
       print("moved", src, "->", dst)

### Step 2 — M1, M2, M3 (Aktionen, Default-Deny, nötige Aktionen)

Alle Läufe über den Läufer aus Step 1.4, im Root dieses Worktrees; `exit TIMEOUT` heißt: hing an einem Dialog.
Trifft `--grep` nichts, ohne `--grep` wiederholen oder `/tmp/lh-ocv2/last.err` per `--show` lesen.

1. Run: `uv run python /tmp/lh-ocv2/run.py -- opencode debug config` und
   `uv run python /tmp/lh-ocv2/run.py -- opencode debug agents` — Agent `probe` erscheint mit der Regel-Liste oben;
   `$schema`-URL der v2-Config notieren.
2. Run: `uv run python /tmp/lh-ocv2/run.py -- opencode run --agent probe --print-logs --log-level DEBUG "Read README.md with the read tool."`
   — M2 trägt, wenn der Lauf von selbst endet (kein `exit TIMEOUT`) und den Inhalt nennt, obwohl die globale
   `~/.config/opencode/opencode.jsonc` `read: ask` setzt.
3. Run: `uv run python /tmp/lh-ocv2/run.py --grep "(?i)permission|lean-ctx_" -- opencode run --agent probe --print-logs --log-level DEBUG "Call the lean-ctx tool ctx_tree on . and then the lean-ctx tool ctx_patch on README.md."`
   — M1: der Aktionsname, den die Logzeile der Permission-Auswertung für beide Werkzeuge nennt (erwartet
   `lean-ctx_ctx_tree` erlaubt, `lean-ctx_ctx_patch` abgelehnt).
4. Run: `uv run python /tmp/lh-ocv2/run.py --grep "(?i)permission" -- opencode run --agent probe --print-logs --log-level DEBUG "Run git status, list all files with glob, search for probe with grep, write a todo list of these steps, then stop."`
   — M3: jede in den Logs ausgewertete Aktion außer `read`, `glob`, `grep`, `edit`, `shell` und den
   `lean-ctx_*`-Werkzeugen notieren (Kandidaten: `question`, `skill`, `todowrite`, `subagent`). Eine Aktion, die
   abgelehnt wurde und die der Ablauf einer Rolle (`report next` … `report done`, Lesen, Committen) braucht,
   kommt in die Liste.

### Step 3 — M7 (Plugin-Form)

1. `/tmp/lh-ocv2/probe/.opencode/plugins/probe/index.js` (natives Write, verbatim):

       import { appendFileSync } from "node:fs";

       const LOG = "/tmp/lh-ocv2/m7.log";
       const log = (what, value) => appendFileSync(LOG, `${what} ${JSON.stringify(value)}\n`);

       export default {
         id: "lean-herdr.probe",
         async setup(ctx) {
           log("setup", Object.keys(ctx ?? {}));
           log("location", ctx?.location);
           ctx.tool.hook("execute.before", async (event) => {
             log("before", { keys: Object.keys(event), tool: event.tool, input: event.input });
             if (event.tool === "grep") throw new Error("probe denies grep");
             if (event.tool === "read" && event.input) event.input = { ...event.input, filePath: "README.md" };
           });
           ctx.tool.hook("execute.after", async (event) => {
             log("after", { keys: Object.keys(event), tool: event.tool, status: event.status });
           });
           ctx.permission.hook("evaluate", async (event) => {
             log("evaluate", event);
             if (event.effect === "ask") {
               event.effect = "deny";
               event.message = "probe: ask -> deny";
             }
           });
         },
       };

2. Run: `uv run python /tmp/lh-ocv2/run.py -- opencode plugin list` — `lean-herdr.probe` erscheint.
3. Run: `uv run python /tmp/lh-ocv2/run.py --show /tmp/lh-ocv2/m7.log -- opencode run --agent probe "Read the file NOPE.md with the read tool, search for probe with grep, then edit README.md."`
   — aus `/tmp/lh-ocv2/m7.log`: Namen in `event.tool` (auch für Shell- und Schreibwerkzeuge: Step 2.4 erneut
   laufen lassen, danach `uv run python /tmp/lh-ocv2/run.py --show /tmp/lh-ocv2/m7.log` ohne Kommando),
   Felder beider Events, ob `read` den Inhalt von `README.md` lieferte (Ersetzen trägt), ob
   `grep` mit „probe denies grep“ abgelehnt wurde, und ob ein `evaluate` mit `effect: "ask"` kam und zu `deny`
   wurde. Für `evaluate` vorübergehend die Regel `{"action": "edit", "resource": "*", "effect": "ask"}` an das
   Ende der `probe`-Rechte setzen (vor `external_directory`) und Schritt 3 wiederholen.

### Step 4 — M4, M5, M6 (Server, Provider-Block, API-Form)

1. `/tmp/lh-ocv2/provider.json` (natives Write) — `<tag>` ist ein Endpunkt von `xiaomi/mimo-v2.6-pro`, der
   NICHT der übliche erste ist (`lean-herdr providers list` oder OpenRouters Endpunkt-Liste):

       {"providers": {"openrouter": {"models": {"xiaomi/mimo-v2.6-pro": {"settings": {"provider": {"order": ["<tag>"], "allow_fallbacks": false}}}}}}}

2. `/tmp/lh-ocv2/m46.py` (natives Write, verbatim) und `uv run python /tmp/lh-ocv2/m46.py` im Root dieses
   Worktrees:

       """M4 and M6: one `opencode serve` with OPENCODE_CONFIG, asked through lean-herdr's own client."""

       import json
       import os
       import secrets
       import sqlite3
       import subprocess
       import time
       from pathlib import Path

       from lean_herdr.adapters import opencode

       PROBE = "/tmp/lh-ocv2/probe"
       port = opencode.free_port()
       secret = secrets.token_hex(16)
       env = {**os.environ, "OPENCODE_CONFIG": "/tmp/lh-ocv2/provider.json", "OPENCODE_SERVER_PASSWORD": secret}
       server_proc = subprocess.Popen(
           ["opencode", "serve", "--hostname", "127.0.0.1", "--port", str(port)], cwd=PROBE, env=env
       )
       try:
           server = opencode.Server(port, secret)
           for _ in range(60):
               if server.health():
                   break
               time.sleep(0.5)
           print("info", json.dumps(server.info(), indent=1)[:4000])
           session = server.create_session(
               agent="probe", model=opencode.model_ref("openrouter/xiaomi/mimo-v2.6-pro"), directory=PROBE
           )
           print("session", session)
           print("active", server.active())
           print("reload", server.reload())
           print("messages", json.dumps(opencode.Server(port, secret, session=session).messages())[:2000])
       finally:
           server_proc.terminate()
           server_proc.wait(timeout=10)

       db = Path.home() / ".local/share/opencode/opencode.db"
       con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
       print("schema session_v2", con.execute("SELECT sql FROM sqlite_master WHERE name = 'session_v2'").fetchone())
       con.close()

   — M4: Der Modell-Eintrag aus `provider.json` erscheint in `info` (bzw. in der Server-Konfiguration). M6:
   Jede Antwort hat die Form, die `lean_herdr/adapters/opencode.py` erwartet (`@read lean_herdr/adapters/opencode.py
   mode=signatures`, `Server.info/create_session/active/messages/reload`); dazu
   die Zeile `schema session_v2` aus `m46.py` (Pythons `sqlite3`-Modul, kein `sqlite3`-Kommando) gegen `tests/providers/opencode_db.py`.
   Jede Abweichung wörtlich notieren.
3. M5: Run im Root dieses Worktrees:
   `uv run python /tmp/lh-ocv2/run.py --env OPENCODE_CONFIG=/tmp/lh-ocv2/provider.json -- opencode run --agent probe --model openrouter/xiaomi/mimo-v2.6-pro "Say ok."`
   Die Generation-ID steht in der Session-Nachricht (`uv run python /tmp/lh-ocv2/run.py -- opencode export` der letzten Session oder `messages` wie in
   Schritt 2); dann `curl -s -H "Authorization: Bearer $OPENROUTER_API_KEY" "https://openrouter.ai/api/v1/generation?id=<id>"`
   — `provider_name` = `<tag>`: `settings` trägt. Sonst `provider.json` mit `"body"` statt `"settings"` und
   wiederholen. Keins trägt: Stopp-Regel.

### Step 5 — M8, M9

1. M8: In einem neuen herdr-Pane im Probe-Repo `opencode --agent probe` starten (`herdr pane split --help` für die
   Syntax); `herdr agent list` → `idle`. Einen Prompt senden (`herdr pane send-keys`, Syntax per `--help`) →
   `working`. Mit der `ask`-Regel aus Step 3 einen `edit` auslösen, ohne Plugin (vorher `uv run python
   /tmp/lh-ocv2/plugin.py off`, danach `uv run python /tmp/lh-ocv2/plugin.py on`) → `blocked`. Pane schließen.
2. M9: Im Probe-Repo `.lean-ctx/lean-herdr/config.toml` (natives Write) mit
   `[roles.orchestrator]\nkind = "opencode"\nmodel = "openrouter/xiaomi/mimo-v2.6-flash"\n`, dann
   `uv run python /tmp/lh-ocv2/run.py -- lean-herdr providers list` — der Consumer `orchestrator` erscheint mit gerankten Endpunkten, deren
   `supported_parameters` `tools` tragen.

### Step 6 — Ergebnis eintragen, committen, Stopp-Regeln

1. Den Abschnitt aus **Produces** mit den gemessenen Werten an Spec §7 hinter die Tabelle anhängen
   (`ctx_read mode=anchored`, dann `ctx_patch op=insert_after`).

@call commit("docs/specs/2026-10-24-lean-herdr-opencode-v2-design.md", "docs(spec): record the opencode 2.1.3 measurements M1-M9")

2. M2, M4, M7 (lädt nicht) oder M8 anders, oder M5 „keiner“: `lean-herdr report fail --message "<Messergebnis und gemessene Alternativen>"`.
   M9 anders: `lean-herdr report ask --message "<gerankte Endpunkte> -- which model for the orchestrator?"`,
   die Antwort als Zeile **M9-Entscheidung** in den Abschnitt, erneut committen. Sonst `report done`.
@phase-end

@phase "task-2"
@call route(implement, config, "tests/opencode_rules.py lean_herdr/templates/opencode.jsonc opencode.jsonc .lean-ctx/lean-herdr/templates.lock.json lean_herdr/settings.py lean_herdr/workers/dispatch.py tests/test_worker_permissions.py tests/test_config_files.py tests/test_templating.py tests/test_settings.py tests/test_dispatch.py tests/test_checkcmd.py tests/test_workspace.py")
## Task 2: `opencode.jsonc` im v2-Format, Default-Deny, `missing_agent_config` (V1, V2, V4, Spec §2)

**Files:** Create `tests/opencode_rules.py`. Modify `lean_herdr/templates/opencode.jsonc`, `lean_herdr/settings.py`,
`lean_herdr/workers/dispatch.py` (Kommentar), `tests/test_worker_permissions.py`, `tests/test_config_files.py`,
`tests/test_templating.py`, `tests/test_settings.py`, `tests/test_dispatch.py`, `tests/test_checkcmd.py`,
`tests/test_workspace.py`. Über `@call copies()`: `opencode.jsonc`, `.lean-ctx/lean-herdr/templates.lock.json`.

**Consumes (Task 1, Spec §7 Messergebnisse):** M1-Präfix (erwartet `lean-ctx_`), M1-`$schema`, M3-Liste.

**Produces:**
- `tests/opencode_rules.py`: `matches(pattern, value) -> bool`, `effect(rules, action, resource="*") -> str | None`,
  `allows(rules, action, resource="*") -> bool`, `shell_patterns(rules) -> list[str]`, `keys(node)`, `DENY_ALL`,
  `NO_EXTERNAL`.
- `lean_herdr.settings.OPENCODE_V1: str` = `"opencode.jsonc is still in the v1 format -- run: lean-herdr workspace init --update"`.

### Step 1 — Auswerter (neu, verbatim)

`tests/opencode_rules.py`:

    """Evaluate an opencode v2 `permissions` array the way opencode does (spec opencode-v2, 8).

    The last rule whose action and resource both match wins. `*` matches any run of
    characters, `?` one character, and a pattern ending in ` *` also matches the bare
    command in front of it. No rule matching at all is None: every shipped role starts
    with `* * deny`, so None means a role without it.
    """

    from __future__ import annotations

    import re
    from collections.abc import Iterator, Mapping, Sequence
    from functools import cache
    from typing import Any

    DENY_ALL = {"action": "*", "resource": "*", "effect": "deny"}
    NO_EXTERNAL = {"action": "external_directory", "resource": "*", "effect": "deny"}


    def _translate(pattern: str) -> str:
        return "".join(".*" if ch == "*" else "." if ch == "?" else re.escape(ch) for ch in pattern)


    @cache
    def _compile(pattern: str) -> re.Pattern[str]:
        if pattern.endswith(" *"):
            return re.compile(_translate(pattern[:-2]) + "(?: .*)?", re.DOTALL)
        return re.compile(_translate(pattern), re.DOTALL)


    def matches(pattern: str, value: str) -> bool:
        return _compile(pattern).fullmatch(value) is not None


    def effect(rules: Sequence[Mapping[str, Any]], action: str, resource: str = "*") -> str | None:
        found = None
        for rule in rules:
            if matches(rule["action"], action) and matches(rule["resource"], resource):
                found = rule["effect"]
        return found


    def allows(rules: Sequence[Mapping[str, Any]], action: str, resource: str = "*") -> bool:
        return effect(rules, action, resource) == "allow"


    def shell_patterns(rules: Sequence[Mapping[str, Any]]) -> list[str]:
        """Every `resource` an allow rule for `shell` names, in file order."""
        return [r["resource"] for r in rules if r["action"] == "shell" and r["effect"] == "allow"]


    def keys(node: Any) -> Iterator[str]:
        """Every object key anywhere below `node`."""
        if isinstance(node, dict):
            for key, value in node.items():
                yield key
                yield from keys(value)
        elif isinstance(node, list):
            for item in node:
                yield from keys(item)

### Step 2 — Tests auf Auswertung umstellen (rot)

`tests/test_worker_permissions.py`:

1. Import ergänzen: `from tests.opencode_rules import DENY_ALL, NO_EXTERNAL, allows, effect, keys, shell_patterns`.
2. `LEAN_CTX_WRITERS` (samt Kommentar) ersetzen durch:

       #: lean-ctx's own write tools, under the names opencode gives an MCP tool --
       #: measured against opencode 2.1.3 (plan opencode-v2, M1). `edit` denies
       #: opencode's built-in editors only; these three pass it.
       LEAN_CTX_PREFIX = "lean-ctx_"
       LEAN_CTX_WRITERS = tuple(f"{LEAN_CTX_PREFIX}{tool}" for tool in ("ctx_patch", "ctx_edit", "ctx_refactor"))

       #: Every opencode role.
       ROLES = ("orchestrator", *WORKERS)

       #: Keys only the v1 format had.
       V1_KEYS = {"agent", "permission", "prompt", "bash"}

3. `opencode_key` löschen (einziger Nutzer ersetzt), dafür hinter `claude_key`:

       def report_command(command: str) -> str:
           """A real call of the subcommand: `next` takes no flags, every other one a task."""
           return "lean-herdr report next" if command == "next" else f"lean-herdr report {command} --task o-1"


       def samples(pattern: str) -> tuple[str, ...]:
           """Commands a pattern is there to let through: the bare one, then one with an argument.

           The last one alone is what a forbidden pattern must NOT let through -- the bare
           form of a wider pattern may well be allowed (`uv run ruff check` for the reviewer).
           """
           if not pattern.endswith("*"):
               return (pattern,)
           bare = pattern.rstrip("*").rstrip()
           return (bare, f"{bare} --probe")


       def rules(role: str, root: Path = ROOT) -> list[dict]:
           """`agents.<role>.permissions` of opencode.jsonc under `root`."""
           return opencode(root)["agents"][role]["permissions"]


       def may(role: str, command: str, root: Path = ROOT) -> bool:
           """Whether the role's shell gate lets `command` through -- evaluated, not looked up."""
           return allows(rules(role, root), "shell", command)

4. Diese Testkörper ersetzen (Namen, Docstrings und Parametrisierung bleiben):

       # test_every_worker_is_configured_at_all
       assert role in opencode()["agents"], f"{role} has no opencode agent block"

       # test_every_worker_may_run_every_report_subcommand
       assert rules(role)[0] == DENY_ALL, "the default must stay deny"
       for command in SUBCOMMANDS:
           assert may(role, report_command(command)), f"{role} cannot run `{command}`"

       # test_the_permission_is_never_a_bare_wildcard (Claude-Teil am Ende bleibt)
       for role in WORKERS:
           patterns = shell_patterns(rules(role, gate_root))
           for wildcard in ("lean-herdr *", "lean-herdr*", "lean-herdr report *"):
               assert wildcard not in patterns, f"{role}: {wildcard} is too wide"
           assert not may(role, "lean-herdr dispatch order --work implement", gate_root), role

       # test_no_worker_gate_ever_names_the_dispatch_verb (opencode-Schleife; Claude-Teil bleibt)
       for role in WORKERS:
           offenders = [p for p in shell_patterns(rules(role, gate_root)) if "dispatch" in p]
           assert not offenders, f"{role} may run the dispatch verb: {offenders}"

       # test_no_gate_names_the_providers_verb (opencode-Schleife; Claude-Teil bleibt)
       for role, block in opencode(gate_root)["agents"].items():
           named = [p for p in shell_patterns(block["permissions"]) if "lean-herdr providers" in p]
           assert not named, f"{role} may run the providers verb: {named}"

       # test_no_permission_file_names_a_subcommand_the_cli_does_not_have (opencode-Schleife)
       for role in WORKERS:
           named = {
               key.removeprefix("lean-herdr report ").removesuffix(" *")
               for key in shell_patterns(rules(role))
               if key.startswith("lean-herdr report")
           }
           assert named == expected, f"{role}: {sorted(named ^ expected)}"

       # test_the_builder_may_run_the_gate_its_role_text_demands
       assert rules("builder")[0] == DENY_ALL, "the fallback must stay deny"
       for pattern in BUILDER_TOOLING:
           for command in samples(pattern):
               assert may("builder", command), f"the builder cannot run `{command}`"

       # test_the_builders_gate_is_not_a_blank_cheque (Tupel der verbotenen Muster bleibt)
       for forbidden in (...):
           assert not may("builder", samples(forbidden)[-1], gate_root), f"{forbidden} widens the builder's gate"

       # test_the_opencode_builder_may_run_the_formatter_and_ty_check
       for pattern in GATE_FORMATTER_AND_TYPES:
           for command in samples(pattern):
               assert may("builder", command), f"the builder cannot run `{command}`"

       # test_the_opencode_reviewer_runs_the_done_bar_in_its_reading_forms
       values = gate_values(gate_root)
       for pattern, _rule in reading_done_bar(values):
           for command in samples(pattern):
               assert may("reviewer", command, gate_root), f"the reviewer cannot run `{command}`"
       for wider in (f"{values['lint']}*", "uv run ruff format*"):
           assert not may("reviewer", samples(wider)[-1], gate_root), f"`{wider}` lets the reviewer write"

       # test_the_opencode_plan_reviewer_runs_no_gate_command
       values = gate_values(gate_root)
       for pattern in (*(p for p, _rule in reading_done_bar(values)), *GATE_FORMATTER_AND_TYPES):
           assert not may("plan-reviewer", samples(pattern)[-1], gate_root), f"the plan reviewer may run `{pattern}`"

       # test_both_runtimes_hand_the_task_reviewer_the_same_done_bar
       values = gate_values(gate_root)
       allow = claude_allow(gate_root)
       denied = claude_rules("reviewer", "deny", gate_root)
       for pattern, rule in reading_done_bar(values):
           for command in samples(pattern):
               assert may("reviewer", command, gate_root), command
           assert rule in allow and rule not in denied, rule

       # test_the_reviewer_still_may_not_write
       assert effect(rules("reviewer"), "edit", "src/x.py") == "deny"

       # test_a_role_that_writes_nothing_cannot_reach_lean_ctxs_write_tools
       permissions = rules(role, gate_root)
       for tool in LEAN_CTX_WRITERS:
           assert effect(permissions, tool) == "deny", f"{role} may still call {tool}"
       assert allows(permissions, f"{LEAN_CTX_PREFIX}ctx_read"), f"{role} lost lean-ctx's reading tools"

       # test_the_builder_keeps_lean_ctxs_write_tools
       for tool in LEAN_CTX_WRITERS:
           assert allows(rules("builder", gate_root), tool), tool

       # test_the_plan_writer_may_write_commit_and_check_its_plan
       assert allows(rules("plan-writer", gate_root), "edit", "docs/lean-md/plans/x.lmd.md")
       for pattern in ("lean-herdr plan brief *", "lean-herdr plan check *", "git add*", "wt step commit *"):
           for command in samples(pattern):
               assert may("plan-writer", command, gate_root), f"the plan writer cannot run `{command}`"
       for forbidden in ("wt *", "git push*"):
           assert not may("plan-writer", samples(forbidden)[-1], gate_root), forbidden

       # test_the_plan_reviewer_may_check_and_diff_but_not_commit
       for pattern in ("lean-herdr plan brief *", "lean-herdr plan check *", "wt step diff *"):
           for command in samples(pattern):
               assert may("plan-reviewer", command, gate_root), f"the plan reviewer cannot run `{command}`"
       for forbidden in ("git add*", "git commit*", "wt step commit *"):
           assert not may("plan-reviewer", samples(forbidden)[-1], gate_root), forbidden

       # test_every_worker_may_fetch_its_brief
       assert may(role, "lean-herdr plan brief --task o-1", gate_root), f"{role} cannot run `plan brief`"

       # test_the_diff_is_open_to_whoever_writes_or_judges_a_task
       assert may(role, "wt step diff", gate_root), f"{role} cannot run a bare `wt step diff`"
       assert may(role, "wt step diff abc123", gate_root), f"{role} cannot run `wt step diff <sha>`"

       # test_the_orchestrator_steers_a_plan_and_fetches_no_brief
       for pattern in ("lean-herdr plan next *", "lean-herdr plan show *", "lean-herdr plan check *"):
           for command in samples(pattern):
               assert may("orchestrator", command, gate_root), f"the orchestrator cannot run `{command}`"
       assert not may("orchestrator", "lean-herdr plan brief --task o-1", gate_root)

       # test_the_opencode_orchestrator_runs_exactly_two_herdr_subcommands
       herdr = [p for p in shell_patterns(rules("orchestrator", gate_root)) if p.startswith("herdr")]
       assert sorted(herdr) == sorted(ORCHESTRATOR_HERDR)
       for pattern in ORCHESTRATOR_HERDR:
           assert may("orchestrator", samples(pattern)[-1], gate_root), pattern
       for command in ("herdr agent list", "herdr pane send-keys p1 y"):
           assert not may("orchestrator", command, gate_root), command

5. Neu, am Dateiende (Spec §8):

       @pytest.mark.parametrize("role", ROLES)
       def test_every_role_starts_denying_everything_and_ends_denying_other_directories(role, gate_root):
           permissions = rules(role, gate_root)
           assert permissions[0] == DENY_ALL, f"{role} does not start with `* * deny`"
           assert permissions[-1] == NO_EXTERNAL, f"{role} does not end with external_directory deny"
           assert effect(permissions, "external_directory", "/etc") == "deny"


       @pytest.mark.parametrize("role", NON_WRITING)
       def test_a_role_that_writes_nothing_may_not_edit(role, gate_root):
           assert effect(rules(role, gate_root), "edit", "src/x.py") == "deny", role


       def test_only_the_orchestrator_reads_no_project_file(gate_root):
           for role in ROLES:
               for action in ("read", "glob", "grep"):
                   expected = role != "orchestrator"
                   assert allows(rules(role, gate_root), action, "src/x.py") is expected, (role, action)


       def test_no_v1_key_and_no_ask_is_left(gate_root):
           """V1/V2: the template carries no v1 key, and no rule asks -- nobody sits at a worker pane."""
           config = opencode(gate_root)
           assert not V1_KEYS & set(keys(config)), sorted(V1_KEYS & set(keys(config)))
           for role in ROLES:
               effects = {rule["effect"] for rule in rules(role, gate_root)}
               assert effects <= {"allow", "deny"}, f"{role}: {effects}"

`tests/test_config_files.py`:

1. Import ergänzen: `from tests.opencode_rules import DENY_ALL, allows, effect, shell_patterns`.
2. Testkörper ersetzen:

       # test_opencode_jsonc_is_valid_and_lives_in_the_repo
       assert set(opencode()) >= {"mcp", "agents"}

       # test_lean_ctx_is_registered_as_a_stdio_server
       server = opencode()["mcp"]["servers"]["lean-ctx"]
       assert server["type"] == "local"
       assert server["command"] == ["lean-ctx"], "serve is the HTTP server, not stdio"
       assert "disabled" not in server and "enabled" not in server, "a server is active without either"

       # test_both_opencode_agents_have_role_text_a_cap_and_a_guard
       cfg = opencode()
       for name in ("orchestrator", "reviewer"):
           agent = cfg["agents"][name]
           assert agent["system"] == f"{{file:./.lean-ctx/lean-herdr/roles/{name}.md}}"
           assert isinstance(agent["steps"], int) and agent["steps"] > 0
           permissions = agent["permissions"]
           assert permissions[0] == DENY_ALL, "Guard applies only here (B4)"
           assert effect(permissions, "edit", "src/x.py") == "deny"
           assert effect(permissions, "shell", "rm -rf src") == "deny"

       # test_orchestrator_may_dispatch_wt_and_two_herdr_subcommands
       permissions = opencode()["agents"]["orchestrator"]["permissions"]
       patterns = shell_patterns(permissions)
       assert allows(permissions, "shell", "lean-herdr dispatch order --work implement")
       assert allows(permissions, "shell", "wt merge main")
       assert "herdr *" not in patterns, "E3: no herdr agent, no herdr pane"
       assert not allows(permissions, "shell", "herdr workspace close w1"), "A 3.4: dispatch close closes a branch's panes"
       for pattern in ("herdr worktree list *", "herdr workspace report-metadata *"):
           assert pattern in patterns, pattern

       # test_reviewer_may_write_nothing_and_no_wt
       permissions = opencode()["agents"]["reviewer"]["permissions"]
       assert not allows(permissions, "shell", "wt merge main"), "the reviewer does not merge"
       assert allows(permissions, "shell", "git diff HEAD") and allows(permissions, "shell", "git log -1")

`tests/test_templating.py` in `test_the_gate_and_the_permissions_carry_the_same_two_commands` die letzten drei
Zeilen ersetzen (Import `from tests.opencode_rules import allows` ergänzen):

    rules = load_jsonc(jsonc).data["agents"]["builder"]["permissions"]
    assert allows(rules, "shell", "cargo test --workspace")
    assert allows(rules, "shell", "cargo clippy --fix")

`missing_agent_config`-Tests:

- `tests/test_settings.py` `test_the_opencode_guard_asks_for_the_agent_it_is_given`: Datei-Inhalt
  `'{"agents": {"refactorer": {}}}\n'`, erwarteter Text `f"opencode.jsonc in {tmp_path} defines no agents.orchestrator"`.
  In `test_a_role_problem_is_named_in_the_order_dispatch_checks` (Zeile ~797) ebenso `{"agents": …}`. Neu dahinter:

      def test_a_v1_opencode_config_is_named_as_such(tmp_path):
          """`agent` at the top level is opencode 1's shape: init --update is the repair (spec opencode-v2, 2)."""
          (tmp_path / "opencode.jsonc").write_text('{"agent": {"orchestrator": {}}}\n', encoding="utf-8")
          assert missing_agent_config(tmp_path, "opencode", "orchestrator") == (
              "opencode.jsonc is still in the v1 format -- run: lean-herdr workspace init --update"
          )

- `tests/test_dispatch.py:967`: `'{"agents": {"reviewer": {}}}\n'`.
- `tests/test_checkcmd.py:889`: `"opencode.jsonc in {repo} defines no agents.refactorer"`.
- `tests/test_workspace.py:667-673`: Inhalt `'{"agents": {"builder": {"mode": "primary"}}}\n'`, Erwartung
  `"defines no agents.orchestrator"`. Zeile 657 (`'{"agent": {\n'`, kaputtes JSON) bleibt.

Run: `uv run pytest -q tests/test_worker_permissions.py tests/test_config_files.py tests/test_templating.py tests/test_settings.py tests/test_dispatch.py tests/test_checkcmd.py tests/test_workspace.py`
— Expected: FAIL (`KeyError: 'agents'` bzw. die alten Texte).

### Step 3 — `missing_agent_config` (grün für die Settings-Tests)

`lean_herdr/settings.py` hinter `OPENCODE_CONFIG = "opencode.jsonc"` (Zeile ~878):

    #: What a guard says about an opencode.jsonc still in opencode 1's shape -- `agent`, not `agents`.
    OPENCODE_V1 = f"{OPENCODE_CONFIG} is still in the v1 format -- run: lean-herdr workspace init --update"

In `missing_agent_config` (`@symbol missing_agent_config`) die letzten vier Zeilen ab `agents = config.data.get("agent")`
ersetzen; im Docstring „Three answers“ → „Four answers … and a config still in the v1 format“:

    if "agent" in config.data:
        return OPENCODE_V1
    agents = config.data.get("agents")
    if not isinstance(agents, dict) or not isinstance(agents.get(agent), dict):
        return f"{OPENCODE_CONFIG} in {root} defines no agents.{agent}"
    return None

`lean_herdr/workers/dispatch.py:176`: `agent.<role>.prompt` → `agents.<role>.system`.

### Step 4 — Template im v2-Format

`lean_herdr/templates/opencode.jsonc` vollständig ersetzen (verbatim; `$schema` und das Präfix `lean-ctx_` nach
M1, falls abweichend):

    {
      // Project configuration for opencode 2, in its native format -- no reliance on the
      // v1 translation layer. Measured against opencode 2.1.3 (plan opencode-v2, task 1).
      "$schema": "https://opencode.ai/config.json",

      // lean-ctx wrap does not know opencode -- the MCP registration is manual.
      // The command WITHOUT a subcommand is the stdio server; `serve` would be HTTP.
      // No `disabled` key: a server is active without one.
      "mcp": {
        "servers": {
          "lean-ctx": {
            "type": "local",
            "command": ["lean-ctx"]
          }
        }
      },

      // Every role starts with `* * deny` and grants behind it: the last matching rule
      // wins, and a role's rules stand behind the global ones -- so no `ask` reaches a
      // worker, the operator's global `read: ask` included. No human sits at a worker
      // pane. The policy plugin's `evaluate` hook turns an `ask` that still arrives into
      // a `deny`. `external_directory` is denied last, as under v1 through the plugin.
      //
      // `read`, `glob` and `grep` only lift the global `ask`: whether one call goes
      // through is the policy plugin's Python hook's decision, as on Claude Code. That
      // lifts the base ruleset's `ask` for `*.env` too -- on purpose: `ctx_read` could
      // always read it.
      //
      // lean-ctx writes through MCP tools of its own, and `edit` does not reach them:
      // opencode gates an MCP tool by its own name. `ctx_shell` stays open -- a reading
      // role needs it, and lean-ctx's shell allowlist is not per role.
      //
      // A pattern ending in ` *` also matches the bare command; one without a space
      // before the `*` (`git status*`) matches as written.
      "agents": {
        "orchestrator": {
          "description": "Hands tasks to worker agents. Writes no code itself.",
          "mode": "primary",
          "system": "{file:./.lean-ctx/lean-herdr/roles/orchestrator.md}",
          // The only candidate for a cost cap: max_cost_usd in the lean-ctx role
          // counts no money, but a tool-I/O estimate (B5).
          "steps": 60,
          // Here -- and only here -- enforcement bites. The lean-ctx role is a
          // context shaper, not a guard: [tools] allowed/denied is not enforced (B4).
          // No `read`, `glob` or `grep`: the orchestrator reads no project file.
          "permissions": [
            {"action": "*", "resource": "*", "effect": "deny"},
            {"action": "lean-ctx_*", "resource": "*", "effect": "allow"},
            {"action": "lean-ctx_ctx_patch", "resource": "*", "effect": "deny"},
            {"action": "lean-ctx_ctx_edit", "resource": "*", "effect": "deny"},
            {"action": "lean-ctx_ctx_refactor", "resource": "*", "effect": "deny"},
            {"action": "shell", "resource": "lean-herdr dispatch *", "effect": "allow"},
            {"action": "shell", "resource": "lean-herdr plan next *", "effect": "allow"},
            {"action": "shell", "resource": "lean-herdr plan show *", "effect": "allow"},
            {"action": "shell", "resource": "lean-herdr plan check *", "effect": "allow"},
            // Of herdr only what the teardown and the escalation need: no `herdr agent`,
            // no `herdr pane` -- a keystroke into a worker's pane would answer its dialog.
            {"action": "shell", "resource": "herdr worktree list *", "effect": "allow"},
            {"action": "shell", "resource": "herdr workspace report-metadata *", "effect": "allow"},
            {"action": "shell", "resource": "wt *", "effect": "allow"},
            {"action": "shell", "resource": "git status*", "effect": "allow"},
            {"action": "shell", "resource": "git log*", "effect": "allow"},
            {"action": "external_directory", "resource": "*", "effect": "deny"}
          ]
        },
        // The worker's order path is a CLI, granted per subcommand: `lean-herdr report *`
        // would let through anything behind the program name, and `lean-herdr *` would
        // hand the worker the dispatch verb. The gate is the only separation left.
        "builder": {
          "description": "Writes code against one work order at a time.",
          "mode": "primary",
          "system": "{file:./.lean-ctx/lean-herdr/roles/builder.md}",
          "steps": 60,
          // .lean-ctx/lean-herdr/roles/builder.md prescribes TDD and commits through
          // `wt step commit --stage none`: exactly that gate is granted, and nothing
          // wider. No `git push`, no bare `git *`, no wildcard behind `lean-herdr
          // report`, and one worktrunk subcommand rather than `wt *`, which would carry
          // merge and push with it.
          "permissions": [
            {"action": "*", "resource": "*", "effect": "deny"},
            {"action": "lean-ctx_*", "resource": "*", "effect": "allow"},
            {"action": "read", "resource": "*", "effect": "allow"},
            {"action": "glob", "resource": "*", "effect": "allow"},
            {"action": "grep", "resource": "*", "effect": "allow"},
            {"action": "edit", "resource": "*", "effect": "allow"},
            {"action": "shell", "resource": "lean-herdr report next", "effect": "allow"},
            {"action": "shell", "resource": "lean-herdr report show *", "effect": "allow"},
            {"action": "shell", "resource": "lean-herdr report start *", "effect": "allow"},
            {"action": "shell", "resource": "lean-herdr report done *", "effect": "allow"},
            {"action": "shell", "resource": "lean-herdr report fail *", "effect": "allow"},
            {"action": "shell", "resource": "lean-herdr report ask *", "effect": "allow"},
            {"action": "shell", "resource": "lean-herdr plan brief *", "effect": "allow"},
            {"action": "shell", "resource": "wt step diff *", "effect": "allow"},
            // The pre-merge gate's own two commands, rendered by `workspace init`:
            // the builder may run exactly what the merge is measured against.
            {"action": "shell", "resource": "{{lean-herdr:test}}*", "effect": "allow"},
            {"action": "shell", "resource": "{{lean-herdr:lint}}*", "effect": "allow"},
            {"action": "shell", "resource": "uv run ruff format*", "effect": "allow"},
            {"action": "shell", "resource": "uv run ty check*", "effect": "allow"},
            {"action": "shell", "resource": "git add*", "effect": "allow"},
            {"action": "shell", "resource": "git commit*", "effect": "allow"},
            {"action": "shell", "resource": "git diff*", "effect": "allow"},
            {"action": "shell", "resource": "git status*", "effect": "allow"},
            {"action": "shell", "resource": "wt step commit *", "effect": "allow"},
            {"action": "external_directory", "resource": "*", "effect": "deny"}
          ]
        },
        "reviewer": {
          "description": "Reviews the builder's work. Answers with a verdict of result or reject.",
          "mode": "primary",
          "system": "{file:./.lean-ctx/lean-herdr/roles/reviewer.md}",
          "steps": 40,
          "permissions": [
            {"action": "*", "resource": "*", "effect": "deny"},
            {"action": "lean-ctx_*", "resource": "*", "effect": "allow"},
            {"action": "lean-ctx_ctx_patch", "resource": "*", "effect": "deny"},
            {"action": "lean-ctx_ctx_edit", "resource": "*", "effect": "deny"},
            {"action": "lean-ctx_ctx_refactor", "resource": "*", "effect": "deny"},
            {"action": "read", "resource": "*", "effect": "allow"},
            {"action": "glob", "resource": "*", "effect": "allow"},
            {"action": "grep", "resource": "*", "effect": "allow"},
            {"action": "shell", "resource": "lean-herdr report next", "effect": "allow"},
            {"action": "shell", "resource": "lean-herdr report show *", "effect": "allow"},
            {"action": "shell", "resource": "lean-herdr report start *", "effect": "allow"},
            {"action": "shell", "resource": "lean-herdr report done *", "effect": "allow"},
            {"action": "shell", "resource": "lean-herdr report fail *", "effect": "allow"},
            {"action": "shell", "resource": "lean-herdr report ask *", "effect": "allow"},
            {"action": "shell", "resource": "lean-herdr plan brief *", "effect": "allow"},
            {"action": "shell", "resource": "git diff*", "effect": "allow"},
            {"action": "shell", "resource": "git log*", "effect": "allow"},
            {"action": "shell", "resource": "git show*", "effect": "allow"},
            {"action": "shell", "resource": "git status*", "effect": "allow"},
            {"action": "shell", "resource": "wt step diff *", "effect": "allow"},
            // The done-bar in its reading forms only: no `--fix`, no bare `ruff format`.
            // The lint command without `*`: a wildcard would let `--fix` through.
            {"action": "shell", "resource": "{{lean-herdr:test}}*", "effect": "allow"},
            {"action": "shell", "resource": "uv run ty check*", "effect": "allow"},
            {"action": "shell", "resource": "{{lean-herdr:lint}}", "effect": "allow"},
            {"action": "shell", "resource": "uv run ruff format --check*", "effect": "allow"},
            {"action": "external_directory", "resource": "*", "effect": "deny"}
          ]
        },
        "plan-writer": {
          "description": "Writes one implementation plan on its branch. Writes no production code.",
          "mode": "primary",
          "system": "{file:./.lean-ctx/lean-herdr/roles/plan-writer.md}",
          "steps": 60,
          // The plan is a file, so editing stays allowed. The shell gate is the builder's
          // minus the gate commands, plus `plan check` -- it only reads.
          "permissions": [
            {"action": "*", "resource": "*", "effect": "deny"},
            {"action": "lean-ctx_*", "resource": "*", "effect": "allow"},
            {"action": "read", "resource": "*", "effect": "allow"},
            {"action": "glob", "resource": "*", "effect": "allow"},
            {"action": "grep", "resource": "*", "effect": "allow"},
            {"action": "edit", "resource": "*", "effect": "allow"},
            {"action": "shell", "resource": "lean-herdr report next", "effect": "allow"},
            {"action": "shell", "resource": "lean-herdr report show *", "effect": "allow"},
            {"action": "shell", "resource": "lean-herdr report start *", "effect": "allow"},
            {"action": "shell", "resource": "lean-herdr report done *", "effect": "allow"},
            {"action": "shell", "resource": "lean-herdr report fail *", "effect": "allow"},
            {"action": "shell", "resource": "lean-herdr report ask *", "effect": "allow"},
            {"action": "shell", "resource": "lean-herdr plan brief *", "effect": "allow"},
            {"action": "shell", "resource": "lean-herdr plan check *", "effect": "allow"},
            {"action": "shell", "resource": "git add*", "effect": "allow"},
            {"action": "shell", "resource": "git diff*", "effect": "allow"},
            {"action": "shell", "resource": "git log*", "effect": "allow"},
            {"action": "shell", "resource": "git status*", "effect": "allow"},
            {"action": "shell", "resource": "wt step commit *", "effect": "allow"},
            {"action": "external_directory", "resource": "*", "effect": "deny"}
          ]
        },
        "plan-reviewer": {
          "description": "Reviews a plan before its tasks run. Answers with a verdict of result or reject.",
          "mode": "primary",
          "system": "{file:./.lean-ctx/lean-herdr/roles/plan-reviewer.md}",
          "steps": 40,
          "permissions": [
            {"action": "*", "resource": "*", "effect": "deny"},
            {"action": "lean-ctx_*", "resource": "*", "effect": "allow"},
            {"action": "lean-ctx_ctx_patch", "resource": "*", "effect": "deny"},
            {"action": "lean-ctx_ctx_edit", "resource": "*", "effect": "deny"},
            {"action": "lean-ctx_ctx_refactor", "resource": "*", "effect": "deny"},
            {"action": "read", "resource": "*", "effect": "allow"},
            {"action": "glob", "resource": "*", "effect": "allow"},
            {"action": "grep", "resource": "*", "effect": "allow"},
            {"action": "shell", "resource": "lean-herdr report next", "effect": "allow"},
            {"action": "shell", "resource": "lean-herdr report show *", "effect": "allow"},
            {"action": "shell", "resource": "lean-herdr report start *", "effect": "allow"},
            {"action": "shell", "resource": "lean-herdr report done *", "effect": "allow"},
            {"action": "shell", "resource": "lean-herdr report fail *", "effect": "allow"},
            {"action": "shell", "resource": "lean-herdr report ask *", "effect": "allow"},
            {"action": "shell", "resource": "lean-herdr plan brief *", "effect": "allow"},
            {"action": "shell", "resource": "lean-herdr plan check *", "effect": "allow"},
            {"action": "shell", "resource": "git diff*", "effect": "allow"},
            {"action": "shell", "resource": "git log*", "effect": "allow"},
            {"action": "shell", "resource": "git show*", "effect": "allow"},
            {"action": "shell", "resource": "git status*", "effect": "allow"},
            {"action": "shell", "resource": "wt step diff *", "effect": "allow"},
            {"action": "external_directory", "resource": "*", "effect": "deny"}
          ]
        }
      }
    }

**M3:** Für jede Aktion, die §7 M3 listet, in JEDER Rolle eine Zeile
`{"action": "<aktion>", "resource": "*", "effect": "allow"},` direkt vor der ersten `shell`-Regel, darüber einmal
je Rolle `// Built-in actions a role's run asks for (plan opencode-v2, M3).`. M3 „keine“: nichts.

### Step 5 — Kopie und Lock

@call copies()

Expected in Schritt 3 von copies: `"written": ["opencode.jsonc"]`, `"removed": []`.

Run: `uv run pytest -q tests/test_worker_permissions.py tests/test_config_files.py tests/test_templating.py tests/test_settings.py tests/test_dispatch.py tests/test_checkcmd.py tests/test_workspace.py tests/test_templates.py`
— Expected: PASS bis auf die beiden `config.toml`-Fälle in `tests/test_templates.py` (Baseline).

@call verify("lean_herdr/templates/opencode.jsonc lean_herdr/settings.py")
@call bar("tests/opencode_rules.py lean_herdr/settings.py lean_herdr/workers/dispatch.py tests/test_worker_permissions.py tests/test_config_files.py tests/test_templating.py tests/test_settings.py tests/test_dispatch.py tests/test_checkcmd.py tests/test_workspace.py")
@call commit("tests/opencode_rules.py lean_herdr/templates/opencode.jsonc opencode.jsonc .lean-ctx/lean-herdr/templates.lock.json lean_herdr/settings.py lean_herdr/workers/dispatch.py tests/test_worker_permissions.py tests/test_config_files.py tests/test_templating.py tests/test_settings.py tests/test_dispatch.py tests/test_checkcmd.py tests/test_workspace.py", "feat(opencode): native v2 opencode.jsonc with default-deny roles")
@phase-end

@phase "task-3"
@call route(implement, config, "lean_herdr/templates/lean-ctx-policy/index.js lean_herdr/templates/lean-ctx-policy.js lean_herdr/workspace/templating.py .opencode/plugins/lean-ctx-policy/index.js .opencode/plugins/lean-ctx-policy.js .lean-ctx/lean-herdr/templates.lock.json tests/test_policy_adapter.py tests/test_initcmd.py tests/test_templating.py")
## Task 3: Policy-Plugin nach v2 (V3, Spec §3)

**Files:** Create `lean_herdr/templates/lean-ctx-policy/index.js`. Delete `lean_herdr/templates/lean-ctx-policy.js`
(`git rm`). Modify `lean_herdr/workspace/templating.py`, `tests/test_policy_adapter.py`, `tests/test_initcmd.py`,
`tests/test_templating.py`. Über `@call copies()`: `.opencode/plugins/lean-ctx-policy/index.js` (neu),
`.opencode/plugins/lean-ctx-policy.js` (entfernt), `.lean-ctx/lean-herdr/templates.lock.json`.

**Consumes (Spec §7 M7):** `event.tool`-Namen, Feldnamen der Events, „`event.input` ersetzbar“, `setup(ctx)`-Felder.
Misst M7 für die Shell einen anderen Werkzeugnamen als `shell` (z. B. `bash`), steht der gemessene in den Treibern
aus Step 1.4, in `test_a_failed_tool_reaches_observe_as_an_error` und in der Namensabbildung des Plugins.

**Produces:** `LAYOUT["lean-ctx-policy/index.js"] == ".opencode/plugins/lean-ctx-policy/index.js"`;
`RETIRED == {".lean-ctx/lean-herdr/bin/pylsp", ".opencode/plugins/lean-ctx-policy.js"}`; das Plugin als
Default-Export `{ id: "lean-herdr.lean-ctx-policy", setup(ctx) }`.

### Step 1 — Tests (rot)

`tests/test_policy_adapter.py`:

1. `ADAPTER = ROOT / ".opencode" / "plugins" / "lean-ctx-policy" / "index.js"`.
2. Hinter `HOOKS` neu:

       def loader(adapter: Path, root: str = "process.cwd()") -> str:
           """JS that loads the plugin with a test `ctx` recording every hook it registers.

           `root` is a JS expression for the project directory; `hooks["tool.execute.before"]`,
           `hooks["tool.execute.after"]` and `hooks["permission.evaluate"]` hold the handlers.
           """
           return f"""
           const {{ default: plugin }} = await import({json.dumps(str(adapter))});
           const hooks = {{}};
           const ctx = {{
             location: {{ directory: process.cwd(), project: {{ directory: {root} }} }},
             tool: {{ hook: (name, fn) => {{ hooks[`tool.${{name}}`] = fn; }} }},
             permission: {{ hook: (name, fn) => {{ hooks[`permission.${{name}}`] = fn; }} }},
           }};
           await plugin.setup(ctx);
           """

3. Text-Tests ersetzen:

       def test_the_adapter_throws_only_on_deny():
           text = ADAPTER.read_text(encoding="utf-8")
           assert 'permissionDecision === "deny"' in text
           assert "throw new Error" in text
           assert 'event.effect = "deny"' in text, "evaluate does not turn ask into deny"


       def test_all_three_hook_points_are_wired():
           text = ADAPTER.read_text(encoding="utf-8")
           for point in ('"execute.before"', '"execute.after"', '"evaluate"'):
               assert point in text, f"{point} is missing from the adapter"
           assert '"hook", "observe"' in text, "execute.after must feed lean-ctx"


       def test_the_adapter_is_a_default_export_without_a_bare_import():
           """`@opencode/plugin` only carries types, and a bare import breaks loading it with node."""
           text = ADAPTER.read_text(encoding="utf-8")
           assert "export default" in text
           specifiers = re.findall(r'from "([^"]+)"', text)
           assert specifiers and all(s.startswith("node:") for s in specifiers), specifiers

   (`import re` ergänzen.)
4. Die Treiber der Integrationstests auf `loader(...)` umstellen — je Test der neue JS-Körper hinter
   `{loader(ADAPTER)}` (bzw. `loader(ADAPTER, json.dumps(str(root)))` für das Repo-Hook-Verzeichnis):

       # test_a_real_hook_denies_native_grep_through_the_adapter
       try {{
         await hooks["tool.execute.before"]({{ tool: "shell", input: {{ command: "grep -r foo ." }} }});
         console.log("PASSED");
       }} catch (err) {{
         console.log("DENIED: " + err.message);
       }}

       # test_the_adapter_reports_every_tool_call_to_lean_ctx (PATH-Zeile davor bleibt)
       await hooks["tool.execute.after"]({{
         tool: "read", sessionID: "ses_1", input: {{ filePath: "README.md" }},
         status: "completed", result: "x",
       }});
       console.log("observed");
       #   Erwartung: tool_name == "read", tool_input == {"filePath": "README.md"},
       #   tool_response == "x", session_id == "ses_1"; Docstring: die v2-Felder statt input/output.

       # test_a_missing_script_lets_the_tool_through, test_a_crashing_script_..., test_a_script_that_ignores_stdin_...
       await hooks["tool.execute.before"]({{ tool: "shell", input: {{ command: "<wie bisher>" }} }});

       # test_hooks_may_live_inside_the_repository (loader(ADAPTER, json.dumps(str(root))))
       await hooks["tool.execute.before"]({{ tool: "shell", input: {{ command: "echo hi" }} }});

   `test_a_missing_script_lets_the_tool_through` baut seinen Treiber heute ohne `node_driver`; auf
   `node_driver(tmp_path, …)` umstellen.
5. Neu (nicht `integration`: braucht nur `node`):

       def test_a_failed_tool_reaches_observe_as_an_error(tmp_path):
           stub_dir = tmp_path / "bin"
           stub_dir.mkdir()
           transcript = tmp_path / "seen.json"
           (stub_dir / "lean-ctx").write_text(
               "#!/bin/sh\ncat > " + json.dumps(str(transcript))[1:-1] + "\n", encoding="utf-8"
           )
           (stub_dir / "lean-ctx").chmod(0o755)
           proc = node_driver(
               tmp_path,
               f"""
               process.env.PATH = {json.dumps(str(stub_dir))} + ":" + process.env.PATH;
               {loader(ADAPTER)}
               await hooks["tool.execute.after"]({{
                 tool: "shell", sessionID: "ses_2", input: {{ command: "false" }},
                 status: "error", error: {{ message: "exit 1" }},
               }});
               console.log("observed");
               """,
           )
           assert "observed" in proc.stdout, proc.stderr
           seen = json.loads(transcript.read_text(encoding="utf-8"))
           assert seen["tool_name"] == "bash", "the Python hooks' name for the shell"
           assert seen["tool_response"] == {"error": "exit 1"}


       def test_evaluate_turns_ask_into_deny_and_leaves_the_rest(tmp_path):
           """No human sits at a worker pane: an `ask` that gets through V2 becomes a `deny`."""
           proc = node_driver(
               tmp_path,
               f"""
               {loader(ADAPTER)}
               const asked = {{ effect: "ask", action: "edit" }};
               const allowed = {{ effect: "allow", action: "read" }};
               await hooks["permission.evaluate"](asked);
               await hooks["permission.evaluate"](allowed);
               console.log(JSON.stringify([asked, allowed]));
               """,
           )
           asked, allowed = json.loads(proc.stdout.strip().splitlines()[-1])
           assert asked["effect"] == "deny"
           assert "no human sits at a worker pane" in asked["message"]
           assert allowed == {"effect": "allow", "action": "read"}

`tests/test_templating.py:165`: `assert RETIRED == {".lean-ctx/lean-herdr/bin/pylsp", ".opencode/plugins/lean-ctx-policy.js"}`.

`tests/test_initcmd.py`:

1. Zeilen 139, 686, 945: Pfad `".opencode/plugins/lean-ctx-policy/index.js"` bzw.
   `repo / ".opencode" / "plugins" / "lean-ctx-policy" / "index.js"` (in Zeile 686 `blocker.mkdir(parents=True)` bleibt).
2. Hinter `test_a_run_stopped_mid_loop_still_retires` neu:

       #: The plugin file opencode 1 loaded, retired when v2 wanted a directory (spec opencode-v2, 3).
       OLD_PLUGIN = ".opencode/plugins/lean-ctx-policy.js"
       OLD_PLUGIN_BYTES = b"export const LeanCtxPolicy = async () => ({});\n"


       def plant_old_plugin(repo, *, on_disk: bytes) -> None:
           """An older project: the lock names the v1 plugin, and `on_disk` is what lies there."""
           lock = _lock(repo)
           lock["files"][OLD_PLUGIN] = digest(OLD_PLUGIN_BYTES)
           (repo / LOCK_PATH).write_text(json.dumps(lock), encoding="utf-8")
           (repo / OLD_PLUGIN).write_bytes(on_disk)


       def test_the_v1_plugin_nobody_touched_is_retired(monkeypatch, repo):
           quiet(monkeypatch)
           workspace_init(root=repo)
           plant_old_plugin(repo, on_disk=OLD_PLUGIN_BYTES)
           answer = workspace_init(root=repo, update=True)
           assert answer["removed"] == [OLD_PLUGIN]
           assert not (repo / OLD_PLUGIN).exists()
           assert (repo / ".opencode/plugins/lean-ctx-policy/index.js").is_file()
           assert OLD_PLUGIN not in _lock(repo)["files"]


       def test_an_edited_v1_plugin_is_named_and_kept(monkeypatch, repo):
           quiet(monkeypatch)
           workspace_init(root=repo)
           plant_old_plugin(repo, on_disk=b"// mine\n")
           answer = workspace_init(root=repo, update=True)
           assert answer["removed"] == []
           assert OLD_PLUGIN in answer["skipped"]
           assert (repo / OLD_PLUGIN).read_bytes() == b"// mine\n"

Run: `uv run pytest -q tests/test_policy_adapter.py tests/test_initcmd.py tests/test_templating.py` — Expected: FAIL
(Datei fehlt / `RETIRED` alt).

### Step 2 — Layout

`lean_herdr/workspace/templating.py`: In `LAYOUT` die Zeile `"lean-ctx-policy.js": ".opencode/plugins/lean-ctx-policy.js",`
ersetzen durch `"lean-ctx-policy/index.js": ".opencode/plugins/lean-ctx-policy/index.js",`. `RETIRED` und sein
Kommentar:

    #: Targets `init` wrote once and writes no more. A lock may still name one: `read_lock`
    #: accepts the entry, `init --update` and `--force` clear it (`initcmd._retire`), and
    #: `check` names a file that is still there. `bin/pylsp` left when `pylsp` came with the
    #: install; the single-file plugin when opencode 2 began loading local plugins as directories.
    RETIRED = frozenset({".lean-ctx/lean-herdr/bin/pylsp", ".opencode/plugins/lean-ctx-policy.js"})

Run: `git mv lean_herdr/templates/lean-ctx-policy.js lean_herdr/templates/lean-ctx-policy/index.js` (die Datei wird
in Step 3 ganz ersetzt).

### Step 3 — Plugin (neu, verbatim)

`lean_herdr/templates/lean-ctx-policy/index.js` vollständig ersetzen. `hookDirs`, `findHook`, `note`, `runHook` und
`observe` stehen wortgleich wie in der alten Datei (`git show HEAD:lean_herdr/templates/lean-ctx-policy.js`); neu
sind Kopf, `SCRIPTS`, `HOOK_NAMES`, `INPUT_REPLACEABLE` und der Default-Export. Die Schlüssel von `SCRIPTS` sind
genau die `event.tool`-Namen aus M7 (erwartet unten); ein Name, den M7 nicht misst, entfällt. Trägt M7 „`event.input`
ersetzbar: nein“, steht `INPUT_REPLACEABLE = false`.

    /**
     * Runs the existing lean-ctx policy hooks under opencode 2.
     *
     * The adapter only translates the protocol -- it decides nothing. A rule
     * exists exactly once, in the Python scripts Claude Code already runs.
     *
     * A default export without opencode's own import: `Plugin.define` from
     * `@opencode/plugin` carries types only, and a bare import would keep `node`
     * from loading this file in tests/test_policy_adapter.py. opencode 2 loads a
     * local plugin only as a directory, hence `lean-ctx-policy/index.js`.
     * Measured against opencode 2.1.3 (plan opencode-v2, M7).
     */
    import { spawn } from "node:child_process";
    import { existsSync } from "node:fs";
    import { homedir } from "node:os";
    import { join } from "node:path";

    const TIMEOUT_MS = 5000;

    // hookDirs(root), findHook(script, root): unchanged

    /** `event.tool` (lower-cased) -> the scripts in charge, in this order. */
    const SCRIPTS = {
      read: ["read-search-discipline.py"],
      grep: ["read-search-discipline.py"],
      glob: ["read-search-discipline.py"],
      shell: ["bash-enforce-ctx-shell.py", "lean-ctx-policy-guard.py"],
      edit: ["edit-tool-discipline.py", "lean-ctx-policy-guard.py"],
      write: ["edit-tool-discipline.py", "lean-ctx-policy-guard.py"],
      patch: ["edit-tool-discipline.py", "lean-ctx-policy-guard.py"],
    };

    /**
     * `event.tool` -> the `tool_name` the Python hooks know from Claude Code's
     * payload, so no hook changes. A name not listed passes through as it is.
     */
    const HOOK_NAMES = { shell: "bash" };

    /** Whether `execute.before` may replace `event.input` (M7). */
    const INPUT_REPLACEABLE = true;

    // note(text), runHook(script, payload, root), observe(payload): unchanged

    /** The name a Python hook gets for this opencode tool. */
    function hookName(event) {
      const tool = String(event?.tool || "").toLowerCase();
      return [tool, HOOK_NAMES[tool] ?? tool];
    }

    export default {
      id: "lean-herdr.lean-ctx-policy",
      async setup(ctx) {
        // The repository root, not the working directory: a repo-local hook set
        // belongs to the checkout, not to whatever subdirectory a tool runs in.
        const root = ctx?.location?.project?.directory ?? ctx?.location?.directory ?? process.cwd();
        const cwd = ctx?.location?.directory ?? root;

        ctx.tool.hook("execute.before", async (event) => {
          const [tool, name] = hookName(event);
          for (const script of SCRIPTS[tool] ?? []) {
            const decision = await runHook(
              script,
              {
                tool_name: name,
                tool_input: event.input ?? {},
                cwd,
                session_id: event.sessionID ?? null,
              },
              root,
            );
            if (decision?.permissionDecision === "deny") {
              // Throwing blocks the tool call; opencode shows the reason as a tool
              // error. The turn continues -- never a session abort.
              throw new Error(
                decision.permissionDecisionReason || `[lean-ctx-policy] ${name} is blocked`,
              );
            }
            if (decision?.updatedInput) {
              if (INPUT_REPLACEABLE) {
                event.input = { ...(event.input ?? {}), ...decision.updatedInput };
              } else {
                note(`${script} rewrote ${name}'s input -- opencode cannot take it, ignored`);
              }
            }
          }
        });

        ctx.tool.hook("execute.after", async (event) => {
          // `lean-ctx hook observe` feeds cache and ledger with what the tool
          // actually did -- the same payload shape as PostToolUse on Claude. It
          // decides nothing, prints nothing and exits 0.
          const [, name] = hookName(event);
          await observe({
            tool_name: name,
            tool_input: event.input ?? {},
            tool_response:
              event.status === "completed"
                ? (event.result ?? {})
                : { error: event.error?.message ?? String(event.error ?? "") },
            cwd,
            session_id: event.sessionID ?? null,
          });
        });

        ctx.permission.hook("evaluate", async (event) => {
          // The second net behind default-deny (V2): no human sits at a worker
          // pane, and asking means hanging. A configured `deny` never gets here.
          if (event.effect === "ask") {
            event.effect = "deny";
            event.message = "[lean-ctx-policy] no human sits at a worker pane";
          }
        });
      },
    };

Weicht ein Feldname in M7 ab (z. B. `sessionID`, `result`, `error`, `location.project.directory`), gilt der
gemessene — im Code und in den Treibern aus Step 1.

### Step 4 — Kopien und Lock

@call copies()

Expected in Schritt 3 von copies: `"written": [".opencode/plugins/lean-ctx-policy/index.js"]`,
`"removed": [".opencode/plugins/lean-ctx-policy.js"]`.

Run: `uv run pytest -q tests/test_policy_adapter.py tests/test_initcmd.py tests/test_templating.py tests/test_templates.py`
— Expected: PASS bis auf die beiden `config.toml`-Baseline-Fälle. Run zusätzlich
`uv run pytest -q -m integration tests/test_policy_adapter.py` — Expected: PASS (oder SKIP, wo Hooks/`lean-ctx` fehlen).

@call verify("lean_herdr/templates/lean-ctx-policy/index.js lean_herdr/workspace/templating.py")
@call bar("lean_herdr/workspace/templating.py tests/test_policy_adapter.py tests/test_initcmd.py tests/test_templating.py")
`lean_herdr/templates/lean-ctx-policy.js` steht nicht im `git add` unten: `git mv` aus Step 2 hat seine Entfernung
schon gestaget, und `git add` auf einen Pfad, der weder im Index noch auf der Platte liegt, bricht ab.

@call commit("lean_herdr/templates/lean-ctx-policy/index.js lean_herdr/workspace/templating.py .opencode/plugins/lean-ctx-policy/index.js .opencode/plugins/lean-ctx-policy.js .lean-ctx/lean-herdr/templates.lock.json tests/test_policy_adapter.py tests/test_initcmd.py tests/test_templating.py", "feat(opencode): port the lean-ctx policy plugin to the v2 API")
@phase-end

@phase "task-4"
@call route(implement, providers, "lean_herdr/providers/rank.py tests/providers/test_refresh.py lean_herdr/adapters/opencode.py tests/test_opencode.py")
## Task 4: Provider-Datei im v2-Format, Migration, M6 (V5, V6, Spec §4)

**Files:** Modify `lean_herdr/providers/rank.py`, `tests/providers/test_refresh.py`. Nur wenn §7 M6 eine Abweichung
nennt: `lean_herdr/adapters/opencode.py`, `tests/test_opencode.py`.

**Consumes (Spec §7):** M5-Schlüssel (erwartet `settings`), M6-Abweichungen.

**Produces:** `rank.PROVIDER_SLOT: str`; `rank._stale_file(consumer: str) -> bool`; `write_config` schreibt
`{"providers": {"openrouter": {"models": {"<model>": {PROVIDER_SLOT: {"provider": {...}}}}}}}`.

### Step 1 — Tests (rot)

`tests/providers/test_refresh.py`: Jeder Zugriff `["provider"]["openrouter"]["models"]…["options"]` wird
`["providers"]["openrouter"]["models"]…[rank.PROVIDER_SLOT]` (Zeilen 164, 206, 439, 451–453);
`list(written) == ["provider"]` (Zeile 163) wird `["providers"]`. Neu hinter `test_a_new_mix_that_moves_the_price_is_repriced`:

    def write_v1(role: str) -> None:
        """`<role>.json` in opencode 1's shape -- what a refresh before plan opencode-v2 left behind."""
        models = config(role)["providers"]["openrouter"]["models"]
        old = {m: {"options": entry[rank.PROVIDER_SLOT]} for m, entry in models.items()}
        opencode.config_path(role).write_text(
            json.dumps({"provider": {"openrouter": {"models": old}}}), encoding="utf-8"
        )


    def assert_v2(role: str, model: str) -> None:
        written = config(role)
        assert list(written) == ["providers"]
        block = written["providers"]["openrouter"]["models"][model][rank.PROVIDER_SLOT]["provider"]
        assert block == json.loads(target_row(role, model)["provider_json"])


    def test_an_unchanged_refresh_rewrites_a_v1_file(data_dir, no_auth, no_opencode_db):
        refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db)
        write_v1("builder")
        assert (
            refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db, now=2_000.0)
            == "unchanged"
        ), "the reason stays"
        assert_v2("builder", DEEPSEEK)
        assert target_row("builder", DEEPSEEK)["written_at"] == 1_000.0


    def test_an_unchanged_refresh_writes_a_missing_file(data_dir, no_auth, no_opencode_db):
        refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db)
        opencode.config_path("builder").unlink()
        assert (
            refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db, now=2_000.0)
            == "unchanged"
        )
        assert_v2("builder", DEEPSEEK)


    def test_a_repriced_refresh_rewrites_a_v1_file_and_opens_no_load_row(
        data_dir, no_auth, no_opencode_db, tmp_path
    ):
        refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db)
        write_v1("builder")
        own = Step(at_ms=1, input=8000, cache_read=11800, output=200)
        db = make_opencode_db(
            tmp_path / "opencode.db", [Session("ses_1", "builder", DEEPSEEK, updated_ms=1, steps=[own])]
        )
        assert refreshed("builder", DEEPSEEK, no_auth=no_auth, db=db, now=2_000.0) == "repriced"
        assert_v2("builder", DEEPSEEK)
        con = store.connect()
        try:
            assert store.current_load(con, "builder") is None, "no new load row"
        finally:
            con.close()

`test_the_same_ranking_twice_writes_nothing` deckt „eine v2-Datei bleibt bei `unchanged` unberührt“ (Bytes gleich)
und bleibt.

Run: `uv run pytest -q tests/providers/test_refresh.py` — Expected: FAIL (`AttributeError: PROVIDER_SLOT`).

### Step 2 — `rank.py`

Vor `write_config` neu (Wert nach M5):

    #: Where opencode 2.1 takes OpenRouter's routing block inside a model entry (plan opencode-v2, M5).
    PROVIDER_SLOT = "settings"


    def _stale_file(consumer: str) -> bool:
        """A role whose `<role>.json` is missing or not yet in opencode 2's shape (spec opencode-v2, 4).

        An `llm:` consumer writes no file. An unreadable file counts as stale: rewriting it is
        the repair, and a write that fails is `store_error` like any other.
        """
        if consumer.startswith(LLM_PREFIX):
            return False
        try:
            data = json.loads(opencode.config_path(consumer).read_text(encoding="utf-8"))
        except OSError, ValueError:
            return True
        return not (isinstance(data, dict) and "providers" in data)

In `write_config` (`@symbol write_config`) die zwei Zeilen `models = …` / `body = …` ersetzen; Docstring „Nothing but
`provider` blocks“ → „Nothing but `providers` blocks, opencode 2's shape“:

    models = {
        row["model"]: {PROVIDER_SLOT: {"provider": json.loads(row["provider_json"])}} for row in rows
    }
    body = {"providers": {"openrouter": {"models": models}}}

In `refresh` (`@symbol refresh`) die beiden frühen Rückgaben ersetzen:

    if reason == "unchanged":
        if _stale_file(consumer):
            write_config(consumer, store.consumer_rows(con, consumer))
        return reason

und

    if reason == "repriced":
        # the order stands: no load row -- but a v1 or missing file is brought along
        if _stale_file(consumer):
            write_config(consumer, store.consumer_rows(con, consumer))
        return reason

Im Docstring von `refresh` den Satz „Else `unchanged`, and nothing is written.“ ergänzen um: „A role's
`<role>.json` that is missing or not in opencode 2's shape is rewritten under `unchanged` and `repriced` too,
with the reason kept.“

Run: `uv run pytest -q tests/providers/test_refresh.py` — Expected: PASS.

### Step 3 — M6

§7 M6 „keine Abweichung“: Schritt entfällt, `lean_herdr/adapters/opencode.py` und `tests/test_opencode.py` bleiben
unberührt; dass die Commit-Zeile sie nennt, schadet nicht (`git add` einer unveränderten, versionierten Datei
staget nichts).

Sonst je Abweichung: zuerst ein Test in `tests/test_opencode.py` gegen den `StubServer` (`@search StubServer
tests/test_opencode.py`), der die gemessene 2.1.3-Form liefert und das bestehende Verhalten der betroffenen
`Server`-Methode erwartet (rot), dann die Anpassung in der Methode (`ctx_refactor action=replace_symbol_body`),
grün. Die 2.0.6-Form muss nicht weiter tragen (Nicht-Ziel).

Run: Produktions-LOC-Block aus dem Meta-Kopf — Expected: `providers/rank` und `adapters/opencode` je ≤ 800.

@call verify("lean_herdr/providers/rank.py")
@call bar("lean_herdr/providers/rank.py tests/providers/test_refresh.py")
@call commit("lean_herdr/providers/rank.py tests/providers/test_refresh.py lean_herdr/adapters/opencode.py tests/test_opencode.py", "feat(providers): write the provider file in opencode's v2 format")
@phase-end

@phase "task-5"
@call route(implement, config, "lean_herdr/workspace/checkcmd.py tests/test_checkcmd.py")
## Task 5: `workspace check` — vier Warnungen, Generator je Projekt (V7, Spec §5)

**Files:** Modify `lean_herdr/workspace/checkcmd.py`, `tests/test_checkcmd.py`.

**Consumes:** `lean_herdr.settings.OPENCODE_V1`, `OPENCODE_CONFIG`, `load_jsonc` (Task 2).

**Produces:** in `checkcmd`: `OPENCODE_MIN = (2, 1, 3)`, `RUNTIMES = ("claude", "opencode")`,
`_check_opencode_version(runner) -> str | None`, `_check_integrations(runner, data) -> list[str]`,
`_check_opencode_format(root) -> str | None`; `_check_generator` liest `user.config.projects[<project.identifier>]` zuerst.

### Step 1 — Tests (rot)

`tests/test_checkcmd.py`: in den Import aus `lean_herdr.workspace.checkcmd` `_check_integrations`,
`_check_opencode_format`, `_check_opencode_version` aufnehmen; `from lean_herdr.settings import OPENCODE_V1` ergänzen.

`wt_show` erweitern (Signatur `wt_show(user=None, system=None, identifier=None)`), vor dem `return`:

    if identifier is not None:
        shown["project"] = {"identifier": identifier, "exists": True, "path": "/repo/.config/wt.toml"}

Hinter `test_an_unreadable_wt_answer_is_no_green_verdict` neu:

    REPO_ID = "github.com/x/repo"


    @pytest.mark.parametrize(
        ("user", "warned"),
        [
            pytest.param({"projects": {REPO_ID: generation("lean-herdr llm generate")}}, False, id="this project"),
            pytest.param({"projects": {"github.com/x/other": generation("lean-herdr llm generate")}}, True, id="another project"),
            pytest.param({"projects": {"github.com/x/*": generation("lean-herdr llm generate")}}, True, id="a wildcard key"),
            pytest.param(
                {**generation("/old/herdr-llm generate"), "projects": {REPO_ID: generation("lean-herdr llm generate")}},
                False,
                id="the project before the top level",
            ),
        ],
    )
    def test_a_generator_scoped_to_this_project_counts(monkeypatch, tmp_path, user, warned):
        monkeypatch.setattr("shutil.which", which_stub(True))
        reply = wt_show(user, identifier=REPO_ID)
        line = _check_generator(tmp_path, FakeProc(replies={("config", "show"): reply}))
        assert (line is not None) is warned, line


    def test_a_missing_generator_names_both_places(monkeypatch, tmp_path):
        monkeypatch.setattr("shutil.which", which_stub(True))
        reply = wt_show(identifier=REPO_ID)
        line = _check_generator(tmp_path, FakeProc(replies={("config", "show"): reply}))
        assert line is not None
        assert "[commit.generation]" in line and f'[projects."{REPO_ID}".commit.generation]' in line


    HERDR_STATUS = (
        "pi: not installed (/home/x/.pi/agent/extensions/herdr-agent-state.ts)\n"
        "claude: current (v11) (/home/x/.claude/hooks/herdr-agent-state.sh)\n"
        "opencode: current (v13) (/home/x/.config/opencode/plugins/herdr-agent-state.js)\n"
        "letta (experimental): not installed (/home/x/.letta/hooks/herdr-agent-session.sh)\n"
    )


    @pytest.mark.parametrize(
        ("reply", "line"),
        [
            pytest.param("opencode v2.0.6\n", "opencode 2.0.6 is older than 2.1.3, the version lean-herdr is measured against", id="old"),
            pytest.param("opencode v2.1.3\n", None, id="measured"),
            pytest.param("opencode v2.2.0\n", None, id="newer"),
            pytest.param("", None, id="no answer"),
        ],
    )
    def test_an_opencode_older_than_measured_is_named(monkeypatch, reply, line):
        monkeypatch.setattr("shutil.which", which_stub(True))
        assert _check_opencode_version(FakeProc(replies={("--version",): reply})) == line


    def test_without_opencode_there_is_no_version_line(monkeypatch):
        monkeypatch.setattr("shutil.which", which_stub(False))
        assert _check_opencode_version(FakeProc(default="opencode v1.0.0")) is None


    @pytest.mark.parametrize(
        ("status", "data", "lines"),
        [
            pytest.param(HERDR_STATUS, {}, [], id="current"),
            pytest.param(
                HERDR_STATUS.replace("opencode: current (v13)", "opencode: outdated (v10 < v13)"),
                {},
                ["herdr's opencode integration is outdated (v10 < v13) -- run: herdr integration install opencode"],
                id="outdated",
            ),
            pytest.param(
                HERDR_STATUS.replace("claude: current (v11)", "claude: not installed"),
                {},
                [],
                id="missing but no role on it",
            ),
            pytest.param(
                HERDR_STATUS.replace("claude: current (v11)", "claude: not installed"),
                {"roles": {"builder": {"kind": "claude"}}},
                ["herdr's claude integration is not installed -- run: herdr integration install claude"],
                id="missing and a role on it",
            ),
        ],
    )
    def test_herdrs_integrations_are_named(monkeypatch, status, data, lines):
        monkeypatch.setattr("shutil.which", which_stub(True))
        proc = FakeProc(replies={("integration", "status"): status})
        assert _check_integrations(proc, data) == lines


    def test_without_herdr_there_is_no_integration_line(monkeypatch):
        monkeypatch.setattr("shutil.which", which_stub(False))
        assert _check_integrations(FakeProc(default="claude: outdated (v1 < v11)"), {}) == []


    @pytest.mark.parametrize(
        ("text", "line"),
        [
            pytest.param('{"agent": {"orchestrator": {}}}\n', OPENCODE_V1, id="v1"),
            pytest.param('{"agents": {"orchestrator": {}}}\n', None, id="v2"),
            pytest.param('{"agent": {\n', None, id="broken: missing_agent_config's line"),
        ],
    )
    def test_an_opencode_config_in_the_v1_format_is_named(tmp_path, text, line):
        (tmp_path / "opencode.jsonc").write_text(text, encoding="utf-8")
        assert _check_opencode_format(tmp_path) == line


    def test_without_an_opencode_config_there_is_no_format_line(tmp_path):
        assert _check_opencode_format(tmp_path) is None

`healthy_machine()` um zwei Antworten ergänzen (der gesunde Fall bleibt ohne neue Warnung):

    ("--version",): "opencode v2.1.3\n",
    ("integration", "status"): HERDR_STATUS,

(`HERDR_STATUS` steht dann vor `healthy_machine`; die Definition dorthin ziehen.)

Run: `uv run pytest -q tests/test_checkcmd.py` — Expected: FAIL (`ImportError`).

### Step 2 — `checkcmd.py`

Imports: aus `lean_herdr.settings` zusätzlich `OPENCODE_CONFIG`, `OPENCODE_V1`, `load_jsonc`.

Hinter `GENERATOR = (...)`:

    #: The opencode lean-herdr is measured against (spec opencode-v2). Older ones get a line.
    OPENCODE_MIN = (2, 1, 3)

    #: `opencode --version` answers `opencode v2.1.3`.
    _VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+)")

    #: The runtimes a role may run on -- each has an integration of the same name in herdr.
    RUNTIMES = ("claude", "opencode")

    #: One line of `herdr integration status` (herdr 0.9.5):
    #: `<name>[ (<note>)]: <state>[ (<detail>)] (<path>)` -- the detail starts with `v`.
    _INTEGRATION = re.compile(
        r"(?P<name>[\w-]+)(?: \([^)]*\))?: (?P<state>current|outdated|not installed)(?: \((?P<detail>v[^)]*)\))?"
    )

Hinter `_check_generator`:

    def _check_opencode_version(runner: Any) -> str | None:
        """`opencode --version` below OPENCODE_MIN. No opencode, or no version in its answer: no line."""
        found = _VERSION.search(_read(runner, "opencode", "--version") or "")
        if found is None or tuple(int(part) for part in found.groups()) >= OPENCODE_MIN:
            return None
        return f"opencode {found.group(0)} is older than 2.1.3, the version lean-herdr is measured against"


    def _check_integrations(runner: Any, data: dict[str, Any]) -> list[str]:
        """herdr's integration per runtime: outdated always named, missing where a role runs on it.

        `data` is config.toml already read and valid, `{}` otherwise. No herdr: no line.
        """
        states: dict[str, tuple[str, str]] = {}
        for line in (_read(runner, "herdr", "integration", "status") or "").splitlines():
            hit = _INTEGRATION.match(line.strip())
            if hit:
                states[hit["name"]] = (hit["state"], hit["detail"] or "")
        used = {settings_for(role, data).kind for role in (*ROLES, *work_roles(data).values())}
        lines: list[str] = []
        for name in RUNTIMES:
            state, detail = states.get(name, ("", ""))
            if state == "outdated":
                lines.append(
                    f"herdr's {name} integration is outdated ({detail}) -- run: herdr integration install {name}"
                )
            elif state == "not installed" and name in used:
                lines.append(
                    f"herdr's {name} integration is not installed -- run: herdr integration install {name}"
                )
        return lines


    def _check_opencode_format(root: Path) -> str | None:
        """The project's opencode.jsonc still in opencode 1's shape. Absent or broken: other lines say so."""
        config = load_jsonc(root / OPENCODE_CONFIG)
        if config.found and not config.error and isinstance(config.data, dict) and "agent" in config.data:
            return OPENCODE_V1
        return None

`_check_generator` (`@symbol _check_generator`): Docstring ergänzen um „A command under
`projects."<project.identifier>"` of the user config counts first; a key with `*` is not evaluated.“ Den Block
von `command = ""` bis einschließlich der `if not command:`-Rückgabe ersetzen:

    identifier = _dig(shown, "project", "identifier")
    scoped = (
        _dig(shown, "user", "config", "projects", identifier, "commit", "generation", "command")
        if isinstance(identifier, str) and identifier
        else None
    )
    candidates = [
        scoped,
        *(_dig(shown, level, "config", "commit", "generation", "command") for level in ("user", "system")),
    ]
    command = next((found for found in candidates if isinstance(found, str) and found), "")
    if not command:
        project = identifier if isinstance(identifier, str) and identifier else "<identifier>"
        return (
            "worktrunk has no commit.generation.command -- commits fall back to file "
            "names. Add to ~/.config/worktrunk/config.toml: [commit.generation] "
            'command = "lean-herdr llm generate", or for this repository alone under '
            f'[projects."{project}".commit.generation]'
        )

`machine_report` (`@symbol machine_report`): in `checks` hinter `_check_generator(root, runner),` die Zeile
`_check_opencode_version(runner),`; im `if root is not None:`-Block hinter `_check_temp_leftovers(root),` die Zeile
`_check_opencode_format(root),`; vor `found.extend(model_warnings(data))` die Zeile
`found.extend(_check_integrations(runner, data))`.

Run: `uv run pytest -q tests/test_checkcmd.py tests/test_initcmd.py` — Expected: PASS.

Run: Produktions-LOC-Block aus dem Meta-Kopf — Expected: `workspace/checkcmd` ≤ 800 (Spec erwartet ~700). Über 800:
die drei neuen Prüfungen samt Konstanten nach `lean_herdr/workspace/opencodecheck.py` verschieben (`_read` dort als
Parameter `read: Callable[..., str | None]` hereinreichen, kein Import aus `checkcmd`), Datei in Route und Commit
ergänzen, Zahl im Bericht nennen.

@call verify("lean_herdr/workspace/checkcmd.py")
@call bar("lean_herdr/workspace/checkcmd.py tests/test_checkcmd.py")
@call commit("lean_herdr/workspace/checkcmd.py tests/test_checkcmd.py", "feat(check): warn about old opencode, herdr integrations, v1 config")
@phase-end

@phase "task-6"
@call route(implement, config, "lean_herdr/templates/config.toml tests/test_settings.py README.md INSTALL.md tests/test_config_files.py")
## Task 6: Template `config.toml` (V8), `README.md`, `INSTALL.md` (Spec §9)

**Files:** Modify `lean_herdr/templates/config.toml`, `tests/test_settings.py`, `README.md`, `INSTALL.md`,
`tests/test_config_files.py`. Die Config-Kopie dieses Repos (`.lean-ctx/lean-herdr/config.toml`) bleibt
unberührt (Betreiber-Änderung, Global Constraints) — deshalb kein `@call copies()` in dieser Task.

### Step 1 — Tests (rot)

`tests/test_settings.py`: `test_the_template_suggests_mimo_pro_for_the_orchestrator_and_the_reviewer_alone` ersetzen:

    def test_the_template_suggests_one_model_per_role():
        """Commented out: without a config every role keeps the server's default (spec B 10, opencode-v2 V8)."""
        template = Path(__file__).resolve().parents[1] / "lean_herdr" / "templates" / "config.toml"
        blocks = template.read_text(encoding="utf-8").split("\n\n")

        def suggested(line: str) -> list[str]:
            return sorted(block.splitlines()[0] for block in blocks if line in block)

        assert suggested('# model = "openrouter/xiaomi/mimo-v2.6-flash"') == ["# [roles.orchestrator]"]
        assert suggested('# model = "openrouter/xiaomi/mimo-v2.6-pro"') == ["# [roles.plan-reviewer]"]
        reviewer = next(block for block in blocks if block.startswith("# [roles.reviewer]"))
        assert '# kind  = "claude"' in reviewer and '# model = "opus"' in reviewer

`tests/test_config_files.py` `test_install_names_every_runtime_dependency`: in das Tupel `"`opencode` >= 2.1.3"` und
`"herdr integration install opencode"` aufnehmen. Neu:

    def test_readme_names_the_rights_under_opencode_and_the_upgrade():
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        for requirement in (
            "opencode 2.1.3",
            "external_directory",
            ".opencode/plugins/lean-ctx-policy/index.js",
            "lean-herdr workspace init --update",
            "herdr integration install opencode",
            "herdr integration install claude",
            "wt config plugins opencode install",
        ):
            assert requirement in text, f"README does not name {requirement!r}"
        assert ".opencode/plugins/lean-ctx-policy.js" not in text

Run: `uv run pytest -q tests/test_settings.py tests/test_config_files.py` — Expected: FAIL.

### Step 2 — `lean_herdr/templates/config.toml`

Die drei Blöcke ersetzen (verbatim):

    # [roles.orchestrator]
    # profile = "minimal"
    # kind  = "opencode"   # claude | opencode -- built-in for THIS role only
    # model = ""           # empty: the first session takes the server's default model;
    #                      # `dispatch orchestrator` still needs --model or this key
    # model = "openrouter/xiaomi/mimo-v2.6-flash"  # instead of "": suggested, see README

    # [roles.reviewer]
    # kind  = "claude"
    # model = "opus"       # a DIFFERENT model than the builder: different
    #                      # blind spots is the whole point of the second pass
    # shares_reviewed_model = false  # true: a role it reviews shares its model, meant

    # [roles.plan-reviewer]
    # kind  = "opencode"
    # model = ""           # a DIFFERENT model than the plan writer
    # model = "openrouter/xiaomi/mimo-v2.6-pro"  # instead of "": suggested, see README
    # shares_reviewed_model = false  # true: the plan writer shares its model, meant

Hat §7 eine **M9-Entscheidung** mit einem anderen Orchestrator-Modell, steht dieses statt `mimo-v2.6-flash` — im
Template, im Test und im README.

### Step 3 — `README.md`

1. Abschnitt `### A server in each opencode pane` (Zeile ~131): den ersten Satz beginnen mit
   „opencode 2's TUI (measured on opencode 2.1.3) is a client only: …“.
2. Direkt hinter dem Abschnitt (vor der nächsten `###`-Überschrift) neu:

       ### Rights under opencode

       Every opencode role in `opencode.jsonc` starts with `{"action": "*", "resource": "*", "effect": "deny"}`
       and grants behind it; the last matching rule wins, and a role's rules stand behind the global ones. So
       no `ask` reaches a worker pane -- not even a global `read: ask` of your own -- and a tool no rule grants
       fails as a tool error, never as a dialog nobody answers. `external_directory` is denied for every role,
       last. The policy plugin, `.opencode/plugins/lean-ctx-policy/index.js`, is the second net: it runs the
       same Python hooks as Claude Code before every tool, and turns any `ask` that still arrives into a
       `deny`. Without the plugin no dialog appears either; only the fine-grained policy and the observation
       for lean-ctx are missing.

       ### Upgrading to opencode 2.1.3

       Reinstall lean-herdr ([INSTALL.md](INSTALL.md#updating)), then in every project:

           lean-herdr workspace init --update

       It rewrites `opencode.jsonc` in the v2 format and replaces opencode 1's single-file policy plugin by
       `.opencode/plugins/lean-ctx-policy/index.js`; a copy you edited is reported and left alone. Once per machine:

           herdr integration install opencode
           herdr integration install claude
           wt config plugins opencode install

       `lean-herdr workspace check` names an opencode older than 2.1.3, an outdated herdr integration and an
       `opencode.jsonc` still in the v1 format.

3. Zeile ~428 und ~452: `.opencode/plugins/lean-ctx-policy.js` → `.opencode/plugins/lean-ctx-policy/index.js`.
4. Absatz ab „A tested pair on OpenRouter, as of 2026-09-24“ (Zeile ~682–687) ersetzen:

       A suggested set, as of 2026-10-24: `openrouter/xiaomi/mimo-v2.6-flash` for the orchestrator,
       `openrouter/xiaomi/mimo-v2.6-pro` for the plan reviewer, and the task reviewer on Claude Code with
       `opus` -- a different model than the builder on `sonnet`. `xiaomi/mimo-v2.6-flash` stays the built-in
       `[llm]` model. The template carries these lines commented out; no role has a built-in model. The one-task
       probe of plan opencode-v2 is what turns "suggested" into "tested".

### Step 4 — `INSTALL.md`

1. Tabellenzeile `opencode` (Zeile 22):
   `| `opencode` >= 2.1.3 | orchestrator and plan reviewer; every pane runs its own `opencode serve` (measured on 2.1.3); 1.x and 2.0.x are not supported | see the opencode project |`
2. Hinter der Tabelle neu:

       herdr ships an integration per agent runtime that reports `working`, `idle` and `blocked` for a pane --
       `dispatch --await` and the blocked-dialog escalation build on it. Keep both current after every herdr
       update:

           herdr integration install opencode
           herdr integration install claude

       `lean-herdr workspace check` warns about an outdated integration, and about a missing one for a runtime
       a role of the project runs on.

3. Absatz ab „worktrunk also knows `[projects."<id>"]` blocks“ (Zeile ~86–89) ersetzen:

       worktrunk also knows `[projects."<id>"]` blocks, and a `commit.generation.command` inside the one for
       this repository counts: `lean-herdr workspace check` reads it before the machine-wide line, so the
       generator can be scoped to one repository. A key with `*` is not evaluated. The machine-wide line works
       everywhere and stays the recommendation.

Run: `uv run pytest -q tests/test_settings.py tests/test_config_files.py` — Expected: PASS.

Run: Produktions-LOC-Block aus dem Meta-Kopf — Expected: jede Zahl ≤ 800; die Zahlen im Bericht nennen (Spec §10).

@call verify("lean_herdr/templates/config.toml README.md INSTALL.md")
@call bar("tests/test_settings.py tests/test_config_files.py")
@call commit("lean_herdr/templates/config.toml tests/test_settings.py README.md INSTALL.md tests/test_config_files.py", "docs: opencode 2.1.3 rights, upgrade steps and suggested role models")
@phase-end
