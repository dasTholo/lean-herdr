@lean-md
consumer: ai
crp: compact

@var test_cmd default="uv run pytest -q" desc="project test runner command"
@var lint_cmd default="uv run ruff check ." desc="project lint gate"
@import .lean-ctx/lean-md/plan-recipes /

@define py_gate(paths)
<!-- Python pre-commit bar: ruff format on the paths, ruff check, ty check, new files into the index, full test suite -->
1. Run: `uv run ruff check --select I --fix {{ paths }}` — sortiert die Importe (I001).
2. Run: `uv run ruff format {{ paths }}` — Expected: höchstens Leerzeilen an den Stellen, an denen ein
   Block eingefügt wurde; formatiert es mehr um, weicht der Code vom Plan ab: die Stelle im Bericht nennen.
3. Run: `uv run ruff check .` — Expected: keine Befunde.
4. Run: `uv run ty check` — Expected: keine Befunde.
5. Run: `git add --intent-to-add {{ paths }}` — trägt neue Dateien ohne Inhalt in den Index ein:
   `tests/test_language.py` liest nur `git ls-files` und prüft eine neue Datei so schon in diesem Gate,
   nicht erst in der nächsten Task. Versionierte Dateien bleiben, wie sie sind; ein Verzeichnis nimmt
   seine neuen, nicht ignorierten Dateien mit.
6. Run: `uv run pytest -q` — Expected: PASS.
@define-end

@define copies()
<!-- Re-render the checked-in template copies and the lock in THIS worktree, without the opencode warm-up -->
Nicht `uv run lean-herdr workspace init --update`: es findet seine Wurzel über
`git rev-parse --git-common-dir` und schriebe aus einem verknüpften Worktree in den Haupt-Checkout, und
sein Aufwärmen kann unter opencode 2.0 den geteilten Hintergrund-Service starten (Spec D28, §12).

1. Die Datei `/tmp/lh-copies.py` anlegen (eine vorhandene überschreiben) — mit dem Werkzeug zum Anlegen
   von Dateien, weder Heredoc noch `python -c` (die Shell-Allowlist lässt beides nicht durch):

       """Re-render this worktree's template copies and lock -- no warm-up, no main checkout."""

       import json
       from pathlib import Path

       from lean_herdr import initcmd

       initcmd._warm_opencode = lambda root, **_: False
       print(json.dumps(initcmd.workspace_init(root=Path.cwd(), update=True)))

2. Run (im Root des Worktrees dieses Plans): `uv run python /tmp/lh-copies.py`
3. Expected: eine JSON-Zeile mit `"ok": true` und `"root"` = `git rev-parse --show-toplevel` (dieser
   Worktree, nicht der Haupt-Checkout); in `templates` steht kein Eintrag `edited`, `diverged` oder
   `unknown`. Sonst: den Eintrag im Bericht nennen und mit BLOCKED enden — eine Handänderung an einer
   Kopie wird nicht überschrieben.
4. Run: `uv run pytest -q tests/test_templates.py` — Expected: PASS.
@define-end

@define loc(names)
<!-- Measure production LOC (physical minus blank, comment and docstring lines) of lean_herdr modules -->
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

@define probe_kit(dir)
<!-- The measurement helpers of Task 1 and Task 8: small scripts instead of commands the allowlist refuses -->
Die Shell-Allowlist des Controllers kennt weder `cat`, `head`, `awk`, `tr`, `sed`, `env`, `sleep`,
`kill`, `find`, `ls`, `uniq` noch `python -c`, `$(cat …)` oder `$(< …)`. Was eine Messung davon
bräuchte, erledigen kleine Skripte unter `{{ dir }}`, aufgerufen als `/usr/bin/python3 {{ dir }}/<name>.py …`
(die drei mit `lean_herdr`-Import als `uv run python {{ dir }}/<name>.py …` im Repository-Root).
Text, der über `herdr pane run P '…'` in eine Pane getippt wird, läuft in deren zsh und darf
`$(cat …)`, `jobs` und `kill %%` benutzen. Jede Datei mit dem Werkzeug zum Anlegen von Dateien
schreiben, Inhalt wörtlich:

`{{ dir }}/secret.py`:

    """secret.py NAME -- a new password in NAME.secret and a curl netrc NAME.netrc, both 0600.

    Prints nothing: the password never reaches a terminal.
    """

    import os
    import secrets
    import sys
    from pathlib import Path

    HERE = Path(__file__).parent
    name = sys.argv[1]
    token = secrets.token_urlsafe(24)
    netrc = f"machine 127.0.0.1 login opencode password {token}\n"
    for path, text in ((HERE / f"{name}.secret", token), (HERE / f"{name}.netrc", netrc)):
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)

`{{ dir }}/port.py`:

    """port.py -- a TCP port on 127.0.0.1 nobody listens on this moment."""

    import socket

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        print(probe.getsockname()[1])

`{{ dir }}/api.py`:

    """api.py PORT NAME METHOD PATH [BODY] [--out FILE] [--timeout S] [--until TEXT --poll S]

    One call to the opencode server on PORT, Basic auth as `opencode` with the password
    in NAME.secret (next to this script); NAME `-` sends none, `wrong` a wrong one.
    Prints the status, the seconds it took and the first 600 characters of the body;
    `--out` writes the whole body to FILE. With `--until`, it repeats the call every
    0.25 s until the body contains TEXT or `--poll` seconds have passed, and prints
    every body that differs from the one before.
    """

    import argparse
    import base64
    import time
    import urllib.error
    import urllib.request
    from pathlib import Path

    HERE = Path(__file__).parent
    parser = argparse.ArgumentParser()
    for name in ("port", "name", "method", "path"):
        parser.add_argument(name)
    parser.add_argument("body", nargs="?")
    parser.add_argument("--out")
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument("--until")
    parser.add_argument("--poll", type=float, default=0.0)
    args = parser.parse_args()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


    def call() -> tuple[int, bytes]:
        data = args.body.encode() if args.body else None
        url = f"http://127.0.0.1:{args.port}{args.path}"
        request = urllib.request.Request(url, data=data, method=args.method)
        if data is not None:
            request.add_header("Content-Type", "application/json")
        if args.name != "-":
            secret = "wrong" if args.name == "wrong" else (HERE / f"{args.name}.secret").read_text()
            token = base64.b64encode(f"opencode:{secret.strip()}".encode()).decode()
            request.add_header("Authorization", f"Basic {token}")
        try:
            with opener.open(request, timeout=args.timeout) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as error:
            return error.code, error.read()
        except OSError as error:
            return 0, str(error).encode()


    start, last = time.monotonic(), None
    while True:
        status, raw = call()
        took = time.monotonic() - start
        if raw != last:
            print(status, f"{took:.2f}s", raw[:600].decode(errors="replace"), flush=True)
            last = raw
        done = not args.until or args.until.encode() in raw
        if done or took >= args.poll:
            break
        time.sleep(0.25)
    if args.out:
        Path(args.out).write_bytes(raw)

`{{ dir }}/delay.py`:

    """delay.py SECONDS -- waits; the shell's `sleep` is not on the allowlist."""

    import sys
    import time

    time.sleep(float(sys.argv[1]))

`{{ dir }}/timed.py`:

    """timed.py CMD [ARG ...] -- runs CMD; prints its output, its exit code and how long it took."""

    import subprocess
    import sys
    import time

    start = time.monotonic()
    proc = subprocess.run(sys.argv[1:], capture_output=True, text=True)
    print(proc.stdout.strip(), proc.stderr.strip(), sep="\n")
    print(f"exit {proc.returncode} after {time.monotonic() - start:.2f}s")

`{{ dir }}/status.py`:

    """status.py AGENT SECONDS -- `herdr agent list` every 0.25 s; prints each new status of AGENT.

    Ends at SECONDS, or once the agent was `working` and is `done` or `idle` again.
    """

    import json
    import subprocess
    import sys
    import time

    name, limit = sys.argv[1], float(sys.argv[2])
    start, last, worked = time.monotonic(), None, False
    while time.monotonic() - start < limit:
        out = subprocess.run(["herdr", "agent", "list"], capture_output=True, text=True).stdout
        agents = (json.loads(out or "{}").get("result") or {}).get("agents") or []
        entry = next((a for a in agents if a.get("name") == name), {})
        status = entry.get("agent_status", "absent")
        if status != last:
            print(f"{time.monotonic() - start:6.2f}s {status}", flush=True)
            last = status
        worked = worked or status == "working"
        if worked and status in ("done", "idle"):
            break
        time.sleep(0.25)

`{{ dir }}/procs.py`:

    """procs.py PID -- the process tree under PID out of /proc, one `pid argv` line each.

    Children are read per thread: Bun hangs them under /proc/<pid>/task/<tid>/children.
    """

    import sys
    from pathlib import Path


    def children(pid: int) -> list[int]:
        found: set[int] = set()
        for task in Path(f"/proc/{pid}/task").glob("*"):
            try:
                found.update(int(child) for child in (task / "children").read_text().split())
            except OSError:
                continue
        return sorted(found)


    def show(pid: int, depth: int = 0) -> None:
        try:
            argv = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
        except OSError:
            return
        words = " ".join(a.decode(errors="replace") for a in argv if a)
        print("  " * depth + f"{pid} {words}")
        for child in children(pid):
            show(child, depth + 1)


    show(int(sys.argv[1]))

`{{ dir }}/serves.py`:

    """serves.py -- every `opencode serve ... --hostname 127.0.0.1` on this machine: `pid argv`."""

    from pathlib import Path

    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit():
            continue
        try:
            argv = [a.decode(errors="replace") for a in (proc / "cmdline").read_bytes().split(b"\0")]
        except OSError:
            continue
        if "serve" in argv and "127.0.0.1" in argv and any("opencode" in a for a in argv):
            print(proc.name, " ".join(a for a in argv if a))

`{{ dir }}/stop.py`:

    """stop.py PID -- SIGTERM to PID; the shell's `kill` is not on the allowlist."""

    import os
    import signal
    import sys

    os.kill(int(sys.argv[1]), signal.SIGTERM)

`{{ dir }}/config.py`:

    """config.py FILE SLUG -- an OPENCODE_CONFIG that allows the OpenRouter model SLUG no provider.

    A prompt with that model then fails with "No allowed providers ..." and costs 0 $.
    """

    import json
    import sys
    from pathlib import Path

    block = {"options": {"provider": {"only": ["does-not-exist-xyz"]}}}
    config = {"provider": {"openrouter": {"models": {sys.argv[2]: block}}}}
    Path(sys.argv[1]).write_text(json.dumps(config), encoding="utf-8")

`{{ dir }}/db.py`:

    """db.py [SESSION ...] -- opencode.db, read-only: the tables lean-herdr reads, and SESSIONs.

    Without `immutable`, so what still sits in the WAL counts too. opencode 2.0 writes
    `session_v2` and `session_message`; `session`, `message` and `part` stay as 1.x left them.
    """

    import json
    import sqlite3
    import sys
    from pathlib import Path

    db = Path.home() / ".local" / "share" / "opencode" / "opencode.db"
    con = sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True)
    for table in ("session_v2", "session_message"):
        print(table, [row[1] for row in con.execute(f"PRAGMA table_info({table})")])
    newest = "SELECT model FROM session_v2 ORDER BY time_created DESC LIMIT 1"
    print("session_v2.model", con.execute(newest).fetchone())
    row = con.execute(
        "SELECT data FROM session_message WHERE type = 'assistant'"
        " AND json_extract(data, '$.tokens') IS NOT NULL ORDER BY time_created DESC LIMIT 1"
    ).fetchone()
    data = json.loads(row[0]) if row else {}
    print("assistant", sorted(data), data.get("tokens"), data.get("time"))
    for session in sys.argv[1:]:
        row = con.execute(
            "SELECT agent, model, directory, time_created FROM session_v2 WHERE id = ?", (session,)
        ).fetchone()
        print(session, row)

`{{ dir }}/errshape.py`:

    """errshape.py SESSION FILE -- where the error of SESSION stands, and whether find_error finds it.

    FILE: the body of `GET /api/session/SESSION/message` (api.py --out). Run with
    `uv run python` in the repository root, so `lean_herdr` imports. Reads opencode.db
    twice: as `export.opencode_messages` does (`immutable=1`) and without `immutable`.
    """

    import json
    import sqlite3
    import sys
    from pathlib import Path

    from lean_herdr.export import OPENCODE_DB, find_error, opencode_messages

    session, body = sys.argv[1], json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
    api = body.get("data") if isinstance(body, dict) else None
    print("api cursor", body.get("cursor") if isinstance(body, dict) else None)
    print("api find_error", find_error(api))
    con = sqlite3.connect(f"{OPENCODE_DB.as_uri()}?mode=ro", uri=True)
    query = "SELECT data FROM message WHERE session_id = ? ORDER BY time_created"
    live = [json.loads(row[0]) for row in con.execute(query, (session,))]
    print("db find_error, immutable", find_error(opencode_messages(session)))
    print("db find_error, without immutable", find_error(live))
    for source, entries in (("api", api or []), ("db", live)):
        for entry in entries:
            if "error" in json.dumps(entry).lower():
                print(source, "entry", json.dumps(entry)[:800])

`{{ dir }}/agentid.py`:

    """agentid.py NAME [SECONDS] -- NAME's lean-ctx agent id as dispatch's waiter resolves it.

    Run with `uv run python` in the repository root. Prints the id (or None) and the
    seconds it took.
    """

    import sys
    import time

    from lean_herdr.dispatch import wait_for_agent_id
    from lean_herdr.herdr import Herdr

    start = time.monotonic()
    limit = float(sys.argv[2]) if len(sys.argv) > 2 else 15.0
    agent_id = wait_for_agent_id(Herdr(), sys.argv[1], timeout_s=limit)
    print(agent_id, f"{time.monotonic() - start:.2f}s")

`{{ dir }}/datadir.py`:

    """datadir.py -- lean-ctx's data directory as lean-herdr resolves it. Run with `uv run python`."""

    from lean_herdr.orderlog import lean_ctx_data_dir

    print(lean_ctx_data_dir())

`{{ dir }}/mode.py`:

    """mode.py PATH ... -- the permission bits of each PATH, octal; `ls` is not on the allowlist."""

    import sys
    from pathlib import Path

    for name in sys.argv[1:]:
        path = Path(name)
        print(oct(path.stat().st_mode & 0o777) if path.exists() else "missing", name)

Run: `/usr/bin/python3 -m py_compile {{ dir }}/secret.py {{ dir }}/port.py {{ dir }}/api.py {{ dir }}/delay.py {{ dir }}/timed.py {{ dir }}/status.py {{ dir }}/procs.py {{ dir }}/serves.py {{ dir }}/stop.py {{ dir }}/config.py {{ dir }}/db.py {{ dir }}/errshape.py {{ dir }}/agentid.py {{ dir }}/datadir.py {{ dir }}/mode.py`
— Expected: keine Ausgabe.
@define-end

@define import_kit(dir)
<!-- Mess-Task 2: which modules `import lean_herdr.report` loads, and how long it takes -->
Zwei Skripte unter `{{ dir }}` (Verzeichnis anlegen, falls es fehlt: `mkdir -p -m 700 {{ dir }}`),
Inhalt wörtlich:

