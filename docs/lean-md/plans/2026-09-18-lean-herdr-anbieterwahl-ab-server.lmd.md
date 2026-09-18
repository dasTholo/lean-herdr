@lean-md
consumer: ai
crp: compact

@var test_cmd default="uv run pytest -q" desc="project test runner command"
@var lint_cmd default="uv run ruff check ." desc="project lint gate"
@import .lean-ctx/lean-md/plan-recipes /

@define py_gate(paths)
<!-- Python pre-commit bar: ruff format on the paths, ruff check, ty check, full test suite -->
1. Run: `uv run ruff check --select I --fix {{ paths }}` — sortiert die Importe (I001).
2. Run: `uv run ruff format {{ paths }}`
3. Run: `uv run ruff check .` — Expected: keine Befunde.
4. Run: `uv run ty check` — Expected: keine Befunde.
5. Run: `uv run pytest -q` — Expected: PASS.
@define-end

@define copies()
<!-- Re-render this repo's checked-in copies and the template lock after a template change -->
1. Run: `uv run lean-herdr workspace init --update`
2. Expected: eine JSON-Zeile mit `"ok": true`; in `templates` steht kein Eintrag `edited`, `diverged`
   oder `unknown`. Sonst: den Eintrag im Bericht nennen und mit BLOCKED enden — eine Handänderung
   an einer Kopie wird nicht überschrieben.
3. Run: `uv run pytest -q tests/test_templates.py` — Expected: PASS.
@define-end

@define loc(names)
<!-- Measure production LOC (physical minus blank, comment and docstring lines) of lean_herdr modules -->
Run (der Block steht ohne Einrückung, so wie er in die Shell geht):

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
    for name in "{{ names }}".split():
        print(name, prod_loc(f"lean_herdr/{name}.py"))
    EOF

Expected: jede Zahl ≤ 800; die Zahlen im Bericht nennen.
@define-end

# lean-herdr Anbieterwahl, Plan AB: ein opencode-Server je Pane

Spec: `docs/specs/2026-09-15-lean-herdr-anbieterwahl-design.md` v1.2 (§1.1–§1.3, §2.2, §2.5, §4, §5,
§8–§10, §12–§14). Index: `docs/lean-md/plans/2026-09-18-lean-herdr-anbieterwahl.lmd.md` — dessen
Abschnitt „Übergabe AB → C“ ist der Vertrag dieses Plans: Namen, Signaturen und Semantik genau so.
Render je Task: `lean-md render docs/lean-md/plans/2026-09-18-lean-herdr-anbieterwahl-ab-server.lmd.md --phase task-N`.

**Hinweis an den Controller:** Task 1 (Messungen) und Task 8 (Abnahme) brauchen eine laufende
Herdr-Sitzung, opencode und für Task 8 den Betreiber (Modelle je Rolle). Sie führt der Controller selbst
aus, nicht ein Implementer-Subagent.

## Goal

Jeder opencode-Pane, den lean-herdr startet, bekommt einen eigenen Server: ein zufälliges Passwort je Pane
in einer 0600-Datei unter `<lean-ctx data dir>/lean-herdr/opencode/`, einen freien Port je Start und einen
Startweg (`opencode.start`) für `dispatch`, `workspace up` und den Tastendruck, der den Server nach dem
Start fragt und bei Schweigen einmal auf neuem Port nachstartet. Über den Server gehen `/clear`
(`session_new`), die Klingel von `--await`, der Blick in die Session nach abgelaufener Frist und der Inject
des Plugins. Ohne Server gilt überall der heutige Weg.

- **Task 1** — Messungen M1 (LOC-Ausgangsstand), M2 (Importzeit-Ausgangsstand), M5, M4, M9, M12; vor jedem Code.
- **Task 2** — `lean_herdr/opencode.py`: Dateien, `Launch`, `prepare`, `Server`, `verify`; Test-Datenverzeichnis suite-weit.
- **Task 3** — `opencode.server_for` und die Einzeiler `clear`, `prompt_or_type`, `last_error`.
- **Task 4** — `herdr.free_pane` öffentlich; `opencode.start` mit zweitem Versuch.
- **Task 5** — `dispatch`: Start über `opencode.start`, `/clear`, Klingel und Fehlersuche über den Server.
- **Task 6** — `workspace.start_orchestrator` und `handlers` (Tastendruck, Inject).
- **Task 7** — README, INSTALL, Abschlussmessung LOC und Importe.
- **Task 8** — Abnahme in einem Wegwerf-Repository.

## Architecture

```
lean_herdr/opencode.py     neu: SESSION_NEW, CONFIG_ENV, PASSWORD_ENV, USER, CALL_TIMEOUT_S, files_dir,
                           ensure_files_dir, config_path, secret_path, Launch, NO_SERVER, prepare, Server,
                           verify (Task 2); server_for, clear, prompt_or_type, last_error (Task 3);
                           start (Task 4)
lean_herdr/herdr.py        ~ _free_pane -> free_pane (Task 4)
lean_herdr/dispatch.py     ~ dispatch(): prepare, pane_run(setup), opencode.start, opencode.clear;
                           await_task(): prompt_or_type, last_error (Task 5)
lean_herdr/workspace.py    ~ start_orchestrator(): prepare, pane_run(setup), opencode.start (Task 6)
lean_herdr/handlers.py     ~ handle_inject(): prompt_or_type (Task 6)
tests/conftest.py          + no_user_lean_ctx_data (Task 2)
tests/doubles.py           + StubServer, serve (Task 3)
tests/test_opencode.py     neu (Tasks 2-4)
tests: test_herdr (Task 4); test_dispatch, test_dispatch_await (Task 5); test_workspace, test_handlers (Task 6)
README.md, INSTALL.md (Task 7)
```

Jeder Start eines Panes — opencode wie claude — läuft danach über `opencode.start`; ein claude-Pane
bekommt `opencode.NO_SERVER` (`port == 0`: kein `verify`, Antwort von `start_agent` unverändert).
`dispatch.py` und `workspace.py` importieren `start_agent` nicht mehr.

Wiederverwendet: `herdr.start_agent`, `Herdr.pane_run`/`pane_process_info`/`agent_list`/`agent_prompt`,
`export.find_error`/`session_error`/`session_id_from_agent_list`, `orderlog.lean_ctx_data_dir`,
`dialogs.blocked_dialog`, `tests/doubles.py` (`FakeProc`, `Completed`, `Clock`, `which_stub`,
`agent_started`).

## Global Constraints

- Task 1 läuft vor jedem Code. Erreicht in M4 das Passwort opencode nicht (kein `200`) oder steht es in
  `argv` oder im Scrollback: BLOCKED. Beendet in M12 weder `ctrl-c` noch `SIGTERM` die hängende Instanz:
  BLOCKED.
- Die Übergabe AB → C des Index gilt wörtlich: `free_pane`, `SESSION_NEW`, `CONFIG_ENV`, `PASSWORD_ENV`,
  `USER`, `CALL_TIMEOUT_S`, `files_dir`, `ensure_files_dir`, `config_path`, `secret_path`, `Launch`,
  `prepare`, `verify`, `start`, `Server` (`health`, `execute`, `prompt`, `messages`, `dispose`),
  `server_for`, `clear`, `prompt_or_type`, `last_error` — Namen, Signaturen, Semantik. In `dispatch()` steht
  danach wörtlich `launch = opencode.prepare(name, opencode.config_path(req.role))`, in
  `start_orchestrator()` `launch = opencode.prepare(ORCHESTRATOR_AGENT, opencode.config_path("orchestrator"))`
  — Plan C ersetzt genau diese Zeilen.
- Geheimnisse (D11, §13): das Passwort steht nie in `argv`, nie im Scrollback, nie im `env` von
  `create_workspace` oder `pane_split`. Es erreicht die Shell nur über `pane_run(launch.setup)`, und
  `setup` nennt den Pfad, nie den Wert. Datei 0600, Verzeichnis 0700.
- Ein Startweg (D11): `dispatch()`, `start_orchestrator()` (damit `workspace up` und `handle_bootstrap`)
  starten jeden Agent über `opencode.start`.
- Ohne Server gilt der heutige Weg (D12, §5): `server_for` gibt `None` oder eine Methode `False`/`None` →
  Tastendruck über `agent_prompt(…, wait=False)` bzw. `export.session_error`. `"appended"` bekommt keinen
  Fallback. `kind = "claude"` fragt `server_for` nie; `kind = None` (Inject) lässt `server_for` entscheiden.
- `opencode_no_server` ist nur nach dem zweiten Versuch fatal (`dispatch`, `workspace up`: `ok: false`);
  der Tastendruck versucht einmal und meldet es als Notification (D16, §8).
- Blockade (D27): ein blockierter Agent bekommt weder den Server- noch den Tastendruck-Weg; die
  Blockade-Prüfung bleibt vor `clear` und in jeder Runde von `await_task` vor der Klingel; `start` fragt
  `blocked` vor `free_pane`.
- `lean_herdr/opencode.py` importiert nur stdlib, `herdr`, `export` und `orderlog`, nie
  `lean_herdr.providers` (D26). `handlers` importiert `opencode` nur im Aufruf.
- `dispatch.py` höchstens 672 Produktions-LOC nach Task 5 und am Ende (Index, Budget); `opencode.py`
  höchstens 600.
- Tests rufen weder echtes opencode noch Herdr noch das Netz; der Client-Test spricht nur mit einem
  `http.server` auf 127.0.0.1 im Test-Thread. Kein Test schreibt ins echte lean-ctx-Datenverzeichnis
  (`tests/conftest.py`, Task 2). Ausnahmen: Task 1 und Task 8.
- Reihenfolge: Task 1 → 2 → 3 → 4 → 5 → 6 → 7 → 8.
- Nicht-Ziele (§12, §15): keine Anbieterwahl, keine `load_log`-Zeile, keine Datenbank (Plan C/D); kein
  Schreiben in `opencode.db`, kein `PATCH /config`; kein automatischer Neustart von Agents; keine weiteren
  Herdr-Wege über den Server (Status, Abbruch); keine Aufräumung von `.secret`-Dateien (Plan D).

@phase "task-1"
## Task 1: Messungen M1, M2, M5, M4, M9, M12

**Files:** keine im Repository. Wegwerf-Ort: `/tmp/lh-ab-probe`.

**Consumes:** eine laufende Herdr-Sitzung (`herdr workspace list` antwortet), `opencode`, `curl` und
`/usr/bin/python3` auf dem PATH. Existiert `/tmp/lh-ab-probe` schon: mit BLOCKED enden — nichts löschen, was
diese Task nicht angelegt hat. M9 kostet zwei kurze Modell-Aufrufe des opencode-Standardmodells. Die
Befehle lesen das Passwort immer aus der Datei (`$(cat …)`), nie aus der Kommandozeile eines anderen
Prozesses.

### Schritt 1 — M1, M2: Ausgangsstand

Run: `git rev-parse HEAD` — diesen Commit als BASE festhalten (Task 7 vergleicht gegen ihn).

@call loc("__init__ __main__ bus catalog checkcmd cli config dialogs digest dispatch export handlers herdr initcmd join leanctx llm openrouter ordercmd orderlog orders plan plancmd planrun report settings templating workspace worktree")

Expected zusätzlich: `dispatch 662`, Summe aller Zahlen 5624 (Spec §2.5). Weicht `dispatch` ab: das
Budget dieses Plans ist der gemessene Wert + 10 statt 672; die Abweichung in den Bericht.

Run (im Repository-Root): `PYTHONPATH=. /usr/bin/python3 -X importtime -c 'import lean_herdr.report' 2>&1 | grep -E '\| lean_herdr\.report$'`
— genau eine Zeile; ihren cumulative-Wert (µs, mittlere Spalte) im Bericht nennen. Das Paket `lean_herdr`
selbst steht eingerückt darunter und zählt schon mit.

Run: `PYTHONPATH=. /usr/bin/python3 -c 'import sys, lean_herdr.report; print(len(sys.modules))'` — die
Zahl im Bericht nennen.

### Schritt 2 — M5: opencode-Version

Run: `opencode --version` — Expected: `1.18.29`.

Weicht sie ab, zusätzlich zu Schritt 3–5 messen und im Bericht nennen (Spec §2.2, §2.4):

    /usr/bin/python3 - <<'EOF'
    import json, sqlite3
    from pathlib import Path
    db = Path.home() / ".local/share/opencode/opencode.db"
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    for table in ("session", "message", "part"):
        print(table, [row[1] for row in con.execute(f"PRAGMA table_info({table})")])
    print("session.model", con.execute("SELECT model FROM session ORDER BY time_updated DESC LIMIT 1").fetchone())
    for kind in ("step-finish", "text", "reasoning"):
        row = con.execute(
            "SELECT data FROM part WHERE json_extract(data, '$.type') = ? ORDER BY time_created DESC LIMIT 1",
            (kind,),
        ).fetchone()
        data = json.loads(row[0]) if row else {}
        print(kind, sorted(data), data.get("tokens"), data.get("time"))
    EOF

Scheitert das Skript an einer fehlenden Tabelle oder Spalte, ist das schon der Befund: die ausgegebenen
Spaltenlisten in den Bericht, dann BLOCKED.

Expected: `session.model` ist JSON mit `id` und `providerID`; `step-finish` trägt `tokens` (mit `input`,
`output`, `reasoning`, `cache`), `text` und `reasoning` tragen `time` mit `start`/`end`. Weicht eine Form
ab oder verhält sich in Schritt 3–5 etwas anders als in §2.2 beschrieben: mit BLOCKED enden und die
Abweichung nennen — Plan C und D lesen genau diese Felder.

### Schritt 3 — M4: Passwort über `pane_run`

1. Run: `mkdir -m 700 /tmp/lh-ab-probe /tmp/lh-ab-probe/bin`
2. Run: `/usr/bin/python3 -c 'import secrets; print(secrets.token_urlsafe(24))' > /tmp/lh-ab-probe/probe.secret && chmod 600 /tmp/lh-ab-probe/probe.secret`
3. Run: `/usr/bin/python3 -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])'`
   — die Zahl ist PORT.
4. Run: `herdr pane split --current --direction right --cwd /tmp/lh-ab-probe --no-focus` — aus
   `result.pane.pane_id` die Pane-ID P ablesen.
5. Run: `herdr pane run P 'export PATH=/tmp/lh-ab-probe/bin:"$PATH"'` — die Zeile, die TP2 tippt.
6. Run: `herdr pane run P 'export OPENCODE_SERVER_PASSWORD="$(cat /tmp/lh-ab-probe/probe.secret)"'`
7. Run: `herdr agent start abprobe --kind opencode --pane P --timeout 30000 -- --port PORT` — Expected:
   Exit 0, `agent_started`.
