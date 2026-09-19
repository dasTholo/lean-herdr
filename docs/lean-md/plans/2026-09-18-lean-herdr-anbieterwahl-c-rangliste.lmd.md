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
   `tests/test_language.py` liest nur `git ls-files` und prüft eine neue Datei so schon in diesem Gate,
   nicht erst in der nächsten Task. Versionierte Dateien bleiben, wie sie sind; ein Verzeichnis wie
   `lean_herdr/providers` nimmt seine neuen, nicht ignorierten Dateien mit.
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
<!-- Measure production LOC (physical minus blank, comment and docstring lines) of lean_herdr modules; a name may carry the subpackage, e.g. providers/store -->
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

Expected: jede Zahl ≤ 800, jede Datei unter `providers/` < 600; die Zahlen im Bericht nennen (die letzte
Zeile ist ihre Summe).
@define-end

@define c_kit(dir)
<!-- The helpers of Task 1 and Task 14: small scripts instead of commands the controller's allowlist refuses -->
Die Shell-Allowlist des Controllers kennt weder `cat`, `head`, `awk`, `tr`, `sed`, `env`, `sleep`, `kill`,
`find`, `ls`, `uniq` noch `python -c`, Heredocs, `$(cat …)` oder `$(< …)`. Was eine Messung davon bräuchte,
erledigen kleine Skripte unter `{{ dir }}`: ohne `lean_herdr`-Import als `/usr/bin/python3 {{ dir }}/<name>.py …`,
mit (`registry`, `datadir`, `overrides`, `override_request`, `ctxtree`, `direct`, `llmsent`, `loadlog`) als
`uv run python {{ dir }}/<name>.py …` im Repository-Root. Text, der über `herdr pane run P '…'` in eine Pane
getippt wird, läuft in deren zsh und darf `$(cat …)` benutzen. Jede Datei mit dem Werkzeug zum Anlegen von
Dateien schreiben, Inhalt wörtlich:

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

`{{ dir }}/delay.py`:

    """delay.py SECONDS -- waits; the shell's `sleep` is not on the allowlist."""

    import sys
    import time

    time.sleep(float(sys.argv[1]))

`{{ dir }}/reload.py`:

    """reload.py PORT NAME COUNT [BODY] -- COUNT times `POST /api/location/reload`, 3 s apart.

    Basic auth as `opencode` with the password in NAME.secret (next to this script); BODY, if
    given, goes along as JSON. Prints each call's number, status and seconds.
    """

    import base64
    import sys
    import time
    import urllib.error
    import urllib.request
    from pathlib import Path

    HERE = Path(__file__).parent
    port, name, count = sys.argv[1], sys.argv[2], int(sys.argv[3])
    body = sys.argv[4].encode() if len(sys.argv) > 4 else None
    secret = (HERE / f"{name}.secret").read_text(encoding="utf-8").strip()
    auth = "Basic " + base64.b64encode(f"opencode:{secret}".encode()).decode()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for number in range(1, count + 1):
        url = f"http://127.0.0.1:{port}/api/location/reload"
        request = urllib.request.Request(url, data=body, method="POST")
        request.add_header("Authorization", auth)
        if body is not None:
            request.add_header("Content-Type", "application/json")
        start = time.monotonic()
        try:
            with opener.open(request, timeout=60) as response:
                status: object = response.status
        except urllib.error.HTTPError as error:
            status = error.code
        except OSError as error:
            status = f"0 {error}"
        print(number, status, f"{time.monotonic() - start:.2f}s", flush=True)
        if number < count:
            time.sleep(3)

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

`{{ dir }}/wal.py`:

    """wal.py DIR -- Mess-Task 3: a WAL database opened with mode=rw and no c, as llm.py reads the store.

    A: a fresh WAL database without -wal/-shm -- read and one insert. B: the same while another
    connection holds a write transaction -- the read must pass, the insert fail after the 200 ms
    busy timeout. Creates DIR/probe.db; DIR must exist and be empty.
    """

    import os
    import sqlite3
    import sys
    import time

    folder = sys.argv[1]
    path = os.path.join(folder, "probe.db")
    con = sqlite3.connect(path, isolation_level=None)
    con.execute("PRAGMA journal_mode = WAL")
    con.execute("CREATE TABLE t (a INTEGER)")
    con.close()
    print("after create:", sorted(os.listdir(folder)))
    uri = f"file:{path}?mode=rw"
    t0 = time.perf_counter()
    rw = sqlite3.connect(uri, uri=True, timeout=0.2, isolation_level=None)
    rw.execute("PRAGMA busy_timeout = 200")
    print("A read:", rw.execute("SELECT count(*) FROM t").fetchone())
    rw.execute("INSERT INTO t VALUES (1)")
    print("A insert ms:", round((time.perf_counter() - t0) * 1000, 2))
    rw.close()
    writer = sqlite3.connect(path, isolation_level=None)
    writer.execute("BEGIN IMMEDIATE")
    writer.execute("INSERT INTO t VALUES (2)")
    rw = sqlite3.connect(uri, uri=True, timeout=0.2, isolation_level=None)
    rw.execute("PRAGMA busy_timeout = 200")
    print("B read:", rw.execute("SELECT count(*) FROM t").fetchone())
    t0 = time.perf_counter()
    try:
        rw.execute("INSERT INTO t VALUES (3)")
        print("B insert: ok")
    except sqlite3.OperationalError as exc:
        print("B insert:", exc)
    print("B insert ms:", round((time.perf_counter() - t0) * 1000, 2))
    writer.execute("ROLLBACK")

`{{ dir }}/registry.py`:

    """registry.py -- lean-ctx's agent registry as dispatch's waiter reads it: path, count, last three ids."""

    import json

    from lean_herdr.dispatch import default_registry_path

    path = default_registry_path()
    agents = json.loads(path.read_text(encoding="utf-8")).get("agents") or []
    print(path, len(agents), sorted(str(a.get("agent_id")) for a in agents)[-3:])

`{{ dir }}/datadir.py`:

    """datadir.py -- lean-ctx's data directory as lean-herdr resolves it."""

    from lean_herdr.orderlog import lean_ctx_data_dir

    print(lean_ctx_data_dir())

`{{ dir }}/overrides.py`:

    """overrides.py -- Mess-Task 7: every OpenRouter endpoint with a discount AND price overrides.

    One fetch per model, about two minutes; needs $OPENROUTER_API_KEY.
    """

    import json
    import os
    import time
    import urllib.parse

    from lean_herdr import openrouter

    head = {"Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}"}
    raw = openrouter.request(f"{openrouter.BASE_URL}/models", headers=head, timeout_s=20)
    for model in json.loads(raw or "{}").get("data") or []:
        slug = model["id"]
        url = f"{openrouter.BASE_URL}/models/{urllib.parse.quote(slug, safe='/:')}/endpoints"
        answer = openrouter.request(url, headers=head, timeout_s=10)
        if answer is None:
            continue
        for ep in (json.loads(answer).get("data") or {}).get("endpoints") or []:
            pricing = ep.get("pricing") or {}
            if (pricing.get("discount") or 0) > 0 and pricing.get("overrides"):
                print(slug, ep["tag"], json.dumps(pricing))
        time.sleep(0.2)