`{{ dir }}/imports.py`:

    """imports.py TREE [BASE] -- how many modules `import lean_herdr.report` loads out of TREE.

    With BASE, also which modules TREE loads beyond BASE and which it no longer loads.
    `-P`: without it `-c` puts the working directory ahead of PYTHONPATH.
    """

    import subprocess
    import sys

    CODE = "import sys, lean_herdr.report; print(chr(10).join(sorted(sys.modules)))"


    def modules(tree: str) -> set[str]:
        out = subprocess.run(
            ["/usr/bin/python3", "-P", "-c", CODE],
            env={"PYTHONPATH": tree, "PATH": "/usr/bin"},
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        return set(out.split())


    now = modules(sys.argv[1])
    print("modules", len(now))
    if len(sys.argv) > 2:
        base = modules(sys.argv[2])
        print("added", sorted(now - base))
        print("removed", sorted(base - now))

`{{ dir }}/importtime.py`:

    """importtime.py TREE -- `import lean_herdr.report` out of TREE; run it under `-X importtime`."""

    import sys

    sys.path.insert(0, sys.argv[1])

    import lean_herdr.report  # noqa: E402, F401

Run: `/usr/bin/python3 -m py_compile {{ dir }}/imports.py {{ dir }}/importtime.py` — Expected: keine Ausgabe.
@define-end

# lean-herdr Anbieterwahl, Plan AB: ein opencode-Server je Pane (opencode 2.0)

Spec: `docs/specs/2026-09-15-lean-herdr-anbieterwahl-design.md` v1.3 (Änderung v1.3; §1.2 D10–D12,
D16, D25–D32; §1.3; §2.6; §3; §4; §5; §8; §9; §10 Mess-Tasks 1, 2, 4, 5, 9, 12–17; §13; §14).
Grundsätze, die bleiben: `2026-09-01-lean-herdr-design.md` („Lebensdauer eines Arbeiters“, H4) und
`2026-09-04-lean-herdr-orchestrator-erststart-design.md` (Hänger beim ersten Bootstrap, Aufwärmen,
zweiter Versuch). Index: `docs/lean-md/plans/2026-09-18-lean-herdr-anbieterwahl.lmd.md` — dessen
Abschnitt „Übergabe AB → C“ ist der Vertrag dieses Plans: Namen, Signaturen und Semantik genau so.
Render je Task: `lean-md render docs/lean-md/plans/2026-09-18-lean-herdr-anbieterwahl-ab-server.lmd.md --phase task-N`.

**Hinweis an den Controller:** Task 1 (Messungen) und Task 8 (Abnahme) brauchen eine laufende
Herdr-Sitzung, opencode ≥ 2.0.6 mit OpenRouter-Zugang und für Task 8 den Betreiber (Modelle je
Rolle). Sie führt der Controller selbst aus, nicht ein Implementer-Subagent. Die Zeilenangaben der
Code-Tasks gelten für `main` = `b12dc40` plus die vorangehenden Tasks dieses Plans; `lean_herdr/`
und `tests/` sind dort gleich `b12dc40`.

## Goal

Mit opencode 2.0 startet `main` keinen opencode-Worker mehr: die Oberfläche kennt weder `--model`
noch `--agent` noch `--port` (Spec §2.6). Nach diesem Plan läuft in jedem opencode-Pane, den
lean-herdr startet, ein eigener `opencode serve` als Hintergrundjob der Pane-Shell — Passwort je Pane
in einer 0600-Datei, freier Port je Server. lean-herdr fragt den Server (`verify`), legt die erste
Session mit Rolle, Modell und Verzeichnis über die API an, schreibt `<agent>.session` und startet die
Oberfläche mit `--server` und `--session` darauf. Schweigt der Server oder legt er keine Session an,
gibt es einen zweiten Server auf neuem Port (nicht beim Tastendruck). Danach lebt der Arbeiter wie
bisher: `/clear`, Klingel und Inject werden getippt. `await_task` liest die Session-ID eines Auftrags
beim Server des Panes (`/api/session/active`) und sucht nach der Frist den Fehler dort, sonst in
`opencode.db`. claude-Panes starten unverändert, über denselben Startweg.

- **Task 1** — Messungen M1, M2, M5, M17, M4, M13, M9, M14, M16, M15, M12 (Controller); vor jedem Code.
- **Task 2** — `opencode.py`: Konstanten, Dateien, `free_port`, `serve_line`, `model_ref`, `Launch`, `prepare`, Client `Server`, `verify`; `StubServer`/`serve`; Datenverzeichnis je Test. Bedingt (M15): `serve_line` mit `trap`.
- **Task 3** — `server_for`, `capture_session`, `find_session` (`session_v2`), `clear`, `last_error`; `export.opencode_messages` liest `session_message` in `opencode.db` ohne `immutable` (Spec §2.6, §5).
- **Task 4** — `herdr.free_pane` öffentlich mit `INTERRUPT_KEY = "ctrl+c"`, `min_herdr_version` 0.9.1; `opencode.start` (Server, erste Session, Oberfläche; zweiter Versuch).
- **Task 5** — `dispatch`: `agent_args` für opencode leer, Start über `opencode.start`, `opencode.clear`, Session erfassen, `last_error` mit `role`/`rang_at`.
- **Task 6** — `workspace.start_orchestrator` über `opencode.start`; Tastendruck ohne zweiten Versuch (`handlers`). Bedingt (M17): `workspace init` wärmt über einen eigenen Server (Spec §4.6).
- **Task 7** — README, INSTALL, Kommentar zu leerem `model` im Config-Template, Abschlussmessung LOC und Importe.
- **Task 8** — Abnahme in einem Wegwerf-Repository (Controller).

## Architecture

```
lean_herdr/opencode.py     neu: CONFIG_ENV, PASSWORD_ENV, USER, HOST, CALL_TIMEOUT_S, SESSION_TIMEOUT_S,
                           VERIFY_INTERVAL_S, VERIFY_CALL_TIMEOUT_S, SECRET_BYTES, NO_SERVER_ERROR,
                           NO_SESSION_ERROR, KILL_JOB_LINE, files_dir, ensure_files_dir, config_path,
                           secret_path, session_path, free_port, serve_line, model_ref, Launch,
                           NO_SERVER, prepare, Server (info, health, create_session, active,
                           messages, reload), verify (Task 2); server_for, capture_session,
                           find_session, clear, last_error (Task 3); start (Task 4)
lean_herdr/export.py       ~ opencode_messages: session_message nach seq, mode=ro ohne immutable (Task 3)
lean_herdr/herdr.py        ~ INTERRUPT_KEY, _free_pane -> free_pane (Task 4)
lean_herdr/plugin/herdr-plugin.toml  ~ min_herdr_version 0.9.1 (Task 4)
lean_herdr/dispatch.py     ~ agent_args, dispatch(): prepare, pane_run, opencode.start, opencode.clear;
                           await_task(): rang_at, capture_session, last_error (Task 5)
lean_herdr/workspace.py    ~ start_orchestrator(): prepare, pane_run(setup), opencode.start (Task 6)
lean_herdr/handlers.py     ~ nur bedingt: KEYSTROKE_READY_TIMEOUT_S (Task 6, Mess-Task 13)
lean_herdr/initcmd.py      ~ nur bedingt: _warm_opencode über einen eigenen serve (Task 6, Mess-Task 17)
lean_herdr/templates/config.toml  ~ Kommentar zu leerem model; Kopie + Lock (Task 7)
tests/conftest.py          + no_user_lean_ctx_data (Task 2), opencode_server (Task 5)
tests/doubles.py           + STUB_SESSION, StubServer, serve, tui_argv, process_info (Task 2)
tests/test_opencode.py     neu (Tasks 2-4)
tests: test_export (Task 3); test_herdr (Task 4); test_dispatch, test_dispatch_await (Task 5);
       test_workspace, test_handlers, nur bedingt test_initcmd (Task 6)
README.md, INSTALL.md (Task 7)
```

Jeder Start eines Panes — opencode wie claude — läuft danach über `opencode.start`; ein claude-Pane
bekommt `opencode.NO_SERVER` und geht unverändert an `herdr.start_agent`. `dispatch.py` und
`workspace.py` importieren `start_agent` nicht mehr; Tests, die einen Start simulieren, patchen
`lean_herdr.opencode.start_agent`. Ein opencode-Start: `prepare` (Passwort-Datei, Port, `env` mit
`OPENCODE_CONFIG`, `setup`) → `pane_split(env)` → `pane_run(PATH)` (falls `bin`) → `pane_run(setup)` →
`pane_run(serve_line(port))` → `verify` → `Server.create_session` → `<agent>.session` →
`start_agent(… "--server", url, "--session", S)`.

Wiederverwendet: `herdr.start_agent`, `Herdr.pane_run`/`pane_process_info`/`agent_list`/`agent_prompt`,
`export.find_error`/`session_error`/`session_id_from_agent_list`/`OPENCODE_DB`,
`orderlog.lean_ctx_data_dir`, `dialogs.blocked_dialog`, `tests/doubles.py` (`FakeProc`, `Completed`,
`Clock`, `ScriptedProc`, `which_stub`, `agent_started`).

## Global Constraints

- Task 1 läuft vor jedem Code. Ihre BLOCKED-Bedingungen (M4, M5, M9, M12, M14, M15, M16, M17) halten
  den Plan an; die bedingten Schritte in Task 2 und 6 setzen ihre Messwerte ein.
- Die Übergabe AB → C des Index gilt wörtlich: `herdr.INTERRUPT_KEY`, `herdr.free_pane`,
  `dispatch.agent_args` (opencode → `[]`), die Konstanten, Funktionen und Klassen von `opencode.py`
  samt Signaturen. Wörtlich im Code stehen danach (Plan C ersetzt genau diese Aufrufstellen):
  in `dispatch()` `launch = opencode.NO_SERVER` / `if req.kind == "opencode":` /
  `launch = opencode.prepare(name, opencode.config_path(req.role))` und
  `opencode.clear(herdr, req.kind, name)`; in `start_orchestrator()` `launch = opencode.NO_SERVER` /
  `if kind == "opencode":` / `launch = opencode.prepare(ORCHESTRATOR_AGENT, opencode.config_path("orchestrator"))`.
- Geheimnisse (D11, §13): das Passwort steht nie in `argv`, nie im Scrollback, nie im `env` von
  `create_workspace` oder `pane_split`. Es erreicht die Shell nur über `pane_run(launch.setup)`, und
  `setup` nennt den Pfad, nie den Wert. Datei 0600, Verzeichnis 0700; `<agent>.session` 0600.
- Lebensdauer eines Arbeiters (D12, D29): `/clear` zwischen zwei Aufträgen, Klingel und Inject
  bleiben der getippte Weg von `main` (`agent_prompt(…, wait=False)`, H4). Kein Prompt über die
  Server-API, kein Neustart der Oberfläche je Auftrag. `server_for` liest die Session nie aus `--session`
  im `argv`.
- `opencode_no_server` und `opencode_no_session` sind erst nach dem zweiten Server fatal (`dispatch`,
  `workspace up`: `ok: false`); der Tastendruck versucht einmal und meldet es als Notification (D16).
- Blockade (D27): ein blockierter Agent bekommt weder `/clear` noch Klingel noch einen Server-Aufruf;
  die Prüfung bleibt vor `opencode.clear` und in jeder Runde von `await_task` vor der Klingel;
  `capture_session` läuft nur danach und liest nur.
- `lean_herdr/opencode.py` importiert nur stdlib, `herdr`, `export` und `orderlog`, nie
  `lean_herdr.providers` (D26). `handlers` importiert `opencode` nicht auf Modulebene.
- `dispatch.py` höchstens 672 Produktions-LOC nach Task 5 und am Ende (Index, Budget); `opencode.py`
  höchstens 600.
- Tests rufen weder echtes opencode noch Herdr noch das Netz; ein `StubServer` auf 127.0.0.1 im
  Test-Thread ist erlaubt. Kein Test schreibt ins echte lean-ctx-Datenverzeichnis (`tests/conftest.py`,
  Task 2) oder liest das echte `opencode.db` (Tests patchen `find_session`/`session_error` oder geben
  `db_path`). Ausnahmen: Task 1 und Task 8.
- Kein Schritt außer Task 1 und Task 8 ruft `lean-herdr workspace init`: Kopie und Lock eines Templates
  schreibt `@call copies()` in den Worktree dieses Plans, ohne Aufwärmen.
- Reihenfolge: Task 1 → 2 → 3 → 4 → 5 → 6 → 7 → 8.
- Nicht-Ziele (§12, §15): keine Anbieterwahl, keine `load_log`-Zeile, keine Datenbank, kein
  `location/reload`-Aufruf im Ablauf (nur der Client `Server.reload` für Plan C); kein Schreiben in
  `opencode.db`, kein `PATCH /config`; weder der geteilte Hintergrund-Service noch `--standalone`;
  keine Aufräumung von `.secret`/`.session` (Plan D); `initcmd` (Aufwärmen) ändert sich nur im
  bedingten Schritt von Task 6 (M17, Spec §4.6).

@phase "task-1"
## Task 1: Messungen M1, M2, M5, M17, M4, M13, M9, M14, M16, M15, M12

**Files:** keine im Repository. Wegwerf-Orte: `/tmp/lh-ab-probe` (Hilfsskripte, Passwörter, Logs) und
das Wegwerf-Repository R = `~/Scripts/lh-ab-m17` (absolut geschrieben, wo ein Befehl es braucht).

**Consumes:** eine laufende Herdr-Sitzung (`herdr workspace list` antwortet), `opencode`, `curl`,
`jq`, `/usr/bin/python3` und `lean-herdr` auf dem PATH; WT = `git rev-parse --show-toplevel` dieses
Repositorys. MODEL = ein `openrouter/<slug>`-Modell, das opencode mit dem OpenRouter-Zugang des
Betreibers bedient (etwa das `model` von `[roles.builder]` aus `.lean-ctx/lean-herdr/config.toml`),
SLUG = MODEL ohne `openrouter/`. Kosten: M9 zwei kurze Prompts auf MODEL; M14 und M16 scheiternde
Prompts zu 0 $ (M16 einen kurzen Prompt nur im BLOCKED-Fall).

Existiert `/tmp/lh-ab-probe` oder R schon: mit BLOCKED enden — nichts löschen, was diese Task nicht
angelegt hat. Kein Schritt ruft `opencode debug config` oder `opencode api`: beide starten den
geteilten Hintergrund-Service. Passwörter stehen nur in Dateien; kein Befehl nennt einen Wert.
P1, P2, … sind Pane-IDs aus `result.pane.pane_id` der jeweiligen `herdr pane split`-Antwort; PORT1,
PORT2, … Zahlen aus `port.py`; S… Session-IDs aus `data.id`. Jeden Messwert, der unten „festhalten“
heißt, in den Bericht.

### Schritt 1 — Hilfsskripte

Run: `mkdir -m 700 /tmp/lh-ab-probe`

@call probe_kit(/tmp/lh-ab-probe)

@call import_kit(/tmp/lh-ab-probe)

### Schritt 2 — M1, M2: Ausgangsstand

Run: `git rev-parse HEAD` — diesen Commit als BASE festhalten (Task 7 vergleicht gegen ihn).

@call loc(__init__ __main__ bus catalog checkcmd cli config dialogs digest dispatch export handlers herdr initcmd join leanctx llm openrouter ordercmd orderlog orders plan plancmd planrun report settings templating workspace worktree)

Expected zusätzlich: `dispatch 662`, `sum 5624` (gemessen am 2026-09-18 auf `b12dc40`). Weicht
`dispatch` ab: das Budget dieses Plans ist der gemessene Wert + 10 statt 672; die Abweichung in den
Bericht.

Run, dreimal: `/usr/bin/python3 -X importtime /tmp/lh-ab-probe/importtime.py WT 2>&1 | grep -E '\| lean_herdr\.report$'`
— je genau eine Zeile; den Median der cumulative-Werte (µs, mittlere Spalte) festhalten. Expected:
um 62 000 µs (warm, gemessen am 2026-09-18).

Run: `/usr/bin/python3 /tmp/lh-ab-probe/imports.py WT` — Expected: `modules 188`.

### Schritt 3 — M5: Versionen und Speicherform

1. Run: `opencode --version` — Expected: `2.0.6` oder eine spätere 2.0.x; festhalten. Run:
   `herdr --version` — Expected: 0.9.1 oder später.
2. Run: `opencode --help` — Expected: die Oberfläche nennt `--server` und `--session`. Fehlt eines:
   BLOCKED.
3. Run: `opencode service status` — den Zustand als S0 festhalten (Schritt 11 stellt ihn wieder her).
4. Run: `/usr/bin/python3 /tmp/lh-ab-probe/db.py` — Expected (Spec §2.6): `session_v2` hat die
   Spalten `id`, `agent`, `model`, `directory` und `time_created`; `session_message` hat `session_id`,
   `type`, `seq`, `time_created` und `data`; `session_v2.model` ist JSON mit `id` und `providerID`;
   `assistant` trägt `tokens` (mit `input`, `output`, `reasoning`, `cache`), `cost` und `time` mit
   `created`/`completed`. Fehlt eine der fünf `session_v2`-Spalten: BLOCKED (`find_session` liest
   sie). Weicht eine andere Form ab oder ist die Version nicht 2.0.6: die Ausgabe in den Bericht (Plan
   C und D lesen diese Felder).

### Schritt 4 — M17: erster Bootstrap eines Projekts mit Projekt-Plugin

1. Run: `mkdir ~/Scripts/lh-ab-m17`, `git -C ~/Scripts/lh-ab-m17 init -q`,
   `git -C ~/Scripts/lh-ab-m17 commit -q --allow-empty -m "chore: probe"`.
2. Run: `opencode service status` — S1 festhalten. Run: `cd ~/Scripts/lh-ab-m17 && lean-herdr workspace init`
   — Expected: `"ok": true`; `warmed` festhalten (`true`: `init` hat opencode einmal abgebrochen
   gebootstrappt). Run: `opencode service status` — S2 festhalten. S1 `stopped` und S2 läuft: das
   Aufwärmen von `init` startet unter 2.0 den geteilten Service — im Bericht nennen; Task 6 wendet dann
   ihren bedingten Schritt 4 an (Spec §4.6).
3. Run: `/usr/bin/python3 /tmp/lh-ab-probe/secret.py m17`; Run: `/usr/bin/python3 /tmp/lh-ab-probe/port.py` → PORT1.
4. Run: `herdr pane split --current --direction right --cwd R --no-focus --env OPENCODE_CONFIG=/tmp/lh-ab-probe/none.json` → P1
   (die Datei gibt es nicht — wie bei einer Rolle ohne Soll-Rangfolge).
5. Run: `herdr pane run P1 'export OPENCODE_SERVER_PASSWORD="$(cat /tmp/lh-ab-probe/m17.secret)"'`
6. Run: `herdr pane run P1 'opencode serve --hostname 127.0.0.1 --port PORT1 > /tmp/lh-ab-probe/m17-serve.log 2>&1 &'`
   — wie `serve_line`, nur mit Log-Datei statt `/dev/null`.
7. Run: `/usr/bin/python3 /tmp/lh-ab-probe/api.py PORT1 m17 GET /api/info --until version --poll 120`
   — die Sekunden bis 200 als T_serve_kalt festhalten. Kein 200 in 120 s: der Hänger sitzt im
   Server-Start.
8. Run: `/usr/bin/python3 /tmp/lh-ab-probe/api.py PORT1 m17 POST /api/session '{"agent":"orchestrator","location":{"directory":"R"}}' --timeout 12`
   — Status, Sekunden (T_session_kalt) und `data.id` = S17 festhalten. Die Frist ist die des Codes
   (`SESSION_TIMEOUT_S` = 12 s): keine Antwort darin gilt wie für `opencode.start` als Hänger in
   `POST /api/session`, und der Abbruch in 4.11 geschieht zum selben Zeitpunkt wie im Code.
9. Run: `/usr/bin/python3 /tmp/lh-ab-probe/timed.py herdr agent start m17 --kind opencode --pane P1 --timeout 120000 -- --server http://127.0.0.1:PORT1 --session S17`
   — Exit und Sekunden (T_tui_kalt) festhalten. Exit ≠ 0 nach der vollen Frist: der Hänger sitzt in
   der Oberfläche.
10. Run: `herdr agent read m17 --source recent --lines 5` — die Fußzeile festhalten; Run:
    `grep -n -i plugin /tmp/lh-ab-probe/m17-serve.log` — was „N plugins failed“ bedeutet, aus den
    Zeilen ablesen und in den Bericht.
11. Hing einer der Schritte 7–9: den zweiten Versuch so, wie der Code ihn macht.
    - Hing 7 oder 8 (Server oder erste Session) — der zweite Versuch von `opencode.start`: Run:
      `herdr pane run P1 'kill %% 2>/dev/null'`; mit PORT2 aus `port.py` die Schritte 6–9 im selben
      Pane wiederholen (Log `m17-serve2.log`) und die Zeiten des zweiten Versuchs festhalten.
    - Hing 9 (Oberfläche) — der zweite Versuch von `start_agent` (`opencode_stuck`) gegen denselben
      Server und dieselbe Session: wie `free_pane` Run: `herdr pane send-keys P1 ctrl+c`,
      `/usr/bin/python3 /tmp/lh-ab-probe/delay.py 3`, `herdr pane send-keys P1 ctrl+c`, `delay.py 3`;
      dann nur Schritt 9 gegen PORT1 und S17 wiederholen und die Zeit festhalten. Trägt er nicht:
      zusätzlich einen vollständigen Neustart wie bei 7/8 probieren und festhalten, ob erst dieser
      trägt.

Ergebnis: ob und wo der erste Bootstrap hängt, und ob der zweite Versuch trägt. Trägt der zweite Versuch
so, wie ihn der Code an dieser Stelle macht — `opencode.start` für Server und erste Session,
`start_agent` für die Oberfläche —, braucht der Plan keine Änderung. Hängt auch er, oder trägt bei einem
Hänger in 9 erst der vollständige Neustart: BLOCKED (D32 — der zweite Versuch gehört dann an eine andere
Stelle, etwa nach `opencode.start`). T_session_kalt ohne Hänger festhalten — Schritt 6 legt damit
`SESSION_TIMEOUT_S` fest; lag T_session_kalt nahe an 12 s, im Bericht nennen.

Hing einer der Schritte 7–9, obwohl 4.2 `warmed: true` meldete, oder startete das Aufwärmen in 4.2 den
geteilten Service (S1 `stopped`, S2 läuft): Task 6 wendet ihren bedingten Schritt 4 an — `init` wärmt
dann über einen eigenen `serve` statt über `opencode debug` (Spec §4.6). Sonst bleibt `initcmd`, wie es
ist.

### Schritt 5 — M4: Passwort, Server und Oberfläche an P1

Am Pane mit dem laufenden Agent `m17` (hing in 4.11 Schritt 7 oder 8, dann der zweite Server auf PORT2
statt PORT1 und dessen Session statt S17). Die Probe hat vor dem `export` (4.5) nicht die `PATH`-Zeile
aus TP2 getippt, die Spec §10.4 nennt: sie ändert nur `PATH`, und gemessen wird hier, ob das Passwort
aus der Datei den Server erreicht und weder im Scrollback noch in `process-info` steht.

1. Run: `curl -s -o /dev/null -w '%{http_code}\n' --netrc-file /tmp/lh-ab-probe/m17.netrc http://127.0.0.1:PORT1/api/info`
   — Expected: `200`. Ohne `--netrc-file …` — Expected: `401`. Mit `-u opencode:wrong` — Expected: `401`.
2. Run: `herdr agent read m17 --source recent --lines 2000 | grep -cFf /tmp/lh-ab-probe/m17.secret`
   — Expected: `0`.
3. Run: `herdr pane process-info --pane P1 | grep -cFf /tmp/lh-ab-probe/m17.secret` — Expected: `0`.
4. Run: `herdr pane process-info --pane P1 | jq -c '.result.process_info.foreground_processes[].argv'`
   — Expected: ein `argv` mit `"--server"`, `"http://127.0.0.1:PORT1"`, `"--session"` und `"S17"` als je
   eigenem Element (die Form, die `server_for` liest).
5. Run: `herdr agent list | jq -c '.result.agents[] | select(.name == "m17") | {agent_status, agent_session}'`
   — Expected: `agent_session` ist `null` (Spec §2.6).

Kein `200` in 5.1, das Passwort in 5.2 oder 5.3, oder ein `argv` anderer Form in 5.4: BLOCKED.
Danach Run: `herdr pane close P1` — jeder offene Split halbiert den Pane des Controllers, und M16 und
M9 brauchen eine Oberfläche in normaler Breite.

### Schritt 6 — M13: Dauern im warmen Projekt

1. Run: `/usr/bin/python3 /tmp/lh-ab-probe/secret.py m13`; PORT3 aus `port.py`.
2. Run: `herdr pane split --current --direction right --cwd R --no-focus --env OPENCODE_CONFIG=/tmp/lh-ab-probe/none.json` → P2;
   Run: `herdr pane run P2 'export OPENCODE_SERVER_PASSWORD="$(cat /tmp/lh-ab-probe/m13.secret)"'`;
   Run: `herdr pane run P2 'opencode serve --hostname 127.0.0.1 --port PORT3 > /dev/null 2>&1 &'`
3. Run: `/usr/bin/python3 /tmp/lh-ab-probe/api.py PORT3 m13 GET /api/info --until version --poll 60` → T_serve_warm.
4. Run: `/usr/bin/python3 /tmp/lh-ab-probe/api.py PORT3 m13 POST /api/session '{"agent":"orchestrator","location":{"directory":"R"}}' --timeout 120`
   → T_session_warm, S13.
5. Run: `/usr/bin/python3 /tmp/lh-ab-probe/timed.py herdr agent start m13 --kind opencode --pane P2 --timeout 60000 -- --server http://127.0.0.1:PORT3 --session S13`
   → T_tui_warm.
6. Run (in WT): `uv run python /tmp/lh-ab-probe/agentid.py m13 30` → T_reg (Sekunden bis zur
   `agent_id`) und die `agent_id` festhalten.
7. Run: `herdr pane close P2`.

Festlegungen (Task 2 und Task 6 setzen sie ein):
- `SESSION_TIMEOUT_S` bleibt `12.0`, wenn T_session_kalt ohne Hänger ≤ 8 s und T_session_warm ≤ 4 s.
  Sonst SESSION_TIMEOUT_S = aufgerundet max(1,5 × T_session_kalt ohne Hänger, 3 × T_session_warm).
- `KEYSTROKE_READY_TIMEOUT_S` bleibt `6.0`, wenn T_serve_warm + T_session_warm ≤ 5 s, T_tui_warm ≤ 5 s
  und T_reg ≤ 5 s — der Tastendruck gibt jeder der drei Phasen dieses eine Budget. Sonst
  KEYSTROKE_READY_TIMEOUT_S = aufgerundet 2 × max(T_serve_warm + T_session_warm, T_tui_warm, T_reg);
  liegt das bei 45 s oder darüber: BLOCKED (der Tastendruck säße so lange wie `workspace up`).

### Schritt 7 — M9: erste Session über die API, `active` vor und nach `/clear`

1. Run: `/usr/bin/python3 /tmp/lh-ab-probe/secret.py m9`; PORT4 aus `port.py`; P3 wie in Schritt 6.2
   (Passwort `m9.secret`, Port PORT4).
2. Run: `/usr/bin/python3 /tmp/lh-ab-probe/api.py PORT4 m9 GET /api/info --until version --poll 60`;
   Run: `/usr/bin/python3 /tmp/lh-ab-probe/api.py PORT4 m9 POST /api/session '{"agent":"builder","model":{"providerID":"openrouter","id":"SLUG"},"location":{"directory":"R"}}' --timeout 120`
   → S1.
3. Run: `herdr agent start m9 --kind opencode --pane P3 --timeout 60000 -- --server http://127.0.0.1:PORT4 --session S1`
   — Expected: Exit 0.
4. Run: `/usr/bin/python3 /tmp/lh-ab-probe/api.py PORT4 m9 GET /api/session/active` — die Form ohne
   laufende Session festhalten (A0).
5. Run: `herdr agent prompt m9 "Reply with the single word: one" && /usr/bin/python3 /tmp/lh-ab-probe/api.py PORT4 m9 GET /api/session/active --until S1 --poll 30`
   — die Form mit laufender Session festhalten (A1). Run: `/usr/bin/python3 /tmp/lh-ab-probe/status.py m9 120`
   — Expected: `working`, dann `done` oder `idle`.
6. Run: `/usr/bin/python3 /tmp/lh-ab-probe/api.py PORT4 m9 GET /api/session/S1/message --out /tmp/lh-ab-probe/m9-s1.json`;
   Run: `grep -c 'single word: one' /tmp/lh-ab-probe/m9-s1.json` — Expected: ≥ 1 (die Oberfläche zeigt S1).
7. Run: `herdr agent prompt m9 /clear` (ohne `--wait`, H4); Run: `/usr/bin/python3 /tmp/lh-ab-probe/delay.py 2`;
   Run: `/usr/bin/python3 /tmp/lh-ab-probe/api.py PORT4 m9 GET /api/session/active` — Expected: keine
   laufende Session.
8. Run: `herdr agent prompt m9 "Reply with the single word: two" && /usr/bin/python3 /tmp/lh-ab-probe/api.py PORT4 m9 GET /api/session/active --until ses_ --poll 30`
   — die neue Session S2 aus der Antwort festhalten (A2); `status.py m9 120` wie in 5.
9. Run: `/usr/bin/python3 /tmp/lh-ab-probe/db.py S1 S2` — Expected: beide Zeilen mit `agent` =
   `builder`, demselben `model` (`providerID` `openrouter`, `id` SLUG) und `directory` = R.

Ergebnis für `Server.active()` (Task 2): A1 und A2 in einer der Formen, die `active()` liest —
`{"data": {"<id>": {…}}}` (die Schlüssel sind die IDs), `{"data": {"<k>": {"id": "<id>", …}}}`,
`{"data": ["<id>", …]}` oder `{"data": [{"id": "<id>", …}, …]}` —, A0 und 7 ohne ID. Jede andere
Form, S2 = S1, eine laufende Session, die `active` nicht nennt, oder S2 mit anderem `agent`,
`model` oder `directory` als S1: BLOCKED (D29, D30).

### Schritt 8 — M14 und M16: Fehlerform, `OPENCODE_CONFIG` im Server, `location/reload`

1. Run: `/usr/bin/python3 /tmp/lh-ab-probe/config.py /tmp/lh-ab-probe/m14-config.json SLUG`;
   Run: `/usr/bin/python3 /tmp/lh-ab-probe/secret.py m14`; PORT5 aus `port.py`.
2. Run: `herdr pane split --current --direction right --cwd R --no-focus --env OPENCODE_CONFIG=/tmp/lh-ab-probe/m14-config.json` → P4;
   Passwort `m14.secret` und `serve` auf PORT5 wie in Schritt 6.2; `api.py PORT5 m14 GET /api/info --until version --poll 60`.
3. Run: `/usr/bin/python3 /tmp/lh-ab-probe/api.py PORT5 m14 POST /api/session '{"agent":"builder","model":{"providerID":"openrouter","id":"SLUG"},"location":{"directory":"R"}}' --timeout 120`
   → S14; Run: `/usr/bin/python3 /tmp/lh-ab-probe/api.py PORT5 m14 POST /api/session/S14/prompt '{"text":"Reply with the single word: ok"}'`
   — Expected: 200.
4. Run: `/usr/bin/python3 /tmp/lh-ab-probe/api.py PORT5 m14 GET /api/session/S14/message --until rror --poll 60 --out /tmp/lh-ab-probe/m14-api.json`
   — Expected: der Text enthält „No allowed providers“ (Spec §2.2). Antwortet das Modell stattdessen:
   `serve` lädt `OPENCODE_CONFIG` nicht — BLOCKED (die ganze Anbieterwahl hängt daran).
5. Run (in WT): `uv run python /tmp/lh-ab-probe/errshape.py S14 /tmp/lh-ab-probe/m14-api.json` —
   Expected: `api find_error` nennt den Fehler; `db find_error, immutable` und
   `db find_error, without immutable` festhalten, ebenso die ausgegebenen Einträge und `api cursor`.
   `api find_error` ist `None`: BLOCKED — die Form in den Bericht, `last_error` liest sie nicht.
   Beide `db`-Werte nur festhalten: Task 3 liest `opencode.db` in jedem Fall ohne `immutable` (Spec §5).
   Ist auch `db … without immutable` `None`: im Bericht nennen (der Weg ohne Server fände den Fehler
   nicht; kein BLOCKED). Danach Run: `herdr pane close P4` — jeder offene Split halbiert den Pane des
   Controllers.
6. Run: `/usr/bin/python3 /tmp/lh-ab-probe/secret.py m16`; PORT6 aus `port.py`;
   Run: `herdr pane split --current --direction right --cwd R --no-focus --env OPENCODE_CONFIG=/tmp/lh-ab-probe/m16-config.json` → P5
   (die Datei gibt es noch nicht); Passwort `m16.secret` und `serve` auf PORT6 wie in Schritt 6.2;
   `api.py PORT6 m16 GET /api/info --until version --poll 60`; `POST /api/session` wie in 3 → S16;
   Run: `herdr agent start m16 --kind opencode --pane P5 --timeout 60000 -- --server http://127.0.0.1:PORT6 --session S16`.
7. Run (in WT): `uv run python /tmp/lh-ab-probe/agentid.py m16 30` → A16a; Run:
   `herdr pane process-info --pane P5 | jq -c '.result.process_info.foreground_processes[] | {pid, argv}'`
   → die PID der Oberfläche festhalten.
8. Run: `/usr/bin/python3 /tmp/lh-ab-probe/config.py /tmp/lh-ab-probe/m16-config.json SLUG`;
   Run: `/usr/bin/python3 /tmp/lh-ab-probe/api.py PORT6 m16 POST /api/location/reload --timeout 60`
   — Status und Sekunden festhalten. Kein 2xx: dasselbe mit dem Body `'{}'`; festhalten, welche Form
   2xx antwortet (Task 2 hat dafür einen bedingten Schritt). Auch mit Body kein 2xx: BLOCKED.
9. Run: `herdr agent list | jq -c '.result.agents[] | select(.name == "m16") | .agent_status'` —
   Expected: `idle`; die PID aus 7 unverändert. Run (in WT): `uv run python /tmp/lh-ab-probe/agentid.py m16 30`
   → A16b; festhalten, ob A16b ≠ A16a (lean-ctx startet beim Reload neu — Plan C, `exclude`).
10. Run: `/usr/bin/python3 /tmp/lh-ab-probe/api.py PORT6 m16 POST /api/session/S16/prompt '{"text":"Reply with the single word: ok"}'`,
    dann `api.py PORT6 m16 GET /api/session/S16/message --until rror --poll 60` — Expected: „No allowed
    providers“. Antwortet S16 mit einem anderen Fehler (etwa einer unbekannten Session): eine neue
    Session S16b wie in 6 anlegen und dort prompten. Antwortet das Modell: der Reload liest
    `OPENCODE_CONFIG` nicht neu — BLOCKED (D31; ein Nachtrag zu Plan C plant dann einen neuen Server auf
    neuem Port).
11. Run: `herdr pane close P5`.

### Schritt 9 — M15: lean-ctx unter `serve`, PID und `agent_id` über `/clear`, Pane schließen

Am Pane P3 (Agent `m9`, Server auf PORT4).

1. Run: `herdr pane process-info --pane P3 | jq -c '.result.process_info | {shell_pid, foreground_processes}'`
   → SHELL und die PID der Oberfläche (T1). Run: `/usr/bin/python3 /tmp/lh-ab-probe/procs.py SHELL`
   — festhalten, wo `opencode serve … --port PORT4` (SERVE) und der lean-ctx-MCP-Prozess stehen
   (Expected: lean-ctx unter SERVE, nicht unter der Oberfläche).
2. Run (in WT): `uv run python /tmp/lh-ab-probe/agentid.py m9 30` → A — Expected: eine `agent_id`.
3. Run: `herdr agent prompt m9 /clear`; Run: `/usr/bin/python3 /tmp/lh-ab-probe/delay.py 3`; dann 1 (→ T2)
   und 2 (→ A') wiederholen. Expected: T2 = T1 und A' = A.
4. Run: `herdr pane close --help` — die Syntax ablesen; P3 schließen; `delay.py 3`; Run:
   `test -d /proc/SERVE && echo alive || echo gone` — Expected: `gone`. Bei `alive`:
   `/usr/bin/python3 /tmp/lh-ab-probe/stop.py SERVE` und den Befund in den Bericht; Task 2 wendet dann
   ihren bedingten Schritt 5 an — `serve_line` hängt ein `trap` an, das den Server mit der Shell beendet
   (Spec §4).

`agent_id` in 2 `None`, oder T2 ≠ T1, oder A' ≠ A: BLOCKED (Waiter und Lebensdauer eines Arbeiters
hängen daran).

### Schritt 10 — M12: `serve` auf belegtem Port, `kill %%`

1. PORT7 aus `port.py`. Run: `herdr pane split --current --direction right --cwd /tmp/lh-ab-probe --no-focus` → Q;
   Run: `herdr pane run Q '/usr/bin/python3 -m http.server PORT7 --bind 127.0.0.1'` — hält PORT7 belegt.
2. Run: `/usr/bin/python3 /tmp/lh-ab-probe/secret.py m12`; P6 wie in Schritt 6.2 (Passwort `m12.secret`),
   aber Run: `herdr pane run P6 'opencode serve --hostname 127.0.0.1 --port PORT7 > /tmp/lh-ab-probe/m12.log 2>&1 &'`.
3. `delay.py 5`; Run: `herdr pane run P6 'jobs -l > /tmp/lh-ab-probe/m12-jobs1.txt 2>&1'`; `delay.py 1`;
   beide Dateien (`m12-jobs1.txt`, `m12.log`) mit dem Werkzeug zum Lesen von Dateien lesen — festhalten,
   ob `serve` mit einem Fehler endete oder noch läuft (hängt).
4. Run: `herdr pane run P6 'kill %% 2>/dev/null'`; `delay.py 2`;
   Run: `herdr pane run P6 'jobs -l > /tmp/lh-ab-probe/m12-jobs2.txt 2>&1'`; `delay.py 1`; lesen —
   Expected: kein laufender Job mehr.
5. PORT8 aus `port.py`; Run: `herdr pane run P6 'opencode serve --hostname 127.0.0.1 --port PORT8 > /dev/null 2>&1 &'`;
   Run: `/usr/bin/python3 /tmp/lh-ab-probe/api.py PORT8 m12 GET /api/info --until version --poll 60` —
   Expected: 200.
6. Run: `herdr pane close P6` und `herdr pane close Q` (in Q endet damit der `http.server`).

Läuft ein hängender `serve` nach `kill %%` weiter, oder antwortet der zweite `serve` nicht: BLOCKED
(`opencode.start` räumt mit KILL_JOB_LINE und startet neu); im Bericht dazu, ob
`kill -KILL %%` ihn beendet.

### Schritt 11 — Festhalten und Aufräumen

1. Jeder Schritt hat seine Panes schon geschlossen. Ist einer von P1–P6 oder Q noch offen (etwa nach
   einem Abbruch), jetzt `herdr pane close <pane>` (in Q endet damit der `http.server`).
2. Run: `/usr/bin/python3 /tmp/lh-ab-probe/serves.py` — Expected: kein `serve` auf PORT1 … PORT8. Sonst
   je Zeile `/usr/bin/python3 /tmp/lh-ab-probe/stop.py <pid>`.
3. Run: `opencode service status` — war S0 `stopped` und läuft der Service jetzt: Run:
   `opencode service stop`.
4. Run: `rm -rf ~/Scripts/lh-ab-m17 /tmp/lh-ab-probe`

Die Messwerte in den folgenden Text setzen (jede spitze Klammer), dann festhalten:

@call remember_decision("lean-herdr AB measurements (opencode 2.0): BASE <commit>; dispatch.py 662 production LOC and 5624 in sum at BASE; import lean_herdr.report <µs> cumulative, 188 modules. opencode <version>, herdr <version>. M17: workspace init warmed <true | false> and <started | left alone> the shared service (before <state>, after <state>); first bootstrap after workspace init <hangs in serve | in POST /api/session | in the TUI | does not hang>; second attempt <carries>; T_serve_cold <s>, T_session_cold <s>; plugin footer <meaning>; init warm-up over a private serve (task 6 step 4) <needed | not needed>. M4: password via typed export from a 0600 file reaches serve (200, 401 without or with a wrong password), not in scrollback or process-info; the TUI argv carries --server URL --session S as separate elements; agent_session null. M13 warm: serve <s>, POST /api/session <s>, TUI <s>, agent_id <s>; SESSION_TIMEOUT_S <value>; KEYSTROKE_READY_TIMEOUT_S <value>. M9: /api/session/active <shape>; after a typed /clear the next prompt runs in a new session with the same agent, model and directory. M14: error in GET /api/session/S/message <shape>, find_error finds it; opencode.db immutable <finds | misses>, without immutable <finds | misses>. M16: serve loads OPENCODE_CONFIG; POST /api/location/reload <without body | with {}> re-reads it, TUI stays idle, lean-ctx agent_id <changes | stays>. M15: lean-ctx runs under serve; PID and agent_id survive a typed /clear; serve <ends | survives> with pane close (<no trap | trap in serve_line>). M12: serve on a taken port <exits | hangs>; kill %% ends it; a second serve on a new port answers.")
@phase-end

@phase "task-2"
## Task 2: `opencode.py` — Dateien, `Launch`, `prepare`, Client, `verify`; Test-Doubles

**Files:** Create `lean_herdr/opencode.py`, `tests/test_opencode.py`. Modify `tests/conftest.py`,
`tests/doubles.py`.

**Consumes:** Task 1 (M4: Basic-Auth als `opencode`, `GET /api/info`; M9: Form von
`/api/session/active`; M13: `SESSION_TIMEOUT_S`; M15: ob ein Hintergrund-`serve` `herdr pane close`
überlebt; M16: Form von `POST /api/location/reload`).

@call recall_context("lean-herdr AB measurements")

**Interfaces — Produces** (Index, Übergabe AB → C):
- `CONFIG_ENV = "OPENCODE_CONFIG"`, `PASSWORD_ENV = "OPENCODE_SERVER_PASSWORD"`, `USER = "opencode"`,
  `HOST = "127.0.0.1"`, `CALL_TIMEOUT_S = 5.0`, `SESSION_TIMEOUT_S` (12.0 oder der Wert aus Task 1),
  `NO_SERVER_ERROR = "opencode_no_server"`, `NO_SESSION_ERROR = "opencode_no_session"`,
  `KILL_JOB_LINE = "kill %% 2>/dev/null"`, `VERIFY_INTERVAL_S`, `VERIFY_CALL_TIMEOUT_S`, `SECRET_BYTES`
- `files_dir() -> Path`, `ensure_files_dir() -> Path`, `config_path(role: str) -> Path`,
  `secret_path(agent: str) -> Path`, `session_path(agent: str) -> Path`, `free_port() -> int`,
  `serve_line(port: int) -> str`, `model_ref(model: str) -> dict[str, str] | None`
- `@dataclass(frozen=True) class Launch` mit `env: dict[str, str]`, `setup: str`, `port: int`,
  `secret: str`; `NO_SERVER = Launch(env={}, setup="", port=0, secret="")`
- `prepare(agent: str, config: Path) -> Launch` — wirft nie
- `class Server` mit `__init__(self, port: int, secret: str, *, session: str | None = None,
  timeout_s: float = CALL_TIMEOUT_S)`, Attributen `port`, `secret`, `session`, `timeout_s`, Property
  `url`, und `info()`, `health()`, `create_session(*, agent, model, directory, timeout_s=SESSION_TIMEOUT_S)`,
  `active()`, `messages()`, `reload()`
- `verify(port: int, secret: str, timeout_s: float, *, sleep=time.sleep, now=time.monotonic) -> bool`
- `tests/doubles.py`: `STUB_SESSION`, `StubServer`, `serve(stub=None)`, `tui_argv(port, session=STUB_SESSION)`,
  `process_info(*argvs, pane="w1:p6")`

### Schritt 1 — ein Datenverzeichnis je Test, suite-weit

`tests/conftest.py`, hinter der Fixture `no_user_claude_state` (Dateiende) anhängen:

    @pytest.fixture(autouse=True)
    def no_user_lean_ctx_data(monkeypatch, tmp_path_factory):
        """`opencode.prepare` writes a password file under the lean-ctx data directory.

        Never this machine's own in here: every test starts with an empty
        LEAN_CTX_DATA_DIR, so no test leaves a secret, a session id, an order log or a
        registry lookup behind in the operator's install. A test that sets the variable
        itself overrides this one; a test that deletes it gets the XDG fallback it asked for.
        """
        monkeypatch.setenv("LEAN_CTX_DATA_DIR", str(tmp_path_factory.mktemp("lean-ctx-data")))

Run: `uv run pytest -q` — Expected: PASS (nichts hing am echten Datenverzeichnis).

### Schritt 2 — `StubServer` und `serve`

`tests/doubles.py`: die Importzeilen von `import json` bis `from typing import Any, NoReturn`
(`doubles.py:10-14`) ersetzen durch:

    import base64
    import http.server
    import json
    import threading
    import time
    from collections.abc import Callable, Iterator
    from contextlib import contextmanager
    from dataclasses import dataclass, field
    from pathlib import Path
    from typing import Any, NoReturn, cast

und ans Dateiende (nach `agent_started`) anhängen:

    #: The id a StubServer hands out for `POST /api/session` unless a test says otherwise.
    STUB_SESSION = "ses_stub_first"

    #: What one route of a StubServer answers: (HTTP status, JSON body or None).
    Answer = tuple[int, Any]


    class StubServer(http.server.ThreadingHTTPServer):
        """opencode 2.0's server as `opencode.Server` sees it -- on 127.0.0.1, in a thread of the test.

        Basic auth as `opencode`: with `secret` only that password passes; without one
        any password does, because a start draws its own. `routes` maps (method, path)
        to (status, JSON body) and starts out with what a healthy server answers; a
        LIST answers one entry per request, the last one repeating. `seen` records
        (method, path, password, JSON body) of every request; `delay_s` holds every
        answer back. Run it with `serve`.
        """

        daemon_threads = True

        def __init__(self, secret: str | None = None) -> None:
            super().__init__(("127.0.0.1", 0), _StubHandler)
            self.secret = secret
            self.routes: dict[tuple[str, str], Answer | list[Answer]] = {
                ("GET", "/api/info"): (200, {"version": "2.0.6", "pid": 4242}),
                ("POST", "/api/session"): (200, {"data": {"id": STUB_SESSION}}),
                ("GET", "/api/session/active"): (200, {"data": {}}),
                ("POST", "/api/location/reload"): (200, {"data": True}),
            }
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

        def handle_error(self, request: Any, client_address: Any) -> None:
            """A client that gave up first -- a test's short timeout -- is no error here."""


    class _StubHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self._serve()

        def do_POST(self) -> None:
            self._serve()

        def _serve(self) -> None:
            server = cast(StubServer, self.server)
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b""
            password = _password(self.headers.get("Authorization"))
            server.seen.append((self.command, self.path, password, json.loads(raw) if raw else None))
            time.sleep(server.delay_s)
            if password is None or server.secret not in (None, password):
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


    def _password(header: str | None) -> str | None:
        """The password out of `Basic <base64 of opencode:password>`, None for anything else."""
        try:
            token = base64.b64decode((header or "").removeprefix("Basic ")).decode("utf-8")
        except ValueError:
            return None
        user, _, password = token.partition(":")
        return password if user == "opencode" and password else None


    @contextmanager
    def serve(stub: StubServer | None = None) -> Iterator[StubServer]:
        """Run `stub` -- by default a fresh one without a password of its own -- for one with-block.

        A short poll interval: `shutdown()` waits one, and the default half second
        per test would add up across the suite.
        """
        server = stub if stub is not None else StubServer()
        thread = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            server.server_close()


    def tui_argv(port: int, session: str = STUB_SESSION) -> list[str]:
        """The argv of an opencode 2.0 TUI that `opencode.start` attached to its pane's server."""
        return ["opencode", "--server", f"http://127.0.0.1:{port}", "--session", session]


    def process_info(*argvs: list[str], pane: str = "w1:p6") -> dict[str, Any]:
        """`herdr pane process-info` in the shape `opencode.server_for` reads: an argv per process."""
        return {
            "result": {
                "type": "pane_process_info",
                "process_info": {
                    "pane_id": pane,
                    "shell_pid": 42,
                    "foreground_processes": [
                        {"pid": 43 + n, "name": argv[0], "argv": argv} for n, argv in enumerate(argvs)
                    ],
                },
            }
        }

### Schritt 3 — Tests zuerst

`tests/test_opencode.py` anlegen:

    """opencode 2.0's server per pane: files, password, port, client and verify -- against a StubServer."""

    import inspect
    import json
    import shlex
    import socket
    import subprocess
    import sys
    import time
    from collections.abc import Iterator
    from pathlib import Path

    import pytest

    from lean_herdr.opencode import (
        CONFIG_ENV,
        NO_SERVER,
        PASSWORD_ENV,
        SESSION_TIMEOUT_S,
        VERIFY_INTERVAL_S,
        Launch,
        Server,
        config_path,
        ensure_files_dir,
        files_dir,
        free_port,
        model_ref,
        prepare,
        secret_path,
        serve_line,
        session_path,
        verify,
    )
    from tests.doubles import STUB_SESSION, Clock, StubServer, serve

    SECRET = "s3cret-for-tests"
    GLM = {"providerID": "openrouter", "id": "z-ai/glm-5.3"}


    @pytest.fixture
    def stub() -> Iterator[StubServer]:
        """A server that takes exactly one password, SECRET."""
        with serve(StubServer(secret=SECRET)) as server:
            yield server


    def dead_port() -> int:
        """A port nothing listens on: bound, read, released."""
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            return int(probe.getsockname()[1])


    # -- files, port, lines --------------------------------------------------------


    def test_the_files_live_under_the_lean_ctx_data_dir(tmp_path, monkeypatch):
        monkeypatch.setenv("LEAN_CTX_DATA_DIR", str(tmp_path / "data"))
        base = tmp_path / "data" / "lean-herdr" / "opencode"
        assert files_dir() == base
        assert config_path("builder") == base / "builder.json"
        assert secret_path("builder-feat-x") == base / "builder-feat-x.secret"
        assert session_path("builder-feat-x") == base / "builder-feat-x.session"
        assert not base.exists(), "resolving a path creates nothing"


    def test_the_files_dir_is_0700_even_when_it_existed():
        files_dir().mkdir(parents=True)
        files_dir().chmod(0o755)
        assert ensure_files_dir() == files_dir()
        assert files_dir().stat().st_mode & 0o777 == 0o700


    def test_free_port_is_a_port_nobody_listens_on():
        port = free_port()
        assert 0 < port < 65536
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", port))


    def test_the_server_runs_as_a_silent_background_job_on_localhost():
        assert serve_line(4100) == "opencode serve --hostname 127.0.0.1 --port 4100 > /dev/null 2>&1 &"


    @pytest.mark.parametrize(
        ("model", "ref"),
        [
            ("openrouter/z-ai/glm-5.3", GLM),
            ("openrouter/z-ai/glm-5.3#high", {**GLM, "variant": "high"}),
            ("anthropic/claude-sonnet-4-5", {"providerID": "anthropic", "id": "claude-sonnet-4-5"}),
            ("", None),
            ("sonnet", None),
            ("openrouter/", None),
        ],
        ids=["first slash", "variant", "other provider", "empty", "no slash", "no model"],
    )
    def test_model_ref_splits_at_the_first_slash(model, ref):
        assert model_ref(model) == ref


    # -- prepare -------------------------------------------------------------------


    def test_prepare_draws_a_0600_password_and_a_free_port():
        config = config_path("builder")
        launch = prepare("builder", config)
        path = secret_path("builder")
        assert path.read_text(encoding="utf-8") == launch.secret
        assert len(launch.secret) >= 32
        assert path.stat().st_mode & 0o777 == 0o600
        assert files_dir().stat().st_mode & 0o777 == 0o700
        assert launch.env == {CONFIG_ENV: str(config)}
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", launch.port))  # still free: the server takes it, not prepare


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
            env={CONFIG_ENV: str(config)}, setup="", port=0, secret=""
        )


    def test_a_pane_without_a_server_of_ours_launches_with_nothing():
        assert NO_SERVER == Launch(env={}, setup="", port=0, secret="")


    # -- the client ----------------------------------------------------------------


    def test_the_url_is_the_one_the_tui_is_given():
        assert Server(4100, SECRET).url == "http://127.0.0.1:4100"


    def test_info_needs_our_password(stub):
        assert Server(stub.port, SECRET).info() == {"version": "2.0.6", "pid": 4242}
        assert Server(stub.port, SECRET).health() is True
        assert Server(stub.port, "wrong").info() is None
        assert Server(stub.port, "").health() is False
        assert stub.seen[0][:3] == ("GET", "/api/info", SECRET), "Basic auth as `opencode`"


    def test_an_answer_that_is_no_json_object_is_no_server_of_ours(stub):
        """2.0 answers `/global/health` with its web UI: a 200 alone proves nothing."""
        stub.routes[("GET", "/api/info")] = (200, None)
        assert Server(stub.port, SECRET).health() is False


    def test_the_first_session_carries_agent_model_and_directory(stub):
        server = Server(stub.port, SECRET)
        assert (
            server.create_session(agent="builder", model=GLM, directory=Path("/repo")) == STUB_SESSION
        )
        method, path, _password, body = stub.seen[-1]
        assert (method, path) == ("POST", "/api/session")
        assert body == {"agent": "builder", "model": GLM, "location": {"directory": "/repo"}}


    def test_a_session_without_a_model_leaves_the_key_out(stub):
        Server(stub.port, SECRET).create_session(agent="orchestrator", model=None, directory="/repo")
        assert stub.seen[-1][3] == {"agent": "orchestrator", "location": {"directory": "/repo"}}


    @pytest.mark.parametrize(
        "answer",
        [(500, None), (200, {"data": {}}), (200, {"id": "ses_flat"}), (200, {"data": {"id": ""}})],
        ids=["server error", "no id", "not under data", "empty id"],
    )
    def test_a_session_the_server_did_not_create_is_none(stub, answer):
        stub.routes[("POST", "/api/session")] = answer
        assert Server(stub.port, SECRET).create_session(agent="b", model=None, directory="/r") is None


    def test_the_first_session_has_a_deadline_of_its_own(stub):
        """The server loads the project and its plugin here -- slower than any other call."""
        default = inspect.signature(Server.create_session).parameters["timeout_s"].default
        assert default == SESSION_TIMEOUT_S
        stub.delay_s = 0.3
        quick = Server(stub.port, SECRET, timeout_s=0.05)
        assert (
            quick.create_session(agent="b", model=None, directory="/r", timeout_s=5.0) == STUB_SESSION
        )
        started = time.monotonic()
        assert quick.create_session(agent="b", model=None, directory="/r", timeout_s=0.1) is None
        assert time.monotonic() - started < 0.3


    @pytest.mark.parametrize(
        ("body", "running"),
        [
            ({"data": {"ses_a": {"status": "busy"}}}, ["ses_a"]),
            ({"data": {"0": {"id": "ses_a"}}}, ["ses_a"]),
            ({"data": {}}, []),
            ({"data": ["ses_a", "ses_b"]}, ["ses_a", "ses_b"]),
            ({"data": [{"id": "ses_a"}, {"no": "id"}]}, ["ses_a"]),
        ],
        ids=["object by id", "sessions keyed otherwise", "none", "list of ids", "list of sessions"],
    )
    def test_active_names_the_running_sessions(stub, body, running):
        stub.routes[("GET", "/api/session/active")] = (200, body)
        assert Server(stub.port, SECRET).active() == running


    @pytest.mark.parametrize(
        "answer",
        [(500, None), (200, {"data": "ses_a"}), (200, ["ses_a"])],
        ids=["server error", "data no collection", "no data key"],
    )
    def test_an_active_list_of_another_shape_is_none(stub, answer):
        stub.routes[("GET", "/api/session/active")] = answer
        assert Server(stub.port, SECRET).active() is None


    def test_messages_are_the_data_of_the_servers_session(stub):
        failed = {"type": "assistant", "error": {"name": "APIError", "data": {"message": "gone"}}}
        stub.routes[("GET", "/api/session/ses_1/message")] = (200, {"data": [failed], "cursor": None})
        assert Server(stub.port, SECRET, session="ses_1").messages() == [failed]


    def test_messages_without_a_session_ask_nothing(stub):
        assert Server(stub.port, SECRET).messages() is None
        assert stub.seen == []


    @pytest.mark.parametrize(
        "answer", [(404, None), (200, {"data": {"not": "a list"}})], ids=["missing", "wrong shape"]
    )
    def test_messages_of_another_shape_are_none(stub, answer):
        stub.routes[("GET", "/api/session/ses_1/message")] = answer
        assert Server(stub.port, SECRET, session="ses_1").messages() is None


    def test_reload_posts_location_reload(stub):
        assert Server(stub.port, SECRET).reload() is True
        assert stub.seen[-1][:2] == ("POST", "/api/location/reload")
        stub.routes[("POST", "/api/location/reload")] = (500, None)
        assert Server(stub.port, SECRET).reload() is False


    def test_a_dead_port_is_false_and_none_never_an_exception():
        server = Server(dead_port(), SECRET, session="ses_1")
        assert server.info() is None
        assert server.health() is False
        assert server.create_session(agent="b", model=None, directory="/r") is None
        assert server.active() is None
        assert server.messages() is None
        assert server.reload() is False


    def test_a_server_that_does_not_answer_in_time_is_false(stub):
        stub.delay_s = 1.0
        started = time.monotonic()
        assert Server(stub.port, SECRET, timeout_s=0.2).health() is False
        assert time.monotonic() - started < 1.0


    def test_a_proxy_in_the_environment_is_not_asked_for_a_local_port(stub, monkeypatch):
        for name in ("http_proxy", "HTTP_PROXY", "all_proxy", "ALL_PROXY"):
            monkeypatch.setenv(name, f"http://127.0.0.1:{dead_port()}")
        monkeypatch.delenv("no_proxy", raising=False)
        monkeypatch.delenv("NO_PROXY", raising=False)
        assert Server(stub.port, SECRET).health() is True


    # -- verify ----------------------------------------------------------------------


    def test_verify_asks_until_the_server_answers(stub):
        stub.routes[("GET", "/api/info")] = [(503, None), (503, None), (200, {"version": "2.0.6"})]
        clock = Clock()
        assert verify(stub.port, SECRET, 10.0, sleep=clock.sleep, now=clock.now) is True
        assert clock.t == pytest.approx(2 * VERIFY_INTERVAL_S)


    def test_verify_gives_up_at_its_deadline(stub):
        stub.routes[("GET", "/api/info")] = (503, None)
        clock = Clock()
        assert verify(stub.port, SECRET, 1.0, sleep=clock.sleep, now=clock.now) is False
        assert 1.0 <= clock.t <= 1.0 + VERIFY_INTERVAL_S


    @pytest.mark.parametrize(
        ("answer", "expected"), [((200, {"version": "2.0.6"}), True), ((503, None), False)]
    )
    def test_verify_asks_once_even_without_budget(stub, answer, expected):
        stub.routes[("GET", "/api/info")] = answer
        clock = Clock()
        assert verify(stub.port, SECRET, -3.0, sleep=clock.sleep, now=clock.now) is expected
        assert len(stub.seen) == 1


    def test_verify_against_a_server_with_another_password_is_false(stub):
        clock = Clock()
        assert verify(stub.port, "not ours", 0.5, sleep=clock.sleep, now=clock.now) is False


    # -- imports ---------------------------------------------------------------------


    def test_opencode_pulls_in_no_provider_choice():
        """`lean_herdr.providers` imports this module, never the other way round.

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

Run: `uv run pytest -q tests/test_opencode.py` — Expected: FAIL
(`ModuleNotFoundError: No module named 'lean_herdr.opencode'`).

### Schritt 4 — `lean_herdr/opencode.py`

`lean_herdr/opencode.py` anlegen:

    """opencode 2.0's own server, one per pane: a password per pane, a port per server.

    opencode 2.0's TUI is a client and nothing else: it takes neither `--model` nor
    `--agent` nor `--port`, and without `--server` it attaches to one background
    service shared by the whole user, whose environment no pane reaches. So every
    opencode pane lean-herdr starts -- a worker through `dispatch`, the orchestrator
    through `workspace up` or the keystroke -- runs `opencode serve` as a background
    job of the pane's shell (`serve_line`), with a random password in
    `<agent>.secret` and a free port. lean-herdr asks that server (`verify`), creates
    the first session over the API with the role's agent and model, and starts the
    TUI on it. After that the worker lives on as it always did: `/clear`, the bell
    and the digest are typed. What the server adds is the session id of an order and
    the error in it.

    The password never reaches `argv`, the scrollback or a workspace-wide
    environment: it lies in a 0600 file, and one line typed into the pane's shell
    exports it (`Launch.setup`). An adapter like `herdr.py`: no database of its own,
    and it never imports `lean_herdr.providers` -- that package imports this one.
    """

    from __future__ import annotations

    import base64
    import contextlib
    import functools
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
    from collections.abc import Callable, Mapping
    from dataclasses import dataclass
    from pathlib import Path
    from typing import Any

    from lean_herdr.orderlog import lean_ctx_data_dir

    CONFIG_ENV = "OPENCODE_CONFIG"
    PASSWORD_ENV = "OPENCODE_SERVER_PASSWORD"

    #: The Basic-auth user opencode's server expects beside the password.
    USER = "opencode"

    HOST = "127.0.0.1"

    #: Per call. A local server answers in milliseconds; this bounds a hung one.
    CALL_TIMEOUT_S = 5.0

    #: The first session's own deadline. `POST /api/session` is where the server
    #: loads the project and its plugin -- the bootstrap that hung on a project's
    #: first start under 1.x. Mirrors FIRST_START_TIMEOUT_MS: room to spare for a
    #: warm start, too short to sit out a hang. Measured against 2.0.6 before this
    #: shipped (provider-choice spec, §10 item 13).
    SESSION_TIMEOUT_S = 12.0

    #: `verify` asks this often, each question bounded by VERIFY_CALL_TIMEOUT_S.
    VERIFY_INTERVAL_S = 0.25
    VERIFY_CALL_TIMEOUT_S = 1.0

    #: `secrets.token_urlsafe(24)`: 32 characters, 192 bits.
    SECRET_BYTES = 24

    NO_SERVER_ERROR = "opencode_no_server"
    NO_SESSION_ERROR = "opencode_no_session"

    #: Ends the server of a failed attempt: `%%` is the pane shell's current job,
    #: and without one the line does nothing.
    KILL_JOB_LINE = "kill %% 2>/dev/null"


    @functools.cache
    def _opener() -> urllib.request.OpenerDirector:
        """urllib without a proxy, built on the first call.

        No proxy for 127.0.0.1: an `http_proxy` in the operator's shell would
        otherwise route a question about a local port through it. Built late:
        `build_opener` loads the TLS trust store (7 ms, measured 2026-09-18), and
        `report` -- run by every worker at every step -- imports this module
        through `dispatch`.
        """
        return urllib.request.build_opener(urllib.request.ProxyHandler({}))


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


    def session_path(agent: str) -> Path:
        """The session id of the agent's running or last order, 0600."""
        return files_dir() / f"{agent}.session"


    def free_port() -> int:
        """A port nobody listens on this moment: the kernel's pick, released again.

        Someone may take it before the server does; `start` then finds a silent
        server and tries once more on a new port.
        """
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind((HOST, 0))
            return int(probe.getsockname()[1])


    def serve_line(port: int) -> str:
        """The pane's server, typed into its shell: a background job that prints nothing.

        It inherits the pane's environment -- `OPENCODE_CONFIG`, the profile, the
        role, the agent's name, `PATH` and the password -- and hands it on to
        lean-ctx and the tools, which run inside the server, not in the TUI.
        """
        return f"opencode serve --hostname {HOST} --port {port} > /dev/null 2>&1 &"


    def model_ref(model: str) -> dict[str, str] | None:
        """`provider/model[#variant]` as the API's model object; None for the server's default.

        Split at the FIRST slash: `openrouter/z-ai/glm-5.3` is provider `openrouter`,
        model `z-ai/glm-5.3`. Empty or without a slash -- an orchestrator whose config
        leaves `model` empty -- the session takes the server's default model.
        """
        base, _, variant = model.strip().partition("#")
        provider, _, slug = base.partition("/")
        if not provider or not slug:
            return None
        ref = {"providerID": provider, "id": slug}
        if variant:
            ref["variant"] = variant
        return ref


    @dataclass(frozen=True)
    class Launch:
        """What one start needs beyond the agent's own arguments.

        `env` goes to `pane_split` only, never to `create_workspace`; `setup` is
        typed into the pane's shell after the split and before the server.
        `port == 0` means no server of ours: a claude pane, or a password file
        that could not be written.
        """

        env: dict[str, str]
        setup: str
        port: int
        secret: str


    #: The launch of a pane that gets no server of ours -- a claude pane.
    NO_SERVER = Launch(env={}, setup="", port=0, secret="")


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

        Never raises: when the file cannot be written the launch has `port == 0`,
        and `start` answers `opencode_no_server` for it without starting anything --
        without a server the TUI can pick neither agent nor model. The config path
        travels either way.
        """
        env = {CONFIG_ENV: str(config)}
        try:
            ensure_files_dir()
            secret = secrets.token_urlsafe(SECRET_BYTES)
            path = secret_path(agent)
            _write_private(path, secret)
            port = free_port()
        except OSError, RuntimeError:
            # RuntimeError: `Path.home()` inside `lean_ctx_data_dir()` without a HOME.
            return Launch(env=env, setup="", port=0, secret="")
        return Launch(
            env=env,
            setup=f'export {PASSWORD_ENV}="$(cat {shlex.quote(str(path))})"',
            port=port,
            secret=secret,
        )


    def _ok(status: int) -> bool:
        return 200 <= status < 300


    class Server:
        """One pane's server: Basic auth as `opencode`, `timeout_s` per call, never raises.

        Every failure -- a refused connection, a 401 from a server that is not
        ours, a timeout, a body that is no JSON -- is `False` or `None`, and the
        caller takes the path without a server. `session` is the session
        `messages()` reads.
        """

        def __init__(
            self,
            port: int,
            secret: str,
            *,
            session: str | None = None,
            timeout_s: float = CALL_TIMEOUT_S,
        ) -> None:
            self.port = port
            self.secret = secret
            self.session = session
            self.timeout_s = timeout_s
            token = base64.b64encode(f"{USER}:{secret}".encode()).decode("ascii")
            self._auth = f"Basic {token}"

        @property
        def url(self) -> str:
            """What the TUI gets behind `--server`."""
            return f"http://{HOST}:{self.port}"

        def _call(
            self, method: str, path: str, body: Any = None, *, timeout_s: float | None = None
        ) -> tuple[int, Any]:
            """(status, parsed body); (0, None) when no answer came."""
            data = None if body is None else json.dumps(body).encode("utf-8")
            request = urllib.request.Request(f"{self.url}{path}", data=data, method=method)
            request.add_header("Authorization", self._auth)
            if data is not None:
                request.add_header("Content-Type", "application/json")
            timeout = self.timeout_s if timeout_s is None else timeout_s
            try:
                with _opener().open(request, timeout=timeout) as response:
                    status, raw = response.status, response.read()
            except OSError, ValueError, http.client.HTTPException:
                # OSError covers a refused connection, a timeout and HTTPError (a
                # non-2xx status, a 401 included).
                return 0, None
            try:
                return status, (json.loads(raw) if raw.strip() else None)
            except ValueError:
                return status, None

        def _data(self, method: str, path: str) -> Any:
            """The `data` of a 2xx JSON answer, or None."""
            status, body = self._call(method, path)
            return body.get("data") if _ok(status) and isinstance(body, dict) else None

        def info(self) -> dict[str, Any] | None:
            """`GET /api/info`: `version`, `pid`, `urls`, `paths` -- or None."""
            status, body = self._call("GET", "/api/info")
            return body if _ok(status) and isinstance(body, dict) else None

        def health(self) -> bool:
            """The server answers `/api/info` -- with our password."""
            return self.info() is not None

        def create_session(
            self,
            *,
            agent: str,
            model: Mapping[str, str] | None,
            directory: str | Path,
            timeout_s: float = SESSION_TIMEOUT_S,
        ) -> str | None:
            """`POST /api/session` with agent, model and directory: the new session's id, or None.

            `model` None leaves the key out, and the server takes its default model.
            """
            body: dict[str, Any] = {"agent": agent, "location": {"directory": str(directory)}}
            if model is not None:
                body["model"] = dict(model)
            status, answer = self._call("POST", "/api/session", body, timeout_s=timeout_s)
            data = answer.get("data") if isinstance(answer, dict) else None
            session = data.get("id") if isinstance(data, dict) else None
            return session if _ok(status) and isinstance(session, str) and session else None

        def active(self) -> list[str] | None:
            """`GET /api/session/active`: the ids of the sessions running in this server, or None.

            Only this process's sessions, never those of other servers sharing
            `opencode.db`. The v2 OpenAPI types `data` as an object: its keys are
            taken for the ids, unless a value carries an `id` of its own. Read
            defensively, a list of ids or of sessions with an `id` counts too
            (measured: provider-choice spec, §10 item 9).
            """
            data = self._data("GET", "/api/session/active")
            if isinstance(data, dict):
                found: list[Any] = [
                    value["id"] if isinstance(value, dict) and "id" in value else key
                    for key, value in data.items()
                ]
            elif isinstance(data, list):
                found = [item.get("id") if isinstance(item, dict) else item for item in data]
            else:
                return None
            return [session for session in found if isinstance(session, str) and session]

        def messages(self) -> list[dict[str, Any]] | None:
            """`GET /api/session/<session>/message`: its `data`, the list `export.find_error` reads."""
            if not self.session:
                return None
            quoted = urllib.parse.quote(self.session, safe="")
            data = self._data("GET", f"/api/session/{quoted}/message")
            return [m for m in data if isinstance(m, dict)] if isinstance(data, list) else None

        def reload(self) -> bool:
            """`POST /api/location/reload`: the server rebuilds its locations, the TUI stays."""
            status, _body = self._call("POST", "/api/location/reload")
            return _ok(status)


    def verify(
        port: int,
        secret: str,
        timeout_s: float,
        *,
        sleep: Callable[[float], None] = time.sleep,
        now: Callable[[], float] = time.monotonic,
    ) -> bool:
        """Ask `GET /api/info` until it answers, at most `timeout_s` from now.

        At least once, even with no budget left: one question costs milliseconds.
        """
        server = Server(port, secret, timeout_s=VERIFY_CALL_TIMEOUT_S)
        deadline = now() + timeout_s
        while not server.health():
            if now() >= deadline:
                return False
            sleep(VERIFY_INTERVAL_S)
        return True

Run: `uv run pytest -q tests/test_opencode.py` — Expected: PASS.

### Schritt 5 — bedingt: Messwerte aus Task 1

**Nur wenn Task 1 für `SESSION_TIMEOUT_S` einen anderen Wert als `12.0` festgelegt hat:** in
`lean_herdr/opencode.py` die Zeile `SESSION_TIMEOUT_S = 12.0` durch den Wert ersetzen und im Kommentar
darüber die zwei Sätze ab `Mirrors FIRST_START_TIMEOUT_MS:` durch
`Measured on 2.0.6 (2026-09-18): a cold first session took <T_session_kalt> s, a warm one <T_session_warm> s.`
ersetzen (die Werte aus Task 1 eingesetzt).

**Nur wenn Task 1 (M16) festgehalten hat, dass `POST /api/location/reload` erst mit dem Body `{}`
2xx antwortet:** in `Server.reload` `self._call("POST", "/api/location/reload")` durch
`self._call("POST", "/api/location/reload", {})` ersetzen, und in
`test_reload_posts_location_reload` nach `assert stub.seen[-1][:2] == ("POST", "/api/location/reload")`
die Zeile `assert stub.seen[-1][3] == {}` einfügen.

**Nur wenn Task 1 (M15, Schritt 9.4) `alive` festgehalten hat — ein Hintergrund-`serve` überlebt
`herdr pane close`:** `serve_line` hängt ein `trap` an, das den Server mit der Shell beendet (Spec §4).
zsh expandiert `$!` in den doppelten Anführungszeichen, wenn der `trap`-Befehl läuft — direkt nach dem
`&`, also zur PID dieses Servers; nach `KILL_JOB_LINE` setzt die zweite `serve_line` des zweiten
Versuchs den `trap` neu, auf ihren eigenen Server.

1. `lean_herdr/opencode.py`, in `serve_line`: vor dem schließenden `"""` des Docstrings, hinter einer
   Leerzeile, einfügen

           A background `serve` outlived `herdr pane close` (measured before this
           shipped, provider-choice spec §4), so the line also sets a trap that
           ends it with the shell. `$!` is expanded when the trap is set, right
           after the `&`: a retry's second line, after KILL_JOB_LINE, points the
           trap at its own server.

   und die Zeile `return f"opencode serve --hostname {HOST} --port {port} > /dev/null 2>&1 &"` ersetzen
   durch

           return (
               f"opencode serve --hostname {HOST} --port {port} > /dev/null 2>&1 &"
               ' trap "kill $! 2>/dev/null" EXIT HUP'
           )

2. `tests/test_opencode.py`, in `test_the_server_runs_as_a_silent_background_job_on_localhost`: die
   Zeile `assert serve_line(4100) == "opencode serve --hostname 127.0.0.1 --port 4100 > /dev/null 2>&1 &"`
   ersetzen durch

           assert serve_line(4100) == (
               "opencode serve --hostname 127.0.0.1 --port 4100 > /dev/null 2>&1 &"
               ' trap "kill $! 2>/dev/null" EXIT HUP'
           )

   Die übrigen Tests vergleichen mit `serve_line(…)` selbst und bleiben, wie sie sind.

Trifft keine der drei Bedingungen zu: diesen Schritt überspringen und das im Bericht sagen.

Run: `uv run pytest -q tests/test_opencode.py` — Expected: PASS.

### Schritt 6 — Messen, prüfen, committen

@call loc(opencode)
@call verify(lean_herdr/opencode.py tests/test_opencode.py tests/conftest.py tests/doubles.py)
@call py_gate(lean_herdr/opencode.py tests/test_opencode.py tests/conftest.py tests/doubles.py)
@call commit("lean_herdr/opencode.py tests/test_opencode.py tests/conftest.py tests/doubles.py", "feat(opencode): a password per pane, a port per server, and a client for opencode 2.0's API")
@phase-end

@phase "task-3"
## Task 3: `server_for`, `capture_session`, `find_session`, `clear`, `last_error`

**Files:** Modify `lean_herdr/opencode.py`, `tests/test_opencode.py`, `lean_herdr/export.py`,
`tests/test_export.py`.

**Consumes:** Task 2 (`Server`, `secret_path`, `session_path`, `ensure_files_dir`, `_write_private`;
`StubServer`, `serve`, `tui_argv`, `process_info`); Task 1 (M4: `argv` unter
`.result.process_info.foreground_processes`; M9; M14; M5/M9/M14: opencode 2.0 schreibt Sessions in
`session_v2` und Nachrichten in `session_message`, nicht mehr in `session`/`message`, Spec §2.6).

@call recall_context("lean-herdr AB measurements M4 M9 M14")

**Interfaces — Produces** (Index, Übergabe AB → C):
- `server_for(herdr: Herdr, agent: str, entry: Mapping[str, Any] | None = None) -> Server | None`
- `capture_session(herdr: Herdr, name: str, entry: Mapping[str, Any] | None = None) -> str | None`
- `find_session(role: str, directory: str | Path, since: float, *, db_path: Path | None = None) -> str | None`
- `clear(herdr: Herdr, kind: str, name: str) -> None`
- `last_error(herdr: Herdr, kind: str, name: str, listing: list[dict[str, Any]], root: Path, *, role: str, rang_at: float) -> str | None`

### Schritt 1 — Tests zuerst

`tests/test_opencode.py`: den Importblock von `import inspect` bis
`from tests.doubles import STUB_SESSION, Clock, StubServer, serve` (Zeilen 3–34) ersetzen durch:

    import inspect
    import json
    import shlex
    import socket
    import sqlite3
    import subprocess
    import sys
    import time
    from collections.abc import Iterator
    from pathlib import Path
    from typing import Any

    import pytest

    from lean_herdr import opencode
    from lean_herdr.herdr import Herdr
    from lean_herdr.opencode import (
        CONFIG_ENV,
        NO_SERVER,
        PASSWORD_ENV,
        SESSION_TIMEOUT_S,
        VERIFY_INTERVAL_S,
        Launch,
        Server,
        capture_session,
        clear,
        config_path,
        ensure_files_dir,
        files_dir,
        find_session,
        free_port,
        last_error,
        model_ref,
        prepare,
        secret_path,
        serve_line,
        server_for,
        session_path,
        verify,
    )
    from tests.doubles import (
        STUB_SESSION,
        Clock,
        FakeProc,
        StubServer,
        process_info,
        serve,
        tui_argv,
        which_stub,
    )

und vor der Zeile `# -- imports ---…` (Zeile 331) einfügen:

    # -- finding the server ------------------------------------------------------------

    ROOT = Path("/repo")
    ENTRY = {"name": "builder", "pane_id": "w1:p6", "agent_status": "idle"}
    FAILED = [
        {"type": "user", "text": "go"},
        {
            "type": "assistant",
            "error": {
                "name": "APIError",
                "data": {"message": "No allowed providers", "statusCode": 404},
            },
        },
    ]


    @pytest.fixture
    def herdr_proc(monkeypatch) -> tuple[Herdr, FakeProc]:
        monkeypatch.setattr("lean_herdr.herdr.shutil.which", which_stub(True))
        proc = FakeProc()
        return Herdr(runner=proc), proc


    def write_file(path: Path, text: str) -> None:
        ensure_files_dir()
        path.write_text(text, encoding="utf-8")


    def attach(proc: FakeProc, port: int, *, name: str = "builder") -> None:
        """`name`'s pane runs a TUI attached to the server on `port`; its password file holds SECRET."""
        proc.replies = {
            ("agent", "list"): {"result": {"agents": [{**ENTRY, "name": name}]}},
            ("pane", "process-info"): process_info(["zsh"], tui_argv(port, "ses_first")),
        }
        write_file(secret_path(name), SECRET)


    def test_server_for_reads_port_password_and_session(herdr_proc):
        h, proc = herdr_proc
        attach(proc, 4100)
        write_file(session_path("builder"), "ses_now\n")
        server = server_for(h, "builder")
        assert server is not None
        assert (server.port, server.secret, server.session) == (4100, SECRET, "ses_now")
        assert proc.called_with("pane", "process-info", "--pane", "w1:p6")


    def test_the_session_in_argv_is_never_read(herdr_proc):
        """`--session` names the FIRST session only: after a typed `/clear` it is stale."""
        h, proc = herdr_proc
        attach(proc, 4100)
        server = server_for(h, "builder")
        assert server is not None and server.session is None


    def test_an_entry_in_hand_costs_no_agent_list(herdr_proc):
        h, proc = herdr_proc
        attach(proc, 4100)
        assert server_for(h, "builder", ENTRY) is not None
        assert not proc.called_with("agent", "list"), proc.flat()


    def test_the_server_may_be_written_with_an_equals_sign(herdr_proc):
        h, proc = herdr_proc
        attach(proc, 4100)
        proc.replies[("pane", "process-info")] = process_info(
            ["opencode", "--server=http://127.0.0.1:4100"]
        )
        server = server_for(h, "builder", ENTRY)
        assert server is not None and server.port == 4100


    @pytest.mark.parametrize(
        "argv",
        [
            ["claude", "--model", "sonnet"],
            ["opencode"],
            ["opencode", "--server"],
            ["opencode", "--server", "http://10.0.0.7:4100"],
            ["opencode", "--server", "https://127.0.0.1:4100"],
            ["opencode", "--server", "http://127.0.0.1"],
            ["opencode", "--server", "http://127.0.0.1:0"],
            ["opencode", "--server", "http://127.0.0.1:99999"],
        ],
        ids=[
            "claude",
            "shared service",
            "no value",
            "foreign host",
            "https",
            "no port",
            "port zero",
            "port out of range",
        ],
    )
    def test_a_pane_without_a_server_of_ours_has_none(herdr_proc, argv):
        h, proc = herdr_proc
        attach(proc, 4100)
        proc.replies[("pane", "process-info")] = process_info(argv)
        assert server_for(h, "builder", ENTRY) is None


    def test_a_missing_password_file_is_no_server(herdr_proc):
        h, proc = herdr_proc
        attach(proc, 4100)
        secret_path("builder").unlink()
        assert server_for(h, "builder", ENTRY) is None


    def test_an_agent_herdr_does_not_list_has_no_server(herdr_proc):
        h, proc = herdr_proc
        attach(proc, 4100)
        proc.replies[("agent", "list")] = {"result": {"agents": []}}
        assert server_for(h, "builder") is None
        assert not proc.called_with("pane", "process-info")


    def test_a_server_without_our_password_answers_401(herdr_proc, stub):
        h, proc = herdr_proc
        attach(proc, stub.port)
        write_file(secret_path("builder"), "a password that is not the server's")
        server = server_for(h, "builder", ENTRY)
        assert server is not None
        assert server.health() is False
        assert server.active() is None


    # -- capturing an order's session ----------------------------------------------------


    def test_one_running_session_is_captured_into_the_session_file(herdr_proc, stub):
        h, proc = herdr_proc
        attach(proc, stub.port)
        stub.routes[("GET", "/api/session/active")] = (200, {"data": {"ses_order": {}}})
        assert capture_session(h, "builder") == "ses_order"
        assert session_path("builder").read_text(encoding="utf-8") == "ses_order"
        assert session_path("builder").stat().st_mode & 0o777 == 0o600


    @pytest.mark.parametrize(
        "body", [{"data": {}}, {"data": {"ses_a": {}, "ses_b": {}}}], ids=["none", "two"]
    )
    def test_no_single_running_session_captures_nothing(herdr_proc, stub, body):
        h, proc = herdr_proc
        attach(proc, stub.port)
        write_file(session_path("builder"), "ses_before")
        stub.routes[("GET", "/api/session/active")] = (200, body)
        assert capture_session(h, "builder", ENTRY) is None
        assert session_path("builder").read_text(encoding="utf-8") == "ses_before"


    def test_without_a_server_nothing_is_captured(herdr_proc):
        h, proc = herdr_proc
        attach(proc, 4100)
        proc.replies[("pane", "process-info")] = process_info(["claude"])
        assert capture_session(h, "builder", ENTRY) is None
        assert not session_path("builder").exists()


    # -- finding a session in opencode.db --------------------------------------------------


    def opencode_db(
        path: Path, *sessions: tuple[str, str, str, int], table: str = "session_v2"
    ) -> Path:
        """An `opencode.db` with the columns `find_session` reads; `time_created` in ms.

        opencode 2.0 writes `session_v2`; `session` is where 1.x left its sessions.
        """
        con = sqlite3.connect(path)
        with con:
            con.execute(
                f"CREATE TABLE {table} (id TEXT PRIMARY KEY, agent TEXT, directory TEXT,"
                " time_created INTEGER)"
            )
            con.executemany(f"INSERT INTO {table} VALUES (?, ?, ?, ?)", sessions)
        con.close()
        return path


    def test_find_session_takes_the_newest_of_role_and_directory_since_the_bell(tmp_path):
        db = opencode_db(
            tmp_path / "opencode.db",
            ("ses_before", "builder", "/repo", 1_000_000),
            ("ses_a", "builder", "/repo", 2_000_000),
            ("ses_b", "builder", "/repo", 2_500_000),
            ("ses_reviewer", "reviewer", "/repo", 3_000_000),
            ("ses_worktree", "builder", "/repo.feat", 3_000_000),
        )
        assert find_session("builder", ROOT, 1_500.0, db_path=db) == "ses_b"
        assert find_session("builder", ROOT, 2_500.0, db_path=db) == "ses_b", "seconds against ms"
        assert find_session("builder", ROOT, 2_500.5, db_path=db) is None
        assert find_session("builder", Path("/repo.feat"), 0.0, db_path=db) == "ses_worktree"


    @pytest.mark.parametrize("shape", ["missing", "other columns", "only 1.x", "no database"])
    def test_find_session_without_a_readable_store_is_none(tmp_path, shape):
        db = tmp_path / "opencode.db"
        if shape == "other columns":
            con = sqlite3.connect(db)
            con.execute("CREATE TABLE session_v2 (id TEXT)")
            con.close()
        elif shape == "only 1.x":
            opencode_db(db, ("ses_old", "builder", "/repo", 2_000_000), table="session")
        elif shape == "no database":
            db.write_text("not sqlite", encoding="utf-8")
        assert find_session("builder", ROOT, 0.0, db_path=db) is None


    # -- the one-liners -----------------------------------------------------------------------


    def test_clear_drops_the_session_file_then_types_clear(herdr_proc):
        h, proc = herdr_proc
        write_file(session_path("builder"), "ses_last_order")
        clear(h, "opencode", "builder")
        assert not session_path("builder").exists()
        typed = next(c for c in proc.calls if c[1:3] == ["agent", "prompt"])
        assert typed[3:5] == ["builder", "/clear"]
        assert "--wait" not in typed, "/clear without --wait (H4)"


    def test_clear_without_a_session_file_still_types(herdr_proc):
        h, proc = herdr_proc
        clear(h, "opencode", "builder")
        assert proc.called_with("agent", "prompt", "builder", "/clear")


    def test_a_claude_pane_is_only_typed_clear(herdr_proc):
        h, proc = herdr_proc
        write_file(session_path("builder"), "not claude's")
        clear(h, "claude", "builder")
        assert session_path("builder").exists()
        assert proc.called_with("agent", "prompt", "builder", "/clear")


    @pytest.fixture
    def no_store(monkeypatch) -> list[tuple[Any, ...]]:
        """Neither `opencode.db` nor claude's store is read unless a test lets it."""
        asked: list[tuple[Any, ...]] = []
        monkeypatch.setattr(opencode, "find_session", lambda *a, **k: asked.append(a))
        monkeypatch.setattr(opencode, "session_error", lambda *a: pytest.fail(f"read the store: {a}"))
        return asked


    def test_last_error_reads_the_session_file_over_the_server(herdr_proc, stub, no_store):
        h, proc = herdr_proc
        attach(proc, stub.port)
        write_file(session_path("builder"), "ses_1")
        stub.routes[("GET", "/api/session/ses_1/message")] = (200, {"data": FAILED})
        error = last_error(h, "opencode", "builder", [ENTRY], ROOT, role="builder", rang_at=1.0)
        assert error == "APIError: No allowed providers (404)"
        assert not proc.called_with("agent", "list"), "the listing in hand, no agent list of its own"
        assert no_store == []


    def test_without_a_session_file_the_store_names_the_session_since_the_bell(
        herdr_proc, stub, monkeypatch
    ):
        h, proc = herdr_proc
        attach(proc, stub.port)
        asked: list[tuple[Any, ...]] = []
        monkeypatch.setattr(opencode, "find_session", lambda *a: (asked.append(a), "ses_2")[1])
        stub.routes[("GET", "/api/session/ses_2/message")] = (200, {"data": FAILED})
        error = last_error(h, "opencode", "builder", [ENTRY], ROOT, role="builder", rang_at=1234.5)
        assert error == "APIError: No allowed providers (404)"
        assert asked == [("builder", ROOT, 1234.5)]


    def test_a_clean_session_on_the_server_is_no_error(herdr_proc, stub, no_store):
        h, proc = herdr_proc
        attach(proc, stub.port)
        write_file(session_path("builder"), "ses_1")
        clean = {"data": [{"type": "assistant", "finish": "stop"}]}
        stub.routes[("GET", "/api/session/ses_1/message")] = (200, clean)
        assert last_error(h, "opencode", "builder", [ENTRY], ROOT, role="builder", rang_at=1.0) is None


    @pytest.mark.parametrize("server", ["none", "silent"])
    def test_without_an_answering_server_the_error_comes_from_opencode_db(
        herdr_proc, stub, monkeypatch, server
    ):
        h, proc = herdr_proc
        attach(proc, stub.port)
        if server == "none":
            proc.replies[("pane", "process-info")] = process_info(["opencode"])
        write_file(session_path("builder"), "ses_1")
        seen: list[tuple[Any, ...]] = []
        monkeypatch.setattr(opencode, "session_error", lambda *a: (seen.append(a), "gone")[1])
        stub.routes[("GET", "/api/session/ses_1/message")] = (500, None)
        assert last_error(h, "opencode", "builder", [ENTRY], ROOT, role="b", rang_at=1.0) == "gone"
        assert seen == [("opencode", "ses_1", ROOT)]


    def test_without_any_session_there_is_nothing_to_look_up(herdr_proc, no_store):
        h, proc = herdr_proc
        assert last_error(h, "opencode", "builder", [ENTRY], ROOT, role="builder", rang_at=9.0) is None
        assert no_store == [("builder", ROOT, 9.0)]
        assert not proc.called_with("pane", "process-info")


    def test_a_claude_session_is_read_from_the_listing_without_asking(herdr_proc, monkeypatch):
        h, proc = herdr_proc
        monkeypatch.setattr(opencode, "find_session", lambda *a: pytest.fail("claude has no server"))
        monkeypatch.setattr(opencode, "session_error", lambda kind, sid, root: f"{kind}:{sid}:{root}")
        listing = [{**ENTRY, "agent_session": {"value": "ses_c"}}]
        error = last_error(h, "claude", "builder", listing, ROOT, role="builder", rang_at=1.0)
        assert error == "claude:ses_c:/repo"
        assert not proc.called_with("pane", "process-info")