8. Run: `curl -s -o /dev/null -w '%{http_code}\n' -u "opencode:$(cat /tmp/lh-ab-probe/probe.secret)" http://127.0.0.1:PORT/global/health`
   — Expected: `200`. Dasselbe ohne `-u …` — Expected: `401`. Mit `-u opencode:wrong` — Expected: `401`.
9. Run: `herdr agent read abprobe --source recent --lines 2000 | grep -cF "$(cat /tmp/lh-ab-probe/probe.secret)"`
   — Expected: `0`.
10. Run: `herdr pane process-info --pane P` — Expected: unter `result.process_info.foreground_processes`
    ein Eintrag, dessen `argv` die Elemente `"--port"` und `"PORT"` hintereinander trägt (die Form, die
    `server_for` liest); das Passwort steht nirgends in der Ausgabe
    (`herdr pane process-info --pane P | grep -cF "$(cat /tmp/lh-ab-probe/probe.secret)"` → `0`).

### Schritt 4 — M9: `agent_session` nach `session_new` über den Server

Am Agent `abprobe` aus Schritt 3.

1. Run: `curl -s -u "opencode:$(cat /tmp/lh-ab-probe/probe.secret)" -H 'Content-Type: application/json' -d '{"text":"Reply with the single word: ok"}' http://127.0.0.1:PORT/tui/append-prompt`
   — Expected: `true`.
2. Run: `curl -s -u "opencode:$(cat /tmp/lh-ab-probe/probe.secret)" -X POST http://127.0.0.1:PORT/tui/submit-prompt`
   (ohne Body) — Expected: `true`. Antwortet der Server anders (etwa HTTP 400): denselben Aufruf mit
   `-H 'Content-Type: application/json' -d '{}'` wiederholen und festhalten, dass `submit-prompt` einen
   Body braucht (Task 2 hat dafür einen bedingten Schritt).
3. Warten, bis `herdr agent list` für `abprobe` `agent_status` `idle` meldet; `agent_session` als S1
   festhalten.
4. Run: `curl -s -u "opencode:$(cat /tmp/lh-ab-probe/probe.secret)" -H 'Content-Type: application/json' -d '{"command":"session_new"}' http://127.0.0.1:PORT/tui/execute-command`
   — Expected: `true`. Danach `herdr agent list`: `agent_session` als S1b festhalten.
5. Schritt 1 und 2 mit dem Text `Reply with the single word: two` wiederholen, auf `idle` warten,
   `agent_session` als S2 festhalten.
6. Run: `curl -s -u "opencode:$(cat /tmp/lh-ab-probe/probe.secret)" http://127.0.0.1:PORT/session/S2/message | grep -c 'single word: two'`
   — Expected: ≥ 1.

Expected: S2 ≠ S1, und S2 ist die Session des zweiten Prompts. Im Bericht: ob S1b schon ≠ S1 war (die
Session wechselt bei `session_new`) oder = S1 (sie wechselt erst mit dem nächsten Prompt, wie beim
getippten `/clear`). Beides ist zulässig; Plan D bindet die Session am Ende von `await_task` und vor jedem
`session_new` und braucht dieses Ergebnis. S2 = S1: BLOCKED.

### Schritt 5 — M12: `free_pane` gegen die Instanz am belegten Port

1. PORT2 wie in Schritt 3.3 bestimmen.
2. Run: `herdr pane split --current --direction right --cwd /tmp/lh-ab-probe --no-focus` → Pane Q;
   Run: `herdr pane run Q '/usr/bin/python3 -m http.server PORT2 --bind 127.0.0.1'` — hält PORT2 belegt.
3. Run: `herdr pane split --current --direction right --cwd /tmp/lh-ab-probe --no-focus` → Pane R;
   Schritt 3.6 in R wiederholen; Run: `herdr agent start abhang --kind opencode --pane R --timeout 30000 -- --port PORT2`.
   Expected (Spec §2.2): Exit 0, Herdr meldet `abhang` `idle`; `curl -s -o /dev/null -w '%{http_code}\n' -u "opencode:$(cat /tmp/lh-ab-probe/probe.secret)" http://127.0.0.1:PORT2/global/health`
   → nicht `200` (es antwortet `http.server`).
4. So wie `herdr.free_pane` es tut: Run: `herdr pane send-keys R ctrl-c`, 3 s warten, Run:
   `herdr pane send-keys R ctrl-c`, 3 s warten.
5. Run: `herdr agent list` und `herdr pane process-info --pane R`.

Ergebnis „ja“: `abhang` steht nicht mehr in `agent list`, und kein Eintrag unter `foreground_processes`
von R trägt `--port PORT2`. Ergebnis „nein“: sonst. Bei „nein“ zusätzlich: die `pid` des Eintrags mit
`--port PORT2` ablesen, Run: `kill -TERM <pid>`, 3 s warten, Schritt 5.5 wiederholen — Expected: jetzt kein
Eintrag mehr mit `--port PORT2`. Wirkt auch `SIGTERM` nicht: BLOCKED.

### Schritt 6 — Festhalten und Aufräumen

1. Run: `herdr pane close --help` — die Syntax ablesen, dann die Panes P, Q und R damit schließen
   (in Q beendet das den `http.server`).
2. Run: `/usr/bin/python3 -c 'import shutil; shutil.rmtree("/tmp/lh-ab-probe")'`

Die gemessenen Werte in den folgenden Text setzen, wo sie vom Erwarteten abweichen:

@call remember_decision("lean-herdr AB measurements: BASE is the commit recorded in Task 1; dispatch.py 662 production LOC at BASE; opencode 1.18.29. M4: the password typed into the pane via pane run export OPENCODE_SERVER_PASSWORD from a 0600 file reaches opencode (health 200, 401 without or with a wrong password) and appears neither in the scrollback nor in process-info; process-info lists --port N as two argv elements under result.process_info.foreground_processes. M9: POST /tui/submit-prompt without a body answers true; agent_session changes after session_new plus the next prompt, like after a typed /clear, and then names the session of that prompt. M12: two ctrl-c end an opencode instance hung on a taken port (answer yes; if no, SIGTERM to its pid does and Task 4 adds the SIGTERM step).")
@phase-end

@phase "task-2"
## Task 2: `opencode.py` — Dateien, `Launch`, `prepare`, `Server`, `verify`

**Files:** Create `lean_herdr/opencode.py`, `tests/test_opencode.py`. Modify `tests/conftest.py`.

**Consumes:** Task 1 (M4, M9: Basic-Auth als `opencode`, die vier Endpunkte, `submit-prompt` ohne Body).

**Interfaces — Produces** (Index, Übergabe AB → C):
- `SESSION_NEW = "session_new"`, `CONFIG_ENV = "OPENCODE_CONFIG"`, `PASSWORD_ENV = "OPENCODE_SERVER_PASSWORD"`,
  `USER = "opencode"`, `CALL_TIMEOUT_S = 5.0`
- `files_dir() -> Path`, `ensure_files_dir() -> Path`, `config_path(role: str) -> Path`, `secret_path(agent: str) -> Path`
- `@dataclass(frozen=True) class Launch: env: dict[str, str]; setup: str; args: list[str]; port: int; secret: str`
- `NO_SERVER: Launch` — `Launch(env={}, setup="", args=[], port=0, secret="")`, für claude-Panes (zusätzlich zum Index)
- `prepare(agent: str, config: Path) -> Launch` — wirft nie
- `class Server` mit `__init__(self, port: int, secret: str, *, timeout_s: float = CALL_TIMEOUT_S)`,
  `health() -> bool`, `execute(command: str) -> bool`, `prompt(text: str) -> str | None`,
  `messages(session_id: str) -> list[dict[str, Any]] | None`, `dispose() -> bool`; Attribute `port`, `secret`
- `verify(port: int, secret: str, timeout_s: float, *, sleep=time.sleep, now=time.monotonic) -> bool`

### Schritt 1 — ein Datenverzeichnis je Test, suite-weit

`tests/conftest.py`, hinter der Fixture `no_user_claude_state` anhängen:

    @pytest.fixture(autouse=True)
    def no_user_lean_ctx_data(monkeypatch, tmp_path_factory):
        """`opencode.prepare` writes a password file under the lean-ctx data directory.

        Never this machine's own in here: every test starts with an empty
        LEAN_CTX_DATA_DIR, so no test leaves a secret, an order log or a registry
        lookup behind in the operator's install. A test that sets the variable itself
        overrides this one; a test that deletes it gets the XDG fallback it asked for.
        """
        monkeypatch.setenv("LEAN_CTX_DATA_DIR", str(tmp_path_factory.mktemp("lean-ctx-data")))

Run: `uv run pytest -q` — Expected: PASS (nichts hing am echten Datenverzeichnis).

### Schritt 2 — Tests zuerst