`{{ dir }}/override_request.py`:

    """override_request.py SLUG TAG N [PROMPT COMPLETION] -- Mess-Task 7: one request of more than N
    prompt tokens at exactly TAG; with PROMPT and COMPLETION ($/M) also a `max_price` cap.

    Prints the serving provider, `usage` and the error, if any; needs $OPENROUTER_API_KEY.
    """

    import json
    import os
    import sys
    import urllib.error
    import urllib.request

    from lean_herdr import openrouter

    slug, tag, n = sys.argv[1], sys.argv[2], int(sys.argv[3])
    provider: dict = {"order": [tag], "allow_fallbacks": False}
    if len(sys.argv) > 5:
        provider["max_price"] = {"prompt": float(sys.argv[4]), "completion": float(sys.argv[5])}
    body = {
        "model": slug,
        "max_tokens": 16,
        "messages": [{"role": "user", "content": "word " * (n + 2000) + "\nReply with ok."}],
        "provider": provider,
        "usage": {"include": True},
    }
    headers = {
        "Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}",
        "Content-Type": "application/json",
    }
    request = urllib.request.Request(
        openrouter.ENDPOINT, data=json.dumps(body).encode(), method="POST", headers=headers
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            answer = json.loads(response.read())
    except urllib.error.HTTPError as error:
        answer = {"error": error.read().decode(errors="replace")[:600]}
    print(answer.get("provider"), json.dumps(answer.get("usage")), json.dumps(answer.get("error")))

`{{ dir }}/ctxtree.py`:

    """ctxtree.py -- the status of the newest lean-ctx `ctx_tree` call in opencode.db, read-only.

    opencode 2.0 keeps a tool call as a `tool` item in the `content` of its `assistant` entry
    in `session_message`; 1.x's `part` table is no longer written.
    """

    import sqlite3

    from lean_herdr.export import OPENCODE_DB

    con = sqlite3.connect(f"{OPENCODE_DB.as_uri()}?mode=ro", uri=True)
    rows = con.execute(
        "SELECT json_extract(c.value, '$.state.status')"
        " FROM session_message AS m, json_each(m.data, '$.content') AS c"
        " WHERE m.type = 'assistant' AND json_extract(c.value, '$.type') = 'tool'"
        " AND json_extract(c.value, '$.name') LIKE '%ctx_tree%'"
        " ORDER BY json_extract(c.value, '$.time.created') DESC LIMIT 1"
    ).fetchall()
    print([row[0] for row in rows])

`{{ dir }}/direct.py`:

    """direct.py SLUG -- one request with the stored provider object of (builder, SLUG).

    Prints the target top, its provider name, and the provider OpenRouter says served it;
    needs $OPENROUTER_API_KEY.
    """

    import json
    import os
    import sys

    from lean_herdr import openrouter
    from lean_herdr.providers import store

    slug = sys.argv[1]
    con = store.connect()
    row = store.consumer_row(con, "builder", slug)
    if row is None:
        sys.exit(f"no target order for (builder, {slug})")
    top = row["top_tag"]
    name = next(e["provider_name"] for e in store.endpoints(con, slug) if e["tag"] == top)
    con.close()
    body = {
        "model": slug,
        "max_tokens": 8,
        "messages": [{"role": "user", "content": "Say ok."}],
        "provider": json.loads(row["provider_json"]),
    }
    headers = {
        "Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}",
        "Content-Type": "application/json",
    }
    raw = openrouter.request(
        openrouter.ENDPOINT, method="POST", headers=headers, body=json.dumps(body), timeout_s=60
    )
    print(top, name, json.loads(raw).get("provider") if raw else None)

`{{ dir }}/llmsent.py`:

    """llmsent.py ROOT -- `llm generate` for the project at ROOT, and what it sent: model, provider."""

    import json
    import sys
    from pathlib import Path

    from lean_herdr import llm, openrouter

    sent: list[dict] = []


    def spy(url, **kw):
        sent.append(json.loads(kw["body"]))
        return openrouter.request(url, **kw)


    cfg = llm.file_settings(root=Path(sys.argv[1]))
    print(llm.generate("<diffstat>\n a.txt | 1 +\n</diffstat>", settings=cfg, request=spy))
    print(sent[0].get("model") if sent else None, sent[0].get("provider") if sent else None)

`{{ dir }}/loadlog.py`:

    """loadlog.py PREFIX -- the load_log rows of every loader named PREFIX..., oldest first."""

    import sys

    from lean_herdr.providers import store

    con = store.connect()
    query = "SELECT loader, top_tag, loaded_at, ended_at FROM load_log WHERE loader LIKE ? ORDER BY loaded_at"
    for row in con.execute(query, (sys.argv[1] + "%",)):
        print(tuple(row))
    con.close()

Run: `/usr/bin/python3 -m py_compile {{ dir }}/secret.py {{ dir }}/port.py {{ dir }}/delay.py {{ dir }}/reload.py {{ dir }}/serves.py {{ dir }}/stop.py {{ dir }}/wal.py {{ dir }}/registry.py {{ dir }}/datadir.py {{ dir }}/overrides.py {{ dir }}/override_request.py {{ dir }}/ctxtree.py {{ dir }}/direct.py {{ dir }}/llmsent.py {{ dir }}/loadlog.py`
— Expected: keine Ausgabe.
@define-end

# lean-herdr Anbieterwahl — Plan C: Rangliste und Soll-Rangfolge

Spec: `docs/specs/2026-09-15-lean-herdr-anbieterwahl-design.md` v1.4 (Änderungen v1.3 und v1.4; §1.2 mit
D10, D12, D16, D24–D27, D31; §1.3; §2.6; §3; §6; §7.1; §8–§14).
Index: `docs/lean-md/plans/2026-09-18-lean-herdr-anbieterwahl.lmd.md` — die Abschnitte „Übergabe AB → C“
(was dieser Plan vorfindet) und „Übergabe C → D“ (was er liefert) sind verbindlich.
Render je Task: `lean-md render docs/lean-md/plans/2026-09-18-lean-herdr-anbieterwahl-c-rangliste.lmd.md --phase task-N`.

**Hinweis an den Controller:** Task 1 und Task 14 brauchen eine laufende Herdr-Sitzung, einen
OpenRouter-Key, opencode ≥ 2.0.6 und den Betreiber. Sie führt der Controller selbst aus, nicht ein
Implementer-Subagent. Kopie und Lock eines Templates schreibt `@call copies()` über ein Hilfsskript, das
`initcmd.workspace_init(root=Path.cwd(), update=True)` ohne Aufwärmen ruft — in den Worktree, in dem die
Task läuft. `lean-herdr workspace init --update` selbst läuft in keiner Task: `bus.canonical_root` folgt
`git rev-parse --git-common-dir` und schriebe aus einem verknüpften Worktree in den Haupt-Checkout, und
sein Aufwärmen kann unter opencode 2.0 den geteilten Hintergrund-Service starten.

## Goal

Welcher OpenRouter-Anbieter ein Modell bedient, entscheidet lean-herdr selbst: je Verbraucher — eine
opencode-Rolle mit `openrouter/`-Modell oder ein `[llm]`-Modell — fragt es die Endpoints ab, rechnet die
letzten Requests des Verbrauchers mit dem Preis jedes Endpoints nach, filtert nach Pflichtparameter,
Quantisierung und Schwellen und schreibt die Soll-Rangfolge (`provider.order`, `allow_fallbacks: true`)
je (Rolle, Modell) in `lean-herdr.db` und in eine erzeugte `OPENCODE_CONFIG` je Rolle. Ein neuer
opencode-Pane lädt sie beim Start seines Servers; ein wiederverwendeter lädt sie über
`POST /api/location/reload` seines Servers nach, sobald Soll und Ist abweichen — vor dem getippten `/clear`,
ohne Neustart von Oberfläche oder Server (D10, D31). `llm.py` sendet sie als `provider`.
`lean-herdr providers list|check|apply` zeigt und setzt sie. Die Messwerte von Teil D fehlen noch:
`observe.measures` ist neutral.

- **Task 1** — Messungen 1, 3, 6, 7 und das Ergebnis von Mess-Task 16 aus Plan AB (Controller).
- **Task 2** — `[providers]`: `ProvidersSettings`, `providers_settings`, Template-Block.
- **Task 3** — `providers/store.py`: Schema, Verbindungen, Lese- und Schreibfunktionen; Test-Isolation.
- **Task 4** — `providers/pricing.py`: geltende Preise, Kosten, Mischpreis, Default-Request.
- **Task 5** — `providers/observe.py` (C-Teil): Requests aus `opencode.db`, neutrale Kennzahlen.
- **Task 6** — `providers/rank.py` Teil 1: Abruf, Parsen, Filter, Schwellen, Rangliste, `provider`-Objekt.
- **Task 7** — `providers/rank.py` Teil 2: `should_switch`, `write_config`, `refresh`.
- **Task 8** — `providers/hooks.py`; `wait_for_agent_id(exclude=)`.
- **Task 9** — `dispatch`: `hooks.launch`, `hooks.reuse`, `providers_cfg`, Schlüssel `providers`.
- **Task 10** — `workspace`/`handlers`: Orchestrator über `hooks.launch`, `refresh_llm` in `workspace up`.
- **Task 11** — `llm.py` sendet `provider`; `workspace check` meldet Key und `store_version`; Importtests.
- **Task 12** — `providers/cli.py`, Verb `providers`, Rechte-Test.
- **Task 13** — README, INSTALL, Abschlussmessung.
- **Task 14** — Abnahme C (Controller).

## Architecture

```
lean_herdr/settings.py              + ProvidersSettings, providers_settings, QUANTIZATIONS; ROOT_KEYS + "providers" (Task 2)
lean_herdr/templates/config.toml    + Block [providers], auskommentiert; Kopie + Lock                   (Task 2)
lean_herdr/providers/__init__.py    neu, leer                                                           (Task 3)
lean_herdr/providers/store.py       neu: Schema §3 + §7.1, connect, transaction, endpoint-, consumer-,
                                      load_log-Funktionen, read_provider, stored_version, open_loads      (Task 3)
lean_herdr/providers/pricing.py     neu: Request, as_price, prices_at, request_cost, mix_price,
                                      default_request, ceiling                                            (Task 4)
lean_herdr/providers/observe.py     neu: Measures, opencode_requests, llm_requests, measures,
                                      effective_throughput, cost_factor                                   (Task 5)
lean_herdr/providers/rank.py        neu: fetch, parse_endpoints, rank, Candidate, Ranking (Task 6);
                                      should_switch, write_config, refresh (Task 7)
lean_herdr/providers/hooks.py       neu: Consumer, consumers, model_slug, launch, Reuse, reuse,
                                      refresh_llm, check                                                  (Task 8)
lean_herdr/providers/cli.py         neu: list | check | apply                                           (Task 12)
lean_herdr/dispatch.py              ~ wait_for_agent_id(exclude=) (Task 8); dispatch(providers_cfg=),
                                      hooks.launch/reuse, Schlüssel providers; _build liest [providers] (Task 9)
lean_herdr/workspace.py             ~ start_orchestrator(providers_cfg=, refresh_providers=); workspace_up
                                      liest [providers], refresh_llm                                      (Task 10)
lean_herdr/handlers.py              ~ handle_bootstrap: providers_cfg, refresh_providers=False           (Task 10)
lean_herdr/llm.py                   ~ complete(): Feld provider aus store.read_provider                  (Task 11)
lean_herdr/checkcmd.py              ~ _config_errors validiert [providers]; workspace_check + hooks.check (Task 11)
lean_herdr/cli.py                   ~ VERBS["providers"], USAGE, Docstring                              (Task 12)
README.md, INSTALL.md                                                                                   (Task 13)
tests: neu tests/providers/{__init__,conftest,helpers,opencode_db,test_store,test_pricing,test_observe,
  test_rank,test_refresh,test_hooks,test_cli,test_imports}.py, tests/providers/fixtures/*.json;
  geändert test_settings, test_dispatch, test_dispatch_uncovered_paths, test_workspace, test_handlers,
  test_llm, test_checkcmd, test_worker_permissions, test_config_files; tests/doubles.py bleibt
```

Nach Plan AB gilt schon: `tests/conftest.py` setzt suite-weit `LEAN_CTX_DATA_DIR` je Test auf ein
Temp-Verzeichnis (autouse-Fixture `no_user_lean_ctx_data`) und bietet die Fixture `opencode_server` (jeder
Port aus `opencode.free_port` führt zu einem `StubServer`); `dispatch()` und `start_orchestrator()` starten
jede Laufzeit über `opencode.start` mit der Vorbelegung `launch = opencode.NO_SERVER` — ein opencode-Start
braucht einen `Launch` mit Port, sonst `opencode_no_server`; Tests, die einen Start simulieren, patchen
`lean_herdr.opencode.start_agent`; `tests/doubles.py` trägt `StubServer` (ein `http.server` im Thread, der
auch `POST /api/location/reload` beantwortet und jeden Request in `seen` festhält), `serve` (Kontextmanager),
`STUB_SESSION`, `tui_argv` und `process_info`. Dieser Plan legt keine zweite Umleitung des
Datenverzeichnisses an und braucht keinen weiteren Test-Double.

**Nachladen (Spec §6.5, D10, D31):** Ein wiederverwendeter opencode-Worker bleibt, wie er ist — Oberfläche,
Server, Pane. `dispatch` prüft die Blockade, ruft `hooks.reuse` (bei Soll ≠ Ist `Server.reload()` =
`POST /api/location/reload` über `opencode.server_for`) und tippt danach `/clear` (`opencode.clear` aus Plan
AB). Startet lean-ctx dabei neu (Mess-Task 16 aus Plan AB, Task 1), nimmt der Waiter nur eine andere
`agent_id` (`exclude`); sonst entfällt `exclude` (Task 8, Schritt 5; Task 9, Schritt 3).

**Rückmeldeschlüssel `providers`:** steht nur in der Antwort, wenn `hooks` eine Rückmeldung liefert — also
für `kind = "opencode"` mit `openrouter/`-Modell. Für claude und für opencode ohne `openrouter/`-Modell
entfällt der Schlüssel (nie `null`).

Wiederverwendet: `openrouter.request`/`api_key`/`BASE_URL`, `orderlog.lean_ctx_data_dir`,
`export.OPENCODE_DB`, `bus.read_registry`/`agents_in_registry`, `join.resolve_agent_id`,
`settings.settings_for`/`work_roles`/`llm_settings_layered`/`_check_root`, `dispatch._Parser`/`UsageError`
(wie `catalog.py`), das Schreibmuster von `catalog.write_overlay` (`mkstemp` + `os.replace`), aus Plan AB
`opencode.prepare`/`config_path`/`secret_path`/`ensure_files_dir`/`server_for`/`Server.reload`/`clear`/`Launch`.
Test-Doubles: `tests/doubles.py` (`FakeProc`, `agent_started`, `which_stub`, `write_role_fixture`).
Kopien und Lock: `initcmd.workspace_init(root=Path.cwd(), update=True)` über ein Hilfsskript, ohne Aufwärmen
(`@call copies()`).

## Global Constraints

- Plan AB ist auf `main` gemergt; Task 1 läuft vor jedem Code. Weicht eine Messung von ihrem Expected ab
  und nennt die Task keine Regel dafür: mit BLOCKED enden.
- Reihenfolge: Task 2 vor 3; Tasks 3–5 vor 6; 6 vor 7; 7 vor 8; 8 vor 9, 10, 11, 12; alles vor 13 und 14.
- Kein Grund der Anbieterwahl lässt einen Start, `dispatch` oder `workspace up` scheitern: `hooks` wirft
  nie, der Schlüssel `providers` ändert `ok` nie (D16). Ein ungültiger `[providers]`-Block ist
  `config_error` vor dem Start wie jeder andere Fehler der Datei.
- Verbraucher sind opencode-Rollen mit `openrouter/`-Modell und die aufgelösten `[llm]`-Modelle;
  `kind = "claude"` bleibt unberührt (D2). Die Soll-Rangfolge gilt je (Verbraucher, Modell), nie je
  Agentenname oder Projekt (D24); `model` ist überall der Slug ohne `openrouter/`.
- Ohne OpenRouter-Key: Grund `no_key`, nichts wird geschrieben (D3). `provider.order` mit
  `allow_fallbacks: true` (D7). Wechsel nur nach §6.4 (D9). Soll (`consumer_provider`) und Ist (offene
  `load_log`-Zeile) getrennt; Nachladen bei Abweichung unabhängig von `auto` über `POST /api/location/reload`
  des Pane-Servers, vor dem getippten `/clear`; kein Neustart von Oberfläche oder Server (D10, D31). Der
  Arbeiter lebt weiter: `/clear`, Klingel und Inject bleiben getippt (D12, D29).
- lean-herdr schreibt nie in `opencode.db`, nie in lean-ctx-Speicher, nie über `PATCH /config` (D13).
  `<role>.json` enthält nur `provider`-Blöcke (D14). stdlib `sqlite3`/`json`, kein `orjson`, kein Turso,
  kein asyncio; `dependencies = []` bleibt (D15).
- Die Blockade-Prüfung der Härtung bleibt vor jedem Server-Weg: ein blockierter Agent bekommt weder
  `refresh` noch Nachladen, `/clear` oder Klingel (D27).
- Importregeln (§1.3): `providers → opencode`, nie umgekehrt; in `providers/` ohne Zyklus
  (`pricing` ← `observe` ← `rank` ← `hooks` ← `cli`); `dispatch`, `workspace`, `handlers` und `checkcmd`
  importieren `providers` nur im Aufruf; `llm.py` importiert nur `lean_herdr.providers.store`, im Aufruf;
  `providers/__init__.py` bleibt leer; nach `import lean_herdr.llm` weder `sqlite3` noch `providers`.
- Keine Datei unter `lean_herdr/` über 800 Produktions-LOC; jede Datei unter `providers/` unter 600;
  `dispatch.py` nach diesem Plan höchstens 692.
- Kein Allowlist-Eintrag in `opencode.jsonc` oder `.claude/settings.json` nennt `lean-herdr providers`.
- Jede Template-Änderung zieht Kopie und Lock mit; Kopien bleiben byte-identisch.
- Kein Test ruft echtes opencode, Herdr oder das Netz; kein Test liest oder schreibt lean-ctx' echtes
  Datenverzeichnis oder das echte `opencode.db`. Preise und Messwerte in Fixtures tragen ihr Datum.
- Nicht-Ziele (§12): kein Neu-Ranken bei `no_reply`, `agent_error` oder dem Tastendruck, kein Wechsel des
  Modells, kein automatischer Neustart, kein Nachladen außerhalb der Wiederverwendung, keine Warnungen in
  der Rückmeldung von `dispatch`/`workspace up`, kein Umzug bestehender Module.

@phase "task-1"
## Task 1: Messungen 1, 3, 6, 16 (aus Plan AB) und 7

**Files:** keine im Repository. Wegwerf-Ort: `/tmp/lh-c-probe` (Hilfsskripte, Passwort, Probe-Datenbank).

**Consumes:** Plan AB auf `main` (sein Task 1 hat Mess-Task 16 festgehalten); `$OPENROUTER_API_KEY` gesetzt;
eine laufende Herdr-Sitzung (`herdr workspace list` antwortet); `opencode` ≥ 2.0.6, `curl`, `jq`,
`/usr/bin/python3` auf dem PATH; WT = `git rev-parse --show-toplevel` dieses Repositorys (es trägt
`opencode.jsonc` mit lean-ctx als MCP-Server und einer Rolle `builder`). Existiert `/tmp/lh-c-probe` schon:
mit BLOCKED enden — nichts löschen, was diese Task nicht angelegt hat. Kein Schritt ruft
`opencode debug config` oder `opencode api` (beide starten den geteilten Hintergrund-Service). Passwörter stehen
nur in Dateien; kein Befehl nennt einen Wert. P ist die Pane-ID aus `result.pane.pane_id` der
`herdr pane split`-Antwort, PORT eine Zahl aus `port.py`.

### Schritt 1 — Hilfsskripte

Run: `mkdir -m 700 /tmp/lh-c-probe`

@call c_kit(/tmp/lh-c-probe)

### Schritt 2 — Mess-Task 1: Produktions-LOC nach Plan AB

@call loc("dispatch workspace handlers llm settings checkcmd cli herdr opencode")

Expected zusätzlich: `dispatch` ≤ 672 (Budget von Plan AB). Die Zahlen sind der Ausgangsstand dieses
Plans; im Bericht nennen.

### Schritt 3 — Mess-Task 3: WAL-Datenbank mit `mode=rw` ohne `c`

Run: `mkdir -m 700 /tmp/lh-c-probe/m3`; Run: `/usr/bin/python3 /tmp/lh-c-probe/wal.py /tmp/lh-c-probe/m3`

Expected:
- `after create:` nennt nur `probe.db` (kein `-wal`, kein `-shm`).
- `A read: (0,)`; `A insert ms:` eine Zahl.
- `B read: (1,)`; `B insert: database is locked`; `B insert ms:` etwa 200 (100–600).

Regel: So bleibt es beim Weg der Spec — `store.read_provider` öffnet mit `mode=rw` ohne `c`,
`busy_timeout = 200`, liest; Plan D schreibt dort `request_obs` und verschluckt `database is locked`.
Scheitert `A` (Öffnen oder Lesen ohne `-wal`/`-shm`) oder `B read`: Ausgabe im Bericht nennen und mit
BLOCKED enden — `llm.py` darf dann nicht lesen, bevor der Betreiber einen anderen Weg festlegt.

### Schritt 4 — Mess-Task 16 aus Plan AB: lean-ctx beim Reload

@call recall_context("lean-herdr AB measurements (opencode 2.0) M16: location/reload, lean-ctx agent_id changes or stays")

Plan AB, Task 1 hat in Mess-Task 16 gemessen, ob `POST /api/location/reload` `OPENCODE_CONFIG` neu liest
(sonst wäre AB mit BLOCKED geendet) und ob lean-ctx dabei neu startet: `agent_id` `changes` oder `stays`,
dazu, ob der Reload ohne Body oder erst mit dem Body `{}` antwortet. Beides festhalten. Fehlt die
Messung im Wissen: den Bericht von Plan AB, Task 1 lesen; steht sie auch dort nicht: BLOCKED.

Regel: `changes` → Task 8 und Task 9 ohne ihre bedingten Schritte (`exclude` = die `agent_id` vor dem
Reload). `stays` → Task 8, Schritt 5 und Task 9, Schritt 3 (kein `exclude`).

### Schritt 5 — Mess-Task 6: lean-ctx-Registry und zehn `location/reload` (nur beobachten)

1. Run: `/usr/bin/python3 /tmp/lh-c-probe/secret.py m6`; Run: `/usr/bin/python3 /tmp/lh-c-probe/port.py` → PORT.
2. Run: `herdr pane split --current --direction right --cwd WT --no-focus` → P.
3. Run: `herdr pane run P 'export OPENCODE_SERVER_PASSWORD="$(cat /tmp/lh-c-probe/m6.secret)"'`;
   Run: `herdr pane run P 'opencode serve --hostname 127.0.0.1 --port PORT > /dev/null 2>&1 &'`
4. Run: `curl -s -o /dev/null -w '%{http_code}\n' --retry 60 --retry-connrefused --retry-delay 1 --netrc-file /tmp/lh-c-probe/m6.netrc http://127.0.0.1:PORT/api/info`
   — Expected: `200`.
5. Run: `curl -s --netrc-file /tmp/lh-c-probe/m6.netrc -H 'Content-Type: application/json' -d '{"agent":"builder","location":{"directory":"WT"}}' http://127.0.0.1:PORT/api/session | jq -r .data.id`
   → S (die erste Session lädt das Projekt samt lean-ctx).
6. Run: `herdr agent start m6 --kind opencode --pane P --timeout 60000 -- --server http://127.0.0.1:PORT --session S`
   — Expected: Exit 0. Run: `/usr/bin/python3 /tmp/lh-c-probe/delay.py 5`.
7. Run (in WT): `uv run python /tmp/lh-c-probe/registry.py` → Anzahl VORHER und die drei letzten IDs.
8. Run: `/usr/bin/python3 /tmp/lh-c-probe/reload.py PORT m6 10` — mit dem Body `'{}'` als viertem Argument,
   wenn Schritt 4 das so festhielt. Expected: zehnmal ein Status 2xx.
9. Run: `/usr/bin/python3 /tmp/lh-c-probe/delay.py 5`; Schritt 7 wiederholen → Anzahl NACHHER und die drei
   letzten IDs danach. Run:
   `herdr agent list | jq -c '.result.agents[] | select(.name == "m6") | .agent_status'` — Expected: `"idle"`.
10. Run: `herdr pane close --help` — die Syntax ablesen; P schließen. Run: `/usr/bin/python3 /tmp/lh-c-probe/serves.py`
    — Expected: kein `serve` auf PORT; sonst `/usr/bin/python3 /tmp/lh-c-probe/stop.py <pid>`.

Im Bericht: VORHER, NACHHER, die IDs vorher und nachher. Keine Entscheidung hängt allein daran (§10, „nur
beobachten“). Stehen unter den drei letzten IDs nachher welche, die vorher fehlten, startet lean-ctx beim
Reload neu — das passt zu `changes` aus Schritt 4, auch wenn die Anzahl gleich bleibt: lean-ctx kann tote
Einträge wegräumen. Wächst die Zahl dazu um etwa zehn, bleiben die alten Einträge liegen. Dieselben drei
IDs und dieselbe Zahl passen zu `stays`. Widerspricht das Ergebnis Schritt 4: beide Werte im Bericht nennen
und mit BLOCKED enden — Task 8 und Task 9 hängen daran.

### Schritt 6 — Mess-Task 7: `discount` und `overrides`, `max_price`

1. Einen Endpoint mit `discount > 0` **und** `overrides` suchen (etwa zwei Minuten, ein Abruf je Modell):
   Run (in WT): `uv run python /tmp/lh-c-probe/overrides.py`
2. Kein Treffer: Regel unten gilt ohne Messung; im Bericht „kein Endpoint mit beidem am <Datum>“ nennen
   und mit Schritt 7 weitermachen.
3. Ein Treffer `<slug>`, `<tag>`, Override mit `min_prompt_tokens = N`: einen Request mit mehr als `N`
   Prompt-Tokens an genau diesen Endpoint senden — Run (in WT):
   `uv run python /tmp/lh-c-probe/override_request.py '<slug>' '<tag>' N`.
   Kosten nachrechnen: `usage.prompt_tokens × Override-prompt + usage.completion_tokens ×
   Override-completion` gegen `usage.cost`.
4. Denselben Request mit einem `max_price` knapp über dem Basispreis wiederholen:
   `uv run python /tmp/lh-c-probe/override_request.py '<slug>' '<tag>' N <Basis-prompt in $/M × 1.01> <Basis-completion in $/M × 1.01>`.
   Nennt die letzte Angabe der Ausgabe „No allowed providers …“, prüft OpenRouter `max_price` gegen den
   Override-Preis.

Regel:
- `usage.cost` stimmt (±2 %) mit dem Override-Preis überein oder kein Treffer: Override-Preise gelten
  als schon rabattiert — Task 4 bleibt wie geschrieben.
- `usage.cost` stimmt mit Override-Preis × (1 − `discount`) überein: Task 4 wendet den Rabatt auf
  Override-Preise an (Task 4, Schritt 3, markierte Stelle).
- `max_price`: kein Code hängt daran — `rank` nimmt Override-Preise in den Deckel ohnehin auf (§6.3
  Schritt 7). Ergebnis nur festhalten.
- Sind die Override-Preise Listenpreise (zweiter Fall), rechnet `ceiling` nach Task 4, Schritt 3 mit dem
  rabattierten Override-Preis. Prüft OpenRouter `max_price` zugleich gegen den Listenpreis (4.), kann
  `max_price_factor = 1.0` genau die rabattierten Endpoints ausschließen, deren Listenpreis über dem Deckel
  liegt. Kein Code hängt daran; im Bericht nennen, damit der Betreiber einen Faktor über 1 wählt.

### Schritt 7 — Festhalten und Aufräumen

Run: `rm -rf /tmp/lh-c-probe`

@call remember_decision("lean-herdr providers plan C, task 1: <M1: production LOC after plan AB, dispatch N> <M3: mode=rw without c opens a WAL db without -wal/-shm and reads during an open writer; an insert then fails after ~200 ms with database is locked> <M16 (plan AB): location/reload re-reads OPENCODE_CONFIG <without body | with {}>; lean-ctx agent_id changes | stays -- plan C tasks 8/9 with | without exclude> <M6: registry entries before/after ten location/reload: X -> Y; the last three ids are new | the same> <M7: override prices are already discounted | override prices get x (1 - discount); max_price is | is not checked against the override price; max_price_factor 1.0 can | cannot drop a discounted endpoint>")

Die Platzhalter in spitzen Klammern durch die gemessenen Aussagen ersetzen, bevor der Aufruf läuft.
@phase-end

@phase "task-2"
## Task 2: `[providers]` — `ProvidersSettings`, `providers_settings`, Template-Block

**Files:** Modify `lean_herdr/settings.py`, `lean_herdr/templates/config.toml`,
`.lean-ctx/lean-herdr/config.toml` (Kopie), `.lean-ctx/lean-herdr/templates.lock.json`, `tests/test_settings.py`.

**Consumes:** Spec §6.1 (Schlüssel, Typen, Bereiche, Defaults), D4 (Quantisierungen).

**Interfaces — Produces:**
- `settings.QUANTIZATIONS: tuple[str, ...]` — die Werte, die `quantizations` nennen darf
- `settings.ProvidersSettings` — frozen dataclass, Felder und Defaults genau wie im Index („Übergabe C → D“)
- `settings.PROVIDERS_ALLOWED: frozenset[str]`
- `settings.providers_settings(data: dict[str, Any] | None = None) -> ProvidersSettings` — wirft `SettingsError`
- `settings.ROOT_KEYS` enthält `"providers"`

### Schritt 1 — Tests zuerst

`tests/test_settings.py`, ans Ende anhängen:

    # -- providers: [providers] ------------------------------------------------


    def test_providers_block_is_a_known_root_key():
        """Without "providers" in ROOT_KEYS every config carrying the block fails."""
        assert "providers" in ROOT_KEYS
        assert settings_for("builder", {"providers": {"auto": True}}).profile == "standard"


    def test_no_providers_section_means_every_default():
        from lean_herdr.settings import ProvidersSettings, providers_settings

        values = providers_settings({})
        assert values == ProvidersSettings()
        assert values.auto is False
        assert values.quantizations == ("fp8", "mxfp8", "fp16", "bf16", "fp32", "unknown")


    def test_a_valid_providers_block_arrives_typed():
        """Whole numbers where a float is meant become floats; the list becomes a tuple."""
        from lean_herdr.settings import providers_settings

        values = providers_settings(
            {
                "providers": {
                    "auto": True,
                    "max_age_min": 5,
                    "min_uptime": 95,
                    "switch_tolerance": 0,
                    "max_price_factor": 1.5,
                    "quantizations": ["fp8", "bf16"],
                    "mix_sessions": 5,
                    "default_prompt_tokens": 0,
                }
            }
        )
        assert values.auto is True
        assert values.max_age_min == 5.0 and isinstance(values.max_age_min, float)
        assert values.min_uptime == 95.0
        assert values.switch_tolerance == 0.0
        assert values.max_price_factor == 1.5
        assert values.quantizations == ("fp8", "bf16")
        assert values.mix_sessions == 5 and values.default_prompt_tokens == 0


    @pytest.mark.parametrize(
        "block",
        [
            {"auto": "yes"},
            {"max_age_min": 0},
            {"max_age_min": True},
            {"min_uptime": 101},
            {"min_uptime": -1},
            {"min_throughput_p50": -0.5},
            {"max_latency_p50_s": "3"},
            {"quantizations": "fp8"},
            {"quantizations": []},
            {"quantizations": ["fp7"]},
            {"quantizations": [8]},
            {"switch_tolerance": 1},
            {"switch_tolerance": -0.1},
            {"mix_sessions": 0},
            {"mix_sessions": 1.5},
            {"mix_sessions": True},
            {"mix_input": 1.5},
            {"mix_output": -0.1},
            {"llm_mix_input": 0},
            {"llm_mix_output": 2},
            {"default_prompt_tokens": -1},
            {"default_prompt_tokens": 1.5},
            {"max_price_factor": 0.5},
            {"history_days": 0},
            {"min_samples": 0},
            {"cost_factor_cap": 0.5},
            {"drift_warn": 0},
            {"drift_warn": 1},
            {"fallback_warn": 1.5},
            {"strict": True},
        ],
        ids=[
            "auto-not-bool",
            "max_age_min-zero",
            "max_age_min-bool",
            "min_uptime-over-100",
            "min_uptime-negative",
            "min_throughput_p50-negative",
            "max_latency_p50_s-string",
            "quantizations-not-a-list",
            "quantizations-empty",
            "quantizations-unknown-value",
            "quantizations-not-strings",
            "switch_tolerance-one",
            "switch_tolerance-negative",
            "mix_sessions-zero",
            "mix_sessions-not-whole",
            "mix_sessions-bool",
            "mix_input-over-one",
            "mix_output-negative",
            "llm_mix_input-zero",
            "llm_mix_output-over-one",
            "default_prompt_tokens-negative",
            "default_prompt_tokens-not-whole",
            "max_price_factor-between-zero-and-one",
            "history_days-zero",
            "min_samples-zero",
            "cost_factor_cap-under-one",
            "drift_warn-zero",
            "drift_warn-one",
            "fallback_warn-over-one",
            "unknown-key",
        ],
    )
    def test_a_wrong_providers_value_is_loud(block):
        from lean_herdr.settings import providers_settings

        with pytest.raises(SettingsError, match="providers"):
            providers_settings({"providers": block})


    def test_the_prompt_shares_must_not_all_be_zero():
        """A default request without a prompt token has no price at all (spec 6.1)."""
        from lean_herdr.settings import providers_settings

        with pytest.raises(SettingsError, match="mix_input"):
            providers_settings(
                {"providers": {"mix_input": 0.0, "mix_cache_read": 0.0, "mix_cache_write": 0.0}}
            )


    def test_the_providers_section_must_be_a_table():
        from lean_herdr.settings import providers_settings

        with pytest.raises(SettingsError, match="not a table"):
            providers_settings({"providers": "on"})


    def test_the_template_documents_every_providers_key_at_its_default():
        """Uncommented, the template's `[providers]` block is exactly the built-in defaults."""
        import tomllib

        from lean_herdr.settings import PROVIDERS_ALLOWED, ProvidersSettings, providers_settings

        template = Path(__file__).resolve().parents[1] / "lean_herdr" / "templates" / "config.toml"
        lines = template.read_text(encoding="utf-8").splitlines()
        block = []
        for line in lines[lines.index("# [providers]") :]:
            if not line.startswith("# "):
                break
            block.append(line[2:])
        data = tomllib.loads("\n".join(block))
        assert set(data["providers"]) == set(PROVIDERS_ALLOWED)
        assert providers_settings(data) == ProvidersSettings()

Run: `uv run pytest -q tests/test_settings.py` — Expected: FAIL (`ImportError`/`AssertionError`: kein
`providers` in `ROOT_KEYS`, kein `providers_settings`).

### Schritt 2 — `lean_herdr/settings.py`

1. Import: nach `import tomllib` (`settings.py:20`) einfügen: `from collections.abc import Callable`
2. `ROOT_KEYS` (`settings.py:132-133`) ersetzen durch:

       #: The only seven keys the top level of the file may carry.
       ROOT_KEYS = ("default", "roles", "llm", "workspace", "models", "routing", "providers")

3. Nach `models_settings` (endet `settings.py:546` mit `return ModelsSettings(**values)`) einfügen:

       #: OpenRouter's quantization values -- what `[providers].quantizations` may name. The
       #: documented list plus `mxfp8`, which endpoints serve live (spec 1.2 D4).
       QUANTIZATIONS = ("int4", "int8", "fp4", "fp6", "fp8", "mxfp8", "fp16", "bf16", "fp32", "unknown")


       @dataclass(frozen=True)
       class ProvidersSettings:
           """`[providers]` -- which OpenRouter endpoint serves each opencode role and `[llm]` model.

           Needs an OpenRouter key. `auto = false` is the default and the whole safety: without it
           neither a start nor `workspace up` fetches or ranks anything; `lean-herdr providers
           apply` runs either way, and a pane whose target order changed reloads it on its next
           reuse regardless (spec 1.2 D10). Every threshold's 0 means NO threshold. The last five
           keys belong to the observed values (spec 7) and are validated here like the rest.
           """

           auto: bool = False
           max_age_min: float = 10.0
           min_uptime: float = 0.0
           min_throughput_p50: float = 0.0
           max_latency_p50_s: float = 0.0
           quantizations: tuple[str, ...] = ("fp8", "mxfp8", "fp16", "bf16", "fp32", "unknown")
           switch_tolerance: float = 0.25
           mix_sessions: int = 20
           mix_input: float = 0.30
           mix_cache_read: float = 0.69
           mix_cache_write: float = 0.0
           mix_output: float = 0.01
           llm_mix_input: float = 0.97
           llm_mix_output: float = 0.03
           default_prompt_tokens: int = 20000
           max_price_factor: float = 0.0
           history_days: int = 30
           min_samples: int = 20
           cost_factor_cap: float = 2.0
           drift_warn: float = 0.2
           fallback_warn: float = 0.1


       PROVIDERS_ALLOWED = frozenset(f.name for f in fields(ProvidersSettings))


       def _share(value: float) -> bool:
           return 0.0 <= value <= 1.0


       #: `[providers]` numbers that take a fraction: key -> (holds, what it has to be).
       _PROVIDER_FLOATS: dict[str, tuple[Callable[[float], bool], str]] = {
           "max_age_min": (lambda x: x > 0, "> 0"),
           "min_uptime": (lambda x: 0 <= x <= 100, "between 0 and 100"),
           "min_throughput_p50": (lambda x: x >= 0, ">= 0"),
           "max_latency_p50_s": (lambda x: x >= 0, ">= 0"),
           "switch_tolerance": (lambda x: 0 <= x < 1, "at least 0 and below 1"),
           "mix_input": (_share, "between 0 and 1"),
           "mix_cache_read": (_share, "between 0 and 1"),
           "mix_cache_write": (_share, "between 0 and 1"),
           "mix_output": (_share, "between 0 and 1"),
           "llm_mix_input": (lambda x: 0 < x <= 1, "above 0 and at most 1"),
           "llm_mix_output": (_share, "between 0 and 1"),
           "max_price_factor": (lambda x: x == 0 or x >= 1, "0 (off) or >= 1"),
           "cost_factor_cap": (lambda x: x >= 1, ">= 1"),
           "drift_warn": (lambda x: 0 < x < 1, "above 0 and below 1"),
           "fallback_warn": (_share, "between 0 and 1"),
       }

       #: `[providers]` whole numbers: key -> (holds, what it has to be).
       _PROVIDER_INTS: dict[str, tuple[Callable[[int], bool], str]] = {
           "mix_sessions": (lambda n: n >= 1, ">= 1"),
           "default_prompt_tokens": (lambda n: n >= 0, ">= 0"),
           "history_days": (lambda n: n >= 1, ">= 1"),
           "min_samples": (lambda n: n >= 1, ">= 1"),
       }


       def providers_settings(data: dict[str, Any] | None = None) -> ProvidersSettings:
           """`[providers]` out of the settings file. No section: every default.

           Same strictness as `models_settings()`: an unknown key, a wrong type or a value
           outside its range is a SettingsError. A bool never passes for a number --
           `isinstance(True, int)` is True, and `mix_sessions = true` would become 1.
           """
           table = _check_root({} if data is None else data)
           block = table.get("providers")
           if block is None:
               return ProvidersSettings()
           if not isinstance(block, dict):
               raise SettingsError(f"providers: section is not a table, but {type(block).__name__}")
           unknown = sorted(set(block) - PROVIDERS_ALLOWED)
           if unknown:
               raise SettingsError(
                   f"providers: unknown keys {unknown}; allowed: {sorted(PROVIDERS_ALLOWED)}"
               )
           values = dict(block)
           if "auto" in values and not isinstance(values["auto"], bool):
               raise SettingsError(
                   f"providers.auto: {values['auto']!r} is {type(values['auto']).__name__}, not bool"
               )
           for key, (holds, bound) in _PROVIDER_FLOATS.items():
               if key not in values:
                   continue
               number = values[key]
               if isinstance(number, bool) or not isinstance(number, (int, float)):
                   raise SettingsError(
                       f"providers.{key}: {number!r} is {type(number).__name__}, not a number"
                   )
               if not holds(float(number)):
                   raise SettingsError(f"providers.{key}={number!r} is not {bound}")
               values[key] = float(number)
           for key, (holds, bound) in _PROVIDER_INTS.items():
               if key not in values:
                   continue
               number = values[key]
               if isinstance(number, bool) or not isinstance(number, int):
                   raise SettingsError(f"providers.{key}={number!r} is not a whole number")
               if not holds(number):
                   raise SettingsError(f"providers.{key}={number!r} is not {bound}")
           if "quantizations" in values:
               wanted = values["quantizations"]
               if (
                   not isinstance(wanted, list)
                   or not wanted
                   or not all(isinstance(item, str) for item in wanted)
               ):
                   raise SettingsError(
                       f"providers.quantizations={wanted!r} is not a non-empty list of strings"
                   )
               strange = sorted(set(wanted) - set(QUANTIZATIONS))
               if strange:
                   raise SettingsError(
                       f"providers.quantizations: unknown {strange}; allowed: {list(QUANTIZATIONS)}"
                   )
               values["quantizations"] = tuple(wanted)
           result = ProvidersSettings(**values)
           if result.mix_input + result.mix_cache_read + result.mix_cache_write <= 0:
               raise SettingsError(
                   "providers: mix_input + mix_cache_read + mix_cache_write must be above 0"
               )
           return result

Run: `uv run pytest -q tests/test_settings.py -k "providers and not template"` — Expected: PASS.

### Schritt 3 — `lean_herdr/templates/config.toml`

Ans Ende der Datei anhängen (nach dem `[models]`-Block, mit einer Leerzeile davor):

    # [providers] needs an OpenRouter key ($OPENROUTER_API_KEY or opencode's
    # auth.json). It ranks the OpenRouter endpoints of every opencode role with an
    # `openrouter/` model, and of both [llm] models, by what your own recent
    # requests would cost there, and pins that order (fallbacks stay allowed).
    # OpenRouter itself demotes an endpoint under 95 % uptime. Off by default --
    # without `auto = true` neither a start nor `workspace up` fetches anything.
    # `lean-herdr providers list | check | apply` run either way.

    # [providers]
    # auto = false                 # true: starts, reuses and `workspace up` re-rank
    # max_age_min = 10.0           # fetch a model's endpoints at most this often
    # min_uptime = 0.0             # percent, over 30 min and 1 day; 0 = no floor
    # min_throughput_p50 = 0.0     # tokens per second; 0 = no floor
    # max_latency_p50_s = 0.0      # seconds to the first token; 0 = no ceiling
    # quantizations = ["fp8", "mxfp8", "fp16", "bf16", "fp32", "unknown"]
    # switch_tolerance = 0.25      # a cheaper endpoint may be this much slower
    # mix_sessions = 20            # a role's last sessions set its token mix
    # mix_input = 0.30             # a role without sessions: prompt shares,
    # mix_cache_read = 0.69        #   their sum above 0 ...
    # mix_cache_write = 0.0
    # mix_output = 0.01            #   ... and output per prompt token
    # llm_mix_input = 0.97         # an [llm] model without observed requests
    # llm_mix_output = 0.03
    # default_prompt_tokens = 20000  # prompt tokens of that default request
    # max_price_factor = 0.0       # 0 = off; else a price cap, factor x dearest listed
    # history_days = 30            # how long observed requests and prices stay
    # min_samples = 20             # own measurements before they correct a rank
    # cost_factor_cap = 2.0        # observed/predicted cost held in [1/cap, cap]
    # drift_warn = 0.2             # warn when observed and predicted part by more
    # fallback_warn = 0.1          # warn when more requests than this fall back

Run: `uv run pytest -q tests/test_settings.py` — Expected: PASS (auch
`test_the_shipped_template_changes_nothing`: der Block ist ganz auskommentiert).

### Schritt 4 — Kopie und Lock

@call copies()

### Schritt 5 — Messen, prüfen, committen

@call loc("settings")
@call verify(lean_herdr/settings.py lean_herdr/templates/config.toml tests/test_settings.py)
@call py_gate(lean_herdr/settings.py tests/test_settings.py)
@call commit("lean_herdr/settings.py lean_herdr/templates/config.toml .lean-ctx/lean-herdr/config.toml .lean-ctx/lean-herdr/templates.lock.json tests/test_settings.py", "feat(settings): read and validate [providers], documented in the config template")
@phase-end

@phase "task-3"
## Task 3: `providers/store.py` — Schema, Verbindungen, Lese- und Schreibfunktionen

**Files:** Create `lean_herdr/providers/__init__.py`, `lean_herdr/providers/store.py`,
`tests/providers/__init__.py`, `tests/providers/conftest.py`, `tests/providers/helpers.py`,
`tests/providers/test_store.py`, `tests/providers/test_imports.py`.

**Consumes:** Task 1 (Mess-Task 3: `mode=rw` ohne `c` trägt); `orderlog.lean_ctx_data_dir`
(`lean_herdr/orderlog.py:92`); die suite-weite Fixture `no_user_lean_ctx_data` aus Plan AB
(`tests/conftest.py`).

**Interfaces — Produces** (Index „Übergabe C → D“, dazu drei Namen, die nur dieser Plan braucht):
- `SCHEMA_VERSION = 1`, `DB_NAME`, `WRITER_BUSY_MS = 2000`, `LLM_BUSY_MS = 200`, `SCHEMA`, `ENDPOINT_COLUMNS`,
  `CONSUMER_COLUMNS`
- `class StoreError(Exception)`, `class StoreBusy(StoreError)`, `class StoreVersion(StoreError)`
- `path() -> Path`, `connect(*, busy_ms: int = WRITER_BUSY_MS) -> sqlite3.Connection`,
  `transaction(con) -> Iterator[sqlite3.Connection]` (Kontextmanager)
- `replace_endpoints(con, model, rows, *, fetched_at) -> None`, `endpoints(con, model) -> list[dict]`,
  `last_fetch(con, model) -> float | None`
- `consumer_row(con, consumer, model) -> dict | None`, `consumer_rows(con, consumer) -> list[dict]`,
  `upsert_consumer(con, row) -> None` — `row` trägt genau `CONSUMER_COLUMNS`, `provider_json`/`mix_json` als
  JSON-Text
- `open_load(con, loader, role, model, top_tag, *, at) -> None`, `current_load(con, loader) -> dict | None`
- zusätzlich: `open_loads(con, role, model) -> list[dict]` (offene Zeilen aller Agents einer Rolle mit diesem
  Modell, für `providers check`), `stored_version() -> int | None` (`user_version` aus dem Dateikopf, ohne
  sqlite zu öffnen, für `workspace check`), `read_provider(consumer, model) -> dict | None`
- Regel: Schreibfunktionen öffnen keine Transaktion; der Aufrufer klammert mit `transaction(con)`. Jeder
  `sqlite3.Error` verlässt das Modul als `StoreError` (belegt: `StoreBusy`).

### Schritt 1 — Paket und Test-Gerüst

1. `lean_herdr/providers/__init__.py` anlegen, leer (0 Bytes).
2. `tests/providers/__init__.py` anlegen, leer.
3. `tests/providers/conftest.py`:

       """Fixtures for the provider choice. `LEAN_CTX_DATA_DIR` is set per test by tests/conftest.py."""

       import os
       from pathlib import Path

       import pytest


       @pytest.fixture
       def data_dir() -> Path:
           """This test's lean-ctx data directory -- `no_user_lean_ctx_data` set it, not this."""
           return Path(os.environ["LEAN_CTX_DATA_DIR"])

4. `tests/providers/helpers.py`:

       """Rows and objects the provider tests build again and again."""

       from __future__ import annotations

       import json
       from typing import Any


       def endpoint_row(tag: str, **rest: Any) -> dict[str, Any]:
           """One row of the `endpoint` table, prices in dollars per token."""
           return {
               "tag": tag,
               "provider_name": tag.split("/")[0],
               "quantization": "fp8",
               "status": 0,
               "prompt": 1e-7,
               "completion": 2e-7,
               "cache_read": None,
               "cache_write": None,
               "discount": 0.0,
               "overrides_json": None,
               "uptime_30m": 99.0,
               "uptime_1d": 99.0,
               "throughput_p50": 50.0,
               "latency_p50_ms": 800.0,
               "perf_requests": None,
               "tools": 1,
               "reasoning": 1,
               "context_length": 131072,
               **rest,
           }


       def consumer_row(consumer: str, model: str, top: str, **rest: Any) -> dict[str, Any]:
           """One row of `consumer_provider`, its `provider_json` ordering `top` first."""
           provider = {"order": [top], "allow_fallbacks": True}
           return {
               "consumer": consumer,
               "model": model,
               "top_tag": top,
               "provider_json": json.dumps(provider, sort_keys=True),
               "mix_json": json.dumps({"source": "default"}, sort_keys=True),
               "predicted_price": 0.1,
               "written_at": 1_789_000_000.0,
               **rest,
           }

### Schritt 2 — Tests zuerst

`tests/providers/test_store.py`:

    """lean-herdr.db: one file under lean-ctx's data directory, the whole schema, short connections."""

    import json
    import sqlite3
    import stat

    import pytest

    from lean_herdr.providers import store
    from lean_herdr.providers.store import StoreBusy, StoreError, StoreVersion
    from tests.providers.helpers import consumer_row, endpoint_row

    TABLES = {
        "endpoint",
        "consumer_provider",
        "price_log",
        "load_log",
        "session_bind",
        "request_obs",
        "activity_day",
    }


    def set_version(version: int) -> None:
        raw = sqlite3.connect(store.path())
        raw.execute(f"PRAGMA user_version = {version}")
        raw.commit()
        raw.close()


    def test_the_database_lives_under_lean_ctx_data(data_dir):
        assert store.path() == data_dir / "lean-herdr" / "lean-herdr.db"


    def test_connect_creates_the_whole_schema_at_version_one(data_dir):
        con = store.connect()
        try:
            names = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            version = con.execute("PRAGMA user_version").fetchone()[0]
            journal = con.execute("PRAGMA journal_mode").fetchone()[0]
        finally:
            con.close()
        assert names == TABLES
        assert version == store.SCHEMA_VERSION == 1
        assert journal == "wal"


    def test_the_database_file_is_0600(data_dir):
        store.connect().close()
        assert stat.S_IMODE(store.path().stat().st_mode) == 0o600


    def test_a_new_database_directory_is_0700(data_dir):
        store.connect().close()
        assert stat.S_IMODE(store.path().parent.stat().st_mode) == 0o700


    def test_endpoints_are_replaced_per_model_and_only_that_model(data_dir):
        con = store.connect()
        with store.transaction(con):
            store.replace_endpoints(
                con, "a/m", [endpoint_row("x/fp8"), endpoint_row("y/fp8")], fetched_at=10.0
            )
            store.replace_endpoints(con, "b/m", [endpoint_row("z/fp8")], fetched_at=11.0)
        with store.transaction(con):
            store.replace_endpoints(con, "a/m", [endpoint_row("y/fp8", prompt=3e-7)], fetched_at=20.0)
        assert [r["tag"] for r in store.endpoints(con, "a/m")] == ["y/fp8"]
        assert store.endpoints(con, "a/m")[0]["prompt"] == pytest.approx(3e-7)
        assert [r["tag"] for r in store.endpoints(con, "b/m")] == ["z/fp8"]
        assert store.last_fetch(con, "a/m") == 20.0
        assert store.last_fetch(con, "c/m") is None
        con.close()


    def test_a_raise_inside_the_transaction_leaves_the_old_rows(data_dir):
        con = store.connect()
        with store.transaction(con):
            store.replace_endpoints(con, "a/m", [endpoint_row("x/fp8")], fetched_at=10.0)
        with pytest.raises(RuntimeError), store.transaction(con):
            store.replace_endpoints(con, "a/m", [], fetched_at=20.0)
            raise RuntimeError("the config file could not be written")
        assert [r["tag"] for r in store.endpoints(con, "a/m")] == ["x/fp8"]
        con.close()


    def test_a_target_order_is_kept_per_consumer_and_model(data_dir):
        """Two projects run `builder` on two models: two rows, neither overwrites the other."""
        con = store.connect()
        with store.transaction(con):
            store.upsert_consumer(con, consumer_row("builder", "a/m", "x/fp8"))
            store.upsert_consumer(con, consumer_row("builder", "b/m", "z/fp8"))
            store.upsert_consumer(con, consumer_row("builder", "a/m", "y/fp8", written_at=5.0))
        row = store.consumer_row(con, "builder", "a/m")
        assert row is not None
        assert (row["top_tag"], row["written_at"]) == ("y/fp8", 5.0)
        assert [r["model"] for r in store.consumer_rows(con, "builder")] == ["a/m", "b/m"]
        assert store.consumer_row(con, "reviewer", "a/m") is None
        con.close()


    def test_open_load_closes_the_open_row_and_opens_a_new_one(data_dir):
        con = store.connect()
        with store.transaction(con):
            store.open_load(con, "builder-feat", "builder", "a/m", "x/fp8", at=10.0)
        with store.transaction(con):
            store.open_load(con, "builder-feat", "builder", "a/m", "y/fp8", at=20.0)
            store.open_load(con, "builder-other", "builder", "a/m", None, at=21.0)
        now = store.current_load(con, "builder-feat")
        assert now is not None and now["top_tag"] == "y/fp8" and now["loaded_at"] == 20.0
        closed = con.execute(
            "SELECT ended_at FROM load_log WHERE loader = 'builder-feat' AND loaded_at = 10.0"
        ).fetchone()[0]
        assert closed == 20.0
        assert [r["loader"] for r in store.open_loads(con, "builder", "a/m")] == [
            "builder-feat",
            "builder-other",
        ]
        assert store.current_load(con, "nobody") is None
        con.close()


    def test_a_second_writer_waits_and_then_is_busy(data_dir):
        first = store.connect()
        first.execute("BEGIN IMMEDIATE")
        second = store.connect(busy_ms=50)
        with pytest.raises(StoreBusy), store.transaction(second):
            pass
        first.execute("ROLLBACK")
        first.close()
        second.close()


    def test_a_newer_schema_makes_the_file_unusable(data_dir):
        store.connect().close()
        set_version(2)
        with pytest.raises(StoreVersion, match="2"):
            store.connect()
        assert store.read_provider("llm:a/m", "a/m") is None
        assert store.stored_version() == 2


    def test_a_file_that_is_no_database_is_a_store_error(data_dir):
        store.path().parent.mkdir(parents=True, exist_ok=True)
        store.path().write_bytes(b"not a database at all, and long enough to be read " * 4)
        with pytest.raises(StoreError):
            store.connect()
        assert store.read_provider("llm:a/m", "a/m") is None
        assert store.stored_version() is None


    def test_read_provider_never_creates_the_file(data_dir):
        assert store.read_provider("llm:a/m", "a/m") is None
        assert not store.path().exists()
        assert not store.path().parent.exists() or not any(store.path().parent.iterdir())
        assert store.stored_version() is None


    def test_read_provider_answers_the_row_of_its_consumer_and_model(data_dir):
        con = store.connect()
        with store.transaction(con):
            store.upsert_consumer(con, consumer_row("llm:a/m", "a/m", "x/fp8"))
        con.close()
        assert store.read_provider("llm:a/m", "a/m") == {"order": ["x/fp8"], "allow_fallbacks": True}
        assert store.read_provider("llm:a/m", "b/m") is None


    def test_read_provider_takes_a_broken_row_for_no_row(data_dir):
        con = store.connect()
        with store.transaction(con):
            store.upsert_consumer(con, consumer_row("llm:a/m", "a/m", "x/fp8", provider_json="{nope"))
            store.upsert_consumer(
                con, consumer_row("llm:b/m", "b/m", "x/fp8", provider_json=json.dumps([1]))
            )
        con.close()
        assert store.read_provider("llm:a/m", "a/m") is None
        assert store.read_provider("llm:b/m", "b/m") is None

`tests/providers/test_imports.py`:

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


    @pytest.mark.parametrize("module", ["lean_herdr.report", "lean_herdr.dispatch"])
    def test_the_worker_path_loads_nothing_of_the_package(module):
        """`report` runs on every worker step and imports `dispatch` at module level (spec 1.3)."""
        assert of_the_package(loaded_after(f"import {module}")) == set()

Run: `uv run pytest -q tests/providers` — Expected: FAIL (`ImportError: cannot import name 'store' from
'lean_herdr.providers'`).

### Schritt 3 — `lean_herdr/providers/store.py`

    """lean-herdr's own SQLite store: endpoints, target orders, and what each loader loaded.

    One file, `lean_ctx_data_dir()/lean-herdr/lean-herdr.db`, and `path()` is the only
    resolution of it (spec 3). lean-herdr writes into neither opencode.db nor lean-ctx's own
    stores (spec 1.2 D13).

    Stdlib and `orderlog` only: `llm.py` imports this module on the commit path, and
    `import lean_herdr.providers.store` pulls nothing else of the package (spec 1.3).

    Every access opens a short connection. The write functions open NO transaction of their
    own -- the caller brackets them with `transaction()`, so a row and the file written
    beside it land together or not at all. Every `sqlite3.Error` leaves as a `StoreError`.
    A schema newer than this code makes the file unusable: every reader takes its fallback.
    """

    from __future__ import annotations

    import contextlib
    import json
    import os
    import sqlite3
    from collections.abc import Iterator, Mapping, Sequence
    from pathlib import Path
    from typing import Any

    from lean_herdr.orderlog import lean_ctx_data_dir

    SCHEMA_VERSION = 1
    DB_NAME = "lean-herdr.db"

    #: How long a writer waits for another one (spec 3).
    WRITER_BUSY_MS = 2000

    #: How long `llm.py` waits: a commit must not stall on the store (spec 3, measurement 3).
    LLM_BUSY_MS = 200

    #: Parts C and D in one version -- v1.0 was never shipped (spec 3, 7.1). All REAL
    #: timestamps are epoch seconds UTC; `ingested_until` alone is milliseconds.
    SCHEMA = (
        """CREATE TABLE IF NOT EXISTS endpoint (
          model TEXT NOT NULL, tag TEXT NOT NULL,
          provider_name TEXT, quantization TEXT, status INTEGER,
          prompt REAL, completion REAL, cache_read REAL, cache_write REAL, discount REAL,
          overrides_json TEXT,
          uptime_30m REAL, uptime_1d REAL, throughput_p50 REAL, latency_p50_ms REAL,
          perf_requests INTEGER,
          tools INTEGER NOT NULL, reasoning INTEGER NOT NULL, context_length INTEGER,
          fetched_at REAL NOT NULL,
          PRIMARY KEY (model, tag)
        )""",
        """CREATE TABLE IF NOT EXISTS consumer_provider (
          consumer TEXT NOT NULL,
          model TEXT NOT NULL,
          top_tag TEXT NOT NULL,
          provider_json TEXT NOT NULL,
          mix_json TEXT NOT NULL,
          predicted_price REAL NOT NULL,
          written_at REAL NOT NULL,
          PRIMARY KEY (consumer, model)
        )""",
        """CREATE TABLE IF NOT EXISTS price_log (
          model TEXT NOT NULL, tag TEXT NOT NULL,
          first_seen REAL NOT NULL, last_seen REAL NOT NULL,
          prompt REAL, completion REAL, cache_read REAL, cache_write REAL,
          discount REAL, overrides_json TEXT,
          PRIMARY KEY (model, tag, first_seen)
        )""",
        """CREATE TABLE IF NOT EXISTS load_log (
          loader TEXT NOT NULL,
          role TEXT,
          model TEXT NOT NULL,
          top_tag TEXT,
          loaded_at REAL NOT NULL,
          ended_at REAL,
          PRIMARY KEY (loader, loaded_at)
        )""",
        """CREATE TABLE IF NOT EXISTS session_bind (
          session_id TEXT PRIMARY KEY,
          agent TEXT NOT NULL,
          bound_at REAL NOT NULL,
          ingested_until INTEGER NOT NULL DEFAULT 0
        )""",
        """CREATE TABLE IF NOT EXISTS request_obs (
          source TEXT NOT NULL,
          ref TEXT NOT NULL,
          loader TEXT NOT NULL,
          model TEXT NOT NULL,
          tag TEXT,
          provider_name TEXT,
          at REAL NOT NULL,
          input INTEGER, cache_read INTEGER, cache_write INTEGER, output INTEGER,
          tps REAL,
          predicted_cost REAL,
          actual_cost REAL,
          PRIMARY KEY (source, ref)
        )""",
        """CREATE TABLE IF NOT EXISTS activity_day (
          date TEXT NOT NULL, model TEXT NOT NULL, provider_name TEXT NOT NULL,
          requests INTEGER, usage REAL, fetched_at REAL NOT NULL,
          PRIMARY KEY (date, model, provider_name)
        )""",
    )

    #: An endpoint row besides `model` and `fetched_at`, in table order.
    ENDPOINT_COLUMNS = (
        "tag",
        "provider_name",
        "quantization",
        "status",
        "prompt",
        "completion",
        "cache_read",
        "cache_write",
        "discount",
        "overrides_json",
        "uptime_30m",
        "uptime_1d",
        "throughput_p50",
        "latency_p50_ms",
        "perf_requests",
        "tools",
        "reasoning",
        "context_length",
    )

    CONSUMER_COLUMNS = (
        "consumer",
        "model",
        "top_tag",
        "provider_json",
        "mix_json",
        "predicted_price",
        "written_at",
    )

    #: The SQLite header: magic, and `user_version` at bytes 60-63, big-endian.
    _MAGIC = b"SQLite format 3\x00"


    class StoreError(Exception):
        """The store cannot be used: unreadable, unwritable or broken."""


    class StoreBusy(StoreError):
        """Another writer held the file past the busy timeout."""


    class StoreVersion(StoreError):
        """The file carries a schema newer than this code knows."""


    def path() -> Path:
        """The one resolution of the database file (spec 3)."""
        return lean_ctx_data_dir() / "lean-herdr" / DB_NAME


    def _error(exc: sqlite3.Error) -> StoreError:
        text = str(exc)
        return StoreBusy(text) if "locked" in text or "busy" in text else StoreError(text)


    @contextlib.contextmanager
    def _guard() -> Iterator[None]:
        try:
            yield
        except sqlite3.Error as exc:
            raise _error(exc) from exc


    @contextlib.contextmanager
    def transaction(con: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
        """BEGIN IMMEDIATE ... COMMIT, ROLLBACK on any raise; busy past the timeout: StoreBusy."""
        with _guard():
            con.execute("BEGIN IMMEDIATE")
        try:
            yield con
        except BaseException:
            with contextlib.suppress(sqlite3.Error):
                con.execute("ROLLBACK")
            raise
        try:
            con.execute("COMMIT")
        except sqlite3.Error as exc:
            with contextlib.suppress(sqlite3.Error):
                con.execute("ROLLBACK")
            raise _error(exc) from exc


    def connect(*, busy_ms: int = WRITER_BUSY_MS) -> sqlite3.Connection:
        """A short connection; the directory, the file and the whole schema on first use.

        A directory this creates is 0700 (spec 3). The file is created 0600 BEFORE sqlite
        opens it, so it never exists with wider rights; the `-wal` and `-shm` files sqlite
        adds take its mode.
        """
        target = path()
        try:
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            os.close(os.open(target, os.O_CREAT | os.O_WRONLY, 0o600))
        except OSError as exc:
            raise StoreError(f"{target}: {exc}") from exc
        with _guard():
            con = sqlite3.connect(target, timeout=busy_ms / 1000, isolation_level=None)
        try:
            with _guard():
                con.row_factory = sqlite3.Row
                con.execute(f"PRAGMA busy_timeout = {int(busy_ms)}")
                version = con.execute("PRAGMA user_version").fetchone()[0]
                if version > SCHEMA_VERSION:
                    raise StoreVersion(
                        f"{target} has schema version {version}, this lean-herdr knows {SCHEMA_VERSION}"
                    )
                if version < SCHEMA_VERSION:
                    con.execute("PRAGMA journal_mode = WAL")
                    with transaction(con):
                        for statement in SCHEMA:
                            con.execute(statement)
                        con.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        except BaseException:
            con.close()
            raise
        return con


    def _rows(cursor: sqlite3.Cursor) -> list[dict[str, Any]]:
        return [dict(row) for row in cursor.fetchall()]


    def replace_endpoints(
        con: sqlite3.Connection, model: str, rows: Sequence[Mapping[str, Any]], *, fetched_at: float
    ) -> None:
        """Every endpoint row of `model` replaced by `rows` -- inside the caller's transaction."""
        columns = ("model", *ENDPOINT_COLUMNS, "fetched_at")
        marks = ", ".join("?" for _ in columns)
        with _guard():
            con.execute("DELETE FROM endpoint WHERE model = ?", (model,))
            con.executemany(
                f"INSERT INTO endpoint ({', '.join(columns)}) VALUES ({marks})",
                [(model, *(row.get(key) for key in ENDPOINT_COLUMNS), fetched_at) for row in rows],
            )


    def endpoints(con: sqlite3.Connection, model: str) -> list[dict[str, Any]]:
        with _guard():
            return _rows(con.execute("SELECT * FROM endpoint WHERE model = ? ORDER BY tag", (model,)))


    def last_fetch(con: sqlite3.Connection, model: str) -> float | None:
        """When `model`'s endpoints were fetched last -- None when never."""
        with _guard():
            value = con.execute(
                "SELECT MAX(fetched_at) FROM endpoint WHERE model = ?", (model,)
            ).fetchone()[0]
        return None if value is None else float(value)


    def consumer_row(con: sqlite3.Connection, consumer: str, model: str) -> dict[str, Any] | None:
        """The target order of (consumer, model) -- None when none was ever written."""
        with _guard():
            row = con.execute(
                "SELECT * FROM consumer_provider WHERE consumer = ? AND model = ?", (consumer, model)
            ).fetchone()
        return None if row is None else dict(row)


    def consumer_rows(con: sqlite3.Connection, consumer: str) -> list[dict[str, Any]]:
        """Every model's target order of one consumer -- what `<role>.json` is written from."""
        with _guard():
            return _rows(
                con.execute(
                    "SELECT * FROM consumer_provider WHERE consumer = ? ORDER BY model", (consumer,)
                )
            )


    def upsert_consumer(con: sqlite3.Connection, row: Mapping[str, Any]) -> None:
        """Write one target order; the consumer's rows for other models stay (spec 3)."""
        marks = ", ".join("?" for _ in CONSUMER_COLUMNS)
        updates = ", ".join(f"{key} = excluded.{key}" for key in CONSUMER_COLUMNS[2:])
        with _guard():
            con.execute(
                f"INSERT INTO consumer_provider ({', '.join(CONSUMER_COLUMNS)}) VALUES ({marks}) "
                f"ON CONFLICT (consumer, model) DO UPDATE SET {updates}",
                tuple(row[key] for key in CONSUMER_COLUMNS),
            )


    def open_load(
        con: sqlite3.Connection,
        loader: str,
        role: str | None,
        model: str,
        top_tag: str | None,
        *,
        at: float,
    ) -> None:
        """Close the loader's open row at `at` and open a new one: what it has loaded now (spec 7.1)."""
        with _guard():
            con.execute(
                "UPDATE load_log SET ended_at = ? WHERE loader = ? AND ended_at IS NULL", (at, loader)
            )
            con.execute(
                "INSERT OR REPLACE INTO load_log (loader, role, model, top_tag, loaded_at, ended_at) "
                "VALUES (?, ?, ?, ?, ?, NULL)",
                (loader, role, model, top_tag, at),
            )


    def current_load(con: sqlite3.Connection, loader: str) -> dict[str, Any] | None:
        """The loader's open row -- None when it never loaded anything."""
        with _guard():
            row = con.execute(
                "SELECT * FROM load_log WHERE loader = ? AND ended_at IS NULL "
                "ORDER BY loaded_at DESC LIMIT 1",
                (loader,),
            ).fetchone()
        return None if row is None else dict(row)


    def open_loads(con: sqlite3.Connection, role: str, model: str) -> list[dict[str, Any]]:
        """The open rows of every agent of `role` that loaded `model` (`providers check`)."""
        with _guard():
            return _rows(
                con.execute(
                    "SELECT * FROM load_log WHERE role = ? AND model = ? AND ended_at IS NULL "
                    "ORDER BY loader",
                    (role, model),
                )
            )


    def stored_version() -> int | None:
        """`user_version` straight out of the file header -- None without a file or a header.

        Read as bytes, not through sqlite: `workspace check` writes nothing, and opening a WAL
        database may create its `-shm` file.
        """
        try:
            with path().open("rb") as handle:
                head = handle.read(100)
        except OSError:
            return None
        if len(head) < 100 or not head.startswith(_MAGIC):
            return None
        return int.from_bytes(head[60:64], "big")


    def read_provider(consumer: str, model: str) -> dict[str, Any] | None:
        """The `provider` object for `llm.py` -- or None, and never a raise (spec 3, 6.5).

        `mode=rw` WITHOUT `c`: the commit path never creates the file. A missing, locked,
        broken or foreign-version file, or a row that is no JSON object, is None: the
        request goes out without `provider`, as it did before this module existed.
        """
        try:
            con = sqlite3.connect(
                f"{path().absolute().as_uri()}?mode=rw", uri=True, timeout=LLM_BUSY_MS / 1000
            )
        except Exception:  # noqa: BLE001 -- the commit path never raises
            return None
        try:
            con.execute(f"PRAGMA busy_timeout = {LLM_BUSY_MS}")
            if con.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
                return None
            row = con.execute(
                "SELECT provider_json FROM consumer_provider WHERE consumer = ? AND model = ?",
                (consumer, model),
            ).fetchone()
            provider = None if row is None else json.loads(row[0])
        except Exception:  # noqa: BLE001 -- the commit path never raises
            return None
        finally:
            con.close()
        return provider if isinstance(provider, dict) else None

Run: `uv run pytest -q tests/providers` — Expected: PASS.

### Schritt 4 — Mess-Task 2: Importkosten von `providers/store.py`

Die Datei `/tmp/lh-import-store.py` anlegen (eine vorhandene überschreiben) — ein Skript statt Heredoc
oder `python -c`, die die Shell-Allowlist nicht durchlässt; Inhalt wörtlich:

    import os
    import sys

    sys.path.insert(0, os.getcwd())

    import lean_herdr.providers.store  # noqa: E402, F401

Run (im Wurzelverzeichnis dieses Repositorys):
`/usr/bin/python3 -X importtime /tmp/lh-import-store.py 2>&1 | grep -E '\| +(sqlite3|lean_herdr\.providers\.store|lean_herdr\.orderlog)$'`

Expected: drei Zeilen (`_sqlite3` trifft das Muster nicht); die kumulierte Zeit (`cumulative`, µs) von `lean_herdr.providers.store`,
`sqlite3` und `lean_herdr.orderlog` im Bericht nennen. `sqlite3` lag in §2.3 bei 14,4 ms. Kein Schwellwert:
`llm.py` zahlt sie nur im Aufruf und nur, wenn es den Store fragt (Task 11).

### Schritt 5 — Messen, prüfen, committen

@call loc("providers/store")
@call verify(lean_herdr/providers tests/providers)
@call py_gate(lean_herdr/providers tests/providers)
@call commit("lean_herdr/providers tests/providers", "feat(providers): add lean-herdr.db with the whole schema, short connections and a never-raising reader for llm")
@call remember_decision("lean-herdr providers store: write functions open no transaction, callers bracket them with store.transaction(con); every sqlite3.Error leaves as StoreError/StoreBusy/StoreVersion; read_provider opens mode=rw without c, 200 ms, and never raises; stored_version reads user_version from the file header without sqlite.")
@phase-end

@phase "task-4"
## Task 4: `providers/pricing.py` — geltende Preise, Kosten, Mischpreis

**Files:** Create `lean_herdr/providers/pricing.py`, `tests/providers/test_pricing.py`.

**Consumes:** Task 1 (Regel aus Mess-Task 7); Task 2 (`ProvidersSettings`, nur als Typ); Spec §6.3 Schritte 4–5,
§2.4 (`pricing.overrides`: Bedingungen und Preise stehen flach im selben Eintrag, z. B.
`{"min_prompt_tokens": 32000, "prompt": "0.000001755", "completion": "0.000008775"}` — live abgefragt).

**Interfaces — Produces** (Index „Übergabe C → D“, dazu):
- `Request` (frozen dataclass `at, input, cache_read, cache_write, output`) mit den Properties
  `prompt_tokens` und `tokens`
- `PRICE_KEYS = ("prompt", "completion", "cache_read", "cache_write")`, `OPENROUTER_PRICE_KEYS`,
  `CONDITION_KEYS`, `DAYS`
- `as_price(value: Any) -> float | None` — ein Preis aus OpenRouters Text, negativ oder unlesbar: None
- `prices_at(endpoint, req) -> tuple[dict[str, float | None], bool]`
- `request_cost(prices, req) -> float | None` (in $), `mix_price(endpoint, requests) -> tuple[float | None, bool]`
  (in $/M), `default_request(cfg, *, llm, at) -> Request`
- `ceiling(endpoint) -> tuple[float | None, float | None]` — höchster Prompt- und Completion-Preis aus Basis
  und allen Overrides, in $ je Token (für `max_price`, §6.3 Schritt 7)

### Schritt 1 — Tests zuerst

`tests/providers/test_pricing.py`:

    """Which price holds for one request, what it costs, and the blended price of many (spec 6.3)."""

    import json
    from datetime import UTC, datetime

    import pytest

    from lean_herdr.providers.pricing import (
        Request,
        as_price,
        ceiling,
        default_request,
        mix_price,
        prices_at,
        request_cost,
    )
    from lean_herdr.settings import ProvidersSettings
    from tests.providers.helpers import endpoint_row

    #: qwen/qwen3-coder at alibaba/opensource, measured 2026-09-15 (spec 2.4): base 0.975/4.875 $/M,
    #: above 32 000 prompt tokens 1.755/8.775, above 128 000 2.925/14.625.
    ALIBABA_2026_09_15 = endpoint_row(
        "alibaba/opensource",
        quantization="unknown",
        prompt=0.000000975,
        completion=0.000004875,
        overrides_json=json.dumps(
            [
                {"min_prompt_tokens": 32000, "prompt": "0.000001755", "completion": "0.000008775"},
                {"min_prompt_tokens": 128000, "prompt": "0.000002925", "completion": "0.000014625"},
            ]
        ),
    )


    def at(day: int, hour: int, minute: int = 0) -> float:
        """Epoch seconds of 2026-09-<day> hh:mm UTC. The 19th is a Saturday, the 21st a Monday."""
        return datetime(2026, 9, day, hour, minute, tzinfo=UTC).timestamp()


    def test_the_calendar_the_tests_rely_on():
        assert datetime(2026, 9, 19, tzinfo=UTC).strftime("%A") == "Saturday"
        assert datetime(2026, 9, 21, tzinfo=UTC).strftime("%A") == "Monday"


    def req(prompt: int = 1000, output: int = 100, when: float | None = None, **rest) -> Request:
        return Request(
            at=at(21, 12) if when is None else when,
            input=prompt,
            cache_read=rest.get("cache_read", 0),
            cache_write=rest.get("cache_write", 0),
            output=output,
        )


    def with_overrides(*entries: dict, **base) -> dict:
        return endpoint_row("p/fp8", overrides_json=json.dumps(list(entries)), **base)


    @pytest.mark.parametrize(
        ("prompt", "expected"),
        [(32000, (0.975e-6, 4.875e-6)), (32001, (1.755e-6, 8.775e-6)), (128001, (2.925e-6, 14.625e-6))],
        ids=["at-the-threshold-still-base", "just-above", "above-both-the-later-wins"],
    )
    def test_min_prompt_tokens_counts_only_when_strictly_above(prompt, expected):
        prices, unknown = prices_at(ALIBABA_2026_09_15, req(prompt=prompt))
        assert (prices["prompt"], prices["completion"]) == pytest.approx(expected)
        assert unknown is False


    def test_cached_prompt_tokens_count_towards_the_threshold():
        prices, _ = prices_at(ALIBABA_2026_09_15, req(prompt=100, cache_read=40000))
        assert prices["prompt"] == pytest.approx(1.755e-6)


    @pytest.mark.parametrize(
        ("when", "applies"),
        [(at(21, 9, 0), True), (at(21, 16, 59), True), (at(21, 17, 0), False), (at(21, 8, 59), False)],
        ids=["start-included", "last-minute", "end-excluded", "before"],
    )
    def test_a_utc_window_is_half_open(when, applies):
        endpoint = with_overrides({"utc_start": "0900", "utc_end": "1700", "prompt": "0.00000005"})
        prices, _ = prices_at(endpoint, req(when=when))
        assert prices["prompt"] == pytest.approx(5e-8 if applies else 1e-7)


    @pytest.mark.parametrize(
        ("when", "applies"),
        [(at(21, 23, 0), True), (at(22, 5, 59), True), (at(22, 6, 0), False), (at(21, 21, 59), False)],
        ids=["late-evening", "early-morning", "end-excluded", "before-start"],
    )
    def test_a_utc_window_may_run_over_midnight(when, applies):
        endpoint = with_overrides({"utc_start": "2200", "utc_end": "0600", "prompt": "0.00000005"})
        prices, _ = prices_at(endpoint, req(when=when))
        assert prices["prompt"] == pytest.approx(5e-8 if applies else 1e-7)


    def test_utc_days_without_a_window():
        endpoint = with_overrides({"utc_days": ["saturday", "sunday"], "prompt": "0.00000005"})
        assert prices_at(endpoint, req(when=at(19, 12)))[0]["prompt"] == pytest.approx(5e-8)
        assert prices_at(endpoint, req(when=at(21, 12)))[0]["prompt"] == pytest.approx(1e-7)


    def test_utc_days_with_a_window_take_the_day_of_the_request():
        """Monday 23:00 is inside; Tuesday 01:00 is the same night but a Tuesday."""
        endpoint = with_overrides(
            {"utc_days": ["monday"], "utc_start": "2200", "utc_end": "0600", "prompt": "0.00000005"}
        )
        assert prices_at(endpoint, req(when=at(21, 23)))[0]["prompt"] == pytest.approx(5e-8)
        assert prices_at(endpoint, req(when=at(22, 1)))[0]["prompt"] == pytest.approx(1e-7)


    def test_later_entries_win_per_key_and_missing_keys_inherit():
        endpoint = with_overrides(
            {"min_prompt_tokens": 0, "prompt": "0.000001", "completion": "0.000002"},
            {"min_prompt_tokens": 0, "prompt": "0.000003"},
            cache_read=5e-8,
        )
        prices, _ = prices_at(endpoint, req())
        assert prices["prompt"] == pytest.approx(3e-6)
        assert prices["completion"] == pytest.approx(2e-6)
        assert prices["cache_read"] == pytest.approx(5e-8)


    @pytest.mark.parametrize(
        "entry",
        [
            {"min_prompt_tokens": 0, "gpu_region": "eu", "prompt": "0.000009"},
            {"utc_start": "2500", "prompt": "0.000009"},
            {"utc_days": "monday", "prompt": "0.000009"},
            {"min_prompt_tokens": "many", "prompt": "0.000009"},
        ],
        ids=["unknown-condition", "bad-hour", "days-not-a-list", "threshold-not-a-number"],
    )
    def test_an_entry_with_a_condition_nobody_can_read_does_not_count(entry):
        prices, unknown = prices_at(with_overrides(entry), req())
        assert prices["prompt"] == pytest.approx(1e-7)
        assert unknown is True


    def test_price_keys_nobody_pays_neither_count_nor_make_an_entry_unknown():
        endpoint = with_overrides({"min_prompt_tokens": 0, "request": "0.01", "prompt": "0.000002"})
        prices, unknown = prices_at(endpoint, req())
        assert prices["prompt"] == pytest.approx(2e-6)
        assert unknown is False


    def test_a_missing_cache_price_costs_the_prompt_price():
        prices = {"prompt": 1e-6, "completion": 2e-6, "cache_read": None, "cache_write": 4e-6}
        cost = request_cost(prices, req(prompt=100, output=10, cache_read=1000, cache_write=50))
        assert cost == pytest.approx(100 * 1e-6 + 1000 * 1e-6 + 50 * 4e-6 + 10 * 2e-6)


    def test_without_a_prompt_or_completion_price_there_is_no_cost():
        assert request_cost({"prompt": None, "completion": 1e-6}, req()) is None
        assert request_cost({"prompt": 1e-6, "completion": None}, req()) is None


    def test_the_mix_price_is_the_sum_of_costs_over_the_sum_of_tokens_in_dollars_per_million():
        requests = [req(prompt=20000, output=1000), req(prompt=40000, output=1000)]
        price, unknown = mix_price(ALIBABA_2026_09_15, requests)
        base = 20000 * 0.975e-6 + 1000 * 4.875e-6
        above = 40000 * 1.755e-6 + 1000 * 8.775e-6
        assert price == pytest.approx((base + above) / 62000 * 1_000_000)
        assert unknown is False


    def test_no_tokens_or_no_price_is_no_mix_price():
        assert mix_price(ALIBABA_2026_09_15, [])[0] is None
        assert mix_price(ALIBABA_2026_09_15, [req(prompt=0, output=0)])[0] is None
        assert mix_price(endpoint_row("p/fp8", prompt=None), [req()])[0] is None


    def test_the_default_request_of_a_role_splits_the_prompt_by_the_shares():
        request = default_request(ProvidersSettings(), llm=False, at=5.0)
        assert request == Request(at=5.0, input=6061, cache_read=13939, cache_write=0, output=202)


    def test_the_default_request_of_an_llm_model_is_input_and_output_only():
        request = default_request(ProvidersSettings(), llm=True, at=5.0)
        assert request == Request(at=5.0, input=20000, cache_read=0, cache_write=0, output=619)


    def test_the_ceiling_takes_every_override_price_into_account():
        prompt, completion = ceiling(ALIBABA_2026_09_15)
        assert (prompt, completion) == pytest.approx((2.925e-6, 14.625e-6))
        assert ceiling(endpoint_row("p/fp8")) == pytest.approx((1e-7, 2e-7))


    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("0.000001", 1e-6),
            (0, 0.0),
            (2e-7, 2e-7),
            ("-1", None),
            (None, None),
            (True, None),
            ("x", None),
        ],
    )
    def test_as_price_reads_openrouters_text(raw, expected):
        assert as_price(raw) == (expected if expected is None else pytest.approx(expected))