Run: `uv run pytest -q tests/test_opencode.py` — Expected: FAIL
(`ImportError: cannot import name 'capture_session'`).

### Schritt 2 — Implementierung

`lean_herdr/opencode.py`: die Importzeilen von `import base64` bis
`from lean_herdr.orderlog import lean_ctx_data_dir` (Zeilen 23–41) ersetzen durch:

    import base64
    import contextlib
    import functools
    import http.client
    import itertools
    import json
    import os
    import secrets
    import shlex
    import socket
    import sqlite3
    import tempfile
    import time
    import urllib.parse
    import urllib.request
    from collections.abc import Callable, Mapping
    from dataclasses import dataclass
    from pathlib import Path
    from typing import Any

    from lean_herdr.export import OPENCODE_DB, find_error, session_error, session_id_from_agent_list
    from lean_herdr.herdr import Herdr
    from lean_herdr.orderlog import lean_ctx_data_dir

und ans Dateiende (nach `verify`) anhängen:

    def _read(path: Callable[[], Path]) -> str | None:
        """The stripped text behind `path()`, or None.

        `path` is resolved inside the guard: without a HOME, `lean_ctx_data_dir()`
        raises RuntimeError -- a file that cannot be found, not a reason to raise
        out of a fallback path.
        """
        try:
            return path().read_text(encoding="utf-8").strip() or None
        except OSError, ValueError, RuntimeError:
            return None


    def _remember(agent: str, session: str) -> bool:
        """`session` into `<agent>.session`, whole and 0600. False when the file refuses."""
        try:
            ensure_files_dir()
            _write_private(session_path(agent), session)
        except OSError, RuntimeError:
            return False
        return True


    def _foreground(info: Mapping[str, Any]) -> list[dict[str, Any]]:
        """`.result.process_info.foreground_processes` of `herdr pane process-info`, or []."""
        node: Any = info
        for key in ("result", "process_info", "foreground_processes"):
            node = node.get(key) if isinstance(node, dict) else None
        return [p for p in node if isinstance(p, dict)] if isinstance(node, list) else []


    def _local_port(url: Any) -> int | None:
        """The port of `http://127.0.0.1:<port>`; None for any other URL."""
        if not isinstance(url, str):
            return None
        parts = urllib.parse.urlsplit(url)
        try:
            port = parts.port
        except ValueError:
            return None
        return port if parts.scheme == "http" and parts.hostname == HOST and port else None


    def _port_in(argv: Any) -> int | None:
        """The port of `--server http://127.0.0.1:<port>` (or `--server=...`) in one argv.

        Our host and plain http only: a TUI attached anywhere else -- the shared
        background service included -- is no server of this pane.
        """
        if not isinstance(argv, list):
            return None
        urls = [after for flag, after in itertools.pairwise(argv) if flag == "--server"]
        urls += [a.partition("=")[2] for a in argv if isinstance(a, str) and a.startswith("--server=")]
        return next((port for port in map(_local_port, urls) if port), None)


    def server_for(herdr: Herdr, agent: str, entry: Mapping[str, Any] | None = None) -> Server | None:
        """The server of `agent`'s pane, or None.

        The pane out of `entry` -- the `agent list` entry the caller already holds
        -- or out of one `agent list` of our own; the port out of the TUI's
        `--server` in that pane's foreground argv; the password out of
        `<agent>.secret`; the session out of `<agent>.session`, if there is one.
        Never out of `--session` in the argv: that names the first session only,
        and after a typed `/clear` it is stale. A server that is not ours answers
        401, and every method then says False or None.
        """
        if entry is None:
            entry = next((a for a in herdr.agent_list() if a.get("name") == agent), None)
        pane = str((entry or {}).get("pane_id") or "")
        if not pane:
            return None
        ports = [_port_in(p.get("argv")) for p in _foreground(herdr.pane_process_info(pane))]
        port = next((p for p in ports if p), None)
        secret = _read(lambda: secret_path(agent)) if port else None
        if port is None or secret is None:
            return None
        return Server(port, secret, session=_read(lambda: session_path(agent)))


    def capture_session(herdr: Herdr, name: str, entry: Mapping[str, Any] | None = None) -> str | None:
        """The one session running in `name`'s server, written to `<name>.session` -- or None.

        The server belongs to this pane alone and `active` names only its own
        sessions, so a single running one is the order's. None, two, or no server
        at all capture nothing, and the file stays as it was.
        """
        server = server_for(herdr, name, entry)
        running = server.active() if server is not None else None
        if not running or len(running) != 1:
            return None
        return running[0] if _remember(name, running[0]) else None


    def find_session(
        role: str, directory: str | Path, since: float, *, db_path: Path | None = None
    ) -> str | None:
        """The newest session in `opencode.db` of agent `role` in `directory` since `since`.

        opencode 2.0 writes its sessions to `session_v2`; `session` holds only what
        1.x left. `since` is in epoch seconds, `time_created` in milliseconds. Read-only,
        without `immutable`: the session looked for was written a moment ago, and
        may still sit in the WAL. None for a store that is missing, locked or of
        another shape. A fallback for `last_error` only -- an order that failed
        before any round saw it run -- never a binding.
        """
        path = Path(db_path) if db_path is not None else OPENCODE_DB
        try:
            con = sqlite3.connect(f"{path.absolute().as_uri()}?mode=ro", uri=True, timeout=2.0)
        except sqlite3.Error:
            return None
        try:
            row = con.execute(
                "SELECT id FROM session_v2 WHERE agent = ? AND directory = ? AND time_created >= ?"
                " ORDER BY time_created DESC LIMIT 1",
                (role, str(directory), since * 1000),
            ).fetchone()
        except sqlite3.Error:
            return None
        finally:
            con.close()
        return str(row[0]) if row and row[0] else None


    def clear(herdr: Herdr, kind: str, name: str) -> None:
        """Reset between two orders: `/clear` typed, without `--wait` (H4).

        opencode 2.0 cannot be steered from outside the TUI, and after `/clear` no
        session exists until the next prompt -- so the key stays the way. For
        opencode the session file goes first: the last order's session has had its
        turn, and a file left lying would lead `last_error` into the wrong order.
        `capture_session` finds the next one.
        """
        if kind == "opencode":
            with contextlib.suppress(OSError, RuntimeError):
                session_path(name).unlink(missing_ok=True)
        herdr.agent_prompt(name, "/clear", wait=False)


    def last_error(
        herdr: Herdr,
        kind: str,
        name: str,
        listing: list[dict[str, Any]],
        root: Path,
        *,
        role: str,
        rang_at: float,
    ) -> str | None:
        """The error of the agent's order: from its server, else from the session store.

        claude as before: the session out of `listing`, the caller's `agent list`.
        opencode: the session out of `<name>.session`, else the newest of `role`
        in the worker's directory `root` since the bell rang at `rang_at` -- an
        order that failed before any round saw it run. Its messages come from the
        pane's server; without one that answers -- a crashed worker has none left,
        and that is exactly when this is asked -- from `opencode.db`.
        """
        if kind != "opencode":
            return session_error(kind, session_id_from_agent_list(listing, name), root)
        session = _read(lambda: session_path(name)) or find_session(role, root, rang_at)
        if session is None:
            return None
        entry = next((a for a in listing if a.get("name") == name), None)
        server = server_for(herdr, name, entry)
        history = None
        if server is not None:
            history = Server(server.port, server.secret, session=session).messages()
        if history is not None:
            return find_error(history)
        return session_error("opencode", session, root)