`tests/test_opencode.py` anlegen:

    """opencode's server per pane: files, password, port, client and verify -- against a local http.server."""

    import base64
    import http.server
    import json
    import shlex
    import socket
    import subprocess
    import sys
    import threading
    import time
    from collections.abc import Iterator
    from typing import Any, cast

    import pytest

    from lean_herdr.opencode import (
        CONFIG_ENV,
        NO_SERVER,
        PASSWORD_ENV,
        SESSION_NEW,
        VERIFY_INTERVAL_S,
        Launch,
        Server,
        config_path,
        ensure_files_dir,
        files_dir,
        prepare,
        secret_path,
        verify,
    )
    from tests.doubles import Clock

    SECRET = "s3cret-for-tests"

    #: What one route answers: (HTTP status, JSON body or None).
    Answer = tuple[int, Any]


    class FakeOpencode(http.server.ThreadingHTTPServer):
        """opencode's server as far as the client sees it: Basic-Auth, JSON, a table of routes.

        A route may hold a LIST of answers: one per request, the last one repeating.
        """

        def __init__(self) -> None:
            super().__init__(("127.0.0.1", 0), _Handler)
            token = base64.b64encode(f"opencode:{SECRET}".encode()).decode("ascii")
            self.expected = f"Basic {token}"
            self.routes: dict[tuple[str, str], Answer | list[Answer]] = {}
            self.seen: list[tuple[str, str, str | None, Any]] = []
            self.delay_s = 0.0

        @property
        def port(self) -> int:
            return int(self.server_address[1])

        def answer(self, method: str, path: str) -> Answer:
            route = self.routes.get((method, path), (404, None))
            if isinstance(route, list):
                return route.pop(0) if len(route) > 1 else route[0]
            return route


    class _Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self._serve()

        def do_POST(self) -> None:
            self._serve()

        def _serve(self) -> None:
            server = cast(FakeOpencode, self.server)
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b""
            auth = self.headers.get("Authorization")
            server.seen.append((self.command, self.path, auth, json.loads(raw) if raw else None))
            time.sleep(server.delay_s)
            if auth != server.expected:
                status, body = 401, {"error": "unauthorized"}
            else:
                status, body = server.answer(self.command, self.path)
            payload = b"" if body is None else json.dumps(body).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format: str, *args: Any) -> None:
            """No access log in the test output."""


    @pytest.fixture
    def fake() -> Iterator[FakeOpencode]:
        server = FakeOpencode()
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        yield server
        server.shutdown()
        server.server_close()


    def dead_port() -> int:
        """A port nothing listens on: bound, read, released."""
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            return int(probe.getsockname()[1])


    # -- files and prepare -------------------------------------------------------


    def test_the_files_live_under_the_lean_ctx_data_dir(tmp_path, monkeypatch):
        monkeypatch.setenv("LEAN_CTX_DATA_DIR", str(tmp_path / "data"))
        base = tmp_path / "data" / "lean-herdr" / "opencode"
        assert files_dir() == base
        assert config_path("builder") == base / "builder.json"
        assert secret_path("builder-feat-x") == base / "builder-feat-x.secret"
        assert not base.exists(), "resolving a path creates nothing"


    def test_the_files_dir_is_0700_even_when_it_existed():
        files_dir().mkdir(parents=True)
        files_dir().chmod(0o755)
        assert ensure_files_dir() == files_dir()
        assert files_dir().stat().st_mode & 0o777 == 0o700


    def test_prepare_draws_a_0600_password_and_a_free_port():
        config = config_path("builder")
        launch = prepare("builder", config)
        path = secret_path("builder")
        assert path.read_text(encoding="utf-8") == launch.secret
        assert len(launch.secret) >= 32
        assert path.stat().st_mode & 0o777 == 0o600
        assert files_dir().stat().st_mode & 0o777 == 0o700
        assert launch.env == {CONFIG_ENV: str(config)}
        assert launch.args == ["--port", str(launch.port)]
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", launch.port))  # still free: opencode takes it, not prepare


    def test_the_setup_line_names_the_file_never_the_password():
        launch = prepare("builder", config_path("builder"))
        quoted = shlex.quote(str(secret_path("builder")))
        assert launch.setup == f'export {PASSWORD_ENV}="$(cat {quoted})"'
        assert launch.secret not in launch.setup
        assert all(launch.secret not in value for value in launch.env.values())
        assert PASSWORD_ENV not in launch.env


    def test_the_setup_line_exports_the_password_in_a_posix_shell(tmp_path, monkeypatch):
        """A data dir with a space in it: the quoting holds in the shell the pane runs."""
        monkeypatch.setenv("LEAN_CTX_DATA_DIR", str(tmp_path / "lean ctx data"))
        launch = prepare("builder", config_path("builder"))
        shell = subprocess.run(
            ["sh", "-c", f'{launch.setup}; printf %s "${PASSWORD_ENV}"'],
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        )
        assert shell.stdout == launch.secret


    def test_every_prepare_draws_a_new_password_and_leaves_no_temp_file():
        first = prepare("builder", config_path("builder"))
        second = prepare("builder", config_path("builder"))
        assert first.secret != second.secret
        assert secret_path("builder").read_text(encoding="utf-8") == second.secret
        assert sorted(p.name for p in files_dir().iterdir()) == ["builder.secret"]


    def test_a_data_dir_that_refuses_starts_the_pane_without_a_server(tmp_path, monkeypatch):
        blocker = tmp_path / "not-a-directory"
        blocker.write_text("", encoding="utf-8")
        monkeypatch.setenv("LEAN_CTX_DATA_DIR", str(blocker))
        config = tmp_path / "builder.json"
        assert prepare("builder", config) == Launch(
            env={CONFIG_ENV: str(config)}, setup="", args=[], port=0, secret=""
        )


    def test_a_pane_without_a_server_of_ours_launches_with_nothing():
        assert NO_SERVER == Launch(env={}, setup="", args=[], port=0, secret="")


    # -- the client ----------------------------------------------------------------


    def test_session_new_is_the_measured_command_name():
        """The API answers `true` to any name, so only this pin keeps a typo from passing."""
        assert SESSION_NEW == "session_new"


    def test_health_needs_our_password(fake):
        fake.routes[("GET", "/global/health")] = (200, True)
        assert Server(fake.port, SECRET).health() is True
        assert Server(fake.port, "wrong").health() is False
        assert Server(fake.port, "").health() is False


    def test_every_call_is_basic_auth_as_opencode(fake):
        fake.routes[("GET", "/global/health")] = (200, True)
        Server(fake.port, SECRET).health()
        method, path, auth, _body = fake.seen[0]
        assert (method, path) == ("GET", "/global/health")
        assert auth is not None
        assert base64.b64decode(auth.removeprefix("Basic ")).decode() == f"opencode:{SECRET}"


    def test_execute_posts_the_command(fake):
        fake.routes[("POST", "/tui/execute-command")] = (200, True)
        assert Server(fake.port, SECRET).execute(SESSION_NEW) is True
        assert fake.seen[-1][3] == {"command": "session_new"}


    @pytest.mark.parametrize("answer", [(500, None), (200, False)], ids=["server error", "false"])
    def test_an_execute_that_was_not_taken_is_false(fake, answer):
        fake.routes[("POST", "/tui/execute-command")] = answer
        assert Server(fake.port, SECRET).execute(SESSION_NEW) is False


    def test_an_instance_with_another_password_takes_nothing(fake):
        fake.routes[("POST", "/tui/execute-command")] = (200, True)
        assert Server(fake.port, "not ours").execute(SESSION_NEW) is False


    def test_prompt_appends_then_submits(fake):
        fake.routes[("POST", "/tui/append-prompt")] = (200, True)
        fake.routes[("POST", "/tui/submit-prompt")] = (200, True)
        text = "Order o-1 is waiting for you\nsecond line"
        assert Server(fake.port, SECRET).prompt(text) == "sent"
        assert [(m, p) for m, p, _a, _b in fake.seen] == [
            ("POST", "/tui/append-prompt"),
            ("POST", "/tui/submit-prompt"),
        ]
        assert fake.seen[0][3] == {"text": text}, "a multi-line text arrives unchanged"


    def test_a_prompt_appended_but_not_submitted_says_so(fake):
        fake.routes[("POST", "/tui/append-prompt")] = (200, True)
        fake.routes[("POST", "/tui/submit-prompt")] = (500, None)
        assert Server(fake.port, SECRET).prompt("ring") == "appended"


    def test_a_prompt_that_was_not_appended_submits_nothing(fake):
        fake.routes[("POST", "/tui/append-prompt")] = (500, None)
        assert Server(fake.port, SECRET).prompt("ring") is None
        assert [p for _m, p, _a, _b in fake.seen] == ["/tui/append-prompt"]


    def test_messages_carry_the_error_shape_find_error_reads(fake):
        history = [
            {
                "info": {
                    "role": "assistant",
                    "error": {"name": "APIError", "data": {"message": "gone", "statusCode": 401}},
                }
            }
        ]
        fake.routes[("GET", "/session/ses_1/message")] = (200, history)
        assert Server(fake.port, SECRET).messages("ses_1") == history


    @pytest.mark.parametrize(
        "answer", [(404, None), (200, {"not": "a list"})], ids=["missing", "wrong shape"]
    )
    def test_messages_that_are_no_list_are_none(fake, answer):
        fake.routes[("GET", "/session/ses_1/message")] = answer
        assert Server(fake.port, SECRET).messages("ses_1") is None


    def test_dispose_posts_instance_dispose(fake):
        fake.routes[("POST", "/instance/dispose")] = (200, True)
        assert Server(fake.port, SECRET).dispose() is True
        fake.routes[("POST", "/instance/dispose")] = (500, None)
        assert Server(fake.port, SECRET).dispose() is False


    def test_a_dead_port_is_false_and_none_never_an_exception():
        server = Server(dead_port(), SECRET)
        assert server.health() is False
        assert server.execute(SESSION_NEW) is False
        assert server.prompt("ring") is None
        assert server.messages("ses_1") is None
        assert server.dispose() is False


    def test_a_server_that_does_not_answer_in_time_is_false(fake):
        fake.routes[("GET", "/global/health")] = (200, True)
        fake.delay_s = 1.0
        started = time.monotonic()
        assert Server(fake.port, SECRET, timeout_s=0.2).health() is False
        assert time.monotonic() - started < 1.0


    def test_a_proxy_in_the_environment_is_not_asked_for_a_local_port(fake, monkeypatch):
        fake.routes[("GET", "/global/health")] = (200, True)
        for name in ("http_proxy", "HTTP_PROXY", "all_proxy", "ALL_PROXY"):
            monkeypatch.setenv(name, f"http://127.0.0.1:{dead_port()}")
        monkeypatch.delenv("no_proxy", raising=False)
        monkeypatch.delenv("NO_PROXY", raising=False)
        assert Server(fake.port, SECRET).health() is True


    # -- verify ------------------------------------------------------------------


    def test_verify_asks_until_the_server_answers(fake):
        fake.routes[("GET", "/global/health")] = [(503, None), (503, None), (200, True)]
        clock = Clock()
        assert verify(fake.port, SECRET, 10.0, sleep=clock.sleep, now=clock.now) is True
        assert clock.t == pytest.approx(2 * VERIFY_INTERVAL_S)


    def test_verify_gives_up_at_its_deadline(fake):
        fake.routes[("GET", "/global/health")] = (503, None)
        clock = Clock()
        assert verify(fake.port, SECRET, 1.0, sleep=clock.sleep, now=clock.now) is False
        assert 1.0 <= clock.t <= 1.0 + VERIFY_INTERVAL_S


    @pytest.mark.parametrize(("status", "expected"), [(200, True), (503, False)])
    def test_verify_asks_once_even_without_budget(fake, status, expected):
        fake.routes[("GET", "/global/health")] = (status, None)
        clock = Clock()
        assert verify(fake.port, SECRET, -3.0, sleep=clock.sleep, now=clock.now) is expected
        assert len(fake.seen) == 1


    def test_verify_against_an_instance_with_another_password_is_false(fake):
        fake.routes[("GET", "/global/health")] = (200, True)
        clock = Clock()
        assert verify(fake.port, "not ours", 0.5, sleep=clock.sleep, now=clock.now) is False


    # -- imports -----------------------------------------------------------------


    def test_opencode_pulls_in_no_provider_choice():
        """D26: `lean_herdr.providers` imports this module, never the other way round.

        A subset, not an exact list: `orderlog` already brings `bus` along, and the
        adapter's own imports grow from task to task. What must never appear is
        anything outside the flat adapters -- `providers` above all.
        """
        code = (
            "import json, sys, lean_herdr.opencode; "
            "print(json.dumps(sorted(m for m in sys.modules if m.startswith('lean_herdr'))))"
        )
        proc = subprocess.run(
            [sys.executable, "-c", code], capture_output=True, text=True, timeout=60, check=True
        )
        loaded = set(json.loads(proc.stdout))
        assert not any(m.startswith("lean_herdr.providers") for m in loaded)
        assert loaded <= {
            "lean_herdr",
            "lean_herdr.bus",
            "lean_herdr.export",
            "lean_herdr.herdr",
            "lean_herdr.opencode",
            "lean_herdr.orderlog",
        }

Run: `uv run pytest -q tests/test_opencode.py` — Expected: FAIL (`ModuleNotFoundError: lean_herdr.opencode`).

### Schritt 3 — `lean_herdr/opencode.py`

    """opencode's own server, one per pane: a password per pane, a port per start.

    Every opencode pane lean-herdr starts -- a worker through `dispatch`, the
    orchestrator through `workspace up` or the keystroke -- gets a random password
    in `<agent>.secret` and a free port, and goes through `start`, which asks the
    server once the agent is up. Over that server go `/clear`, the bell, the look
    into a session and the digest injection; without one each takes the typed path
    through Herdr, or the read of `opencode.db`, exactly as before.

    The password never reaches `argv`, the scrollback or a workspace-wide
    environment: it lies in a 0600 file, and one line typed into the pane's shell
    exports it (`Launch.setup`). An adapter like `herdr.py`: no database, and it
    never imports `lean_herdr.providers` -- that package imports this one.
    """

    from __future__ import annotations

    import base64
    import contextlib
    import http.client
    import json
    import os
    import secrets
    import shlex
    import socket
    import tempfile
    import time
    import urllib.parse
    import urllib.request
    from collections.abc import Callable
    from dataclasses import dataclass
    from pathlib import Path
    from typing import Any

    from lean_herdr.orderlog import lean_ctx_data_dir

    #: The command behind `/clear` in opencode's TUI (measured on 1.18.29). The API
    #: answers `true` to ANY name, `does_not_exist` included -- so the value is
    #: pinned by a test, never trusted to a reply.
    SESSION_NEW = "session_new"

    CONFIG_ENV = "OPENCODE_CONFIG"
    PASSWORD_ENV = "OPENCODE_SERVER_PASSWORD"

    #: The Basic-Auth user opencode's server expects beside the password.
    USER = "opencode"

    HOST = "127.0.0.1"

    #: Per call. A local server answers in milliseconds; this bounds a hung one.
    CALL_TIMEOUT_S = 5.0

    #: `verify` asks this often, each question bounded by VERIFY_CALL_TIMEOUT_S.
    VERIFY_INTERVAL_S = 0.25
    VERIFY_CALL_TIMEOUT_S = 1.0

    #: `secrets.token_urlsafe(24)`: 32 characters, 192 bits.
    SECRET_BYTES = 24

    NO_SERVER_ERROR = "opencode_no_server"

    #: No proxy for 127.0.0.1: an `http_proxy` in the operator's shell would
    #: otherwise route a question about a local port through it.
    _OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


    def files_dir() -> Path:
        """`<lean-ctx data dir>/lean-herdr/opencode` -- resolved, never created here."""
        return lean_ctx_data_dir() / "lean-herdr" / "opencode"


    def ensure_files_dir() -> Path:
        """`files_dir()`, created if absent, and 0700 either way."""
        path = files_dir()
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        path.chmod(0o700)
        return path


    def config_path(role: str) -> Path:
        """The generated `OPENCODE_CONFIG` of a role. Absent until provider choice writes it."""
        return files_dir() / f"{role}.json"


    def secret_path(agent: str) -> Path:
        """The password file of one pane, named after the agent in it."""
        return files_dir() / f"{agent}.secret"


    @dataclass(frozen=True)
    class Launch:
        """What one start needs beyond the agent's own arguments.

        `env` goes to `pane_split` only, never to `create_workspace`; `setup` is
        typed into the pane's shell after the split and before the start; `args`
        go behind the agent's arguments. `port == 0` means no server of ours:
        `start` then verifies nothing.
        """

        env: dict[str, str]
        setup: str
        args: list[str]
        port: int
        secret: str


    #: The launch of a pane that gets no server of ours -- a claude pane.
    NO_SERVER = Launch(env={}, setup="", args=[], port=0, secret="")


    def _free_port() -> int:
        """A port nobody listens on this moment: the kernel's pick, released again.

        Someone may take it before opencode does. That case is measured -- the
        instance hangs without a word while Herdr reports it ready -- and `start`
        catches it with `verify`.
        """
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind((HOST, 0))
            return int(probe.getsockname()[1])


    def _write_private(path: Path, text: str) -> None:
        """Replace `path` whole. `mkstemp` creates 0600, so no reader ever sees another mode."""
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(text)
            os.replace(tmp, path)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            raise


    def prepare(agent: str, config: Path) -> Launch:
        """A new password in `<agent>.secret`, a free port, and the lines that carry them.

        Never raises: when the file cannot be written the pane starts without a
        server -- `port == 0` -- and every caller takes the typed path it took
        before. The config path travels either way.
        """
        env = {CONFIG_ENV: str(config)}
        try:
            ensure_files_dir()
            secret = secrets.token_urlsafe(SECRET_BYTES)
            path = secret_path(agent)
            _write_private(path, secret)
            port = _free_port()
        except OSError:
            return Launch(env=env, setup="", args=[], port=0, secret="")
        return Launch(
            env=env,
            setup=f'export {PASSWORD_ENV}="$(cat {shlex.quote(str(path))})"',
            args=["--port", str(port)],
            port=port,
            secret=secret,
        )


    def _accepted(status: int, body: Any) -> bool:
        """A 2xx that is not an explicit `false`. opencode answers `true`."""
        return 200 <= status < 300 and body is not False


    class Server:
        """One instance's HTTP server: Basic-Auth as `opencode`, `timeout_s` per call, never raises.

        Every failure -- a refused connection, a 401 from an instance that is not
        ours, a timeout, a body that is no JSON -- is `False` or `None`, and the
        caller takes the path without a server.
        """

        def __init__(self, port: int, secret: str, *, timeout_s: float = CALL_TIMEOUT_S) -> None:
            self.port = port
            self.secret = secret
            self.timeout_s = timeout_s
            token = base64.b64encode(f"{USER}:{secret}".encode()).decode("ascii")
            self._auth = f"Basic {token}"

        def _call(self, method: str, path: str, body: Any = None) -> tuple[int, Any]:
            """(status, parsed body); (0, None) when no answer came."""
            data = None if body is None else json.dumps(body).encode("utf-8")
            request = urllib.request.Request(
                f"http://{HOST}:{self.port}{path}", data=data, method=method
            )
            request.add_header("Authorization", self._auth)
            if data is not None:
                request.add_header("Content-Type", "application/json")
            try:
                with _OPENER.open(request, timeout=self.timeout_s) as response:
                    status, raw = response.status, response.read()
            except OSError, ValueError, http.client.HTTPException:
                # OSError covers a refused connection, a timeout and HTTPError (a
                # non-2xx status, a 401 included).
                return 0, None
            try:
                return status, (json.loads(raw) if raw.strip() else None)
            except ValueError:
                return status, None

        def health(self) -> bool:
            """`GET /global/health` answers 2xx -- with our password."""
            status, _body = self._call("GET", "/global/health")
            return 200 <= status < 300

        def execute(self, command: str) -> bool:
            """`POST /tui/execute-command`. `True` is no proof the name exists (see SESSION_NEW)."""
            return _accepted(*self._call("POST", "/tui/execute-command", {"command": command}))

        def prompt(self, text: str) -> str | None:
            """Append `text` to the prompt, then submit it.

            `"sent"`: both worked. `"appended"`: the text stands in the prompt but was
            not submitted -- typing it again would put it there twice. `None`: nothing
            arrived.
            """
            if not _accepted(*self._call("POST", "/tui/append-prompt", {"text": text})):
                return None
            if not _accepted(*self._call("POST", "/tui/submit-prompt")):
                return "appended"
            return "sent"

        def messages(self, session_id: str) -> list[dict[str, Any]] | None:
            """`GET /session/<id>/message`: the list `export.find_error` reads, or None."""
            quoted = urllib.parse.quote(session_id, safe="")
            status, body = self._call("GET", f"/session/{quoted}/message")
            if 200 <= status < 300 and isinstance(body, list):
                return [message for message in body if isinstance(message, dict)]
            return None

        def dispose(self) -> bool:
            """`POST /instance/dispose`: the instance reloads its config, the TUI stays."""
            return _accepted(*self._call("POST", "/instance/dispose"))


    def verify(
        port: int,
        secret: str,
        timeout_s: float,
        *,
        sleep: Callable[[float], None] = time.sleep,
        now: Callable[[], float] = time.monotonic,
    ) -> bool:
        """Ask `GET /global/health` until it answers, at most `timeout_s` from now.

        At least once, even with no budget left: the start before this may have
        used it all, and one question costs milliseconds.
        """
        server = Server(port, secret, timeout_s=VERIFY_CALL_TIMEOUT_S)
        deadline = now() + timeout_s
        while not server.health():
            if now() >= deadline:
                return False
            sleep(VERIFY_INTERVAL_S)
        return True