Run: `uv run pytest -q tests/providers/test_pricing.py` — Expected: FAIL (`ModuleNotFoundError`).

### Schritt 2 — `lean_herdr/providers/pricing.py`

    """Which price holds for one request, what it costs, and the blended price of many -- no I/O.

    `rank` ranks by it (spec 6.3 step 5) and part D predicts a request's cost with it (spec 7.2).
    Prices come as the `endpoint` table stores them: dollars per TOKEN, already discounted --
    OpenRouter's `pricing` carries the discount applied (spec 2.1). The prices inside
    `overrides` count as discounted too (spec 10, measurement 7). Blended prices are dollars
    per MILLION tokens. Stdlib only (spec 1.3).
    """

    from __future__ import annotations

    import json
    from collections.abc import Mapping, Sequence
    from dataclasses import dataclass
    from datetime import UTC, datetime
    from typing import TYPE_CHECKING, Any

    if TYPE_CHECKING:
        from lean_herdr.settings import ProvidersSettings

    PRICE_KEYS = ("prompt", "completion", "cache_read", "cache_write")

    #: OpenRouter's names, in `pricing` and in every `overrides` entry -> ours.
    OPENROUTER_PRICE_KEYS = {
        "prompt": "prompt",
        "completion": "completion",
        "input_cache_read": "cache_read",
        "input_cache_write": "cache_write",
    }

    #: The conditions an override may carry (spec 2.4). Any other key that is no price
    #: makes the entry unreadable, and it does not count (`unknown_override`).
    CONDITION_KEYS = ("min_prompt_tokens", "utc_start", "utc_end", "utc_days")

    #: Prices an override may carry that no request of ours pays: they neither count nor
    #: make the entry unknown. `input_cache_write_1h` opencode does not tell apart (spec 12).
    OTHER_PRICE_KEYS = frozenset(
        {
            "input_cache_write_1h",
            "request",
            "image",
            "image_output",
            "audio",
            "input_audio_cache",
            "web_search",
            "internal_reasoning",
            "discount",
        }
    )

    #: `utc_days` spells the UTC weekday in English, lower case, Monday first (OpenAPI).
    DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


    @dataclass(frozen=True)
    class Request:
        """One request as the price sees it. `output` is output plus reasoning."""

        at: float
        input: int
        cache_read: int
        cache_write: int
        output: int

        @property
        def prompt_tokens(self) -> int:
            return self.input + self.cache_read + self.cache_write

        @property
        def tokens(self) -> int:
            return self.prompt_tokens + self.output


    def as_price(value: Any) -> float | None:
        """OpenRouter's price text (`"0.00000029"`) as a float; negative or unreadable: None."""
        if isinstance(value, bool) or value is None:
            return None
        try:
            price = float(value)
        except TypeError, ValueError:
            return None
        return price if price >= 0 else None


    def _minutes(value: Any) -> int | None:
        """`"HHMM"` (or the same digits as a number) -> minutes after midnight; `2400` ends the day."""
        if isinstance(value, bool):
            return None
        text = f"{value:04d}" if isinstance(value, int) else str(value)
        if len(text) != 4 or not text.isdigit():
            return None
        hours, minutes = int(text[:2]), int(text[2:])
        if minutes > 59 or hours > 24 or (hours == 24 and minutes):
            return None
        return hours * 60 + minutes


    def _applies(entry: Mapping[str, Any], req: Request) -> bool | None:
        """Whether every condition of `entry` holds for `req`; None when one cannot be read."""
        known = {*CONDITION_KEYS, *OPENROUTER_PRICE_KEYS, *OTHER_PRICE_KEYS}
        if any(key not in known for key in entry):
            return None
        when = datetime.fromtimestamp(req.at, UTC)
        holds = True
        if "min_prompt_tokens" in entry:
            floor = entry["min_prompt_tokens"]
            if isinstance(floor, bool) or not isinstance(floor, (int, float)):
                return None
            holds = holds and req.prompt_tokens > floor
        if "utc_start" in entry or "utc_end" in entry:
            start = _minutes(entry.get("utc_start", "0000"))
            end = _minutes(entry.get("utc_end", "2400"))
            if start is None or end is None:
                return None
            minute = when.hour * 60 + when.minute
            inside = start <= minute < end if start <= end else (minute >= start or minute < end)
            holds = holds and inside
        if "utc_days" in entry:
            days = entry["utc_days"]
            if not isinstance(days, list) or not all(isinstance(day, str) for day in days):
                return None
            holds = holds and DAYS[when.weekday()] in {day.lower() for day in days}
        return holds


    def _overrides(endpoint: Mapping[str, Any]) -> list[Mapping[str, Any]]:
        raw = endpoint.get("overrides_json")
        if not raw:
            return []
        try:
            entries = json.loads(raw)
        except TypeError, ValueError:
            return []
        return [e for e in entries if isinstance(e, dict)] if isinstance(entries, list) else []


    def _override_price(
        endpoint: Mapping[str, Any], entry: Mapping[str, Any], key: str
    ) -> float | None:
        """One price out of an override entry, already discounted like the base (measurement 7).

        The one place that reads an override's price: `prices_at` and `ceiling` must agree, or
        `max_price` and the blended price would disagree about the same endpoint.
        """
        return as_price(entry.get(key))


    def prices_at(endpoint: Mapping[str, Any], req: Request) -> tuple[dict[str, float | None], bool]:
        """The prices that hold for `req`: the base, then every applying override in order.

        Later entries win per price key, keys an entry lacks keep what held before. The bool
        says an entry was skipped because a condition could not be read.
        """
        prices = {key: as_price(endpoint.get(key)) for key in PRICE_KEYS}
        unknown = False
        for entry in _overrides(endpoint):
            verdict = _applies(entry, req)
            if verdict is None:
                unknown = True
                continue
            if not verdict:
                continue
            for theirs, ours in OPENROUTER_PRICE_KEYS.items():
                price = _override_price(endpoint, entry, theirs)
                if price is not None:
                    prices[ours] = price
        return prices, unknown


    def request_cost(prices: Mapping[str, float | None], req: Request) -> float | None:
        """Dollars for `req`; a missing cache price costs the prompt price (spec 6.3 step 5)."""
        prompt, completion = prices.get("prompt"), prices.get("completion")
        if prompt is None or completion is None:
            return None
        cache_read = prices.get("cache_read")
        cache_write = prices.get("cache_write")
        return (
            req.input * prompt
            + req.cache_read * (prompt if cache_read is None else cache_read)
            + req.cache_write * (prompt if cache_write is None else cache_write)
            + req.output * completion
        )


    def mix_price(
        endpoint: Mapping[str, Any], requests: Sequence[Request]
    ) -> tuple[float | None, bool]:
        """Sum of the costs over the sum of the tokens, in dollars per million tokens."""
        cost = 0.0
        tokens = 0
        unknown = False
        for req in requests:
            prices, odd = prices_at(endpoint, req)
            unknown = unknown or odd
            one = request_cost(prices, req)
            if one is None:
                return None, unknown
            cost += one
            tokens += req.tokens
        if tokens <= 0:
            return None, unknown
        return cost / tokens * 1_000_000, unknown


    def default_request(cfg: ProvidersSettings, *, llm: bool, at: float) -> Request:
        """The one request that stands in when nothing was observed (spec 6.3 step 4)."""
        prompt = cfg.default_prompt_tokens
        if llm:
            output = round(prompt * cfg.llm_mix_output / cfg.llm_mix_input)
            return Request(at=at, input=prompt, cache_read=0, cache_write=0, output=output)
        shares = cfg.mix_input + cfg.mix_cache_read + cfg.mix_cache_write
        cache_read = round(prompt * cfg.mix_cache_read / shares)
        cache_write = round(prompt * cfg.mix_cache_write / shares)
        return Request(
            at=at,
            input=prompt - cache_read - cache_write,
            cache_read=cache_read,
            cache_write=cache_write,
            output=round(prompt * cfg.mix_output / shares),
        )


    def ceiling(endpoint: Mapping[str, Any]) -> tuple[float | None, float | None]:
        """The dearest prompt and completion price, base and every override (spec 6.3 step 7)."""
        found: dict[str, list[float]] = {"prompt": [], "completion": []}
        for key, prices in found.items():
            base = as_price(endpoint.get(key))
            if base is not None:
                prices.append(base)
            for entry in _overrides(endpoint):
                price = _override_price(endpoint, entry, key)
                if price is not None:
                    prices.append(price)
        return (
            max(found["prompt"]) if found["prompt"] else None,
            max(found["completion"]) if found["completion"] else None,
        )

### Schritt 3 — die Regel aus Mess-Task 7

@call recall_context("lean-herdr providers plan C, task 1: M7 override prices discounted")

Hat Task 1 festgehalten, dass Override-Preise **Listenpreise** sind (`usage.cost` = Override × (1 − `discount`)):
im Rumpf von `_override_price` die Zeile `return as_price(entry.get(key))` ersetzen durch

        price = as_price(entry.get(key))
        discount = as_price(endpoint.get("discount")) or 0.0
        return None if price is None else price * (1 - discount)

Damit ändern `prices_at` und `ceiling` sich gemeinsam — `max_price` und der Mischpreis bleiben sich einig.
Im Docstring von `_override_price` `already discounted like the base` durch `a list price, discounted here`
ersetzen, im Modul-Docstring den Satz „The prices inside `overrides` count as discounted too“ durch „The prices
inside `overrides` are list prices and get the endpoint's `discount` here“. `ALIBABA_2026_09_15` trägt
`discount=0.0`; dort ändert sich nichts. Diesen Test ergänzen:

    def test_override_prices_get_the_endpoints_discount_in_the_price_and_the_ceiling():
        endpoint = with_overrides({"min_prompt_tokens": 0, "prompt": "0.000002"}, discount=0.25)
        assert prices_at(endpoint, req())[0]["prompt"] == pytest.approx(1.5e-6)
        assert ceiling(endpoint)[0] == pytest.approx(1.5e-6)

Sonst (bereits rabattiert, oder kein Endpoint mit beidem gefunden) bleibt der Code wie in Schritt 2.

Run: `uv run pytest -q tests/providers/test_pricing.py` — Expected: PASS.

### Schritt 4 — Messen, prüfen, committen

@call loc("providers/pricing")
@call verify(lean_herdr/providers/pricing.py tests/providers/test_pricing.py)
@call py_gate(lean_herdr/providers/pricing.py tests/providers/test_pricing.py)
@call commit("lean_herdr/providers/pricing.py tests/providers/test_pricing.py", "feat(providers): price a request with its overrides and blend many into one price per million tokens")
@phase-end

@phase "task-5"
## Task 5: `providers/observe.py` (Teil C) — Requests aus `opencode.db`, neutrale Kennzahlen

**Files:** Create `lean_herdr/providers/observe.py`, `tests/providers/opencode_db.py`,
`tests/providers/test_observe.py`.

**Consumes:** Task 4 (`Request`); `export.OPENCODE_DB` (`lean_herdr/export.py:19`); Spec §6.2, §6.3 Schritt 4,
§7.3 (Wirkung auf die Rangregel). Die Form von `opencode.db` gilt für opencode 2.0 (Spec §2.6 v1.4,
gemessen 2026-09-19 mit opencode 2.0.8; die Tabellen `session`, `message` und `part` von 1.x schreibt 2.0
nicht mehr): `session_v2(id, directory, agent, model, time_created, time_updated, …)` mit `model` =
`{"id": "<slug>", "providerID": "openrouter"}`, teils mit `"variant"`; `session_message(id, session_id, type,
seq, time_created, time_updated, data)` mit dem Index `(session_id, seq)` UNIQUE und `type` ∈ `user`,
`assistant`, `idle`, `synthetic`. Ein `assistant`-Eintrag ist ein Schritt und damit ein Request: `data` trägt
`time` `{"created", "completed"}` (`created` = Spalte `time_created`, der Beginn des Schritts), `tokens`
`{"input", "output", "reasoning", "cache": {"read", "write"}}` und `cost`, und `input` zählt die Cache-Tokens
**nicht** mit (§2.4). Ein laufender Schritt hat noch kein `time.completed` und kein `tokens`; ein
gescheiterter kann ohne verwertbares `tokens` enden — beide zählen nicht (Bedingung:
`json_extract(data, '$.time.completed') IS NOT NULL` und `json_extract(data, '$.tokens.input') IS NOT NULL`).
Gelesen wird `mode=ro` ohne `immutable`, damit der WAL mitzählt (wie `export.opencode_messages` seit
Plan AB). Nennt Spec §2.6 für `session_v2` kein `agent`, `model` oder `time_updated`, für `session_message`
kein `session_id`, `type`, `time_created` oder `data`, oder trägt ein `assistant`-Eintrag dort kein
`time.completed` oder kein `tokens` mit diesen Schlüsseln: mit BLOCKED enden.

**Interfaces — Produces** (Index „Übergabe C → D“):
- `Measures` (frozen dataclass, Felder wie im Index; in Teil C immer `Measures()`)
- `opencode_requests(role, model, *, sessions, db_path=None) -> list[Request] | None` — `None` = `no_sessions`
- `llm_requests(con, consumer, model, cfg) -> list[Request]` — Teil C: `[]`
- `measures(con, model, tag, cfg) -> Measures` — Teil C: `Measures()`
- `effective_throughput(m, endpoint, cfg) -> float | None`, `cost_factor(m, cfg) -> float`
- Test-Baukasten `tests/providers/opencode_db.py`: `SCHEMA`, `Step`, `Session`,
  `make_opencode_db(path, sessions) -> Path` (Plan D benutzt ihn weiter; `Step` trägt schon die Zeiten, die
  Plan D für tok/s liest: `reasoning_ms`, `tool_at_ms`, `streamed_ms`, `completed_ms`, dazu `finished`)

### Schritt 1 — der Baukasten

`tests/providers/opencode_db.py`:

    """A fixture opencode.db in the shape opencode 2.0 writes (measured 2026-09-19, opencode 2.0.8).

    Only what lean-herdr reads: `session_v2` (`agent`, `model` as JSON with `id` and `providerID`,
    `time_updated`) and `session_message` (`session_id`, `type`, `seq`, `time_created` in ms, `data`
    as JSON). Each session opens with a `user` entry; each step after it is one `assistant` entry,
    and one request. Its `data` carries `time` {created, completed}, `tokens` {input, output,
    reasoning, cache {read, write}} -- `input` excludes the cached tokens -- and `content`, whose
    reasoning and tool items have a `time` of their own; a text item has none. A step still
    running has neither `time.completed` nor `tokens`.
    """

    from __future__ import annotations

    import json
    import sqlite3
    from dataclasses import dataclass, field
    from pathlib import Path
    from typing import Any

    SCHEMA = (
        (
            "CREATE TABLE session_v2 (id TEXT PRIMARY KEY, directory TEXT NOT NULL, agent TEXT, "
            "model TEXT, time_created INTEGER NOT NULL, time_updated INTEGER NOT NULL)"
        ),
        (
            "CREATE TABLE session_message (id TEXT PRIMARY KEY, session_id TEXT NOT NULL, "
            "type TEXT NOT NULL, seq INTEGER NOT NULL, time_created INTEGER NOT NULL, "
            "time_updated INTEGER NOT NULL, data TEXT NOT NULL)"
        ),
        "CREATE UNIQUE INDEX session_message_session_seq_idx ON session_message (session_id, seq)",
    )


    @dataclass
    class Step:
        """One model step, begun at `at_ms` -- the entry's `time_created` and `time.created`.

        `completed_ms` None is the latest time the step knows: `at_ms`, `streamed_ms`, the
        reasoning's end or `tool_at_ms`. `finished=False` is a step still running: no
        `time.completed`, no `tokens`.
        """

        at_ms: int
        input: int
        output: int
        reasoning: int = 0
        cache_read: int = 0
        cache_write: int = 0
        reasoning_ms: tuple[int, int] | None = None
        tool_at_ms: int | None = None
        streamed_ms: int | None = None
        completed_ms: int | None = None
        finished: bool = True


    @dataclass
    class Session:
        id: str
        agent: str
        model: str
        provider: str = "openrouter"
        updated_ms: int = 0
        steps: list[Step] = field(default_factory=list)


    def _completed_ms(step: Step) -> int:
        if step.completed_ms is not None:
            return step.completed_ms
        known = [step.at_ms]
        if step.streamed_ms is not None:
            known.append(step.streamed_ms)
        if step.reasoning_ms is not None:
            known.append(step.reasoning_ms[1])
        if step.tool_at_ms is not None:
            known.append(step.tool_at_ms)
        return max(known)


    def _assistant(session: Session, step: Step, seq: int) -> dict[str, Any]:
        """The `data` of the `assistant` entry of `step`."""
        completed = _completed_ms(step)
        content: list[dict[str, Any]] = []
        if step.reasoning_ms is not None:
            start, end = step.reasoning_ms
            content.append(
                {
                    "type": "reasoning",
                    "text": "...",
                    "state": {},
                    "time": {"created": start, "completed": end},
                }
            )
        content.append({"type": "text", "text": "..."})
        if step.tool_at_ms is not None:
            tool_time = {"created": step.tool_at_ms}
            if step.finished:
                tool_time["completed"] = completed
            content.append(
                {
                    "type": "tool",
                    "id": f"call_{seq}",
                    "name": "bash",
                    "state": {"status": "completed" if step.finished else "running", "input": {}},
                    "time": tool_time,
                }
            )
        when = {"created": step.at_ms}
        if step.streamed_ms is not None:
            when["streamed"] = step.streamed_ms
        data: dict[str, Any] = {
            "agent": session.agent,
            "model": {"id": session.model, "providerID": session.provider},
            "content": content,
            "time": when,
        }
        if step.finished:
            when["completed"] = completed
            data["tokens"] = {
                "input": step.input,
                "output": step.output,
                "reasoning": step.reasoning,
                "cache": {"read": step.cache_read, "write": step.cache_write},
            }
            data["cost"] = 0.0
            data["finish"] = "stop" if step.tool_at_ms is None else "tool-calls"
        return data


    def make_opencode_db(path: Path, sessions: list[Session]) -> Path:
        con = sqlite3.connect(path)
        for statement in SCHEMA:
            con.execute(statement)
        for session in sessions:
            model = json.dumps({"id": session.model, "providerID": session.provider})
            con.execute(
                "INSERT INTO session_v2 VALUES (?, ?, ?, ?, ?, ?)",
                (session.id, "/repo", session.agent, model, session.updated_ms, session.updated_ms),
            )
            # The prompt at seq 0 is an entry of the session, but no request.
            opened = min((step.at_ms for step in session.steps), default=session.updated_ms)
            entries: list[tuple[str, int, int, dict[str, Any]]] = [
                ("user", opened, opened, {"text": "...", "time": {"created": opened}})
            ]
            for seq, step in enumerate(session.steps, start=1):
                data = _assistant(session, step, seq)
                updated = data["time"].get("completed", step.at_ms)
                entries.append(("assistant", step.at_ms, updated, data))
            for seq, (kind, created, updated, data) in enumerate(entries):
                message = f"{session.id}-msg-{seq}"
                con.execute(
                    "INSERT INTO session_message VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (message, session.id, kind, seq, created, updated, json.dumps(data)),
                )
        con.commit()
        con.close()
        return path

### Schritt 2 — Tests zuerst

`tests/providers/test_observe.py`:

    """Part C of observe: a role's requests out of opencode.db, and neutral measures (spec 6.3, 7.3)."""

    import json
    import sqlite3

    import pytest

    from lean_herdr.providers import observe
    from lean_herdr.providers.observe import Measures
    from lean_herdr.providers.pricing import Request
    from lean_herdr.settings import ProvidersSettings
    from tests.providers.helpers import endpoint_row
    from tests.providers.opencode_db import Session, Step, make_opencode_db

    SLUG = "deepseek/deepseek-v3.2"


    @pytest.fixture
    def db(tmp_path):
        return make_opencode_db(
            tmp_path / "opencode.db",
            [
                Session(
                    "ses_old",
                    "builder",
                    SLUG,
                    updated_ms=1_000,
                    steps=[Step(at_ms=900, input=5, output=5)],
                ),
                Session(
                    "ses_mid",
                    "builder",
                    SLUG,
                    updated_ms=2_000,
                    steps=[Step(at_ms=1_900, input=44, output=317, cache_read=18304)],
                ),
                Session(
                    "ses_new",
                    "builder",
                    SLUG,
                    updated_ms=3_000,
                    steps=[
                        Step(at_ms=2_500, input=9852, output=16, reasoning=131),
                        Step(at_ms=2_900, input=23, output=121, cache_read=18176, cache_write=7),
                    ],
                ),
                Session("ses_rev", "reviewer", SLUG, updated_ms=4_000, steps=[Step(4_000, 1, 1)]),
                Session(
                    "ses_oth", "builder", "z-ai/glm-4.6", updated_ms=5_000, steps=[Step(5_000, 1, 1)]
                ),
                Session(
                    "ses_dir",
                    "builder",
                    SLUG,
                    provider="deepseek",
                    updated_ms=6_000,
                    steps=[Step(6_000, 1, 1)],
                ),
            ],
        )


    def test_a_roles_requests_come_from_its_newest_sessions_with_that_model(db):
        found = observe.opencode_requests("builder", SLUG, sessions=2, db_path=db)
        assert found == [
            Request(at=1.9, input=44, cache_read=18304, cache_write=0, output=317),
            Request(at=2.5, input=9852, cache_read=0, cache_write=0, output=147),
            Request(at=2.9, input=23, cache_read=18176, cache_write=7, output=121),
        ]


    def requests_of(role: str, model: str, db, *, sessions: int = 20) -> list[Request]:
        """The requests found -- the test asserts that opencode.db was readable at all."""
        found = observe.opencode_requests(role, model, sessions=sessions, db_path=db)
        assert found is not None
        return found


    def test_mix_sessions_bounds_how_far_back_it_reads(db):
        assert len(requests_of("builder", SLUG, db, sessions=1)) == 2
        assert len(requests_of("builder", SLUG, db)) == 4


    def test_another_role_model_or_provider_is_not_counted(db):
        assert requests_of("planner", SLUG, db) == []
        assert len(requests_of("reviewer", SLUG, db)) == 1
        assert len(requests_of("builder", "z-ai/glm-4.6", db)) == 1


    def test_a_models_variant_changes_nothing(db):
        """opencode 2.0 may add `variant` to a session's model; slug and provider decide."""
        con = sqlite3.connect(db)
        con.execute("UPDATE session_v2 SET model = json_set(model, '$.variant', 'high')")
        con.commit()
        con.close()
        assert len(requests_of("builder", SLUG, db)) == 4


    def test_only_assistant_entries_are_requests(db):
        """Not even a user entry that carries a finished step's fields is one."""
        con = sqlite3.connect(db)
        con.execute(
            "INSERT INTO session_message SELECT id || '-copy', session_id, 'user', seq + 100, "
            "time_created, time_updated, data FROM session_message WHERE type = 'assistant'"
        )
        con.commit()
        con.close()
        assert len(requests_of("builder", SLUG, db)) == 4


    def test_a_step_still_running_is_no_request(tmp_path):
        db = make_opencode_db(
            tmp_path / "opencode.db",
            [
                Session(
                    "ses_run",
                    "builder",
                    SLUG,
                    updated_ms=1_000,
                    steps=[
                        Step(at_ms=500, input=10, output=20),
                        Step(at_ms=900, input=30, output=40, tool_at_ms=950, finished=False),
                    ],
                )
            ],
        )
        assert requests_of("builder", SLUG, db) == [
            Request(at=0.5, input=10, cache_read=0, cache_write=0, output=20)
        ]


    def test_a_missing_or_foreign_opencode_db_is_no_sessions(tmp_path):
        assert (
            observe.opencode_requests("builder", SLUG, sessions=20, db_path=tmp_path / "no.db") is None
        )
        broken = tmp_path / "broken.db"
        broken.write_bytes(b"not a database " * 20)
        assert observe.opencode_requests("builder", SLUG, sessions=20, db_path=broken) is None
        tableless = tmp_path / "tableless.db"
        con = sqlite3.connect(tableless)
        con.execute("CREATE TABLE session (id TEXT)")
        con.close()
        assert observe.opencode_requests("builder", SLUG, sessions=20, db_path=tableless) is None


    def test_only_a_finished_step_with_tokens_is_a_request(db):
        """No end yet, no tokens, `tokens: {}` or garbage: no request.

        A failed step may end without usable tokens (measured 2026-09-19).
        """
        started = {"time": {"created": 2950}}
        finished = {"time": {"created": 2950, "completed": 2960}}
        con = sqlite3.connect(db)
        for seq, data in enumerate(
            (
                {**started, "tokens": {"input": 5, "output": 5}},
                finished,
                {**finished, "tokens": {}},
                {**finished, "tokens": "many"},
            ),
            start=7,
        ):
            con.execute(
                "INSERT INTO session_message VALUES (?, 'ses_new', 'assistant', ?, 2950, 2960, ?)",
                (f"ses_new-odd-{seq}", seq, json.dumps(data)),
            )
        con.commit()
        con.close()
        assert len(requests_of("builder", SLUG, db, sessions=1)) == 2


    def test_part_c_has_no_observed_llm_requests_and_neutral_measures(data_dir):
        from lean_herdr.providers import store

        con = store.connect()
        assert observe.llm_requests(con, "llm:a/m", "a/m", ProvidersSettings()) == []
        assert observe.measures(con, "a/m", "x/fp8", ProvidersSettings()) == Measures()
        con.close()


    def test_the_effective_throughput_is_openrouters_until_enough_own_samples():
        cfg = ProvidersSettings(min_samples=20)
        endpoint = endpoint_row("x/fp8", throughput_p50=40.0)
        assert observe.effective_throughput(Measures(), endpoint, cfg) == 40.0
        assert observe.effective_throughput(Measures(tps_own=70.0, n_tps=19), endpoint, cfg) == 40.0
        assert observe.effective_throughput(Measures(tps_own=70.0, n_tps=20), endpoint, cfg) == 70.0
        assert (
            observe.effective_throughput(Measures(), endpoint_row("y/fp8", throughput_p50=None), cfg)
            is None
        )


    @pytest.mark.parametrize(
        ("measures", "expected"),
        [
            (Measures(), 1.0),
            (Measures(cost_factor=1.3, n_cost=19), 1.0),
            (Measures(cost_factor=1.3, n_cost=20), 1.3),
            (Measures(cost_factor=3.0, n_cost=20), 2.0),
            (Measures(cost_factor=0.2, n_cost=20), 0.5),
        ],
        ids=["neutral", "too-few", "enough", "capped-above", "capped-below"],
    )
    def test_the_cost_factor_is_one_until_enough_samples_and_capped(measures, expected):
        cfg = ProvidersSettings(min_samples=20, cost_factor_cap=2.0)
        assert observe.cost_factor(measures, cfg) == pytest.approx(expected)