Run: `uv run pytest -q tests/test_opencode.py` — Expected: PASS.

### Schritt 3 — `opencode.db` von 2.0 samt WAL lesen (Spec §2.6, §5)

Ohne Bedingung (Task 1, M5/M9/M14): opencode 2.0 schreibt die Nachrichten einer Session in
`session_message` (Spalten `session_id`, `type`, `seq`, `data`; `data` trägt den Eintrag ohne `type`),
nicht mehr in `message` — `export.opencode_messages` fände ohne Umstellung nichts. Mit `immutable=1`
liest SQLite zudem die WAL-Datei nicht und sieht die jüngsten Nachrichten nicht — genau die des
abgestürzten Auftrags, dessen Fehler `last_error` ohne Server in `opencode.db` sucht. `find_error`
findet den Fehler in den Einträgen von 2.0 (M14).

1. `tests/test_export.py` (importiert `json`, `sqlite3`, `opencode_messages` und `session_error`
   schon): den Helfer `_opencode_db` und die Tests `test_opencode_messages_reads_only_its_own_session`
   und `test_session_error_finds_the_error_in_the_opencode_store` ersetzen durch:

       def _opencode_db(tmp_path, session_id, messages):
           """opencode 2.0's store, minimal: session_message(session_id, type, seq, data).

           `type` is a column of its own; `data` holds the rest of the entry.
           """
           path = tmp_path / "opencode.db"
           con = sqlite3.connect(path)
           con.execute(
               "CREATE TABLE session_message (session_id TEXT, type TEXT, seq INTEGER, data TEXT)"
           )
           for seq, message in enumerate(messages):
               data = {key: value for key, value in message.items() if key != "type"}
               con.execute(
                   "INSERT INTO session_message VALUES (?, ?, ?, ?)",
                   (session_id, message["type"], seq, json.dumps(data)),
               )
           con.commit()
           con.close()
           return path


       def test_opencode_messages_reads_only_its_own_session_in_order(tmp_path):
           entries = [{"type": "user", "text": "go"}, {"type": "assistant", "finish": "stop"}]
           path = _opencode_db(tmp_path, "s1", entries)
           con = sqlite3.connect(path)
           insert = "INSERT INTO session_message VALUES (?, ?, ?, ?)"
           con.execute(insert, ("s2", "user", 0, json.dumps({"text": "foreign"})))
           con.execute(insert, ("s1", "synthetic", -1, json.dumps({"text": "first"})))
           con.commit()
           con.close()
           assert opencode_messages("s1", path) == [{"type": "synthetic", "text": "first"}, *entries]


       def test_session_error_finds_the_error_in_the_opencode_store(tmp_path):
           failed = {
               "type": "assistant",
               "finish": "error",
               "error": {"type": "provider.invalid-request", "message": "No allowed providers."},
           }
           path = _opencode_db(tmp_path, "s1", [{"type": "user", "text": "go"}, failed])
           error = session_error("opencode", "s1", tmp_path, db_path=path)
           assert error == "provider.invalid-request: No allowed providers."

   Ans Dateiende anhängen:

       def test_the_opencode_store_is_read_with_what_still_sits_in_the_wal(tmp_path):
           """A session that failed a moment ago lives in the WAL until opencode checkpoints.

           `immutable=1` reads the main file only and misses it (reproduced on a WAL database,
           2026-09-18).
           """
           path = tmp_path / "opencode.db"
           writer = sqlite3.connect(path)
           writer.execute("PRAGMA journal_mode=WAL")
           writer.execute("PRAGMA wal_autocheckpoint=0")
           writer.execute(
               "CREATE TABLE session_message (session_id TEXT, type TEXT, seq INTEGER, data TEXT)"
           )
           failed = json.dumps({"error": {"type": "provider.invalid-request", "message": "gone"}})
           writer.execute("INSERT INTO session_message VALUES ('s1', 'assistant', 1, ?)", (failed,))
           writer.commit()
           try:
               error = session_error("opencode", "s1", tmp_path, db_path=path)
               assert error == "provider.invalid-request: gone"
           finally:
               writer.close()

   Run: `uv run pytest -q tests/test_export.py` — Expected: FAIL (die drei geänderten bzw. neuen Tests).