**Bedingt — nur wenn Task 1 festgehalten hat, dass `POST /tui/submit-prompt` ohne Body nicht `true`
antwortet:** in `Server.prompt` `self._call("POST", "/tui/submit-prompt", {})` und in `Server.dispose`
`self._call("POST", "/instance/dispose", {})` schreiben; in `test_prompt_appends_then_submits` die Zeile
`assert fake.seen[1][3] == {}` anhängen.

Run: `uv run pytest -q tests/test_opencode.py` — Expected: PASS.

### Schritt 4 — Messen, prüfen, committen

@call loc("opencode")
@call verify(lean_herdr/opencode.py tests/test_opencode.py tests/conftest.py)
@call py_gate(lean_herdr/opencode.py tests/test_opencode.py tests/conftest.py)
@call commit("lean_herdr/opencode.py tests/test_opencode.py tests/conftest.py", "feat(opencode): a password per pane, a port per start, and a client for opencode's server")
@phase-end

@phase "task-3"
## Task 3: `server_for`, `clear`, `prompt_or_type`, `last_error`

**Files:** Modify `lean_herdr/opencode.py`, `tests/test_opencode.py`, `tests/doubles.py`.

**Consumes:** Task 2 (`Server`, `secret_path`, `ensure_files_dir`, `SESSION_NEW`); Task 1 (M4: `argv` unter
`.result.process_info.foreground_processes`).

**Interfaces — Produces** (Index, Übergabe AB → C):
- `server_for(herdr: Herdr, agent: str, entry: Mapping[str, Any] | None = None) -> Server | None`
- `clear(herdr: Herdr, kind: str, name: str, entry: Mapping[str, Any] | None) -> None`
- `prompt_or_type(herdr: Herdr, kind: str | None, name: str, text: str) -> None`
- `last_error(herdr: Herdr, kind: str, name: str, listing: list[dict[str, Any]], root: Path) -> str | None`
- `tests/doubles.py`: `StubServer`, `serve(monkeypatch, server)` (für Task 5 und 6)

### Schritt 1 — Doubles

`tests/doubles.py`, ans Ende anhängen:

    @dataclass
    class StubServer:
        """Stands in for `opencode.Server`: records every call, answers from its fields."""

        executed: bool = True
        prompted: str | None = "sent"
        history: list[dict[str, Any]] | None = None
        calls: list[tuple[str, str]] = field(default_factory=list)

        def execute(self, command: str) -> bool:
            self.calls.append(("execute", command))
            return self.executed

        def prompt(self, text: str) -> str | None:
            self.calls.append(("prompt", text))
            return self.prompted

        def messages(self, session_id: str) -> list[dict[str, Any]] | None:
            self.calls.append(("messages", session_id))
            return self.history


    def serve(monkeypatch: Any, server: StubServer | None) -> list[tuple[str, Any]]:
        """Patch `opencode.server_for` to hand out `server`; returns who asked, with which entry."""
        asked: list[tuple[str, Any]] = []

        def server_for(_herdr: Any, agent: str, entry: Any = None) -> StubServer | None:
            asked.append((agent, entry))
            return server

        monkeypatch.setattr("lean_herdr.opencode.server_for", server_for)
        return asked

### Schritt 2 — Tests zuerst

`tests/test_opencode.py`:

1. Den Import `from lean_herdr.opencode import (` … `)` ersetzen durch:

       from lean_herdr import opencode
       from lean_herdr.herdr import Herdr
       from lean_herdr.opencode import (
           CONFIG_ENV,
           NO_SERVER,
           PASSWORD_ENV,
           SESSION_NEW,
           VERIFY_INTERVAL_S,
           Launch,
           Server,
           clear,
           config_path,
           ensure_files_dir,
           files_dir,
           last_error,
           prepare,
           prompt_or_type,
           secret_path,
           server_for,
           verify,
       )

2. `from tests.doubles import Clock` ersetzen durch
   `from tests.doubles import Clock, FakeProc, StubServer, serve, which_stub`.
3. Vor dem Abschnitt `# -- imports ---…` einfügen:

       # -- finding the server ----------------------------------------------------

       OPENCODE_ARGV = ["opencode", "--model", "openrouter/x", "--agent", "builder", "--port", "4100"]
       ENTRY = {"name": "builder", "pane_id": "w1:p6", "agent_status": "idle"}


       def process_info(*argvs: list[str]) -> dict[str, Any]:
           """`herdr pane process-info` in its 0.8.2 shape: an argv per foreground process."""
           return {
               "result": {
                   "type": "pane_process_info",
                   "process_info": {
                       "pane_id": "w1:p6",
                       "shell_pid": 42,
                       "foreground_processes": [
                           {"pid": 43 + n, "name": argv[0], "argv": argv} for n, argv in enumerate(argvs)
                       ],
                   },
               }
           }


       @pytest.fixture
       def herdr_proc(monkeypatch) -> tuple[Herdr, FakeProc]:
           monkeypatch.setattr("lean_herdr.herdr.shutil.which", which_stub(True))
           proc = FakeProc()
           return Herdr(runner=proc), proc


       def write_secret(agent: str, value: str = SECRET) -> None:
           ensure_files_dir()
           secret_path(agent).write_text(value, encoding="utf-8")


       def test_server_for_reads_pane_port_and_password(herdr_proc):
           h, proc = herdr_proc
           proc.replies = {
               ("agent", "list"): {"result": {"agents": [ENTRY]}},
               ("pane", "process-info"): process_info(["zsh"], OPENCODE_ARGV),
           }
           write_secret("builder")
           server = server_for(h, "builder")
           assert server is not None
           assert (server.port, server.secret) == (4100, SECRET)
           assert proc.called_with("pane", "process-info", "--pane", "w1:p6")


       def test_an_entry_in_hand_costs_no_agent_list(herdr_proc):
           h, proc = herdr_proc
           proc.replies = {("pane", "process-info"): process_info(OPENCODE_ARGV)}
           write_secret("builder")
           assert server_for(h, "builder", ENTRY) is not None
           assert not proc.called_with("agent", "list"), proc.flat()


       def test_the_port_may_be_written_with_an_equals_sign(herdr_proc):
           h, proc = herdr_proc
           proc.replies = {("pane", "process-info"): process_info(["opencode", "--port=4100"])}
           write_secret("builder")
           server = server_for(h, "builder", ENTRY)
           assert server is not None and server.port == 4100


       @pytest.mark.parametrize(
           "argv",
           [
               ["claude", "--model", "sonnet"],
               ["opencode", "--port"],
               ["opencode", "--port", "abc"],
               ["opencode", "--port", "0"],
           ],
           ids=["claude", "no value", "not a number", "port zero"],
       )
       def test_a_pane_without_a_usable_port_has_no_server(herdr_proc, argv):
           h, proc = herdr_proc
           proc.replies = {("pane", "process-info"): process_info(argv)}
           write_secret("builder")
           assert server_for(h, "builder", ENTRY) is None


       def test_a_missing_password_file_is_no_server(herdr_proc):
           h, proc = herdr_proc
           proc.replies = {("pane", "process-info"): process_info(OPENCODE_ARGV)}
           assert server_for(h, "builder", ENTRY) is None


       def test_an_agent_herdr_does_not_list_has_no_server(herdr_proc):
           h, proc = herdr_proc
           proc.replies = {("agent", "list"): {"result": {"agents": []}}}
           write_secret("builder")
           assert server_for(h, "builder") is None
           assert not proc.called_with("pane", "process-info")


       def test_a_hand_started_instance_without_our_password_answers_401(herdr_proc, fake):
           h, proc = herdr_proc
           fake.routes[("GET", "/global/health")] = (200, True)
           proc.replies = {("pane", "process-info"): process_info(["opencode", "--port", str(fake.port)])}
           write_secret("builder", "a password that is not the instance's")
           server = server_for(h, "builder", ENTRY)
           assert server is not None
           assert server.health() is False
           assert server.execute(SESSION_NEW) is False


       # -- the one-liners --------------------------------------------------------

       LISTING = [{"name": "builder", "pane_id": "w1:p6", "agent_session": {"value": "ses_1"}}]
       FAILED = [
           {
               "info": {
                   "role": "assistant",
                   "error": {
                       "name": "APIError",
                       "data": {"message": "User not found.", "statusCode": 401},
                   },
               }
           }
       ]


       def test_clear_goes_over_the_server(herdr_proc, monkeypatch):
           h, proc = herdr_proc
           server = StubServer()
           asked = serve(monkeypatch, server)
           clear(h, "opencode", "builder", ENTRY)
           assert server.calls == [("execute", SESSION_NEW)]
           assert asked == [("builder", ENTRY)]
           assert not proc.called_with("agent", "prompt"), proc.flat()


       @pytest.mark.parametrize("server", [None, StubServer(executed=False)], ids=["no server", "refused"])
       def test_clear_without_a_usable_server_is_typed(herdr_proc, monkeypatch, server):
           h, proc = herdr_proc
           serve(monkeypatch, server)
           clear(h, "opencode", "builder", ENTRY)
           typed = next(c for c in proc.calls if c[1:3] == ["agent", "prompt"])
           assert typed[3:5] == ["builder", "/clear"]
           assert "--wait" not in typed, "/clear without --wait (H4)"


       def test_a_claude_pane_is_cleared_by_keyboard_without_asking(herdr_proc, monkeypatch):
           h, proc = herdr_proc
           asked = serve(monkeypatch, StubServer())
           clear(h, "claude", "builder", ENTRY)
           assert asked == []
           assert proc.called_with("agent", "prompt", "builder", "/clear")


       @pytest.mark.parametrize("answer", ["sent", "appended"])
       def test_a_prompt_the_server_took_is_not_typed(herdr_proc, monkeypatch, answer):
           h, proc = herdr_proc
           server = StubServer(prompted=answer)
           serve(monkeypatch, server)
           prompt_or_type(h, "opencode", "builder", "ring")
           assert server.calls == [("prompt", "ring")]
           assert not proc.called_with("agent", "prompt"), "appended text would stand there twice"


       @pytest.mark.parametrize(
           "server", [None, StubServer(prompted=None)], ids=["no server", "nothing arrived"]
       )
       def test_a_prompt_that_did_not_arrive_is_typed(herdr_proc, monkeypatch, server):
           h, proc = herdr_proc
           serve(monkeypatch, server)
           prompt_or_type(h, "opencode", "builder", "ring")
           typed = next(c for c in proc.calls if c[1:3] == ["agent", "prompt"])
           assert typed[3:5] == ["builder", "ring"]
           assert "--wait" not in typed


       def test_the_inject_knows_no_kind_and_lets_the_pane_decide(herdr_proc, monkeypatch):
           h, _proc = herdr_proc
           asked = serve(monkeypatch, StubServer())
           prompt_or_type(h, None, "builder", "digest")
           assert asked == [("builder", None)]


       def test_a_claude_pane_is_prompted_by_keyboard_without_asking(herdr_proc, monkeypatch):
           h, proc = herdr_proc
           asked = serve(monkeypatch, StubServer())
           prompt_or_type(h, "claude", "builder", "ring")
           assert asked == []
           assert proc.called_with("agent", "prompt", "builder", "ring")


       def test_last_error_reads_the_session_over_the_server(herdr_proc, monkeypatch, tmp_path):
           h, _proc = herdr_proc
           server = StubServer(history=FAILED)
           asked = serve(monkeypatch, server)
           monkeypatch.setattr(
               opencode, "session_error", lambda *a, **kw: pytest.fail("the server answered")
           )
           error = last_error(h, "opencode", "builder", LISTING, tmp_path)
           assert error == "APIError: User not found. (401)"
           assert server.calls == [("messages", "ses_1")]
           assert asked == [("builder", LISTING[0])], "the listing in hand, no agent list of its own"


       def test_a_clean_session_on_the_server_is_no_error(herdr_proc, monkeypatch, tmp_path):
           h, _proc = herdr_proc
           serve(monkeypatch, StubServer(history=[{"info": {"role": "assistant"}}]))
           assert last_error(h, "opencode", "builder", LISTING, tmp_path) is None


       @pytest.mark.parametrize("server", [None, StubServer(history=None)], ids=["no server", "no answer"])
       def test_last_error_falls_back_to_the_session_store(herdr_proc, monkeypatch, tmp_path, server):
           h, _proc = herdr_proc
           serve(monkeypatch, server)
           seen: list[tuple[Any, ...]] = []
           monkeypatch.setattr(
               opencode, "session_error", lambda *a: (seen.append(a), "ProviderError: gone")[1]
           )
           assert last_error(h, "opencode", "builder", LISTING, tmp_path) == "ProviderError: gone"
           assert seen == [("opencode", "ses_1", tmp_path)]


       def test_without_a_session_there_is_nothing_to_look_up(herdr_proc, monkeypatch, tmp_path):
           h, _proc = herdr_proc
           asked = serve(monkeypatch, StubServer(history=FAILED))
           listing = [{"name": "builder", "pane_id": "w1:p6"}]
           assert last_error(h, "opencode", "builder", listing, tmp_path) is None
           assert asked == []


       def test_a_claude_session_is_read_from_its_store_without_asking(herdr_proc, monkeypatch, tmp_path):
           h, _proc = herdr_proc
           asked = serve(monkeypatch, StubServer(history=FAILED))
           monkeypatch.setattr(opencode, "session_error", lambda kind, sid, root: f"{kind}:{sid}")
           assert last_error(h, "claude", "builder", LISTING, tmp_path) == "claude:ses_1"
           assert asked == []

Run: `uv run pytest -q tests/test_opencode.py` — Expected: FAIL (`ImportError: cannot import name 'clear'`).

### Schritt 3 — Implementierung

`lean_herdr/opencode.py`:

1. `from collections.abc import Callable` ersetzen durch `from collections.abc import Callable, Mapping`.
2. `from lean_herdr.orderlog import lean_ctx_data_dir` ersetzen durch:

       from lean_herdr.export import find_error, session_error, session_id_from_agent_list
       from lean_herdr.herdr import Herdr
       from lean_herdr.orderlog import lean_ctx_data_dir