Run: `uv run pytest -q tests/providers/test_observe.py` — Expected: FAIL (`ImportError: cannot import name
'observe' from 'lean_herdr.providers'`).

### Schritt 3 — `lean_herdr/providers/observe.py`

    """What was observed: a role's requests out of opencode.db, and the measures that correct a rank.

    Part C reads opencode.db for a role's token mix (spec 6.3 step 4) and answers NEUTRAL measures --
    cost factor 1, no own tok/s (spec 1.1). Part D fills `measures` and `llm_requests` and adds the
    collection (spec 7). opencode.db is read `mode=ro`, without `immutable` so that the newest steps
    in its WAL count, and never written (spec 1.2 D13).
    """

    from __future__ import annotations

    import json
    import sqlite3
    from collections.abc import Mapping
    from dataclasses import dataclass
    from pathlib import Path
    from typing import TYPE_CHECKING, Any

    from lean_herdr import export
    from lean_herdr.providers.pricing import Request

    if TYPE_CHECKING:
        from lean_herdr.settings import ProvidersSettings

    #: A role's recent requests: the finished `assistant` entries -- one step, one request -- of its
    #: newest sessions with this model over OpenRouter, oldest first (spec 2.6, 6.3 step 4). A step
    #: still running has no `time.completed`, a failed one may have no `tokens.input`.
    _REQUESTS_SQL = """
    SELECT m.time_created, m.data
    FROM session_message AS m
    JOIN (
        SELECT id FROM session_v2
        WHERE agent = ?
          AND json_extract(model, '$.id') = ?
          AND json_extract(model, '$.providerID') = 'openrouter'
        ORDER BY time_updated DESC
        LIMIT ?
    ) AS s ON m.session_id = s.id
    WHERE m.type = 'assistant'
      AND json_extract(m.data, '$.time.completed') IS NOT NULL
      AND json_extract(m.data, '$.tokens.input') IS NOT NULL
    ORDER BY m.time_created
    """


    @dataclass(frozen=True)
    class Measures:
        """What own observations say about one endpoint (spec 7.3). Part C: always neutral."""

        tps_own: float | None = None
        n_tps: int = 0
        cost_factor: float | None = None
        n_cost: int = 0
        fallback_share: float | None = None
        discount_since: float | None = None


    def _count(value: Any) -> int:
        return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


    def _request(created_ms: Any, raw: Any) -> Request | None:
        try:
            data = json.loads(raw)
        except TypeError, ValueError:
            return None
        tokens = data.get("tokens") if isinstance(data, dict) else None
        if not isinstance(tokens, dict) or not isinstance(created_ms, int):
            return None
        cache = tokens.get("cache")
        cache = cache if isinstance(cache, dict) else {}
        return Request(
            at=created_ms / 1000,
            input=_count(tokens.get("input")),
            cache_read=_count(cache.get("read")),
            cache_write=_count(cache.get("write")),
            output=_count(tokens.get("output")) + _count(tokens.get("reasoning")),
        )


    def opencode_requests(
        role: str, model: str, *, sessions: int, db_path: Path | None = None
    ) -> list[Request] | None:
        """The requests of `role`'s last `sessions` sessions on `model`: one per finished step.

        None is `no_sessions`: opencode.db is missing, locked, or lacks the tables and
        columns read here -- the caller prices a default request instead (spec 8).
        """
        path = Path(db_path) if db_path is not None else export.OPENCODE_DB
        if not path.is_file():
            return None
        try:
            con = sqlite3.connect(f"{path.absolute().as_uri()}?mode=ro", uri=True, timeout=2.0)
        except sqlite3.Error:
            return None
        try:
            rows = con.execute(_REQUESTS_SQL, (role, model, sessions)).fetchall()
        except sqlite3.Error:
            return None
        finally:
            con.close()
        found = [_request(created, raw) for created, raw in rows]
        return [request for request in found if request is not None]


    def llm_requests(
        con: sqlite3.Connection, consumer: str, model: str, cfg: ProvidersSettings
    ) -> list[Request]:
        """The observed requests of an `llm:` consumer -- none until part D records them."""
        return []


    def measures(con: sqlite3.Connection, model: str, tag: str, cfg: ProvidersSettings) -> Measures:
        """Own measurements of one endpoint -- neutral until part D collects them."""
        return Measures()


    def effective_throughput(
        m: Measures, endpoint: Mapping[str, Any], cfg: ProvidersSettings
    ) -> float | None:
        """Own tok/s from `min_samples` on, OpenRouter's p50 before (spec 7.3)."""
        if m.tps_own is not None and m.n_tps >= cfg.min_samples:
            return m.tps_own
        value = endpoint.get("throughput_p50")
        return None if value is None else float(value)


    def cost_factor(m: Measures, cfg: ProvidersSettings) -> float:
        """The observed/predicted cost ratio from `min_samples` on, held in [1/cap, cap]; else 1."""
        if m.cost_factor is None or m.n_cost < cfg.min_samples:
            return 1.0
        cap = cfg.cost_factor_cap
        return min(max(m.cost_factor, 1.0 / cap), cap)

Run: `uv run pytest -q tests/providers/test_observe.py` — Expected: PASS.

### Schritt 4 — Messen, prüfen, committen

@call loc("providers/observe")
@call verify(lean_herdr/providers/observe.py tests/providers/opencode_db.py tests/providers/test_observe.py)
@call py_gate(lean_herdr/providers/observe.py tests/providers/opencode_db.py tests/providers/test_observe.py)
@call commit("lean_herdr/providers/observe.py tests/providers/opencode_db.py tests/providers/test_observe.py", "feat(providers): read a role's recent requests out of opencode.db and answer neutral measures")
@phase-end

@phase "task-6"
## Task 6: `providers/rank.py` Teil 1 — Abruf, Parsen, Filter, Schwellen, Rangliste

**Files:** Create `lean_herdr/providers/rank.py`, `tests/providers/test_rank.py`,
`tests/providers/fixtures/deepseek-v3.2-key-2026-09-15.json`,
`tests/providers/fixtures/deepseek-v3.2-nokey-2026-09-15.json`, `tests/providers/fixtures/glm-4.6-2026-09-15.json`,
`tests/providers/fixtures/gemini-3.8-flash-2026-09-15.json`,
`tests/providers/fixtures/kimi-k2-workload-2026-09-15.json`, `tests/providers/fixtures/qwen3-coder-2026-09-15.json`.
Modify `tests/providers/helpers.py`, `tests/providers/conftest.py`.

**Consumes:** Tasks 2–5; `openrouter.request`/`api_key`/`BASE_URL`/`KEY_ENV` (`lean_herdr/openrouter.py`);
Spec §2.1, §2.4 (Form der Endpoint-Antwort), §6.2, §6.3.

**Interfaces — Produces** (Index „Übergabe C → D“, dazu):
- `FETCH_TIMEOUT_S = 3.0`, `LLM_PREFIX = "llm:"`
- `Candidate`, `Ranking` (frozen dataclasses, Felder wie im Index)
- `required_parameter(consumer: str) -> str` — `"reasoning"` für `llm:`, sonst `"tools"`
- `parse_endpoints(payload: Any) -> list[dict[str, Any]] | None` — Zeilen für `store.replace_endpoints`
- `fetch(model: str, key: str, *, request=openrouter.request) -> list[dict[str, Any]] | None`
- `rank(con, consumer, model, cfg, *, force_fetch=False, request=openrouter.request, env=None,
  auth_path=None, now=time.time, db_path=None) -> Ranking`
- Ausschlussgründe in `Candidate.excluded`: `no_tools` bzw. `no_reasoning`, `quantization`, `uptime`,
  `throughput`, `latency`, `no_price`
- `Ranking.reason`: `no_key` (kein Key — die Rangliste aus dem Bestand steht trotzdem darin), `no_endpoints`
  (kein Bestand), `no_candidate` (kein Endpoint besteht), sonst `None`. Ein gescheiterter Abruf mit
  vorhandenem Bestand ist `None`: der Bestand gilt (§8).
- `Ranking.mix`: `{"source": "opencode" | "llm" | "default", "requests": n, "input": …, "cache_read": …,
  "cache_write": …, "output": …}` (Anteile an allen Tokens, 4 Stellen), bei unlesbarem `opencode.db`
  zusätzlich `"no_sessions": true`

### Schritt 1 — Fixtures

Alle Werte in der Form von `GET /models/<id>/endpoints`, Preise als Text in $ je Token. Die Kopfwerte stammen
aus den Messungen der Spec (§2.1, §2.4: deepseek-v3.2 bei GMICloud 0,29 × (1 − 0,28) = 0,2088 $/M, Rabatte
gmicloud 0,28, streamlake 0,25, venice 0,187, Cache-Lesen 0,022 $/M bei gmicloud und 0,135 $/M bei novita;
GLM 4.6 mit `status` −2/−5; gemini-3.8-flash `google-vertex/global/flex` am billigsten mit 84 % Uptime/1d und
Latenz-p50 16 s; qwen3-coder bei `alibaba/opensource` mit zwei Override-Staffeln, live abgefragt, dieselben
Werte am 2026-09-18); die übrigen Felder sind für die Tests gesetzt. Jede Datei genau so anlegen:

`tests/providers/fixtures/deepseek-v3.2-key-2026-09-15.json`:

    {"data": {"id": "deepseek/deepseek-v3.2", "endpoints": [
    {"tag": "gmicloud/fp8", "provider_name": "GMICloud", "quantization": "fp8", "status": 0, "context_length": 163840, "pricing": {"prompt": "0.0000002088", "completion": "0.0000002952", "input_cache_read": "0.000000022", "discount": 0.28}, "uptime_last_30m": 99.1, "uptime_last_1d": 98.7, "latency_last_30m": {"p50": 1350, "p75": 1900, "p90": 2600, "p99": 5200}, "throughput_last_30m": {"p50": 38, "p75": 33, "p90": 27, "p99": 15}, "supported_parameters": ["tools", "tool_choice", "reasoning", "max_tokens"]},
    {"tag": "streamlake/fp8", "provider_name": "StreamLake", "quantization": "fp8", "status": 0, "context_length": 163840, "pricing": {"prompt": "0.0000002175", "completion": "0.0000003075", "input_cache_read": "0.00000005", "discount": 0.25}, "uptime_last_30m": 97.0, "uptime_last_1d": 96.2, "latency_last_30m": {"p50": 2100, "p75": 2800, "p90": 3500, "p99": 7000}, "throughput_last_30m": {"p50": 25, "p75": 21, "p90": 17, "p99": 9}, "supported_parameters": ["tools", "tool_choice", "reasoning", "max_tokens"]},
    {"tag": "venice/fp8", "provider_name": "Venice", "quantization": "fp8", "status": 0, "context_length": 163840, "pricing": {"prompt": "0.00000023577", "completion": "0.00000033333", "discount": 0.187}, "uptime_last_30m": 92.0, "uptime_last_1d": 93.5, "latency_last_30m": {"p50": 1800, "p75": 2400, "p90": 3100, "p99": 6000}, "throughput_last_30m": {"p50": 30, "p75": 26, "p90": 21, "p99": 12}, "supported_parameters": ["tools", "tool_choice", "reasoning", "max_tokens"]},
    {"tag": "novita/fp8", "provider_name": "Novita", "quantization": "fp8", "status": 0, "context_length": 163840, "pricing": {"prompt": "0.00000027", "completion": "0.00000041", "input_cache_read": "0.000000135", "discount": 0}, "uptime_last_30m": 99.8, "uptime_last_1d": 99.6, "latency_last_30m": {"p50": 900, "p75": 1200, "p90": 1700, "p99": 3500}, "throughput_last_30m": {"p50": 45, "p75": 40, "p90": 33, "p99": 20}, "supported_parameters": ["tools", "tool_choice", "reasoning", "max_tokens"]},
    {"tag": "atlas-cloud/fp8", "provider_name": "AtlasCloud", "quantization": "fp8", "status": 0, "context_length": 163840, "pricing": {"prompt": "0.00000026", "completion": "0.00000038", "discount": 0}, "uptime_last_30m": 99.0, "uptime_last_1d": 98.9, "latency_last_30m": {"p50": 1100, "p75": 1500, "p90": 2000, "p99": 4000}, "throughput_last_30m": {"p50": 40, "p75": 35, "p90": 29, "p99": 18}, "supported_parameters": ["tools", "tool_choice", "reasoning", "max_tokens"]},
    {"tag": "deepinfra/fp4", "provider_name": "DeepInfra", "quantization": "fp4", "status": 0, "context_length": 163840, "pricing": {"prompt": "0.00000015", "completion": "0.0000002", "discount": 0}, "uptime_last_30m": 99.5, "uptime_last_1d": 99.5, "latency_last_30m": {"p50": 700, "p75": 900, "p90": 1200, "p99": 2500}, "throughput_last_30m": {"p50": 60, "p75": 55, "p90": 48, "p99": 30}, "supported_parameters": ["tools", "tool_choice", "reasoning", "max_tokens"]}
    ]}}

`tests/providers/fixtures/deepseek-v3.2-nokey-2026-09-15.json` — dieselbe Datei ohne Key abgefragt: jede Zeile
wie oben, nur `"latency_last_30m": null` und `"throughput_last_30m": null`:

    {"data": {"id": "deepseek/deepseek-v3.2", "endpoints": [
    {"tag": "gmicloud/fp8", "provider_name": "GMICloud", "quantization": "fp8", "status": 0, "context_length": 163840, "pricing": {"prompt": "0.0000002088", "completion": "0.0000002952", "input_cache_read": "0.000000022", "discount": 0.28}, "uptime_last_30m": 99.1, "uptime_last_1d": 98.7, "latency_last_30m": null, "throughput_last_30m": null, "supported_parameters": ["tools", "tool_choice", "reasoning", "max_tokens"]},
    {"tag": "streamlake/fp8", "provider_name": "StreamLake", "quantization": "fp8", "status": 0, "context_length": 163840, "pricing": {"prompt": "0.0000002175", "completion": "0.0000003075", "input_cache_read": "0.00000005", "discount": 0.25}, "uptime_last_30m": 97.0, "uptime_last_1d": 96.2, "latency_last_30m": null, "throughput_last_30m": null, "supported_parameters": ["tools", "tool_choice", "reasoning", "max_tokens"]},
    {"tag": "novita/fp8", "provider_name": "Novita", "quantization": "fp8", "status": 0, "context_length": 163840, "pricing": {"prompt": "0.00000027", "completion": "0.00000041", "input_cache_read": "0.000000135", "discount": 0}, "uptime_last_30m": 99.8, "uptime_last_1d": 99.6, "latency_last_30m": null, "throughput_last_30m": null, "supported_parameters": ["tools", "tool_choice", "reasoning", "max_tokens"]}
    ]}}

`tests/providers/fixtures/glm-4.6-2026-09-15.json`:

    {"data": {"id": "z-ai/glm-4.6", "endpoints": [
    {"tag": "z-ai/fp8", "provider_name": "Z.AI", "quantization": "fp8", "status": 0, "context_length": 202752, "pricing": {"prompt": "0.0000006", "completion": "0.0000022", "input_cache_read": "0.00000011", "discount": 0}, "uptime_last_30m": 99.0, "uptime_last_1d": 99.2, "latency_last_30m": {"p50": 900}, "throughput_last_30m": {"p50": 50}, "supported_parameters": ["tools", "tool_choice", "reasoning"]},
    {"tag": "parasail/fp8", "provider_name": "Parasail", "quantization": "fp8", "status": -2, "context_length": 202752, "pricing": {"prompt": "0.00000055", "completion": "0.000002", "discount": 0}, "uptime_last_30m": 96.0, "uptime_last_1d": 97.1, "latency_last_30m": {"p50": 1300}, "throughput_last_30m": {"p50": 35}, "supported_parameters": ["tools", "tool_choice", "reasoning"]},
    {"tag": "baseten/fp8", "provider_name": "Baseten", "quantization": "fp8", "status": -5, "context_length": 202752, "pricing": {"prompt": "0.0000006", "completion": "0.0000022", "input_cache_read": "0.00000011", "discount": 0}, "uptime_last_30m": 98.0, "uptime_last_1d": 98.4, "latency_last_30m": {"p50": 1000}, "throughput_last_30m": {"p50": 48}, "supported_parameters": ["tools", "tool_choice", "reasoning"]}
    ]}}

`tests/providers/fixtures/gemini-3.8-flash-2026-09-15.json`:

    {"data": {"id": "google/gemini-3.8-flash", "endpoints": [
    {"tag": "google-vertex/global/flex", "provider_name": "Google", "quantization": "unknown", "status": 0, "context_length": 1048576, "pricing": {"prompt": "0.00000015", "completion": "0.00000125", "discount": 0}, "uptime_last_30m": 90.0, "uptime_last_1d": 84.0, "latency_last_30m": {"p50": 16000}, "throughput_last_30m": {"p50": 90}, "supported_parameters": ["tools", "reasoning"]},
    {"tag": "google-vertex/global", "provider_name": "Google", "quantization": "unknown", "status": 0, "context_length": 1048576, "pricing": {"prompt": "0.0000003", "completion": "0.0000025", "input_cache_read": "0.00000003", "discount": 0}, "uptime_last_30m": 99.9, "uptime_last_1d": 99.7, "latency_last_30m": {"p50": 700}, "throughput_last_30m": {"p50": 180}, "supported_parameters": ["tools", "reasoning"]},
    {"tag": "google-ai-studio", "provider_name": "Google AI Studio", "quantization": "unknown", "status": 0, "context_length": 1048576, "pricing": {"prompt": "0.0000003", "completion": "0.0000025", "input_cache_read": "0.000000075", "discount": 0}, "uptime_last_30m": 99.5, "uptime_last_1d": 99.4, "latency_last_30m": {"p50": 650}, "throughput_last_30m": {"p50": 200}, "supported_parameters": ["tools", "reasoning"]},
    {"tag": "deepinfra/fp8", "provider_name": "DeepInfra", "quantization": "fp8", "status": 0, "context_length": 1048576, "pricing": {"prompt": "0.00000028", "completion": "0.0000024", "discount": 0}, "uptime_last_30m": 99.0, "uptime_last_1d": 99.0, "latency_last_30m": {"p50": 800}, "throughput_last_30m": {"p50": 150}, "supported_parameters": ["tools"]}
    ]}}

`tests/providers/fixtures/kimi-k2-workload-2026-09-15.json`:

    {"data": {"id": "moonshotai/kimi-k2", "endpoints": [
    {"tag": "moonshotai/fp8", "provider_name": "Moonshot AI", "quantization": "fp8", "status": 0, "context_length": 262144, "pricing": {"prompt": "0.0000006", "completion": "0.0000025", "discount": 0}, "uptime_last_30m": 99.0, "uptime_last_1d": 99.0, "latency_last_30m": {"p50": 3000}, "throughput_last_30m": {"p50": 40}, "perf_last_30m_by_workload": {"text_generation": {"latency": {"p50": 1200, "p75": 1600, "p90": 2200, "p99": 4000}, "throughput": {"p50": 80, "p75": 70, "p90": 55, "p99": 30}, "request_count": 5321}, "tool_use": {"latency": {"p50": 2500}, "throughput": {"p50": 35}, "request_count": 900}}, "supported_parameters": ["tools", "reasoning"]},
    {"tag": "groq", "provider_name": "Groq", "quantization": "unknown", "status": 0, "context_length": 131072, "pricing": {"prompt": "0.000001", "completion": "0.000003", "discount": 0}, "uptime_last_30m": 99.9, "uptime_last_1d": 99.9, "latency_last_30m": {"p50": 300}, "throughput_last_30m": {"p50": 400}, "supported_parameters": ["tools"]}
    ]}}

`tests/providers/fixtures/qwen3-coder-2026-09-15.json` (ohne Key, daher ohne Latenz und Durchsatz):

    {"data": {"id": "qwen/qwen3-coder", "endpoints": [
    {"tag": "google-vertex/us-south1", "provider_name": "Google", "quantization": "unknown", "status": 0, "context_length": 262144, "pricing": {"prompt": "0.00000022", "completion": "0.0000018", "discount": 0}, "uptime_last_30m": 100, "uptime_last_1d": 99.84405701275614, "latency_last_30m": null, "throughput_last_30m": null, "supported_parameters": ["tools", "tool_choice", "max_tokens"]},
    {"tag": "deepinfra/turbo", "provider_name": "DeepInfra", "quantization": "fp4", "status": -2, "context_length": 262144, "pricing": {"prompt": "0.0000003", "completion": "0.000001", "input_cache_read": "0.0000001", "discount": 0}, "uptime_last_30m": 91.48148148148148, "uptime_last_1d": 97.20886168197056, "latency_last_30m": null, "throughput_last_30m": null, "supported_parameters": ["tools", "tool_choice", "max_tokens"]},
    {"tag": "venice/fp8", "provider_name": "Venice", "quantization": "fp8", "status": 0, "context_length": 256000, "pricing": {"prompt": "0.00000035", "completion": "0.0000015", "input_cache_read": "0.00000004", "discount": 0}, "uptime_last_30m": 95.8477508650519, "uptime_last_1d": 93.07375005666107, "latency_last_30m": null, "throughput_last_30m": null, "supported_parameters": ["tools", "tool_choice", "max_tokens"]},
    {"tag": "novita/fp8", "provider_name": "Novita", "quantization": "fp8", "status": 0, "context_length": 262144, "pricing": {"prompt": "0.00000038", "completion": "0.00000155", "discount": 0}, "uptime_last_30m": null, "uptime_last_1d": 93.90441993673592, "latency_last_30m": null, "throughput_last_30m": null, "supported_parameters": ["tools", "tool_choice", "max_tokens"]},
    {"tag": "alibaba/opensource", "provider_name": "Alibaba", "quantization": "unknown", "status": 0, "context_length": 262144, "pricing": {"prompt": "0.000000975", "completion": "0.000004875", "discount": 0, "overrides": [{"min_prompt_tokens": 32000, "prompt": "0.000001755", "completion": "0.000008775"}, {"min_prompt_tokens": 128000, "prompt": "0.000002925", "completion": "0.000014625"}]}, "uptime_last_30m": 100, "uptime_last_1d": 100, "latency_last_30m": null, "throughput_last_30m": null, "supported_parameters": ["tools", "tool_choice", "max_tokens"]}
    ]}}

Run: `uv run python -m json.tool tests/providers/fixtures/qwen3-coder-2026-09-15.json > /dev/null` und für
jede der fünf anderen Dateien genauso — Expected: Exit 0.

### Schritt 2 — Test-Helfer

`tests/providers/helpers.py`:

1. Die Importe ersetzen durch:

       from __future__ import annotations

       import json
       from pathlib import Path
       from typing import Any

       from lean_herdr import openrouter

2. Ans Ende anhängen:

       FIXTURES = Path(__file__).parent / "fixtures"

       #: A key that exists only in here; `auth_path` points at no file.
       KEY_ENV = {openrouter.KEY_ENV: "sk-test"}


       def fixture(name: str) -> str:
           return (FIXTURES / name).read_text(encoding="utf-8")


       class Endpoints:
           """Stands in for `openrouter.request`: answers per model slug, records every call."""

           def __init__(self, answers: dict[str, str | None]) -> None:
               self.answers = answers
               self.urls: list[str] = []
               self.headers: list[dict[str, str]] = []

           def __call__(
               self,
               url: str,
               *,
               method: str = "GET",
               headers: dict[str, str] | None = None,
               body: str | None = None,
               timeout_s: float,
           ) -> str | None:
               self.urls.append(url)
               self.headers.append(dict(headers or {}))
               for slug, answer in self.answers.items():
                   if url.endswith(f"/models/{slug}/endpoints"):
                       return answer
               return None

`tests/providers/conftest.py`, ans Ende anhängen:

    @pytest.fixture
    def no_auth(tmp_path) -> Path:
        """opencode's auth.json that does not exist -- no key but the one a test hands in."""
        return tmp_path / "absent" / "auth.json"


    @pytest.fixture
    def no_opencode_db(tmp_path) -> Path:
        """An opencode.db that does not exist -- never the operator's own."""
        return tmp_path / "absent" / "opencode.db"

### Schritt 3 — Tests zuerst

`tests/providers/test_rank.py`:

    """Ranking a consumer's endpoints: fetch, filter, re-price, order (spec 6.3).

    Prices and measurements are the fixtures' (dated 2026-09-15). The default request of a role
    is 6061 input, 13939 cache-read and 202 output tokens (ProvidersSettings defaults).
    """

    import json
    from typing import Any

    import pytest

    from lean_herdr.providers import observe, rank, store
    from lean_herdr.providers.observe import Measures
    from lean_herdr.providers.rank import Ranking
    from lean_herdr.settings import ProvidersSettings
    from tests.providers.helpers import KEY_ENV, Endpoints, fixture
    from tests.providers.opencode_db import Session, Step, make_opencode_db

    DEEPSEEK = "deepseek/deepseek-v3.2"
    QWEN = "qwen/qwen3-coder"
    GEMINI = "google/gemini-3.8-flash"


    @pytest.fixture
    def con(data_dir):
        connection = store.connect()
        yield connection
        connection.close()


    def ranked(con, consumer, model, name, *, no_auth, db, cfg=None, now=1_000.0, **kwargs):
        """`rank.rank` against fixture `name` -- or against the `request` a test hands in."""
        request = kwargs.pop("request") if "request" in kwargs else Endpoints({model: fixture(name)})
        return rank.rank(
            con,
            consumer,
            model,
            cfg or ProvidersSettings(),
            request=request,
            env=kwargs.pop("env", KEY_ENV),
            auth_path=no_auth,
            now=lambda: now,
            db_path=db,
            **kwargs,
        )


    def tags(ranking, *, passing=True):
        return [c.tag for c in ranking.candidates if (c.excluded is None) == passing]


    def rows_of(payload: Any) -> list[dict[str, Any]]:
        """`parse_endpoints` of a body the test knows to be well-formed."""
        rows = rank.parse_endpoints(payload)
        assert rows is not None
        return rows


    def provider_of(ranking: Ranking) -> dict[str, Any]:
        """The provider object of a ranking the test knows to have one."""
        assert ranking.provider is not None
        return ranking.provider


    def test_parse_prefers_the_text_generation_workload():
        rows = rows_of(json.loads(fixture("kimi-k2-workload-2026-09-15.json")))
        by_tag = {row["tag"]: row for row in rows}
        assert by_tag["moonshotai/fp8"]["throughput_p50"] == 80.0
        assert by_tag["moonshotai/fp8"]["latency_p50_ms"] == 1200.0
        assert by_tag["moonshotai/fp8"]["perf_requests"] == 5321
        assert by_tag["groq"]["throughput_p50"] == 400.0
        assert by_tag["groq"]["latency_p50_ms"] == 300.0
        assert by_tag["groq"]["perf_requests"] is None
        assert (by_tag["groq"]["tools"], by_tag["groq"]["reasoning"]) == (1, 0)


    def test_parse_without_a_key_leaves_latency_and_throughput_empty():
        rows = rows_of(json.loads(fixture("deepseek-v3.2-nokey-2026-09-15.json")))
        gmicloud = next(row for row in rows if row["tag"] == "gmicloud/fp8")
        assert gmicloud["throughput_p50"] is None and gmicloud["latency_p50_ms"] is None
        assert gmicloud["prompt"] == pytest.approx(0.2088e-6)
        assert gmicloud["cache_read"] == pytest.approx(0.022e-6)
        assert gmicloud["cache_write"] is None
        assert gmicloud["discount"] == pytest.approx(0.28)
        assert gmicloud["provider_name"] == "GMICloud"
        assert gmicloud["overrides_json"] is None


    def test_parse_keeps_the_overrides_as_delivered():
        rows = rows_of(json.loads(fixture("qwen3-coder-2026-09-15.json")))
        alibaba = next(row for row in rows if row["tag"] == "alibaba/opensource")
        assert json.loads(alibaba["overrides_json"])[0] == {
            "min_prompt_tokens": 32000,
            "prompt": "0.000001755",
            "completion": "0.000008775",
        }
        turbo = next(row for row in rows if row["tag"] == "deepinfra/turbo")
        assert (turbo["quantization"], turbo["status"]) == ("fp4", -2)


    @pytest.mark.parametrize(
        "payload",
        [{"data": []}, [], {"data": {"endpoints": "none"}}, {"error": {"code": 404}}],
    )
    def test_a_body_of_another_shape_is_no_endpoints(payload):
        assert rank.parse_endpoints(payload) is None


    def test_an_endpoint_without_a_tag_is_left_out():
        payload = {"data": {"endpoints": [{"provider_name": "x"}, {"tag": "y/fp8", "pricing": {}}]}}
        assert [row["tag"] for row in rows_of(payload)] == ["y/fp8"]


    def test_the_cache_price_decides_a_roles_default_mix(con, no_auth, no_opencode_db):
        """gmicloud's cache read at 0.022 $/M beats every lower prompt price (spec 2.1)."""
        ranking = ranked(
            con,
            "builder",
            DEEPSEEK,
            "deepseek-v3.2-key-2026-09-15.json",
            no_auth=no_auth,
            db=no_opencode_db,
        )
        assert ranking.reason is None
        assert tags(ranking) == [
            "gmicloud/fp8",
            "streamlake/fp8",
            "novita/fp8",
            "venice/fp8",
            "atlas-cloud/fp8",
        ]
        assert [(c.tag, c.excluded) for c in ranking.candidates if c.excluded] == [
            ("deepinfra/fp4", "quantization")
        ]
        top = ranking.candidates[0]
        expected = (6061 * 0.2088e-6 + 13939 * 0.022e-6 + 202 * 0.2952e-6) / 20202 * 1_000_000
        assert top.mix_price == pytest.approx(expected)
        assert top.effective_price == pytest.approx(expected)
        assert (top.throughput, top.latency_s) == (38.0, 1.35)
        assert ranking.mix == {
            "no_sessions": True,
            "source": "default",
            "requests": 1,
            "input": 0.3,
            "cache_read": 0.69,
            "cache_write": 0.0,
            "output": 0.01,
        }


    def test_the_fetch_runs_only_when_the_stock_is_older_than_max_age(con, no_auth, no_opencode_db):
        seen = Endpoints({DEEPSEEK: fixture("deepseek-v3.2-key-2026-09-15.json")})
        cfg = ProvidersSettings(max_age_min=10.0)
        for now in (1_000.0, 1_599.0):
            ranked(
                con,
                "builder",
                DEEPSEEK,
                "",
                no_auth=no_auth,
                db=no_opencode_db,
                cfg=cfg,
                now=now,
                request=seen,
            )
        assert len(seen.urls) == 1
        ranked(
            con,
            "builder",
            DEEPSEEK,
            "",
            no_auth=no_auth,
            db=no_opencode_db,
            cfg=cfg,
            now=1_600.0,
            request=seen,
        )
        assert len(seen.urls) == 2
        ranked(
            con,
            "builder",
            DEEPSEEK,
            "",
            no_auth=no_auth,
            db=no_opencode_db,
            cfg=cfg,
            now=1_601.0,
            request=seen,
            force_fetch=True,
        )
        assert len(seen.urls) == 3
        assert seen.urls[0] == "https://openrouter.ai/api/v1/models/deepseek/deepseek-v3.2/endpoints"
        assert seen.headers[0] == {"Authorization": "Bearer sk-test"}


    def test_without_a_key_nothing_is_fetched_and_the_reason_is_no_key(con, no_auth, no_opencode_db):
        seen = Endpoints({DEEPSEEK: fixture("deepseek-v3.2-key-2026-09-15.json")})
        ranking = ranked(
            con, "builder", DEEPSEEK, "", no_auth=no_auth, db=no_opencode_db, env={}, request=seen
        )
        assert ranking.reason == "no_key"
        assert seen.urls == []


    def test_a_failed_fetch_keeps_the_stock(con, no_auth, no_opencode_db):
        ranked(
            con,
            "builder",
            DEEPSEEK,
            "deepseek-v3.2-key-2026-09-15.json",
            no_auth=no_auth,
            db=no_opencode_db,
        )
        later = ranked(
            con,
            "builder",
            DEEPSEEK,
            "",
            no_auth=no_auth,
            db=no_opencode_db,
            now=99_999.0,
            request=Endpoints({DEEPSEEK: None}),
        )
        assert later.reason is None
        assert tags(later)[0] == "gmicloud/fp8"
        assert store.last_fetch(con, DEEPSEEK) == 1_000.0


    def test_no_stock_and_a_failed_fetch_is_no_endpoints(con, no_auth, no_opencode_db):
        ranking = ranked(
            con,
            "builder",
            DEEPSEEK,
            "",
            no_auth=no_auth,
            db=no_opencode_db,
            request=Endpoints({DEEPSEEK: "<html>rate limited</html>"}),
        )
        assert ranking.reason == "no_endpoints"
        assert ranking.candidates == [] and ranking.provider is None


    @pytest.mark.parametrize(
        ("cfg", "out", "why"),
        [
            (ProvidersSettings(min_uptime=95.0), "venice/fp8", "uptime"),
            (ProvidersSettings(max_latency_p50_s=2.0), "streamlake/fp8", "latency"),
            (ProvidersSettings(min_throughput_p50=30.0), "streamlake/fp8", "throughput"),
        ],
        ids=["uptime", "latency-in-seconds", "throughput"],
    )
    def test_a_threshold_excludes_whoever_misses_it(con, no_auth, no_opencode_db, cfg, out, why):
        ranking = ranked(
            con,
            "builder",
            DEEPSEEK,
            "deepseek-v3.2-key-2026-09-15.json",
            no_auth=no_auth,
            db=no_opencode_db,
            cfg=cfg,
        )
        assert out not in tags(ranking)
        assert next(c.excluded for c in ranking.candidates if c.tag == out) == why


    def test_a_threshold_without_a_measurement_is_not_passed(con, no_auth, no_opencode_db):
        ranking = ranked(
            con,
            "builder",
            DEEPSEEK,
            "deepseek-v3.2-nokey-2026-09-15.json",
            no_auth=no_auth,
            db=no_opencode_db,
            cfg=ProvidersSettings(min_throughput_p50=10.0),
        )
        assert ranking.reason == "no_candidate"
        assert ranking.provider is None
        assert {c.excluded for c in ranking.candidates} == {"throughput"}


    def test_status_is_shown_not_filtered_and_an_equal_price_goes_by_tag(con, no_auth, no_opencode_db):
        ranking = ranked(
            con,
            "builder",
            "z-ai/glm-4.6",
            "glm-4.6-2026-09-15.json",
            no_auth=no_auth,
            db=no_opencode_db,
        )
        assert tags(ranking) == ["baseten/fp8", "z-ai/fp8", "parasail/fp8"]
        assert [c.status for c in ranking.candidates] == [-5, 0, -2]


    def test_price_alone_is_not_enough(con, no_auth, no_opencode_db):
        """gemini's cheapest tier has 84 % uptime over a day and a 16 s median latency (spec 2.1)."""
        cheap = ranked(
            con,
            "llm:" + GEMINI,
            GEMINI,
            "gemini-3.8-flash-2026-09-15.json",
            no_auth=no_auth,
            db=no_opencode_db,
        )
        assert tags(cheap)[0] == "google-vertex/global/flex"
        assert next(c.excluded for c in cheap.candidates if c.tag == "deepinfra/fp8") == "no_reasoning"
        sound = ranked(
            con,
            "llm:" + GEMINI,
            GEMINI,
            "gemini-3.8-flash-2026-09-15.json",
            no_auth=no_auth,
            db=no_opencode_db,
            cfg=ProvidersSettings(min_uptime=95.0),
        )
        assert tags(sound) == ["google-ai-studio", "google-vertex/global"]
        assert sound.mix["source"] == "default"
        assert sound.mix["cache_read"] == 0.0


    def test_an_opencode_role_needs_tools_not_reasoning(con, no_auth, no_opencode_db):
        ranking = ranked(
            con,
            "builder",
            GEMINI,
            "gemini-3.8-flash-2026-09-15.json",
            no_auth=no_auth,
            db=no_opencode_db,
        )
        assert "deepinfra/fp8" in tags(ranking)


    def test_the_provider_object_carries_order_fallbacks_and_the_set_thresholds(
        con, no_auth, no_opencode_db
    ):
        cfg = ProvidersSettings(min_throughput_p50=30.0, max_latency_p50_s=2.0)
        ranking = ranked(
            con,
            "builder",
            DEEPSEEK,
            "deepseek-v3.2-key-2026-09-15.json",
            no_auth=no_auth,
            db=no_opencode_db,
            cfg=cfg,
        )
        assert ranking.provider == {
            "order": ["gmicloud/fp8", "novita/fp8", "venice/fp8", "atlas-cloud/fp8"],
            "allow_fallbacks": True,
            "quantizations": ["fp8", "mxfp8", "fp16", "bf16", "fp32", "unknown"],
            "preferred_min_throughput": {"p50": 30.0},
            "preferred_max_latency": {"p50": 2.0},
        }


    def test_max_price_is_off_by_default_and_takes_the_dearest_price_with_overrides(
        con, no_auth, no_opencode_db
    ):
        plain = ranked(
            con, "builder", QWEN, "qwen3-coder-2026-09-15.json", no_auth=no_auth, db=no_opencode_db
        )
        assert "max_price" not in provider_of(plain)
        assert "preferred_max_latency" not in provider_of(plain)
        capped = ranked(
            con,
            "builder",
            QWEN,
            "qwen3-coder-2026-09-15.json",
            no_auth=no_auth,
            db=no_opencode_db,
            cfg=ProvidersSettings(max_price_factor=1.5),
        )
        assert provider_of(capped)["max_price"] == {
            "prompt": pytest.approx(2.925 * 1.5),
            "completion": pytest.approx(14.625 * 1.5),
        }


    def test_a_roles_own_requests_are_priced_with_their_overrides(con, no_auth, tmp_path):
        """40 000 prompt tokens per request: alibaba's first override holds, not its base."""
        db = make_opencode_db(
            tmp_path / "opencode.db",
            [
                Session(
                    "ses_1",
                    "builder",
                    QWEN,
                    updated_ms=1,
                    steps=[Step(at_ms=1, input=40000, output=1000)],
                )
            ],
        )
        ranking = ranked(con, "builder", QWEN, "qwen3-coder-2026-09-15.json", no_auth=no_auth, db=db)
        alibaba = next(c for c in ranking.candidates if c.tag == "alibaba/opensource")
        assert alibaba.mix_price == pytest.approx(
            (40000 * 1.755e-6 + 1000 * 8.775e-6) / 41000 * 1_000_000
        )
        assert ranking.mix["source"] == "opencode" and ranking.mix["requests"] == 1
        assert "no_sessions" not in ranking.mix


    def test_an_override_nobody_can_read_is_flagged(con, no_auth, no_opencode_db):
        payload = json.loads(fixture("qwen3-coder-2026-09-15.json"))
        alibaba = payload["data"]["endpoints"][-1]
        alibaba["pricing"]["overrides"].append({"gpu_region": "eu", "prompt": "0.000009"})
        ranking = ranked(
            con,
            "builder",
            QWEN,
            "",
            no_auth=no_auth,
            db=no_opencode_db,
            request=Endpoints({QWEN: json.dumps(payload)}),
        )
        assert next(c.unknown_override for c in ranking.candidates if c.tag == "alibaba/opensource")
        assert not next(c.unknown_override for c in ranking.candidates if c.tag == "venice/fp8")


    def test_the_effective_price_carries_the_capped_cost_factor(
        con, no_auth, no_opencode_db, monkeypatch
    ):
        """Observed three times the predicted cost at gmicloud: capped at 2 and ranked by it."""

        def measured(_con, _model, tag, _cfg):
            return Measures(cost_factor=3.0, n_cost=20) if tag == "gmicloud/fp8" else Measures()

        monkeypatch.setattr(observe, "measures", measured)
        ranking = ranked(
            con,
            "builder",
            DEEPSEEK,
            "deepseek-v3.2-key-2026-09-15.json",
            no_auth=no_auth,
            db=no_opencode_db,
        )
        gmicloud = next(c for c in ranking.candidates if c.tag == "gmicloud/fp8")
        assert gmicloud.mix_price is not None
        assert gmicloud.effective_price == pytest.approx(gmicloud.mix_price * 2.0)
        assert tags(ranking)[:2] == ["streamlake/fp8", "gmicloud/fp8"]


    def test_the_throughput_threshold_takes_own_samples_once_there_are_enough(
        con, no_auth, no_opencode_db, monkeypatch
    ):
        def measured(_con, _model, tag, _cfg):
            return Measures(tps_own=35.0, n_tps=20) if tag == "streamlake/fp8" else Measures()

        monkeypatch.setattr(observe, "measures", measured)
        ranking = ranked(
            con,
            "builder",
            DEEPSEEK,
            "deepseek-v3.2-key-2026-09-15.json",
            no_auth=no_auth,
            db=no_opencode_db,
            cfg=ProvidersSettings(min_throughput_p50=30.0),
        )
        assert "streamlake/fp8" in tags(ranking)
        assert next(c.throughput for c in ranking.candidates if c.tag == "streamlake/fp8") == 35.0