2. `lean_herdr/export.py`: die Funktion `opencode_messages` ganz ersetzen durch:

       def opencode_messages(session_id: str, db_path: str | Path | None = None) -> list[dict[str, Any]]:
           """The entries of this session from opencode's SQLite store, oldest first.

           opencode 2.0 keeps them in `session_message`: `type` in a column of its
           own, the rest of the entry in `data`. Put back together they have the
           shape of the server's `GET /api/session/{S}/message` entries. 1.x's
           `message` table is no longer written.

           Read-only, without `immutable`: opencode keeps its newest writes in the
           WAL, and `immutable=1` would hide exactly the session that just failed
           (reproduced 2026-09-18). In WAL mode a reader never blocks the writer.
           """
           path = Path(db_path) if db_path is not None else OPENCODE_DB
           if not path.is_file():
               return []
           try:
               con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=2.0)
           except sqlite3.Error:
               return []
           try:
               rows = con.execute(
                   "SELECT type, data FROM session_message WHERE session_id = ? ORDER BY seq",
                   (session_id,),
               ).fetchall()
           except sqlite3.Error:
               return []
           finally:
               con.close()
           messages: list[dict[str, Any]] = []
           for kind, raw in rows:
               try:
                   data = json.loads(raw)
               except json.JSONDecodeError, TypeError:
                   continue
               if isinstance(data, dict):
                   messages.append({"type": kind, **data})
           return messages

   Run: `uv run pytest -q tests/test_export.py` — Expected: PASS.

### Schritt 4 — Messen, prüfen, committen

@call loc(opencode export)
@call verify(lean_herdr/opencode.py lean_herdr/export.py tests/test_opencode.py tests/test_export.py)
@call py_gate(lean_herdr/opencode.py lean_herdr/export.py tests/test_opencode.py tests/test_export.py)
@call commit("lean_herdr/opencode.py lean_herdr/export.py tests/test_opencode.py tests/test_export.py", "feat(opencode): find a pane's server, capture an order's session, and read its error -- the WAL included")
@phase-end

@phase "task-4"
## Task 4: `herdr.free_pane` öffentlich, `INTERRUPT_KEY`; `opencode.start`

**Files:** Modify `lean_herdr/herdr.py`, `lean_herdr/opencode.py`, `lean_herdr/plugin/herdr-plugin.toml`,
`tests/test_herdr.py`, `tests/test_opencode.py`.

**Consumes:** Task 2 (`Launch`, `NO_SERVER`, `verify`, `free_port`, `serve_line`, `model_ref`,
`Server`, `KILL_JOB_LINE`, `SESSION_TIMEOUT_S`, `VERIFY_CALL_TIMEOUT_S`); Task 3 (`_remember`,
`herdr_proc`, `ROOT` und `stub` im Test); Task 1 (M12, M17).

@call recall_context("lean-herdr AB measurements M12 M17")

**Interfaces — Produces** (Index, Übergabe AB → C):
- `herdr.INTERRUPT_KEY = "ctrl+c"`
- `herdr.free_pane(herdr: Herdr, pane: str, *, sleep: Callable[[float], None], now: Callable[[], float]) -> None`
  — bisher `_free_pane`; sendet `INTERRUPT_KEY`; `start_agent` ruft `free_pane`
- `opencode.start(herdr: Herdr, name: str, launch: Launch, *, pane: str, agent_args: Sequence[str], role: str, model: str, cwd: str | Path, retry: bool, verify_timeout_s: float, **start_kwargs: Any) -> dict[str, Any]`
  — Antworten: die von `start_agent` unverändert, bei Erfolg zusätzlich `"session": S`; dazu
  `{"ok": False, "error": "opencode_no_server" | "opencode_no_session" | "pane_run_failed"}`

### Schritt 1 — `free_pane`, `INTERRUPT_KEY` und `min_herdr_version`

`lean_herdr/herdr.py`:

1. Den Kommentar ``#: How long `ctrl-c` gets to clear the pane before the second attempt.``
   (`herdr.py:69`) durch `#: How long the interrupt gets to clear the pane before the second attempt.`
   ersetzen und nach `PANE_FREE_INTERVAL_S = 0.5` (`herdr.py:71`), hinter einer Leerzeile, einfügen:

       #: The key `free_pane` sends. herdr 0.9.1 refuses `ctrl-c` with `invalid_key:
       #: unsupported key ctrl-c` and takes `ctrl+c` (measured 2026-09-18).
       INTERRUPT_KEY = "ctrl+c"

2. `def _free_pane(` (`herdr.py:374`) → `def free_pane(`; die erste Docstring-Zeile
   ``"""`ctrl-c` the pane, then wait until no agent claims it any more.`` (`herdr.py:381`) durch
   diese vier Zeilen ersetzen:

           """INTERRUPT_KEY into the pane, then wait until no agent claims it any more.

           Public: ending a TUI on purpose -- to start it again on a new server --
           goes the same way as ending a hung start.

3. In `free_pane` beide `herdr.pane_send_keys(pane, "ctrl-c")` (`herdr.py:402`, `herdr.py:410`) →
   `herdr.pane_send_keys(pane, INTERRUPT_KEY)`.
4. In `start_agent`: im Docstring ``first one BEFORE `_free_pane` `` → ``first one BEFORE `free_pane` ``
   (`herdr.py:475`); der Aufruf `_free_pane(herdr, pane, sleep=sleep, now=now)` (`herdr.py:512`) →
   `free_pane(herdr, pane, sleep=sleep, now=now)`.

`tests/test_herdr.py`:

1. Im Import `from lean_herdr.herdr import (`: nach `HERDR_MIN_TIMEOUT_MS,` die Zeile `INTERRUPT_KEY,`;
   `_free_pane,` → `free_pane,`.
2. `test_pane_send_keys_puts_the_pane_id_first` (`test_herdr.py:110-113`): beide `"ctrl-c"` →
   `"ctrl+c"`; danach einfügen:

       def test_the_interrupt_is_the_key_herdr_takes():
           """herdr 0.9.1 answers `ctrl-c` with `invalid_key`; `ctrl+c` goes through (2026-09-18)."""
           assert INTERRUPT_KEY == "ctrl+c"

3. `proc.called_with("pane", "send-keys", "w8:p5", "ctrl-c")` (`test_herdr.py:413` und `:603`) →
   `proc.called_with("pane", "send-keys", "w8:p5", INTERRUPT_KEY)`.
4. `test_free_pane_sends_both_keys_before_it_may_end_on_an_empty_agent_list` (`test_herdr.py:432-434`):
   `_free_pane(` → `free_pane(`; nach der Zeile `assert len(keys) == 2, …` einfügen:

           assert [key[3:] for key in keys] == [["w8:p5", INTERRUPT_KEY]] * 2

`lean_herdr/plugin/herdr-plugin.toml`: `min_herdr_version = "0.8.0"` (Zeile 4) →
`min_herdr_version = "0.9.1"`. `ctrl+c` ist nur auf 0.9.1 gemessen (Spec §2.6), und die Spec setzt
0.9.1 voraus (Kopf, „Betrifft“). Kein Test liest den Wert: `tests/test_manifest.py` prüft Events und
Aktionen.

Run: `uv run pytest -q tests/test_herdr.py` — Expected: PASS.

### Schritt 2 — Tests zuerst

`tests/test_opencode.py`: den Importblock von `import inspect` bis zum `)` des Blocks
`from tests.doubles import (` (Zeilen 3–52) ersetzen durch:

    import inspect
    import json
    import shlex
    import socket
    import sqlite3
    import subprocess
    import sys
    import time
    from collections.abc import Iterator
    from dataclasses import dataclass, field
    from pathlib import Path
    from types import SimpleNamespace
    from typing import Any

    import pytest

    from lean_herdr import opencode
    from lean_herdr.herdr import Herdr
    from lean_herdr.opencode import (
        CONFIG_ENV,
        KILL_JOB_LINE,
        NO_SERVER,
        PASSWORD_ENV,
        SESSION_TIMEOUT_S,
        VERIFY_CALL_TIMEOUT_S,
        VERIFY_INTERVAL_S,
        Launch,
        Server,
        capture_session,
        clear,
        config_path,
        ensure_files_dir,
        files_dir,
        find_session,
        free_port,
        last_error,
        model_ref,
        prepare,
        secret_path,
        serve_line,
        server_for,
        session_path,
        start,
        verify,
    )
    from tests.doubles import (
        STUB_SESSION,
        Clock,
        Completed,
        FakeProc,
        StubServer,
        process_info,
        serve,
        tui_argv,
        which_stub,
    )