3. Ans Ende der Datei anhängen:

       def _foreground(info: Mapping[str, Any]) -> list[dict[str, Any]]:
           """`.result.process_info.foreground_processes` of `herdr pane process-info`, or []."""
           node: Any = info
           for key in ("result", "process_info", "foreground_processes"):
               node = node.get(key) if isinstance(node, dict) else None
           return [p for p in node if isinstance(p, dict)] if isinstance(node, list) else []


       def _port_in(argv: Any) -> int | None:
           """The value of `--port N` or `--port=N` in one process's argv."""
           if not isinstance(argv, list):
               return None
           for index, arg in enumerate(argv):
               value: Any = None
               if arg == "--port" and index + 1 < len(argv):
                   value = argv[index + 1]
               elif isinstance(arg, str) and arg.startswith("--port="):
                   value = arg.partition("=")[2]
               if isinstance(value, str) and value.isdigit() and 0 < int(value) < 65536:
                   return int(value)
           return None


       def server_for(herdr: Herdr, agent: str, entry: Mapping[str, Any] | None = None) -> Server | None:
           """The server of `agent`'s pane, or None.

           The pane out of `entry` -- the `agent list` entry the caller already holds
           -- or out of one `agent list` of our own; the port out of the argv of that
           pane's foreground processes; the password out of `<agent>.secret`. One of
           them missing is None: a claude pane has no `--port`, a cleaned-up file no
           password. An instance started by hand with `--port` but without our
           password answers 401, and every method then says False or None.
           """
           if entry is None:
               entry = next((a for a in herdr.agent_list() if a.get("name") == agent), None)
           pane = str((entry or {}).get("pane_id") or "")
           if not pane:
               return None
           ports = [_port_in(p.get("argv")) for p in _foreground(herdr.pane_process_info(pane))]
           port = next((p for p in ports if p), None)
           if port is None:
               return None
           try:
               secret = secret_path(agent).read_text(encoding="utf-8").strip()
           # RuntimeError: `Path.home()` inside `lean_ctx_data_dir()` without a HOME --
           # a failure to find the file, not a reason to raise out of a fallback path.
           except OSError, ValueError, RuntimeError:
               return None
           return Server(port, secret) if secret else None


       def _server(
           herdr: Herdr, kind: str | None, name: str, entry: Mapping[str, Any] | None = None
       ) -> Server | None:
           """claude never has one of ours; `None` -- the inject, which cannot tell -- lets the pane say."""
           return None if kind == "claude" else server_for(herdr, name, entry)


       def clear(herdr: Herdr, kind: str, name: str, entry: Mapping[str, Any] | None) -> None:
           """Reset between two orders: `session_new` over the server, else `/clear` typed (H4)."""
           server = _server(herdr, kind, name, entry)
           if server is not None and server.execute(SESSION_NEW):
               return
           herdr.agent_prompt(name, "/clear", wait=False)


       def prompt_or_type(herdr: Herdr, kind: str | None, name: str, text: str) -> None:
           """`text` into the agent's prompt: over the server, typed only when nothing arrived.

           `"appended"` gets no typed copy: the text stands in the prompt already and
           would stand there twice. The agent then does not wake, and a wait ends as
           it always did, with `no_reply`.
           """
           server = _server(herdr, kind, name)
           if server is not None and server.prompt(text) is not None:
               return
           herdr.agent_prompt(name, text, wait=False)


       def last_error(
           herdr: Herdr, kind: str, name: str, listing: list[dict[str, Any]], root: Path
       ) -> str | None:
           """The error of the agent's current session: from its server, else from the store.

           `listing` is the caller's `agent list`: the session id and the pane come out
           of it, so this asks Herdr for nothing but the pane's process info. The store
           stays the fallback because a crashed worker has no server left -- and that
           is exactly when this is asked.
           """
           session = session_id_from_agent_list(listing, name)
           if not session:
               return None
           entry = next((a for a in listing if a.get("name") == name), None)
           server = _server(herdr, kind, name, entry)
           history = server.messages(session) if server is not None else None
           if history is not None:
               return find_error(history)
           return session_error(kind, session, root)

Run: `uv run pytest -q tests/test_opencode.py` — Expected: PASS.

### Schritt 4 — Messen, prüfen, committen

@call loc("opencode")
@call verify(lean_herdr/opencode.py tests/test_opencode.py tests/doubles.py)
@call py_gate(lean_herdr/opencode.py tests/test_opencode.py tests/doubles.py)
@call commit("lean_herdr/opencode.py tests/test_opencode.py tests/doubles.py", "feat(opencode): find a pane's server, and clear, ring and read errors through it")
@phase-end

@phase "task-4"
## Task 4: `herdr.free_pane` öffentlich, `opencode.start`

**Files:** Modify `lean_herdr/herdr.py`, `lean_herdr/opencode.py`, `tests/test_herdr.py`, `tests/test_opencode.py`.

**Consumes:** Task 2 (`Launch`, `NO_SERVER`, `verify`, `_free_port`), Task 3 (`_foreground`, `_port_in`,
`process_info` im Test), Task 1 (M12).

@call recall_context("lean-herdr AB measurements M12")

**Interfaces — Produces** (Index, Übergabe AB → C):
- `herdr.free_pane(herdr: Herdr, pane: str, *, sleep: Callable[[float], None], now: Callable[[], float]) -> None`
- `opencode.start(herdr: Herdr, name: str, launch: Launch, *, retry: bool, verify_timeout_s: float, **start_kwargs: Any) -> dict[str, Any]`
  — Antworten: die von `start_agent` unverändert; zusätzlich `{"ok": False, "error": "opencode_no_server"}`
  und nach einem stillen Server `{"ok": False, "error": "agent_blocked", "dialog": <str>}`.

### Schritt 1 — `free_pane`

`lean_herdr/herdr.py`: `def _free_pane(` (`herdr.py:374`) heißt `def free_pane(`; der Aufruf in
`start_agent` (`herdr.py:512`) wird `free_pane(herdr, pane, sleep=sleep, now=now)`; im Docstring von
`start_agent` (`herdr.py:475`) `` `_free_pane` `` → `` `free_pane` ``. Dem Docstring von `free_pane` vor
`The deadline is a ceiling, …` einen Absatz voranstellen:

    Public: `opencode.start` frees the pane the same way before it starts an
    instance a second time on a new port.

`tests/test_herdr.py`: im Import `_free_pane,` → `free_pane,`; in
`test_free_pane_sends_both_keys_before_it_may_end_on_an_empty_agent_list` (`test_herdr.py:432`)
`_free_pane(` → `free_pane(`.

Run: `uv run pytest -q tests/test_herdr.py` — Expected: PASS.

### Schritt 2 — Tests zuerst

`tests/test_opencode.py`:

1. Den Import `from lean_herdr.opencode import (` … `)` um `start,` erweitern (alphabetisch nach
   `server_for,`); ans Ende der Standardbibliotheks-Importe `from dataclasses import dataclass, field` und
   `from types import SimpleNamespace`.
2. Vor dem Abschnitt `# -- imports ---…` einfügen:

       # -- start -----------------------------------------------------------------

       LAUNCH = Launch(
           env={CONFIG_ENV: "/data/builder.json"},
           setup="export ...",
           args=["--port", "4100"],
           port=4100,
           secret=SECRET,
       )
       BASE_ARGS = ["--model", "openrouter/x", "--agent", "builder"]
       STARTED = {"ok": True, "reply": {"agent": "builder"}}


       @dataclass
       class Starts:
           """Stands in for `herdr.start_agent`: answers in turn, spends time, records every call."""

           answers: list[dict[str, Any]]
           clock: Clock
           cost_s: float = 4.0
           calls: list[dict[str, Any]] = field(default_factory=list)

           def __call__(self, _herdr: Any, name: str, **kwargs: Any) -> dict[str, Any]:
               self.calls.append({"name": name, **kwargs})
               self.clock.t += self.cost_s
               return self.answers[min(len(self.calls), len(self.answers)) - 1]


       @pytest.fixture
       def starting(monkeypatch) -> SimpleNamespace:
           clock = Clock()
           starts = Starts(answers=[STARTED], clock=clock)
           verdicts: list[bool] = []
           asked: list[tuple[int, str, float]] = []
           freed: list[str] = []
           ports = iter([4200, 4300])

           def verify_stub(port: int, secret: str, timeout_s: float, **_kw: Any) -> bool:
               asked.append((port, secret, timeout_s))
               return verdicts.pop(0) if verdicts else True

           monkeypatch.setattr(opencode, "start_agent", starts)
           monkeypatch.setattr(opencode, "verify", verify_stub)
           monkeypatch.setattr(opencode, "free_pane", lambda _h, pane, **_kw: freed.append(pane))
           monkeypatch.setattr(opencode, "_free_port", lambda: next(ports))
           return SimpleNamespace(clock=clock, starts=starts, verdicts=verdicts, asked=asked, freed=freed)


       def run(starting, launch=LAUNCH, *, retry=True, blocked=None, herdr=None):
           return start(
               herdr or Herdr(runner=FakeProc()),
               "builder",
               launch,
               retry=retry,
               verify_timeout_s=45.0,
               kind="opencode",
               pane="w1:p6",
               agent_args=BASE_ARGS,
               retry_timeout_ms=45_000,
               blocked=blocked,
               sleep=starting.clock.sleep,
               now=starting.clock.now,
           )


       def test_start_appends_the_port_and_verifies_within_the_callers_budget(starting):
           assert run(starting) == STARTED
           assert starting.starts.calls[0]["agent_args"] == [*BASE_ARGS, "--port", "4100"]
           assert starting.asked == [(4100, SECRET, 41.0)], "the budget counts from the start (4 s)"
           assert starting.freed == []


       @pytest.mark.parametrize(
           "failure",
           [
               {"ok": False, "error": "agent_blocked", "dialog": "Allow?"},
               {"ok": False, "error": "agent_start_failed"},
               {"ok": False, "error": "opencode_stuck"},
           ],
           ids=["blocked", "refused", "stuck"],
       )
       def test_a_failed_start_comes_back_untouched_and_unverified(starting, failure):
           starting.starts.answers[:] = [failure]
           assert run(starting) == failure
           assert starting.asked == []


       def test_a_launch_without_a_server_verifies_nothing(starting):
           assert run(starting, NO_SERVER) == STARTED
           assert starting.starts.calls[0]["agent_args"] == BASE_ARGS
           assert starting.asked == []


       def test_a_silent_server_gets_a_second_start_on_a_new_port(starting):
           starting.verdicts[:] = [False, True]
           asked_blocked: list[str] = []
           result = run(starting, blocked=lambda pane: asked_blocked.append(pane))
           assert result == STARTED
           assert [c["agent_args"][-2:] for c in starting.starts.calls] == [
               ["--port", "4100"],
               ["--port", "4200"],
           ]
           assert [(port, secret) for port, secret, _t in starting.asked] == [
               (4100, SECRET),
               (4200, SECRET),
           ], "a new port, the same password -- the shell exports it already"
           assert asked_blocked == ["w1:p6"] and starting.freed == ["w1:p6"]
           assert starting.starts.calls[0]["blocked"] is starting.starts.calls[1]["blocked"]


       def test_two_silent_servers_are_opencode_no_server(starting):
           starting.verdicts[:] = [False, False]
           assert run(starting) == {"ok": False, "error": "opencode_no_server"}
           assert len(starting.starts.calls) == 2


       def test_a_dialog_behind_a_silent_server_is_named_and_gets_no_key(starting):
           starting.verdicts[:] = [False]
           result = run(starting, blocked=lambda _pane: "Allow this command?")
           assert result == {"ok": False, "error": "agent_blocked", "dialog": "Allow this command?"}
           assert starting.freed == [] and len(starting.starts.calls) == 1


       def test_the_keystroke_takes_no_second_attempt(starting):
           starting.verdicts[:] = [False]
           asked_blocked: list[str] = []
           result = run(starting, retry=False, blocked=asked_blocked.append)
           assert result == {"ok": False, "error": "opencode_no_server"}
           assert len(starting.starts.calls) == 1
           assert starting.freed == [] and asked_blocked == []

Run: `uv run pytest -q tests/test_opencode.py` — Expected: FAIL (`ImportError: cannot import name 'start'`).

### Schritt 3 — `opencode.start`

`lean_herdr/opencode.py`: `from lean_herdr.herdr import Herdr` ersetzen durch
`from lean_herdr.herdr import Herdr, free_pane, start_agent`; ans Ende der Datei anhängen:

    def start(
        herdr: Herdr,
        name: str,
        launch: Launch,
        *,
        retry: bool,
        verify_timeout_s: float,
        **start_kwargs: Any,
    ) -> dict[str, Any]:
        """`herdr.start_agent` plus the server check -- the one start path of every pane.

        `start_kwargs` are `start_agent`'s own (`kind`, `pane`, `agent_args`, the
        budgets, `blocked`, `sleep`, `now`); `launch.args` go behind `agent_args`.
        Its failures come back untouched. After a start that worked, `verify` asks
        the server until `verify_timeout_s` past the beginning of that start.

        A server that stays silent -- measured: an instance on a port someone else
        took hangs without a word while Herdr reports it ready -- gets, with
        `retry`, a second start in the same pane on a new port: first `blocked` (a
        dialog is named, no `ctrl-c` goes into it), then `free_pane`. The password
        stays; the shell exports it already. A second silence, or the first one
        without `retry` (the keystroke), is `opencode_no_server`.
        `launch.port == 0` verifies nothing: a pane without a server of ours.
        """
        now: Callable[[], float] = start_kwargs.get("now", time.monotonic)
        sleep: Callable[[float], None] = start_kwargs.get("sleep", time.sleep)
        blocked: Callable[[str], str | None] | None = start_kwargs.get("blocked")
        pane = str(start_kwargs.get("pane") or "")
        base = list(start_kwargs.pop("agent_args", ()))
        port, extra = launch.port, list(launch.args)
        for attempt in (1, 2):
            began = now()
            started = start_agent(herdr, name, agent_args=[*base, *extra], **start_kwargs)
            if not started["ok"] or not port:
                return started
            if verify(port, launch.secret, verify_timeout_s - (now() - began), sleep=sleep, now=now):
                return started
            if not retry or attempt == 2:
                break
            dialog = blocked(pane) if blocked is not None else None
            if dialog is not None:
                return {"ok": False, "error": "agent_blocked", "dialog": dialog}
            free_pane(herdr, pane, sleep=sleep, now=now)
            try:
                port = _free_port()
            except OSError:
                break
            extra = ["--port", str(port)]
        return {"ok": False, "error": NO_SERVER_ERROR}

Run: `uv run pytest -q tests/test_opencode.py tests/test_herdr.py` — Expected: PASS.

### Schritt 4 — bedingt: `SIGTERM`, wenn `ctrl-c` die Instanz nicht beendet

**Nur wenn Task 1 für M12 „nein“ festgehalten hat.** Sonst diesen Schritt überspringen und das im Bericht
sagen.