Run: `uv run pytest -q tests/providers/test_rank.py` — Expected: FAIL (`ImportError: cannot import name 'rank'
from 'lean_herdr.providers'`).

### Schritt 4 — `lean_herdr/providers/rank.py`

    """Rank a consumer's OpenRouter endpoints: fetch, filter, re-price, order (spec 6.3).

    Deterministic -- one GET per model and a comparison of numbers, no server tool and no model in
    between (spec 1.2 D1). The fetch runs at most every `max_age_min` per model; the ranking itself
    is built from the stock on every call (D8). Without an OpenRouter key nothing is fetched and
    nothing is written (D3), but the stock is still ranked for `providers list`.
    """

    from __future__ import annotations

    import json
    import sqlite3
    import time
    import urllib.parse
    from collections.abc import Callable, Mapping, Sequence
    from dataclasses import dataclass
    from pathlib import Path
    from typing import Any

    from lean_herdr import openrouter
    from lean_herdr.providers import observe, pricing, store
    from lean_herdr.providers.observe import Measures
    from lean_herdr.providers.pricing import Request
    from lean_herdr.settings import ProvidersSettings

    FETCH_TIMEOUT_S = 3.0

    #: The consumer name of an `[llm]` model: `llm:<slug>` (spec 6.2).
    LLM_PREFIX = "llm:"


    @dataclass(frozen=True)
    class Candidate:
        """One endpoint as ranked for one consumer. Prices in dollars per million tokens."""

        tag: str
        provider_name: str | None
        status: int | None
        quantization: str | None
        mix_price: float | None
        effective_price: float | None
        throughput: float | None
        latency_s: float | None
        excluded: str | None
        unknown_override: bool
        measures: Measures
        endpoint: dict[str, Any]


    @dataclass(frozen=True)
    class Ranking:
        """The passing candidates in rank order, then the excluded ones by tag."""

        reason: str | None
        candidates: list[Candidate]
        provider: dict[str, Any] | None
        mix: dict[str, Any]


    def required_parameter(consumer: str) -> str:
        """`reasoning` for an `llm:` consumer, `tools` for an opencode role (spec 6.2)."""
        return "reasoning" if consumer.startswith(LLM_PREFIX) else "tools"


    def _number(value: Any) -> float | None:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        return float(value)


    def _p50(block: Any) -> float | None:
        return _number(block.get("p50")) if isinstance(block, dict) else None


    def _row(endpoint: Mapping[str, Any]) -> dict[str, Any]:
        """One endpoint of the answer as a row of the `endpoint` table (spec 3)."""
        pricing_ = endpoint.get("pricing")
        prices = pricing_ if isinstance(pricing_, dict) else {}
        overrides = prices.get("overrides")
        workloads = endpoint.get("perf_last_30m_by_workload")
        text = workloads.get("text_generation") if isinstance(workloads, dict) else None
        if isinstance(text, dict):
            throughput, latency = _p50(text.get("throughput")), _p50(text.get("latency"))
            count = text.get("request_count")
            requests = count if isinstance(count, int) and not isinstance(count, bool) else None
        else:
            throughput = _p50(endpoint.get("throughput_last_30m"))
            latency = _p50(endpoint.get("latency_last_30m"))
            requests = None
        params = endpoint.get("supported_parameters")
        params = params if isinstance(params, list) else []
        name, quant = endpoint.get("provider_name"), endpoint.get("quantization")
        status, context = endpoint.get("status"), endpoint.get("context_length")
        return {
            "tag": endpoint["tag"],
            "provider_name": name if isinstance(name, str) else None,
            "quantization": quant if isinstance(quant, str) else None,
            "status": status if isinstance(status, int) and not isinstance(status, bool) else None,
            "prompt": pricing.as_price(prices.get("prompt")),
            "completion": pricing.as_price(prices.get("completion")),
            "cache_read": pricing.as_price(prices.get("input_cache_read")),
            "cache_write": pricing.as_price(prices.get("input_cache_write")),
            "discount": _number(prices.get("discount")),
            "overrides_json": json.dumps(overrides)
            if isinstance(overrides, list) and overrides
            else None,
            "uptime_30m": _number(endpoint.get("uptime_last_30m")),
            "uptime_1d": _number(endpoint.get("uptime_last_1d")),
            "throughput_p50": throughput,
            "latency_p50_ms": latency,
            "perf_requests": requests,
            "tools": int("tools" in params),
            "reasoning": int("reasoning" in params),
            "context_length": context
            if isinstance(context, int) and not isinstance(context, bool)
            else None,
        }


    def parse_endpoints(payload: Any) -> list[dict[str, Any]] | None:
        """`data.endpoints[]` as table rows; None when the body is not that shape at all.

        Latency and throughput come from `perf_last_30m_by_workload.text_generation` when it is
        there, else from `latency_last_30m`/`throughput_last_30m` (spec 3, D17).
        """
        data = payload.get("data") if isinstance(payload, dict) else None
        found = data.get("endpoints") if isinstance(data, dict) else None
        if not isinstance(found, list):
            return None
        return [
            _row(endpoint)
            for endpoint in found
            if isinstance(endpoint, dict) and isinstance(endpoint.get("tag"), str)
        ]


    def _key(env: Any, auth_path: Any) -> str | None:
        """The OpenRouter key, or None -- also for one that would inject a header (as llm.complete)."""
        key = openrouter.api_key(env, auth_path)
        if not key or any(char in key for char in '"\\\n\r'):
            return None
        return key


    def fetch(
        model: str, key: str, *, request: Any = openrouter.request
    ) -> list[dict[str, Any]] | None:
        """`GET /models/<slug>/endpoints` with the key, 3 s -- rows, or None. Never raises."""
        url = f"{openrouter.BASE_URL}/models/{urllib.parse.quote(model, safe='/:')}/endpoints"
        try:
            raw = request(url, headers={"Authorization": f"Bearer {key}"}, timeout_s=FETCH_TIMEOUT_S)
        except OSError, ValueError:
            return None
        if raw is None:
            return None
        try:
            payload = json.loads(raw)
        except ValueError:
            return None
        return parse_endpoints(payload)


    def _requests(
        con: sqlite3.Connection,
        consumer: str,
        model: str,
        cfg: ProvidersSettings,
        *,
        at: float,
        db_path: Path | None,
    ) -> tuple[list[Request], dict[str, Any]]:
        """The requests to re-price, and the mix they make (spec 6.3 step 4)."""
        llm = consumer.startswith(LLM_PREFIX)
        mix: dict[str, Any] = {}
        if llm:
            found: list[Request] | None = observe.llm_requests(con, consumer, model, cfg)
            source = "llm"
        else:
            found = observe.opencode_requests(
                consumer, model, sessions=cfg.mix_sessions, db_path=db_path
            )
            source = "opencode"
            if found is None:
                mix["no_sessions"] = True
        if not found or sum(request.tokens for request in found) <= 0:
            found = [pricing.default_request(cfg, llm=llm, at=at)]
            source = "default"
        total = sum(request.tokens for request in found)
        mix["source"] = source
        mix["requests"] = len(found)
        for key in ("input", "cache_read", "cache_write", "output"):
            mix[key] = round(sum(getattr(request, key) for request in found) / total, 4)
        return found, mix


    def _excluded(
        row: Mapping[str, Any],
        cfg: ProvidersSettings,
        required: str,
        throughput: float | None,
        latency_s: float | None,
        price: float | None,
    ) -> str | None:
        """Why this endpoint does not pass -- None when it does (spec 6.3 steps 2-3)."""
        if not row.get(required):
            return f"no_{required}"
        if (row.get("quantization") or "unknown") not in cfg.quantizations:
            return "quantization"
        if cfg.min_uptime > 0:
            uptimes = [
                float(value)
                for value in (row.get("uptime_30m"), row.get("uptime_1d"))
                if value is not None
            ]
            if not uptimes or min(uptimes) < cfg.min_uptime:
                return "uptime"
        if cfg.min_throughput_p50 > 0 and (throughput is None or throughput < cfg.min_throughput_p50):
            return "throughput"
        if cfg.max_latency_p50_s > 0 and (latency_s is None or latency_s > cfg.max_latency_p50_s):
            return "latency"
        if price is None:
            return "no_price"
        return None


    def _candidate(
        con: sqlite3.Connection,
        row: Mapping[str, Any],
        model: str,
        requests: Sequence[Request],
        cfg: ProvidersSettings,
        required: str,
    ) -> Candidate:
        measured = observe.measures(con, model, row["tag"], cfg)
        mix, unknown = pricing.mix_price(row, requests)
        effective = None if mix is None else mix * observe.cost_factor(measured, cfg)
        throughput = observe.effective_throughput(measured, row, cfg)
        latency_ms = row.get("latency_p50_ms")
        latency_s = None if latency_ms is None else latency_ms / 1000.0
        return Candidate(
            tag=row["tag"],
            provider_name=row.get("provider_name"),
            status=row.get("status"),
            quantization=row.get("quantization"),
            mix_price=mix,
            effective_price=effective,
            throughput=throughput,
            latency_s=latency_s,
            excluded=_excluded(row, cfg, required, throughput, latency_s, effective),
            unknown_override=unknown,
            measures=measured,
            endpoint=dict(row),
        )


    def _provider(passing: Sequence[Candidate], cfg: ProvidersSettings) -> dict[str, Any]:
        """The `provider` object as sent (spec 6.3 step 7). Latency in SECONDS, prices in $/M."""
        provider: dict[str, Any] = {
            "order": [candidate.tag for candidate in passing],
            "allow_fallbacks": True,
            "quantizations": list(cfg.quantizations),
        }
        if cfg.min_throughput_p50 > 0:
            provider["preferred_min_throughput"] = {"p50": cfg.min_throughput_p50}
        if cfg.max_latency_p50_s > 0:
            provider["preferred_max_latency"] = {"p50": cfg.max_latency_p50_s}
        if cfg.max_price_factor > 0:
            ceilings = [pricing.ceiling(candidate.endpoint) for candidate in passing]
            prompts = [prompt for prompt, _ in ceilings if prompt is not None]
            completions = [completion for _, completion in ceilings if completion is not None]
            if prompts and completions:
                provider["max_price"] = {
                    "prompt": round(max(prompts) * 1_000_000 * cfg.max_price_factor, 6),
                    "completion": round(max(completions) * 1_000_000 * cfg.max_price_factor, 6),
                }
        return provider


    def rank(
        con: sqlite3.Connection,
        consumer: str,
        model: str,
        cfg: ProvidersSettings,
        *,
        force_fetch: bool = False,
        request: Any = openrouter.request,
        env: Any = None,
        auth_path: Any = None,
        now: Callable[[], float] = time.time,
        db_path: Path | None = None,
    ) -> Ranking:
        """The ranking of `model` for `consumer` (spec 6.3). Raises only `StoreError`."""
        stamp = now()
        key = _key(env, auth_path)
        if key is not None:
            last = store.last_fetch(con, model)
            if force_fetch or last is None or stamp - last >= cfg.max_age_min * 60:
                rows = fetch(model, key, request=request)
                if rows is not None:
                    with store.transaction(con):
                        store.replace_endpoints(con, model, rows, fetched_at=stamp)
        stock = store.endpoints(con, model)
        requests, mix = _requests(con, consumer, model, cfg, at=stamp, db_path=db_path)
        required = required_parameter(consumer)
        candidates = [_candidate(con, row, model, requests, cfg, required) for row in stock]
        passing = sorted(
            (c for c in candidates if c.excluded is None),
            key=lambda c: (c.effective_price, c.tag),
        )
        excluded = sorted((c for c in candidates if c.excluded is not None), key=lambda c: c.tag)
        if key is None:
            reason: str | None = "no_key"
        elif not stock:
            reason = "no_endpoints"
        elif not passing:
            reason = "no_candidate"
        else:
            reason = None
        provider = _provider(passing, cfg) if passing else None
        return Ranking(reason, [*passing, *excluded], provider, mix)

Run: `uv run pytest -q tests/providers/test_rank.py` — Expected: PASS.

### Schritt 5 — Messen, prüfen, committen

@call loc("providers/rank")
@call verify(lean_herdr/providers/rank.py tests/providers)
@call py_gate(lean_herdr/providers/rank.py tests/providers)
@call commit("lean_herdr/providers/rank.py tests/providers", "feat(providers): rank a consumer's OpenRouter endpoints by the price of its own requests")
@phase-end

@phase "task-7"
## Task 7: `providers/rank.py` Teil 2 — `should_switch`, `write_config`, `refresh`

**Files:** Modify `lean_herdr/providers/rank.py`. Create `tests/providers/test_refresh.py`.

**Consumes:** Task 6; aus Plan AB `opencode.config_path(role)` und `opencode.ensure_files_dir()` (legt
`lean-herdr/opencode/` mit 0700 an); das Schreibmuster von `catalog.write_overlay`
(`lean_herdr/catalog.py:213-271`: `mkstemp` im Zielordner, `os.replace`, bei `OSError` nur die eigene
Temp-Datei löschen). Spec §3 (Dateien), §6.4, §6.5 (`rank.refresh`).

**Interfaces — Produces** (Index „Übergabe C → D“):
- `should_switch(target: Mapping[str, Any] | None, ranking: Ranking, cfg: ProvidersSettings) -> bool`
- `write_config(role: str, rows: Sequence[Mapping[str, Any]]) -> None` — wirft `OSError`
- `refresh(consumer, model, cfg, *, force_fetch=False, request=openrouter.request, env=None,
  auth_path=None, now=time.time, db_path=None) -> str` — `written`, `unchanged`, `no_key`, `no_endpoints`,
  `no_candidate`, `store_busy`, `store_version` und zusätzlich `store_error` (Datenbank unbrauchbar ohne
  Sperre oder fremde Version, `<role>.json` nicht schreibbar, oder eine Zeile der Rolle mit kaputtem
  `provider_json`); wirft nie.
- Plan D setzt `observe.collect(..., with_activity=False)` in `refresh` direkt nach `store.connect(...)`, vor
  `rank(...)` (Markierung `# part D: collect here` im Code unten).

### Schritt 1 — Tests zuerst

`tests/providers/test_refresh.py`:

    """The switch rule, the generated OPENCODE_CONFIG, and refresh as one reason (spec 6.4, 6.5)."""

    import json
    import stat
    from typing import Any

    import pytest

    from lean_herdr import opencode
    from lean_herdr.providers import rank, store
    from lean_herdr.providers.observe import Measures
    from lean_herdr.providers.rank import Candidate, Ranking, should_switch
    from lean_herdr.settings import ProvidersSettings
    from tests.providers.helpers import KEY_ENV, Endpoints, consumer_row, fixture

    DEEPSEEK = "deepseek/deepseek-v3.2"
    GLM = "z-ai/glm-4.6"
    GEMINI = "google/gemini-3.8-flash"
    FIXTURES = {
        DEEPSEEK: "deepseek-v3.2-key-2026-09-15.json",
        GLM: "glm-4.6-2026-09-15.json",
        GEMINI: "gemini-3.8-flash-2026-09-15.json",
    }


    def cand(tag, price, *, tps=50.0, lat=1.0, excluded=None) -> Candidate:
        return Candidate(
            tag=tag,
            provider_name=None,
            status=0,
            quantization="fp8",
            mix_price=price,
            effective_price=price,
            throughput=tps,
            latency_s=lat,
            excluded=excluded,
            unknown_override=False,
            measures=Measures(),
            endpoint={},
        )


    def ranking_of(*candidates, reason=None) -> Ranking:
        return Ranking(reason, list(candidates), {"order": [c.tag for c in candidates]}, {})


    TARGET = {"top_tag": "a/fp8"}
    CFG = ProvidersSettings(switch_tolerance=0.25)


    @pytest.mark.parametrize(
        ("target", "ranking", "expected"),
        [
            (None, ranking_of(cand("b/fp8", 0.1)), True),
            (TARGET, ranking_of(cand("b/fp8", 0.3), cand("a/fp8", 0.2, excluded="uptime")), True),
            (TARGET, ranking_of(cand("b/fp8", 0.3)), True),
            (TARGET, ranking_of(cand("a/fp8", 0.2), cand("b/fp8", 0.3)), False),
            (TARGET, ranking_of(cand("b/fp8", 0.1, tps=40.0, lat=1.2), cand("a/fp8", 0.2)), True),
            (TARGET, ranking_of(cand("b/fp8", 0.1, tps=35.0), cand("a/fp8", 0.2)), False),
            (TARGET, ranking_of(cand("b/fp8", 0.1, lat=1.3), cand("a/fp8", 0.2)), False),
            (TARGET, ranking_of(cand("b/fp8", 0.1, tps=None, lat=None), cand("a/fp8", 0.2)), True),
            (TARGET, ranking_of(cand("b/fp8", 0.2), cand("a/fp8", 0.2)), False),
            (None, ranking_of(cand("b/fp8", 0.1), reason="no_key"), False),
        ],
        ids=[
            "no-row-is-written",
            "the-target-top-fails-a-threshold",
            "the-target-top-is-gone",
            "the-target-top-still-leads",
            "cheaper-and-within-tolerance",
            "cheaper-but-too-slow",
            "cheaper-but-too-late",
            "a-missing-measurement-counts-as-met",
            "not-cheaper",
            "no-ranking",
        ],
    )
    def test_the_switch_rule(target, ranking, expected):
        assert should_switch(target, ranking, CFG) is expected


    def refreshed(consumer, model, *, no_auth, db, cfg=None, env=KEY_ENV, now=1_000.0):
        return rank.refresh(
            consumer,
            model,
            cfg or ProvidersSettings(),
            request=Endpoints({model: fixture(FIXTURES[model])}),
            env=env,
            auth_path=no_auth,
            now=lambda: now,
            db_path=db,
        )


    def config(role: str) -> dict:
        return json.loads(opencode.config_path(role).read_text(encoding="utf-8"))


    def stored(consumer: str, model: str) -> dict[str, Any] | None:
        """The target order of (consumer, model) -- None when none was written."""
        con = store.connect()
        try:
            return store.consumer_row(con, consumer, model)
        finally:
            con.close()


    def target_row(consumer: str, model: str) -> dict[str, Any]:
        """The target order of (consumer, model) the test knows was written."""
        row = stored(consumer, model)
        assert row is not None
        return row


    def test_a_first_refresh_writes_the_row_and_the_roles_config(data_dir, no_auth, no_opencode_db):
        assert refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db) == "written"
        row = target_row("builder", DEEPSEEK)
        assert row["top_tag"] == "gmicloud/fp8"
        assert row["written_at"] == 1_000.0
        assert row["predicted_price"] == pytest.approx(
            (6061 * 0.2088e-6 + 13939 * 0.022e-6 + 202 * 0.2952e-6) / 20202 * 1_000_000
        )
        assert json.loads(row["mix_json"])["source"] == "default"
        written = config("builder")
        assert list(written) == ["provider"]
        block = written["provider"]["openrouter"]["models"][DEEPSEEK]["options"]["provider"]
        assert block == json.loads(row["provider_json"])
        assert block["order"][0] == "gmicloud/fp8" and block["allow_fallbacks"] is True
        assert stat.S_IMODE(opencode.config_path("builder").stat().st_mode) == 0o600
        assert stat.S_IMODE(opencode.files_dir().stat().st_mode) == 0o700


    def test_an_unchanged_top_writes_nothing(data_dir, no_auth, no_opencode_db):
        refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db)
        before = opencode.config_path("builder").read_bytes()
        assert (
            refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db, now=2_000.0)
            == "unchanged"
        )
        assert target_row("builder", DEEPSEEK)["written_at"] == 1_000.0
        assert opencode.config_path("builder").read_bytes() == before


    def test_one_role_on_two_models_keeps_two_rows_and_one_file_with_both(
        data_dir, no_auth, no_opencode_db
    ):
        """Two projects run `builder` on different models (spec 1.2 D24)."""
        refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db)
        refreshed("builder", GLM, no_auth=no_auth, db=no_opencode_db)
        assert set(config("builder")["provider"]["openrouter"]["models"]) == {DEEPSEEK, GLM}
        assert target_row("builder", DEEPSEEK)["top_tag"] == "gmicloud/fp8"
        assert target_row("builder", GLM)["top_tag"] == "baseten/fp8"


    def test_a_switch_rewrites_the_file_out_of_every_row_of_the_role(data_dir, no_auth, no_opencode_db):
        refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db)
        refreshed("builder", GLM, no_auth=no_auth, db=no_opencode_db)
        strict = ProvidersSettings(min_uptime=99.5)
        assert (
            refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db, cfg=strict) == "written"
        )
        models = config("builder")["provider"]["openrouter"]["models"]
        assert models[DEEPSEEK]["options"]["provider"]["order"] == ["novita/fp8"]
        assert models[GLM]["options"]["provider"]["order"][0] == "baseten/fp8"


    def test_an_llm_consumer_writes_no_file_and_switches_its_load_row(
        data_dir, no_auth, no_opencode_db
    ):
        consumer = "llm:" + GEMINI
        assert refreshed(consumer, GEMINI, no_auth=no_auth, db=no_opencode_db) == "written"
        assert not opencode.config_path(consumer).exists()
        con = store.connect()
        loaded = store.current_load(con, consumer)
        con.close()
        assert loaded is not None
        assert loaded["top_tag"] == "google-vertex/global/flex"
        assert loaded["role"] is None and loaded["model"] == GEMINI


    def test_without_a_key_nothing_is_written(data_dir, no_auth, no_opencode_db):
        assert refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db, env={}) == "no_key"
        assert stored("builder", DEEPSEEK) is None
        assert not opencode.config_path("builder").exists()


    def test_no_candidate_keeps_the_target(data_dir, no_auth, no_opencode_db):
        refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db)
        impossible = ProvidersSettings(min_throughput_p50=1_000.0)
        assert (
            refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db, cfg=impossible)
            == "no_candidate"
        )
        assert target_row("builder", DEEPSEEK)["top_tag"] == "gmicloud/fp8"


    def test_a_newer_store_is_store_version(data_dir, no_auth, no_opencode_db):
        import sqlite3

        store.connect().close()
        raw = sqlite3.connect(store.path())
        raw.execute("PRAGMA user_version = 2")
        raw.commit()
        raw.close()
        assert refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db) == "store_version"


    def test_a_store_held_by_another_writer_is_store_busy(
        data_dir, no_auth, no_opencode_db, monkeypatch
    ):
        monkeypatch.setattr(store, "WRITER_BUSY_MS", 50)
        holder = store.connect()
        holder.execute("BEGIN IMMEDIATE")
        try:
            assert refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db) == "store_busy"
        finally:
            holder.execute("ROLLBACK")
            holder.close()


    def test_a_config_that_cannot_be_written_rolls_the_row_back(
        data_dir, no_auth, no_opencode_db, monkeypatch
    ):
        def refuse():
            raise OSError("read-only file system")

        monkeypatch.setattr(opencode, "ensure_files_dir", refuse)
        assert refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db) == "store_error"
        assert stored("builder", DEEPSEEK) is None


    def test_a_broken_row_of_the_same_role_is_store_error_not_a_raise(
        data_dir, no_auth, no_opencode_db
    ):
        """`write_config` reads every row of the role; one that is no JSON costs this refresh only."""
        con = store.connect()
        with store.transaction(con):
            store.upsert_consumer(
                con, consumer_row("builder", "other/model", "x/fp8", provider_json="{nope")
            )
        con.close()
        assert refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db) == "store_error"
        assert stored("builder", DEEPSEEK) is None
        assert not opencode.config_path("builder").exists()

Run: `uv run pytest -q tests/providers/test_refresh.py` — Expected: FAIL (`ImportError: should_switch`).

### Schritt 2 — `lean_herdr/providers/rank.py`

1. Importe: `import os` und `import tempfile` zu den stdlib-Importen; `from lean_herdr import openrouter` →
   `from lean_herdr import opencode, openrouter`.
2. Ans Ende der Datei anhängen:

       def should_switch(
           target: Mapping[str, Any] | None, ranking: Ranking, cfg: ProvidersSettings
       ) -> bool:
           """Whether the ranking's top replaces the target order (spec 6.4, D9).

           No row: write. The target top failing a filter or threshold, or gone: switch. Else only a
           candidate that is cheaper AND at most `switch_tolerance` slower in throughput and in latency
           -- a missing measurement counts as met, both passed the thresholds already.
           """
           if ranking.reason is not None or not ranking.candidates:
               return False
           top = ranking.candidates[0]
           if top.excluded is not None:
               return False
           if target is None:
               return True
           current = next((c for c in ranking.candidates if c.tag == target["top_tag"]), None)
           if current is None or current.excluded is not None:
               return True
           if current.tag == top.tag:
               return False
           if top.effective_price is None or current.effective_price is None:
               return False
           t = cfg.switch_tolerance
           fast = (
               top.throughput is None
               or current.throughput is None
               or top.throughput >= (1 - t) * current.throughput
           )
           quick = (
               top.latency_s is None
               or current.latency_s is None
               or top.latency_s <= (1 + t) * current.latency_s
           )
           return top.effective_price < current.effective_price and fast and quick


       def write_config(role: str, rows: Sequence[Mapping[str, Any]]) -> None:
           """`<role>.json` written WHOLE out of every target order of the role (spec 3, D14).

           Nothing but `provider` blocks, one per model -- `permission` and `mcp` belong to lean-ctx's
           configs and are never touched. A temp file of this writer's own and `os.replace`, as
           `catalog.write_overlay`; `mkstemp` creates it 0600.
           """
           models = {
               row["model"]: {"options": {"provider": json.loads(row["provider_json"])}} for row in rows
           }
           body = {"provider": {"openrouter": {"models": models}}}
           target = opencode.config_path(role)
           directory = opencode.ensure_files_dir()
           fd, name = tempfile.mkstemp(dir=directory, prefix=f".tmp-{target.name}.")
           tmp = Path(name)
           try:
               with os.fdopen(fd, "w", encoding="utf-8") as handle:
                   json.dump(body, handle, indent=2, sort_keys=True)
                   handle.write("\n")
               os.replace(tmp, target)
           except OSError:
               tmp.unlink(missing_ok=True)
               raise


       def refresh(
           consumer: str,
           model: str,
           cfg: ProvidersSettings,
           *,
           force_fetch: bool = False,
           request: Any = openrouter.request,
           env: Any = None,
           auth_path: Any = None,
           now: Callable[[], float] = time.time,
           db_path: Path | None = None,
       ) -> str:
           """Rank, compare, and write on a switch -- one reason, never a raise (spec 6.5, 8).

           The row and, for a role, `<role>.json` out of ALL its rows land in ONE write transaction:
           two refreshes at once lose no block. An `llm:` consumer has no file; its switch moves its
           `load_log` row instead, because nothing else reloads `llm.py`. No running instance is
           touched. A store or a config file that cannot be used, or a row of the role that is no
           JSON, is `store_error` -- `providers apply` calls this directly and must get a reason.
           """
           try:
               con = store.connect(busy_ms=store.WRITER_BUSY_MS)
           except store.StoreVersion:
               return "store_version"
           except store.StoreBusy:
               return "store_busy"
           except store.StoreError:
               return "store_error"
           try:
               # part D: collect here
               ranking = rank(
                   con,
                   consumer,
                   model,
                   cfg,
                   force_fetch=force_fetch,
                   request=request,
                   env=env,
                   auth_path=auth_path,
                   now=now,
                   db_path=db_path,
               )
               if ranking.reason is not None:
                   return ranking.reason
               with store.transaction(con):
                   if not should_switch(store.consumer_row(con, consumer, model), ranking, cfg):
                       return "unchanged"
                   top = ranking.candidates[0]
                   stamp = now()
                   store.upsert_consumer(
                       con,
                       {
                           "consumer": consumer,
                           "model": model,
                           "top_tag": top.tag,
                           "provider_json": json.dumps(ranking.provider, sort_keys=True),
                           "mix_json": json.dumps(ranking.mix, sort_keys=True),
                           "predicted_price": top.effective_price,
                           "written_at": stamp,
                       },
                   )
                   if consumer.startswith(LLM_PREFIX):
                       store.open_load(con, consumer, None, model, top.tag, at=stamp)
                   else:
                       write_config(consumer, store.consumer_rows(con, consumer))
               return "written"
           except store.StoreBusy:
               return "store_busy"
           except store.StoreError, OSError, ValueError:
               # ValueError: another row of the role whose `provider_json` is no JSON --
               # `write_config` reads them all. The transaction rolled back; nothing moved.
               return "store_error"
           finally:
               con.close()

Run: `uv run pytest -q tests/providers` — Expected: PASS.

### Schritt 3 — Messen, prüfen, committen

@call loc("providers/rank")
@call verify(lean_herdr/providers/rank.py tests/providers/test_refresh.py)
@call py_gate(lean_herdr/providers/rank.py tests/providers/test_refresh.py)
@call commit("lean_herdr/providers/rank.py tests/providers/test_refresh.py", "feat(providers): switch the target order by the rule and write each role's OPENCODE_CONFIG whole")
@call remember_decision("lean-herdr providers rank.refresh: returns written|unchanged|no_key|no_endpoints|no_candidate|store_busy|store_version|store_error and never raises; the consumer row and <role>.json (from all rows of the role) are written in one BEGIN IMMEDIATE transaction; an llm: consumer's switch moves its load_log row; plan D inserts observe.collect(with_activity=False) at the marker '# part D: collect here'.")
@phase-end

@phase "task-8"
## Task 8: `providers/hooks.py` und `wait_for_agent_id(exclude=)`

**Files:** Create `lean_herdr/providers/hooks.py`, `tests/providers/test_hooks.py`. Modify
`lean_herdr/dispatch.py` (nur `wait_for_agent_id`), `tests/test_dispatch_uncovered_paths.py`.

**Consumes:** Task 7 (`rank.refresh`, `rank.LLM_PREFIX`); Task 3 (`store`); aus Plan AB `opencode.prepare`
(`lean_herdr/opencode.py:197`), `opencode.config_path`, `opencode.secret_path`, `opencode.ensure_files_dir`,
`opencode.server_for` (`opencode.py:424`: Port aus `--server` im `argv` der Oberfläche, Passwort aus
`<agent>.secret`), `opencode.Server.reload` (`opencode.py:341`, `POST /api/location/reload` → `bool`),
`opencode.Launch` (`env`, `setup`, `port`, `secret`) und die Doubles `StubServer` (antwortet
`POST /api/location/reload` mit 200 und hält jeden Request in `seen` fest: Methode, Pfad, Passwort, Body),
`serve` (Kontextmanager), `tui_argv`, `process_info` (`tests/doubles.py`; `process_info` meldet
`shell_pid` 42); `bus.read_registry`/`agents_in_registry` (`lean_herdr/bus.py:147,205`),
`join.resolve_agent_id` (`lean_herdr/join.py:135`), `settings.settings_for`/`work_roles`/
`llm_settings_layered`/`llm_settings`, `llm.DEFAULT_MODEL`; `dispatch.wait_for_agent_id`
(`lean_herdr/dispatch.py:218-248`). Task 1, Schritt 4 (Mess-Task 16 aus Plan AB: ob lean-ctx beim Reload
neu startet). Spec §6.2, §6.5, §8, D10, D16, D27, D31.

**Interfaces — Produces** (Index „Übergabe C → D“, dazu):
- `OPENROUTER_PREFIX = "openrouter/"`, `model_slug(model: str) -> str | None`
- `Consumer`, `consumers(root, data)`, `launch(root, agent, role, model, providers_cfg, *, refresh=True)`,
  `Reuse(providers, exclude)`, `reuse(herdr, entry, role, model, providers_cfg, *, registry_path)`,
  `refresh_llm(root, providers_cfg)`, `check(root, data)`