und vor der Zeile `# -- imports ---…` (Zeile 653) einfügen:

    # -- start ---------------------------------------------------------------------------------

    STARTED = {"ok": True, "reply": {"agent": "builder"}}


    @dataclass
    class Starts:
        """Stands in for `herdr.start_agent`: answers in turn, records every call.

        `had_session` says whether `<name>.session` existed when the TUI was started.
        """

        answers: list[dict[str, Any]]
        calls: list[dict[str, Any]] = field(default_factory=list)

        def __call__(self, _herdr: Any, name: str, **kwargs: Any) -> dict[str, Any]:
            self.calls.append({"name": name, "had_session": session_path(name).exists(), **kwargs})
            return self.answers[min(len(self.calls), len(self.answers)) - 1]


    @pytest.fixture
    def starting(monkeypatch, herdr_proc, stub) -> SimpleNamespace:
        """`start` against `stub`: the launch's port is the stub's, and so is every new one."""
        h, proc = herdr_proc
        starts = Starts(answers=[STARTED])
        monkeypatch.setattr(opencode, "start_agent", starts)
        monkeypatch.setattr(opencode, "free_port", lambda: stub.port)
        launch = Launch(
            env={CONFIG_ENV: "/d/builder.json"}, setup="export ...", port=stub.port, secret=SECRET
        )
        return SimpleNamespace(
            herdr=h, proc=proc, starts=starts, stub=stub, launch=launch, clock=Clock()
        )


    def run(s: SimpleNamespace, *, retry=True, budget=45.0, kind="opencode", launch=None, **rest):
        return start(
            s.herdr,
            "builder",
            launch or s.launch,
            pane="w1:p6",
            agent_args=["--base"],
            role="builder",
            model="openrouter/z-ai/glm-5.3",
            cwd=ROOT,
            retry=retry,
            verify_timeout_s=budget,
            kind=kind,
            retry_timeout_ms=45_000,
            sleep=s.clock.sleep,
            now=s.clock.now,
            **rest,
        )


    def typed(proc: FakeProc) -> list[str]:
        return [c[4] for c in proc.calls if c[1:3] == ["pane", "run"]]


    def test_a_claude_pane_starts_as_before_without_a_server(starting):
        assert run(starting, kind="claude", launch=NO_SERVER) == STARTED
        assert starting.starts.calls[0]["agent_args"] == ["--base"]
        assert typed(starting.proc) == []
        assert starting.stub.seen == []


    def test_an_opencode_pane_gets_its_server_its_first_session_and_then_the_tui(starting):
        port = starting.stub.port
        assert run(starting) == {**STARTED, "session": STUB_SESSION}
        assert typed(starting.proc) == [serve_line(port)]
        assert [(m, p) for m, p, _pw, _b in starting.stub.seen] == [
            ("GET", "/api/info"),
            ("POST", "/api/session"),
        ]
        assert starting.stub.seen[-1][3] == {
            "agent": "builder",
            "model": GLM,
            "location": {"directory": "/repo"},
        }
        call = starting.starts.calls[0]
        assert call["agent_args"] == [
            "--base",
            "--server",
            f"http://127.0.0.1:{port}",
            "--session",
            STUB_SESSION,
        ]
        assert call["had_session"] is True, "the session file before the TUI"
        assert session_path("builder").read_text(encoding="utf-8") == STUB_SESSION


    def test_the_tui_start_gets_every_other_argument_of_start_agent(starting):
        def blocked(_pane: str) -> None:
            return None

        run(starting, blocked=blocked, first_timeout_ms=6_000)
        call = starting.starts.calls[0]
        assert (call["kind"], call["pane"], call["blocked"]) == ("opencode", "w1:p6", blocked)
        assert (call["first_timeout_ms"], call["retry_timeout_ms"]) == (6_000, 45_000)


    def test_a_launch_without_a_password_is_opencode_no_server_and_types_nothing(starting):
        launch = Launch(env={CONFIG_ENV: "/d/builder.json"}, setup="", port=0, secret="")
        assert run(starting, launch=launch) == {"ok": False, "error": "opencode_no_server"}
        assert typed(starting.proc) == [] and starting.starts.calls == []


    def test_a_server_line_the_pane_refused_is_pane_run_failed(starting):
        starting.proc.replies[("pane", "run")] = Completed(returncode=1, stderr="pane not found")
        assert run(starting) == {"ok": False, "error": "pane_run_failed"}
        assert starting.starts.calls == [] and starting.stub.seen == []


    def test_a_silent_server_gets_a_second_one_on_a_new_port(starting):
        with serve(StubServer(secret=SECRET)) as silent:
            silent.routes[("GET", "/api/info")] = (503, None)
            launch = Launch(env={}, setup="export ...", port=silent.port, secret=SECRET)
            assert run(starting, launch=launch, budget=1.0)["session"] == STUB_SESSION
        port = starting.stub.port
        assert typed(starting.proc) == [serve_line(silent.port), KILL_JOB_LINE, serve_line(port)]
        assert starting.starts.calls[0]["agent_args"][-3] == f"http://127.0.0.1:{port}"


    def test_a_session_the_server_would_not_create_gets_a_second_server(starting):
        starting.stub.routes[("POST", "/api/session")] = [
            (500, None),
            (200, {"data": {"id": "ses_second"}}),
        ]
        assert run(starting)["session"] == "ses_second"
        port = starting.stub.port
        assert typed(starting.proc) == [serve_line(port), KILL_JOB_LINE, serve_line(port)]


    def test_two_silent_servers_are_opencode_no_server(starting):
        starting.stub.routes[("GET", "/api/info")] = (503, None)
        assert run(starting, budget=1.0) == {"ok": False, "error": "opencode_no_server"}
        assert len(typed(starting.proc)) == 3 and starting.starts.calls == []
        assert not session_path("builder").exists()


    def test_two_refused_sessions_are_opencode_no_session(starting):
        starting.stub.routes[("POST", "/api/session")] = (500, None)
        assert run(starting) == {"ok": False, "error": "opencode_no_session"}
        assert starting.starts.calls == []


    def test_the_keystroke_takes_no_second_server(starting):
        starting.stub.routes[("GET", "/api/info")] = (503, None)
        assert run(starting, retry=False, budget=1.0) == {"ok": False, "error": "opencode_no_server"}
        assert typed(starting.proc) == [serve_line(starting.stub.port)]


    def test_the_first_session_waits_its_own_deadline_or_what_the_keystroke_has_left(
        starting, monkeypatch
    ):
        asked: list[float] = []
        real = Server.create_session

        def spy(self: Server, **kwargs: Any) -> str | None:
            asked.append(kwargs["timeout_s"])
            return real(self, **kwargs)

        monkeypatch.setattr(opencode.Server, "create_session", spy)
        run(starting)
        answers = [(503, None), (503, None), (200, {"version": "2.0.6"})]
        starting.stub.routes[("GET", "/api/info")] = list(answers)
        run(starting, retry=False, budget=6.0)
        starting.stub.routes[("GET", "/api/info")] = list(answers)
        run(starting, retry=False, budget=0.4)
        assert asked == [SESSION_TIMEOUT_S, 6.0 - 2 * VERIFY_INTERVAL_S, VERIFY_CALL_TIMEOUT_S]


    @pytest.mark.parametrize(
        "failure",
        [
            {"ok": False, "error": "agent_blocked", "dialog": "Allow?"},
            {"ok": False, "error": "agent_start_failed"},
            {"ok": False, "error": "opencode_stuck"},
        ],
        ids=["blocked", "refused", "stuck"],
    )
    def test_a_failed_tui_start_comes_back_untouched(starting, failure):
        starting.starts.answers[:] = [failure]
        assert run(starting) == failure

Run: `uv run pytest -q tests/test_opencode.py` — Expected: FAIL (`ImportError: cannot import name 'start'`).

### Schritt 3 — `opencode.start`

`lean_herdr/opencode.py`: `from collections.abc import Callable, Mapping` →
`from collections.abc import Callable, Mapping, Sequence`; `from lean_herdr.herdr import Herdr` →
`from lean_herdr.herdr import Herdr, start_agent`; ans Dateiende anhängen:

    def _first_session(
        herdr: Herdr,
        pane: str,
        port: int,
        secret: str,
        *,
        role: str,
        model: str,
        cwd: str | Path,
        budget_s: float,
        keystroke: bool,
        sleep: Callable[[float], None],
        now: Callable[[], float],
    ) -> tuple[str | None, str]:
        """One server and its first session: (session id, "") or (None, the error's name)."""
        if not herdr.pane_run(pane, serve_line(port)):
            return None, "pane_run_failed"
        typed = now()
        if not verify(port, secret, budget_s, sleep=sleep, now=now):
            return None, NO_SERVER_ERROR
        deadline = SESSION_TIMEOUT_S
        if keystroke:
            # Herdr's handler process: what is left of the one budget, and no less than a call.
            left = budget_s - (now() - typed)
            deadline = min(SESSION_TIMEOUT_S, max(left, VERIFY_CALL_TIMEOUT_S))
        session = Server(port, secret).create_session(
            agent=role, model=model_ref(model), directory=cwd, timeout_s=deadline
        )
        return (session, "") if session else (None, NO_SESSION_ERROR)


    def start(
        herdr: Herdr,
        name: str,
        launch: Launch,
        *,
        pane: str,
        agent_args: Sequence[str],
        role: str,
        model: str,
        cwd: str | Path,
        retry: bool,
        verify_timeout_s: float,
        **start_kwargs: Any,
    ) -> dict[str, Any]:
        """The one start of every pane: for opencode its server, the first session, then the TUI.

        `start_kwargs` are `herdr.start_agent`'s own (`kind`, the budgets,
        `blocked`, `sleep`, `now`); claude goes straight there, as before.

        opencode: `serve_line` typed into the pane, `verify` up to
        `verify_timeout_s` after the typing, then the first session with the
        role's agent, its model and the directory `cwd`. Here the server loads the
        project and its plugin -- the bootstrap that hung on a project's first
        start under 1.x. A silent server, or a session it would not create, gets
        one more attempt with `retry`: KILL_JOB_LINE ends this server -- an aborted
        bootstrap warms the project, as it did in 1.x -- and a new one starts on a
        new port. The TUI is not running yet, so no `free_pane`. A second failure,
        or the first without `retry` (the keystroke, whose first session gets only
        what is left of `verify_timeout_s`), is `opencode_no_server` or
        `opencode_no_session`. Then `<name>.session`, and `start_agent` with
        `--server <url> --session <id>` behind `agent_args`: its answers come back
        untouched, a start that worked with `session` beside them.
        """
        if start_kwargs.get("kind") != "opencode":
            return start_agent(herdr, name, pane=pane, agent_args=agent_args, **start_kwargs)
        if not launch.port:
            return {"ok": False, "error": NO_SERVER_ERROR}
        attempt = functools.partial(
            _first_session,
            herdr,
            pane,
            secret=launch.secret,
            role=role,
            model=model,
            cwd=cwd,
            budget_s=verify_timeout_s,
            keystroke=not retry,
            sleep=start_kwargs.get("sleep", time.sleep),
            now=start_kwargs.get("now", time.monotonic),
        )
        port = launch.port
        session, error = attempt(port)
        if session is None and retry and error != "pane_run_failed":
            herdr.pane_run(pane, KILL_JOB_LINE)
            try:
                port = free_port()
            except OSError:
                return {"ok": False, "error": error}
            session, error = attempt(port)
        if session is None:
            return {"ok": False, "error": error}
        _remember(name, session)
        server_args = ["--server", Server(port, launch.secret).url, "--session", session]
        started = start_agent(
            herdr, name, pane=pane, agent_args=[*agent_args, *server_args], **start_kwargs
        )
        return {**started, "session": session} if started["ok"] else started

Run: `uv run pytest -q tests/test_opencode.py tests/test_herdr.py` — Expected: PASS.

M12 und M17 brauchen hier keinen bedingten Schritt: ein hängender Server endet mit KILL_JOB_LINE (sonst
hätte Task 1 mit BLOCKED geendet), und der zweite Versuch sitzt an jeder der drei Stellen — Server und
erste Session hier, die Oberfläche in `start_agent` (`opencode_stuck`).

### Schritt 4 — Messen, prüfen, committen

@call loc(opencode herdr)
@call verify(lean_herdr/herdr.py lean_herdr/opencode.py lean_herdr/plugin/herdr-plugin.toml tests/test_herdr.py tests/test_opencode.py)
@call py_gate(lean_herdr/herdr.py lean_herdr/opencode.py tests/test_herdr.py tests/test_opencode.py)
@call commit("lean_herdr/herdr.py lean_herdr/opencode.py lean_herdr/plugin/herdr-plugin.toml tests/test_herdr.py tests/test_opencode.py", "feat(opencode): one start path -- a server per pane, the first session over the API, then the TUI")
@phase-end

@phase "task-5"
## Task 5: `dispatch` — Start über `opencode.start`, `/clear` getippt, Session eines Auftrags

**Files:** Modify `lean_herdr/dispatch.py`, `tests/conftest.py`, `tests/test_dispatch.py`,
`tests/test_dispatch_await.py`.

**Consumes:** Tasks 2–4 (`NO_SERVER`, `prepare`, `config_path`, `start`, `clear`, `capture_session`,
`last_error`, `session_path`, `serve_line`, `KILL_JOB_LINE`; `StubServer`, `serve`, `STUB_SESSION`,
`tui_argv`, `process_info`).

**Interfaces — Produces:**
- `agent_args("opencode", …) == []`; claude unverändert.
- Neuer opencode-Pane: `pane_split` trägt zusätzlich `OPENCODE_CONFIG=<config_path(role)>`; `pane_run`
  tippt erst die `PATH`-Zeile (falls `.lean-ctx/lean-herdr/bin`), dann `launch.setup`, dann (in
  `opencode.start`) `serve_line`; die Oberfläche startet mit `-- --server <url> --session <id>`.
- Zusätzliche Antworten `{"ok": False, "pane": <pane>, "agent_id": None, "error": "opencode_no_server" | "opencode_no_session"}`;
  `pane_run_failed` auch für die Passwort- und die Server-Zeile.
- Vorhandener Agent: nach der Blockade-Prüfung `opencode.clear(herdr, req.kind, name)`.
- `await_task`: `rang_at = time.time()` beim Klingeln; danach je Runde `opencode.capture_session`, bis
  es eine Session liefert (nur `kind = "opencode"`); nach der Frist
  `opencode.last_error(…, role=req.role, rang_at=rang_at)`.
- `tests/conftest.py`: Fixture `opencode_server` (ein `StubServer`, zu dem jeder `free_port` führt).
- Wörtlich in `dispatch()`: `launch = opencode.NO_SERVER`, `if req.kind == "opencode":`,
  `launch = opencode.prepare(name, opencode.config_path(req.role))`, `opencode.clear(herdr, req.kind, name)`.

### Schritt 1 — Fixture `opencode_server`

`tests/conftest.py`: die ersten drei Zeilen (Docstring, Leerzeile, `import pytest`) ersetzen durch:

    """Suite-wide fixtures."""

    from collections.abc import Iterator

    import pytest

    from tests.doubles import StubServer, serve

und ans Dateiende anhängen:

    @pytest.fixture
    def opencode_server(monkeypatch) -> Iterator[StubServer]:
        """opencode 2.0's server for one test: every port `opencode.free_port` draws leads to it.

        A start then types `serve_line(<its port>)` into the pane, and `verify` and the
        first session reach this stub. It takes any password -- `prepare` draws its own.
        """
        with serve() as stub:
            monkeypatch.setattr("lean_herdr.opencode.free_port", lambda: stub.port)
            yield stub

### Schritt 2 — Tests zuerst

`tests/test_dispatch.py`:

1. Nach `from lean_herdr import dispatch as dispatch_module` die Zeile
   `from lean_herdr import opencode as opencode_module`; nach
   `from lean_herdr.herdr import FIRST_START_TIMEOUT_MS, Herdr, timeout_ms_for` einfügen:

       from lean_herdr.opencode import (
           CONFIG_ENV,
           KILL_JOB_LINE,
           PASSWORD_ENV,
           config_path,
           secret_path,
           serve_line,
           session_path,
       )

   und `from tests.doubles import Completed, FakeProc, agent_started, which_stub, write_role_fixture`
   (`test_dispatch.py:30`) ersetzen durch:

       from tests.doubles import (
           STUB_SESSION,
           Completed,
           FakeProc,
           agent_started,
           which_stub,
           write_role_fixture,
       )

2. `test_opencode_is_told_the_role_not_the_prompt_files_stem` (`test_dispatch.py:145-148`) ersetzen durch:

       def test_opencode_takes_neither_model_nor_agent_on_the_command_line():
           """opencode 2.0's TUI refuses both flags: the first session carries them (`opencode.start`)."""
           assert agent_args("opencode", "m", Path("/elsewhere/strict.md"), "reviewer", root=ROOT) == []

3. `test_a_worker_start_goes_through_the_same_helper` (`test_dispatch.py:392-410`): im Docstring
   `retry, one pair of error names.` → `` retry, one pair of error names. `opencode.start` wraps it for every kind. ``;
   `real = dispatch_module.start_agent` → `real = opencode_module.start_agent`;
   `monkeypatch.setattr(dispatch_module, "start_agent", spy)` →
   `monkeypatch.setattr(opencode_module, "start_agent", spy)`; als letzte Zeile anhängen:

           assert not hasattr(dispatch_module, "start_agent"), "one start path: opencode.start"

4. `test_a_hung_worker_start_is_opencode_stuck` (`test_dispatch.py:413-430`): `dispatch_module,` →
   `opencode_module,`.