1. Test, vor `test_two_silent_servers_are_opencode_no_server` einfügen (Importe: `import signal`):

       def test_a_hung_instance_is_terminated_before_the_pane_is_freed(starting, monkeypatch):
           monkeypatch.setattr("lean_herdr.herdr.shutil.which", which_stub(True))
           starting.verdicts[:] = [False, True]
           killed: list[tuple[int, int]] = []
           monkeypatch.setattr(opencode.os, "kill", lambda pid, sig: killed.append((pid, sig)))
           proc = FakeProc(
               replies={
                   ("pane", "process-info"): process_info(
                       ["zsh"], ["opencode", "--port", "4100"], ["opencode", "--port", "9999"]
                   )
               }
           )
           assert run(starting, herdr=Herdr(runner=proc)) == STARTED
           assert killed == [(44, signal.SIGTERM)], "only the instance on the silent port"

2. `lean_herdr/opencode.py`: `import signal` zu den Importen; vor `def start(` einfügen:

       def _terminate(herdr: Herdr, pane: str, port: int) -> None:
           """SIGTERM to the process in `pane` started on `port`.

           Measured (Task 1, M12): `ctrl-c` does not end an instance hung on a taken
           port, so `free_pane` alone would leave it holding the pane.
           """
           for process in _foreground(herdr.pane_process_info(pane)):
               pid = process.get("pid")
               if _port_in(process.get("argv")) == port and isinstance(pid, int) and pid > 0:
                   with contextlib.suppress(OSError):
                       os.kill(pid, signal.SIGTERM)

   und in `start` vor `free_pane(herdr, pane, sleep=sleep, now=now)` die Zeile
   `_terminate(herdr, pane, port)`.

Run: `uv run pytest -q tests/test_opencode.py` — Expected: PASS.

### Schritt 5 — Messen, prüfen, committen

@call loc("opencode herdr")
@call verify(lean_herdr/herdr.py lean_herdr/opencode.py tests/test_herdr.py tests/test_opencode.py)
@call py_gate(lean_herdr/herdr.py lean_herdr/opencode.py tests/test_herdr.py tests/test_opencode.py)
@call commit("lean_herdr/herdr.py lean_herdr/opencode.py tests/test_herdr.py tests/test_opencode.py", "feat(opencode): one start path that checks the server and starts once more on a new port")
@phase-end

@phase "task-5"
## Task 5: `dispatch` über den Server

**Files:** Modify `lean_herdr/dispatch.py`, `tests/test_dispatch.py`, `tests/test_dispatch_await.py`.

**Consumes:** Tasks 2–4 (`NO_SERVER`, `prepare`, `config_path`, `start`, `clear`, `prompt_or_type`,
`last_error`; `StubServer`, `serve`).

**Interfaces — Produces:**
- neuer opencode-Pane: `pane_split` trägt zusätzlich `OPENCODE_CONFIG=<config_path(role)>`; `pane_run` tippt
  erst die `PATH`-Zeile (falls `.lean-ctx/lean-herdr/bin`), dann `launch.setup`; der Start trägt
  `--port <n>` hinter `--`.
- zusätzliche Antworten: `{"ok": False, "pane": <pane>, "agent_id": None, "error": "opencode_no_server"}`;
  `pane_run_failed` auch für die Passwort-Zeile.
- In `dispatch()` steht wörtlich `launch = opencode.prepare(name, opencode.config_path(req.role))` (Plan C
  ersetzt genau diese Zeile).

### Schritt 1 — Tests zuerst

`tests/test_dispatch.py`:

1. Importe: nach `from lean_herdr import dispatch as dispatch_module` die Zeilen
   `from lean_herdr import opencode as opencode_module` und
   `from lean_herdr.opencode import CONFIG_ENV, PASSWORD_ENV, SESSION_NEW, config_path, secret_path`;
   `from tests.doubles import Completed, FakeProc, agent_started, which_stub, write_role_fixture` ersetzen
   durch `from tests.doubles import (Completed, FakeProc, StubServer, agent_started, serve, which_stub, write_role_fixture)`.
2. `test_a_worker_start_goes_through_the_same_helper` (`test_dispatch.py:392-410`): `dispatch_module.start_agent`
   → `opencode_module.start_agent` und `monkeypatch.setattr(dispatch_module, "start_agent", spy)` →
   `monkeypatch.setattr(opencode_module, "start_agent", spy)`; im Docstring nach `One helper, one retry,
   one pair of error names.` die Zeile `` `opencode.start` wraps it for every kind. `` anhängen.
3. `test_a_hung_worker_start_is_opencode_stuck` (`test_dispatch.py:413-430`): `dispatch_module,` →
   `opencode_module,`.
4. Nach `test_a_failed_path_export_starts_no_agent` (Dateiende) anhängen:

       # -- opencode's server --------------------------------------------------------


       def oc_req(**kwargs) -> DispatchRequest:
           """An opencode worker -- the kind that gets a server of its own."""
           return req(kind="opencode", model="openrouter/deepseek/deepseek-v3.2", **kwargs)


       @pytest.fixture
       def answering(monkeypatch) -> list[tuple[int, str, float]]:
           """opencode's server says yes; no test here reaches a real port."""
           asked: list[tuple[int, str, float]] = []

           def verify(port: int, secret: str, timeout_s: float, **_kw) -> bool:
               asked.append((port, secret, timeout_s))
               return True

           monkeypatch.setattr(opencode_module, "verify", verify)
           return asked


       IDLE_WORKER = {"name": "builder", "pane_id": "w1:p6", "agent_status": "idle"}


       def test_an_opencode_worker_gets_its_config_on_the_split_and_its_password_by_file(world, answering):
           h_proc, _ = world
           result = run_dispatch(world, reg=registry(), request=oc_req())
           assert result["ok"] is True, result
           split = next(c for c in h_proc.calls if c[1:3] == ["pane", "split"])
           assert f"{CONFIG_ENV}={config_path('builder')}" in split
           assert not any(arg.startswith(f"{PASSWORD_ENV}=") for arg in split)
           secret = secret_path("builder").read_text(encoding="utf-8")
           assert secret not in " ".join(" ".join(c) for c in h_proc.calls), "never in argv"
           typed = [c[4] for c in h_proc.calls if c[1:3] == ["pane", "run"]]
           quoted = shlex.quote(str(secret_path("builder")))
           assert typed == [f'export {PASSWORD_ENV}="$(cat {quoted})"']


       def test_the_password_line_follows_the_path_line_and_both_precede_the_start(
           world, answering, tmp_path
       ):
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
           verbs = [call[1:3] for call in h_proc.calls]
           runs = [i for i, verb in enumerate(verbs) if verb == ["pane", "run"]]
           assert len(runs) == 2
           assert verbs.index(["pane", "split"]) < runs[0] < runs[1] < verbs.index(["agent", "start"])
           assert h_proc.calls[runs[0]][4].startswith("export PATH=")
           assert h_proc.calls[runs[1]][4].startswith(f"export {PASSWORD_ENV}=")


       def test_a_failed_password_line_starts_no_agent(world, answering):
           h_proc, _ = world
           h_proc.replies[("pane", "run")] = Completed(returncode=1, stderr="pane not found")
           result = run_dispatch(world, reg=registry(), request=oc_req())
           assert result == {"ok": False, "pane": "w1:p6", "agent_id": None, "error": "pane_run_failed"}
           assert not any(c[1:3] == ["agent", "start"] for c in h_proc.calls)


       def test_the_opencode_start_carries_the_port_and_is_verified_in_the_ready_budget(world, answering):
           h_proc, _ = world
           run_dispatch(world, reg=registry(), request=oc_req())
           start = next(c for c in h_proc.calls if c[1:3] == ["agent", "start"])
           assert start.index("--") < start.index("--port"), "the port is opencode's, not Herdr's"
           port = int(start[start.index("--port") + 1])
           assert len(answering) == 1
           asked_port, asked_secret, budget = answering[0]
           assert asked_port == port
           assert asked_secret == secret_path("builder").read_text(encoding="utf-8")
           assert 0 < budget <= AGENT_READY_TIMEOUT_S


       def test_a_silent_server_gets_one_more_start_on_a_new_port(world, monkeypatch):
           h_proc, _ = world
           ports = iter([4100, 4200])
           monkeypatch.setattr(opencode_module, "_free_port", lambda: next(ports))
           monkeypatch.setattr(opencode_module, "verify", lambda *a, **kw: False)
           monkeypatch.setattr(opencode_module, "free_pane", lambda *a, **kw: None)
           result = run_dispatch(
               world,
               reg=registry(),
               request=oc_req(),
               waiter=lambda *a, **kw: pytest.fail("no waiter without a server"),
           )
           assert result == {
               "ok": False,
               "pane": "w1:p6",
               "agent_id": None,
               "error": "opencode_no_server",
           }
           starts = [c for c in h_proc.calls if c[1:3] == ["agent", "start"]]
           assert [s[s.index("--port") + 1] for s in starts] == ["4100", "4200"]


       def test_a_claude_worker_gets_no_server_and_no_password_file(world):
           h_proc, _ = world
           run_dispatch(world, reg=registry())
           assert not any(CONFIG_ENV in " ".join(c) for c in h_proc.calls)
           assert not any("--port" in c for c in h_proc.calls)
           assert not secret_path("builder").exists()


       def test_a_reused_opencode_worker_is_cleared_over_its_server(world, monkeypatch):
           h_proc, _ = world
           h_proc.replies = {("agent", "list"): {"result": {"agents": [IDLE_WORKER]}}}
           server = StubServer()
           asked = serve(monkeypatch, server)
           result = run_dispatch(world, reg=registry(), request=oc_req())
           assert result["ok"] is True
           assert server.calls == [("execute", SESSION_NEW)]
           assert asked == [("builder", IDLE_WORKER)], "the listing in hand, no second agent list"
           assert not h_proc.called_with("agent", "prompt"), h_proc.flat()


       @pytest.mark.parametrize("server", [None, StubServer(executed=False)], ids=["no server", "refused"])
       def test_a_reused_worker_without_a_usable_server_gets_the_typed_clear(world, monkeypatch, server):
           h_proc, _ = world
           h_proc.replies = {("agent", "list"): {"result": {"agents": [IDLE_WORKER]}}}
           serve(monkeypatch, server)
           run_dispatch(world, reg=registry(), request=oc_req())
           typed = next(c for c in h_proc.calls if c[1:3] == ["agent", "prompt"])
           assert typed[3:5] == ["builder", "/clear"] and "--wait" not in typed


       def test_a_blocked_opencode_worker_gets_no_server_call(world, monkeypatch):
           h_proc, _ = world
           h_proc.replies = {
               ("agent", "list"): {"result": {"agents": [{**IDLE_WORKER, "agent_status": "blocked"}]}},
               ("agent", "read"): "Allow this command?\n",
           }
           asked = serve(monkeypatch, StubServer())
           result = run_dispatch(world, reg=registry(), request=oc_req())
           assert result["error"] == "agent_blocked"
           assert asked == [], "D27: neither the server nor the keyboard"
           assert not h_proc.called_with("agent", "prompt")

`tests/test_dispatch_await.py`:

1. Importe: `from lean_herdr import opencode as opencode_module` vor `from lean_herdr.dispatch import (`;
   `WAKE_PROMPT,` in die Liste von `from lean_herdr.dispatch import (` (nach `ORCHESTRATOR_AGENT,`);
   `from tests.doubles import FakeProc, ScriptedProc, which_stub` →
   `from tests.doubles import FakeProc, ScriptedProc, StubServer, serve, which_stub`.
2. `wait()` (`test_dispatch_await.py:49-65`): die Zeile `def wait(herdr, tmp_path, *events, …, **rest):`
   ersetzen durch die Signatur mit `kind` (so, wie `ruff format` sie umbricht):

       def wait(
           herdr,
           tmp_path,
           *events,
           timeout_ms=300_000,
           role="builder",
           worktree=None,
           kind="claude",
           **rest,
       ):

   und im `AwaitRequest` `kind="claude",` durch `kind=kind,` ersetzen.
3. Nach `test_a_dialog_that_appears_while_working_ends_the_wait_in_that_round` einfügen:

       def _open(herdr, tmp_path, **rest):
           """An opencode worker that keeps working until the deadline passes."""
           clock = iter([0.0, 0.0, 99.0])
           return wait(
               herdr,
               tmp_path,
               created(),
               ("working", WORKER, {}),
               timeout_ms=1_000,
               kind="opencode",
               now=lambda: next(clock),
               **rest,
           )


       def test_an_opencode_worker_is_rung_over_its_server(herdr, tmp_path, monkeypatch):
           _, proc = herdr
           server = StubServer()
           serve(monkeypatch, server)
           assert _open(herdr, tmp_path)["error"] == "no_reply"
           assert server.calls == [("prompt", WAKE_PROMPT.format(task_id=TASK_ID))]
           assert not proc.called_with("agent", "prompt"), proc.flat()


       def test_an_appended_ring_is_not_typed_a_second_time(herdr, tmp_path, monkeypatch):
           _, proc = herdr
           serve(monkeypatch, StubServer(prompted="appended"))
           assert _open(herdr, tmp_path)["error"] == "no_reply"
           assert not proc.called_with("agent", "prompt"), "the text stands in the prompt already"


       def test_an_opencode_worker_without_a_server_is_rung_by_keyboard(herdr, tmp_path, monkeypatch):
           _, proc = herdr
           serve(monkeypatch, None)
           _open(herdr, tmp_path)
           rings = [c for c in proc.calls if c[1:3] == ["agent", "prompt"]]
           assert len(rings) == 1 and "--wait" not in rings[0]


       def test_the_timeout_reads_the_error_over_the_server_with_the_listing_in_hand(
           herdr, tmp_path, monkeypatch
       ):
           h, proc = herdr
           entry = {"name": WORKER, "pane_id": "w1:p6", "agent_session": {"value": "ses_1"}}
           proc.replies = {("agent", "list"): {"result": {"agents": [entry]}}}
           failed = {"name": "APIError", "data": {"message": "No allowed providers", "statusCode": 404}}
           server = StubServer(history=[{"info": {"role": "assistant", "error": failed}}])
           asked = serve(monkeypatch, server)
           monkeypatch.setattr(
               opencode_module, "session_error", lambda *a: pytest.fail("the server answered")
           )
           result = _open((h, proc), tmp_path)
           assert result["error"] == "agent_error: APIError: No allowed providers (404)"
           assert ("messages", "ses_1") in server.calls
           assert asked[-1] == (WORKER, entry)


       def test_the_timeout_falls_back_to_the_session_store_without_a_server(herdr, tmp_path, monkeypatch):
           h, proc = herdr
           entry = {"name": WORKER, "pane_id": "w1:p6", "agent_session": {"value": "ses_1"}}
           proc.replies = {("agent", "list"): {"result": {"agents": [entry]}}}
           serve(monkeypatch, None)
           seen: list[tuple] = []
           monkeypatch.setattr(
               opencode_module, "session_error", lambda *a: (seen.append(a), "ProviderError: gone")[1]
           )
           result = _open((h, proc), tmp_path)
           assert result["error"] == "agent_error: ProviderError: gone"
           assert seen == [("opencode", "ses_1", ROOT)]


       def test_a_blocked_opencode_worker_is_neither_rung_over_the_server_nor_typed(
           herdr, tmp_path, monkeypatch
       ):
           h, proc = herdr
           proc.replies = {
               ("agent", "list"): {
                   "result": {"agents": [{"name": WORKER, "pane_id": "w1:p6", "agent_status": "blocked"}]}
               },
               ("agent", "read"): "Allow this command?\n",
           }
           asked = serve(monkeypatch, StubServer())
           assert _open((h, proc), tmp_path)["error"] == "agent_blocked"
           assert asked == []
           assert not proc.called_with("agent", "prompt"), proc.flat()