- Rückmeldung `{"refresh": <Grund>, "reload": <Grund | None>, "top": <tag | None>}`; `refresh` ist
  `auto_off` ohne `[providers].auto`, `skipped` beim Tastendruck (`refresh=False`), `error`, wenn
  `rank.refresh` wider Erwarten wirft, sonst der Grund von `rank.refresh`. `reload`: `None` (nichts
  nachzuladen), `no_server`, `model_changed`, `reloaded`, `reload_failed`, und `store_busy` bzw.
  `store_error`, wenn `POST /api/location/reload` gelang, der `load_log`-Wechsel danach aber scheiterte —
  dann trotzdem `exclude` = vorherige `agent_id` (der Server hat schon neu geladen; der nächste Dispatch
  lädt erneut, weil Soll ≠ Ist bleibt).
- `reuse` bindet keine Session und tippt nichts: `/clear` tippt `dispatch` danach (`opencode.clear`, Task 9);
  die Bindung setzt Plan D in `dispatch.await_task`.
- `launch` öffnet die `load_log`-Zeile auch, wenn `prepare` auf Port 0 zurückfällt und der Start danach
  `opencode_no_server` meldet: eine Zeile für einen Pane, der nie lief. Hingenommen — die Aufräumung
  aus Teil D beendet sie; der Docstring von `launch` sagt es.
- `wait_for_agent_id(..., exclude: str | None = None)` — nimmt nur eine andere `agent_id`
- Plan D hängt `observe.collect(..., with_activity=True)` an `refresh_llm` an (Markierung
  `# part D: collect with /activity here`).

`tests/doubles.py` bleibt, wie Plan AB es hinterlassen hat: ein Test, der einen gescheiterten Reload
braucht, setzt `server.routes[("POST", "/api/location/reload")] = (500, None)`; wie oft nachgeladen wurde,
steht in `server.seen`.

### Schritt 1 — die Messung aus Task 1

@call recall_context("lean-herdr providers plan C, task 1: M16 (plan AB) lean-ctx agent_id changes or stays on location/reload")

Hat Task 1, Schritt 4 für die `agent_id` nach `location/reload` `stays` festgehalten (lean-ctx überlebt den
Reload): Schritt 5 unten gilt zusätzlich. Bei `changes` die Schritte 2–4 und 6 wie geschrieben — das ist
auch der Stand von 1.x (`dispose` startete lean-ctx neu, Spec §2.2). Fehlt die Festlegung im Wissen: den
Bericht von Task 1 lesen; steht sie dort nicht: BLOCKED.

### Schritt 2 — Tests zuerst

`tests/test_dispatch_uncovered_paths.py`, nach `test_wait_for_agent_id_runs_the_real_pid_join` einfügen:

    def test_the_waiter_passes_over_the_agent_id_it_was_told_to_exclude(monkeypatch, tmp_path):
        """After a reload the old lean-ctx entry outlives its process: only another id is the new one."""
        monkeypatch.setattr("lean_herdr.herdr.shutil.which", which_stub(True))
        h_proc = FakeProc()
        h_proc.replies = {
            ("agent", "list"): {"result": {"agents": [{"name": "builder", "pane_id": "w1:p6"}]}},
            ("pane", "process-info"): {"result": {"process_info": {"shell_pid": 4242}}},
        }
        registry_path = tmp_path / "registry.json"
        registry_path.write_text(
            json.dumps({"agents": [{"agent_id": AGENT_ID, "pid": 4242}]}), encoding="utf-8"
        )

        def sleep(_seconds: float) -> None:
            registry_path.write_text(
                json.dumps({"agents": [{"agent_id": "mcp-4242-new", "pid": 4242}]}), encoding="utf-8"
            )

        agent_id = wait_for_agent_id(
            Herdr(runner=h_proc),
            "builder",
            registry_path=registry_path,
            exclude=AGENT_ID,
            sleep=sleep,
            now=lambda: 0.0,
        )
        assert agent_id == "mcp-4242-new"


    def test_an_excluded_id_alone_runs_into_the_deadline(monkeypatch, tmp_path):
        monkeypatch.setattr("lean_herdr.herdr.shutil.which", which_stub(True))
        h_proc = FakeProc()
        h_proc.replies = {
            ("agent", "list"): {"result": {"agents": [{"name": "builder", "pane_id": "w1:p6"}]}},
            ("pane", "process-info"): {"result": {"process_info": {"shell_pid": 4242}}},
        }
        registry_path = tmp_path / "registry.json"
        registry_path.write_text(
            json.dumps({"agents": [{"agent_id": AGENT_ID, "pid": 4242}]}), encoding="utf-8"
        )
        clock = iter([0.0, 0.0, 10.0])
        assert (
            wait_for_agent_id(
                Herdr(runner=h_proc),
                "builder",
                registry_path=registry_path,
                exclude=AGENT_ID,
                timeout_s=1.0,
                sleep=lambda _s: None,
                now=lambda: next(clock),
            )
            is None
        )

`tests/providers/test_hooks.py`:

    """The door into the provider choice: launch, reuse, consumers, refresh_llm, check (spec 6.5)."""

    import json
    import sqlite3
    from collections.abc import Iterator
    from dataclasses import dataclass
    from pathlib import Path
    from typing import Any

    import pytest

    from lean_herdr import llm, opencode, openrouter
    from lean_herdr.herdr import Herdr
    from lean_herdr.providers import hooks, rank, store
    from lean_herdr.providers.hooks import Consumer, Reuse
    from lean_herdr.settings import SETTINGS_PATH, ProvidersSettings
    from tests.doubles import FakeProc, StubServer, process_info, serve, tui_argv, which_stub
    from tests.providers.helpers import consumer_row

    SLUG = "deepseek/deepseek-v3.2"
    MODEL = "openrouter/" + SLUG
    AGENT = "builder-feat"
    ENTRY = {"name": AGENT, "pane_id": "w1:p6", "agent_status": "idle"}
    #: The lean-ctx agent_id of the pane before a reload -- registered on the pane's shell (42).
    OLD_ID = "mcp-42-old"
    PASSWORD = "pane-password"
    RELOAD = ("POST", "/api/location/reload")
    LAUNCH = opencode.Launch(
        env={opencode.CONFIG_ENV: "/data/opencode/builder.json"}, setup="", port=0, secret=""
    )
    AUTO = ProvidersSettings(auto=True)


    @pytest.fixture
    def prepared(monkeypatch):
        seen: list[tuple] = []

        def prepare(agent, config):
            seen.append((agent, config))
            return LAUNCH

        monkeypatch.setattr(opencode, "prepare", prepare)
        return seen


    @pytest.fixture
    def refreshes(monkeypatch):
        seen: list[tuple] = []

        def refresh(consumer, model, cfg, **_kwargs):
            seen.append((consumer, model))
            return "written"

        monkeypatch.setattr(rank, "refresh", refresh)
        return seen


    @dataclass
    class Pane:
        """A reused worker's pane: its TUI on a StubServer, its password file, lean-ctx's registry."""

        herdr: Herdr
        proc: FakeProc
        registry: Path
        server: StubServer

        def reloads(self) -> int:
            return sum(1 for method, path, *_rest in self.server.seen if (method, path) == RELOAD)


    @pytest.fixture
    def pane(monkeypatch, tmp_path) -> Iterator[Pane]:
        """`server_for` finds this server the real way: `--server` in the argv, the secret file."""
        monkeypatch.setattr("lean_herdr.herdr.shutil.which", which_stub(True))
        with serve() as server:
            proc = FakeProc(replies={("pane", "process-info"): process_info(tui_argv(server.port))})
            registry = tmp_path / "registry.json"
            registry.write_text(
                json.dumps({"agents": [{"agent_id": OLD_ID, "pid": 42}]}), encoding="utf-8"
            )
            opencode.ensure_files_dir()
            opencode.secret_path(AGENT).write_text(PASSWORD, encoding="utf-8")
            yield Pane(Herdr(runner=proc), proc, registry, server)


    def given(target_top=None, loaded_row=None):
        """A target order for (builder, SLUG) and/or the agent's open load row (model, top)."""
        con = store.connect()
        with store.transaction(con):
            if target_top is not None:
                store.upsert_consumer(con, consumer_row("builder", SLUG, target_top))
            if loaded_row is not None:
                store.open_load(con, AGENT, "builder", loaded_row[0], loaded_row[1], at=10.0)
        con.close()


    def loaded() -> dict[str, Any]:
        """The agent's open load row -- the test knows there is one."""
        con = store.connect()
        row = store.current_load(con, AGENT)
        con.close()
        assert row is not None
        return row


    def reused(pane: Pane, cfg=None, model=MODEL) -> Reuse:
        cfg = cfg or ProvidersSettings()
        return hooks.reuse(pane.herdr, ENTRY, "builder", model, cfg, registry_path=pane.registry)


    def feedback_of(answer: Reuse) -> dict[str, Any]:
        """The feedback of a reuse on an `openrouter/` model -- the test knows there is one."""
        assert answer.providers is not None
        return answer.providers


    # -- launch ---------------------------------------------------------------


    def test_launch_without_an_openrouter_model_only_prepares(data_dir, prepared, refreshes, tmp_path):
        answer = hooks.launch(tmp_path, "builder", "builder", "sonnet", AUTO)
        assert answer == (LAUNCH, None)
        assert prepared == [("builder", opencode.config_path("builder"))]
        assert refreshes == []
        assert not store.path().exists()


    def test_launch_opens_the_agents_load_row_with_the_target_top(
        data_dir, prepared, refreshes, tmp_path
    ):
        given(target_top="novita/fp8")
        answer = hooks.launch(tmp_path, AGENT, "builder", MODEL, ProvidersSettings())
        assert answer == (LAUNCH, {"refresh": "auto_off", "reload": None, "top": "novita/fp8"})
        assert refreshes == []
        row = loaded()
        assert (row["role"], row["model"], row["top_tag"]) == ("builder", SLUG, "novita/fp8")
        assert prepared == [(AGENT, opencode.config_path("builder"))]


    def test_launch_with_auto_refreshes_the_role_and_model_first(
        data_dir, prepared, refreshes, tmp_path
    ):
        _, feedback = hooks.launch(tmp_path, AGENT, "builder", MODEL, AUTO)
        assert feedback is not None
        assert feedback["refresh"] == "written"
        assert refreshes == [("builder", SLUG)]


    def test_the_keystroke_ranks_nothing(data_dir, prepared, refreshes, tmp_path):
        _, feedback = hooks.launch(tmp_path, "orch", "orchestrator", MODEL, AUTO, refresh=False)
        assert feedback == {"refresh": "skipped", "reload": None, "top": None}
        assert refreshes == []


    def test_a_second_launch_closes_the_first_load_row(data_dir, prepared, refreshes, tmp_path):
        hooks.launch(tmp_path, AGENT, "builder", MODEL, ProvidersSettings())
        given(target_top="novita/fp8")
        hooks.launch(tmp_path, AGENT, "builder", MODEL, ProvidersSettings())
        con = store.connect()
        rows = con.execute(
            "SELECT top_tag, ended_at FROM load_log WHERE loader = ?", (AGENT,)
        ).fetchall()
        con.close()
        assert {(r[0], r[1] is None) for r in rows} == {(None, False), ("novita/fp8", True)}


    def test_launch_never_raises(data_dir, prepared, monkeypatch, tmp_path):
        def boom(*_a, **_kw):
            raise RuntimeError("anything at all")

        monkeypatch.setattr(rank, "refresh", boom)
        monkeypatch.setattr(store, "connect", boom)
        answer = hooks.launch(tmp_path, AGENT, "builder", MODEL, AUTO)
        assert answer == (LAUNCH, {"refresh": "error", "reload": None, "top": None})


    # -- reuse ----------------------------------------------------------------


    def test_reuse_without_an_openrouter_model_is_nothing(data_dir, pane, refreshes):
        assert reused(pane, AUTO, model="sonnet") == Reuse(None, None)
        assert pane.proc.calls == [] and pane.server.seen == [] and refreshes == []


    def test_a_target_equal_to_the_loaded_one_reloads_nothing(data_dir, pane, refreshes):
        given(target_top="novita/fp8", loaded_row=(SLUG, "novita/fp8"))
        assert reused(pane) == Reuse({"refresh": "auto_off", "reload": None, "top": "novita/fp8"}, None)
        assert pane.proc.calls == [] and pane.server.seen == []


    def test_no_target_order_reloads_nothing(data_dir, pane, refreshes):
        given(loaded_row=(SLUG, "gmicloud/fp8"))
        assert reused(pane) == Reuse({"refresh": "auto_off", "reload": None, "top": None}, None)
        assert pane.server.seen == []


    def test_a_new_target_reloads_the_panes_own_server(data_dir, pane, refreshes):
        """`POST /api/location/reload` with the pane's password: no restart, and no /clear here."""
        given(target_top="novita/fp8", loaded_row=(SLUG, "gmicloud/fp8"))
        answer = reused(pane)
        assert answer == Reuse(
            {"refresh": "auto_off", "reload": "reloaded", "top": "novita/fp8"}, OLD_ID
        )
        assert [(method, path, pw) for method, path, pw, _body in pane.server.seen] == [
            (*RELOAD, PASSWORD)
        ]
        assert loaded()["top_tag"] == "novita/fp8"
        assert not pane.proc.called_with("agent", "prompt"), "dispatch types /clear after the reload"


    def test_a_missing_loaded_row_counts_as_null_and_reloads(data_dir, pane, refreshes):
        given(target_top="novita/fp8")
        assert feedback_of(reused(pane))["reload"] == "reloaded"
        assert pane.reloads() == 1
        assert loaded()["top_tag"] == "novita/fp8"


    def test_without_a_server_the_reason_is_no_server(data_dir, pane, refreshes):
        """The password file was cleaned up: no server of ours in this pane (spec 8)."""
        given(target_top="novita/fp8", loaded_row=(SLUG, "gmicloud/fp8"))
        opencode.secret_path(AGENT).unlink()
        answer = reused(pane)
        assert (feedback_of(answer)["reload"], answer.exclude) == ("no_server", None)
        assert pane.server.seen == []
        assert loaded()["top_tag"] == "gmicloud/fp8"


    def test_a_pane_on_another_model_is_model_changed(data_dir, pane, refreshes):
        given(target_top="novita/fp8", loaded_row=("z-ai/glm-4.6", "z-ai/fp8"))
        assert feedback_of(reused(pane))["reload"] == "model_changed"
        assert pane.server.seen == []
        assert loaded()["top_tag"] == "z-ai/fp8"


    def test_a_failed_reload_is_reload_failed_and_moves_no_row(data_dir, pane, refreshes):
        given(target_top="novita/fp8", loaded_row=(SLUG, "gmicloud/fp8"))
        pane.server.routes[RELOAD] = (500, None)
        answer = reused(pane)
        assert (feedback_of(answer)["reload"], answer.exclude) == ("reload_failed", None)
        assert pane.reloads() == 1
        assert loaded()["top_tag"] == "gmicloud/fp8"


    @pytest.mark.parametrize(
        ("raised", "reason"),
        [
            (store.StoreBusy("database is locked"), "store_busy"),
            (store.StoreError("disk I/O error"), "store_error"),
            (RuntimeError("anything at all"), "store_error"),
        ],
        ids=["busy", "store-error", "anything"],
    )
    def test_a_reload_whose_record_fails_still_passes_over_the_old_agent_id(
        data_dir, pane, refreshes, monkeypatch, raised, reason
    ):
        """The server reloaded already: the waiter must not take its old id, recorded or not.

        The load row stays on the old top, so the next dispatch reloads once more -- accepted.
        """
        given(target_top="novita/fp8", loaded_row=(SLUG, "gmicloud/fp8"))

        def fail(*_a, **_kw):
            raise raised

        monkeypatch.setattr(hooks, "_switch", fail)
        assert reused(pane) == Reuse(
            {"refresh": "auto_off", "reload": reason, "top": "novita/fp8"}, OLD_ID
        )
        assert pane.reloads() == 1
        assert loaded()["top_tag"] == "gmicloud/fp8"


    def test_reuse_with_auto_refreshes_first(data_dir, pane, refreshes):
        assert feedback_of(reused(pane, AUTO))["refresh"] == "written"
        assert refreshes == [("builder", SLUG)]


    def test_reuse_never_raises(data_dir, pane, refreshes, monkeypatch):
        def boom(*_a, **_kw):
            raise RuntimeError("anything at all")

        monkeypatch.setattr(store, "connect", boom)
        assert reused(pane) == Reuse({"refresh": "auto_off", "reload": None, "top": None}, None)


    # -- consumers, refresh_llm, check -----------------------------------------


    def test_consumers_are_the_openrouter_opencode_roles_and_both_llm_models(tmp_path):
        data = {
            "roles": {
                "builder": {"kind": "opencode", "model": MODEL},
                "reviewer": {"kind": "claude", "model": "sonnet"},
                "plan-writer": {"kind": "opencode", "model": "anthropic/claude-sonnet"},
                "orchestrator": {"model": "openrouter/z-ai/glm-4.6"},
            },
            "llm": {"model": "a/generator", "prereview_model": "b/judge"},
        }
        assert hooks.consumers(tmp_path, data) == [
            Consumer("builder", SLUG, "builder"),
            Consumer("orchestrator", "z-ai/glm-4.6", "orchestrator"),
            Consumer("llm:a/generator", "a/generator", None),
            Consumer("llm:b/judge", "b/judge", None),
        ]


    def test_without_llm_keys_the_built_in_model_is_the_one_llm_consumer(tmp_path):
        assert hooks.consumers(tmp_path, {}) == [
            Consumer(f"llm:{llm.DEFAULT_MODEL}", llm.DEFAULT_MODEL, None)
        ]


    def test_the_default_table_reaches_every_role(tmp_path):
        data = {"default": {"kind": "opencode", "model": MODEL}}
        roles = [c.role for c in hooks.consumers(tmp_path, data) if c.role is not None]
        assert roles == ["builder", "orchestrator", "plan-reviewer", "plan-writer", "reviewer"]


    def test_refresh_llm_ranks_the_llm_consumers_only(data_dir, refreshes, tmp_path):
        config = tmp_path / SETTINGS_PATH
        config.parent.mkdir(parents=True)
        config.write_text(
            f'[roles.builder]\nkind = "opencode"\nmodel = "{MODEL}"\n\n[llm]\nmodel = "a/generator"\n',
            encoding="utf-8",
        )
        assert hooks.refresh_llm(tmp_path, AUTO) == {"llm:a/generator": "written"}
        assert refreshes == [("llm:a/generator", "a/generator")]


    @pytest.fixture
    def no_key(monkeypatch, tmp_path):
        monkeypatch.delenv(openrouter.KEY_ENV, raising=False)
        monkeypatch.setattr(openrouter, "AUTH_PATH", tmp_path / "absent" / "auth.json")


    def test_check_says_nothing_while_auto_is_off(data_dir, no_key, tmp_path):
        assert hooks.check(tmp_path, {}) == []
        assert hooks.check(tmp_path, {"providers": {"auto": 1}}) == []


    def test_check_names_a_missing_key_when_auto_is_on(data_dir, no_key, tmp_path):
        lines = hooks.check(tmp_path, {"providers": {"auto": True}})
        assert len(lines) == 1 and "no OpenRouter key" in lines[0]


    def test_check_names_a_newer_store(data_dir, monkeypatch, tmp_path):
        monkeypatch.setenv(openrouter.KEY_ENV, "sk-test")
        store.connect().close()
        raw = sqlite3.connect(store.path())
        raw.execute("PRAGMA user_version = 2")
        raw.commit()
        raw.close()
        lines = hooks.check(tmp_path, {"providers": {"auto": True}})
        assert len(lines) == 1 and lines[0].startswith("store_version: ")

Run: `uv run pytest -q tests/providers/test_hooks.py` — Expected: FAIL (`ImportError: cannot import name
'hooks' from 'lean_herdr.providers'`).
Run: `uv run pytest -q tests/test_dispatch_uncovered_paths.py` — Expected: FAIL, 2 failed
(`wait_for_agent_id() got an unexpected keyword argument 'exclude'`).

### Schritt 3 — `wait_for_agent_id(exclude=)`

`lean_herdr/dispatch.py`, `wait_for_agent_id` (`dispatch.py:218-248`):

1. Nach `now: Callable[[], float] = time.monotonic,` den Parameter `exclude: str | None = None,` einfügen.
2. Im Docstring nach dem Absatz `Blocks in the shell call, …` eine Leerzeile und diesen Absatz einfügen:

           `exclude` is the agent_id a reload left behind (spec 6.5): lean-ctx starts anew on
           `location/reload`, and its old registry entry outlives the old process for a moment,
           so only ANOTHER id is the reloaded one.

3. `if agent_id:` / `return agent_id` ersetzen durch:

                   if agent_id and agent_id != exclude:
                       return agent_id

### Schritt 4 — `lean_herdr/providers/hooks.py`

    """The one door `dispatch`, `workspace` and `checkcmd` open into the provider choice (spec 6.5).

    Every function here answers and never raises (spec 1.2 D16): a provider choice that fails costs
    its own key in the answer, never a start, a dispatch or `workspace up`. The callers import this
    module on the call, never at module level (spec 1.3). The hardening's block check runs BEFORE
    any of it (D27) -- that stays with the callers.
    """

    from __future__ import annotations

    import time
    from collections.abc import Mapping
    from dataclasses import dataclass
    from pathlib import Path
    from typing import Any

    from lean_herdr import opencode, openrouter
    from lean_herdr.bus import BusError, agents_in_registry, read_registry
    from lean_herdr.herdr import Herdr
    from lean_herdr.join import resolve_agent_id
    from lean_herdr.providers import rank, store
    from lean_herdr.settings import (
        SETTINGS_PATH,
        LlmSettings,
        ProvidersSettings,
        SettingsError,
        llm_settings,
        llm_settings_layered,
        providers_settings,
        read_settings,
        settings_for,
        work_roles,
    )

    OPENROUTER_PREFIX = "openrouter/"


    @dataclass(frozen=True)
    class Consumer:
        """One user of a target order: an opencode role, or `llm:<slug>` (spec 6.2)."""

        consumer: str
        model: str
        role: str | None


    @dataclass(frozen=True)
    class Reuse:
        """What `reuse` did: the feedback, and the agent_id the waiter must pass over."""

        providers: dict[str, Any] | None
        exclude: str | None


    def model_slug(model: str) -> str | None:
        """`openrouter/<slug>` -> `<slug>`; any other model has no target order (spec 6.2)."""
        if model.startswith(OPENROUTER_PREFIX) and len(model) > len(OPENROUTER_PREFIX):
            return model[len(OPENROUTER_PREFIX) :]
        return None


    def _llm_models(root: Path, data: dict[str, Any]) -> list[str]:
        """Both `[llm]` models at file level: config > overlay > built-in (spec 6.2)."""
        from lean_herdr.llm import DEFAULT_MODEL

        try:
            cfg = llm_settings_layered(root, data)
        except SettingsError:
            try:
                cfg = llm_settings(data)
            except SettingsError:
                cfg = LlmSettings()
        generator = cfg.model or DEFAULT_MODEL
        return sorted({generator, cfg.prereview_model or generator})


    def consumers(root: Path, data: Mapping[str, Any]) -> list[Consumer]:
        """This project's consumers: opencode roles with an `openrouter/` model, then `llm:`."""
        raw = dict(data)
        try:
            table = raw.get("roles")
            names = {
                "orchestrator",
                *(table if isinstance(table, dict) else {}),
                *work_roles(raw).values(),
            }
        except SettingsError:
            names = set()
        found: list[Consumer] = []
        for role in sorted(names):
            try:
                cfg = settings_for(role, raw)
            except SettingsError:
                continue
            slug = model_slug(cfg.model)
            if cfg.kind == "opencode" and slug is not None:
                found.append(Consumer(role, slug, role))
        found += [Consumer(f"{rank.LLM_PREFIX}{slug}", slug, None) for slug in _llm_models(root, raw)]
        return found


    def _refresh(consumer: str, slug: str, cfg: ProvidersSettings, *, allowed: bool) -> str:
        if not allowed:
            return "skipped"
        if not cfg.auto:
            return "auto_off"
        try:
            return rank.refresh(consumer, slug, cfg)
        except Exception:  # noqa: BLE001 -- D16: a provider choice never costs a start
            return "error"


    def _open_load(agent: str, role: str, slug: str) -> str | None:
        """Close the agent's open load row, open one with the target top of now (or NULL)."""
        try:
            con = store.connect()
        except Exception:  # noqa: BLE001 -- D16
            return None
        try:
            with store.transaction(con):
                target = store.consumer_row(con, role, slug)
                top = None if target is None else target["top_tag"]
                store.open_load(con, agent, role, slug, top, at=time.time())
            return top
        except Exception:  # noqa: BLE001 -- D16
            return None
        finally:
            con.close()


    def launch(
        root: Path,
        agent: str,
        role: str,
        model: str,
        providers_cfg: ProvidersSettings | None,
        *,
        refresh: bool = True,
    ) -> tuple[opencode.Launch, dict[str, Any] | None]:
        """A new opencode pane: refresh (with `auto`), prepare, open the agent's load row (spec 6.5).

        Without an `openrouter/` model: `prepare` alone -- no refresh, no load row, no feedback.
        `refresh=False` is the keystroke: it loads the target order there is and ranks nothing.
        `root` names the project whose pane this is. The load row opens even when `prepare`
        fell back to port 0 and the start then answers `opencode_no_server`: a row for a pane
        that never ran, which part D's cleanup ends.
        """
        cfg = providers_cfg or ProvidersSettings()
        slug = model_slug(model)
        feedback: dict[str, Any] | None = None
        if slug is not None:
            feedback = {
                "refresh": _refresh(role, slug, cfg, allowed=refresh),
                "reload": None,
                "top": None,
            }
        prepared = opencode.prepare(agent, opencode.config_path(role))
        if slug is not None and feedback is not None:
            feedback["top"] = _open_load(agent, role, slug)
        return prepared, feedback


    def _agent_id(
        herdr: Herdr, entry: Mapping[str, Any], agent: str, registry_path: str | Path
    ) -> str | None:
        """The agent_id before the reload, resolved once (spec 6.5 step 2.3)."""
        pane = str(entry.get("pane_id") or "")
        if not pane:
            return None
        try:
            registry = read_registry(registry_path)
        except BusError:
            return None
        return resolve_agent_id(
            [dict(entry)], herdr.pane_process_info(pane), agents_in_registry(registry), name=agent
        )


    def _switch(agent: str, role: str, slug: str, top: str) -> None:
        con = store.connect()
        try:
            with store.transaction(con):
                store.open_load(con, agent, role, slug, top, at=time.time())
        finally:
            con.close()


    def _reload(
        herdr: Herdr,
        entry: Mapping[str, Any],
        agent: str,
        role: str,
        slug: str,
        feedback: dict[str, Any],
        registry_path: str | Path,
    ) -> Reuse:
        con = store.connect()
        try:
            target = store.consumer_row(con, role, slug)
            current = store.current_load(con, agent)
        finally:
            con.close()
        feedback["top"] = None if target is None else target["top_tag"]
        if target is None or (current is not None and current["top_tag"] == target["top_tag"]):
            return Reuse(feedback, None)
        server = opencode.server_for(herdr, agent, entry)
        if server is None:
            feedback["reload"] = "no_server"
            return Reuse(feedback, None)
        if current is not None and current["model"] != slug:
            feedback["reload"] = "model_changed"
            return Reuse(feedback, None)
        previous = _agent_id(herdr, entry, agent, registry_path)
        if not server.reload():
            feedback["reload"] = "reload_failed"
            return Reuse(feedback, None)
        # From here on the server HAS reloaded: whatever the record says, the waiter must pass
        # over `previous`. A failed record leaves the loaded top behind the target, and the next
        # dispatch reloads again.
        try:
            _switch(agent, role, slug, target["top_tag"])
            feedback["reload"] = "reloaded"
        except store.StoreBusy:
            feedback["reload"] = "store_busy"
        except Exception:  # noqa: BLE001 -- D16; the reload itself went through
            feedback["reload"] = "store_error"
        return Reuse(feedback, previous)


    def reuse(
        herdr: Herdr,
        entry: Mapping[str, Any],
        role: str,
        model: str,
        providers_cfg: ProvidersSettings | None,
        *,
        registry_path: str | Path,
    ) -> Reuse:
        """A reused opencode pane: refresh (with `auto`), then reload when target and loaded differ.

        Called after the hardening's block check (D27), before `dispatch` types `/clear`. The
        reload runs whatever `auto` says (D10): `POST /api/location/reload` on the pane's own
        server, which answers once its locations are rebuilt -- the TUI, the server and the pane
        stay (D31). `exclude` is the agent_id before the reload: lean-ctx
        starts anew with it, and its old registry entry outlives the old process for a moment,
        so the waiter takes only another one. No session is bound here.
        """
        slug = model_slug(model)
        if slug is None:
            return Reuse(None, None)
        cfg = providers_cfg or ProvidersSettings()
        agent = str(entry.get("name") or "")
        feedback: dict[str, Any] = {
            "refresh": _refresh(role, slug, cfg, allowed=True),
            "reload": None,
            "top": None,
        }
        try:
            return _reload(herdr, entry, agent, role, slug, feedback, registry_path)
        except Exception:  # noqa: BLE001 -- D16: dispatch clears and carries on
            return Reuse(feedback, None)


    def refresh_llm(root: Path, providers_cfg: ProvidersSettings) -> dict[str, str]:
        """`refresh` for every `llm:` consumer of this project -- `workspace up` (spec 6.5)."""
        try:
            data = read_settings(Path(root) / SETTINGS_PATH)
        except SettingsError:
            return {}
        answers = {
            c.consumer: _refresh(c.consumer, c.model, providers_cfg, allowed=True)
            for c in consumers(root, data)
            if c.role is None
        }
        # part D: collect with /activity here
        return answers


    def check(root: Path, data: Mapping[str, Any]) -> list[str]:
        """`workspace check`'s lines while `[providers].auto` is on: no key, a newer store (spec 8).

        Reads, writes nothing: the store's version comes out of the file header. A broken
        `[providers]` block is `_config_errors`' to report, not this.
        """
        try:
            cfg = providers_settings(dict(data))
        except SettingsError:
            return []
        if not cfg.auto:
            return []
        lines = []
        if not openrouter.api_key():
            lines.append(
                "[providers].auto is on but there is no OpenRouter key -- set $OPENROUTER_API_KEY "
                "or log opencode in to OpenRouter; until then nothing is ranked (no_key)"
            )
        version = store.stored_version()
        if version is not None and version > store.SCHEMA_VERSION:
            lines.append(
                f"store_version: {store.path()} has schema version {version}, this lean-herdr "
                f"knows {store.SCHEMA_VERSION} -- every reader takes its fallback until lean-herdr "
                "is updated"
            )
        return lines

Run: `uv run pytest -q tests/providers tests/test_dispatch_uncovered_paths.py` — Expected: PASS.

### Schritt 5 — bedingt: lean-ctx überlebt den Reload

Nur, wenn Schritt 1 `stays` ergab. Dann bleibt die `agent_id` über den Reload gültig, und eine
ausgeschlossene alte `agent_id` wäre die einzige, die der Waiter je fände (`no_agent_id` nach der Frist):
`exclude` entfällt (Spec §6.5, §9).

1. Run: `git checkout lean_herdr/dispatch.py tests/test_dispatch_uncovered_paths.py` — nimmt Schritt 3
   und die zwei Waiter-Tests aus Schritt 2 zurück; `wait_for_agent_id` bekommt kein `exclude`.
2. `lean_herdr/providers/hooks.py`: die Funktion `_agent_id` und die zwei Importzeilen
   `from lean_herdr.bus import BusError, agents_in_registry, read_registry` und
   `from lean_herdr.join import resolve_agent_id` löschen. In `_reload` die Parameterzeile
   `registry_path: str | Path,` und die Zeile `previous = _agent_id(herdr, entry, agent, registry_path)`
   löschen, die zwei Kommentarzeilen `# From here on the server HAS reloaded: …` bis `# dispatch reloads again.`
   ersetzen durch

           # From here on the server HAS reloaded. A failed record leaves the loaded top behind the
           # target, and the next dispatch reloads again.

   und `return Reuse(feedback, previous)` durch `return Reuse(feedback, None)`. In `reuse` den Aufruf
   `_reload(herdr, entry, agent, role, slug, feedback, registry_path)` durch
   `_reload(herdr, entry, agent, role, slug, feedback)` ersetzen — `registry_path` bleibt in der Signatur
   von `reuse` (Index-Vertrag) — und den Docstring von `reuse` ganz ersetzen durch

           """A reused opencode pane: refresh (with `auto`), then reload when target and loaded differ.

           Called after the hardening's block check (D27), before `dispatch` types `/clear`. The
           reload runs whatever `auto` says (D10): `POST /api/location/reload` on the pane's own
           server, which answers once its locations are rebuilt -- the TUI, the server and the pane
           stay (D31). lean-ctx survives the reload with its agent_id (plan AB, M16), so `exclude`
           stays None and `registry_path` unread. No session is bound here.
           """

3. `tests/providers/test_hooks.py`: in `test_a_new_target_reloads_the_panes_own_server` und in
   `test_a_reload_whose_record_fails_still_passes_over_the_old_agent_id` je `OLD_ID` durch `None`
   ersetzen; den zweiten Test in `test_a_reload_whose_record_fails_keeps_its_reason` umbenennen und die
   erste Zeile seines Docstrings durch `The server reloaded already; only the record failed.` ersetzen.
4. Run: `uv run pytest -q tests/providers tests/test_dispatch_uncovered_paths.py` — Expected: PASS.
5. Task 9 nimmt dann seinen bedingten Schritt 3.

### Schritt 6 — Messen, prüfen, committen

@call loc("providers/hooks dispatch")

Expected zusätzlich: `dispatch` höchstens Ausgangswert aus Task 1 + 1.

@call verify(lean_herdr/providers/hooks.py lean_herdr/dispatch.py tests/providers/test_hooks.py tests/test_dispatch_uncovered_paths.py)
@call py_gate(lean_herdr/providers/hooks.py lean_herdr/dispatch.py tests/providers/test_hooks.py tests/test_dispatch_uncovered_paths.py)
@call commit("lean_herdr/providers/hooks.py lean_herdr/dispatch.py tests/providers/test_hooks.py tests/test_dispatch_uncovered_paths.py", "feat(providers): launch a pane on its role's order and reload a reused one over its server")
@call remember_decision("lean-herdr providers hooks: launch/reuse feedback is {refresh, reload, top}; refresh is auto_off without [providers].auto, skipped for the keystroke, error on an unexpected raise; reuse answers Reuse(providers, exclude) and reloads via POST /api/location/reload on the pane's server whatever auto says, before dispatch types /clear; exclude is the agent_id before the reload (None when plan AB M16 showed lean-ctx surviving it); no session is bound in reuse -- plan D binds in dispatch.await_task; plan D collects with /activity at '# part D: collect with /activity here' in refresh_llm.")
@phase-end

@phase "task-9"
## Task 9: `dispatch` — `hooks.launch`, `hooks.reuse`, `providers_cfg`, Schlüssel `providers`

**Files:** Modify `lean_herdr/dispatch.py`, `tests/test_dispatch.py`.

**Consumes:** Task 8 (`hooks.launch`, `hooks.reuse`, `Reuse`, `wait_for_agent_id(exclude=)`; bei Task 8,
Schritt 5 ohne `exclude`); Task 2 (`providers_settings`, `ProvidersSettings`); die Stellen, die Plan AB in
`dispatch()` hinterlassen hat (`@symbol dispatch` lesen): im Zweig „vorhandener Agent“ nach der
Blockade-Prüfung die Zeile `opencode.clear(herdr, req.kind, name)`, im Zweig „neuer Pane“ die
Kommentarzeilen `# opencode only: a password and a port for the pane's server. The config` /
`# path rides on the split's env below; the password never does.`, dann `launch = opencode.NO_SERVER` /
`if req.kind == "opencode":` / `launch = opencode.prepare(name, opencode.config_path(req.role))`, am Ende
`agent_id = waiter(herdr, name, registry_path=registry_path, timeout_s=cfg.ready_timeout_s)` und die zwei
Rückgaben `no_agent_id` und Erfolg; `_build` (`@symbol _build`) mit dem Aufruf `dispatch(`. Aus Plan AB in
`tests/test_dispatch.py`: `world`, `run_dispatch`, `req`, `registry`, `ROOT`, `AGENT_ID`, `opencode_module`,
`CONFIG_ENV`, `_write_config`, `BUILDER_CONFIG`, `BUILD_ARGS`, `_line`, `_no_launch`, `write_role_fixture` und
die Fixture `opencode_server` (`tests/conftest.py`: jeder Port aus `opencode.free_port` führt zu einem
`StubServer`). Spec §6.5 („Wiederverwendeter Pane“), §8, §9 (`dispatch`), D10, D16, D27.

**Interfaces — Produces:**
- `dispatch(req, *, herdr, root, cwd=None, registry_path=None, waiter=wait_for_agent_id, settings=None,
  providers_cfg: ProvidersSettings | None = None) -> dict[str, Any]`
- Antwort zusätzlich `"providers": {"refresh", "reload", "top"}` — nur wenn `hooks` eine Rückmeldung gab
  (opencode mit `openrouter/`-Modell), in der Erfolgs- und der `no_agent_id`-Antwort; `ok` bleibt davon
  unberührt.
- Wiederverwendeter opencode-Worker: Blockade-Prüfung, dann `hooks.reuse(...)` (Nachladen über
  `location/reload`), dann `opencode.clear(herdr, req.kind, name)` (Session-Datei löschen, `/clear` tippen);
  der Waiter bekommt `exclude=reused.exclude`.
- `_build` reicht `providers_settings(raw)` als `providers_cfg` an `dispatch()`; ein ungültiger Block ist
  `config_error:` vor jedem Start.

### Schritt 1 — Tests zuerst

`tests/test_dispatch.py`:

1. Importe ergänzen: `from lean_herdr.providers.hooks import Reuse`, und im Block `from lean_herdr.settings import (`
   den Namen `ProvidersSettings,` (alphabetisch vor `RoleSettings,`). `opencode_module` und `CONFIG_ENV` stehen
   seit Plan AB in der Datei; kein zweiter Import von `lean_herdr.opencode`.