5. Ans Dateiende (nach `test_a_failed_path_export_starts_no_agent`) anhängen:

       # -- opencode's server ---------------------------------------------------------------


       def oc_req(**kwargs) -> DispatchRequest:
           """An opencode worker on an OpenRouter model -- the kind that gets a server of its own."""
           return req(kind="opencode", model="openrouter/deepseek/deepseek-v3.2", **kwargs)


       IDLE_WORKER = {"name": "builder", "pane_id": "w1:p6", "agent_status": "idle"}


       def pane_lines(h_proc: FakeProc) -> list[str]:
           """Every line typed into a pane's shell, in order."""
           return [c[4] for c in h_proc.calls if c[1:3] == ["pane", "run"]]


       def test_an_opencode_worker_gets_its_config_on_the_split_and_its_password_by_file(
           world, opencode_server
       ):
           h_proc, _ = world
           result = run_dispatch(world, reg=registry(), request=oc_req())
           assert result["ok"] is True, result
           split = next(c for c in h_proc.calls if c[1:3] == ["pane", "split"])
           assert f"{CONFIG_ENV}={config_path('builder')}" in split
           assert not any(arg.startswith(f"{PASSWORD_ENV}=") for arg in split)
           secret = secret_path("builder").read_text(encoding="utf-8")
           assert secret not in " ".join(" ".join(c) for c in h_proc.calls), "never in argv"
           quoted = shlex.quote(str(secret_path("builder")))
           assert pane_lines(h_proc) == [
               f'export {PASSWORD_ENV}="$(cat {quoted})"',
               serve_line(opencode_server.port),
           ]
           assert opencode_server.seen[0][2] == secret, "the server is asked with the pane's password"


       def test_the_path_line_comes_first_then_the_password_then_the_server(
           world, opencode_server, tmp_path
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
           lines = pane_lines(h_proc)
           assert [line.split("=")[0] for line in lines[:2]] == ["export PATH", f"export {PASSWORD_ENV}"]
           assert lines[2:] == [serve_line(opencode_server.port)]
           verbs = [c[1:3] for c in h_proc.calls]
           runs = [i for i, verb in enumerate(verbs) if verb == ["pane", "run"]]
           assert verbs.index(["pane", "split"]) < runs[0] and runs[-1] < verbs.index(["agent", "start"])


       def test_the_first_session_carries_role_model_and_the_workers_directory(world, opencode_server):
           h_proc, _ = world
           assert run_dispatch(world, reg=registry(), request=oc_req())["ok"] is True
           body = next(b for m, p, _pw, b in opencode_server.seen if (m, p) == ("POST", "/api/session"))
           assert body == {
               "agent": "builder",
               "model": {"providerID": "openrouter", "id": "deepseek/deepseek-v3.2"},
               "location": {"directory": "/repo"},
           }
           start = next(c for c in h_proc.calls if c[1:3] == ["agent", "start"])
           assert start[start.index("--") + 1 :] == [
               "--server",
               f"http://127.0.0.1:{opencode_server.port}",
               "--session",
               STUB_SESSION,
           ], "no --model, no --agent: opencode 2.0 refuses both"
           assert session_path("builder").read_text(encoding="utf-8") == STUB_SESSION


       def test_a_failed_password_line_starts_no_server_and_no_agent(world, opencode_server):
           h_proc, _ = world
           h_proc.replies[("pane", "run")] = Completed(returncode=1, stderr="pane not found")
           result = run_dispatch(world, reg=registry(), request=oc_req())
           assert result == {"ok": False, "pane": "w1:p6", "agent_id": None, "error": "pane_run_failed"}
           assert len(pane_lines(h_proc)) == 1 and opencode_server.seen == []
           assert not any(c[1:3] == ["agent", "start"] for c in h_proc.calls)


       def test_a_silent_server_gets_one_more_on_a_new_port_then_is_opencode_no_server(world, monkeypatch):
           h_proc, _ = world
           ports = iter([4100, 4200])
           monkeypatch.setattr(opencode_module, "free_port", lambda: next(ports))
           monkeypatch.setattr(opencode_module, "verify", lambda *a, **kw: False)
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
           assert pane_lines(h_proc)[1:] == [serve_line(4100), KILL_JOB_LINE, serve_line(4200)]
           assert not any(c[1:3] == ["agent", "start"] for c in h_proc.calls)


       def test_a_claude_worker_gets_no_server_and_no_password_file(world):
           h_proc, _ = world
           assert run_dispatch(world, reg=registry())["ok"] is True
           assert not any(CONFIG_ENV in " ".join(c) for c in h_proc.calls)
           assert pane_lines(h_proc) == []
           assert not any("--server" in c for c in h_proc.calls)
           assert not secret_path("builder").exists()


       def test_a_reused_opencode_worker_drops_its_session_file_and_gets_a_typed_clear(world):
           h_proc, _ = world
           h_proc.replies = {("agent", "list"): {"result": {"agents": [IDLE_WORKER]}}}
           opencode_module.ensure_files_dir()
           session_path("builder").write_text("ses_last_order", encoding="utf-8")
           assert run_dispatch(world, reg=registry(), request=oc_req())["ok"] is True
           assert not session_path("builder").exists()
           typed = next(c for c in h_proc.calls if c[1:3] == ["agent", "prompt"])
           assert typed[3:5] == ["builder", "/clear"] and "--wait" not in typed
           assert pane_lines(h_proc) == [], "the worker lives on, its server with it"


       def test_a_blocked_opencode_worker_keeps_its_session_file_and_gets_no_clear(world):
           h_proc, _ = world
           h_proc.replies = {
               ("agent", "list"): {"result": {"agents": [{**IDLE_WORKER, "agent_status": "blocked"}]}},
               ("agent", "read"): "Allow this command?\n",
           }
           opencode_module.ensure_files_dir()
           session_path("builder").write_text("ses_last_order", encoding="utf-8")
           assert run_dispatch(world, reg=registry(), request=oc_req())["error"] == "agent_blocked"
           assert session_path("builder").exists(), "nothing happens to a worker waiting in a dialog"
           assert not h_proc.called_with("agent", "prompt")

`tests/test_dispatch_await.py`:

1. Importe: nach `import json` die Zeile `import time`; vor `from lean_herdr.dispatch import (` die
   Zeile `from lean_herdr import opencode as opencode_module`; nach
   `from lean_herdr.leanctx import CtxResponse, LeanCtx` die Zeile
   `from lean_herdr.opencode import ensure_files_dir, secret_path, session_path`;
   `from tests.doubles import FakeProc, ScriptedProc, which_stub` →
   `from tests.doubles import FakeProc, ScriptedProc, process_info, tui_argv, which_stub`.
2. `wait()` (`test_dispatch_await.py:49`): die Zeile
   `def wait(herdr, tmp_path, *events, timeout_ms=300_000, role="builder", worktree=None, **rest):`
   ersetzen durch (so, wie `ruff format` sie umbricht):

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

   und im `AwaitRequest` darunter `kind="claude",` durch `kind=kind,` ersetzen.
3. Vor `def test_timeout_for_a_gone_worktree_creates_nothing` (`test_dispatch_await.py:346`) einfügen:

       # -- an opencode worker and its server ------------------------------------------------

       WORKING = {"name": WORKER, "pane_id": "w1:p6", "agent_status": "working"}


       @pytest.fixture
       def served(herdr, opencode_server, monkeypatch):
           """WORKER's pane runs a TUI attached to `opencode_server`, working on its order.

           Neither opencode.db nor its search is read unless a test says so.
           """
           h, proc = herdr
           proc.replies = {
               ("agent", "list"): {"result": {"agents": [WORKING]}},
               ("pane", "process-info"): process_info(tui_argv(opencode_server.port)),
           }
           ensure_files_dir()
           secret_path(WORKER).write_text("pw", encoding="utf-8")
           monkeypatch.setattr(opencode_module, "find_session", lambda *a: None)
           monkeypatch.setattr(opencode_module, "session_error", lambda *a: None)
           return h, proc, opencode_server


       def open_order(h, proc, tmp_path, *, rounds=2, **rest):
           """The order stays `working` for `rounds` rounds; then the deadline passes."""
           clock = iter([0.0] * rounds + [99.0])
           return wait(
               (h, proc),
               tmp_path,
               created(),
               ("working", WORKER, {}),
               timeout_ms=1_000,
               kind="opencode",
               now=lambda: next(clock),
               **rest,
           )


       def test_an_opencode_worker_is_rung_by_keyboard_and_its_session_captured(served, tmp_path):
           h, proc, server = served
           server.routes[("GET", "/api/session/active")] = (200, {"data": {"ses_order": {}}})
           assert open_order(h, proc, tmp_path)["error"] == "no_reply"
           rings = [c for c in proc.calls if c[1:3] == ["agent", "prompt"]]
           assert len(rings) == 1 and "--wait" not in rings[0], "the bell is typed, as before"
           assert session_path(WORKER).read_text(encoding="utf-8") == "ses_order"


       def test_the_capture_stops_asking_once_it_has_the_session(served, tmp_path):
           h, proc, server = served
           server.routes[("GET", "/api/session/active")] = [
               (200, {"data": {}}),
               (200, {"data": {"ses_order": {}}}),
           ]
           open_order(h, proc, tmp_path, rounds=5)
           asked = [p for _m, p, _pw, _b in server.seen if p == "/api/session/active"]
           assert len(asked) == 2, "round 1 rings, rounds 2 and 3 ask, rounds 4 and 5 do not"


       def test_a_claude_worker_is_never_captured(herdr, tmp_path):
           _, proc = herdr
           clock = iter([0.0, 0.0, 0.0, 99.0])
           wait(
               herdr,
               tmp_path,
               created(),
               ("working", WORKER, {}),
               timeout_ms=1_000,
               now=lambda: next(clock),
           )
           assert not proc.called_with("pane", "process-info"), proc.flat()


       def test_the_timeout_reads_the_error_of_the_captured_session_over_the_server(
           served, tmp_path, monkeypatch
       ):
           h, proc, server = served
           monkeypatch.setattr(opencode_module, "session_error", lambda *a: pytest.fail("server answered"))
           server.routes[("GET", "/api/session/active")] = (200, {"data": {"ses_1": {}}})
           failed = {"name": "APIError", "data": {"message": "No allowed providers", "statusCode": 404}}
           history = {"data": [{"type": "assistant", "error": failed}]}
           server.routes[("GET", "/api/session/ses_1/message")] = (200, history)
           result = open_order(h, proc, tmp_path)
           assert result["error"] == "agent_error: APIError: No allowed providers (404)"


       def test_an_order_no_round_saw_running_is_looked_up_since_the_bell(served, tmp_path, monkeypatch):
           h, proc, _server = served
           proc.replies[("pane", "process-info")] = process_info(["opencode"])
           found: list[tuple] = []
           monkeypatch.setattr(opencode_module, "find_session", lambda *a: (found.append(a), "ses_2")[1])
           seen: list[tuple] = []
           monkeypatch.setattr(
               opencode_module, "session_error", lambda *a: (seen.append(a), "ProviderError: gone")[1]
           )
           before = time.time()
           assert open_order(h, proc, tmp_path)["error"] == "agent_error: ProviderError: gone"
           [(role, directory, rang_at)] = found
           assert (role, directory) == ("builder", ROOT)
           assert before <= rang_at <= time.time(), "the wall-clock time of the bell"
           assert seen == [("opencode", "ses_2", ROOT)]


       def test_a_blocked_opencode_worker_is_neither_rung_nor_asked(served, tmp_path):
           h, proc, server = served
           proc.replies[("agent", "list")] = {
               "result": {"agents": [{**WORKING, "agent_status": "blocked"}]}
           }
           proc.replies[("agent", "read")] = "Allow this command?\n"
           assert open_order(h, proc, tmp_path)["error"] == "agent_blocked"
           assert server.seen == []
           assert not proc.called_with("agent", "prompt"), proc.flat()

Run: `uv run pytest -q tests/test_dispatch.py tests/test_dispatch_await.py` — Expected: FAIL (u. a.
kein `OPENCODE_CONFIG` im Split, `agent_args` für opencode nicht leer, keine Session erfasst).

### Schritt 3 — `lean_herdr/dispatch.py`

1. Importe: `from lean_herdr import llm, openrouter` (`dispatch.py:22`) →
   `from lean_herdr import llm, opencode, openrouter`; die Zeile
   `from lean_herdr.export import session_error, session_id_from_agent_list` (`dispatch.py:30`)
   entfällt; im Block `from lean_herdr.herdr import (` (`dispatch.py:31-36`) entfällt `start_agent,`.
2. `agent_args`, Zweig `if kind == "opencode":` — die zwei Kommentarzeilen und
   `return ["--model", model, "--agent", role]` (`dispatch.py:195-197`) ersetzen durch:

               # opencode 2.0's TUI refuses `--model` and `--agent`: the first session,
               # created over the pane's server, carries both (`opencode.start`). The
               # role prompt hangs on agent.<role>.prompt in opencode.jsonc.
               return []

3. Zweig „vorhandener Agent“ bis `else:` — die zwei Kommentarzeilen ab `# Reset between two tasks`,
   `herdr.agent_prompt(name, "/clear", wait=False)` und `else:` (`dispatch.py:308-311`) ersetzen durch:

               # Reset between two tasks: /clear caps the context at the base load
               # and triggers NO lifecycle change (H4). opencode drops its session file first.
               opencode.clear(herdr, req.kind, name)
           else:
               # opencode only: a password and a port for the pane's server. The config
               # path rides on the split's env below; the password never does.
               launch = opencode.NO_SERVER
               if req.kind == "opencode":
                   launch = opencode.prepare(name, opencode.config_path(req.role))

4. Im `env={…}` des Splits nach `AGENT_ENV: name,` (`dispatch.py:328`) die Zeile `**launch.env,`
   (gleich eingerückt).
5. Den Block von `if bin_dir.is_dir() and not herdr.pane_run(` bis zur Kommentarzeile
   `# a human has to answer; nothing here answers it.` (`dispatch.py:341-361`) ersetzen durch
   (die Kommentarzeilen über `bin_dir` bleiben stehen):

               # The password line follows, both before the server; either failing starts nothing.
               path_line = f'export PATH={shlex.quote(str(bin_dir))}:"$PATH"' if bin_dir.is_dir() else ""
               for line in (path_line, launch.setup):
                   if line and not herdr.pane_run(pane, line):
                       return _result(False, pane, None, error="pane_run_failed")
               started = opencode.start(
                   herdr,
                   name,
                   launch,
                   pane=pane,
                   agent_args=agent_args(req.kind, req.model, req.role_file, req.role, root=root),
                   role=req.role,
                   model=req.model,
                   cwd=target_cwd,
                   retry=True,
                   verify_timeout_s=cfg.ready_timeout_s,
                   kind=req.kind,
                   first_timeout_ms=FIRST_START_TIMEOUT_MS,
                   retry_timeout_ms=timeout_ms_for(cfg.ready_timeout_s),
                   blocked=lambda started_pane: blocked_dialog(herdr, pane=started_pane),
               )
               if not started["ok"]:
                   # `agent_start_failed` is Herdr refusing after 0.0 s;
                   # `opencode_stuck` is opencode's first bootstrap in this project
                   # hanging, twice. ONE mechanism with `workspace up` -- a worktree
                   # is a new project to opencode, so a worker meets the very same
                   # hang the orchestrator does. `agent_blocked` carries the `dialog`
                   # a human has to answer; nothing here answers it.
                   # `opencode_no_server` / `opencode_no_session`: the pane's server
                   # stayed silent or made no first session, on two ports.

6. `await_task`: `has_rung = False` (`dispatch.py:511`) → `has_rung, captured, rang_at = False, False, 0.0`.
7. `await_task`, Klingel — `herdr.agent_prompt(name, WAKE_PROMPT.format(task_id=req.task_id), wait=False)`
   und `has_rung = True` (`dispatch.py:579-580`) ersetzen durch:

                   # Wall-clock seconds, taken BEFORE the bell: the session the typed prompt
                   # creates must not predate them (`last_error` compares with opencode.db).
                   has_rung, rang_at = True, time.time()
                   herdr.agent_prompt(name, WAKE_PROMPT.format(task_id=req.task_id), wait=False)
               elif req.kind == "opencode" and not captured:
                   # The order's session, from the pane's server, once it runs -- only reads.
                   captured = opencode.capture_session(herdr, name) is not None

8. `await_task`, Frist abgelaufen — den Aufruf `error = session_error(` … `)` (`dispatch.py:588-592`)
   ersetzen durch:

           listing, worker = herdr.agent_list(), _worker_root(req.worktree, herdr=herdr, root=root)
           error = opencode.last_error(
               herdr, req.kind, name, listing, worker, role=req.role, rang_at=rang_at
           )

Run: `uv run pytest -q tests/test_dispatch.py tests/test_dispatch_await.py tests/test_dispatch_uncovered_paths.py tests/test_dispatch_prereview.py`
— Expected: PASS.

### Schritt 4 — Messen, prüfen, committen

@call loc(dispatch opencode)

Expected zusätzlich: `dispatch` ≤ 672 (gemessen 671; bzw. Ausgangswert + 10, Task 1). Sonst vor dem
Commit Logik nach `opencode.py` ziehen.

@call verify(lean_herdr/dispatch.py tests/conftest.py tests/test_dispatch.py tests/test_dispatch_await.py)
@call py_gate(lean_herdr/dispatch.py tests/conftest.py tests/test_dispatch.py tests/test_dispatch_await.py)
@call commit("lean_herdr/dispatch.py tests/conftest.py tests/test_dispatch.py tests/test_dispatch_await.py", "feat(dispatch): start opencode workers on their own server and capture each order's session")
@phase-end

@phase "task-6"
## Task 6: `workspace.start_orchestrator` über `opencode.start`; der Tastendruck

**Files:** Modify `lean_herdr/workspace.py`, `tests/test_workspace.py`, `tests/test_handlers.py`; nur
bedingt (Schritt 3) `lean_herdr/handlers.py`; nur bedingt (Schritt 4) `lean_herdr/initcmd.py`,
`tests/test_initcmd.py`.

**Consumes:** Tasks 2–5 (`NO_SERVER`, `prepare`, `config_path`, `start`, `serve_line`,
`KILL_JOB_LINE`, `secret_path`; `STUB_SESSION`, Fixture `opencode_server`); Task 1 (M13:
`KEYSTROKE_READY_TIMEOUT_S`; M17: ob das Aufwärmen von `workspace init` den geteilten Service startet
oder der erste Start trotz `warmed: true` hängt); für Schritt 4 aus Task 2 `verify`, `free_port`,
`Server`, `HOST`, `PASSWORD_ENV`, `SECRET_BYTES`, `StubServer`, `serve`.

@call recall_context("lean-herdr AB measurements M13 M17")

**Interfaces — Produces:**
- `start_orchestrator` (damit `workspace up` und der Tastendruck): opencode-Orchestrator mit
  `OPENCODE_CONFIG=<config_path("orchestrator")>` nur am Split (nicht an `create_workspace`),
  Passwort `orch.secret`, `pane_run(setup)`, Start über
  `opencode.start(…, role=OPENCODE_ORCHESTRATOR, model=model, cwd=root, retry=retry_on_hang, verify_timeout_s=ready_timeout_s, …)`;
  weder `--agent` noch `--model` für opencode (die erste Session trägt beides; leeres `model` → ohne
  `model`), für claude unverändert.
- Zusätzliche Antworten `{"ok": False, "error": "pane_run_failed" | "opencode_no_server" | "opencode_no_session", "workspace": …, "pane": …}`.
- Wörtlich in `start_orchestrator()`: `launch = opencode.NO_SERVER`, `if kind == "opencode":`,
  `launch = opencode.prepare(ORCHESTRATOR_AGENT, opencode.config_path("orchestrator"))`.
- Tastendruck bei stillem Server: ein Server, kein zweiter, Notification `lean-herdr: opencode_no_server`.
  Inject bleibt getippt (`handle_inject` unverändert).
- Nur bedingt (Schritt 4): `initcmd.WARM_STOP_S = 3.0`;
  `initcmd._warm_opencode(root, *, spawn=subprocess.Popen, verify=opencode.verify) -> bool` —
  ein eigener `opencode serve`, nie ein `debug`-Befehl; `workspace_init` ruft `_warm_opencode(base)`.

### Schritt 1 — Tests zuerst

`tests/test_workspace.py`:

1. Importe: nach `import json` die Zeile `import shlex`; `from lean_herdr import workspace` →
   `from lean_herdr import opencode, workspace`; nach
   `from lean_herdr.llm import GENERATE_EFFORT, PREREVIEW_EFFORT` einfügen:

       from lean_herdr.opencode import (
           CONFIG_ENV,
           KILL_JOB_LINE,
           PASSWORD_ENV,
           config_path,
           secret_path,
           serve_line,
       )

   und im Block `from tests.doubles import (` vor `FakeProc,` die Zeilen `STUB_SESSION,` und
   `Completed,`.
2. Nach der Fixture `_project` (`test_workspace.py:32-37`) einfügen:

       @pytest.fixture(autouse=True)
       def _server(opencode_server):
           """Every opencode orchestrator here starts against a StubServer, never a real one."""
           return opencode_server

3. `test_a_hung_start_is_reported_as_opencode_stuck_with_pane_and_workspace`
   (`test_workspace.py:229-233`): `workspace,` → `opencode,`.
4. `test_the_orchestrator_start_goes_through_the_shared_helper` und
   `test_a_small_budget_shrinks_the_first_attempt_with_it` (`test_workspace.py:284`, `290`, `312`,
   `318`): `workspace.start_agent` → `opencode.start_agent` und
   `monkeypatch.setattr(workspace, "start_agent", spy)` → `monkeypatch.setattr(opencode, "start_agent", spy)`.
5. `test_the_success_path_carries_all_four_names` und `test_an_empty_model_means_no_model_flag_at_all`
   (`test_workspace.py:337-367`) ersetzen durch:

       def test_the_success_path_carries_all_four_names(monkeypatch, opencode_server):
           replies = {
               ("workspace", "list"): BY_WORKTREE,
               ("agent", "list"): NO_AGENTS,
               ("pane", "list"): PANES,
               ("pane", "split"): SPLIT,
           }
           herdr, proc = herdr_with(monkeypatch, replies)
           assert core(herdr) == {
               "ok": True,
               "workspace": "w3",
               "pane": "w3:p9",
               "agent": "orch",
               "agent_id": "mcp-42",
           }
           assert proc.called_with("agent", "start", "orch", "--kind", "opencode")
           url = f"http://127.0.0.1:{opencode_server.port}"
           assert proc.called_with("--", "--server", url, "--session", STUB_SESSION)


       def test_the_first_session_carries_the_orchestrator_and_its_model(monkeypatch, opencode_server):
           """opencode 2.0's TUI refuses `--agent` and `--model`: the first session names both."""
           replies = {
               ("workspace", "list"): BY_WORKTREE,
               ("agent", "list"): NO_AGENTS,
               ("pane", "list"): PANES,
               ("pane", "split"): SPLIT,
           }
           herdr, proc = herdr_with(monkeypatch, replies)
           core(herdr)
           core(herdr, model="openrouter/z-ai/glm-5.3")
           bodies = [b for m, p, _pw, b in opencode_server.seen if (m, p) == ("POST", "/api/session")]
           location = {"directory": str(ROOT)}
           assert bodies == [
               {"agent": "orchestrator", "location": location},
               {
                   "agent": "orchestrator",
                   "model": {"providerID": "openrouter", "id": "z-ai/glm-5.3"},
                   "location": location,
               },
           ], "an empty model leaves the server's default"
           assert not proc.called_with("--agent") and not proc.called_with("--model"), proc.flat()


       # -- opencode's server ----------------------------------------------------------------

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


       def pane_lines(proc: FakeProc) -> list[str]:
           """Every line typed into a pane's shell, in order."""
           return [c[4] for c in proc.calls if c[1:3] == ["pane", "run"]]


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


       def test_the_password_line_and_the_server_come_between_split_and_start(
           monkeypatch, opencode_server
       ):
           herdr, proc = herdr_with(monkeypatch, FOUND)
           core(herdr)
           quoted = shlex.quote(str(secret_path("orch")))
           assert pane_lines(proc) == [
               f'export {PASSWORD_ENV}="$(cat {quoted})"',
               serve_line(opencode_server.port),
           ]
           verbs = [c[1:3] for c in proc.calls]
           runs = [i for i, verb in enumerate(verbs) if verb == ["pane", "run"]]
           assert verbs.index(["pane", "split"]) < runs[0] and runs[-1] < verbs.index(["agent", "start"])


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


       @pytest.mark.parametrize(("retry", "servers"), [(True, 2), (False, 1)], ids=["up", "keystroke"])
       def test_a_silent_server_is_opencode_no_server(monkeypatch, retry, servers):
           herdr, proc = herdr_with(monkeypatch, FOUND)
           monkeypatch.setattr(opencode, "verify", lambda *a, **k: False)
           assert core(herdr, retry_on_hang=retry, waiter=_no_waiter) == {
               "ok": False,
               "error": "opencode_no_server",
               "workspace": "w3",
               "pane": "w3:p9",
           }
           serves = [line for line in pane_lines(proc) if line.startswith("opencode serve")]
           assert len(serves) == servers
           assert (KILL_JOB_LINE in pane_lines(proc)) is retry
           assert not any(c[1:3] == ["agent", "start"] for c in proc.calls)


       def test_a_first_session_the_server_would_not_create_is_opencode_no_session(
           monkeypatch, opencode_server
       ):
           herdr, _ = herdr_with(monkeypatch, FOUND)
           opencode_server.routes[("POST", "/api/session")] = (500, None)
           assert core(herdr, waiter=_no_waiter)["error"] == "opencode_no_session"


       def test_the_server_check_gets_the_callers_budget(monkeypatch):
           herdr, _ = herdr_with(monkeypatch, FOUND)
           asked: list[float] = []
           real = opencode.verify

           def spy(port: int, secret: str, timeout_s: float, **kw: Any) -> bool:
               asked.append(timeout_s)
               return real(port, secret, timeout_s, **kw)

           monkeypatch.setattr(opencode, "verify", spy)
           core(herdr, ready_timeout_s=6.0)
           assert asked == [6.0]


       def test_a_claude_orchestrator_gets_no_server(monkeypatch, opencode_server):
           replies = {
               ("workspace", "list"): {"result": {"workspaces": []}},
               ("agent", "list"): NO_AGENTS,
               ("pane", "list"): {"result": {"panes": [{"pane_id": "w7:p1", "workspace_id": "w7"}]}},
               ("pane", "split"): SPLIT,
           }
           herdr, proc = herdr_with(monkeypatch, replies)
           assert core(herdr, workspace_id="w7", kind="claude", model="opus")["ok"] is True
           assert not any(CONFIG_ENV in " ".join(c) for c in proc.calls)
           assert pane_lines(proc) == [] and opencode_server.seen == []
           assert proc.called_with("--", "--model", "opus", "--agent", "orchestrator")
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

1. `def test_bootstrap_starts_the_orchestrator_in_its_own_workspace(world, monkeypatch):`
   (`test_handlers.py:274`) ersetzen durch:

       def test_bootstrap_starts_the_orchestrator_in_its_own_workspace(
           world, monkeypatch, opencode_server
       ):

   und nach `assert "orch" in start and "opencode" in start` (`test_handlers.py:312`) einfügen:

           assert f"http://127.0.0.1:{opencode_server.port}" in start, "on the pane's own server"

2. Vor `def test_bootstrap_does_not_start_a_second_orchestrator` (`test_handlers.py:316`) einfügen:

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
           typed = [c[4] for c in h_proc.calls if c[1:3] == ["pane", "run"]]
           assert len([line for line in typed if line.startswith("opencode serve")]) == 1, (
               "no second server from Herdr's handler process"
           )
           assert not h_proc.called_with("agent", "start")

Run: `uv run pytest -q tests/test_workspace.py tests/test_handlers.py` — Expected: FAIL (u. a. kein
`OPENCODE_CONFIG` im Split, `--agent orchestrator` statt `--server`, kein `pane run`).

### Schritt 2 — `lean_herdr/workspace.py`

1. Importe: vor `from lean_herdr.bus import BusError, canonical_root` (`workspace.py:24`) die Zeile
   `from lean_herdr import opencode`; im Block `from lean_herdr.herdr import (` (`workspace.py:27-32`)
   entfällt `start_agent,`.
2. Von `pane = herdr.pane_split(root, pane=anchor, env=env)` bis zur Kommentarzeile
   `# never the pane.` (`workspace.py:222-256`) ersetzen durch:

           # opencode only: a password and a port for the pane's server. The config path
           # rides on the split's env; `create_workspace` above got neither -- its env is
           # workspace-wide -- and the password reaches no env at all.
           launch = opencode.NO_SERVER
           if kind == "opencode":
               launch = opencode.prepare(ORCHESTRATOR_AGENT, opencode.config_path("orchestrator"))
           pane = herdr.pane_split(root, pane=anchor, env={**env, **launch.env})
           if not pane:
               return {"ok": False, "error": "pane_split_failed", "workspace": target}
           if launch.setup and not herdr.pane_run(pane, launch.setup):
               return {"ok": False, "error": "pane_run_failed", "workspace": target, "pane": pane}

           # NOT agent_args(): that helper always sets --model and hands a claude
           # worker its role's settings file. A claude orchestrator is named directly,
           # and --model is omitted entirely when the config leaves it empty.
           # opencode 2.0's TUI takes neither flag: its first session carries agent
           # and model, and an empty model leaves the server's default.
           agent_args = ["--agent", OPENCODE_ORCHESTRATOR] if kind == "claude" else []
           if model and kind == "claude":
               agent_args = ["--model", model, *agent_args]
           # Both budgets come out of the ONE the caller granted. `up` grants 45 s
           # and gets the full FIRST_START_TIMEOUT_MS; the keystroke grants 6
           # (handlers.KEYSTROKE_READY_TIMEOUT_S) and its first attempt shrinks with
           # it -- a flat 12 s would have made a keystroke sit in Herdr's handler
           # process for twice what that cap allows. The server gets the same budget.
           started = opencode.start(
               herdr,
               ORCHESTRATOR_AGENT,
               launch,
               pane=pane,
               agent_args=agent_args,
               role=OPENCODE_ORCHESTRATOR,
               model=model,
               cwd=root,
               retry=retry_on_hang,
               verify_timeout_s=ready_timeout_s,
               kind=kind,
               first_timeout_ms=min(FIRST_START_TIMEOUT_MS, timeout_ms_for(ready_timeout_s)),
               retry_timeout_ms=timeout_ms_for(ready_timeout_s) if retry_on_hang else 0,
               blocked=lambda started_pane: blocked_dialog(herdr, pane=started_pane),
           )
           if not started["ok"]:
               # Five failures, five names, and the helper is the one that can tell
               # them apart: `agent_start_failed` is Herdr saying no after 0.0 s,
               # `opencode_stuck` is a start that did not reach readiness even on
               # the second attempt, `agent_blocked` is a dialog -- claude's folder
               # trust, say -- waiting for a human, and carries its `dialog`; nothing
               # here answers it. `opencode_no_server` and `opencode_no_session` are
               # the pane's server staying silent or making no first session -- twice
               # for `up`, once for the keystroke. All carry the pane, because the
               # tile is still there and the operator needs to find it -- the helper
               # aborts the PROCESS, never the pane.

Run: `uv run pytest -q tests/test_workspace.py tests/test_handlers.py` — Expected: PASS.

### Schritt 3 — bedingt: `KEYSTROKE_READY_TIMEOUT_S` (M13)

**Nur wenn Task 1 für `KEYSTROKE_READY_TIMEOUT_S` einen anderen Wert als `6.0` festgelegt hat.** Sonst
überspringen und das im Bericht sagen.

`lean_herdr/handlers.py`: `KEYSTROKE_READY_TIMEOUT_S = 6.0` (`handlers.py:46`) durch den Wert ersetzen
und über der Zeile, als letzten Absatz des Kommentars, einfügen (die Werte aus Task 1 eingesetzt):

    #:
    #: opencode 2.0 (measured 2026-09-18, warm): the pane's server answers after
    #: <T_serve_warm> s, its first session after <T_session_warm> s more, the TUI
    #: is ready after <T_tui_warm> s, the agent id registers after <T_reg> s. The
    #: keystroke gives each of the three phases this one budget -- twice the slowest.

`tests/test_handlers.py` braucht keine Änderung: `test_the_keystroke_waits_longer_than_the_agent_takes_to_register`
prüft weiter, dass der Wert über der warmen Messung und unter `ready_timeout_s` liegt.

Run: `uv run pytest -q tests/test_handlers.py` — Expected: PASS. In Schritt 5 dann
`lean_herdr/handlers.py` zu den Pfaden von `verify`, `py_gate` und `commit` nehmen.

### Schritt 4 — bedingt: `workspace init` wärmt über einen eigenen Server (M17, Spec §4.6)

**Nur wenn Task 1 (M17) festgehalten hat: das Aufwärmen von `workspace init` startete den geteilten
Service (Schritt 4.2: S1 `stopped`, S2 läuft), oder der erste Start hing, obwohl 4.2 `warmed: true`
meldete (einer der Schritte 4.7–4.9).** Sonst überspringen und das im Bericht sagen.

`initcmd._warm_opencode` bricht dann kein `opencode debug agent` mehr ab — `debug`-Befehle laufen unter
2.0 über den geteilten Service und starten ihn —, sondern wärmt wie ein Pane: ein Kindprozess
`opencode serve --hostname 127.0.0.1 --port <frei>` mit `cwd` = Wurzel und einem Zufallspasswort nur in
seiner Umgebung (`opencode.PASSWORD_ENV`, nie in `argv`), `opencode.verify`, dann
`opencode.Server(port, secret).create_session(agent=OPENCODE_ORCHESTRATOR, model=None, directory=root,
timeout_s=WARM_TIMEOUT_S)` — der Abbruch ist wie in 1.x das Aufwärmen —, zuletzt SIGTERM und nach
`WARM_STOP_S` = 3 s SIGKILL. Wirft nie; `warmed` meldet, ob der Server antwortete. `spawn`
(`subprocess.Popen`) und `verify` (`opencode.verify`) sind Parameter wie `runner`, und in
`tests/test_initcmd.py` ersetzt eine autouse-Fixture das ganze Aufwärmen: kein Test startet opencode.
Die Zeilenangaben gelten für die unveränderte Datei (`b12dc40`; Tasks 2–6 berühren beide Dateien
nicht).

Tests zuerst, `tests/test_initcmd.py`:

1. Die Importzeilen von `import json` bis `from tests.doubles import Completed, FakeProc, undecodable, which_stub`
   (`test_initcmd.py:3-16`) ersetzen durch:

       import json
       import os
       import subprocess
       import tomllib
       from pathlib import Path
       from typing import Any

       import pytest

       from lean_herdr import initcmd, opencode
       from lean_herdr.checkcmd import TEMP_IGNORE
       from lean_herdr.initcmd import WARM_STOP_S, _warm_opencode, workspace_init
       from lean_herdr.settings import OVERLAY_PATH, SETTINGS_PATH
       from lean_herdr.templating import DEFAULT_VALUES, LAYOUT, LOCK_PATH, digest
       from lean_herdr.workspace import OPENCODE_ORCHESTRATOR
       from tests.doubles import Completed, FakeProc, StubServer, serve, undecodable, which_stub

2. Vor `def quiet(monkeypatch):` (`test_initcmd.py:45`) einfügen:

       class WarmUp:
           """`initcmd._warm_opencode` in every test here: no test starts `opencode serve`.

           It records the roots it was asked to warm and answers `warmed` -- False
           unless a test says otherwise. The tests of the real warm-up call the
           function imported above, with seams of their own.
           """

           def __init__(self) -> None:
               self.roots: list[Path] = []
               self.warmed = False

           def __call__(self, root: Path, **_kwargs: Any) -> bool:
               self.roots.append(root)
               return self.warmed


       @pytest.fixture(autouse=True)
       def warm_up(monkeypatch) -> WarmUp:
           fake = WarmUp()
           monkeypatch.setattr(initcmd, "_warm_opencode", fake)
           return fake

3. Die drei Tests `test_init_warms_the_project_once_and_says_so`,
   `test_the_warm_up_budget_is_hard_and_the_abort_is_the_point` und
   `test_without_opencode_on_path_nothing_is_warmed_and_nothing_is_said` (`test_initcmd.py:374-416`)
   ersetzen durch:

       def test_init_warms_the_project_once_and_says_so(monkeypatch, repo, warm_up):
           """The first opencode bootstrap here would hang -- so `init` spends it.

           Measured 2026-09-04: a bootstrap that got far enough and was then
           aborted warms the project, and the next start takes 3.4 s instead of
           hanging. `init` is where that cost is visible and harmless. No `debug`
           command runs for it: under opencode 2.0 those start the shared service.
           """
           monkeypatch.setattr("shutil.which", which_stub(True))
           warm_up.warmed = True
           proc = FakeProc(default="")
           answer = workspace_init(root=repo, runner=proc)
           assert answer["warmed"] is True
           assert warm_up.roots == [repo]
           assert not any(c[0] == "opencode" for c in proc.calls), proc.flat()


       class Child:
           """A spawned `opencode serve` as `_warm_opencode` sees it: how it started, how it ended.

           A `stubborn` one ignores SIGTERM: its first `wait` runs out.
           """

           def __init__(self, argv: list[str], *, stubborn: bool = False, **kwargs: Any) -> None:
               self.argv = argv
               self.kwargs = kwargs
               self.stubborn = stubborn
               self.signals: list[str] = []
               self.waits: list[float] = []

           def terminate(self) -> None:
               self.signals.append("TERM")

           def kill(self) -> None:
               self.signals.append("KILL")

           def wait(self, timeout: float) -> int:
               self.waits.append(timeout)
               if self.stubborn and self.signals == ["TERM"]:
                   raise subprocess.TimeoutExpired(cmd=self.argv, timeout=timeout)
               return 0


       def spawner(children: list[Child], *, stubborn: bool = False):
           """A `spawn` for `_warm_opencode` that starts nothing and keeps each Child."""

           def spawn(argv: list[str], **kwargs: Any) -> Child:
               children.append(Child(argv, stubborn=stubborn, **kwargs))
               return children[-1]

           return spawn


       def test_the_warm_up_is_a_private_server_that_ends_with_it(monkeypatch, repo):
           """Never `opencode debug`: under 2.0 it starts the service shared by the whole user.

           The password lies in the child's environment alone, never in its argv;
           the first session asks for the orchestrator in this project and leaves
           the model to the server.
           """
           monkeypatch.setattr("shutil.which", which_stub(True))
           children: list[Child] = []
           with serve() as stub:
               monkeypatch.setattr(opencode, "free_port", lambda: stub.port)
               assert _warm_opencode(repo, spawn=spawner(children)) is True
           [child] = children
           assert child.argv == ["opencode", "serve", "--hostname", "127.0.0.1", "--port", str(stub.port)]
           assert child.kwargs["cwd"] == str(repo), "the project is what gets warmed"
           secret = child.kwargs["env"][opencode.PASSWORD_ENV]
           assert secret and not any(secret in arg for arg in child.argv)
           method, path, password, body = stub.seen[-1]
           assert (method, path, password) == ("POST", "/api/session", secret)
           assert body == {"agent": OPENCODE_ORCHESTRATOR, "location": {"directory": str(repo)}}
           assert child.signals == ["TERM"], "the server ends with the warm-up"


       def test_the_warm_up_budget_is_hard_and_the_abort_is_the_point(monkeypatch, repo):
           """The first session is cut short at WARM_TIMEOUT_S, and the abort counts as warmed."""
           monkeypatch.setattr("shutil.which", which_stub(True))
           monkeypatch.setattr(initcmd, "WARM_TIMEOUT_S", 0.2)
           budgets: list[float] = []
           children: list[Child] = []

           def verify(port: int, secret: str, timeout_s: float) -> bool:
               budgets.append(timeout_s)
               return True

           stub = StubServer()
           stub.delay_s = 1.0
           with serve(stub):
               monkeypatch.setattr(opencode, "free_port", lambda: stub.port)
               assert _warm_opencode(repo, spawn=spawner(children), verify=verify) is True
           assert budgets == [0.2]
           assert [seen[:2] for seen in stub.seen] == [("POST", "/api/session")]
           assert children[0].signals == ["TERM"]


       def test_a_silent_server_gets_no_session_and_a_stubborn_one_sigkill(monkeypatch, repo):
           """Not warmed without an answer; SIGTERM first, SIGKILL after WARM_STOP_S."""
           monkeypatch.setattr("shutil.which", which_stub(True))
           children: list[Child] = []
           with serve() as stub:
               monkeypatch.setattr(opencode, "free_port", lambda: stub.port)
               spawn = spawner(children, stubborn=True)
               assert _warm_opencode(repo, spawn=spawn, verify=lambda *_args: False) is False
           assert stub.seen == [], "no session asked of a server that never answered"
           assert children[0].signals == ["TERM", "KILL"]
           assert children[0].waits == [WARM_STOP_S, WARM_STOP_S]


       def test_without_opencode_on_path_nothing_is_warmed_and_nothing_is_said(monkeypatch, repo):
           """Silent, like every other check that cannot run."""
           quiet(monkeypatch)
           children: list[Child] = []
           assert _warm_opencode(repo, spawn=spawner(children)) is False
           assert children == []

4. `test_a_claude_project_is_not_warmed` (`test_initcmd.py:419`): `(monkeypatch, repo)` →
   `(monkeypatch, repo, warm_up)`; nach `assert answer["warmed"] is False` (`test_initcmd.py:433`)
   einfügen:

           assert warm_up.roots == [], "not even asked"

5. `test_a_warm_up_that_cannot_run_at_all_is_not_reported_as_success` (`test_initcmd.py:558-571`)
   ersetzen durch:

       def test_a_warm_up_that_cannot_run_at_all_is_not_reported_as_success(monkeypatch, repo):
           """A spawn failure is not warmed -- and no exception leaves `_warm_opencode`."""
           monkeypatch.setattr("shutil.which", which_stub(True))

           def spawn(argv: list[str], **kwargs: Any) -> Child:
               raise OSError("cannot execute")

           assert _warm_opencode(repo, spawn=spawn) is False

Run: `uv run pytest -q tests/test_initcmd.py` — Expected: FAIL
(`ImportError: cannot import name 'WARM_STOP_S'`).

Dann `lean_herdr/initcmd.py`:

1. Die Importzeilen von `import shutil` bis `from typing import Any` (`initcmd.py:30-33`) ersetzen
   durch

       import contextlib
       import os
       import secrets
       import shutil
       import subprocess
       from collections.abc import Callable
       from pathlib import Path
       from typing import Any

   und vor `from lean_herdr.bus import BusError, GitUnusable, canonical_root` (`initcmd.py:35`) die
   Zeile `from lean_herdr import opencode` einfügen.
2. Nach `WARM_TIMEOUT_S = 8.0` (`initcmd.py:74`), hinter einer Leerzeile, einfügen:

       #: opencode 2.0: WARM_TIMEOUT_S bounds the private server's `verify` and its
       #: first session alike. The server then gets SIGTERM, and SIGKILL once it has
       #: outlived this (provider-choice spec, §4.6).
       WARM_STOP_S = 3.0

3. Die Funktion `_warm_opencode` (`initcmd.py:87-114`, von `def _warm_opencode(` bis zu ihrem
   letzten `return True`) ersetzen durch:

       def _warm_opencode(
           root: Path,
           *,
           spawn: Callable[..., Any] = subprocess.Popen,
           verify: Callable[[int, str, float], bool] = opencode.verify,
       ) -> bool:
           """A private `opencode serve` in `root`, its first session cut short. True when it answered.

           opencode 2.0 runs every `debug` command through the background service
           shared by the whole user, and starts it -- a service lean-herdr never
           uses (provider-choice spec, D28). So the warm-up goes the way a pane
           does: a child `opencode serve` on a free port, a random password in its
           environment alone and never in `argv`, `verify`, then the first session
           in `root`, where the server loads the project and its plugin. As under
           1.x the abort at WARM_TIMEOUT_S is the warm-up, so the session's answer
           is not read. The child always ends: SIGTERM, SIGKILL after WARM_STOP_S.

           The only foreign command in this module that is not a pure read -- and
           it still changes nothing on the operator's machine, only inside
           opencode's own cache for this project. Silent on every failure: a
           warm-up that did not happen costs the next `workspace up` its second
           attempt and nothing else, while an exception here would take the
           written/skipped report with it. `spawn` and `verify` are the seams a
           test replaces, as `runner` is for the reads.
           """
           if shutil.which("opencode") is None:
               return False
           secret = secrets.token_urlsafe(opencode.SECRET_BYTES)
           try:
               port = opencode.free_port()
               child = spawn(
                   ["opencode", "serve", "--hostname", opencode.HOST, "--port", str(port)],
                   cwd=str(root),
                   env={**os.environ, opencode.PASSWORD_ENV: secret},
                   stdin=subprocess.DEVNULL,
                   stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL,
               )
           except OSError, ValueError, subprocess.SubprocessError:
               return False
           try:
               if not verify(port, secret, WARM_TIMEOUT_S):
                   return False
               opencode.Server(port, secret).create_session(
                   agent=OPENCODE_ORCHESTRATOR, model=None, directory=root, timeout_s=WARM_TIMEOUT_S
               )
               return True
           finally:
               _stop(child)


       def _stop(child: Any) -> None:
           """End a warm-up server: SIGTERM, then SIGKILL after WARM_STOP_S. Never raises."""
           with contextlib.suppress(OSError, subprocess.SubprocessError):
               child.terminate()
               try:
                   child.wait(timeout=WARM_STOP_S)
               except subprocess.TimeoutExpired:
                   child.kill()
                   child.wait(timeout=WARM_STOP_S)

4. In `workspace_init`: `warmed = _warm_opencode(base, runner=runner) if kind == "opencode" else False`
   (`initcmd.py:369`) → `warmed = _warm_opencode(base) if kind == "opencode" else False`.

Run: `uv run pytest -q tests/test_initcmd.py tests/test_checkcmd.py` — Expected: PASS. `test_checkcmd.py`
ruft `workspace_init` nur ohne Binaries auf dem `PATH` auf und erreicht so kein Aufwärmen. In Schritt 5
dann `lean_herdr/initcmd.py` und `tests/test_initcmd.py` zu den Pfaden von `verify`, `py_gate` und
`commit` nehmen.

### Schritt 5 — Messen, prüfen, committen

@call loc(workspace handlers initcmd)
@call verify(lean_herdr/workspace.py tests/test_workspace.py tests/test_handlers.py)
@call py_gate(lean_herdr/workspace.py tests/test_workspace.py tests/test_handlers.py)
@call commit("lean_herdr/workspace.py tests/test_workspace.py tests/test_handlers.py", "feat(workspace): start the orchestrator on a server of its own, its first session over the API")
@phase-end

@phase "task-7"
## Task 7: README, INSTALL, Config-Template, Abschlussmessung

**Files:** Modify `README.md`, `INSTALL.md`, `lean_herdr/templates/config.toml`, dazu über `copies()`
(Schritt 3) die eingecheckte Kopie `.lean-ctx/lean-herdr/config.toml` und den Lock
`.lean-ctx/lean-herdr/templates.lock.json`.

**Consumes:** Tasks 2–6 auf dem Branch dieses Plans; BASE aus Task 1; WT = `git rev-parse --show-toplevel`.

@call recall_context("lean-herdr AB measurements BASE")

### Schritt 1 — README

`README.md`:

1. Nach dem Abschnitt `### Dialogs in worker panes` (endet `README.md:90`), vor `## The work-order path`,
   einfügen:

       ### A server in each opencode pane

       opencode 2.0's TUI is a client only: it takes neither `--model` nor `--agent`, and without
       `--server` it attaches to one background service shared by the whole user. So every opencode
       pane lean-herdr starts -- a worker through `dispatch`, the orchestrator through `workspace up`
       or the keystroke -- runs a server of its own: `opencode serve --hostname 127.0.0.1 --port <n>`
       as a background job of the pane's shell, with a random password per pane in
       `<lean-ctx data dir>/lean-herdr/opencode/<agent>.secret` (the file 0600, the directory 0700)
       and a free port per server. The password reaches the shell through one typed line,
       `export OPENCODE_SERVER_PASSWORD="$(cat …)"`, never through `argv`, an environment variable of
       the workspace or the scrollback.

       lean-herdr then asks the server (`GET /api/info`), creates the first session over the API with
       the role's agent, its `model` and the pane's directory, writes the session id to
       `<agent>.session`, and only then starts the TUI on it:
       `opencode --server http://127.0.0.1:<n> --session <id>`. A server that stays silent, or makes no
       session, gets one more try on a new port; a second failure answers
       `{"ok": false, "error": "opencode_no_server"}` or `"opencode_no_session"`. The keystroke tries
       once and shows the error as a notification.

       After that the worker lives on as before: `/clear` between two orders, the bell of
       `dispatch --await` and the plugin's digest injection are typed into the pane. While an order
       runs, `dispatch --await` reads its session id from the pane's server (`/api/session/active`)
       into `<agent>.session`; after the timeout it looks for the order's error there, else in
       opencode's own `opencode.db`. A worker waiting in a dialog gets none of it.

2. Im Abschnitt `## Configuration` die drei Zeilen von `` `--model` at all for `lean-herdr workspace up` and for the keystroke, which ``
   bis `` start and has no such exception — it needs `--model` or a set `model`. `` (`README.md:421-423`)
   ersetzen durch:

       model at all for `lean-herdr workspace up` and for the keystroke -- no
       `--model` for claude, no `model` in opencode's first session, which then
       takes the server's default. That is what the keystroke has always done.
       `dispatch orchestrator` is not a start and has no such exception — it
       needs `--model` or a set `model`.

### Schritt 2 — INSTALL

`INSTALL.md`:

1. In der Tabelle „Runtime dependencies“ die Zeile `herdr` (`INSTALL.md:15`) ersetzen durch

       | `herdr` >= 0.9.1 (measured on 0.9.1 in this tree) | panes, agents, workspaces; 0.9.1 takes the key `ctrl+c` | see the Herdr project |

   und die Zeile `opencode` (`INSTALL.md:23`) durch

       | `opencode` >= 2.0.6 | orchestrator and reviewer; every pane runs its own `opencode serve` (measured on 2.0.6) | see the opencode project |

2. Vor `## Updating` (`INSTALL.md:115`) einfügen:

       ## Files outside the repository

       lean-herdr keeps its state under lean-ctx's data directory -- `$LEAN_CTX_DATA_DIR`, else
       `~/.local/share/lean-ctx` on an XDG install:

       | Path | What | Mode |
       |---|---|---|
       | `lean-herdr/<repo>/orders/` | the order log of each repository | |
       | `lean-herdr/opencode/<agent>.secret` | the server password of one opencode pane | directory 0700, file 0600 |
       | `lean-herdr/opencode/<agent>.session` | the session id of that pane's running or last order | file 0600 |

       A pane whose password file is gone keeps working, only without its server: `/clear` and the
       bell are typed as always, and after a timeout the order's error is read out of opencode's own
       `opencode.db`.

### Schritt 3 — Config-Template: leeres `model` des Orchestrators

`lean_herdr/templates/config.toml`, unter `# [roles.orchestrator]`: die Zeile
``# model = ""           # empty: no --model on `workspace up` or the keystroke;`` (`config.toml:20`)
ersetzen durch

    # model = ""           # empty: the first session takes the server's default model;

Die Folgezeile ``#                      # `dispatch orchestrator` still needs --model or this key``
(`config.toml:21`) bleibt. Die Datei behält ihre Zeilenzahl; Plan C hängt seinen Block ans Dateiende.

@call copies()

### Schritt 4 — Abschlussmessung

@call loc(dispatch workspace handlers herdr opencode export initcmd)

Expected zusätzlich: `dispatch` ≤ 672 (gemessen 671; bzw. Ausgangswert + 10, Task 1), `opencode` ≤ 600
(gemessen 368), `initcmd` ≤ 800 (gemessen 224, mit Task 6 Schritt 4 251).

Run: `git worktree add --detach /tmp/lh-ab-base BASE` — existiert `/tmp/lh-ab-base` oder
`/tmp/lh-ab-imports` schon: BLOCKED.

@call import_kit(/tmp/lh-ab-imports)

1. Run: `/usr/bin/python3 /tmp/lh-ab-imports/imports.py WT /tmp/lh-ab-base` — Expected: `modules` =
   der M2-Wert aus Task 1 plus 1 (gemessen 188 + 1 = 189); das Kriterium selbst ist
   `added ['lean_herdr.opencode']`, `removed []` (Mess-Task 2: die Importe von `report` wachsen höchstens
   um `opencode`).
2. Run, je dreimal im Wechsel: `/usr/bin/python3 -X importtime /tmp/lh-ab-imports/importtime.py WT 2>&1 | grep -E '\| lean_herdr\.report$'`
   und dasselbe mit `/tmp/lh-ab-base` statt WT — die Mediane der cumulative-Werte in den Bericht.
   Expected: WT höchstens 3 000 µs über BASE (gemessen am 2026-09-18: 60 300 gegen 62 500 µs; ein
   `build_opener` auf Modulebene kostete 7 000 µs mehr, weil er den TLS-Trust-Store lädt).
3. Run: `git worktree remove /tmp/lh-ab-base`; Run: `rm -rf /tmp/lh-ab-imports`

### Schritt 5 — prüfen, committen

@call verify(README.md INSTALL.md lean_herdr/templates/config.toml .lean-ctx/lean-herdr/config.toml)
Run: `uv run pytest -q` — Expected: PASS.
@call commit("README.md INSTALL.md lean_herdr/templates/config.toml .lean-ctx/lean-herdr/config.toml .lean-ctx/lean-herdr/templates.lock.json", "docs: a server in each opencode pane, and where its password and session live")
@phase-end

@phase "task-8"
## Task 8: Abnahme

**Files:** keine in diesem Repository. Wegwerf-Orte: das Repository R = `~/Scripts/lh-ab-accept` und
`/tmp/lh-ab-accept` (Hilfsskripte).

**Consumes:** Tasks 1–7 auf dem Branch dieses Plans (BRANCH = `git branch --show-current`, WT =
`git rev-parse --show-toplevel`, beide im Worktree dieses Plans); eine laufende Herdr-Sitzung; für
`orchestrator` und `builder` je `kind = "opencode"` und ein `model` nach Vorgabe des Betreibers, der
Builder mit einem `openrouter/`-Modell (BMODEL); aus Task 1 M13 (T_serve_warm, T_session_warm,
T_tui_warm, T_reg, `SESSION_TIMEOUT_S`) und M17 (ob Task 6 Schritt 4 angewandt wurde).

@call recall_context("lean-herdr AB measurements M13 M17")

Fehlt eine Voraussetzung: mit BLOCKED enden und sie nennen. Die Abnahme wird nicht simuliert.
Existiert R oder `/tmp/lh-ab-accept` schon: BLOCKED — nichts löschen. Abgedeckt sind die ersten zwei
Punkte von Spec §14 und die Zeile „AB“ der Abnahmetabelle des Index.

### Schritt 1 — dieses Repository

1. Run: `uv run pytest -q` — Expected: PASS.
2. Run: `uv run lean-herdr workspace check` — Expected: `"ok": true`; keine Warnung, die vor Task 2
   nicht da war. Jede Warnung im Bericht nennen.

### Schritt 2 — den Stand installieren und die Hilfsskripte

Run: `uv tool install --reinstall "lean-herdr @ git+file:///home/tholo/Scripts/lean-herdr@BRANCH"`

Run: `mkdir -m 700 /tmp/lh-ab-accept`

@call probe_kit(/tmp/lh-ab-accept)

Run (in WT): `uv run python /tmp/lh-ab-accept/datadir.py` — die Ausgabe ist DATA; OC = `DATA/lean-herdr/opencode`.

### Schritt 3 — Wegwerf-Repository

1. Run: `mkdir -p ~/Scripts/lh-ab-accept`; darin (`cd ~/Scripts/lh-ab-accept && …`):
   `uv init --package --name probe`, `git init -q`, `uv add --dev pytest ruff ty`, `git add -A`,
   `git commit -q -m "chore: empty probe project"`, `git branch -M main`.
2. Run: `opencode service status` — V1 festhalten. Darin: `lean-herdr workspace init --trust-claude` —
   Expected: `"ok": true`; `warmed` festhalten. Run: `opencode service status` — V2 festhalten. Nur wenn
   Task 6 Schritt 4 angewandt wurde, zusätzlich Expected: V2 = V1 (das Aufwärmen über einen eigenen
   `serve` lässt den geteilten Service, wie er war) und `warmed: true`. In
   `.lean-ctx/lean-herdr/config.toml` unter `[roles.orchestrator]` `kind = "opencode"` und `model`, unter
   `[roles.builder]` `kind = "opencode"` und `model = "BMODEL"` eintragen.
3. Darin: `wt config approvals add --yes`; `git add -A`; `git commit -q -m "chore: lean-herdr workspace"`.
4. Darin: `lean-herdr workspace check` — Expected: `"ok": true`.

### Schritt 4 — der Orchestrator

1. Darin: `/usr/bin/python3 /tmp/lh-ab-accept/timed.py lean-herdr workspace up` — Expected: `"ok": true`,
   `pane` P0, `agent_id` festhalten, ebenso die Sekunden T_up. Nur wenn Task 6 Schritt 4 angewandt wurde,
   zusätzlich Expected: der erste Start hängt nicht — T_up < T_warm + `SESSION_TIMEOUT_S` mit
   T_warm = T_serve_warm + T_session_warm + T_tui_warm + T_reg aus M13; ein Hänger kostet vor dem
   zweiten Versuch mindestens `SESSION_TIMEOUT_S` (Server oder erste Session) bzw. die erste Frist von
   `start_agent` (Oberfläche). Sonst: T_up und die Zerlegung im Bericht nennen.
2. Run: `/usr/bin/python3 /tmp/lh-ab-accept/mode.py OC OC/orch.secret OC/orch.session` — Expected:
   `0o700`, `0o600`, `0o600`.
3. Run: `herdr pane process-info --pane P0 | jq -c '.result.process_info.foreground_processes[].argv'`
   — Expected: ein `argv` mit `"--server"`, `"http://127.0.0.1:N0"`, `"--session"`, `"S0"`; weder
   `--agent` noch `--model`. N0 und S0 festhalten; Run: `grep . OC/orch.session` — Expected: S0.
4. Run: `herdr pane process-info --pane P0 | grep -cFf OC/orch.secret` — Expected: `0`. Run:
   `herdr agent read orch --source recent --lines 2000 | grep -cFf OC/orch.secret` — Expected: `0`.
   Run: `herdr workspace list | grep -c OPENCODE_CONFIG` — Expected: `0`; Run:
   `herdr workspace list | grep -cFf OC/orch.secret` — Expected: `0`.
5. Run: `cp OC/orch.secret /tmp/lh-ab-accept/orch.secret`; Run:
   `/usr/bin/python3 /tmp/lh-ab-accept/api.py N0 orch GET /api/info` — Expected: `200`.
6. Run: `/usr/bin/python3 /tmp/lh-ab-accept/db.py S0` — Expected: `agent` `orchestrator`, `directory` R,
   `model` das konfigurierte (leer: das Standardmodell des Servers).

### Schritt 5 — ein Worker, zwei Aufträge

Alle Befehle in R, ohne den Orchestrator zu bemühen:

1. Run: `lean-herdr dispatch builder --worktree ab-accept` — Expected: `"ok": true`, `agent`
   `builder-ab-accept`, `pane` P1, `agent_id` A1. Schritt 4.2–4.5 für `builder-ab-accept` (Dateien,
   `argv` mit Port N1 und Session S1, Passwort weder im `argv` noch im Scrollback, `api.py` 200) —
   dieselben Expected. Run: `/usr/bin/python3 /tmp/lh-ab-accept/db.py S1` — Expected: `agent`
   `builder`, `model` mit `providerID` `openrouter` und `id` = BMODEL ohne `openrouter/`, `directory`
   der Worktree von `ab-accept`.
2. Run: `herdr pane process-info --pane P1 | jq -c '.result.process_info.foreground_processes[] | {pid, argv}'`
   — die PID der Oberfläche als T1 festhalten.
3. Run: `lean-herdr dispatch order --to builder-ab-accept --message "Change nothing. Report this order as done with the message: probe one."`
   — Task-ID O1; Run: `lean-herdr dispatch builder --worktree ab-accept --await --task-id O1 --timeout-ms 180000`
   — Expected: `"ok": true`, `state` `completed`. Run: `grep . OC/builder-ab-accept.session` — Expected: S1.
4. Run: `lean-herdr dispatch builder --worktree ab-accept` (derselbe Worker) — Expected: `"ok": true`,
   `pane` P1 (kein neuer Pane), `agent_id` = A1. Run:
   `test -e OC/builder-ab-accept.session && echo present || echo gone` — Expected: `gone` (`/clear`
   getippt, die Datei vorher gelöscht). 2 wiederholen — Expected: PID = T1.
5. Wie 3 mit `probe two` → O2 — Expected: `completed`; Run: `grep . OC/builder-ab-accept.session`
   — Expected: eine Session S2 ≠ S1 (fehlt die Datei, endete der Auftrag vor der zweiten Runde von
   `--await`, Spec §8: im Bericht nennen und 5 mit einer Nachricht wiederholen, die den Worker einige
   Sekunden beschäftigt). Run: `/usr/bin/python3 /tmp/lh-ab-accept/db.py S2` — Expected: `agent`
   `builder`, dasselbe `model` und `directory` wie S1.

### Schritt 6 — Abschluss

1. Run: `lean-herdr workspace check` in R — Expected: `"ok": true`.
2. Den Worktree-Workspace mit `herdr workspace close <id>` schließen, danach `wt remove ab-accept --yes`.
   Run: `/usr/bin/python3 /tmp/lh-ab-accept/serves.py` — Expected: kein `serve` mehr auf N1. Das
   Wegwerf-Repository und der Orchestrator bleiben stehen; der Betreiber räumt sie ab.
3. Run: `opencode service status` — stand V1 auf `stopped` und läuft der Service jetzt: Run:
   `opencode service stop` und im Bericht nennen.
4. Run: `rm -rf /tmp/lh-ab-accept`

Im Bericht: N0, N1, S0, S1, S2, V1, V2, `warmed`, T_up, die Modi der Dateien, jede Abweichung, die
Warnungen aus Schritt 1.2.

@call remember_decision("lean-herdr plan AB acceptance (opencode 2.0): in ~/Scripts/lh-ab-accept workspace up and dispatch started the orchestrator and an opencode worker each on a server of its own -- password file 0600 in a 0700 directory under the lean-ctx data dir, the TUI attached with --server and --session and neither --agent nor --model, the password neither in argv nor in the scrollback nor in the workspace env; each first session carried the role, the model and the directory. A second dispatch to the same worker typed /clear, dropped its session file and kept PID and agent_id; after the next order the session file named that order's session, with the same agent and model.")
@phase-end