Run: `uv run pytest -q tests/test_dispatch.py tests/test_dispatch_await.py` — Expected: FAIL (u. a. kein
`OPENCODE_CONFIG` im Split, `/clear` getippt statt `session_new`).

### Schritt 2 — `lean_herdr/dispatch.py`

1. Importe: `from lean_herdr import llm, openrouter` (`dispatch.py:22`) →
   `from lean_herdr import llm, opencode, openrouter`; die Zeile
   `from lean_herdr.export import session_error, session_id_from_agent_list` (`dispatch.py:30`) entfällt;
   im Block `from lean_herdr.herdr import (` (`dispatch.py:31-36`) entfällt `start_agent,`.
2. Zweig „vorhandener Agent“ (`dispatch.py:308-310`) — die zwei Kommentarzeilen und
   `herdr.agent_prompt(name, "/clear", wait=False)` ersetzen durch:

               # Reset between two tasks: `session_new` over the pane's server, else /clear
               # typed. Either caps the context at the base load and triggers NO lifecycle
               # change (H4).
               opencode.clear(herdr, req.kind, name, existing)

3. Zweig „neuer Pane“: direkt nach `else:` (`dispatch.py:311`), vor `pane = (`, einfügen:

               # opencode only: a password and a port for the pane's server. The config
               # path rides on the split's env below; the password never does.
               launch = opencode.NO_SERVER
               if req.kind == "opencode":
                   launch = opencode.prepare(name, opencode.config_path(req.role))

   und im `env={…}` des Splits nach `AGENT_ENV: name,` (`dispatch.py:328`) die Zeile `**launch.env,`.
4. Den Block ab `if bin_dir.is_dir() and not herdr.pane_run(` bis
   `return _result(False, pane, None, error="pane_run_failed")` (`dispatch.py:341-344`) ersetzen durch:

               # The password line follows the PATH line, both before the start; either
               # failing starts no agent.
               typed = [f'export PATH={shlex.quote(str(bin_dir))}:"$PATH"'] if bin_dir.is_dir() else []
               for line in typed + ([launch.setup] if launch.setup else []):
                   if not herdr.pane_run(pane, line):
                       return _result(False, pane, None, error="pane_run_failed")

   (Der Kommentar über `bin_dir` bleibt stehen.)