2. Ans Ende der Datei anhängen:

       # -- the provider choice (plan C) ------------------------------------------

       OR_MODEL = "openrouter/deepseek/deepseek-v3.2"
       FEEDBACK = {"refresh": "written", "reload": None, "top": "gmicloud/fp8"}
       EXISTING = {"name": "builder", "pane_id": "w1:p6", "agent_status": "idle"}
       HOOK_CONFIG = Path("/data/opencode/builder.json")


       def or_request(kind: str = "opencode") -> DispatchRequest:
           return req(kind=kind, model=OR_MODEL)


       def hooked_launch(monkeypatch, feedback: dict | None) -> list[tuple]:
           """`hooks.launch` handing out a real launch -- its port leads to `opencode_server`."""
           seen: list[tuple] = []

           def launch(root, agent, role, model, providers_cfg, **kwargs):
               seen.append((root, agent, role, model, providers_cfg, kwargs))
               return opencode_module.prepare(agent, HOOK_CONFIG), feedback

           monkeypatch.setattr("lean_herdr.providers.hooks.launch", launch)
           return seen


       def test_a_new_opencode_pane_starts_through_the_provider_hook(world, opencode_server, monkeypatch):
           seen = hooked_launch(monkeypatch, dict(FEEDBACK))
           cfg = ProvidersSettings(auto=True)
           result = run_dispatch(world, reg=registry(), request=or_request(), providers_cfg=cfg)
           assert result["ok"] is True, result
           assert result["providers"] == FEEDBACK
           assert seen == [(ROOT, "builder", "builder", OR_MODEL, cfg, {})]
           h_proc, _ = world
           assert h_proc.called_with("--env", f"{CONFIG_ENV}={HOOK_CONFIG}"), h_proc.flat()


       def test_the_provider_feedback_rides_on_no_agent_id_too_and_never_sets_ok(
           world, opencode_server, monkeypatch
       ):
           hooked_launch(monkeypatch, dict(FEEDBACK))
           result = run_dispatch(world, reg=registry(), request=or_request(), agent_id=None)
           assert result["ok"] is False and result["error"] == "no_agent_id"
           assert result["providers"] == FEEDBACK


       def test_an_opencode_pane_without_an_openrouter_model_carries_no_providers_key(
           world, opencode_server
       ):
           result = run_dispatch(world, reg=registry(), request=req(kind="opencode"))
           assert result["ok"] is True and "providers" not in result


       def test_a_claude_pane_never_asks_the_provider_hook(world, monkeypatch):
           monkeypatch.setattr(
               "lean_herdr.providers.hooks.launch",
               lambda *a, **k: pytest.fail("claude has no provider order"),
           )
           result = run_dispatch(world, reg=registry())
           assert result["ok"] is True and "providers" not in result


       def reusing(world, monkeypatch, answer):
           """An existing `builder` in the listing, and `hooks.reuse` answering `answer`."""
           h_proc, _ = world
           h_proc.replies = {("agent", "list"): {"result": {"agents": [dict(EXISTING)]}}}
           seen: list[dict] = []

           def reuse(herdr, entry, role, model, providers_cfg, *, registry_path):
               seen.append(
                   {
                       "entry": dict(entry),
                       "role": role,
                       "model": model,
                       "cfg": providers_cfg,
                       "registry_path": registry_path,
                       "typed_before": [c for c in h_proc.calls if c[1:3] == ["agent", "prompt"]],
                   }
               )
               return answer

           monkeypatch.setattr("lean_herdr.providers.hooks.reuse", reuse)
           return seen


       def test_a_reused_opencode_worker_passes_the_reuse_hook_and_is_cleared(world, monkeypatch):
           answer = Reuse({"refresh": "auto_off", "reload": None, "top": "a/fp8"}, None)
           seen = reusing(world, monkeypatch, answer)
           waited: list[dict] = []
           result = run_dispatch(
               world,
               reg=registry(),
               request=or_request(),
               waiter=lambda *a, **kw: (waited.append(kw), AGENT_ID)[1],
           )
           h_proc, path = world
           assert seen == [
               {
                   "entry": EXISTING,
                   "role": "builder",
                   "model": OR_MODEL,
                   "cfg": None,
                   "registry_path": path,
                   "typed_before": [],
               }
           ]
           assert result["providers"] == answer.providers
           assert any("/clear" in call for call in h_proc.calls), h_proc.flat()
           assert waited[0]["exclude"] is None


       def test_the_reload_comes_before_the_clear_and_the_waiter_passes_over_the_old_id(
           world, monkeypatch
       ):
           """`location/reload` answers once the server rebuilt its locations; /clear only then."""
           answer = Reuse({"refresh": "written", "reload": "reloaded", "top": "b/fp8"}, "mcp-old")
           seen = reusing(world, monkeypatch, answer)
           waited: list[dict] = []
           result = run_dispatch(
               world,
               reg=registry(),
               request=or_request(),
               waiter=lambda *a, **kw: (waited.append(kw), AGENT_ID)[1],
           )
           h_proc, _ = world
           assert result["ok"] is True and result["providers"]["reload"] == "reloaded"
           assert seen[0]["typed_before"] == [], "nothing is typed before the reload"
           typed = [c[3:5] for c in h_proc.calls if c[1:3] == ["agent", "prompt"]]
           assert typed == [["builder", "/clear"]]
           assert waited[0]["exclude"] == "mcp-old"


       def test_the_reuse_hook_gets_the_default_registry_without_an_injected_one(world, monkeypatch):
           seen = reusing(world, monkeypatch, Reuse(None, None))
           h_proc, _ = world
           dispatch(
               or_request(),
               herdr=Herdr(runner=h_proc),
               root=ROOT,
               waiter=lambda *a, **kw: AGENT_ID,
           )
           assert seen[0]["registry_path"] == dispatch_module.default_registry_path()


       def test_a_blocked_worker_never_reaches_the_reuse_hook(world, monkeypatch):
           """The hardening's block check stays first: no refresh, no reload, no clear (spec 1.2 D27)."""
           h_proc, _ = world
           h_proc.replies = {
               ("agent", "list"): {"result": {"agents": [dict(EXISTING, agent_status="blocked")]}},
               ("agent", "read"): "Allow this command?\n",
           }
           monkeypatch.setattr(
               "lean_herdr.providers.hooks.reuse", lambda *a, **k: pytest.fail("no reuse while blocked")
           )
           result = run_dispatch(
               world,
               reg=registry(),
               request=or_request(),
               waiter=lambda *a, **kw: pytest.fail("no waiter for a worker in a dialog"),
           )
           assert result["error"] == "agent_blocked"
           assert not any("/clear" in call for call in h_proc.calls), h_proc.flat()


       def test_a_reused_claude_worker_skips_the_reuse_hook(world, monkeypatch):
           h_proc, _ = world
           h_proc.replies = {("agent", "list"): {"result": {"agents": [dict(EXISTING)]}}}
           monkeypatch.setattr(
               "lean_herdr.providers.hooks.reuse",
               lambda *a, **k: pytest.fail("claude has no provider order"),
           )
           result = run_dispatch(world, reg=registry(), request=or_request(kind="claude"))
           assert result["ok"] is True and "providers" not in result
           assert any("/clear" in call for call in h_proc.calls), h_proc.flat()


       def test_the_build_mode_hands_dispatch_the_providers_block(monkeypatch, tmp_path, capsys):
           root = tmp_path / "repo"
           _write_config(root, BUILDER_CONFIG + "\n[providers]\nauto = true\nmin_uptime = 95\n")
           write_role_fixture(root, "builder")
           seen: dict = {}

           def spy(request, **kwargs):
               seen.update(kwargs)
               return {"ok": True, "pane": "w1:p6", "agent_id": AGENT_ID}

           monkeypatch.setattr("lean_herdr.dispatch.dispatch", spy)
           _line(BUILD_ARGS, root, monkeypatch, capsys)
           assert seen["providers_cfg"] == ProvidersSettings(auto=True, min_uptime=95.0)


       def test_a_broken_providers_block_is_a_config_error_before_any_start(monkeypatch, tmp_path, capsys):
           root = tmp_path / "repo"
           _write_config(root, BUILDER_CONFIG + "\n[providers]\nswitch_tolerance = 1\n")
           write_role_fixture(root, "builder")
           _no_launch(monkeypatch)
           answer = _line(BUILD_ARGS, root, monkeypatch, capsys)
           assert answer["ok"] is False
           assert answer["error"].startswith("config_error: providers.switch_tolerance"), answer

Run: `uv run pytest -q tests/test_dispatch.py -k "provider or reuse or reload or blocked_worker_never or claude_worker_skips"`
— Expected: FAIL (`dispatch() got an unexpected keyword argument 'providers_cfg'`, kein Schlüssel `providers`).

### Schritt 2 — `lean_herdr/dispatch.py`

1. Im Block `from lean_herdr.settings import (` die Namen `ProvidersSettings,` (vor `RoleSettings,`) und
   `providers_settings,` (vor `read_settings,`) ergänzen.
2. Signatur von `dispatch`: nach `settings: RoleSettings | None = None,` einfügen:

           providers_cfg: ProvidersSettings | None = None,

3. Im Rumpf direkt vor `existing = next(` einfügen:

           # On the call, never at module level (spec 1.3): `report` imports this module on
           # every worker step. `feedback` answers only for opencode on an `openrouter/` model.
           from lean_herdr.providers import hooks

           feedback: dict[str, Any] | None = None
           exclude: str | None = None

4. Zweig „vorhandener Agent“: die Zeile `opencode.clear(herdr, req.kind, name)` ersetzen durch (die zwei
   Kommentarzeilen darüber bleiben):

               if req.kind == "opencode":
                   # A changed target order reloads the pane's server first (spec 6.5): the reload
                   # answers once the locations are rebuilt, so the session after /clear starts on
                   # the new services. lean-ctx starts anew with it -- `exclude` is its old agent_id.
                   registry = registry_path if registry_path is not None else default_registry_path()
                   reused = hooks.reuse(
                       herdr, existing, req.role, req.model, providers_cfg, registry_path=registry
                   )
                   feedback, exclude = reused.providers, reused.exclude
               opencode.clear(herdr, req.kind, name)

5. Zweig „neuer Pane“: die zwei Kommentarzeilen `# opencode only: a password and a port for the pane's server. The config` /
   `# path rides on the split's env below; the password never does.` ersetzen durch

               # opencode only: a password and a port for the pane's server, and the role's
               # target order (spec 6.5). The config path rides on the split's env below; the
               # password never does.

   und die Zeile `launch = opencode.prepare(name, opencode.config_path(req.role))` durch

                   launch, feedback = hooks.launch(root, name, req.role, req.model, providers_cfg)

6. Das Ende von `dispatch` — die Zeile `agent_id = waiter(herdr, name, registry_path=registry_path, timeout_s=cfg.ready_timeout_s)`
   und die zwei Zeilen danach (`if not agent_id:` / `return _result(False, pane, None, error="no_agent_id")`) —
   ersetzen durch (der lange Kommentar vor der letzten Rückgabe bleibt):

           extra = {} if feedback is None else {"providers": feedback}
           agent_id = waiter(
               herdr, name, registry_path=registry_path, timeout_s=cfg.ready_timeout_s, exclude=exclude
           )
           if not agent_id:
               return _result(False, pane, None, error="no_agent_id", **extra)

   und die letzte Zeile `return _result(True, pane, agent_id, agent=name)` →
   `return _result(True, pane, agent_id, agent=name, **extra)`.
7. `_build`: im Aufruf `dispatch(` nach `settings=settings,` einfügen (der Aufruf endet mit `cwd=root,` /
   `settings=settings,` / `)`; `main` hat eine zweite Zeile `settings=settings,`, die bleibt):

               providers_cfg=providers_settings(raw),

Run: `uv run pytest -q tests/test_dispatch.py tests/test_dispatch_await.py tests/test_dispatch_prereview.py tests/test_dispatch_uncovered_paths.py tests/providers/test_imports.py`
— Expected: PASS (auch `test_the_worker_path_loads_nothing_of_the_package`: `hooks` wird erst im Aufruf geladen;
und die Tests aus Plan AB mit einem opencode-Worker auf `openrouter/`-Modell, die jetzt durch den echten
`hooks.launch` bzw. `hooks.reuse` laufen).

### Schritt 3 — bedingt: ohne `exclude` (Task 8, Schritt 5)

Nur, wenn Task 8 seinen Schritt 5 genommen hat (`wait_for_agent_id` ohne `exclude`):

1. `lean_herdr/dispatch.py`: die Zeile `exclude: str | None = None` aus Schritt 2.3 löschen; in Schritt 2.4
   `feedback, exclude = reused.providers, reused.exclude` durch `feedback = reused.providers` ersetzen und im
   Kommentar darüber den letzten Satz ``lean-ctx starts anew with it -- `exclude` is its old agent_id.``
   streichen (die Zeile endet dann mit `# the new services.`); in Schritt 2.6 die drei Zeilen
   `agent_id = waiter(` …`)` durch
   `agent_id = waiter(herdr, name, registry_path=registry_path, timeout_s=cfg.ready_timeout_s)` ersetzen.
2. `tests/test_dispatch.py`: in `test_a_reused_opencode_worker_passes_the_reuse_hook_and_is_cleared` die
   Zeile `assert waited[0]["exclude"] is None` löschen; in
   `test_the_reload_comes_before_the_clear_and_the_waiter_passes_over_the_old_id` `"mcp-old"` im `Reuse(`
   durch `None` ersetzen, die Zeile `assert waited[0]["exclude"] == "mcp-old"` löschen und den Test in
   `test_the_reload_comes_before_the_clear` umbenennen.
3. Run: den Befehl vom Ende von Schritt 2 — Expected: PASS.

### Schritt 4 — Messen, prüfen, committen

@call loc("dispatch")

Expected zusätzlich: `dispatch` ≤ 692. Sonst vor dem Commit Logik nach `providers/hooks.py` ziehen (etwa die
Auflösung des Registry-Pfads in `hooks.reuse`).

@call verify(lean_herdr/dispatch.py tests/test_dispatch.py)
@call py_gate(lean_herdr/dispatch.py tests/test_dispatch.py)
@call commit("lean_herdr/dispatch.py tests/test_dispatch.py", "feat(dispatch): start and reuse opencode workers through the provider hooks, reload before /clear")
@phase-end

@phase "task-10"
## Task 10: `workspace` und `handlers` — Orchestrator über `hooks.launch`, `refresh_llm` in `workspace up`

**Files:** Modify `lean_herdr/workspace.py`, `lean_herdr/handlers.py`, `tests/test_workspace.py`,
`tests/test_handlers.py`.

**Consumes:** Task 8 (`hooks.launch`, `hooks.refresh_llm`); Task 2 (`providers_settings`); die Stellen, die
Plan AB in `start_orchestrator` hinterlassen hat (`@symbol start_orchestrator` lesen):
`launch = opencode.NO_SERVER` / `if kind == "opencode":` /
`launch = opencode.prepare(ORCHESTRATOR_AGENT, opencode.config_path("orchestrator"))`, danach `pane_split`
(nur mit `launch.env`), `pane_run(launch.setup)`, `opencode.start(…, role=OPENCODE_ORCHESTRATOR, model=model,
cwd=root, retry=retry_on_hang, verify_timeout_s=ready_timeout_s, …)` und die drei Rückgaben nach dem Start
(Startfehler, `no_agent_id`, Erfolg); `workspace_up` (`@symbol workspace_up`, der Block ab
`if not models.auto:`); `handle_bootstrap` (`@symbol handle_bootstrap`, der Aufruf `start_orchestrator(`).
Aus Plan AB in `tests/test_workspace.py`: `herdr_with`, `core`, `FOUND`, `CONFIG`, `_write_config`, `ROOT` und
die autouse-Fixture `_server` (jeder Port aus `opencode.free_port` führt zu einem `StubServer`); in
`tests/test_handlers.py`: `world`, `cfg`, `project`. Spec §6.1 (wer `[providers]` liest), §6.5.

**Interfaces — Produces:**
- `start_orchestrator(..., waiter=..., providers_cfg: ProvidersSettings | None = None,
  refresh_providers: bool = True)`; Antwort nach dem Start zusätzlich `"providers": {…}`, wenn `hooks` eine
  Rückmeldung gab
- `workspace_up` liest `[providers]` vor dem Start (ungültig → `SettingsError` → `config_error:`), reicht
  `providers_cfg` weiter und hängt bei `[providers].auto` — unabhängig von `[models].auto`, nach dem
  Katalog-Check — `"providers_llm": {"llm:<slug>": <Grund>, …}` an
- `handle_bootstrap` reicht `providers_cfg=providers_settings(data)` und `refresh_providers=False`

### Schritt 1 — Tests zuerst

`tests/test_workspace.py`:

1. Importe: `from lean_herdr import opencode, workspace`, `Path`, `CONFIG_ENV` und `FOUND` stehen seit Plan AB
   in der Datei; die Zeile `from lean_herdr.settings import OVERLAY_PATH, SETTINGS_PATH, SettingsError, WorkspaceSettings`
   ersetzen durch

       from lean_herdr.settings import (
           OVERLAY_PATH,
           SETTINGS_PATH,
           ProvidersSettings,
           SettingsError,
           WorkspaceSettings,
       )

2. Ans Ende anhängen:

       # -- the provider choice (plan C) ------------------------------------------

       HOOK_CONFIG = Path("/data/opencode/orchestrator.json")
       FEEDBACK = {"refresh": "auto_off", "reload": None, "top": "z-ai/fp8"}


       def hooked(monkeypatch) -> list[tuple]:
           """`hooks.launch` handing out a real launch -- its port leads to the autouse StubServer."""
           seen: list[tuple] = []

           def launch(root, agent, role, model, providers_cfg, **kwargs):
               seen.append((root, agent, role, model, providers_cfg, kwargs))
               return opencode.prepare(agent, HOOK_CONFIG), dict(FEEDBACK)

           monkeypatch.setattr("lean_herdr.providers.hooks.launch", launch)
           return seen


       def test_an_opencode_orchestrator_starts_through_the_provider_hook(monkeypatch):
           herdr, proc = herdr_with(monkeypatch, FOUND)
           seen = hooked(monkeypatch)
           cfg = ProvidersSettings(auto=True)
           answer = core(herdr, model="openrouter/z-ai/glm-4.6", providers_cfg=cfg)
           assert answer["ok"] is True, answer
           assert answer["providers"] == FEEDBACK
           assert seen == [
               (ROOT, "orch", "orchestrator", "openrouter/z-ai/glm-4.6", cfg, {"refresh": True})
           ]
           assert proc.called_with("--env", f"{CONFIG_ENV}={HOOK_CONFIG}"), proc.flat()


       def test_the_keystroke_asks_the_hook_to_rank_nothing(monkeypatch):
           herdr, _ = herdr_with(monkeypatch, FOUND)
           seen = hooked(monkeypatch)
           core(herdr, retry_on_hang=False, refresh_providers=False)
           assert seen[0][5] == {"refresh": False}


       def test_a_claude_orchestrator_never_asks_the_provider_hook(monkeypatch):
           herdr, _ = herdr_with(monkeypatch, FOUND)
           monkeypatch.setattr(
               "lean_herdr.providers.hooks.launch",
               lambda *a, **k: pytest.fail("claude has no provider order"),
           )
           answer = core(herdr, kind="claude", model="opus")
           assert answer["ok"] is True and "providers" not in answer


       PROVIDERS_ON = CONFIG + "\n[providers]\nauto = true\n"


       def test_up_with_providers_auto_ranks_the_llm_models_even_without_models_auto(
           monkeypatch, tmp_path
       ):
           _write_config(tmp_path, PROVIDERS_ON)
           herdr, _ = herdr_with(monkeypatch, {})
           seen: dict = {}
           asked: list = []
           monkeypatch.setattr(
               workspace, "start_orchestrator", lambda **kw: (seen.update(kw), {"ok": True})[1]
           )

           def boom(**_kwargs):
               raise AssertionError("[models].auto is off; the catalogue must not be asked")

           monkeypatch.setattr("lean_herdr.catalog.check", boom)
           monkeypatch.setattr(
               "lean_herdr.providers.hooks.refresh_llm",
               lambda root, cfg: (asked.append((root, cfg)), {"llm:a/m": "written"})[1],
           )
           answer = workspace.workspace_up(root=tmp_path, herdr=herdr)
           assert answer == {"ok": True, "providers_llm": {"llm:a/m": "written"}}
           assert seen["providers_cfg"] == ProvidersSettings(auto=True)
           assert asked == [(tmp_path, ProvidersSettings(auto=True))]


       def test_up_without_providers_auto_ranks_nothing(monkeypatch, tmp_path):
           _write_config(tmp_path, CONFIG)
           herdr, _ = herdr_with(monkeypatch, {})
           monkeypatch.setattr(workspace, "start_orchestrator", lambda **kw: {"ok": True})
           monkeypatch.setattr(
               "lean_herdr.providers.hooks.refresh_llm",
               lambda *a, **k: pytest.fail("[providers].auto is off"),
           )
           assert workspace.workspace_up(root=tmp_path, herdr=herdr) == {"ok": True}


       def test_up_with_both_autos_asks_the_catalogue_before_the_providers(monkeypatch, tmp_path):
           _write_config(tmp_path, PROVIDERS_ON + "\n[models]\nauto = true\n")
           herdr, _ = herdr_with(monkeypatch, {})
           order: list[str] = []
           monkeypatch.setattr(
               workspace, "start_orchestrator", lambda **kw: (order.append("start"), {"ok": True})[1]
           )
           monkeypatch.setattr(
               "lean_herdr.catalog.check",
               lambda **kw: (
                   order.append("catalogue"),
                   {"written": False, "model": None, "reason": "fresh"},
               )[1],
           )
           monkeypatch.setattr(
               "lean_herdr.providers.hooks.refresh_llm",
               lambda *a, **k: (order.append("providers"), {})[1],
           )
           answer = workspace.workspace_up(root=tmp_path, herdr=herdr)
           assert order == ["start", "catalogue", "providers"]
           assert answer["models"]["reason"] == "fresh" and answer["providers_llm"] == {}


       def test_a_broken_providers_block_stops_up_before_anything_starts(monkeypatch, tmp_path):
           _write_config(tmp_path, CONFIG + "\n[providers]\nmin_uptime = 101\n")
           herdr, _ = herdr_with(monkeypatch, {})

           def boom(**kwargs):
               raise AssertionError("a broken [providers] must stop `up` before the start")

           monkeypatch.setattr(workspace, "start_orchestrator", boom)
           with pytest.raises(SettingsError, match="providers.min_uptime"):
               workspace.workspace_up(root=tmp_path, herdr=herdr)

`tests/test_handlers.py`:

1. Importe: `from lean_herdr.settings import SETTINGS_PATH, ProvidersSettings` ergänzen.
2. Ans Ende anhängen:

       def test_the_keystroke_hands_the_providers_block_and_ranks_nothing(world, monkeypatch):
           _, _, tmp_path = world
           seen: list[dict] = []
           monkeypatch.setattr(
               "lean_herdr.workspace.start_orchestrator",
               lambda **kwargs: (seen.append(kwargs), {"ok": True})[1],
           )
           handlers.handle_bootstrap(
               cfg(
                   tmp_path,
                   HERDR_PLUGIN_EVENT_JSON=json.dumps(
                       {"workspace_id": "w2", "workspace": {"cwd": "/repo"}}
                   ),
               )
           )
           assert seen[0]["refresh_providers"] is False
           assert seen[0]["providers_cfg"] == ProvidersSettings()


       def test_a_broken_providers_block_is_a_notification_at_the_keystroke(world, monkeypatch):
           h_proc, _, tmp_path = world
           config = project(tmp_path) / SETTINGS_PATH
           config.parent.mkdir(parents=True, exist_ok=True)
           config.write_text("[providers]\nauto = 1\n", encoding="utf-8")
           monkeypatch.setattr(
               "lean_herdr.workspace.start_orchestrator",
               lambda **kw: pytest.fail("no start past a broken [providers]"),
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
           assert "providers.auto" in " ".join(note), note

Run: `uv run pytest -q tests/test_workspace.py tests/test_handlers.py` — Expected: FAIL (`unexpected keyword
argument 'providers_cfg'`, kein `providers_llm`).

### Schritt 2 — `lean_herdr/workspace.py`

1. Im Block `from lean_herdr.settings import (` die Namen `ProvidersSettings,` (vor `SettingsError,`) und
   `providers_settings,` (vor `read_settings,`) ergänzen.
2. Signatur von `start_orchestrator`: nach `waiter: Callable[..., str | None] = wait_for_agent_id,` einfügen:

           providers_cfg: ProvidersSettings | None = None,
           refresh_providers: bool = True,

   und im Docstring als letzten Absatz anfügen:

           `providers_cfg` and `refresh_providers` reach the provider choice (spec 6.5): an
           opencode orchestrator on an `openrouter/` model loads its role's target order, and
           `up` may re-rank it first -- the keystroke never does.

3. Die zwei Zeilen `if kind == "opencode":` / `launch = opencode.prepare(ORCHESTRATOR_AGENT, opencode.config_path("orchestrator"))`
   ersetzen durch:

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

4. In den drei Rückgaben nach `opencode.start(` — dem Dict unter `if not started["ok"]:`, dem `no_agent_id`-Dict
   und dem Erfolgs-Dict — jeweils als letzten Eintrag `**extra,` ergänzen.
5. `workspace_up`: nach `llm_cfg = llm_settings(data)` einfügen:

           # `[providers]` likewise, before the start: a broken block is `config_error:`.
           providers = providers_settings(data)

   im Aufruf `start_orchestrator(` nach `ready_timeout_s=role.ready_timeout_s,` einfügen:
   `providers_cfg=providers,`
6. `workspace_up`: den Teil ab `if not models.auto:` bis zum Ende der Funktion ersetzen durch (die zwei
   Kommentarblöcke über dem Katalog-Import bleiben, eingerückt in das `if`):

           if models.auto:
               # AFTER the start, never before: `up` opens the working day, and a
               # price comparison must not stand between the operator and a running
               # orchestrator. Merged in additively -- `ok` belongs to the start
               # alone, and a catalogue that did not answer is not a failed `up`.
               #
               # Imported on the call, like `initcmd` above it and for the same
               # reason: `catalog` reaches urllib, llm AND dispatch, and the common
               # path -- `auto` off, the default -- returns above without paying for
               # any of it.
               from lean_herdr.catalog import check
               from lean_herdr.llm import GENERATE_EFFORT, PREREVIEW_EFFORT

               result = {
                   **result,
                   "models": check(
                       root=base,
                       settings=models,
                       efforts=(
                           llm_cfg.effort or GENERATE_EFFORT,
                           llm_cfg.prereview_effort or PREREVIEW_EFFORT,
                       ),
                   ),
               }
           if providers.auto:
               # Independent of `[models].auto`, and after it: the catalogue may just have
               # moved `[llm].model`, and the ranking should see the model that runs now.
               from lean_herdr.providers.hooks import refresh_llm

               result = {**result, "providers_llm": refresh_llm(base, providers)}
           return result

### Schritt 3 — `lean_herdr/handlers.py`

1. Im Block `from lean_herdr.settings import (` den Namen `providers_settings,` (vor `read_settings,`) ergänzen.
2. Im Aufruf `start_orchestrator(` in `handle_bootstrap` nach `retry_on_hang=False,` einfügen:

                   providers_cfg=providers_settings(data),
                   # The keystroke loads the target order there is and ranks nothing (spec 6.5).
                   refresh_providers=False,

Run: `uv run pytest -q tests/test_workspace.py tests/test_handlers.py` — Expected: PASS.

### Schritt 4 — Messen, prüfen, committen

@call loc("workspace handlers")
@call verify(lean_herdr/workspace.py lean_herdr/handlers.py tests/test_workspace.py tests/test_handlers.py)
@call py_gate(lean_herdr/workspace.py lean_herdr/handlers.py tests/test_workspace.py tests/test_handlers.py)
@call commit("lean_herdr/workspace.py lean_herdr/handlers.py tests/test_workspace.py tests/test_handlers.py", "feat(workspace): start the orchestrator through the provider hook and rank the llm models at up")
@phase-end

@phase "task-11"
## Task 11: `llm.py` sendet `provider`; `workspace check` meldet Key und `store_version`; Importtests

**Files:** Modify `lean_herdr/llm.py`, `lean_herdr/checkcmd.py`, `tests/test_llm.py`, `tests/test_checkcmd.py`,
`tests/providers/test_imports.py`.

**Consumes:** Task 3 (`store.read_provider`, `store.connect`, `store.path`); Task 8 (`hooks.check`); Task 2
(`providers_settings`); `llm.complete` (`lean_herdr/llm.py:243-309`, der Aufruf `request(` mit
`body=json.dumps({…})`); `checkcmd._config_errors` (`lean_herdr/checkcmd.py:515-541`) und
`checkcmd.workspace_check` (`lean_herdr/checkcmd.py:777-806`). Spec §3 (Leser `llm.py`), §6.5 (`llm.py`,
`checkcmd`), §8, §9 (`llm`, Importe, `checkcmd`).

**Interfaces — Produces:**
- `llm._provider(model: str) -> dict[str, Any] | None` — die Soll-Rangfolge von `llm:<model>`, nie eine Ausnahme
- `llm.complete` sendet zusätzlich `"provider": {…}`, wenn es eine Zeile gibt; sonst den Request wie bisher
- `workspace check`: `config_error:` für einen ungültigen `[providers]`-Block; Warnungen aus `hooks.check`

### Schritt 1 — Tests zuerst

`tests/test_llm.py`, ans Ende anhängen:

    # -- the provider choice (plan C) ----------------------------------------------


    def stored_order(consumer: str, model: str, provider: dict) -> None:
        from lean_herdr.providers import store

        con = store.connect()
        with store.transaction(con):
            store.upsert_consumer(
                con,
                {
                    "consumer": consumer,
                    "model": model,
                    "top_tag": provider["order"][0],
                    "provider_json": json.dumps(provider),
                    "mix_json": "{}",
                    "predicted_price": 0.1,
                    "written_at": 1.0,
                },
            )
        con.close()


    def test_the_request_carries_the_target_order_of_its_model(no_store):
        provider = {"order": ["novita/fp8"], "allow_fallbacks": True}
        stored_order("llm:some/model", "some/model", provider)
        spy = SpyRequest(answer("feat(x): y"))
        llm.complete(
            "prompt",
            effort="minimal",
            model="some/model",
            request=spy,
            env={openrouter.KEY_ENV: "k"},
            auth_path=no_store,
        )
        assert spy.json_body()["provider"] == provider


    def test_a_row_of_another_model_is_not_sent(no_store):
        stored_order("llm:other/model", "other/model", {"order": ["x/fp8"], "allow_fallbacks": True})
        spy = SpyRequest(answer("feat(x): y"))
        llm.complete(
            "prompt",
            effort="minimal",
            model="some/model",
            request=spy,
            env={openrouter.KEY_ENV: "k"},
            auth_path=no_store,
        )
        assert "provider" not in spy.json_body()


    def test_without_a_store_nothing_changes_and_nothing_is_created(no_store):
        from lean_herdr.providers import store

        spy = SpyRequest(answer("feat(x): y"))
        got = llm.complete(
            "prompt",
            effort="minimal",
            model="some/model",
            request=spy,
            env={openrouter.KEY_ENV: "k"},
            auth_path=no_store,
        )
        assert got == "feat(x): y"
        assert "provider" not in spy.json_body()
        assert not store.path().exists(), "the commit path never creates the store"


    def test_a_broken_store_changes_nothing(no_store):
        from lean_herdr.providers import store

        store.path().parent.mkdir(parents=True, exist_ok=True)
        store.path().write_bytes(b"not a database at all " * 10)
        spy = SpyRequest(answer("feat(x): y"))
        got = llm.complete(
            "prompt",
            effort="minimal",
            model="some/model",
            request=spy,
            env={openrouter.KEY_ENV: "k"},
            auth_path=no_store,
        )
        assert got == "feat(x): y"
        assert "provider" not in spy.json_body()


    def test_a_reader_that_raises_costs_the_field_and_nothing_else(no_store, monkeypatch):
        def boom(*_a, **_kw):
            raise RuntimeError("anything at all")

        monkeypatch.setattr("lean_herdr.providers.store.read_provider", boom)
        spy = SpyRequest(answer("feat(x): y"))
        got = llm.complete(
            "prompt",
            effort="minimal",
            model="some/model",
            request=spy,
            env={openrouter.KEY_ENV: "k"},
            auth_path=no_store,
        )
        assert got == "feat(x): y" and "provider" not in spy.json_body()

`tests/providers/test_imports.py`, ans Ende anhängen:

    def test_llm_loads_neither_sqlite3_nor_the_package():
        """The commit path starts in every repository on this machine (spec 1.3, 13)."""
        loaded = loaded_after("import lean_herdr.llm")
        assert "sqlite3" not in loaded
        assert of_the_package(loaded) == set()


    def test_opencode_imports_nothing_of_the_package():
        """The dependency runs `providers -> opencode`, never back (spec 1.2 D26)."""
        assert of_the_package(loaded_after("import lean_herdr.opencode")) == set()

`tests/test_checkcmd.py`:

1. Import `import sqlite3` zu den stdlib-Importen.
2. In der Parametrisierung von `test_what_stops_up_or_dispatch_is_an_error` nach dem Eintrag
   `id="the llm table"` einfügen:

               pytest.param(
                   "[providers]\nswitch_tolerance = 1\n",
                   None,
                   "switch_tolerance",
                   id="the providers table",
               ),

3. Ans Ende anhängen:

       def no_openrouter_key(monkeypatch, tmp_path_factory):
           monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
           absent = tmp_path_factory.mktemp("no-auth") / "auth.json"
           monkeypatch.setattr("lean_herdr.openrouter.AUTH_PATH", absent)


       def test_providers_auto_without_a_key_is_named(monkeypatch, repo, snapshot, tmp_path_factory):
           initialised(monkeypatch, repo)
           monkeypatch.setattr("shutil.which", which_stub(False))
           no_openrouter_key(monkeypatch, tmp_path_factory)
           (repo / SETTINGS_PATH).write_text("[providers]\nauto = true\n", encoding="utf-8")
           warnings = workspace_check(root=repo)["warnings"]
           assert any("no OpenRouter key" in w for w in warnings), warnings


       def test_providers_off_asks_for_no_key(monkeypatch, repo, snapshot, tmp_path_factory):
           initialised(monkeypatch, repo)
           monkeypatch.setattr("shutil.which", which_stub(False))
           no_openrouter_key(monkeypatch, tmp_path_factory)
           warnings = workspace_check(root=repo)["warnings"]
           assert not any("OpenRouter key" in w for w in warnings), warnings


       def test_a_newer_store_is_named_as_store_version(monkeypatch, repo, snapshot):
           from lean_herdr.providers import store

           initialised(monkeypatch, repo)
           monkeypatch.setattr("shutil.which", which_stub(False))
           monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test")
           (repo / SETTINGS_PATH).write_text("[providers]\nauto = true\n", encoding="utf-8")
           store.connect().close()
           raw = sqlite3.connect(store.path())
           raw.execute("PRAGMA user_version = 2")
           raw.commit()
           raw.close()
           warnings = workspace_check(root=repo)["warnings"]
           assert any(w.startswith("store_version: ") for w in warnings), warnings

Run: `uv run pytest -q tests/test_llm.py tests/test_checkcmd.py tests/providers/test_imports.py` — Expected: FAIL
(kein Feld `provider`; `switch_tolerance` kein `config_error`; keine Zeile `no OpenRouter key`).

### Schritt 2 — `lean_herdr/llm.py`

1. Vor `def complete(` einfügen:

       def _provider(model: str) -> dict[str, Any] | None:
           """The target order of `llm:<model>` out of lean-herdr.db -- or None, never a raise.

           Imported on the call, and nothing of the package but the store (spec 1.3): the commit
           path pays for sqlite3 only here. No row -- a model that came from $LEAN_HERDR_LLM_MODEL
           alone, a missing, locked or foreign store -- sends the request as it always went.
           """
           try:
               from lean_herdr.providers.store import read_provider

               return read_provider(f"llm:{model}", model)
           except Exception:  # noqa: BLE001 -- a commit never fails over the provider choice
               return None

2. In `complete`: den Aufruf `answer = request(` … `)` so umbauen, dass der Body vorher gebaut wird — direkt
   nach der Key-Prüfung (`if not key or any(char in key for char in '"\\\n\r'):` / `return None`) einfügen:

           payload: dict[str, Any] = {
               "model": model,
               "messages": [{"role": "user", "content": prompt}],
               "reasoning": {"effort": effort},
           }
           provider = _provider(model)
           if provider is not None:
               payload["provider"] = provider

   und im Aufruf `request(` das Argument `body=json.dumps({…}),` (die sieben Zeilen mit `"model"`,
   `"messages"`, `"reasoning"`) ersetzen durch `body=json.dumps(payload),`.

### Schritt 3 — `lean_herdr/checkcmd.py`

1. Im Block `from lean_herdr.settings import (` den Namen `providers_settings,` (vor `read_settings,`) ergänzen.
2. `_config_errors`: nach `llm_settings_layered(root, data)` im `try` einfügen: `providers_settings(data)`
3. `workspace_check`: vor `errors, data, auto = _config_errors(base)` einfügen:

           # On the call (spec 1.3). It reads the store's file header and the key, nothing more.
           from lean_herdr.providers.hooks import check as providers_check

   und in der Summe der Warnungen nach `+ _claude_trust_warnings(base, data)` die Zeile
   `+ providers_check(base, data)` einfügen.

Run: `uv run pytest -q tests/test_llm.py tests/test_checkcmd.py tests/providers/test_imports.py` — Expected: PASS
(auch `test_an_initialised_project_on_a_healthy_machine_is_ok_and_all_current`: ohne `[providers].auto` keine
Zeile).

### Schritt 4 — Messen, prüfen, committen

@call loc("llm checkcmd")
@call verify(lean_herdr/llm.py lean_herdr/checkcmd.py tests/test_llm.py tests/test_checkcmd.py tests/providers/test_imports.py)
@call py_gate(lean_herdr/llm.py lean_herdr/checkcmd.py tests/test_llm.py tests/test_checkcmd.py tests/providers/test_imports.py)
@call commit("lean_herdr/llm.py lean_herdr/checkcmd.py tests/test_llm.py tests/test_checkcmd.py tests/providers/test_imports.py", "feat(llm): send the model's target provider order; check names a missing key and a newer store")
@phase-end

@phase "task-12"
## Task 12: `providers/cli.py` — `lean-herdr providers list | check | apply`

**Files:** Create `lean_herdr/providers/cli.py`, `tests/providers/test_cli.py`. Modify `lean_herdr/cli.py`,
`tests/test_worker_permissions.py`.

**Consumes:** Tasks 6–8 (`rank.rank`, `rank.refresh`, `rank.should_switch`, `hooks.consumers`); Task 3
(`store.consumer_row`, `store.open_loads`, `StoreError`, `StoreVersion`); `dispatch._Parser`/`UsageError` und
das Muster von `catalog.main` (`lean_herdr/catalog.py:341-432`); `cli.VERBS`/`USAGE`/Docstring
(`lean_herdr/cli.py:1-60`); in `tests/test_worker_permissions.py` die Helfer `opencode`, `claude_allow`,
`claude_rules`, `CLAUDE_ROLES` und die Fixture `gate_root`. Spec §6.6, §7.4 (Felder von `list`).

**Interfaces — Produces:**
- `providers.cli.build_parser()`, `providers.cli.main(argv) -> int` (eine JSON-Zeile, Exit 0)
- `providers.cli.run(command, *, root, data, cfg, request=openrouter.request, env=None, auth_path=None,
  herdr=None, db_path=None, now=time.time) -> dict[str, Any]`
- `list`: `{"ok": true, "command": "list", "consumers": [{"consumer", "model", "reason", "top", "target", "mix",
  "endpoints": [ENDPOINT_FIELDS…], "warnings": [], "activity": null}]}`
- `check`: je Verbraucher `{"consumer", "model", "reason", "target", "candidate", "would_switch",
  "predicted_price", "price_now", "reload_pending": [{"agent", "loaded", "target"}], "warnings": [],
  "activity": null}` — `reload_pending` nur für Rollen, nur laufende Agents (Herdr erreichbar), sonst alle
  offenen Zeilen
- `apply`: `{"ok": <alle Gründe written|unchanged>, "command": "apply", "consumers": [{"consumer", "model",
  "reason"}]}`
- `ENDPOINT_FIELDS` = `tag, provider_name, status, quantization, excluded, mix_price, effective_price,
  cost_factor, n_cost, tps_openrouter, perf_requests, tps_own, n_tps, fallback_share, discount,
  discount_since, unknown_override, throughput, latency_s, uptime_30m, uptime_1d` — die Kennzahlen aus
  `Measures()` neutral; Plan D füllt sie, das Format bleibt
- `cli.VERBS["providers"] = "lean_herdr.providers.cli"`
- Plan D dockt an: `# part D: collect with /activity here` (Anfang von `run`), `# part D: warnings and
  activity here` (in `_list_view` und `_check_view`)

### Schritt 1 — Tests zuerst

`tests/providers/test_cli.py`:

    """`lean-herdr providers list | check | apply`: one JSON line, this project's consumers (spec 6.6)."""

    import json

    import pytest

    from lean_herdr import cli, opencode
    from lean_herdr.herdr import Herdr
    from lean_herdr.providers import cli as providers_cli
    from lean_herdr.providers import store
    from lean_herdr.settings import SETTINGS_PATH, ProvidersSettings
    from tests.doubles import FakeProc, which_stub
    from tests.providers.helpers import KEY_ENV, Endpoints, fixture

    DEEPSEEK = "deepseek/deepseek-v3.2"
    GEMINI = "google/gemini-3.8-flash"
    DATA = {
        "roles": {"builder": {"kind": "opencode", "model": "openrouter/" + DEEPSEEK}},
        "llm": {"model": GEMINI},
    }


    def answers() -> Endpoints:
        return Endpoints(
            {
                DEEPSEEK: fixture("deepseek-v3.2-key-2026-09-15.json"),
                GEMINI: fixture("gemini-3.8-flash-2026-09-15.json"),
            }
        )


    def run(command, root, no_auth, db, *, cfg=None, request=None, env=KEY_ENV, herdr=None):
        return providers_cli.run(
            command,
            root=root,
            data=DATA,
            cfg=cfg or ProvidersSettings(),
            request=request or answers(),
            env=env,
            auth_path=no_auth,
            herdr=herdr,
            db_path=db,
            now=lambda: 1_000.0,
        )


    @pytest.fixture
    def herdr_down(monkeypatch):
        monkeypatch.setattr("lean_herdr.herdr.shutil.which", which_stub(False))
        return Herdr(runner=FakeProc())


    def test_list_ranks_every_consumer_of_this_project_and_writes_no_target(
        data_dir, tmp_path, no_auth, no_opencode_db
    ):
        answer = run("list", tmp_path, no_auth, no_opencode_db)
        assert answer["ok"] is True and answer["command"] == "list"
        assert [(c["consumer"], c["model"]) for c in answer["consumers"]] == [
            ("builder", DEEPSEEK),
            ("llm:" + GEMINI, GEMINI),
        ]
        builder = answer["consumers"][0]
        assert builder["top"] == "gmicloud/fp8" and builder["target"] is None
        assert builder["warnings"] == [] and builder["activity"] is None
        first = builder["endpoints"][0]
        assert set(first) == set(providers_cli.ENDPOINT_FIELDS)
        assert (first["tag"], first["tps_openrouter"], first["cost_factor"], first["n_tps"]) == (
            "gmicloud/fp8",
            38.0,
            None,
            0,
        )
        assert builder["endpoints"][-1]["excluded"] == "quantization"
        con = store.connect()
        assert store.consumer_rows(con, "builder") == []
        con.close()
        assert not opencode.config_path("builder").exists()


    def test_apply_writes_every_target_whatever_auto_says(data_dir, tmp_path, no_auth, no_opencode_db):
        answer = run("apply", tmp_path, no_auth, no_opencode_db)
        assert answer == {
            "ok": True,
            "command": "apply",
            "consumers": [
                {"consumer": "builder", "model": DEEPSEEK, "reason": "written"},
                {"consumer": "llm:" + GEMINI, "model": GEMINI, "reason": "written"},
            ],
        }
        assert opencode.config_path("builder").exists()


    def test_apply_fetches_even_a_fresh_stock(data_dir, tmp_path, no_auth, no_opencode_db):
        seen = answers()
        run("list", tmp_path, no_auth, no_opencode_db, request=seen)
        assert len(seen.urls) == 2
        run("apply", tmp_path, no_auth, no_opencode_db, request=seen)
        assert len(seen.urls) == 4


    def test_apply_without_a_key_is_not_ok(data_dir, tmp_path, no_auth, no_opencode_db):
        answer = run("apply", tmp_path, no_auth, no_opencode_db, env={})
        assert answer["ok"] is False
        assert {c["reason"] for c in answer["consumers"]} == {"no_key"}


    def test_check_names_a_running_pane_whose_loaded_order_differs(
        data_dir, tmp_path, no_auth, no_opencode_db, monkeypatch
    ):
        run("apply", tmp_path, no_auth, no_opencode_db)
        con = store.connect()
        with store.transaction(con):
            store.open_load(con, "builder-feat", "builder", DEEPSEEK, "novita/fp8", at=5.0)
            store.open_load(con, "builder-gone", "builder", DEEPSEEK, "novita/fp8", at=5.0)
            store.open_load(con, "builder-same", "builder", DEEPSEEK, "gmicloud/fp8", at=5.0)
        con.close()
        monkeypatch.setattr("lean_herdr.herdr.shutil.which", which_stub(True))
        proc = FakeProc(
            replies={
                ("agent", "list"): {
                    "result": {"agents": [{"name": "builder-feat"}, {"name": "builder-same"}]}
                }
            }
        )
        answer = run("check", tmp_path, no_auth, no_opencode_db, herdr=Herdr(runner=proc))
        builder = answer["consumers"][0]
        assert (builder["target"], builder["candidate"], builder["would_switch"]) == (
            "gmicloud/fp8",
            "gmicloud/fp8",
            False,
        )
        assert builder["predicted_price"] == pytest.approx(builder["price_now"])
        assert builder["reload_pending"] == [
            {"agent": "builder-feat", "loaded": "novita/fp8", "target": "gmicloud/fp8"}
        ]
        assert builder["warnings"] == [] and builder["activity"] is None
        assert answer["consumers"][1]["reload_pending"] == []


    def test_check_writes_no_target_even_when_it_would_switch(
        data_dir, tmp_path, no_auth, no_opencode_db, herdr_down
    ):
        run("apply", tmp_path, no_auth, no_opencode_db)
        before = opencode.config_path("builder").read_bytes()
        answer = run(
            "check",
            tmp_path,
            no_auth,
            no_opencode_db,
            cfg=ProvidersSettings(min_uptime=99.5),
            herdr=herdr_down,
        )
        builder = answer["consumers"][0]
        assert (builder["would_switch"], builder["candidate"], builder["target"]) == (
            True,
            "novita/fp8",
            "gmicloud/fp8",
        )
        assert opencode.config_path("builder").read_bytes() == before


    def test_main_turns_a_broken_block_into_one_config_error_line(monkeypatch, tmp_path, capsys):
        (tmp_path / SETTINGS_PATH).parent.mkdir(parents=True)
        (tmp_path / SETTINGS_PATH).write_text("[providers]\nauto = 1\n", encoding="utf-8")
        monkeypatch.setattr("lean_herdr.providers.cli.canonical_root", lambda *a, **kw: tmp_path)
        assert providers_cli.main(["list"]) == 0
        answer = json.loads(capsys.readouterr().out)
        assert answer["ok"] is False
        assert answer["error"].startswith("config_error: providers.auto"), answer


    def test_main_refuses_an_unknown_command_with_one_line(capsys):
        assert providers_cli.main(["rank"]) == 0
        answer = json.loads(capsys.readouterr().out)
        assert answer["ok"] is False and answer["error"].startswith("usage_error:")


    def test_the_router_knows_the_verb():
        assert cli.VERBS["providers"] == "lean_herdr.providers.cli"
        assert "providers" in cli.USAGE

`tests/test_worker_permissions.py`, nach `test_no_worker_gate_ever_names_the_dispatch_verb` einfügen:

    def test_no_gate_names_the_providers_verb(gate_root):
        """`lean-herdr providers` is the operator's alone (spec 6.6): no agent ranks or applies."""
        for role, block in opencode(gate_root)["agent"].items():
            bash = (block.get("permission") or {}).get("bash") or {}
            named = (
                [key for key in bash if "lean-herdr providers" in key] if isinstance(bash, dict) else []
            )
            assert not named, f"{role} may run the providers verb: {named}"
        named = [rule for rule in claude_allow(gate_root) if "lean-herdr providers" in rule]
        assert not named, f".claude/settings.json: {named}"
        for role in CLAUDE_ROLES:
            named = [
                rule
                for rule in claude_rules(role, "allow", gate_root)
                if "lean-herdr providers" in rule
            ]
            assert not named, f"claude/{role}.json: {named}"

Run: `uv run pytest -q tests/providers/test_cli.py tests/test_cli.py tests/test_worker_permissions.py` —
Expected: FAIL (`ImportError: cannot import name 'cli' from 'lean_herdr.providers'`). Der Rechte-Test besteht
schon jetzt (einzeln: `uv run pytest -q tests/test_worker_permissions.py` — PASS): er hält fest, dass es so
bleibt.

### Schritt 2 — `lean_herdr/providers/cli.py`

    """`lean-herdr providers list | check | apply` -- the operator's view of the provider choice.

    One JSON line on stdout, exit ALWAYS 0, like `models` (spec 6.6). Every command walks this
    project's consumers (spec 6.2); rows of other projects stay untouched. Only the operator runs
    it: no allowlist names this verb, so no agent can rank or apply.

    `list` and `check` write no target order -- a stale stock of endpoints is refreshed as on
    every ranking. `apply` refreshes every consumer with a forced fetch, whatever `auto` says;
    running panes reload at their next reuse (spec 6.5).
    """

    from __future__ import annotations

    import argparse
    import json
    import sqlite3
    import sys
    import time
    from collections.abc import Callable
    from pathlib import Path
    from typing import Any

    from lean_herdr import openrouter
    from lean_herdr.bus import BusError, canonical_root
    from lean_herdr.dispatch import UsageError, _Parser
    from lean_herdr.herdr import Herdr
    from lean_herdr.providers import hooks, rank, store
    from lean_herdr.providers.hooks import Consumer
    from lean_herdr.providers.rank import Candidate, Ranking
    from lean_herdr.settings import (
        SETTINGS_PATH,
        ProvidersSettings,
        SettingsError,
        providers_settings,
        read_settings,
    )

    #: What `list` says about each endpoint (spec 7.4) -- the measures neutral until part D.
    ENDPOINT_FIELDS = (
        "tag",
        "provider_name",
        "status",
        "quantization",
        "excluded",
        "mix_price",
        "effective_price",
        "cost_factor",
        "n_cost",
        "tps_openrouter",
        "perf_requests",
        "tps_own",
        "n_tps",
        "fallback_share",
        "discount",
        "discount_since",
        "unknown_override",
        "throughput",
        "latency_s",
        "uptime_30m",
        "uptime_1d",
    )


    def build_parser() -> argparse.ArgumentParser:
        p = _Parser(
            prog="lean-herdr providers",
            description="Rank, check or apply the OpenRouter endpoints of this project's consumers.",
        )
        p.add_argument("command", choices=("list", "check", "apply"))
        return p


    def _endpoint(candidate: Candidate) -> dict[str, Any]:
        row, measured = candidate.endpoint, candidate.measures
        return {
            "tag": candidate.tag,
            "provider_name": candidate.provider_name,
            "status": candidate.status,
            "quantization": candidate.quantization,
            "excluded": candidate.excluded,
            "mix_price": candidate.mix_price,
            "effective_price": candidate.effective_price,
            "cost_factor": measured.cost_factor,
            "n_cost": measured.n_cost,
            "tps_openrouter": row.get("throughput_p50"),
            "perf_requests": row.get("perf_requests"),
            "tps_own": measured.tps_own,
            "n_tps": measured.n_tps,
            "fallback_share": measured.fallback_share,
            "discount": row.get("discount"),
            "discount_since": measured.discount_since,
            "unknown_override": candidate.unknown_override,
            "throughput": candidate.throughput,
            "latency_s": candidate.latency_s,
            "uptime_30m": row.get("uptime_30m"),
            "uptime_1d": row.get("uptime_1d"),
        }


    def _top(ranking: Ranking) -> str | None:
        return ranking.candidates[0].tag if ranking.provider is not None else None


    def _list_view(con: sqlite3.Connection, consumer: Consumer, ranking: Ranking) -> dict[str, Any]:
        target = store.consumer_row(con, consumer.consumer, consumer.model)
        view = {
            "consumer": consumer.consumer,
            "model": consumer.model,
            "reason": ranking.reason,
            "top": _top(ranking),
            "target": None if target is None else target["top_tag"],
            "mix": ranking.mix,
            "endpoints": [_endpoint(candidate) for candidate in ranking.candidates],
            "warnings": [],
            "activity": None,
        }
        # part D: warnings and activity here
        return view


    def _check_view(
        con: sqlite3.Connection,
        consumer: Consumer,
        ranking: Ranking,
        cfg: ProvidersSettings,
        running: set[str] | None,
    ) -> dict[str, Any]:
        target = store.consumer_row(con, consumer.consumer, consumer.model)
        pending: list[dict[str, Any]] = []
        price_now = None
        if target is not None:
            price_now = next(
                (c.effective_price for c in ranking.candidates if c.tag == target["top_tag"]), None
            )
            if consumer.role is not None:
                for row in store.open_loads(con, consumer.role, consumer.model):
                    if running is not None and row["loader"] not in running:
                        continue
                    if row["top_tag"] != target["top_tag"]:
                        pending.append(
                            {
                                "agent": row["loader"],
                                "loaded": row["top_tag"],
                                "target": target["top_tag"],
                            }
                        )
        view = {
            "consumer": consumer.consumer,
            "model": consumer.model,
            "reason": ranking.reason,
            "target": None if target is None else target["top_tag"],
            "candidate": _top(ranking),
            "would_switch": rank.should_switch(target, ranking, cfg),
            "predicted_price": None if target is None else target["predicted_price"],
            "price_now": price_now,
            "reload_pending": pending,
            "warnings": [],
            "activity": None,
        }
        # part D: warnings and activity here
        return view


    def _running(herdr: Herdr | None) -> set[str] | None:
        """The agent names Herdr lists now -- None when no Herdr answers: then every open row counts."""
        client = herdr if herdr is not None else Herdr()
        if not client.is_available():
            return None
        return {str(agent.get("name")) for agent in client.agent_list()}


    def run(
        command: str,
        *,
        root: Path,
        data: dict[str, Any],
        cfg: ProvidersSettings,
        request: Any = openrouter.request,
        env: Any = None,
        auth_path: Any = None,
        herdr: Herdr | None = None,
        db_path: Path | None = None,
        now: Callable[[], float] = time.time,
    ) -> dict[str, Any]:
        """One command over this project's consumers. Raises `StoreError` for an unusable store."""
        found = hooks.consumers(root, data)
        # part D: collect with /activity here
        if command == "apply":
            reasons = [
                {
                    "consumer": c.consumer,
                    "model": c.model,
                    "reason": rank.refresh(
                        c.consumer,
                        c.model,
                        cfg,
                        force_fetch=True,
                        request=request,
                        env=env,
                        auth_path=auth_path,
                        now=now,
                        db_path=db_path,
                    ),
                }
                for c in found
            ]
            ok = all(r["reason"] in ("written", "unchanged") for r in reasons)
            return {"ok": ok, "command": command, "consumers": reasons}
        running = _running(herdr) if command == "check" else None
        con = store.connect()
        try:
            views = []
            for c in found:
                ranking = rank.rank(
                    con,
                    c.consumer,
                    c.model,
                    cfg,
                    request=request,
                    env=env,
                    auth_path=auth_path,
                    now=now,
                    db_path=db_path,
                )
                views.append(
                    _list_view(con, c, ranking)
                    if command == "list"
                    else _check_view(con, c, ranking, cfg, running)
                )
        finally:
            con.close()
        return {"ok": True, "command": command, "consumers": views}


    def main(argv: list[str] | None = None) -> int:
        """Output: one JSON line on stdout. Exit ALWAYS 0."""
        result: dict[str, Any]
        try:
            args = build_parser().parse_args(argv)
            root = canonical_root()
            data = read_settings(root / SETTINGS_PATH)
            result = run(args.command, root=root, data=data, cfg=providers_settings(data))
        except UsageError as exc:
            result = {"ok": False, "error": f"usage_error: {exc}"}
        except SettingsError as exc:
            result = {"ok": False, "error": f"config_error: {exc}"}
        except store.StoreVersion as exc:
            result = {"ok": False, "error": f"store_version: {exc}"}
        except store.StoreError as exc:
            result = {"ok": False, "error": f"store_error: {exc}"}
        except BusError as exc:
            result = {"ok": False, "error": str(exc)}
        except Exception as exc:  # noqa: BLE001 -- never abort the caller
            result = {"ok": False, "error": f"providers_crashed: {exc}"}
        sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
        return 0

### Schritt 3 — `lean_herdr/cli.py`

1. Docstring, erste Zeile: `seven verbs` → `eight verbs` und in der Verbliste `plugin | report` →
   `plugin | providers | report`; im ersten Absatz `Five keep the house` → `Six keep the house` (das Wort
   `contract` steht in der nächsten Zeile).
2. `VERBS`: nach `"plugin": "lean_herdr.__main__",` einfügen `"providers": "lean_herdr.providers.cli",`
3. `USAGE`: `{dispatch|llm|models|plan|plugin|report|workspace}` → `{dispatch|llm|models|plan|plugin|providers|report|workspace}`
   und `dispatch, models, plan, report, workspace: one JSON line on stdout, exit 0` →
   `dispatch, models, plan, providers, report, workspace: one JSON line on stdout, exit 0`.

Run: `uv run pytest -q tests/providers/test_cli.py tests/test_cli.py tests/test_worker_permissions.py` —
Expected: PASS (auch `test_each_verb_reaches_its_own_main_with_the_rest[providers-…]`).

### Schritt 4 — Messen, prüfen, committen

@call loc("providers/cli cli")
@call verify(lean_herdr/providers/cli.py lean_herdr/cli.py tests/providers/test_cli.py tests/test_worker_permissions.py)
@call py_gate(lean_herdr/providers/cli.py lean_herdr/cli.py tests/providers/test_cli.py tests/test_worker_permissions.py)
@call commit("lean_herdr/providers/cli.py lean_herdr/cli.py tests/providers/test_cli.py tests/test_worker_permissions.py", "feat(providers): add lean-herdr providers list, check and apply for the operator")
@call remember_decision("lean-herdr providers cli: run(command, root, data, cfg, request, env, auth_path, herdr, db_path, now) answers list/check/apply; list endpoints carry ENDPOINT_FIELDS with neutral measures, warnings [] and activity null; plan D docks at '# part D: collect with /activity here' in run and '# part D: warnings and activity here' in _list_view/_check_view.")
@phase-end

@phase "task-13"
## Task 13: README, INSTALL, Abschlussmessung

**Files:** Modify `README.md`, `INSTALL.md`, `tests/test_config_files.py`.

**Consumes:** Tasks 2–12; aus Plan AB in `README.md` den Abschnitt `### A server in each opencode pane` (der
Server, `/clear` zwischen zwei Aufträgen), in `INSTALL.md` die Zeile `opencode` >= 2.0.6 unter
„Runtime dependencies“ und den Abschnitt `## Files outside the repository` mit der Tabelle
`| Path | What | Mode |` (Zeilen `<agent>.secret` und `<agent>.session`); Spec §11.

### Schritt 1 — README

1. `README.md`: vor `## What else ships here` einfügen:

       ## Choosing the provider

       Which OpenRouter provider serves a model is lean-herdr's call, not OpenRouter's -- for every
       opencode role with an `openrouter/` model and for both `[llm]` models. It fetches the model's
       endpoints, prices the consumer's own recent requests at each of them -- a role's last
       `mix_sessions` sessions in opencode.db, a default request where there are none -- and ranks:

       1. filters: the consumer's must-have parameter (`tools` for a role, `reasoning` for `[llm]`)
          and a quantization out of `quantizations`;
       2. thresholds, each off at 0: `min_uptime` (over 30 minutes and over a day),
          `min_throughput_p50`, `max_latency_p50_s` -- a threshold with nothing measured to compare
          is not met;
       3. the blended price of those requests in dollars per million tokens, with every price
          override that holds for a request (`min_prompt_tokens`, UTC hours and weekdays). Cache
          prices count, and they differ between providers more than prompt prices do.

       The cheapest survivor leads `provider.order`, the rest follow, and `allow_fallbacks` stays on.
       The order changes only when its leader fails a filter or a threshold, or when a cheaper
       endpoint is at most `switch_tolerance` slower. It is kept per role and model -- every
       `builder` on that model shares it, whatever its branch or plan -- in `lean-herdr.db` under
       lean-ctx's data directory, and written to `opencode/<role>.json` beside it, which the pane
       gets as `OPENCODE_CONFIG`.

           lean-herdr providers list    # the ranking of every consumer of this project
           lean-herdr providers check   # would it switch, and which running pane still has the old order
           lean-herdr providers apply   # fetch and write now, whatever `auto` says

       With `[providers].auto = true`, a start through `dispatch` or `workspace up`, the reuse of a
       pane, and `workspace up` for the `[llm]` models re-rank by themselves; a model's endpoints are
       fetched at most every `max_age_min`. Without it -- the default -- nothing is fetched or
       written by itself. Either way, a reused opencode pane whose loaded order differs from its
       target order reloads it over its own server before the `/clear`:
       `POST /api/location/reload` (opencode 2.0.6 and later) rebuilds the server's locations, and
       the TUI, the server and the pane stay. A pane without a server of ours (`no_server`) or on
       another model (`model_changed`) loads the new order at its next start. `providers` in
       `dispatch`'s answer says what happened (`refresh`, `reload`, `top`) and never changes `ok`.
       `llm generate` and the pre-review send the order of their model as `provider`. Without an
       OpenRouter key nothing is ranked (`no_key`), and nothing fails. Only the operator runs
       `lean-herdr providers`: no agent's allowlist names it.

2. Im Abschnitt `## Configuration`: `Six sections:` → `Seven sections:`, und nach dem Satz, der mit
   `see [Keeping the model current](#keeping-the-model-current).` endet, anfügen:
   `` `[providers]` decides whether starts and `workspace up` may re-rank the OpenRouter endpoints by
   themselves; see [Choosing the provider](#choosing-the-provider). ``

### Schritt 2 — INSTALL

1. In der Tabelle „Runtime dependencies“ `one binary, seven verbs: dispatch, llm, models, plan, plugin, report,
   workspace` → `one binary, eight verbs: dispatch, llm, models, plan, plugin, providers, report, workspace`.
2. Vor `## The Herdr plugins` einfügen:

       ## The provider choice

       `[providers]` needs the same OpenRouter key as the commit generator: `$OPENROUTER_API_KEY`,
       else opencode's `auth.json`. Without one, `lean-herdr providers` answers `no_key` and writes
       nothing, and `lean-herdr workspace check` names the missing key while `[providers].auto` is on.
       A store written by a newer lean-herdr is named there too (`store_version`); every reader then
       takes its fallback.

3. In der Tabelle unter `## Files outside the repository` nach der Zeile `lean-herdr/opencode/<agent>.session`
   (der letzten, die Plan AB dort eingetragen hat) einfügen:

       | `lean-herdr/lean-herdr.db` | endpoints, target orders per role and model, what each pane loaded | file 0600 |
       | `lean-herdr/opencode/<role>.json` | the `OPENCODE_CONFIG` of each opencode role: `provider` blocks only | directory 0700, file 0600 |

4. `tests/test_config_files.py`, in `test_install_names_every_runtime_dependency`: `"seven verbs",` →
   `"eight verbs",` (der Test hält die Zeile aus Punkt 1 fest).

Run: `uv run pytest -q tests/test_config_files.py` — Expected: PASS.

### Schritt 3 — Abschlussmessung

@call loc("dispatch workspace handlers llm settings checkcmd cli opencode providers/store providers/pricing providers/observe providers/rank providers/hooks providers/cli")

Expected zusätzlich: `dispatch` ≤ 692; jede Datei unter `providers/` < 600.

@call recall_context("lean-herdr AB measurements BASE importtime report")

Die Datei `/tmp/lh-import-report.py` anlegen (eine vorhandene überschreiben) — ein Skript statt Heredoc
oder `python -c`; Inhalt wörtlich:

    import os
    import sys

    sys.path.insert(0, os.getcwd())

    import lean_herdr.report  # noqa: E402, F401

Run (im Wurzelverzeichnis dieses Repositorys), dreimal:
`/usr/bin/python3 -X importtime /tmp/lh-import-report.py 2>&1 | grep -E 'lean_herdr\.(report|providers)'`

Expected: je genau eine Zeile, die für `lean_herdr.report`; keine für `lean_herdr.providers`. Den Median der
kumulierten Zeit (µs, mittlere Spalte) gegen den Wert aus Plan AB im Bericht nennen.

Run: `uv run pytest -q` — Expected: PASS.

@call verify(README.md INSTALL.md tests/test_config_files.py)
@call commit("README.md INSTALL.md tests/test_config_files.py", "docs: the provider choice, lean-herdr providers, and where its store and configs live")
@phase-end

@phase "task-14"
## Task 14: Abnahme C

**Files:** keine in diesem Repository. Wegwerf-Orte: das Repository R = `~/Scripts/lh-providers-probe` und
`/tmp/lh-c-accept` (Hilfsskripte).

**Consumes:** Tasks 1–13 auf dem Branch dieses Plans (BRANCH = `git branch --show-current`, WT =
`git rev-parse --show-toplevel`, beide im Worktree dieses Plans); eine laufende Herdr-Sitzung;
`$OPENROUTER_API_KEY`; opencode ≥ 2.0.6; für jede Rolle `kind` und `model` nach Vorgabe des Betreibers, der
`builder` mit `kind = "opencode"` und einem Modell `openrouter/<slug>` (SLUG = `<slug>`), dessen
Endpoint-Liste mindestens zwei Endpoints mit `tools` trägt. Aus Task 1: ob lean-ctx beim Reload neu startet
(`changes` oder `stays`).

Fehlt eine Voraussetzung: mit BLOCKED enden und sie nennen. Die Abnahme wird nicht simuliert. Existiert R oder
`/tmp/lh-c-accept` schon: BLOCKED — nichts löschen. Abgedeckt sind die Punkte von Spec §14 und die Zeilen „C“
der Abnahmetabelle des Index.

`uv run python /tmp/lh-c-accept/…` läuft in WT: dort ist das Paket installiert, und der Store unter lean-ctx'
Datenverzeichnis ist maschinenweit derselbe. `lean-herdr …`-Befehle mit „Darin“ laufen in R
(`cd ~/Scripts/lh-providers-probe && …`).

### Schritt 1 — dieses Repository

1. Run: `uv run pytest -q` — Expected: PASS.
2. Run: `uv run lean-herdr workspace check` — Expected: `"ok": true`, keine Warnung, die vor Task 2 nicht da war.

### Schritt 2 — den Stand installieren und die Hilfsskripte

Run: `uv tool install --reinstall "lean-herdr @ git+file:///home/tholo/Scripts/lean-herdr@BRANCH"`

Run: `mkdir -m 700 /tmp/lh-c-accept`

@call c_kit(/tmp/lh-c-accept)

Run (in WT): `uv run python /tmp/lh-c-accept/datadir.py` — die Ausgabe ist DATA; OC = `DATA/lean-herdr/opencode`.

### Schritt 3 — Wegwerf-Repository

1. `mkdir -p ~/Scripts/lh-providers-probe`; darin `uv init --package --name probe`, `git init -q`,
   `uv add --dev pytest ruff ty`, `git add -A`, `git commit -q -m "chore: empty probe project"`,
   `git branch -M main`.
2. Darin: `lean-herdr workspace init --trust-claude`; in `.lean-ctx/lean-herdr/config.toml` für jede Rolle `kind`
   und `model` nach Vorgabe eintragen (der `builder` wie oben) und anhängen:

       [providers]
       auto = true

3. Darin: `wt config approvals add --yes`; `git add -A`; `git commit -q -m "chore: lean-herdr workspace"`.
4. Darin: `lean-herdr workspace check` — Expected: `"ok": true`, keine Zeile `no OpenRouter key`, keine Zeile
   `store_version`.

### Schritt 4 — Rangliste und Start

1. Darin: `lean-herdr workspace up` — Expected: `"ok": true`; `providers_llm` nennt je `llm:`-Verbraucher
   `written` oder `unchanged`.
2. Darin: `lean-herdr providers list` — Expected: `"ok": true`; der Verbraucher `builder` hat `reason: null`, ein
   `top`, und jeder Endpoint trägt die Felder aus Task 12. Die Rangliste (Tag, `effective_price`, `excluded`)
   im Bericht nennen.
3. Darin: `lean-herdr dispatch builder --worktree probe-c` — Expected: `"ok": true`, `agent`
   `builder-probe-c`, `pane` P1, `agent_id` I1; `providers.top` ist das `top` aus 4.2.
4. Run: `herdr pane process-info --pane P1 | jq -c '.result.process_info.foreground_processes[] | {pid, argv}'`
   — Expected: das `argv` der Oberfläche mit `"--server"`, `"http://127.0.0.1:N1"`, `"--session"` und einer
   Session als je eigenem Element, weder `--port` noch `--model` noch `--agent` (Spec §2.6). Ihre PID T1 und N1
   festhalten. Run:
   `herdr pane process-info --pane P1 | grep -cFf OC/builder-probe-c.secret` — Expected: `0`.
5. Run: `jq -c '.provider.openrouter.models | keys' OC/builder.json` — Expected: genau der Slug SLUG.

### Schritt 5 — Wechsel und Nachladen

1. In `.lean-ctx/lean-herdr/config.toml` unter `[providers]` eine Schwelle setzen, die die Spitze aus 4.2
   verfehlt und mindestens einen anderen Endpoint bestehen lässt (aus der Liste in 4.2 gewählt, etwa
   `min_uptime` knapp über ihrer Uptime oder `quantizations` ohne ihre Quantisierung).
2. Darin: `lean-herdr providers apply` — Expected: `builder` mit `reason: "written"`.
3. Darin: `lean-herdr providers check` — Expected: `builder.reload_pending` nennt `builder-probe-c` mit der
   alten Spitze (`loaded`) und der neuen (`target`).
4. Darin: `lean-herdr dispatch builder --worktree probe-c` — Expected: `"ok": true`, `pane` P1 (kein neuer
   Pane), `providers.reload == "reloaded"`, `providers.top` die neue Spitze; die `agent_id` ist bei `changes`
   (Task 1) ungleich I1, bei `stays` gleich I1. 4.4 wiederholen — Expected: PID T1 und Port N1 wie vorher
   (Oberfläche und Server sind geblieben, D10, D31).
5. Darin: `lean-herdr providers check` — Expected: `builder.reload_pending` ist leer.
6. Einen Auftrag an den Worker geben und abwarten:
   `lean-herdr dispatch order --to builder-probe-c --message "Call the lean-ctx tool ctx_tree on the worktree root once, then report done."`
   — Task-ID O1; danach `lean-herdr dispatch builder --worktree probe-c --await --task-id O1 --timeout-ms 180000`
   — Expected: `state` `completed`. Run (in WT): `uv run python /tmp/lh-c-accept/ctxtree.py` — Expected:
   `['completed']`.
7. Run: `jq -c '.provider.openrouter.models' OC/builder.json` — Expected: der Block von SLUG nennt die neue
   Spitze vorn in `order`.

### Schritt 6 — direkter Request und `llm generate`

1. Run (in WT): `uv run python /tmp/lh-c-accept/direct.py SLUG` — Expected: die zweite und dritte Angabe
   nennen denselben Anbieter, nicht unbedingt dieselbe Zeichenkette: `provider_name` der Endpoints und
   `provider` der Chat-Antwort können ihn verschieden schreiben (die Zuordnung legt Mess-Task 11 in Plan D
   fest). Weichen sie nur in der Schreibweise ab: beide im Bericht nennen.
2. Run (in WT): `uv run python /tmp/lh-c-accept/llmsent.py ~/Scripts/lh-providers-probe` — Expected: die zweite
   Zeile nennt das Modell und ein `provider`-Objekt mit `order` und `allow_fallbacks: true`, gleich
   `lean-herdr providers list` für `llm:<model>`.

### Schritt 7 — Plan-Lauf (TP2)

1. Darin `docs/specs/2026-09-18-probe-providers-design.md` anlegen und committen:

       # probe: add and sub

       `probe.add(a: int, b: int) -> int` returns the sum, `probe.sub(a: int, b: int) -> int` the difference.
       Two tasks: first `add` with `tests/test_add.py`, then `sub` with `tests/test_sub.py`. Nothing else.

2. Im Terminal des Orchestrators: `Plan spec docs/specs/2026-09-18-probe-providers-design.md as probe and run it`.
3. Sobald `lean-herdr plan show probe` die erste Task als `done` zeigt: die Schwelle aus Schritt 5.1 so ändern,
   dass die aktuelle Spitze (die aus 5.4) ausdrücklich ausfällt und ein anderer Endpoint besteht — etwa
   `min_uptime` knapp über ihrer Uptime oder `quantizations` ohne ihre Quantisierung. Besteht die aktuelle
   Spitze weiter, kann die Wechselregel (Spec §6.4) sie halten, und `apply` antwortet `unchanged`. Dann
   `lean-herdr providers apply` — Expected: `builder` `written`.
4. Den Lauf bis `done` beobachten, ohne einzugreifen.

Expected:
- `lean-herdr plan next probe` → `{"ok": true, "done": true}`.
- Run (in WT): `uv run python /tmp/lh-c-accept/loadlog.py builder-plan-` — die Zeilen des Plan-Workers zeigen
  eine geschlossene Zeile mit der Spitze vor 7.3 und eine offene mit der Spitze danach (`reloaded` beim
  Dispatch der zweiten Task).
- Run: `jq -c '.provider.openrouter.models' OC/builder.json` — der Block des Modells nennt die neue Spitze
  vorn.

### Schritt 8 — Abschluss

1. Darin: `lean-herdr workspace check` — Expected: `"ok": true`.
2. Den Worktree-Workspace von `probe-c` mit `herdr workspace close <id>` schließen, danach
   `wt remove probe-c --yes`. Run: `/usr/bin/python3 /tmp/lh-c-accept/serves.py` — Expected: kein `serve`
   mehr auf N1. Das Wegwerf-Repository und der Orchestrator bleiben stehen; der Betreiber räumt sie ab.
3. Run: `rm -rf /tmp/lh-c-accept`

Im Bericht: die Ranglisten aus 4.2 und 5.2, die Antworten aus 4.3 und 5.4 (samt `agent_id`, PID und Port),
die Ausgaben aus 5.6, 6.1 und 6.2, die `load_log`-Zeilen aus 7 und jede Eskalation.

@call remember_decision("lean-herdr providers plan C acceptance (opencode 2.0): <probe repo, model, first top, top after apply; the reused worker reloaded over POST /api/location/reload -- same pane, TUI PID and server port, agent_id changed | stayed; ctx_tree completed; direct request served by the top provider; llm generate sent provider; plan run reloaded between tasks>")

Die Platzhalter in spitzen Klammern durch die beobachteten Werte ersetzen, bevor der Aufruf läuft.
@phase-end