5. `started = start_agent(` / `herdr,` / `name,` (`dispatch.py:345-347`) ersetzen durch:

               started = opencode.start(
                   herdr,
                   name,
                   launch,
                   retry=True,
                   verify_timeout_s=cfg.ready_timeout_s,

   (die Schlüsselargumente `kind=` … `blocked=` bleiben). Im Kommentar unter `if not started["ok"]:` nach
   dem Satz über `agent_blocked` ergänzen:
   `` `opencode_no_server` is a server that stayed silent through two starts. ``
6. `await_task`, Klingel (`dispatch.py:579`):
   `herdr.agent_prompt(name, WAKE_PROMPT.format(task_id=req.task_id), wait=False)` →
   `opencode.prompt_or_type(herdr, req.kind, name, WAKE_PROMPT.format(task_id=req.task_id))`.
7. `await_task`, Frist abgelaufen (`dispatch.py:588-592`): den Aufruf `error = session_error(` … `)`
   ersetzen durch:

           listing = herdr.agent_list()
           error = opencode.last_error(
               herdr, req.kind, name, listing, _worker_root(req.worktree, herdr=herdr, root=root)
           )

   und im Kommentar darüber nach `(H1)` ergänzen: `-- asked over the worker's server when it still has one.`

Run: `uv run pytest -q tests/test_dispatch.py tests/test_dispatch_await.py tests/test_dispatch_uncovered_paths.py` — Expected: PASS.

### Schritt 3 — Messen, prüfen, committen

@call loc("dispatch")

Expected zusätzlich: `dispatch` ≤ 672 (bzw. Ausgangswert + 10, Task 1). Sonst vor dem Commit Logik nach
`opencode.py` ziehen.

@call verify(lean_herdr/dispatch.py tests/test_dispatch.py tests/test_dispatch_await.py)
@call py_gate(lean_herdr/dispatch.py tests/test_dispatch.py tests/test_dispatch_await.py)
@call commit("lean_herdr/dispatch.py tests/test_dispatch.py tests/test_dispatch_await.py", "feat(dispatch): start, clear, ring and diagnose opencode workers through their server")
@phase-end

@phase "task-6"
## Task 6: `workspace.start_orchestrator` und `handlers`

**Files:** Modify `lean_herdr/workspace.py`, `lean_herdr/handlers.py`, `tests/test_workspace.py`, `tests/test_handlers.py`.

**Consumes:** Tasks 2–4 (`NO_SERVER`, `prepare`, `config_path`, `start`, `prompt_or_type`; `StubServer`, `serve`).

**Interfaces — Produces:**
- `start_orchestrator` (damit `workspace up` und der Tastendruck): opencode-Orchestrator mit
  `OPENCODE_CONFIG=<config_path("orchestrator")>` nur am Split, Passwort `orch.secret`, `pane_run(setup)`,
  Start über `opencode.start(…, retry=retry_on_hang, verify_timeout_s=ready_timeout_s, …)`; zusätzliche
  Antworten `{"ok": False, "error": "pane_run_failed" | "opencode_no_server", "workspace": …, "pane": …}`.
- In `start_orchestrator()` steht wörtlich
  `launch = opencode.prepare(ORCHESTRATOR_AGENT, opencode.config_path("orchestrator"))`.
- Tastendruck bei stillem Server: Notification `lean-herdr: opencode_no_server`, kein zweiter Versuch.
- `handle_inject` über `opencode.prompt_or_type(herdr, None, name, text)`.

### Schritt 1 — Tests zuerst

`tests/test_workspace.py`:

1. Importe: `import shlex` zu den Standardbibliotheks-Importen; `from lean_herdr import workspace` →
   `from lean_herdr import opencode, workspace`; nach `from lean_herdr.llm import …` die Zeile
   `from lean_herdr.opencode import CONFIG_ENV, PASSWORD_ENV, config_path, secret_path`; im Block
   `from tests.doubles import (` `Completed,` ergänzen.
2. Nach der Fixture `_project` (`test_workspace.py:32-37`) einfügen:

       @pytest.fixture(autouse=True)
       def _server_answers(monkeypatch):
           """No test here reaches a real opencode server: `verify` says yes unless a test says no."""
           monkeypatch.setattr(opencode, "verify", lambda *a, **k: True)

3. In `test_a_hung_start_is_reported_as_opencode_stuck_with_pane_and_workspace`
   (`test_workspace.py:229-233`) `workspace,` → `opencode,`; in
   `test_the_orchestrator_start_goes_through_the_shared_helper` und
   `test_a_small_budget_shrinks_the_first_attempt_with_it` (`test_workspace.py:284`, `290`, `312`, `318`)
   `workspace.start_agent` → `opencode.start_agent` und `monkeypatch.setattr(workspace, "start_agent", spy)`
   → `monkeypatch.setattr(opencode, "start_agent", spy)`.
4. Nach `test_an_empty_model_means_no_model_flag_at_all` einfügen:

       # -- opencode's server -------------------------------------------------------

       CREATED = {
           ("workspace", "list"): {"result": {"workspaces": []}},
           ("workspace", "create"): {"result": {"workspace": {"workspace_id": "w3"}}},
           ("agent", "list"): NO_AGENTS,
           # No `cwd`: a pane in ROOT would let `find_workspace` find w3 and create nothing.
           ("pane", "list"): {"result": {"panes": [{"pane_id": "w3:p1", "workspace_id": "w3"}]}},
           ("pane", "split"): SPLIT,
       }
       FOUND = {
           ("workspace", "list"): BY_WORKTREE,
           ("agent", "list"): NO_AGENTS,
           ("pane", "list"): PANES,
           ("pane", "split"): SPLIT,
       }


       def _no_waiter(*_a, **_kw):
           raise AssertionError("the waiter must not run without a server")


       def test_an_opencode_orchestrator_gets_its_config_on_the_split_only(monkeypatch):
           herdr, proc = herdr_with(monkeypatch, CREATED)
           assert core(herdr)["ok"] is True
           create = next(c for c in proc.calls if c[1:3] == ["workspace", "create"])
           split = next(c for c in proc.calls if c[1:3] == ["pane", "split"])
           assert not any(CONFIG_ENV in arg or PASSWORD_ENV in arg for arg in create), (
               "the workspace-wide env carries neither"
           )
           assert f"{CONFIG_ENV}={config_path('orchestrator')}" in split
           secret = secret_path("orch").read_text(encoding="utf-8")
           assert secret not in " ".join(" ".join(c) for c in proc.calls), "never in argv"


       def test_the_password_line_is_typed_between_split_and_start(monkeypatch):
           herdr, proc = herdr_with(monkeypatch, FOUND)
           core(herdr)
           verbs = [c[1:3] for c in proc.calls]
           run = verbs.index(["pane", "run"])
           assert verbs.index(["pane", "split"]) < run < verbs.index(["agent", "start"])
           quoted = shlex.quote(str(secret_path("orch")))
           assert proc.calls[run][3:] == ["w3:p9", f'export {PASSWORD_ENV}="$(cat {quoted})"']
           start = next(c for c in proc.calls if c[1:3] == ["agent", "start"])
           assert "--port" in start[start.index("--") :]


       def test_a_failed_password_line_is_pane_run_failed_with_pane_and_workspace(monkeypatch):
           replies = {**FOUND, ("pane", "run"): Completed(returncode=1, stderr="pane not found")}
           herdr, proc = herdr_with(monkeypatch, replies)
           assert core(herdr, waiter=_no_waiter) == {
               "ok": False,
               "error": "pane_run_failed",
               "workspace": "w3",
               "pane": "w3:p9",
           }
           assert not any(c[1:3] == ["agent", "start"] for c in proc.calls)


       @pytest.mark.parametrize(("retry", "starts"), [(True, 2), (False, 1)], ids=["up", "keystroke"])
       def test_a_silent_server_is_opencode_no_server(monkeypatch, retry, starts):
           herdr, proc = herdr_with(monkeypatch, FOUND)
           monkeypatch.setattr(opencode, "verify", lambda *a, **k: False)
           monkeypatch.setattr(opencode, "free_pane", lambda *a, **k: None)
           assert core(herdr, retry_on_hang=retry, waiter=_no_waiter) == {
               "ok": False,
               "error": "opencode_no_server",
               "workspace": "w3",
               "pane": "w3:p9",
           }
           assert len([c for c in proc.calls if c[1:3] == ["agent", "start"]]) == starts


       def test_the_server_check_gets_the_callers_budget(monkeypatch):
           herdr, _ = herdr_with(monkeypatch, FOUND)
           asked: list[float] = []
           monkeypatch.setattr(
               opencode,
               "verify",
               lambda _port, _secret, timeout_s, **k: (asked.append(timeout_s), True)[1],
           )
           core(herdr, ready_timeout_s=6.0)
           assert len(asked) == 1 and 0 < asked[0] <= 6.0


       def test_a_claude_orchestrator_gets_no_server(monkeypatch, tmp_path):
           replies = {
               ("workspace", "list"): {"result": {"workspaces": []}},
               ("agent", "list"): NO_AGENTS,
               ("pane", "list"): {"result": {"panes": [{"pane_id": "w7:p1", "workspace_id": "w7"}]}},
               ("pane", "split"): SPLIT,
           }
           herdr, proc = herdr_with(monkeypatch, replies)
           assert core(herdr, root=tmp_path, workspace_id="w7", kind="claude")["ok"] is True
           assert not any(CONFIG_ENV in " ".join(c) for c in proc.calls)
           assert not any(c[1:3] == ["pane", "run"] for c in proc.calls)
           assert not any("--port" in c for c in proc.calls)
           assert not secret_path("orch").exists()


       def test_a_running_orchestrator_draws_no_password(monkeypatch):
           replies = {
               ("workspace", "list"): BY_WORKTREE,
               ("agent", "list"): {"result": {"agents": [{"name": "orch", "pane_id": "w3:p9"}]}},
           }
           herdr, _ = herdr_with(monkeypatch, replies)
           assert core(herdr)["already_running"] is True
           assert not secret_path("orch").exists()

`tests/test_handlers.py`:

1. Im Block `from tests.doubles import (` `StubServer,` und `serve,` ergänzen.
2. In der Fixture `world` (`test_handlers.py:70-92`) nach der zweiten `monkeypatch.setattr(…which…)`-Zeile:

           # No test here reaches a real opencode server (Task 6 of plan AB).
           monkeypatch.setattr("lean_herdr.opencode.verify", lambda *a, **k: True)

3. Nach `test_inject_without_a_digest_reports_visibly` einfügen:

       def test_inject_goes_over_the_panes_server(world, monkeypatch):
           h_proc, _, tmp_path = world
           path = tmp_path / "state" / "w2:p2.md"
           path.parent.mkdir(parents=True)
           path.write_text("# lean-ctx context\n\n**Task:** keep building\n", encoding="utf-8")
           h_proc.replies = {
               ("agent", "list"): {"result": {"agents": [{"name": "builder", "pane_id": "w2:p2"}]}}
           }
           server = StubServer()
           asked = serve(monkeypatch, server)
           handlers.handle_inject(cfg(tmp_path))
           assert asked == [("builder", None)], "the inject knows no kind -- the pane decides"
           assert server.calls[0][0] == "prompt" and "keep building" in server.calls[0][1]
           assert not h_proc.called_with("agent", "prompt"), h_proc.flat()

4. Nach `test_bootstrap_starts_the_orchestrator_in_its_own_workspace` einfügen:

       def test_a_keystroke_whose_server_stays_silent_says_so(world, monkeypatch):
           h_proc, _, tmp_path = world
           h_proc.replies = {
               **STARTED,
               ("workspace", "list"): {"result": {"workspaces": []}},
               ("pane", "list"): {"result": {"panes": [{"pane_id": "w2:p1"}]}},
               ("pane", "split"): {"result": {"pane": {"pane_id": "w2:p9"}}},
           }
           monkeypatch.setattr("lean_herdr.opencode.verify", lambda *a, **k: False)
           monkeypatch.setattr(
               "lean_herdr.workspace.start_orchestrator",
               functools.partial(
                   workspace.start_orchestrator,
                   waiter=lambda *a, **k: pytest.fail("no waiter without a server"),
               ),
           )
           handlers.handle_bootstrap(
               cfg(
                   tmp_path,
                   HERDR_PLUGIN_EVENT_JSON=json.dumps(
                       {"workspace_id": "w2", "workspace": {"cwd": "/repo"}}
                   ),
               )
           )
           note = next(c for c in h_proc.calls if c[1:3] == ["notification", "show"])
           assert "lean-herdr: opencode_no_server" in note
           assert len([c for c in h_proc.calls if c[1:3] == ["agent", "start"]]) == 1, (
               "no second attempt from Herdr's handler process"
           )

Run: `uv run pytest -q tests/test_workspace.py tests/test_handlers.py` — Expected: FAIL (kein `OPENCODE_CONFIG`,
kein `pane run`, Inject getippt).

### Schritt 2 — `lean_herdr/workspace.py`

1. Importe: nach `from lean_herdr.bus import BusError, canonical_root` die Zeile
   `from lean_herdr import opencode`; im Block `from lean_herdr.herdr import (` (`workspace.py:27-32`) entfällt
   `start_agent,`.
2. `pane = herdr.pane_split(root, pane=anchor, env=env)` (`workspace.py:222`) ersetzen durch:

           # opencode only: a password and a port for the pane's server. The config path
           # rides on the split's env; `create_workspace` above got neither -- its env is
           # workspace-wide -- and the password reaches no env at all.
           launch = opencode.NO_SERVER
           if kind == "opencode":
               launch = opencode.prepare(ORCHESTRATOR_AGENT, opencode.config_path("orchestrator"))
           pane = herdr.pane_split(root, pane=anchor, env={**env, **launch.env})

3. Nach dem Block `if not pane: return {…"pane_split_failed"…}` (`workspace.py:223-224`) einfügen:

           if launch.setup and not herdr.pane_run(pane, launch.setup):
               return {"ok": False, "error": "pane_run_failed", "workspace": target, "pane": pane}

4. `started = start_agent(` / `herdr,` / `ORCHESTRATOR_AGENT,` (`workspace.py:238-240`) ersetzen durch:

           started = opencode.start(
               herdr,
               ORCHESTRATOR_AGENT,
               launch,
               retry=retry_on_hang,
               verify_timeout_s=ready_timeout_s,

   (die Schlüsselargumente bleiben). Im Kommentar unter `if not started["ok"]:` den Satzanfang
   `Three failures, three names,` durch `Four failures, four names,` ersetzen und vor `All carry the pane,`
   einfügen: `` `opencode_no_server` is a server that stayed silent -- twice for `up`, once for the keystroke,
   whose agent keeps running without one. ``

### Schritt 3 — `lean_herdr/handlers.py`

In `handle_inject` die Zeile `herdr.agent_prompt(name, path.read_text(encoding="utf-8"), wait=False)`
(`handlers.py:183`) ersetzen durch:

        # Imported on the call: every plugin event imports this module, and only this
        # gesture talks to a pane's server. `None`: which runtime the pane runs is not
        # known here -- a pane with a server of ours gets it over the server, every
        # other one typed, as before.
        from lean_herdr.opencode import prompt_or_type

        prompt_or_type(herdr, None, name, path.read_text(encoding="utf-8"))

Run: `uv run pytest -q tests/test_workspace.py tests/test_handlers.py` — Expected: PASS.

### Schritt 4 — Messen, prüfen, committen

@call loc("workspace handlers")
@call verify(lean_herdr/workspace.py lean_herdr/handlers.py tests/test_workspace.py tests/test_handlers.py)
@call py_gate(lean_herdr/workspace.py lean_herdr/handlers.py tests/test_workspace.py tests/test_handlers.py)
@call commit("lean_herdr/workspace.py lean_herdr/handlers.py tests/test_workspace.py tests/test_handlers.py", "feat(workspace): give the orchestrator a server of its own, and inject through a pane's server")
@phase-end

@phase "task-7"
## Task 7: README, INSTALL, Abschlussmessung

**Files:** Modify `README.md`, `INSTALL.md`.

**Consumes:** Tasks 2–6 auf dem Branch dieses Plans; BASE aus Task 1.

@call recall_context("lean-herdr AB measurements BASE")

### Schritt 1 — README

`README.md`: nach dem Abschnitt `### Dialogs in worker panes` (endet `README.md:90`), vor
`## The work-order path`, einfügen:

    ### A server in each opencode pane

    Every opencode pane lean-herdr starts -- a worker through `dispatch`, the orchestrator through
    `workspace up` or the keystroke -- runs with a server of its own: a random password per pane in
    `<lean-ctx data dir>/lean-herdr/opencode/<agent>.secret` (the file 0600, the directory 0700) and a
    free port per start (`--port`). The password reaches opencode through one line typed into the
    pane's shell, `export OPENCODE_SERVER_PASSWORD="$(cat …)"`, never through `argv`, an environment
    variable of the workspace or the scrollback.

    After the start, `dispatch` and `workspace up` ask the server (`GET /global/health`). A server that
    stays silent -- opencode hangs without a word on a port someone else took -- gets one more start in
    the same pane on a new port; a second silence answers `{"ok": false, "error": "opencode_no_server"}`.
    The keystroke tries once and shows `lean-herdr: opencode_no_server`; the orchestrator then runs
    without a server.

    Over the server go `/clear` between two orders (`session_new`), the bell of `dispatch --await`, the
    look into the worker's session after the timeout, and the plugin's digest injection. Without a
    server -- a claude pane, a password file that is gone, an instance started by hand -- each takes the
    path from before: `/clear` and the bell typed through `herdr agent prompt`, the error read out of
    opencode's own `opencode.db`. A worker waiting in a dialog gets neither.

### Schritt 2 — INSTALL

`INSTALL.md`:

1. In der Tabelle „Runtime dependencies“ die Zeile `opencode` (`INSTALL.md:23`) ersetzen durch:

       | `opencode` >= 1.18.29 | orchestrator and reviewer; lean-herdr talks to each pane's server (measured on 1.18.29) | see the opencode project |

2. Vor `## Updating` (`INSTALL.md:115`) einfügen:

       ## Files outside the repository

       lean-herdr keeps its state under lean-ctx's data directory -- `$LEAN_CTX_DATA_DIR`, else
       `~/.local/share/lean-ctx` on an XDG install:

       | Path | What | Mode |
       |---|---|---|
       | `lean-herdr/<repo>/orders/` | the order log of each repository | |
       | `lean-herdr/opencode/<agent>.secret` | the server password of one opencode pane | directory 0700, file 0600 |

       A pane whose password file is gone keeps working, only without its server: lean-herdr then
       types `/clear` and the bell into it, as it does for a claude pane.

### Schritt 3 — Abschlussmessung

@call loc("dispatch workspace handlers herdr opencode")

Expected zusätzlich: `dispatch` ≤ 672 (bzw. Ausgangswert + 10, Task 1), `opencode` ≤ 600.

1. Run: `git worktree add --detach /tmp/lh-ab-base BASE` (BASE aus Task 1; existiert `/tmp/lh-ab-base`
   schon: BLOCKED), dann im Repository-Root dieses Plans:

       /usr/bin/python3 - <<'EOF'
       import subprocess
       def modules(path):
           code = "import sys, lean_herdr.report; print(chr(10).join(sorted(sys.modules)))"
           # -P: without it `-c` puts the cwd -- this tree -- ahead of PYTHONPATH, and
           # the BASE run would import the new code too.
           out = subprocess.run(
               ["/usr/bin/python3", "-P", "-c", code],
               env={"PYTHONPATH": path, "PATH": "/usr/bin"},
               capture_output=True, text=True, check=True,
           ).stdout.split()
           return set(out)
       base, now = modules("/tmp/lh-ab-base"), modules(".")
       print("added", sorted(now - base))
       print("removed", sorted(base - now))
       EOF

   Expected: `added ['lean_herdr.opencode']`, `removed []` (Mess-Task 2: die Importe von `report` wachsen
   höchstens um `opencode`).
2. Run: `PYTHONPATH=. /usr/bin/python3 -X importtime -c 'import lean_herdr.report' 2>&1 | grep -E '\| lean_herdr\.report$'`
   — den cumulative-Wert neben den aus Task 1 in den Bericht.
3. Run: `git worktree remove /tmp/lh-ab-base`

### Schritt 4 — prüfen, committen

@call verify(README.md INSTALL.md)
Run: `uv run pytest -q` — Expected: PASS.
@call commit("README.md INSTALL.md", "docs: a server in each opencode pane, and where its password lives")
@phase-end

@phase "task-8"
## Task 8: Abnahme

**Files:** keine in diesem Repository. Wegwerf-Repository `~/Scripts/lh-ab-probe`.

**Consumes:** Tasks 1–7 auf dem Branch dieses Plans (BRANCH = `git branch --show-current`, WT =
`git rev-parse --show-toplevel`, beide im Worktree dieses Plans); eine laufende Herdr-Sitzung; für `orchestrator` und `builder` `model` nach Vorgabe des Betreibers,
der Builder als `kind = "opencode"` mit einem `openrouter/`-Modell.

Fehlt eine Voraussetzung: mit BLOCKED enden und sie nennen. Die Abnahme wird nicht simuliert. Existiert
`~/Scripts/lh-ab-probe` schon: BLOCKED — nichts löschen.

`DATA` meint lean-ctx' Datenverzeichnis:
`PYTHONPATH=WT /usr/bin/python3 -c 'from lean_herdr.orderlog import lean_ctx_data_dir; print(lean_ctx_data_dir())'`.

### Schritt 1 — dieses Repository

1. Run: `uv run pytest -q` — Expected: PASS.
2. Run: `uv run lean-herdr workspace check` — Expected: `"ok": true`; keine Warnung, die vor Task 2 nicht
   da war. Jede Warnung im Bericht nennen.

### Schritt 2 — den Stand installieren

Run: `uv tool install --reinstall "lean-herdr @ git+file:///home/tholo/Scripts/lean-herdr@BRANCH"`

### Schritt 3 — Wegwerf-Repository

1. `mkdir -p ~/Scripts/lh-ab-probe`; darin `uv init --package --name probe`, danach `git init -q`,
   `uv add --dev pytest ruff ty`, `git add -A`, `git commit -m "chore: empty probe project"`,
   `git branch -M main`.
2. Darin: `lean-herdr workspace init --trust-claude` — Expected: `"ok": true`. In
   `.lean-ctx/lean-herdr/config.toml` `[roles.orchestrator]` `kind = "opencode"` und `model` sowie
   `[roles.builder]` `kind = "opencode"` und `model = "openrouter/<Vorgabe des Betreibers>"` eintragen.
3. Darin: `wt config approvals add --yes`; `git add -A`; `git commit -m "chore: lean-herdr workspace"`.
4. Darin: `lean-herdr workspace check` — Expected: `"ok": true`.

### Schritt 4 — der Orchestrator

1. Darin: `lean-herdr workspace up` — Expected: `"ok": true`, `pane` P0.
2. Run: `ls -ld DATA/lean-herdr/opencode` — Expected: `drwx------`; `ls -l DATA/lean-herdr/opencode/orch.secret`
   — Expected: `-rw-------`.
3. Run: `herdr pane process-info --pane P0` — Expected: ein `argv` mit `"--port"`, `"<N0>"`;
   `herdr pane process-info --pane P0 | grep -cF "$(cat DATA/lean-herdr/opencode/orch.secret)"` → `0`.
4. Run: `curl -s -o /dev/null -w '%{http_code}\n' -u "opencode:$(cat DATA/lean-herdr/opencode/orch.secret)" http://127.0.0.1:N0/global/health`
   — Expected: `200`.
5. Run: `herdr agent read orch --source recent --lines 2000 | grep -cF "$(cat DATA/lean-herdr/opencode/orch.secret)"`
   — Expected: `0`.
6. Run: `herdr workspace list | grep -c OPENCODE_CONFIG` — Expected: `0`; Run:
   `herdr workspace list | grep -cF "$(cat DATA/lean-herdr/opencode/orch.secret)"` — Expected: `0`.

### Schritt 5 — ein Worker

Alle Befehle in `~/Scripts/lh-ab-probe`, ohne den Orchestrator zu bemühen:

1. Run: `lean-herdr dispatch builder --worktree ab-probe` — Expected: `"ok": true`, `agent`
   `builder-ab-probe`, `pane` P1, `agent_id` A1.
2. Schritt 4.2–4.5 für `builder-ab-probe.secret`, P1 und den Port N1 wiederholen — dieselben Expected.
3. Run: `PYTHONPATH=WT /usr/bin/python3 -c 'from lean_herdr.herdr import Herdr; from lean_herdr import opencode; s = opencode.server_for(Herdr(), "builder-ab-probe"); print(s is not None and s.health())'`
   — Expected: `True` (der Weg, den `clear` und die Klingel nehmen, findet den Server).
4. Run: `lean-herdr dispatch builder --worktree ab-probe` (derselbe Worker) — Expected: `"ok": true`,
   `pane` P1, kein neuer Pane; `herdr agent read builder-ab-probe --source recent --lines 200` zeigt keine
   getippte Zeile `/clear`.
5. Run: `lean-herdr dispatch order --to builder-ab-probe --message "Change nothing. Report this order as done with the message: probe ok."`
   — Task-ID T aus der Antwort; Run: `lean-herdr dispatch builder --worktree ab-probe --await --task-id T --timeout-ms 180000`
   — Expected: `"ok": true`, `state` `completed` (die Klingel ging über den Server).

### Schritt 6 — Abschluss

1. Run: `lean-herdr workspace check` in `~/Scripts/lh-ab-probe` — Expected: `"ok": true`.
2. Den Worktree-Workspace mit `herdr workspace close <id>` schließen, danach `wt remove ab-probe --yes`.
   Das Wegwerf-Repository bleibt stehen; der Betreiber löscht es.

Im Bericht: die Ports N0 und N1, die Modi der Dateien, jede Abweichung, die Warnungen aus Schritt 1.2.

@call remember_decision("lean-herdr plan AB acceptance: in ~/Scripts/lh-ab-probe workspace up and dispatch gave the orchestrator and an opencode worker a server each -- password file 0600 in a 0700 directory under the lean-ctx data dir, --port in argv, health 200 with the password, the password neither in argv nor in the scrollback; a second dispatch reused the worker without a typed /clear, and dispatch --await rang it over its server to completed.")
@phase-end
