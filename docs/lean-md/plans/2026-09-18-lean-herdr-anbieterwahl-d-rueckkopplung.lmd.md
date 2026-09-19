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

@define d_kit(dir)
<!-- The helpers of Task 1 and Task 10: small scripts instead of commands the controller's allowlist refuses -->
Die Shell-Allowlist des Controllers kennt weder `cat`, `head`, `awk`, `tr`, `sed`, `env`, `sleep`, `kill`,
`find`, `ls`, `uniq` noch `python -c`, Heredocs, `$(cat …)` oder `$(< …)`. Was eine Messung davon bräuchte,
erledigen kleine Skripte unter `{{ dir }}`: `serves.py`, `nokey.py` und `timed.py` ohne `lean_herdr`-Import als
`/usr/bin/python3 {{ dir }}/<name>.py …`, alle übrigen als `uv run python {{ dir }}/<name>.py …` im Wurzelverzeichnis
von lean-herdr (WT); der Store unter lean-ctx' Datenverzeichnis ist maschinenweit derselbe. Kein Skript nennt einen
Schlüssel: `$OPENROUTER_API_KEY` und `$OPENROUTER_MANAGEMENT_KEY` kommen aus der Umgebung. Jede Datei mit dem
Werkzeug zum Anlegen von Dateien schreiben, Inhalt wörtlich:

`{{ dir }}/usage.py`:

    """usage.py [include] -- Mess-Task 8: one short chat answer; its id, its provider and its usage.

    With `include` the body carries `"usage": {"include": true}`. Needs $OPENROUTER_API_KEY.
    """

    import json
    import os
    import sys

    from lean_herdr import openrouter

    body: dict = {
        "model": "google/gemini-3.8-flash",
        "max_tokens": 8,
        "messages": [{"role": "user", "content": "Say ok."}],
    }
    if sys.argv[1:] == ["include"]:
        body["usage"] = {"include": True}
    headers = {
        "Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}",
        "Content-Type": "application/json",
    }
    raw = openrouter.request(
        openrouter.ENDPOINT, method="POST", headers=headers, body=json.dumps(body), timeout_s=60
    )
    answer = json.loads(raw) if raw else {}
    print(answer.get("id"))
    print(answer.get("provider"))
    print(json.dumps(answer.get("usage"), sort_keys=True))

`{{ dir }}/endpoints.py`:

    """endpoints.py SLUG -- Mess-Task 11: the provider names of SLUG's endpoints, sorted."""

    import json
    import os
    import sys
    import urllib.parse

    from lean_herdr import openrouter

    slug = sys.argv[1]
    url = f"{openrouter.BASE_URL}/models/{urllib.parse.quote(slug, safe='/:')}/endpoints"
    head = {"Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}"}
    raw = openrouter.request(url, headers=head, timeout_s=20)
    endpoints = (json.loads(raw or "{}").get("data") or {}).get("endpoints") or []
    print(sorted({str(e.get("provider_name")) for e in endpoints}))

`{{ dir }}/activity.py`:

    """activity.py -- Mess-Task 11: `GET /activity` with $OPENROUTER_MANAGEMENT_KEY.

    Prints the number of rows, then up to eight rows with the fields part D reads.
    """

    import json
    import os

    from lean_herdr import openrouter

    head = {"Authorization": f"Bearer {os.environ['OPENROUTER_MANAGEMENT_KEY']}"}
    raw = openrouter.request(f"{openrouter.BASE_URL}/activity", headers=head, timeout_s=20)
    rows = json.loads(raw or "{}").get("data") or []
    print(len(rows))
    fields = ("date", "model", "model_permaslug", "provider_name", "requests", "usage")
    for row in rows[:8]:
        print({key: row.get(key) for key in fields})

`{{ dir }}/tps.py`:

    """tps.py -- Mess-Task 10: own tok/s of the builder's model out of opencode.db against its top's p50.

    Only `builder` sessions: the newest over OpenRouter could be the orchestrator's or an interactive
    one; its model is the one measured, over every builder session on it. Reads opencode.db read-only
    in the shape of opencode 2.0 and rates each finished `assistant` step as `observe._tps` will
    (spec 7.2): output plus reasoning over the span from the first reasoning start (else
    `time.streamed`) to the last reasoning end or tool start (without a tool, the step's end).
    `of` counts the steps, `steps` those with a rate -- a step without reasoning has none.
    """

    import json
    import sqlite3
    import statistics

    from lean_herdr.export import OPENCODE_DB
    from lean_herdr.providers import store

    oc = sqlite3.connect(f"{OPENCODE_DB.as_uri()}?mode=ro", uri=True)
    head = oc.execute(
        "SELECT json_extract(model, '$.id') FROM session_v2 WHERE agent = 'builder'"
        " AND json_extract(model, '$.providerID') = 'openrouter' ORDER BY time_updated DESC LIMIT 1"
    ).fetchone()
    if head is None:
        raise SystemExit("no opencode session of builder over OpenRouter")
    slug = head[0]
    query = (
        "SELECT m.data FROM session_message AS m JOIN session_v2 AS s ON s.id = m.session_id"
        " WHERE s.agent = 'builder' AND json_extract(s.model, '$.id') = ?"
        " AND json_extract(s.model, '$.providerID') = 'openrouter' AND m.type = 'assistant'"
        " AND json_extract(m.data, '$.time.completed') IS NOT NULL"
        " AND json_extract(m.data, '$.tokens.input') IS NOT NULL"
    )
    total, rates = 0, []
    for (raw,) in oc.execute(query, (slug,)):
        total += 1
        data = json.loads(raw)
        tokens, when = data["tokens"], data["time"]
        output = (tokens.get("output") or 0) + (tokens.get("reasoning") or 0)
        spans = [(c.get("type"), c.get("time") or {}) for c in data.get("content") or []]
        starts = [t["created"] for kind, t in spans if kind == "reasoning" and "created" in t]
        ends = [t["completed"] for kind, t in spans if kind == "reasoning" and "completed" in t]
        tools = [t["created"] for kind, t in spans if kind == "tool" and "created" in t]
        begin = min(starts) if starts else when.get("streamed")
        end = max(ends + tools) if tools else when.get("completed")
        if begin is not None and end is not None and output >= 20 and end - begin >= 200:
            rates.append(output / ((end - begin) / 1000))
    oc.close()
    con = store.connect()
    row = store.consumer_row(con, "builder", slug)
    top = row["top_tag"] if row else None
    p50 = next((e["throughput_p50"] for e in store.endpoints(con, slug) if e["tag"] == top), None)
    con.close()
    own = statistics.median(rates) if rates else None
    ratio = own / p50 if own and p50 else None
    print("builder", slug, top, "p50", p50, "own", own, "steps", len(rates), "of", total, "ratio", ratio)

`{{ dir }}/pricelog.py`:

    """pricelog.py SLUG -- per tag of SLUG: price_log rows, then first_seen and last_seen of the newest.

    The last column says whether a later fetch carried the newest row on (`last_seen > first_seen`).
    """

    import sys

    from lean_herdr.providers import store

    con = store.connect()
    query = "SELECT tag, first_seen, last_seen FROM price_log WHERE model = ? ORDER BY tag, first_seen"
    newest: dict = {}
    for tag, first, last in con.execute(query, (sys.argv[1],)):
        count = newest[tag][0] if tag in newest else 0
        newest[tag] = (count + 1, first, last)
    con.close()
    for tag, (count, first, last) in sorted(newest.items()):
        print(tag, count, first, last, last > first)

`{{ dir }}/bound.py`:

    """bound.py AGENT -- what AGENT's `<agent>.session` names, then its session_bind rows, oldest first."""

    import sys

    from lean_herdr import opencode
    from lean_herdr.providers import store

    agent = sys.argv[1]
    path = opencode.session_path(agent)
    print("file", path.read_text(encoding="utf-8").strip() if path.exists() else None)
    con = store.connect()
    query = (
        "SELECT session_id, bound_at, ingested_until FROM session_bind WHERE agent = ? ORDER BY bound_at"
    )
    for row in con.execute(query, (agent,)):
        print(tuple(row))
    con.close()

`{{ dir }}/observed.py`:

    """observed.py LOADER -- LOADER's opencode requests in request_obs: tag, predicted or not, tok/s."""

    import sys

    from lean_herdr.providers import store

    con = store.connect()
    query = (
        "SELECT loader, tag, predicted_cost IS NOT NULL, tps FROM request_obs"
        " WHERE source = 'opencode' AND loader = ? ORDER BY at"
    )
    for row in con.execute(query, (sys.argv[1],)):
        print(tuple(row))
    con.close()

`{{ dir }}/llmgen.py`:

    """llmgen.py ROOT -- `llm generate` for the project at ROOT: one commit line."""

    import sys
    from pathlib import Path

    from lean_herdr import llm

    cfg = llm.file_settings(root=Path(sys.argv[1]))
    print(llm.generate("<diffstat>\n notes.txt | 1 +\n</diffstat>", settings=cfg))

`{{ dir }}/llmrow.py`:

    """llmrow.py -- the newest `llm` row in request_obs: loader, model, provider, actual cost."""

    from lean_herdr.providers import store

    con = store.connect()
    row = con.execute(
        "SELECT loader, model, provider_name, actual_cost FROM request_obs WHERE source = 'llm'"
        " ORDER BY at DESC LIMIT 1"
    ).fetchone()
    print(None if row is None else tuple(row))
    con.close()

`{{ dir }}/activitydays.py`:

    """activitydays.py -- activity_day: the number of rows, the first and the last date."""

    from lean_herdr.providers import store

    con = store.connect()
    print(tuple(con.execute("SELECT COUNT(*), MIN(date), MAX(date) FROM activity_day").fetchone()))
    con.close()

`{{ dir }}/nokey.py`:

    """nokey.py ROOT -- `lean-herdr providers check` in ROOT without $OPENROUTER_MANAGEMENT_KEY.

    The shell's `env -u` is not on the allowlist. Prints the answer line.
    """

    import os
    import subprocess
    import sys

    env = {key: value for key, value in os.environ.items() if key != "OPENROUTER_MANAGEMENT_KEY"}
    done = subprocess.run(
        ["lean-herdr", "providers", "check"],
        cwd=sys.argv[1],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    print(done.stdout.strip())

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

`{{ dir }}/timed.py`:

    """timed.py ROOT COMMAND... -- run COMMAND in ROOT: its wall time and exit code, then its answer.

    A measured value for the report, with no limit; the answer is printed whole.
    """

    import subprocess
    import sys
    import time

    start = time.monotonic()
    done = subprocess.run(sys.argv[2:], cwd=sys.argv[1], capture_output=True, text=True, check=False)
    print(f"{time.monotonic() - start:.2f} s, exit {done.returncode}")
    print(done.stdout.strip())

Run: `/usr/bin/python3 -m py_compile {{ dir }}/usage.py {{ dir }}/endpoints.py {{ dir }}/activity.py {{ dir }}/tps.py {{ dir }}/pricelog.py {{ dir }}/bound.py {{ dir }}/observed.py {{ dir }}/llmgen.py {{ dir }}/llmrow.py {{ dir }}/activitydays.py {{ dir }}/nokey.py {{ dir }}/serves.py {{ dir }}/timed.py`
— Expected: keine Ausgabe.
@define-end

# lean-herdr Anbieterwahl — Plan D: Verlauf, Ist-Abgleich und Rückkopplung

Spec: `docs/specs/2026-09-15-lean-herdr-anbieterwahl-design.md` v1.4 (Änderung v1.4; §1.2 D19–D23, D27, D30;
§2.6; §3 Session-Dateien; §6.3 Schritt 6; §6.5; §7; §8; §9; §10 Mess-Tasks 1, 8, 10, 11; §11; §13; §14).
Index: `docs/lean-md/plans/2026-09-18-lean-herdr-anbieterwahl.lmd.md` — „Übergabe AB → C“ (`opencode.session_path`,
`capture_session`) und „Übergabe C → D“ samt „Ergänzungen aus Plan C“ sind verbindlich: Namen, Signaturen,
Test-Helfer und die Markierungen `# part D: …`, die dieser Plan durch Aufrufe ersetzt.
Render je Task: `lean-md render docs/lean-md/plans/2026-09-18-lean-herdr-anbieterwahl-d-rueckkopplung.lmd.md --phase task-N`.

**Hinweis an den Controller:** Task 1 und Task 10 brauchen eine laufende Herdr-Sitzung, einen OpenRouter-Key,
opencode ≥ 2.0.6 und den Betreiber; `$OPENROUTER_MANAGEMENT_KEY` ist für je einen Schritt nötig und sonst
optional. Eigene tok/s (Task 1, Schritt 6; Task 10, Schritt 5) gibt es nur für Schritte mit einem
`reasoning`-Teil oder `time.streamed` (Spec §2.6, §7.2): der `builder` beider Tasks braucht ein Modell, das
`reasoning` schreibt (gemessen 2026-09-19 mit opencode 2.0.8: glm-5.3, deepseek-v4.1-flash, gemini-3.7-flash,
gpt-5.6-sol bei vielen Schritten; `time.streamed` ist selten). Beide Tasks führt der Controller selbst aus,
nicht ein Implementer-Subagent; ihre Hilfsskripte stehen im Makro `d_kit`. Kein Schritt ruft
`opencode debug config` oder `opencode api` (beide starten den geteilten Hintergrund-Service). Plan D ändert kein
Template: `lean-herdr workspace init --update` läuft in keiner Task (aus einem verknüpften Worktree heraus
schriebe es in den Haupt-Checkout).

## Goal

lean-herdr hält fest, was die Rangliste vorhergesagt hat und was eintrat, und korrigiert damit die Endpoints,
die Spitze waren. `price_log` schreibt den Preisverlauf als Änderungsprotokoll; `dispatch --await` bindet an
jedem Ende des Wartens die Session des Auftrags an seinen Agent — die aus `<agent>.session`, die der Start aus der
API und nach einem getippten `/clear` `capture_session` aus `/api/session/active` geschrieben hat (Plan AB);
`observe.collect` übernimmt deren Requests aus `opencode.db` — die fertigen `assistant`-Schritte in
`session_message` (opencode 2.0) — mit Tokens, tok/s-Näherung, geladener Spitze und vorhergesagten Kosten,
taggt die Requests aus `llm.py`, holt mit Management-Key einmal je UTC-Tag `/activity` und räumt alte Zeilen,
Passwort- und Session-Dateien auf. `observe.measures` rechnet daraus eigene tok/s, den gekappten Kostenfaktor
über saubere Tage und `llm`-Zeilen, den Ausweich-Anteil und den Rabattbeginn; `rank` nutzt sie ab
`min_samples` (die Verdrahtung steht seit Plan C). `providers list|check` zeigen Kennzahlen, `activity` und die
Warnungen `cost_drift`, `tps_drift`, `fallback_share`, `discount_ended`.

- **Task 1** — Messungen 1, 8, 10, 11 und die Ergebnisse von Mess-Task 9 und 15 aus Plan AB (Controller).
- **Task 2** — `store`: `price_log`, Bindungen, Beobachtungen, `/activity`-Tage, Aufräumen, `record_llm_request`.
- **Task 3** — `observe.collect` Schritte 1–3: gebundene Sessions, Tags, Vorhersagen.
- **Task 4** — `observe.collect` Schritte 4–5: `/activity`, Aufräumen samt Passwort- und Session-Dateien.
- **Task 5** — `observe.measures` echt, saubere Tage, `llm_requests`, Rabatt.
- **Task 6** — `observe.warnings`; `rank.refresh` sammelt; `providers list|check` zeigen Kennzahlen und Warnungen.
- **Task 7** — `hooks.bind` aus `<agent>.session`, `/activity` in `refresh_llm`; `await_task` bindet im `finally`.
- **Task 8** — `llm.py` zeichnet jede Antwort auf.
- **Task 9** — README, INSTALL, Abschlussmessung.
- **Task 10** — Abnahme D und Gesamtabnahme (Controller).

## Architecture

```
lean_herdr/providers/store.py     ~ replace_endpoints schreibt price_log fort; + PRICE_COLUMNS, OBSERVATION_COLUMNS,
                                    price_log, price_at, load_at, loads_since, bind_session, bound_sessions,
                                    set_ingested, add_observation, observations, pending_observations,
                                    complete_observation, replace_activity, last_activity_fetch, activity,
                                    cleanup, record_llm_request                                           (Task 2)
lean_herdr/providers/observe.py   + _STEPS_SQL, _open_opencode, _data, _as_request, _moment, _times, _tps,
                                    _ingest, _complete, collect (Task 3);
                                    MANAGEMENT_KEY_ENV, _day, _activity_rows, _activity, _forget_files (Task 4);
                                    measures/llm_requests echt, _clean_days, _fallback_share, discount_since,
                                    discount_ended (Task 5); warnings (Task 6)
lean_herdr/providers/rank.py      ~ _requests/_candidate reichen now und db_path weiter (Task 5);
                                    refresh: observe.collect(with_activity=False) an der Markierung        (Task 6)
lean_herdr/providers/cli.py       ~ run: _collect mit /activity; _observed; _list_view/_check_view         (Task 6)
lean_herdr/providers/hooks.py     + bind (liest <agent>.session), _collect; refresh_llm sammelt;
                                    reuse bleibt ohne Bindung                                             (Task 7)
lean_herdr/dispatch.py            ~ await_task: hooks.bind(name) im finally, nur kind = "opencode"         (Task 7)
lean_herdr/llm.py                 + _record; complete zeichnet die Antwort auf                            (Task 8)
README.md, INSTALL.md                                                                                    (Task 9)
tests: neu tests/providers/test_collect.py, tests/providers/test_measures.py,
  tests/providers/fixtures/activity-2026-09-15.json; geändert tests/conftest.py,
  tests/providers/test_store.py, test_refresh.py, test_cli.py, test_hooks.py, test_observe.py (bedingt),
  test_rank.py, tests/test_dispatch_await.py, tests/test_llm.py
```

Nach Plan AB und C gilt schon: `store`-Schreibfunktionen öffnen keine Transaktion (der Aufrufer klammert mit
`store.transaction(con)`), jeder `sqlite3.Error` verlässt `store` als `StoreError`/`StoreBusy`/`StoreVersion`;
`connect` setzt `row_factory = sqlite3.Row`; das Schema aller Tabellen (§3, §7.1) steht seit Plan C;
`rank._candidate` ruft `observe.measures(con, model, tag, cfg)` und `observe.cost_factor`/
`effective_throughput`; `rank._requests` ruft `observe.llm_requests(con, consumer, model, cfg)`;
`tests/conftest.py` setzt `LEAN_CTX_DATA_DIR` je Test (`no_user_lean_ctx_data`, Plan AB). `<agent>.session` (0600,
unter `opencode.files_dir()`) nennt die Session des laufenden bzw. letzten Auftrags: `opencode.start` schreibt die
erste aus der Antwort von `POST /api/session`, `opencode.clear` löscht sie vor dem getippten `/clear`, und
`dispatch.await_task` ruft nach der Klingel je Runde `opencode.capture_session`, bis `/api/session/active` des
Pane-Servers genau eine laufende Session nennt, die es in die Datei schreibt (Plan AB). Herdrs `agent_session`
ist für opencode 2.0 `null` und wird nirgends gelesen.

Wiederverwendet: `pricing.Request`/`prices_at`/`request_cost`, `observe._request`/`_count`/`Measures`,
`store._guard`/`_rows`/`transaction`/`LLM_BUSY_MS`/`SCHEMA_VERSION`, `opencode.files_dir`/`ensure_files_dir`/
`session_path`, `openrouter.BASE_URL`/`request`. Test-Helfer aus Plan C: `tests/providers/conftest.py`
(`data_dir`, `no_auth`, `no_opencode_db`), `tests/providers/helpers.py` (`endpoint_row`, `consumer_row`, `KEY_ENV`,
`fixture`, `Endpoints`), `tests/providers/opencode_db.py` (`Step`, `Session`, `make_opencode_db`; Form von
opencode 2.0, unverändert aus Plan C),
`tests/providers/test_hooks.py` (`pane`, `given`, `reused`, `refreshes`); aus Plan AB `tests/doubles.py`
(`FakeProc`, `which_stub`, `StubServer`, `serve` als Kontextmanager, `process_info`, `tui_argv`),
`tests/conftest.py` (Fixture `opencode_server`), `tests/test_dispatch_await.py` (`served`, `open_order`, `WORKING`).

## Global Constraints

- Plan AB und Plan C sind auf `main` gemergt; Task 1 läuft vor jedem Code. Weicht eine Messung von ihrem
  Expected ab und nennt die Task keine Regel dafür: mit BLOCKED enden.
- Reihenfolge: Task 2 vor 3, 5 und 8; 3 vor 4; 3–5 vor 6; 3–4 vor 7; alles vor 9 und 10.
- `price_log` ist ein Änderungsprotokoll: eine neue Zeile nur bei geändertem Preis, `discount` oder
  `overrides_json`; eine Restlaufzeit eines Rabatts gibt es nicht (D19).
- Ist-Werte eines opencode-Agents zählen für die Spitze, die sein Pane beim Request geladen hatte (offene
  `load_log`-Zeile desselben Modells). Die Session eines Auftrags wird am Ende von `await_task` an den Agent
  gebunden, allein aus `<agent>.session` (D20, D30) — nie über `agent list`, Herdrs `agent_session` oder
  `find_session`; `hooks.reuse` bindet nicht. Eine Session, die weder der Start noch `capture_session` kannte,
  bleibt ungebunden (§7.2, §8). `opencode.db` wird nur gelesen (`mode=ro` ohne `immutable`, damit die jüngsten
  Schritte im WAL mitzählen, wie `export.opencode_messages`), nie geschrieben (D13).
- `opencode.db` hat die Form von opencode 2.0 (Spec §2.6, §7.2 Schritt 1, v1.4; `session`, `message` und `part`
  von 1.x schreibt 2.0 nicht mehr). Sessions stehen in `session_v2` (`model` = JSON mit `id` und `providerID`,
  `variant` spielt keine Rolle). Ein Request ist eine Zeile in `session_message` mit `type = 'assistant'`,
  gesetztem `data.time.completed` und vorhandenem `data.tokens.input` — jede Abfrage von D trägt alle drei
  Bedingungen; ein laufender Schritt zählt nicht, er ist der jüngste seiner Session und kommt beim nächsten
  `collect` dazu. `ref` = `session_message.id`; `at` = `time_created / 1000`, der Beginn des Schritts (unter
  1.x sein Ende); `ingested_until` = `time_created` (ms) des zuletzt übernommenen Requests. `tps` =
  `output` / (Ende − Beginn): Beginn = frühestes `time.created` der `reasoning`-Teile, sonst `time.streamed`;
  Ende = spätestes `time.completed` der `reasoning`-Teile und `time.created` der `tool`-Teile, ohne `tool`-Teile
  `time.completed` des Schritts (das die Tool-Ausführung einschließt); ohne Beginn, unter 20 Tokens oder 0,2 s
  leer. Zeilen mit leerem `tps` zählen nicht für `tps_own`.
- Ist-Kosten kommen exakt aus der OpenRouter-Antwort in `llm.py` und tageweise aus `/activity`, dort nur an
  sauberen Tagen und nur mit `$OPENROUTER_MANAGEMENT_KEY` aus der Umgebung — nie aus Config, `auth.json` oder
  `argv` (D21, §6.1).
- Die Rückkopplung korrigiert nur Endpoints, die Spitze waren: Kostenfaktor gekappt auf
  `[1/cost_factor_cap, cost_factor_cap]` und erst ab `min_samples`, eigene tok/s ersetzen den OpenRouter-p50
  erst ab `min_samples`; kein eigener Ausweich-Aufschlag (D22).
- Warnungen stehen nur in `providers list` und `check` und ändern weder Rangfolge noch `ok`; nie in der
  Rückmeldung von `dispatch` oder `workspace up` (D23, §12).
- Nichts aus Teil D lässt einen Start, `dispatch`, `workspace up` oder einen Commit scheitern: `hooks` wirft nie,
  `store.record_llm_request` und `hooks.bind` öffnen die Datenbank mit `mode=rw` ohne `c` und `LLM_BUSY_MS`, legen
  sie also nie an, und werfen nie; `llm.complete` antwortet unverändert
  (D16, §8). `refresh` sammelt ohne `/activity` — ein Dispatch wartet nie auf `/activity` (§7.2).
- Ein blockierter Agent bekommt weder Server- noch Tastendruck-Weg; `hooks.bind` liest nur die Session-Datei und
  läuft am Ende von `await_task` auch dann (D27).
- `observe.collect` löscht `<agent>.secret`- und `<agent>.session`-Dateien, deren mtime älter als `history_days`
  ist; `<role>.json` bleibt (§3, §7.2 Schritt 5).
- Importregeln (§1.3): `dispatch` importiert `lean_herdr.providers.hooks` nur im Aufruf; `llm.py` importiert nur
  `lean_herdr.providers.store`, im Aufruf — nach `import lean_herdr.llm` stehen weder `sqlite3` noch
  `lean_herdr.providers` in `sys.modules`; in `providers/` kein Zyklus (`pricing` ← `observe` ← `rank` ←
  `hooks` ← `cli`; `store` ohne Paket-Importe).
- Keine Datei unter `lean_herdr/` über 800 Produktions-LOC; jede Datei unter `providers/` unter 600;
  `dispatch.py` höchstens 700 (nach Plan C 688, dieser Plan bringt 5 Zeilen).
- `sqlite3`/`json` aus der stdlib, kein `orjson`, kein Turso, kein asyncio; `dependencies = []` bleibt (D15).
- Kein Test ruft echtes opencode, Herdr oder das Netz; kein Test liest das echte `opencode.db` oder sieht den
  echten `$OPENROUTER_MANAGEMENT_KEY` (autouse-Fixture ab Task 4). Messwerte und Preise in Fixtures tragen ihr
  Datum. Bezeichner sind englisch: `tests/test_language.py` lehnt deutsche Wörter wie `soll` oder `ist` auch in
  Code ab (Soll-Zeile: `target`, geladene Zeile: `loaded`).
- Nicht-Ziele (§12): keine Latenzmessung aus `opencode.db` (auch nicht aus dem Abstand zwischen `time.created`
  eines Schritts und seinem ersten Inhaltsteil), kein `GET /generation`, keine Kostenprognose je
  Auftrag, kein Proxy, keine Bindung von Orchestrator- oder interaktiven Sessions, keine Session-Suche über
  `GET /api/session`, kein `input_cache_write_1h`, kein Umzug bestehender Module.

@phase "task-1"
## Task 1: Messungen 1, 8, 10 und 11; Mess-Task 9 und 15 aus Plan AB

**Files:** keine im Repository. Wegwerf-Ort: `/tmp/lh-d-probe` (Hilfsskripte). Die Befehle lesen nur oder
schicken je einen kleinen Request.

**Consumes:** Plan C auf `main`, seine Abnahme (Plan C, Task 14) gelaufen — deren Wegwerf-Repository
`~/Scripts/lh-providers-probe` hat opencode-Sessions über OpenRouter und eine Soll-Rangfolge für `builder`
hinterlassen; `$OPENROUTER_API_KEY`; `$OPENROUTER_MANAGEMENT_KEY` nur für Schritt 5.2; WT =
`git rev-parse --show-toplevel` dieses Repositorys. Existiert `/tmp/lh-d-probe` schon: mit BLOCKED enden — nichts
löschen, was diese Task nicht angelegt hat.

Jeder `uv run python /tmp/lh-d-probe/…`-Aufruf läuft in WT.

### Schritt 1 — Hilfsskripte

Run: `mkdir -m 700 /tmp/lh-d-probe`

@call d_kit(/tmp/lh-d-probe)

### Schritt 2 — Mess-Task 1: Produktions-LOC nach Plan C

@call loc("dispatch llm providers/store providers/pricing providers/observe providers/rank providers/hooks providers/cli")

Expected zusätzlich: `dispatch` ≤ 692 (Budget von Plan C; nach Plan C gemessen 688); dieser Plan darf `dispatch`
bis 700 füllen, also um höchstens `700 − <gemessen>` — Task 7 bringt 5 Zeilen. Die Zahlen von `providers/store`
und `providers/observe` im Bericht nennen: Tasks 2–6 legen dort zu.

### Schritt 3 — Ergebnisse von Mess-Task 9 und 15 aus Plan AB

Nichts zu tun: M9 und M15 hat Plan AB gemessen, eine Abweichung hätte ihn mit BLOCKED beendet, und kein Ergebnis
ändert diesen Plan, der allein `<agent>.session` bindet (Task 7).

### Schritt 4 — Mess-Task 8: `usage.cost` ohne `usage.include`

Run: `uv run python /tmp/lh-d-probe/usage.py`

Expected: drei Zeilen — eine Generation-ID (`gen-…`), ein Anbietername, und ein `usage`-Objekt mit den Schlüsseln
`cost`, `prompt_tokens`, `completion_tokens` und `prompt_tokens_details` (mit `cached_tokens`).

Fehlt `cost`: Run `uv run python /tmp/lh-d-probe/usage.py include`. Steht `cost` dann da: **Regel M8 = include** —
Task 8 führt ihren bedingten Schritt aus. Fehlt `cost` auch dann: BLOCKED. Fehlt nur `prompt_tokens_details`:
weiter (der Code nimmt dann `cached_tokens = 0`). Drei Zeilen `None`: keine Antwort (Key, Netz) — BLOCKED.

Den Anbieternamen (zweite Zeile) für Schritt 5 notieren.

### Schritt 5 — Mess-Task 11: Schreibweise von Anbieter und Modell

1. Run: `uv run python /tmp/lh-d-probe/endpoints.py google/gemini-3.8-flash`

   Expected: der Anbietername aus Schritt 4 steht in der Liste — genau so, oder gleich nach Kleinschreibung und
   Entfernen aller Zeichen außer `a-z0-9` (so vergleicht `observe._provider_key`, Task 5).
2. Nur mit `$OPENROUTER_MANAGEMENT_KEY` — Run: `uv run python /tmp/lh-d-probe/activity.py`

   Expected: eine Zahl ≥ 0, dann bis zu acht Zeilen; `date` beginnt mit `YYYY-MM-DD`; `model` ist die Modell-ID,
   wie `GET /models/<id>/endpoints` sie nennt (etwa `google/gemini-3.8-flash`), und `provider_name` ist so
   geschrieben wie in 5.1.

Regeln:
- Ein Anbietername, der auch nach der Normalisierung nicht passt: BLOCKED — eine Zuordnungstabelle legt dieser
  Plan nicht fest.
- `model` ist ein Permaslug (etwa mit Datum `…-20250929`), während `model_permaslug` fehlt oder gleich ist:
  **Regel M11 = permaslug** — Task 4 führt ihren bedingten Schritt aus.
- Ohne Management-Key: 5.2 entfällt; im Bericht nennen; Task 4 ohne bedingten Schritt.
- Keine Zeile in 5.2 (das Konto hat in 30 Tagen nichts verbraucht): die Form lässt sich nicht prüfen; im
  Bericht nennen, Task 4 ohne bedingten Schritt, Task 10 prüft sie erneut.

### Schritt 6 — Mess-Task 10: tok/s-Näherung gegen den OpenRouter-p50

Run: `uv run python /tmp/lh-d-probe/tps.py`

Expected: eine Zeile `builder <slug> <top> p50 … own … steps <n> of <m> ratio …` mit `steps` ≥ 3, `p50` und `own`
gesetzt, `ratio` zwischen 0.5 und 2.0 (`of` zählt die fertigen Schritte, `steps` die mit einer Näherung).

Regeln:
- `ratio` < 0.5 oder > 2.0: die Näherung weicht systematisch ab — **Regel M10 = nur Drift**: `tps_own` zählt nur
  für `tps_drift`, nicht in §6.3/§6.4; Task 5 führt ihren bedingten Schritt aus.
- `of` ≥ 3, aber `steps` < 3: die Schritte des Modells tragen weder einen `reasoning`-Teil noch `time.streamed`
  (Spec §2.6) — ohne Beginn keine Näherung, auch nach einem weiteren Auftrag nicht. Mit BLOCKED enden und den
  Betreiber bitten, `[roles.builder].model` im Wegwerf-Repository aus Plan C, Task 14, auf ein Modell zu stellen,
  das `reasoning` schreibt (Hinweis an den Controller oben). Danach die Unterschritte 1.–4. unter „Kein
  Ergebnis“ ausführen (ein Auftrag mit dem neuen Modell) — erst dann ist die jüngste `builder`-Session eine
  des neuen Modells; die Ausgabe von `tps.py` in 3. muss den neuen Slug nennen.
- Kein Ergebnis (`no opencode session …`, `of` < 3, `p50` oder `top` leer): einen Auftrag nachholen, der
  mindestens drei Schritte über 20 Ausgabetokens und 0,2 s braucht (Datei schreiben, committen, melden) — im
  Wegwerf-Repository aus Plan C, Task 14 („Darin“: `cd ~/Scripts/lh-providers-probe && …`):
  1. Darin: `lean-herdr dispatch builder --worktree probe-c` — Expected: `"ok": true`, `agent` `builder-probe-c`.
  2. Darin: `lean-herdr dispatch order --to builder-probe-c --message "Create notes.txt with one line naming three
     prime numbers, commit it, then report done."` → Task-ID O, danach
     `lean-herdr dispatch builder --worktree probe-c --await --task-id O --timeout-ms 180000` — Expected:
     `state: "completed"`.
  3. Diesen Schritt (`tps.py`) wiederholen. Bleibt es leer oder gilt dann die Regel für `of` ≥ 3 und `steps` < 3:
     nach 4. mit BLOCKED enden.
  4. Aufräumen, was 1. angelegt hat: `<id>` ist `open_workspace_id` des Eintrags mit `branch` `probe-c` in
     `herdr worktree list --cwd ~/Scripts/lh-providers-probe`; `herdr workspace close <id>`, danach darin
     `wt remove probe-c --yes`. Run: `/usr/bin/python3 /tmp/lh-d-probe/serves.py` — Expected: kein `serve` mehr aus
     dem Pane von `builder-probe-c`.

### Schritt 7 — Festhalten und Aufräumen

Run: `rm -rf /tmp/lh-d-probe`

Die Platzhalter in spitzen Klammern durch die Ergebnisse ersetzen, bevor der Aufruf läuft:

@call remember_decision("lean-herdr providers plan D, task 1: M1 dispatch <n> production LOC after plan C, store <n>, observe <n>. M8 = <plain|include> (usage.cost <with|without> usage.include). M11 providers <equal|equal after normalisation>, activity model = <slug|permaslug|unchecked>. M10 ratio <x> over <n> steps = <counts|drift only>.")
@phase-end

@phase "task-2"
## Task 2: `store` — Preisverlauf, Bindungen, Beobachtungen, `/activity`-Tage, Aufräumen

**Files:** Modify `lean_herdr/providers/store.py`, `tests/providers/test_store.py`.

**Consumes:** aus Plan C `lean_herdr/providers/store.py` — `@symbol replace_endpoints`, `@symbol _guard`,
`@symbol _rows`, `@symbol read_provider` (Muster für `mode=rw` ohne `c`), `CONSUMER_COLUMNS`, `LLM_BUSY_MS`,
`SCHEMA_VERSION`; die Tabellen `price_log`, `load_log`, `session_bind`, `request_obs`, `activity_day` stehen im
Schema seit Plan C. Spec §7.1, §7.2 (Tabelle der Anlässe, Schritt 5), §8, §9 (`store`).

**Interfaces — Produces** (alle Schreibfunktionen ohne eigene Transaktion, der Aufrufer klammert):
- `PRICE_COLUMNS`, `OBSERVATION_COLUMNS`
- `replace_endpoints(con, model, rows, *, fetched_at)` schreibt zusätzlich `price_log` fort: gleiche
  `PRICE_COLUMNS` wie die jüngste Zeile des Tags → deren `last_seen = fetched_at`; sonst neue Zeile
- `price_log(con, model, tag) -> list[dict]` (älteste zuerst), `price_at(con, model, tag, at) -> dict | None`
- `load_at(con, loader, model, at) -> dict | None`,
  `loads_since(con, model, since, *, role=None, loader=None) -> list[dict]`
- `bind_session(con, session_id, agent, *, at) -> None` (Upsert, `ingested_until` bleibt),
  `bound_sessions(con) -> list[dict]`, `set_ingested(con, session_id, until_ms) -> None`
- `add_observation(con, row) -> None` (`INSERT OR IGNORE` je `(source, ref)`),
  `observations(con, model, *, since) -> list[dict]`, `pending_observations(con) -> list[dict]`,
  `complete_observation(con, source, ref, *, tag, predicted_cost) -> None`
- `replace_activity(con, rows, *, fetched_at) -> None` (je Datum ersetzt), `last_activity_fetch(con) -> float | None`,
  `activity(con, model) -> list[dict]`
- `cleanup(con, *, cutoff) -> None`
- `record_llm_request(model: str, answer: str, *, at: float | None = None) -> None` — eigene Verbindung
  `mode=rw` ohne `c`, `LLM_BUSY_MS`, wirft nie

### Schritt 1 — Tests zuerst

`tests/providers/test_store.py`, ans Ende anhängen:

    # -- part D: price history, bindings, observations, activity (plan D) ---------------

    #: 2026-09-10 00:26:40 UTC -- the cutoff of the cleanup test.
    CUTOFF = 1_789_000_000.0

    #: One chat answer as OpenRouter sends it (shape measured 2026-09-18, plan D task 1).
    ANSWER_2026_09_18 = json.dumps(
        {
            "id": "gen-1789700000-abc",
            "provider": "Google AI Studio",
            "model": "google/gemini-3.8-flash",
            "choices": [{"message": {"content": "feat(x): y"}}],
            "usage": {
                "prompt_tokens": 1200,
                "completion_tokens": 40,
                "total_tokens": 1240,
                "prompt_tokens_details": {"cached_tokens": 1000},
                "cost": 0.000123,
            },
        }
    )


    def observed(con, **row):
        base = {
            "source": "opencode",
            "loader": "b",
            "model": "a/m",
            "at": 10.0,
            "input": 1,
            "cache_read": 0,
            "cache_write": 0,
            "output": 1,
        }
        store.add_observation(con, {**base, **row})


    def first_seen_at(con, at: float) -> float:
        row = store.price_at(con, "a/m", "x/fp8", at)
        assert row is not None
        return row["first_seen"]


    def top_at(con, loader: str, model: str, at: float) -> str:
        row = store.load_at(con, loader, model, at)
        assert row is not None
        return row["top_tag"]


    def test_a_repeated_price_moves_last_seen_and_a_changed_one_opens_a_row(data_dir):
        con = store.connect()
        overrides = '[{"min_prompt_tokens": 32000, "prompt": "0.000001"}]'
        for at, rest in [
            (10.0, {"discount": 0.28}),
            (20.0, {"discount": 0.28}),
            (30.0, {"discount": 0.0}),
            (40.0, {"discount": 0.0, "overrides_json": overrides}),
        ]:
            with store.transaction(con):
                store.replace_endpoints(con, "a/m", [endpoint_row("x/fp8", **rest)], fetched_at=at)
        history = store.price_log(con, "a/m", "x/fp8")
        assert [(r["first_seen"], r["last_seen"], r["discount"]) for r in history] == [
            (10.0, 20.0, 0.28),
            (30.0, 30.0, 0.0),
            (40.0, 40.0, 0.0),
        ]
        assert first_seen_at(con, 25.0) == 10.0
        assert first_seen_at(con, 30.0) == 30.0
        assert store.price_at(con, "a/m", "x/fp8", 5.0) is None
        con.close()


    def test_a_session_binding_is_an_upsert_that_keeps_its_watermark(data_dir):
        con = store.connect()
        with store.transaction(con):
            store.bind_session(con, "ses_1", "builder-feat", at=10.0)
            store.set_ingested(con, "ses_1", 5_000)
            store.bind_session(con, "ses_1", "builder-feat", at=20.0)
        assert store.bound_sessions(con) == [
            {"session_id": "ses_1", "agent": "builder-feat", "bound_at": 20.0, "ingested_until": 5_000}
        ]
        con.close()


    def test_an_observation_is_kept_once_per_source_and_ref(data_dir):
        con = store.connect()
        with store.transaction(con):
            observed(con, ref="msg_1", output=7)
            observed(con, ref="msg_1", output=99)
        assert [r["output"] for r in store.observations(con, "a/m", since=0.0)] == [7]
        assert store.observations(con, "a/m", since=11.0) == []
        con.close()


    def test_pending_rows_are_untagged_llm_rows_and_tagged_rows_without_a_prediction(data_dir):
        con = store.connect()
        with store.transaction(con):
            observed(con, source="llm", ref="gen-1", loader="llm:a/m")
            observed(con, ref="msg_1")
            observed(con, ref="msg_2", tag="x/fp8")
            observed(con, ref="msg_3", tag="x/fp8", predicted_cost=0.1)
        assert [r["ref"] for r in store.pending_observations(con)] == ["gen-1", "msg_2"]
        with store.transaction(con):
            store.complete_observation(con, "llm", "gen-1", tag="x/fp8", predicted_cost=0.2)
        assert [r["ref"] for r in store.pending_observations(con)] == ["msg_2"]
        [done] = [r for r in store.observations(con, "a/m", since=0.0) if r["ref"] == "gen-1"]
        assert (done["tag"], done["predicted_cost"]) == ("x/fp8", 0.2)
        con.close()


    def test_the_load_row_that_contains_a_moment(data_dir):
        con = store.connect()
        with store.transaction(con):
            store.open_load(con, "b", "builder", "a/m", "x/fp8", at=10.0)
            store.open_load(con, "b", "builder", "a/m", "y/fp8", at=20.0)
            store.open_load(con, "b", "builder", "z/m", "z/fp8", at=30.0)
            store.open_load(con, "llm:a/m", None, "a/m", "w/fp8", at=5.0)
        assert top_at(con, "b", "a/m", 15.0) == "x/fp8"
        assert top_at(con, "b", "a/m", 20.0) == "y/fp8"
        assert store.load_at(con, "b", "a/m", 35.0) is None, "that row ended when z/m was loaded"
        assert store.load_at(con, "b", "a/m", 5.0) is None
        assert top_at(con, "b", "z/m", 99.0) == "z/fp8"
        assert [r["top_tag"] for r in store.loads_since(con, "a/m", 25.0, role="builder")] == ["y/fp8"]
        assert [r["top_tag"] for r in store.loads_since(con, "a/m", 0.0, loader="llm:a/m")] == ["w/fp8"]
        con.close()


    def test_activity_is_replaced_per_date(data_dir):
        def day(date: str, usage: float) -> dict:
            return {"date": date, "model": "a/m", "provider_name": "X", "requests": 1, "usage": usage}

        con = store.connect()
        with store.transaction(con):
            store.replace_activity(
                con, [day("2026-09-13", 1.0), day("2026-09-14", 2.0)], fetched_at=10.0
            )
        with store.transaction(con):
            store.replace_activity(con, [day("2026-09-14", 3.0)], fetched_at=20.0)
        assert [(r["date"], r["usage"]) for r in store.activity(con, "a/m")] == [
            ("2026-09-13", 1.0),
            ("2026-09-14", 3.0),
        ]
        assert store.last_activity_fetch(con) == 20.0
        assert store.activity(con, "b/m") == []
        con.close()


    def test_an_llm_request_is_recorded_as_openrouter_answered_it(data_dir):
        store.connect().close()
        store.record_llm_request("google/gemini-3.8-flash", ANSWER_2026_09_18, at=50.0)
        con = store.connect()
        rows = store.observations(con, "google/gemini-3.8-flash", since=0.0)
        con.close()
        assert rows == [
            {
                "source": "llm",
                "ref": "gen-1789700000-abc",
                "loader": "llm:google/gemini-3.8-flash",
                "model": "google/gemini-3.8-flash",
                "tag": None,
                "provider_name": "Google AI Studio",
                "at": 50.0,
                "input": 200,
                "cache_read": 1000,
                "cache_write": 0,
                "output": 40,
                "tps": None,
                "predicted_cost": None,
                "actual_cost": 0.000123,
            }
        ]


    def test_an_answer_without_cache_details_or_provider_still_counts(data_dir):
        store.connect().close()
        plain = json.dumps({"id": "gen-2", "usage": {"prompt_tokens": 70, "completion_tokens": 5}})
        store.record_llm_request("a/m", plain, at=60.0)
        con = store.connect()
        [row] = store.observations(con, "a/m", since=0.0)
        con.close()
        assert (row["input"], row["cache_read"], row["output"]) == (70, 0, 5)
        assert (row["provider_name"], row["actual_cost"]) == (None, None)


    def test_recording_never_creates_the_file(data_dir):
        store.record_llm_request("a/m", ANSWER_2026_09_18)
        assert not store.path().exists()


    def test_a_newer_store_records_nothing_and_raises_nothing(data_dir):
        """Spec 8: a foreign version makes the file unusable -- the commit path leaves it alone."""
        store.connect().close()
        set_version(2)
        store.record_llm_request("a/m", ANSWER_2026_09_18)
        raw = sqlite3.connect(store.path())
        count = raw.execute("SELECT COUNT(*) FROM request_obs").fetchone()[0]
        raw.close()
        assert count == 0


    @pytest.mark.parametrize(
        "answer",
        ["not json", "[]", json.dumps({"choices": []}), json.dumps({"id": ""})],
        ids=["no-json", "a-list", "no-id", "empty-id"],
    )
    def test_an_answer_without_an_id_records_nothing(data_dir, answer):
        store.connect().close()
        store.record_llm_request("a/m", answer)
        con = store.connect()
        assert store.observations(con, "a/m", since=0.0) == []
        con.close()


    def test_a_busy_store_swallows_the_record(data_dir, monkeypatch):
        monkeypatch.setattr(store, "LLM_BUSY_MS", 20)
        holder = store.connect()
        holder.execute("BEGIN IMMEDIATE")
        try:
            store.record_llm_request("a/m", ANSWER_2026_09_18)
        finally:
            holder.execute("ROLLBACK")
            holder.close()
        con = store.connect()
        assert store.observations(con, "a/m", since=0.0) == []
        con.close()


    def test_cleanup_drops_the_old_and_keeps_what_must_stay(data_dir):
        old, new = CUTOFF - 1_000, CUTOFF + 1_000
        con = store.connect()
        with store.transaction(con):
            store.replace_endpoints(
                con, "a/m", [endpoint_row("x/fp8", discount=0.28)], fetched_at=old - 10
            )
            store.replace_endpoints(con, "a/m", [endpoint_row("x/fp8", discount=0.0)], fetched_at=old)
            observed(con, ref="msg_old", at=old, loader="b-idle")
            observed(con, ref="msg_new", at=new, loader="b-busy")
            store.replace_activity(
                con,
                [
                    {
                        "date": "2026-09-09",
                        "model": "a/m",
                        "provider_name": "X",
                        "requests": 1,
                        "usage": 0.1,
                    },
                    {
                        "date": "2026-09-10",
                        "model": "a/m",
                        "provider_name": "X",
                        "requests": 1,
                        "usage": 0.1,
                    },
                ],
                fetched_at=new,
            )
            store.bind_session(con, "ses_old", "b-idle", at=old)
            store.bind_session(con, "ses_new", "b-busy", at=new)
            con.execute(
                "INSERT INTO load_log VALUES ('b-gone', 'builder', 'a/m', 'x/fp8', ?, ?)",
                (old - 5, old),
            )
            store.open_load(con, "b-idle", "builder", "a/m", "x/fp8", at=old)
            store.open_load(con, "b-busy", "builder", "a/m", "x/fp8", at=old)
            store.open_load(con, "llm:a/m", None, "a/m", "x/fp8", at=old)
        with store.transaction(con):
            store.cleanup(con, cutoff=CUTOFF)
        assert [r["first_seen"] for r in store.price_log(con, "a/m", "x/fp8")] == [old], (
            "the newest stays"
        )
        assert [r["ref"] for r in store.observations(con, "a/m", since=0.0)] == ["msg_new"]
        assert [r["date"] for r in store.activity(con, "a/m")] == ["2026-09-10"]
        assert [r["session_id"] for r in store.bound_sessions(con)] == ["ses_new"]
        loaders = {row[0] for row in con.execute("SELECT loader FROM load_log")}
        assert loaders == {"b-busy", "llm:a/m"}, "an llm: row stays open: only a switch reopens it"
        con.close()

Run: `uv run pytest -q tests/providers/test_store.py` — Expected: FAIL (`AttributeError: module
'lean_herdr.providers.store' has no attribute 'price_log'`).

### Schritt 2 — `lean_herdr/providers/store.py`

1. Importe: `import time` zu den stdlib-Importen (alphabetisch nach `import sqlite3`).
2. Nach dem Tupel `CONSUMER_COLUMNS` einfügen:

       #: What `price_log` keeps per change (spec 7.1): a fetch that repeats them moves `last_seen` only.
       PRICE_COLUMNS = ("prompt", "completion", "cache_read", "cache_write", "discount", "overrides_json")

       #: One observed request (spec 7.1), in table order.
       OBSERVATION_COLUMNS = (
           "source",
           "ref",
           "loader",
           "model",
           "tag",
           "provider_name",
           "at",
           "input",
           "cache_read",
           "cache_write",
           "output",
           "tps",
           "predicted_cost",
           "actual_cost",
       )

3. Vor `def replace_endpoints(` einfügen:

       def _log_price(con: sqlite3.Connection, model: str, row: Mapping[str, Any], at: float) -> None:
           """Carry the price history on: the same prices move `last_seen`, others open a row (spec 7.2)."""
           tag = row.get("tag")
           last = con.execute(
               f"SELECT first_seen, {', '.join(PRICE_COLUMNS)} FROM price_log "
               "WHERE model = ? AND tag = ? ORDER BY first_seen DESC LIMIT 1",
               (model, tag),
           ).fetchone()
           if last is not None and all(last[key] == row.get(key) for key in PRICE_COLUMNS):
               con.execute(
                   "UPDATE price_log SET last_seen = ? WHERE model = ? AND tag = ? AND first_seen = ?",
                   (at, model, tag, last["first_seen"]),
               )
               return
           marks = ", ".join("?" for _ in PRICE_COLUMNS)
           con.execute(
               f"INSERT OR REPLACE INTO price_log (model, tag, first_seen, last_seen, "
               f"{', '.join(PRICE_COLUMNS)}) VALUES (?, ?, ?, ?, {marks})",
               (model, tag, at, at, *(row.get(key) for key in PRICE_COLUMNS)),
           )

4. In `replace_endpoints` (`@symbol replace_endpoints`): den Docstring ersetzen durch
   `"""Every endpoint row of `model` replaced by `rows`, the price history carried on (spec 7.2)."""` und im
   Block `with _guard():` nach dem Aufruf `con.executemany(` … `)` anfügen (gleiche Einrückung wie
   `con.executemany`):

           for row in rows:
               _log_price(con, model, row, fetched_at)

5. Ans Ende der Datei anhängen:

       def price_log(con: sqlite3.Connection, model: str, tag: str) -> list[dict[str, Any]]:
           """One endpoint's price history, oldest first (spec 7.1)."""
           with _guard():
               return _rows(
                   con.execute(
                       "SELECT * FROM price_log WHERE model = ? AND tag = ? ORDER BY first_seen",
                       (model, tag),
                   )
               )


       def price_at(con: sqlite3.Connection, model: str, tag: str, at: float) -> dict[str, Any] | None:
           """The price row that held at `at`: the newest with `first_seen <= at` (spec 7.2 step 3)."""
           with _guard():
               row = con.execute(
                   "SELECT * FROM price_log WHERE model = ? AND tag = ? AND first_seen <= ? "
                   "ORDER BY first_seen DESC LIMIT 1",
                   (model, tag, at),
               ).fetchone()
           return None if row is None else dict(row)


       def load_at(con: sqlite3.Connection, loader: str, model: str, at: float) -> dict[str, Any] | None:
           """The loader's load row of `model` that contains `at` -- None when none does (spec 7.2)."""
           with _guard():
               row = con.execute(
                   "SELECT * FROM load_log WHERE loader = ? AND model = ? AND loaded_at <= ? "
                   "AND (ended_at IS NULL OR ended_at > ?) ORDER BY loaded_at DESC LIMIT 1",
                   (loader, model, at, at),
               ).fetchone()
           return None if row is None else dict(row)


       def loads_since(
           con: sqlite3.Connection,
           model: str,
           since: float,
           *,
           role: str | None = None,
           loader: str | None = None,
       ) -> list[dict[str, Any]]:
           """Load rows of `model` open or ended from `since` on -- a role's agents, or one loader."""
           column, value = ("role", role) if role is not None else ("loader", loader)
           with _guard():
               return _rows(
                   con.execute(
                       f"SELECT * FROM load_log WHERE {column} = ? AND model = ? "
                       "AND (ended_at IS NULL OR ended_at >= ?) ORDER BY loaded_at",
                       (value, model, since),
                   )
               )


       def bind_session(con: sqlite3.Connection, session_id: str, agent: str, *, at: float) -> None:
           """The session belongs to `agent` -- an upsert; how far it was taken over stays (spec 7.2)."""
           with _guard():
               con.execute(
                   "INSERT INTO session_bind (session_id, agent, bound_at) VALUES (?, ?, ?) "
                   "ON CONFLICT (session_id) DO UPDATE SET agent = excluded.agent, "
                   "bound_at = excluded.bound_at",
                   (session_id, agent, at),
               )


       def bound_sessions(con: sqlite3.Connection) -> list[dict[str, Any]]:
           with _guard():
               return _rows(con.execute("SELECT * FROM session_bind ORDER BY bound_at, session_id"))


       def set_ingested(con: sqlite3.Connection, session_id: str, until_ms: int) -> None:
           """The watermark: `session_message.time_created` (ms) of the last request taken over."""
           with _guard():
               con.execute(
                   "UPDATE session_bind SET ingested_until = ? WHERE session_id = ?",
                   (until_ms, session_id),
               )


       def add_observation(con: sqlite3.Connection, row: Mapping[str, Any]) -> None:
           """One observed request; a `(source, ref)` seen before stays as it was."""
           marks = ", ".join("?" for _ in OBSERVATION_COLUMNS)
           with _guard():
               con.execute(
                   f"INSERT OR IGNORE INTO request_obs ({', '.join(OBSERVATION_COLUMNS)}) VALUES ({marks})",
                   tuple(row.get(key) for key in OBSERVATION_COLUMNS),
               )


       def observations(con: sqlite3.Connection, model: str, *, since: float) -> list[dict[str, Any]]:
           """Every observed request of `model` from `since` on, oldest first."""
           with _guard():
               return _rows(
                   con.execute(
                       "SELECT * FROM request_obs WHERE model = ? AND at >= ? ORDER BY at, ref",
                       (model, since),
                   )
               )


       def pending_observations(con: sqlite3.Connection) -> list[dict[str, Any]]:
           """Rows still waiting: `llm` rows without a tag, tagged rows without a prediction (spec 7.2)."""
           with _guard():
               return _rows(
                   con.execute(
                       "SELECT * FROM request_obs WHERE (tag IS NULL AND source = 'llm') "
                       "OR (tag IS NOT NULL AND predicted_cost IS NULL) ORDER BY at, ref"
                   )
               )


       def complete_observation(
           con: sqlite3.Connection,
           source: str,
           ref: str,
           *,
           tag: str | None,
           predicted_cost: float | None,
       ) -> None:
           with _guard():
               con.execute(
                   "UPDATE request_obs SET tag = ?, predicted_cost = ? WHERE source = ? AND ref = ?",
                   (tag, predicted_cost, source, ref),
               )


       def replace_activity(
           con: sqlite3.Connection, rows: Sequence[Mapping[str, Any]], *, fetched_at: float
       ) -> None:
           """`/activity`'s days: every date in `rows` replaced by them (spec 7.2 step 4)."""
           dates = sorted({row["date"] for row in rows})
           with _guard():
               con.executemany("DELETE FROM activity_day WHERE date = ?", [(date,) for date in dates])
               con.executemany(
                   "INSERT INTO activity_day (date, model, provider_name, requests, usage, fetched_at) "
                   "VALUES (?, ?, ?, ?, ?, ?)",
                   [
                       (r["date"], r["model"], r["provider_name"], r["requests"], r["usage"], fetched_at)
                       for r in rows
                   ],
               )


       def last_activity_fetch(con: sqlite3.Connection) -> float | None:
           """When `/activity` answered last -- None when never (or never with a row)."""
           with _guard():
               value = con.execute("SELECT MAX(fetched_at) FROM activity_day").fetchone()[0]
           return None if value is None else float(value)


       def activity(con: sqlite3.Connection, model: str) -> list[dict[str, Any]]:
           """Every stored `/activity` row of `model`, by date and provider."""
           with _guard():
               return _rows(
                   con.execute(
                       "SELECT * FROM activity_day WHERE model = ? ORDER BY date, provider_name", (model,)
                   )
               )


       def cleanup(con: sqlite3.Connection, *, cutoff: float) -> None:
           """Everything older than `cutoff` goes (spec 7.2 step 5) -- with three exceptions.

           The newest price row of each endpoint stays: it is what the next fetch compares with. An open
           load row of an agent stays while it has requests; one of `llm:<slug>` always stays, because
           only a switch opens it again.
           """
           day = time.strftime("%Y-%m-%d", time.gmtime(max(cutoff, 0.0)))
           with _guard():
               con.execute("DELETE FROM request_obs WHERE at < ?", (cutoff,))
               con.execute("DELETE FROM activity_day WHERE date < ?", (day,))
               con.execute("DELETE FROM session_bind WHERE bound_at < ?", (cutoff,))
               con.execute("DELETE FROM load_log WHERE ended_at IS NOT NULL AND ended_at < ?", (cutoff,))
               con.execute(
                   "DELETE FROM load_log WHERE ended_at IS NULL AND role IS NOT NULL AND loaded_at < ? "
                   "AND NOT EXISTS (SELECT 1 FROM request_obs AS r WHERE r.loader = load_log.loader)",
                   (cutoff,),
               )
               con.execute(
                   "DELETE FROM price_log WHERE last_seen < ? AND first_seen < (SELECT MAX(p.first_seen) "
                   "FROM price_log AS p WHERE p.model = price_log.model AND p.tag = price_log.tag)",
                   (cutoff,),
               )


       def _tokens(value: Any) -> int:
           return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


       def record_llm_request(model: str, answer: str, *, at: float | None = None) -> None:
           """One `llm.py` answer into `request_obs` -- or nothing, and never a raise (spec 7.2).

           `mode=rw` WITHOUT `c` and `LLM_BUSY_MS`, like `read_provider`: the commit path never
           creates the file and never waits long. What OpenRouter answered is exact -- who served
           (`provider`) and what it cost (`usage.cost`); `tag` and `predicted_cost` follow from
           `observe.collect`. An answer without an `id` has no key and is left out.
           """
           try:
               data = json.loads(answer)
               ref = data.get("id") if isinstance(data, dict) else None
               if not isinstance(ref, str) or not ref:
                   return
               usage = data.get("usage")
               usage = usage if isinstance(usage, dict) else {}
               details = usage.get("prompt_tokens_details")
               cached = _tokens(details.get("cached_tokens")) if isinstance(details, dict) else 0
               cost, provider = usage.get("cost"), data.get("provider")
               row = {
                   "source": "llm",
                   "ref": ref,
                   "loader": f"llm:{model}",
                   "model": model,
                   "provider_name": provider if isinstance(provider, str) and provider else None,
                   "at": time.time() if at is None else at,
                   "input": max(_tokens(usage.get("prompt_tokens")) - cached, 0),
                   "cache_read": cached,
                   "cache_write": 0,
                   "output": _tokens(usage.get("completion_tokens")),
                   "actual_cost": (
                       float(cost)
                       if isinstance(cost, (int, float)) and not isinstance(cost, bool)
                       else None
                   ),
               }
               con = sqlite3.connect(
                   f"{path().absolute().as_uri()}?mode=rw", uri=True, timeout=LLM_BUSY_MS / 1000
               )
           except Exception:  # noqa: BLE001 -- the commit path never raises
               return
           try:
               con.execute(f"PRAGMA busy_timeout = {LLM_BUSY_MS}")
               if con.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION:
                   add_observation(con, row)
                   con.commit()
           except Exception:  # noqa: BLE001 -- the commit path never raises
               return
           finally:
               con.close()

Run: `uv run pytest -q tests/providers/test_store.py tests/providers/test_imports.py` — Expected: PASS (auch
`test_the_store_pulls_no_other_module_of_the_package`: `time` ist stdlib).

### Schritt 3 — Messen, prüfen, committen

@call loc("providers/store")
@call verify(lean_herdr/providers/store.py tests/providers/test_store.py)
@call py_gate(lean_herdr/providers/store.py tests/providers/test_store.py)
@call commit("lean_herdr/providers/store.py tests/providers/test_store.py", "feat(providers): keep a price history, session bindings, observed requests and activity days")
@call remember_decision("lean-herdr providers plan D store: replace_endpoints carries price_log on inside the caller's transaction; request_obs rows go in via add_observation (INSERT OR IGNORE per source/ref) and are completed by complete_observation; record_llm_request opens mode=rw without c, LLM_BUSY_MS, and never raises; cleanup(cutoff) keeps the newest price row per endpoint and every open llm: load row.")
@phase-end

@phase "task-3"
## Task 3: `observe.collect` — gebundene Sessions, Tags, Vorhersagen

**Files:** Modify `lean_herdr/providers/observe.py`. Create `tests/providers/test_collect.py`.

**Consumes:** Task 2 (`bound_sessions`, `set_ingested`, `load_at`, `add_observation`, `pending_observations`,
`complete_observation`, `price_at`); aus Plan C `lean_herdr/providers/observe.py` (`@symbol _request`,
`@symbol _count`, `@symbol opencode_requests`, `_REQUESTS_SQL`), `pricing.prices_at`/`request_cost`,
`tests/providers/opencode_db.py` (`@symbol make_opencode_db`, `@symbol Step`, `Session`: die Form von opencode
2.0, je Session ein `user`-Eintrag mit `seq` 0, dann je `Step` ein `assistant`-Eintrag mit der ID
`<session>-msg-<seq>`; `Step` trägt `reasoning_ms`, `tool_at_ms`, `streamed_ms`, `completed_ms` und `finished` —
unverändert aus Plan C). Spec §2.6, §7.2 Schritte 1–3, §8 (`no_sessions`), §9 (`observe`). opencode 2.0: ein
Request ist ein `assistant`-Eintrag in `session_message` mit `data.time.completed` und `data.tokens.input`,
`ref` = seine `id`, `at` = `time_created / 1000` (Beginn des Schritts); die Session steht in `session_v2`.

**Interfaces — Produces:**
- `collect(con, cfg, *, with_activity: bool, request=openrouter.request, env: Mapping[str, str] | None = None,
  now: Callable[[], float] = time.time, db_path: Path | None = None) -> str | None` — in dieser Task die
  Schritte 1–3; Task 4 ergänzt `/activity` und das Aufräumen. Wirft nur `StoreError`.
- `MIN_TPS_TOKENS = 20`, `MIN_TPS_SECONDS = 0.2`, `DAY_S = 86_400.0`
- `_STEPS_SQL` — die fertigen Schritte einer Session nach ihrem Wasserstand (`type = 'assistant'`,
  `data.time.completed` und `data.tokens.input` gesetzt, `time_created > ?`)
- `_open_opencode(db_path) -> sqlite3.Connection | None` (auch von `opencode_requests` benutzt),
  `_data(raw) -> dict`, `_as_request(row) -> Request`, `_moment(value) -> int | None`,
  `_times(content, kind, key) -> list[int]`, `_tps(data, output) -> float | None` (`data` = `data` eines
  `assistant`-Eintrags)

### Schritt 1 — Tests zuerst

`tests/providers/test_collect.py` anlegen:

    """Part D's collection: bound sessions out of opencode.db, tags, predictions (spec 7.2).

    Moments are 2026-09-14 12:00 UTC and around it; prices are per token, as the endpoint table keeps them.
    """

    import json
    import sqlite3

    import pytest

    from lean_herdr.providers import observe, store
    from lean_herdr.settings import ProvidersSettings
    from tests.providers.helpers import endpoint_row
    from tests.providers.opencode_db import Session, Step, make_opencode_db

    SLUG = "deepseek/deepseek-v3.2"
    AGENT = "builder-feat"
    LLM = "llm:" + SLUG
    #: 2026-09-14 12:00 UTC, in seconds and in opencode's milliseconds.
    NOON = 1_789_387_200.0
    NOON_MS = 1_789_387_200_000
    CFG = ProvidersSettings()


    @pytest.fixture
    def con(data_dir):
        connection = store.connect()
        yield connection
        connection.close()


    def loaded(con, loader, top, *, at, role="builder", model=SLUG):
        with store.transaction(con):
            store.open_load(con, loader, role, model, top, at=at)


    def bound(con, session, agent=AGENT):
        with store.transaction(con):
            store.bind_session(con, session, agent, at=NOON)


    def priced(con, *, at, **prices):
        with store.transaction(con):
            store.replace_endpoints(
                con,
                SLUG,
                [endpoint_row("gmicloud/fp8", provider_name="GMICloud", **prices)],
                fetched_at=at,
            )


    def recorded(con, ref, *, at, **rest):
        row = {
            "source": "llm",
            "ref": ref,
            "loader": LLM,
            "model": SLUG,
            "at": at,
            "input": 1000,
            "cache_read": 500,
            "cache_write": 0,
            "output": 100,
            **rest,
        }
        with store.transaction(con):
            store.add_observation(con, row)


    def collect(con, db, *, now=NOON + 3_600, with_activity=False, **kwargs):
        return observe.collect(
            con, CFG, with_activity=with_activity, now=lambda: now, db_path=db, **kwargs
        )


    def one_session(tmp_path, *steps, provider="openrouter"):
        session = Session(
            "ses_1", "builder", SLUG, provider=provider, updated_ms=NOON_MS, steps=list(steps)
        )
        return make_opencode_db(tmp_path / "opencode.db", [session])


    def rows(con):
        return store.observations(con, SLUG, since=0.0)


    def test_only_bound_sessions_over_openrouter_are_taken_over(con, tmp_path):
        db = make_opencode_db(
            tmp_path / "opencode.db",
            [
                Session(
                    "ses_bound",
                    "builder",
                    SLUG,
                    updated_ms=NOON_MS,
                    steps=[
                        Step(
                            at_ms=NOON_MS,
                            input=100,
                            output=50,
                            reasoning=10,
                            cache_read=900,
                            tool_at_ms=NOON_MS + 5_000,
                            completed_ms=NOON_MS + 65_000,
                        )
                    ],
                ),
                Session("ses_loose", "builder", SLUG, updated_ms=NOON_MS, steps=[Step(NOON_MS, 1, 1)]),
                Session(
                    "ses_direct",
                    "builder",
                    SLUG,
                    provider="deepseek",
                    updated_ms=NOON_MS,
                    steps=[Step(NOON_MS, 1, 1)],
                ),
            ],
        )
        loaded(con, AGENT, "gmicloud/fp8", at=NOON - 60)
        loaded(con, AGENT, "novita/fp8", at=NOON + 30)
        bound(con, "ses_bound")
        bound(con, "ses_direct")
        collect(con, db)
        [row] = rows(con)
        assert (row["source"], row["ref"], row["loader"], row["model"]) == (
            "opencode",
            "ses_bound-msg-1",
            AGENT,
            SLUG,
        )
        assert row["at"] == NOON, "the step's begin: milliseconds in session_message, seconds here"
        assert row["tag"] == "gmicloud/fp8", "the top loaded when the step began, not when it ended"
        assert (row["input"], row["cache_read"], row["cache_write"], row["output"]) == (100, 900, 0, 60)


    def test_the_watermark_reads_each_step_once(con, tmp_path):
        db = one_session(tmp_path, Step(at_ms=NOON_MS, input=5, output=5))
        bound(con, "ses_1")
        collect(con, db)
        with store.transaction(con):
            con.execute("DELETE FROM request_obs")
        collect(con, db)
        assert rows(con) == [], "the watermark, not the primary key, keeps the step out"
        late = {
            "time": {"created": NOON_MS + 1_000, "completed": NOON_MS + 2_000},
            "tokens": {"input": 7, "output": 3, "reasoning": 0, "cache": {"read": 0, "write": 0}},
        }
        raw = sqlite3.connect(db)
        raw.execute(
            "INSERT INTO session_message VALUES ('ses_1-late', 'ses_1', 'assistant', 9, ?, ?, ?)",
            (NOON_MS + 1_000, NOON_MS + 2_000, json.dumps(late)),
        )
        raw.commit()
        raw.close()
        collect(con, db)
        assert [row["ref"] for row in rows(con)] == ["ses_1-late"]
        assert store.bound_sessions(con)[0]["ingested_until"] == NOON_MS + 1_000


    def test_a_step_still_running_is_taken_over_by_a_later_collection(con, tmp_path):
        """A running step is its session's newest (spec 7.2): the watermark stays before it."""
        done = Step(at_ms=NOON_MS, input=5, output=5)
        db = one_session(
            tmp_path, done, Step(NOON_MS + 1_000, 7, 30, tool_at_ms=NOON_MS + 2_000, finished=False)
        )
        bound(con, "ses_1")
        collect(con, db)
        assert [row["ref"] for row in rows(con)] == ["ses_1-msg-1"]
        assert store.bound_sessions(con)[0]["ingested_until"] == NOON_MS
        # opencode finishes the step: the same entry, now with its end and its tokens.
        db.unlink()
        one_session(tmp_path, done, Step(NOON_MS + 1_000, 7, 30, tool_at_ms=NOON_MS + 2_000))
        collect(con, db)
        assert [row["ref"] for row in rows(con)] == ["ses_1-msg-1", "ses_1-msg-2"]
        assert store.bound_sessions(con)[0]["ingested_until"] == NOON_MS + 1_000


    #: When the odd entries below begin: after the session's one finished step.
    ODD_MS = NOON_MS + 1_000


    @pytest.mark.parametrize(
        ("kind", "data"),
        [
            ("assistant", {"time": {"created": ODD_MS, "completed": ODD_MS + 500}, "finish": "error"}),
            ("assistant", {"time": {"created": ODD_MS, "completed": ODD_MS + 500}, "tokens": {}}),
            ("assistant", {"time": {"created": ODD_MS}, "tokens": {"input": 5, "output": 5}}),
            (
                "user",
                {
                    "time": {"created": ODD_MS, "completed": ODD_MS + 500},
                    "tokens": {"input": 5, "output": 5},
                },
            ),
        ],
        ids=["failed-without-tokens", "empty-tokens", "no-end-yet", "a-user-entry"],
    )
    def test_only_a_finished_assistant_step_with_tokens_is_a_request(con, tmp_path, kind, data):
        """Anything else is no request, and the watermark does not move past it (spec 7.2)."""
        db = one_session(tmp_path, Step(at_ms=NOON_MS, input=5, output=5))
        raw = sqlite3.connect(db)
        raw.execute(
            "INSERT INTO session_message VALUES ('ses_1-odd', 'ses_1', ?, 9, ?, ?, ?)",
            (kind, ODD_MS, ODD_MS + 500, json.dumps(data)),
        )
        raw.commit()
        raw.close()
        bound(con, "ses_1")
        collect(con, db)
        assert [row["ref"] for row in rows(con)] == ["ses_1-msg-1"]
        assert store.bound_sessions(con)[0]["ingested_until"] == NOON_MS


    @pytest.mark.parametrize(
        ("step", "expected"),
        [
            (
                Step(
                    NOON_MS,
                    5,
                    150,
                    reasoning=50,
                    reasoning_ms=(NOON_MS + 1_000, NOON_MS + 1_500),
                    completed_ms=NOON_MS + 3_000,
                ),
                100.0,
            ),
            (Step(NOON_MS, 5, 200, streamed_ms=NOON_MS + 1_000, completed_ms=NOON_MS + 2_000), 200.0),
            (
                Step(
                    NOON_MS,
                    5,
                    200,
                    reasoning_ms=(NOON_MS + 1_000, NOON_MS + 1_500),
                    streamed_ms=NOON_MS + 2_000,
                    completed_ms=NOON_MS + 3_000,
                ),
                100.0,
            ),
            (
                Step(
                    NOON_MS,
                    5,
                    100,
                    reasoning_ms=(NOON_MS + 1_000, NOON_MS + 1_500),
                    tool_at_ms=NOON_MS + 2_000,
                    completed_ms=NOON_MS + 602_000,
                ),
                100.0,
            ),
            (Step(NOON_MS, 5, 100, tool_at_ms=NOON_MS + 2_000), None),
            (Step(NOON_MS, 5, 100, completed_ms=NOON_MS + 2_000), None),
            (Step(NOON_MS, 5, 19, reasoning_ms=(NOON_MS, NOON_MS + 1_000)), None),
            (Step(NOON_MS, 5, 100, reasoning_ms=(NOON_MS, NOON_MS + 199)), None),
        ],
        ids=[
            "reasoning-to-the-steps-end",
            "streamed-without-reasoning",
            "reasoning-before-streamed",
            "a-tools-run-is-left-out",
            "tool-without-a-begin",
            "text-without-a-begin",
            "under-20-tokens",
            "under-0.2-s",
        ],
    )
    def test_a_steps_tok_per_second(con, tmp_path, step, expected):
        db = one_session(tmp_path, step)
        bound(con, "ses_1")
        collect(con, db)
        [row] = rows(con)
        assert row["tps"] == (None if expected is None else pytest.approx(expected))


    def test_the_span_runs_from_the_earliest_begin_to_the_latest_end():
        """Several reasoning and tool items: the earliest reasoning start to the latest end (spec 7.2).

        The end is the last reasoning end or tool start, whichever is later -- never the tools' run.
        """
        data = {
            "time": {"created": 0, "completed": 900_000},
            "content": [
                {"type": "reasoning", "time": {"created": 2_000, "completed": 3_000}},
                {"type": "tool", "time": {"created": 3_000, "completed": 400_000}},
                {"type": "reasoning", "time": {"created": 1_000, "completed": 5_000}},
                {"type": "text", "text": "..."},
                {"type": "tool", "time": {"created": 4_000, "completed": 800_000}},
            ],
        }
        assert observe._tps(data, 400) == pytest.approx(100.0)


    def test_a_load_row_of_another_model_tags_nothing(con, tmp_path):
        db = one_session(tmp_path, Step(at_ms=NOON_MS, input=5, output=5))
        loaded(con, AGENT, "z-ai/fp8", at=NOON - 60, model="z-ai/glm-4.6")
        bound(con, "ses_1")
        collect(con, db)
        assert rows(con)[0]["tag"] is None


    def test_an_llm_row_gets_its_tag_and_every_tagged_row_its_predicted_cost(con, no_opencode_db):
        priced(con, at=NOON - 600, prompt=2e-7, completion=3e-7, cache_read=2e-8)
        loaded(con, LLM, "gmicloud/fp8", at=NOON - 300, role=None)
        recorded(con, "gen-early", at=NOON - 400)
        recorded(con, "gen-1", at=NOON)
        collect(con, no_opencode_db)
        by_ref = {row["ref"]: row for row in rows(con)}
        assert (by_ref["gen-early"]["tag"], by_ref["gen-early"]["predicted_cost"]) == (None, None)
        assert by_ref["gen-1"]["tag"] == "gmicloud/fp8"
        assert by_ref["gen-1"]["predicted_cost"] == pytest.approx(1000 * 2e-7 + 500 * 2e-8 + 100 * 3e-7)


    def test_the_prediction_takes_the_price_that_held_at_the_time(con, no_opencode_db):
        priced(con, at=NOON - 600, prompt=2e-7, completion=3e-7)
        priced(con, at=NOON - 60, prompt=4e-7, completion=3e-7)
        loaded(con, LLM, "gmicloud/fp8", at=NOON - 900, role=None)
        recorded(con, "gen-before", at=NOON - 300, cache_read=0, output=0)
        recorded(con, "gen-after", at=NOON, cache_read=0, output=0)
        collect(con, no_opencode_db)
        by_ref = {row["ref"]: row["predicted_cost"] for row in rows(con)}
        assert by_ref == {"gen-before": pytest.approx(2e-4), "gen-after": pytest.approx(4e-4)}


    def test_an_opencode_db_without_the_expected_tables_takes_nothing_over(con, tmp_path):
        """1.x's `session` table, no `session_v2`: nothing is taken over (spec 8)."""
        db = tmp_path / "opencode.db"
        raw = sqlite3.connect(db)
        raw.execute("CREATE TABLE session (id TEXT)")
        raw.close()
        bound(con, "ses_1")
        assert collect(con, db) is None
        assert rows(con) == []

Run: `uv run pytest -q tests/providers/test_collect.py` — Expected: FAIL (`AttributeError: module
'lean_herdr.providers.observe' has no attribute 'collect'`).

### Schritt 2 — `lean_herdr/providers/observe.py`

1. Den Modul-Docstring ersetzen durch:

       """What was observed: requests out of opencode.db and llm.py, and the measures that correct a rank.

       Part C reads opencode.db for a role's token mix (spec 6.3 step 4). Part D collects: a bound
       session's requests with their tok/s, the tag each request ran under and the cost predicted for
       it, and OpenRouter's `/activity` bill -- and draws the measures and warnings from them (spec 7).
       opencode.db is read `mode=ro`, without `immutable` so that the newest steps in its WAL count,
       and never written (spec 1.2 D13).
       """

2. Importe: `from collections.abc import Mapping` → `from collections.abc import Callable, Mapping`;
   `import time` nach `import sqlite3`; `from lean_herdr import export` →
   `from lean_herdr import export, openrouter`; nach dieser Zeile
   `from lean_herdr.providers import pricing, store` einfügen.
3. Nach `_REQUESTS_SQL` einfügen:

       #: A bound session's finished steps past its watermark, oldest first (spec 7.2 step 1): one
       #: `assistant` entry each. A step still running has no `time.completed` yet and waits.
       _STEPS_SQL = """
       SELECT id, time_created, data
       FROM session_message
       WHERE session_id = ?
         AND type = 'assistant'
         AND time_created > ?
         AND json_extract(data, '$.time.completed') IS NOT NULL
         AND json_extract(data, '$.tokens.input') IS NOT NULL
       ORDER BY time_created, seq
       """

       #: Below this many output tokens or this many seconds a step's tok/s says nothing (spec 7.2).
       MIN_TPS_TOKENS = 20
       MIN_TPS_SECONDS = 0.2

       DAY_S = 86_400.0

4. Vor `def opencode_requests(` einfügen:

       def _open_opencode(db_path: Path | None) -> sqlite3.Connection | None:
           """opencode.db read-only -- None when it is missing or will not open (spec 8, `no_sessions`).

           `mode=ro` without `immutable`: opencode keeps its newest steps in the WAL.
           """
           path = Path(db_path) if db_path is not None else export.OPENCODE_DB
           if not path.is_file():
               return None
           try:
               return sqlite3.connect(f"{path.absolute().as_uri()}?mode=ro", uri=True, timeout=2.0)
           except sqlite3.Error:
               return None

5. In `opencode_requests` (`@symbol opencode_requests`) die Zeilen von
   `path = Path(db_path) if db_path is not None else export.OPENCODE_DB` bis einschließlich des ersten
   `except sqlite3.Error:` / `return None` ersetzen durch:

           con = _open_opencode(db_path)
           if con is None:
               return None

6. Ans Ende der Datei anhängen:

       def _data(raw: Any) -> dict[str, Any]:
           """A JSON object out of a column or an answer -- {} for anything else."""
           try:
               data = json.loads(raw)
           except TypeError, ValueError:
               return {}
           return data if isinstance(data, dict) else {}


       def _as_request(row: Mapping[str, Any]) -> Request:
           """A `request_obs` row as the price sees it."""
           return Request(
               at=row["at"],
               input=row["input"] or 0,
               cache_read=row["cache_read"] or 0,
               cache_write=row["cache_write"] or 0,
               output=row["output"] or 0,
           )


       def _moment(value: Any) -> int | None:
           """A moment in opencode's milliseconds -- None for anything else."""
           return value if isinstance(value, int) and not isinstance(value, bool) else None


       def _times(content: Any, kind: str, key: str) -> list[int]:
           """`time.<key>` of each item of `kind` in a step's `content`."""
           items = content if isinstance(content, list) else []
           spans = [
               item.get("time") for item in items if isinstance(item, dict) and item.get("type") == kind
           ]
           found = [_moment(span.get(key)) for span in spans if isinstance(span, dict)]
           return [moment for moment in found if moment is not None]


       def _tps(data: Mapping[str, Any], output: int) -> float | None:
           """Output tokens over the span a step produced them (spec 7.2 step 1) -- pace, no latency.

           Begin: the earliest `time.created` of its reasoning items, else the step's `time.streamed`;
           without either the step has no tok/s. End: the latest `time.completed` of its reasoning
           items and `time.created` of its tool items -- without a tool item the step's
           `time.completed`, which with one includes the tools' run (spec 2.6).
           """
           content, when = data.get("content"), data.get("time")
           step = when if isinstance(when, dict) else {}
           starts, tools = _times(content, "reasoning", "created"), _times(content, "tool", "created")
           begin = min(starts) if starts else _moment(step.get("streamed"))
           if tools:
               end = max(_times(content, "reasoning", "completed") + tools)
           else:
               end = _moment(step.get("completed"))
           if begin is None or end is None:
               return None
           seconds = (end - begin) / 1000
           if output < MIN_TPS_TOKENS or seconds < MIN_TPS_SECONDS:
               return None
           return output / seconds


       def _ingest(con: sqlite3.Connection, oc: sqlite3.Connection, bound: Mapping[str, Any]) -> None:
           """One bound session's new finished steps into `request_obs` (spec 7.2 step 1).

           A step is one `assistant` entry of `session_message`, and one request, dated by its begin.
           The tag is the top the agent's pane had loaded for this model then (D20). The watermark
           moves to the newest step taken over, so none is taken twice; a step still running is its
           session's newest and stays past the watermark until a later call finds it finished.
           """
           session, agent, until = bound["session_id"], bound["agent"], bound["ingested_until"]
           head = oc.execute("SELECT model FROM session_v2 WHERE id = ?", (session,)).fetchone()
           model = _data(head[0]) if head is not None else {}
           slug = model.get("id")
           if model.get("providerID") != "openrouter" or not isinstance(slug, str):
               return
           for message, created, raw in oc.execute(_STEPS_SQL, (session, until)).fetchall():
               until = max(until, created)
               request = _request(created, raw)
               if request is None:
                   continue
               load = store.load_at(con, agent, slug, request.at)
               store.add_observation(
                   con,
                   {
                       "source": "opencode",
                       "ref": message,
                       "loader": agent,
                       "model": slug,
                       "tag": None if load is None else load["top_tag"],
                       "at": request.at,
                       "input": request.input,
                       "cache_read": request.cache_read,
                       "cache_write": request.cache_write,
                       "output": request.output,
                       "tps": _tps(_data(raw), request.output),
                   },
               )
           store.set_ingested(con, session, until)


       def _complete(con: sqlite3.Connection) -> None:
           """A tag for each `llm` row, a predicted cost for each tagged row (spec 7.2 steps 2-3).

           The tag is the top of the loader's load row of this model that contains the request; the
           prediction prices the request at the `price_log` row that held then. Without either the
           row waits -- it counts for no measure and makes its day unclean (spec 8).
           """
           for row in store.pending_observations(con):
               tag = row["tag"]
               if tag is None:
                   load = store.load_at(con, row["loader"], row["model"], row["at"])
                   tag = None if load is None else load["top_tag"]
               if tag is None:
                   continue
               price = store.price_at(con, row["model"], tag, row["at"])
               predicted = None
               if price is not None:
                   request = _as_request(row)
                   predicted = pricing.request_cost(pricing.prices_at(price, request)[0], request)
               store.complete_observation(
                   con, row["source"], row["ref"], tag=tag, predicted_cost=predicted
               )


       def collect(
           con: sqlite3.Connection,
           cfg: ProvidersSettings,
           *,
           with_activity: bool,
           request: Any = openrouter.request,
           env: Mapping[str, str] | None = None,
           now: Callable[[], float] = time.time,
           db_path: Path | None = None,
       ) -> str | None:
           """What happened since the last call, into the store (spec 7.2). Raises only `StoreError`.

           The requests of every bound session out of opencode.db, a tag for every `llm` row, a
           predicted cost for every tagged one. With `with_activity` OpenRouter's `/activity` too --
           `refresh` runs without it, so a dispatch never waits for that call. Answers the
           `/activity` status: `ok`, `no_management_key`, `activity_failed`; None without
           `with_activity`.
           """
           with store.transaction(con):
               sessions = store.bound_sessions(con)
               oc = _open_opencode(db_path) if sessions else None
               if oc is not None:
                   try:
                       for bound in sessions:
                           _ingest(con, oc, bound)
                   except sqlite3.Error:
                       # opencode.db without the tables or columns read here: nothing is taken over (spec 8).
                       pass
                   finally:
                       oc.close()
               _complete(con)
           return None

Run: `uv run pytest -q tests/providers/test_collect.py tests/providers/test_observe.py tests/providers/test_imports.py`
— Expected: PASS.

### Schritt 3 — Messen, prüfen, committen

@call loc("providers/observe")
@call verify(lean_herdr/providers/observe.py tests/providers/test_collect.py)
@call py_gate(lean_herdr/providers/observe.py tests/providers/test_collect.py)
@call commit("lean_herdr/providers/observe.py tests/providers/test_collect.py", "feat(providers): take bound sessions' requests out of opencode.db and predict each one's cost")
@phase-end

@phase "task-4"
## Task 4: `observe.collect` — `/activity` und Aufräumen

**Files:** Modify `lean_herdr/providers/observe.py`, `tests/conftest.py`, `tests/providers/test_collect.py`.
Create `tests/providers/fixtures/activity-2026-09-15.json`.

**Consumes:** Task 3 (`collect`, `_data`, `DAY_S`); Task 2 (`replace_activity`, `last_activity_fetch`,
`cleanup`); aus Plan AB `opencode.files_dir`/`ensure_files_dir` (dort liegen `<agent>.secret`,
`<agent>.session` und `<role>.json`); `openrouter.BASE_URL`; Task 1 (Regel M11). Spec §7.2 Schritte 4–5, §3
(`.secret`- und `.session`-Dateien), §6.1 (Management-Key nur aus der Umgebung), §8 (`no_management_key`,
`activity_failed`).

**Interfaces — Produces:**
- `MANAGEMENT_KEY_ENV = "OPENROUTER_MANAGEMENT_KEY"`, `ACTIVITY_TIMEOUT_S = 3.0`
- `collect(...)` zusätzlich: mit `with_activity` höchstens ein `GET {BASE_URL}/activity` je UTC-Tag (jüngstes
  `fetched_at` vor dem heutigen UTC-Tag), Zeilen je (Datum, Modell, `provider_name`) summiert, Antwort `ok`,
  `no_management_key` oder `activity_failed`; danach `store.cleanup(cutoff = now − history_days)` und das Löschen
  von `<agent>.secret`- und `<agent>.session`-Dateien mit älterer mtime (`<role>.json` bleibt)
- `_day(at) -> str` (UTC-Datum `YYYY-MM-DD`), `_activity_rows(raw, names) -> list[dict] | None`
- `tests/conftest.py`: autouse-Fixture `no_management_key` — kein Test sieht den echten Management-Key

### Schritt 1 — Fixture und Test-Umgebung

1. `tests/providers/fixtures/activity-2026-09-15.json` genau so anlegen (Form von `GET /activity` laut Spec
   §2.4, abgefragt am 2026-09-15; zwei Endpoints von DeepInfra am selben Tag):

       {"data": [
       {"date": "2026-09-14", "model": "deepseek/deepseek-v3.2", "model_permaslug": "deepseek/deepseek-v3.2", "endpoint_id": "3f1c2a9e-5d1b-4e0a-9c55-0d7a1b2c3d4e", "provider_name": "GMICloud", "usage": 0.0104, "byok_usage_inference": 0, "requests": 40, "prompt_tokens": 812000, "completion_tokens": 6100, "reasoning_tokens": 0},
       {"date": "2026-09-14", "model": "deepseek/deepseek-v3.2", "model_permaslug": "deepseek/deepseek-v3.2", "endpoint_id": "8b7a6c5d-4e3f-4a2b-9c1d-0e9f8a7b6c5d", "provider_name": "DeepInfra", "usage": 0.002, "byok_usage_inference": 0, "requests": 3, "prompt_tokens": 60000, "completion_tokens": 400, "reasoning_tokens": 0},
       {"date": "2026-09-14", "model": "deepseek/deepseek-v3.2", "model_permaslug": "deepseek/deepseek-v3.2", "endpoint_id": "1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d", "provider_name": "DeepInfra", "usage": 0.001, "byok_usage_inference": 0, "requests": 2, "prompt_tokens": 40000, "completion_tokens": 300, "reasoning_tokens": 0},
       {"date": "2026-09-13", "model": "google/gemini-3.8-flash", "model_permaslug": "google/gemini-3.8-flash", "endpoint_id": "9e8d7c6b-5a4f-4e3d-8c2b-1a0f9e8d7c6b", "provider_name": "Google AI Studio", "usage": 0.0031, "byok_usage_inference": 0, "requests": 12, "prompt_tokens": 14400, "completion_tokens": 480, "reasoning_tokens": 0}
       ]}

   Run: `uv run python -m json.tool tests/providers/fixtures/activity-2026-09-15.json > /dev/null` — Expected: Exit 0.

2. `tests/conftest.py`, hinter der Fixture `no_user_lean_ctx_data` anhängen:

       @pytest.fixture(autouse=True)
       def no_management_key(monkeypatch):
           """`observe.collect` asks OpenRouter's `/activity` with `$OPENROUTER_MANAGEMENT_KEY`.

           Never from a test: the operator's key stays out of the suite, so no collection in here
           reaches the network. A test that wants a key hands it in through `env=`.
           """
           monkeypatch.delenv("OPENROUTER_MANAGEMENT_KEY", raising=False)

### Schritt 2 — Tests zuerst

`tests/providers/test_collect.py`:

1. Importe: `import os` nach `import json`; `from lean_herdr import opencode` vor
   `from lean_herdr.providers import observe, store`; `from tests.providers.helpers import endpoint_row` →
   `from tests.providers.helpers import endpoint_row, fixture`.
2. Ans Ende anhängen:

       # -- /activity and the cleanup (task 4) --------------------------------------------

       MANAGEMENT = {observe.MANAGEMENT_KEY_ENV: "mk-test"}


       class Activity:
           """Stands in for `openrouter.request`: one body for every url, `/activity` calls recorded."""

           def __init__(self, body: str | None) -> None:
               self.body = body
               self.calls: list[tuple[str, dict[str, str], float]] = []

           def __call__(self, url, *, method="GET", headers=None, body=None, timeout_s):
               if url.endswith("/activity"):
                   self.calls.append((url, dict(headers or {}), timeout_s))
               return self.body


       def billed(con, model=SLUG):
           return {
               (row["date"], row["provider_name"]): (row["requests"], round(row["usage"], 6))
               for row in store.activity(con, model)
           }


       def test_activity_is_fetched_with_the_management_key_and_summed_per_provider(con, no_opencode_db):
           answer = Activity(fixture("activity-2026-09-15.json"))
           assert collect(con, no_opencode_db, with_activity=True, request=answer, env=MANAGEMENT) == "ok"
           [(url, headers, timeout)] = answer.calls
           assert url == "https://openrouter.ai/api/v1/activity"
           assert headers == {"Authorization": "Bearer mk-test"} and timeout == 3.0
           assert billed(con) == {
               ("2026-09-14", "GMICloud"): (40, 0.0104),
               ("2026-09-14", "DeepInfra"): (5, 0.003),
           }, "two DeepInfra endpoints, one row"
           assert billed(con, "google/gemini-3.8-flash") == {
               ("2026-09-13", "Google AI Studio"): (12, 0.0031)
           }


       def test_activity_is_fetched_at_most_once_a_utc_day(con, no_opencode_db):
           answer = Activity(fixture("activity-2026-09-15.json"))
           collect(con, no_opencode_db, with_activity=True, request=answer, env=MANAGEMENT)
           again = collect(
               con, no_opencode_db, with_activity=True, request=answer, env=MANAGEMENT, now=NOON + 7_200
           )
           assert again == "ok" and len(answer.calls) == 1
           collect(
               con, no_opencode_db, with_activity=True, request=answer, env=MANAGEMENT, now=NOON + 86_400
           )
           assert len(answer.calls) == 2


       def test_no_activity_without_the_key_or_without_asking(con, no_opencode_db):
           answer = Activity(fixture("activity-2026-09-15.json"))
           assert (
               collect(con, no_opencode_db, with_activity=True, request=answer, env={})
               == "no_management_key"
           )
           assert collect(con, no_opencode_db, with_activity=False, request=answer, env=MANAGEMENT) is None
           assert answer.calls == []


       @pytest.mark.parametrize(
           "body", [None, "not json", '{"data": 3}'], ids=["no-answer", "no-json", "no-list"]
       )
       def test_a_failed_activity_keeps_the_stock(con, no_opencode_db, body):
           first = Activity(fixture("activity-2026-09-15.json"))
           collect(con, no_opencode_db, with_activity=True, request=first, env=MANAGEMENT)
           before = billed(con)
           status = collect(
               con,
               no_opencode_db,
               with_activity=True,
               request=Activity(body),
               env=MANAGEMENT,
               now=NOON + 86_400,
           )
           assert status == "activity_failed"
           assert billed(con) == before


       def pane_file(name: str, at: float):
           """A file of the files directory, last touched at `at`."""
           path = opencode.ensure_files_dir() / name
           path.write_text("x", encoding="utf-8")
           os.utime(path, (at, at))
           return path


       def test_collect_forgets_what_is_older_than_history_days(con, no_opencode_db):
           old = NOON - 31 * 86_400
           recorded(con, "gen-old", at=old)
           recorded(con, "gen-new", at=NOON)
           gone = [pane_file("builder-gone.secret", old), pane_file("builder-gone.session", old)]
           kept = [
               pane_file("builder-busy.secret", NOON),
               pane_file("builder-busy.session", NOON),
               pane_file("builder.json", old),
           ]
           collect(con, no_opencode_db)
           assert [row["ref"] for row in rows(con)] == ["gen-new"]
           assert [path.exists() for path in gone + kept] == [False, False, True, True, True], (
               "passwords and session ids go by mtime; a role's config is not the pane's"
           )

Run: `uv run pytest -q tests/providers/test_collect.py` — Expected: FAIL (`AttributeError: … 'MANAGEMENT_KEY_ENV'`).

### Schritt 3 — `lean_herdr/providers/observe.py`

1. Importe: `import os` nach `import json`; `from lean_herdr import export, openrouter` →
   `from lean_herdr import export, opencode, openrouter`.
2. Nach `DAY_S = 86_400.0` einfügen:

       #: `/activity` wants the management key -- from the environment only, never a file (spec 6.1).
       MANAGEMENT_KEY_ENV = "OPENROUTER_MANAGEMENT_KEY"
       ACTIVITY_TIMEOUT_S = 3.0

3. Vor `def collect(` einfügen:

       def _day(at: float) -> str:
           """The UTC date of `at`, spelled as `/activity` spells it."""
           return time.strftime("%Y-%m-%d", time.gmtime(at))


       def _activity_rows(raw: str | None, names: Mapping[str, str]) -> list[dict[str, Any]] | None:
           """`/activity`'s `data[]` summed per (date, model, provider) -- None for any other body.

           One row there per endpoint, so several endpoints of one provider make several rows (spec
           7.2 step 4). `names` renames a model to the slug the rest of the store uses.
           """
           found = _data(raw).get("data") if raw is not None else None
           if not isinstance(found, list):
               return None
           summed: dict[tuple[str, str, str], dict[str, Any]] = {}
           for item in found:
               if not isinstance(item, dict):
                   continue
               date, model, name = item.get("date"), item.get("model"), item.get("provider_name")
               if not (isinstance(date, str) and isinstance(model, str) and isinstance(name, str)):
                   continue
               model = names.get(model, model)
               key = (date[:10], model, name)
               row = summed.setdefault(
                   key,
                   {"date": key[0], "model": model, "provider_name": name, "requests": 0, "usage": 0.0},
               )
               row["requests"] += _count(item.get("requests"))
               usage = item.get("usage")
               if isinstance(usage, (int, float)) and not isinstance(usage, bool):
                   row["usage"] += float(usage)
           return list(summed.values())


       def _activity(
           con: sqlite3.Connection, stamp: float, *, request: Any, env: Mapping[str, str] | None
       ) -> str:
           """`GET /activity` at most once per UTC day, with the management key only (spec 7.2 step 4).

           The day's check is the newest `fetched_at` in `activity_day`: an answer without a single
           row leaves none, and the next call asks again. A failure keeps the stock.
           """
           environ = os.environ if env is None else env
           key = (environ.get(MANAGEMENT_KEY_ENV) or "").strip()
           if not key or any(char in key for char in '"\\\n\r'):
               return "no_management_key"
           last = store.last_activity_fetch(con)
           if last is not None and _day(last) >= _day(stamp):
               return "ok"
           try:
               raw = request(
                   f"{openrouter.BASE_URL}/activity",
                   headers={"Authorization": f"Bearer {key}"},
                   timeout_s=ACTIVITY_TIMEOUT_S,
               )
           except OSError, ValueError:
               raw = None
           rows = _activity_rows(raw, {})
           if rows is None:
               return "activity_failed"
           with store.transaction(con):
               store.replace_activity(con, rows, fetched_at=stamp)
           return "ok"


       def _forget_files(cutoff: float) -> None:
           """Password and session files untouched for `history_days` -- their panes are long gone.

           Spec 3 and 7.2 step 5. A pane that still runs takes the path without its server from then
           on (spec 5), and its next order's session is captured anew. A role's `<role>.json` stays.
           """
           try:
               folder = opencode.files_dir()
               files = [*folder.glob("*.secret"), *folder.glob("*.session")]
           except OSError, RuntimeError:
               return
           for path in files:
               try:
                   if path.stat().st_mtime < cutoff:
                       path.unlink()
               except OSError:
                   continue

4. In `collect`: als erste Anweisung des Rumpfs (vor `with store.transaction(con):`) einfügen
   `stamp = now()`, und die letzte Zeile `return None` ersetzen durch:

           status = _activity(con, stamp, request=request, env=env) if with_activity else None
           cutoff = stamp - cfg.history_days * DAY_S
           with store.transaction(con):
               store.cleanup(con, cutoff=cutoff)
           _forget_files(cutoff)
           return status

Run: `uv run pytest -q tests/providers/test_collect.py` — Expected: PASS.

### Schritt 4 — die Regel aus Mess-Task 11

@call recall_context("lean-herdr providers plan D, task 1: M11 activity model")

Nur bei **Regel M11 = permaslug** (`model` in `/activity` ist ein Permaslug); sonst bleibt der Code wie in
Schritt 3.

1. Vor `def _activity(` einfügen:

       def _slugs(request: Any) -> dict[str, str]:
           """`canonical_slug` -> `id` out of `GET /models`: `/activity` names permaslugs (measurement 11)."""
           try:
               raw = request(f"{openrouter.BASE_URL}/models", timeout_s=ACTIVITY_TIMEOUT_S)
           except OSError, ValueError:
               return {}
           found = _data(raw).get("data") if raw is not None else None
           if not isinstance(found, list):
               return {}
           return {
               entry["canonical_slug"]: entry["id"]
               for entry in found
               if isinstance(entry, dict)
               and isinstance(entry.get("canonical_slug"), str)
               and isinstance(entry.get("id"), str)
           }

2. In `_activity` `rows = _activity_rows(raw, {})` ersetzen durch
   `rows = _activity_rows(raw, _slugs(request) if raw is not None else {})`.
3. `tests/providers/test_collect.py`, ans Ende anhängen:

       def test_permaslugs_are_named_by_their_models_slug(con, no_opencode_db):
           body = json.dumps(
               {
                   "data": [
                       {
                           "date": "2026-09-14",
                           "model": "deepseek/deepseek-v3.2-20250929",
                           "provider_name": "GMICloud",
                           "requests": 2,
                           "usage": 0.001,
                       }
                   ]
               }
           )
           models = json.dumps(
               {"data": [{"id": SLUG, "canonical_slug": "deepseek/deepseek-v3.2-20250929"}]}
           )

           def request(url, **_kwargs):
               return models if url.endswith("/models") else body

           collect(con, no_opencode_db, with_activity=True, request=request, env=MANAGEMENT)
           assert billed(con) == {("2026-09-14", "GMICloud"): (2, 0.001)}

Run: `uv run pytest -q tests/providers/test_collect.py` — Expected: PASS.

### Schritt 5 — Messen, prüfen, committen

@call loc("providers/observe")
@call verify(lean_herdr/providers/observe.py tests/conftest.py tests/providers/test_collect.py tests/providers/fixtures/activity-2026-09-15.json)
@call py_gate(lean_herdr/providers/observe.py tests/conftest.py tests/providers/test_collect.py)
@call commit("lean_herdr/providers/observe.py tests/conftest.py tests/providers/test_collect.py tests/providers/fixtures/activity-2026-09-15.json", "feat(providers): fetch the activity bill once a day and forget what is older than history_days")
@call remember_decision("lean-herdr providers plan D observe.collect(con, cfg, *, with_activity, request, env, now, db_path) -> ok|no_management_key|activity_failed|None: ingests bound sessions (watermark in ms), tags llm rows, predicts from price_log, fetches /activity once per UTC day with $OPENROUTER_MANAGEMENT_KEY only, then cleans up rows and the .secret and .session files older than history_days (never a role's .json); tests/conftest.py deletes the management key suite-wide.")
@phase-end

@phase "task-5"
## Task 5: `observe.measures` — eigene tok/s, Kostenfaktor über saubere Tage, Ausweich-Anteil, Rabatt

**Files:** Modify `lean_herdr/providers/observe.py`, `lean_herdr/providers/rank.py`, `tests/providers/test_rank.py`.
Create `tests/providers/test_measures.py`. Bedingt (Regel M10): Modify `tests/providers/test_observe.py`.

**Consumes:** Tasks 2–4 (`observations`, `activity`, `bound_sessions`, `endpoints`, `price_log`, `_day`,
`_open_opencode`, `_as_request`, `DAY_S`); aus Plan C `@symbol measures`, `@symbol llm_requests` (die neutralen
Stubs, die hier ersetzt werden), `@symbol effective_throughput`, `@symbol cost_factor`, `Measures`; Task 1
(Regel M10). Spec §7.3, §7.4 (saubere Tage), §8, §9 (`observe`).

**Interfaces — Produces** (Signaturen des Vertrags, dazu optionale Schlüsselwörter, die `rank` bedient):
- `measures(con, model, tag, cfg, *, now: Callable[[], float] = time.time, db_path: Path | None = None) -> Measures`
- `llm_requests(con, consumer, model, cfg, *, now: Callable[[], float] = time.time) -> list[Request]`
- `discount_since(history: Sequence[Mapping[str, Any]]) -> float | None`,
  `discount_ended(history: Sequence[Mapping[str, Any]], since: float) -> bool`
- `_provider_key(name) -> str` (Vergleich ohne Groß-/Kleinschreibung und Sonderzeichen, Regel M11),
  `_clean_days(...) -> dict[str, str]` (sauberer Tag → sein Tag), `_fallback_share(...) -> float | None`

### Schritt 1 — Tests zuerst

`tests/providers/test_measures.py` anlegen:

    """Part D's measures: own tok/s, the cost factor over clean days, fallback share, discounts (spec 7.3, 7.4).

    Days are 2026-09-13 and 2026-09-14; "now" is 2026-09-15 12:00 UTC. Costs are dollars, made up for the
    arithmetic.
    """

    from pathlib import Path

    import pytest

    from lean_herdr.providers import observe, store
    from lean_herdr.providers.pricing import Request
    from lean_herdr.settings import ProvidersSettings
    from tests.providers.helpers import endpoint_row
    from tests.providers.opencode_db import Session, Step, make_opencode_db

    SLUG = "deepseek/deepseek-v3.2"
    AGENT = "builder-feat"
    LLM = "llm:" + SLUG
    TOP = "gmicloud/fp8"
    DAY1, DAY1_NOON = "2026-09-13", 1_789_300_800.0
    DAY2_NOON = 1_789_387_200.0
    NOW = 1_789_473_600.0
    CFG = ProvidersSettings()


    @pytest.fixture
    def con(data_dir):
        connection = store.connect()
        yield connection
        connection.close()


    def opencode_db(tmp_path: Path, *sessions: tuple[str, float]) -> Path:
        """opencode.db with one step over OpenRouter per (session, moment)."""
        return make_opencode_db(
            tmp_path / "opencode.db",
            [
                Session(
                    sid, "builder", SLUG, updated_ms=int(at * 1000), steps=[Step(int(at * 1000), 1, 1)]
                )
                for sid, at in sessions
            ],
        )


    def bind(con, session: str = "ses_1") -> None:
        with store.transaction(con):
            store.bind_session(con, session, AGENT, at=DAY1_NOON)


    @pytest.fixture
    def db(con, tmp_path) -> Path:
        """DAY1's only session, bound: DAY1 can be clean."""
        bind(con)
        return opencode_db(tmp_path, ("ses_1", DAY1_NOON))


    def obs(
        con,
        ref,
        *,
        at,
        tag=TOP,
        source="opencode",
        predicted=0.001,
        actual=None,
        tps=None,
        provider=None,
    ):
        row = {
            "source": source,
            "ref": ref,
            "loader": LLM if source == "llm" else AGENT,
            "model": SLUG,
            "tag": tag,
            "provider_name": provider,
            "at": at,
            "input": 1000,
            "cache_read": 0,
            "cache_write": 0,
            "output": 10,
            "tps": tps,
            "predicted_cost": predicted,
            "actual_cost": actual,
        }
        with store.transaction(con):
            store.add_observation(con, row)


    def billed(con, *rows: tuple[str, str, int, float]) -> None:
        with store.transaction(con):
            store.replace_activity(
                con,
                [
                    {"date": d, "model": SLUG, "provider_name": p, "requests": n, "usage": u}
                    for d, p, n, u in rows
                ],
                fetched_at=NOW,
            )


    def home(con, **rest) -> None:
        """The endpoint table: TOP is served by GMICloud."""
        with store.transaction(con):
            store.replace_endpoints(
                con,
                SLUG,
                [endpoint_row(TOP, provider_name="GMICloud", **rest)],
                fetched_at=DAY1_NOON - 999,
            )


    def measured(con, db, tag=TOP, *, now=NOW, cfg=CFG) -> observe.Measures:
        return observe.measures(con, SLUG, tag, cfg, now=lambda: now, db_path=db)


    def test_nothing_observed_is_neutral(con, no_opencode_db):
        assert measured(con, no_opencode_db) == observe.Measures()


    def test_a_clean_day_sets_the_bill_against_the_prediction(con, db):
        for n in range(4):
            obs(con, f"msg_{n}", at=DAY1_NOON + n)
        billed(con, (DAY1, "GMICloud", 4, 0.0052))
        m = measured(con, db)
        assert (m.cost_factor, m.n_cost) == (pytest.approx(1.3), 4)
        assert measured(con, db, "novita/fp8").n_cost == 0, "the day ran under the other tag"


    def test_the_first_day_of_the_window_is_partial_and_never_clean(con, db):
        """`since` is 2026-08-16 12:00: that day's bill is whole, its requests before noon are gone."""
        obs(con, "msg_edge", at=NOW - 30 * 86_400 + 6 * 3_600)
        billed(con, ("2026-08-16", "GMICloud", 4, 0.004))
        m = measured(con, db)
        assert (m.n_cost, m.cost_factor) == (0, None), "a partial day would read 4.0"


    def test_a_tag_nothing_ran_under_never_opens_opencode_db(con, db, monkeypatch):
        """`rank` asks for every endpoint on every dispatch; most were never a top."""
        obs(con, "msg_1", at=DAY1_NOON, tag="novita/fp8")
        billed(con, (DAY1, "GMICloud", 1, 0.001))

        def refuse(_db_path):
            raise AssertionError("opencode.db opened for a tag without requests")

        monkeypatch.setattr(observe, "_open_opencode", refuse)
        assert measured(con, db) == observe.Measures()


    @pytest.mark.parametrize(
        "spoiler",
        ["clean", "no-bill", "today", "unbound-session", "untagged-row", "two-tags", "no-opencode-db"],
    )
    def test_an_unclean_day_counts_through_its_llm_rows_alone(con, tmp_path, spoiler):
        now = DAY1_NOON + 3_600 if spoiler == "today" else NOW
        sessions = [("ses_1", DAY1_NOON)]
        if spoiler == "unbound-session":
            sessions.append(("ses_x", DAY1_NOON + 5))
        db = tmp_path / "absent.db" if spoiler == "no-opencode-db" else opencode_db(tmp_path, *sessions)
        bind(con)
        obs(con, "msg_1", at=DAY1_NOON)
        if spoiler == "untagged-row":
            obs(con, "msg_2", at=DAY1_NOON + 1, tag=None, predicted=None)
        elif spoiler == "two-tags":
            obs(con, "msg_2", at=DAY1_NOON + 1, tag="novita/fp8")
        else:
            obs(con, "msg_2", at=DAY1_NOON + 1)
        obs(con, "gen-1", at=DAY1_NOON + 2, source="llm", actual=0.0012)
        if spoiler != "no-bill":
            billed(con, (DAY1, "GMICloud", 3, 0.0045))
        m = measured(con, db, now=now)
        if spoiler == "clean":
            assert (m.n_cost, m.cost_factor) == (3, pytest.approx(1.5)), (
                "the llm row counts via the day"
            )
        else:
            assert (m.n_cost, m.cost_factor) == (1, pytest.approx(1.2))


    def test_no_prediction_is_no_factor(con, no_opencode_db):
        obs(con, "gen-1", at=DAY2_NOON, source="llm", actual=0.001, predicted=0.0)
        m = measured(con, no_opencode_db)
        assert (m.cost_factor, m.n_cost) == (None, 1)
        assert observe.cost_factor(m, ProvidersSettings(min_samples=1)) == 1.0


    @pytest.mark.parametrize(("count", "expected"), [(19, 1.0), (20, 2.0)], ids=["too-few", "capped"])
    def test_the_factor_counts_from_min_samples_on_and_is_capped(con, no_opencode_db, count, expected):
        for n in range(count):
            obs(con, f"gen-{n:02d}", at=DAY2_NOON + n, source="llm", actual=0.003, predicted=0.001)
        m = measured(con, no_opencode_db)
        assert (m.cost_factor, m.n_cost) == (pytest.approx(3.0), count)
        cfg = ProvidersSettings(min_samples=20, cost_factor_cap=2.0)
        assert observe.cost_factor(m, cfg) == pytest.approx(expected)


    def test_own_tok_per_second_is_the_median_of_this_tops_steps(con, no_opencode_db):
        for n, tps in enumerate([10.0, 30.0, 20.0, None]):
            obs(con, f"msg_{n}", at=DAY2_NOON + n, tps=tps)
        obs(con, "msg_other", at=DAY2_NOON + 9, tag="novita/fp8", tps=99.0)
        obs(con, "msg_old", at=NOW - 31 * 86_400, tps=500.0)
        m = measured(con, no_opencode_db)
        assert (m.tps_own, m.n_tps) == (20.0, 3)


    def test_fallback_share_weighs_billed_requests_and_llm_rows(con, db):
        home(con)
        obs(con, "msg_1", at=DAY1_NOON)
        billed(con, (DAY1, "GMICloud", 8, 0.008), (DAY1, "DeepInfra", 2, 0.002))
        for n, served in enumerate(["GMICloud", "gmicloud", "DeepInfra", None]):
            obs(con, f"gen-{n}", at=DAY2_NOON + n, source="llm", actual=0.001, provider=served)
        assert measured(con, db).fallback_share == pytest.approx(3 / 13)
        assert measured(con, db, "novita/fp8").fallback_share is None, "no endpoint row, no home"


    def test_discount_since_is_the_start_of_the_unbroken_run(con, no_opencode_db):
        for at, discount, prompt in [
            (100.0, 0.28, 1e-7),
            (200.0, 0.25, 1e-7),
            (300.0, 0.25, 3e-7),
            (400.0, 0.25, 3e-7),
        ]:
            with store.transaction(con):
                store.replace_endpoints(
                    con, SLUG, [endpoint_row(TOP, discount=discount, prompt=prompt)], fetched_at=at
                )
        history = store.price_log(con, SLUG, TOP)
        assert observe.discount_since(history) == 200.0
        assert measured(con, no_opencode_db).discount_since == 200.0
        assert observe.discount_ended(history, 150.0) is True
        assert observe.discount_ended(history, 200.0) is False
        assert observe.discount_since([{"first_seen": 1.0, "discount": 0.0}]) is None
        assert observe.discount_since([]) is None


    def test_an_llm_consumers_requests_are_its_recorded_rows(con):
        obs(con, "gen-1", at=DAY2_NOON, source="llm")
        obs(con, "msg_1", at=DAY2_NOON)
        obs(con, "gen-old", at=NOW - 31 * 86_400, source="llm")
        assert observe.llm_requests(con, LLM, SLUG, CFG, now=lambda: NOW) == [
            Request(at=DAY2_NOON, input=1000, cache_read=0, cache_write=0, output=10)
        ]
        assert observe.llm_requests(con, "llm:another/model", SLUG, CFG, now=lambda: NOW) == []

Run: `uv run pytest -q tests/providers/test_measures.py` — Expected: FAIL (u. a. `measures() got an unexpected
keyword argument 'now'`).

### Schritt 2 — `lean_herdr/providers/observe.py`

1. Importe: `import itertools` vor `import json`; `import re` nach `import os`; `import statistics` nach
   `import sqlite3`; `from collections.abc import Callable, Mapping` →
   `from collections.abc import Callable, Mapping, Sequence`.
2. Die Funktionen `llm_requests` und `measures` (`@symbol llm_requests`, `@symbol measures`) ganz ersetzen durch:

       def llm_requests(
           con: sqlite3.Connection,
           consumer: str,
           model: str,
           cfg: ProvidersSettings,
           *,
           now: Callable[[], float] = time.time,
       ) -> list[Request]:
           """The recorded requests of an `llm:` consumer over `history_days` (spec 6.2, 7.2)."""
           since = now() - cfg.history_days * DAY_S
           return [
               _as_request(row)
               for row in store.observations(con, model, since=since)
               if row["source"] == "llm" and row["loader"] == consumer
           ]


       def measures(
           con: sqlite3.Connection,
           model: str,
           tag: str,
           cfg: ProvidersSettings,
           *,
           now: Callable[[], float] = time.time,
           db_path: Path | None = None,
       ) -> Measures:
           """Own measurements of one endpoint over the last `history_days` (spec 7.3).

           Only a top ever has any: a request carries the tag its pane or `llm:` consumer had loaded.
           Clean days set `/activity`'s bill against that day's predictions; every other day counts
           the `llm` rows alone, whose cost OpenRouter answered exactly.
           """
           stamp = now()
           since = stamp - cfg.history_days * DAY_S
           rows = store.observations(con, model, since=since)
           history = store.price_log(con, model, tag)
           if not any(row["tag"] == tag for row in rows):
               # Never a top in the window: nothing measured, and no reason to open opencode.db.
               return Measures(discount_since=discount_since(history))
           by_day: dict[str, list[dict[str, Any]]] = {}
           for row in rows:
               by_day.setdefault(_day(row["at"]), []).append(row)
           billing = store.activity(con, model)
           billed = {row["date"] for row in billing}
           clean = _clean_days(con, model, by_day, billed, today=_day(stamp), since=since, db_path=db_path)
           days = [day for day, day_tag in clean.items() if day_tag == tag]
           loose = [
               row
               for row in rows
               if row["source"] == "llm" and row["tag"] == tag and _day(row["at"]) not in clean
           ]
           actual = sum(row["usage"] or 0.0 for row in billing if row["date"] in days)
           predicted = sum(row["predicted_cost"] for day in days for row in by_day[day])
           n_cost = sum(len(by_day[day]) for day in days)
           for row in loose:
               if row["actual_cost"] is not None and row["predicted_cost"] is not None:
                   actual += row["actual_cost"]
                   predicted += row["predicted_cost"]
                   n_cost += 1
           own = [row["tps"] for row in rows if row["tag"] == tag and row["tps"] is not None]
           return Measures(
               tps_own=statistics.median(own) if own else None,
               n_tps=len(own),
               cost_factor=actual / predicted if predicted > 0 else None,
               n_cost=n_cost,
               fallback_share=_fallback_share(con, model, tag, billing, days, loose),
               discount_since=discount_since(history),
           )

3. Ans Ende der Datei anhängen:

       #: The opencode sessions of a model over OpenRouter with a request since a moment (spec 7.4):
       #: a finished `assistant` step, as `_STEPS_SQL` reads it.
       _DAY_SESSIONS_SQL = """
       SELECT m.session_id, m.time_created
       FROM session_message AS m
       JOIN session_v2 AS s ON s.id = m.session_id
       WHERE json_extract(s.model, '$.id') = ?
         AND json_extract(s.model, '$.providerID') = 'openrouter'
         AND m.type = 'assistant'
         AND json_extract(m.data, '$.time.completed') IS NOT NULL
         AND json_extract(m.data, '$.tokens.input') IS NOT NULL
         AND m.time_created >= ?
       """


       def _provider_key(name: str | None) -> str:
           """A provider's name compared loosely: `GMICloud`, `gmicloud`, `GMI Cloud` (measurement 11)."""
           return re.sub(r"[^a-z0-9]", "", (name or "").lower())


       def _unbound_days(
           model: str, bound: set[str], since: float, db_path: Path | None
       ) -> set[str] | None:
           """The days an opencode session of `model` ran unbound -- None when opencode.db is unreadable."""
           oc = _open_opencode(db_path)
           if oc is None:
               return None
           try:
               found = oc.execute(_DAY_SESSIONS_SQL, (model, int(since * 1000))).fetchall()
           except sqlite3.Error:
               return None
           finally:
               oc.close()
           return {_day(created / 1000) for session, created in found if session not in bound}


       def _clean_days(
           con: sqlite3.Connection,
           model: str,
           by_day: Mapping[str, list[dict[str, Any]]],
           billed: set[str],
           *,
           today: str,
           since: float,
           db_path: Path | None,
       ) -> dict[str, str]:
           """The clean UTC days of `model`, each with the one tag its requests ran under (spec 7.4).

           Clean: `/activity` billed it (so never today), every request that day is tagged and
           predicted under one tag, and every opencode session of the model that day is bound -- an
           unbound one, the orchestrator's or an interactive one, would hide inside the bill. The
           first day of the window is partial and never clean: `since` is no midnight, so its early
           requests are gone while its bill is whole.
           """
           first = _day(since)
           found: dict[str, str] = {}
           for day, day_rows in by_day.items():
               tags = {row["tag"] for row in day_rows}
               predicted = all(row["predicted_cost"] is not None for row in day_rows)
               inside = first < day < today
               if inside and day in billed and len(tags) == 1 and None not in tags and predicted:
                   found[day] = next(iter(tags))
           if not found:
               return {}
           bound = {row["session_id"] for row in store.bound_sessions(con)}
           unbound = _unbound_days(model, bound, since, db_path)
           if unbound is None:
               return {}
           return {day: tag for day, tag in found.items() if day not in unbound}


       def _fallback_share(
           con: sqlite3.Connection,
           model: str,
           tag: str,
           billing: Sequence[Mapping[str, Any]],
           days: Sequence[str],
           loose: Sequence[Mapping[str, Any]],
       ) -> float | None:
           """The share of requests another provider served (spec 7.3).

           Billed requests on the tag's clean days, `llm` rows that name who served on every other
           day. A name that belongs to no endpoint of the model counts as another provider (spec 8).
           """
           home = next(
               (row["provider_name"] for row in store.endpoints(con, model) if row["tag"] == tag), None
           )
           if not home:
               return None
           key = _provider_key(home)
           other = total = 0
           for row in billing:
               if row["date"] in days:
                   requests = row["requests"] or 0
                   total += requests
                   other += 0 if _provider_key(row["provider_name"]) == key else requests
           for row in loose:
               if row["provider_name"] is not None:
                   total += 1
                   other += 0 if _provider_key(row["provider_name"]) == key else 1
           return other / total if total else None


       def discount_since(history: Sequence[Mapping[str, Any]]) -> float | None:
           """Since when the endpoint's current discount holds: the start of its unbroken run (spec 7.3).

           OpenRouter says neither when a discount started nor when it ends; `price_log` says when it
           was first seen. None when there is no discount now.
           """
           if not history or not (history[-1]["discount"] or 0) > 0:
               return None
           current, since = history[-1]["discount"], history[-1]["first_seen"]
           for row in reversed(history[:-1]):
               if row["discount"] != current:
                   break
               since = row["first_seen"]
           return since


       def discount_ended(history: Sequence[Mapping[str, Any]], since: float) -> bool:
           """Whether a price row after `since` carries a smaller discount than the row before it."""
           return any(
               row["first_seen"] > since and (row["discount"] or 0) < (before["discount"] or 0)
               for before, row in itertools.pairwise(history)
           )

Run: `uv run pytest -q tests/providers/test_measures.py tests/providers/test_observe.py tests/providers/test_rank.py`
— Expected: PASS (auch `test_part_c_has_no_observed_llm_requests_and_neutral_measures`: ein leerer Store ist
neutral).

### Schritt 3 — `rank` reicht Uhr und opencode.db weiter

`rank` fragt `measures` je Endpoint und `llm_requests` je `llm:`-Verbraucher; beide sollen dieselbe Uhr und
dasselbe opencode.db sehen wie `rank` selbst (in Tests die injizierten).

1. `tests/providers/test_rank.py`: in `test_the_effective_price_carries_the_capped_cost_factor` und in
   `test_the_throughput_threshold_takes_own_samples_once_there_are_enough` die Zeile
   `def measured(_con, _model, tag, _cfg):` ersetzen durch `def measured(_con, _model, tag, _cfg, **_kwargs):`;
   ans Ende anhängen:

       def test_rank_hands_its_clock_and_opencode_db_to_the_measures(
           con, no_auth, no_opencode_db, monkeypatch
       ):
           seen: list[tuple[float, object]] = []

           def measured(_con, _model, _tag, _cfg, *, now, db_path):
               seen.append((now(), db_path))
               return Measures()

           monkeypatch.setattr(observe, "measures", measured)
           ranked(
               con,
               "builder",
               DEEPSEEK,
               "deepseek-v3.2-key-2026-09-15.json",
               no_auth=no_auth,
               db=no_opencode_db,
               now=1_234.0,
           )
           assert seen and set(seen) == {(1_234.0, no_opencode_db)}


       def test_an_llm_consumer_is_priced_by_its_requests_in_the_window(con, no_auth, no_opencode_db):
           """Recorded `llm` requests replace the default request (spec 6.2)."""
           with store.transaction(con):
               store.add_observation(
                   con,
                   {
                       "source": "llm",
                       "ref": "gen-1",
                       "loader": "llm:" + DEEPSEEK,
                       "model": DEEPSEEK,
                       "at": 900.0,
                       "input": 3000,
                       "cache_read": 0,
                       "cache_write": 0,
                       "output": 1000,
                   },
               )
           ranking = ranked(
               con,
               "llm:" + DEEPSEEK,
               DEEPSEEK,
               "deepseek-v3.2-key-2026-09-15.json",
               no_auth=no_auth,
               db=no_opencode_db,
           )
           mix = ranking.mix
           assert (mix["source"], mix["requests"], mix["output"]) == ("llm", 1, 0.25)

2. `lean_herdr/providers/rank.py`:
   1. In `_requests` (`@symbol _requests`) die Zeile
      `found: list[Request] | None = observe.llm_requests(con, consumer, model, cfg)` ersetzen durch:

              found: list[Request] | None = observe.llm_requests(
                  con, consumer, model, cfg, now=lambda: at
              )
   2. In `_candidate` (`@symbol _candidate`) nach dem Parameter `required: str,` anfügen:

              *,
              now: Callable[[], float],
              db_path: Path | None,

      und `measured = observe.measures(con, model, row["tag"], cfg)` ersetzen durch
      `measured = observe.measures(con, model, row["tag"], cfg, now=now, db_path=db_path)`.
   3. In `rank` (`@symbol rank`) die Zeile
      `candidates = [_candidate(con, row, model, requests, cfg, required) for row in stock]` ersetzen durch:

              candidates = [
                  _candidate(con, row, model, requests, cfg, required, now=now, db_path=db_path)
                  for row in stock
              ]

Run: `uv run pytest -q tests/providers` — Expected: PASS.

### Schritt 4 — die Regel aus Mess-Task 10

@call recall_context("lean-herdr providers plan D, task 1: M10 tok/s ratio")

Nur bei **Regel M10 = nur Drift**; sonst bleibt der Code wie in Schritt 2.

1. `lean_herdr/providers/observe.py`, `effective_throughput` (`@symbol effective_throughput`): Docstring und Rumpf
   ersetzen durch

           """OpenRouter's p50 -- own tok/s feed `tps_drift` alone (measurement 10: they deviate)."""
           value = endpoint.get("throughput_p50")
           return None if value is None else float(value)

   Die Parameter `m` und `cfg` bleiben (Vertrag); ruff meldet ungenutzte Parameter nicht.
2. `tests/providers/test_observe.py`, in `test_the_effective_throughput_is_openrouters_until_enough_own_samples`:
   die Zeile `assert observe.effective_throughput(Measures(tps_own=70.0, n_tps=20), endpoint, cfg) == 70.0` ersetzen
   durch `assert observe.effective_throughput(Measures(tps_own=70.0, n_tps=20), endpoint, cfg) == 40.0`.
3. `tests/providers/test_rank.py`, in `test_the_throughput_threshold_takes_own_samples_once_there_are_enough`: die
   beiden letzten Zeilen dieses Tests (`assert "streamlake/fp8" in tags(ranking)` und die Zeile mit `== 35.0`)
   ersetzen durch

           assert "streamlake/fp8" not in tags(ranking), "measurement 10: own tok/s do not rank"
           assert next(c.throughput for c in ranking.candidates if c.tag == "streamlake/fp8") == 25.0

4. Im Bericht festhalten, dass README (Task 9) den Satz über eigene tok/s in der Rangregel entsprechend fasst.

Run: `uv run pytest -q tests/providers` — Expected: PASS.

### Schritt 5 — Messen, prüfen, committen

@call loc("providers/observe providers/rank")
@call verify(lean_herdr/providers/observe.py lean_herdr/providers/rank.py tests/providers/test_measures.py tests/providers/test_observe.py tests/providers/test_rank.py)
@call py_gate(lean_herdr/providers/observe.py lean_herdr/providers/rank.py tests/providers/test_measures.py tests/providers/test_observe.py tests/providers/test_rank.py)
@call commit("lean_herdr/providers/observe.py lean_herdr/providers/rank.py tests/providers/test_measures.py tests/providers/test_observe.py tests/providers/test_rank.py", "feat(providers): measure own tok/s, the cost factor over clean days, the fallback share and discounts")
@call remember_decision("lean-herdr providers plan D observe.measures(con, model, tag, cfg, *, now, db_path): tps_own median of request_obs.tps; cost_factor = actual/predicted over clean days (bill vs predictions, request_obs count) plus llm rows of other days; fallback_share compares provider names via _provider_key; a clean day needs activity rows, a date strictly after the window's first day and before today, one tag with predictions on every row, and every opencode session of the model that day bound; a tag without rows returns early and never opens opencode.db. rank hands now and db_path to measures and llm_requests.")
@phase-end

@phase "task-6"
## Task 6: Warnungen; `refresh` sammelt; `providers list|check` zeigen Kennzahlen, Warnungen und `activity`

**Files:** Modify `lean_herdr/providers/observe.py`, `lean_herdr/providers/rank.py`, `lean_herdr/providers/cli.py`,
`tests/providers/test_measures.py`, `tests/providers/test_refresh.py`, `tests/providers/test_cli.py`.

**Consumes:** Tasks 3–5 (`collect`, `measures`, `discount_ended`, `loads_since`, `consumer_row`, `endpoints`,
`price_log`); aus Plan C `lean_herdr/providers/rank.py` (`@symbol refresh`, Markierung `# part D: collect here`),
`lean_herdr/providers/cli.py` (`@symbol run`, `@symbol _list_view`, `@symbol _check_view`, die Markierungen
`# part D: collect with /activity here` und `# part D: warnings and activity here`), `tests/providers/test_cli.py`
(`run`, `answers`, `herdr_down`). Spec §6.6, §7.2 (`refresh` ohne `/activity`), §7.4, D23.

**Interfaces — Produces:**
- `observe.warnings(con, consumer, model, role, cfg, *, now=time.time, db_path=None) -> list[dict[str, Any]]` —
  je Warnung `{"warning": "cost_drift" | "tps_drift" | "fallback_share" | "discount_ended", "tag": …}` samt
  `"value"` (auf 4 Stellen) und bei den Drifts `"n"`; geprüft werden die Soll-Spitze und die Spitzen der
  `load_log`-Zeilen der Lader dieses Verbrauchers der letzten `history_days` (Rolle: gleiche `role`; `llm:` gleicher
  `loader`; gleiches Modell); `discount_ended` nur für die Soll-Spitze ab `written_at`
- `rank.refresh` ruft zuerst `observe.collect(con, cfg, with_activity=False, now=now, db_path=db_path)`
- `providers/cli.py`: `_collect(cfg, *, request, env, now, db_path) -> str | None` am Anfang von `run` (alle drei
  Befehle); `_observed(con, consumer, cfg, activity, *, now, db_path) -> dict`;
  `_list_view(con, consumer, ranking, observed)`, `_check_view(con, consumer, ranking, cfg, running, observed)`;
  je Verbraucher in `list` und `check` `"warnings": [...]` und `"activity": "ok" | "no_management_key" |
  "activity_failed"`; die Antwort von `apply` bleibt, wie sie ist

### Schritt 1 — Tests zuerst

1. `tests/providers/test_measures.py`: `from tests.providers.helpers import endpoint_row` →
   `from tests.providers.helpers import consumer_row, endpoint_row`; ans Ende anhängen:

       # -- warnings (task 6) ----------------------------------------------------------------


       def test_a_roles_warnings_cover_its_target_top_and_its_agents_earlier_tops(con, no_opencode_db):
           cfg = ProvidersSettings(min_samples=2)
           home(con, discount=0.28, throughput_p50=100.0)
           with store.transaction(con):
               store.replace_endpoints(
                   con,
                   SLUG,
                   [endpoint_row(TOP, provider_name="GMICloud", discount=0.1, throughput_p50=100.0)],
                   fetched_at=DAY2_NOON,
               )
               store.upsert_consumer(con, consumer_row("builder", SLUG, TOP, written_at=DAY1_NOON))
               store.open_load(con, AGENT, "builder", SLUG, "novita/fp8", at=DAY1_NOON - 600)
               store.open_load(con, AGENT, "builder", SLUG, TOP, at=DAY1_NOON)
               store.open_load(con, "reviewer-x", "reviewer", SLUG, "venice/fp8", at=DAY1_NOON)
           for n, tps in enumerate([50.0, 60.0]):
               obs(con, f"msg_{n}", at=DAY2_NOON + n, tps=tps)
           for n in range(2):
               obs(
                   con,
                   f"gen-top-{n}",
                   at=DAY2_NOON + 10 + n,
                   source="llm",
                   actual=0.002,
                   provider="DeepInfra",
               )
               obs(
                   con,
                   f"gen-old-{n}",
                   at=DAY2_NOON + 20 + n,
                   source="llm",
                   tag="novita/fp8",
                   actual=0.0015,
               )
               obs(
                   con,
                   f"gen-other-{n}",
                   at=DAY2_NOON + 30 + n,
                   source="llm",
                   tag="venice/fp8",
                   actual=0.005,
               )
           found = observe.warnings(
               con, "builder", SLUG, "builder", cfg, now=lambda: NOW, db_path=no_opencode_db
           )
           assert found == [
               {"warning": "cost_drift", "tag": TOP, "value": 2.0, "n": 2},
               {"warning": "tps_drift", "tag": TOP, "value": 0.55, "n": 2},
               {"warning": "fallback_share", "tag": TOP, "value": 1.0},
               {"warning": "cost_drift", "tag": "novita/fp8", "value": 1.5, "n": 2},
               {"warning": "discount_ended", "tag": TOP},
           ], "venice is another role's top"


       def test_an_llm_consumers_warnings_follow_its_own_load_rows(con, no_opencode_db):
           cfg = ProvidersSettings(min_samples=2)
           with store.transaction(con):
               store.open_load(con, LLM, None, SLUG, "novita/fp8", at=DAY1_NOON)
               store.open_load(con, AGENT, "builder", SLUG, "venice/fp8", at=DAY1_NOON)
           for n in range(2):
               obs(con, f"gen-{n}", at=DAY2_NOON + n, source="llm", tag="novita/fp8", actual=0.003)
               obs(con, f"gen-v-{n}", at=DAY2_NOON + 10 + n, source="llm", tag="venice/fp8", actual=0.003)
           found = observe.warnings(con, LLM, SLUG, None, cfg, now=lambda: NOW, db_path=no_opencode_db)
           assert found == [{"warning": "cost_drift", "tag": "novita/fp8", "value": 3.0, "n": 2}]


       def test_quiet_measures_warn_of_nothing(con, no_opencode_db):
           with store.transaction(con):
               store.upsert_consumer(con, consumer_row("builder", SLUG, TOP))
           assert (
               observe.warnings(
                   con, "builder", SLUG, "builder", CFG, now=lambda: NOW, db_path=no_opencode_db
               )
               == []
           )

2. `tests/providers/test_refresh.py`: `from lean_herdr.providers import rank, store` →
   `from lean_herdr.providers import observe, rank, store`; ans Ende anhängen:

       def test_refresh_collects_without_activity_first(data_dir, no_auth, no_opencode_db, monkeypatch):
           """A dispatch never waits for /activity (spec 7.2)."""
           seen: list[bool] = []
           monkeypatch.setattr(
               observe, "collect", lambda con, cfg, **kwargs: seen.append(kwargs["with_activity"])
           )
           assert refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db) == "written"
           assert seen == [False]

3. `tests/providers/test_cli.py`:
   1. Importe: `from lean_herdr import cli, opencode` → `from lean_herdr import cli, opencode, openrouter`;
      `from lean_herdr.providers import store` → `from lean_herdr.providers import observe, store`.
   2. In `test_list_ranks_every_consumer_of_this_project_and_writes_no_target` und in
      `test_check_names_a_running_pane_whose_loaded_order_differs` die Zeile
      `assert builder["warnings"] == [] and builder["activity"] is None` ersetzen durch
      `assert builder["warnings"] == [] and builder["activity"] == "no_management_key"`.
   3. Ans Ende anhängen:

          # -- part D: /activity and warnings (plan D) ------------------------------------------

          MANAGED = {**KEY_ENV, observe.MANAGEMENT_KEY_ENV: "mk-test"}


          def with_activity(body: str | None):
              """The fixtures' endpoints, and `body` for `/activity` -- each `/activity` url recorded."""
              endpoints = answers()
              asked: list[str] = []

              def request(url, **kwargs):
                  if url.endswith("/activity"):
                      asked.append(url)
                      return body
                  return endpoints(url, **kwargs)

              return request, asked


          def test_list_and_check_fetch_the_activity_once_a_day(
              data_dir, tmp_path, no_auth, no_opencode_db, herdr_down
          ):
              request, asked = with_activity(fixture("activity-2026-09-15.json"))
              listed = run("list", tmp_path, no_auth, no_opencode_db, request=request, env=MANAGED)
              assert {c["activity"] for c in listed["consumers"]} == {"ok"}
              checked = run(
                  "check", tmp_path, no_auth, no_opencode_db, request=request, env=MANAGED, herdr=herdr_down
              )
              assert {c["activity"] for c in checked["consumers"]} == {"ok"}
              assert asked == [f"{openrouter.BASE_URL}/activity"], "once a UTC day"
              con = store.connect()
              assert store.activity(con, DEEPSEEK) != []
              con.close()


          def test_apply_collects_with_activity_and_answers_as_before(
              data_dir, tmp_path, no_auth, no_opencode_db
          ):
              request, asked = with_activity(None)
              answer = run("apply", tmp_path, no_auth, no_opencode_db, request=request, env=MANAGED)
              assert asked == [f"{openrouter.BASE_URL}/activity"]
              assert answer["ok"] is True and set(answer) == {"ok", "command", "consumers"}


          def test_list_and_check_carry_each_consumers_warnings(
              data_dir, tmp_path, no_auth, no_opencode_db, herdr_down, monkeypatch
          ):
              seen: list[tuple] = []
              drift = {"warning": "cost_drift", "tag": "gmicloud/fp8", "value": 1.5, "n": 20}

              def warned(con, consumer, model, role, cfg, **kwargs):
                  seen.append((consumer, model, role))
                  return [drift] if role is not None else []

              monkeypatch.setattr(observe, "warnings", warned)
              listed = run("list", tmp_path, no_auth, no_opencode_db)
              assert [c["warnings"] for c in listed["consumers"]] == [[drift], []]
              assert seen == [("builder", DEEPSEEK, "builder"), ("llm:" + GEMINI, GEMINI, None)]
              checked = run("check", tmp_path, no_auth, no_opencode_db, herdr=herdr_down)
              assert checked["consumers"][0]["warnings"] == [drift]

Run: `uv run pytest -q tests/providers/test_measures.py tests/providers/test_refresh.py tests/providers/test_cli.py`
— Expected: FAIL (`AttributeError: … 'warnings'`; `seen == []` in der `refresh`-Probe; `activity` noch `None`).

### Schritt 2 — `lean_herdr/providers/observe.py`

Ans Ende anhängen:

    def warnings(
        con: sqlite3.Connection,
        consumer: str,
        model: str,
        role: str | None,
        cfg: ProvidersSettings,
        *,
        now: Callable[[], float] = time.time,
        db_path: Path | None = None,
    ) -> list[dict[str, Any]]:
        """What drifted for one consumer's tops (spec 7.4) -- only `providers list` and `check` show it.

        The tops are the target top and every top its loaders had over `history_days`: a role's
        agents (same `role`), or the `llm:` loader itself; same model either way. Warnings change
        neither a ranking nor `ok` (D23).
        """
        since = now() - cfg.history_days * DAY_S
        target = store.consumer_row(con, consumer, model)
        if role is not None:
            loads = store.loads_since(con, model, since, role=role)
        else:
            loads = store.loads_since(con, model, since, loader=consumer)
        tags = [target["top_tag"]] if target is not None else []
        tags += [row["top_tag"] for row in loads if row["top_tag"] and row["top_tag"] not in tags]
        tags = list(dict.fromkeys(tags))
        p50 = {row["tag"]: row["throughput_p50"] for row in store.endpoints(con, model)}
        found: list[dict[str, Any]] = []
        for tag in tags:
            m = measures(con, model, tag, cfg, now=now, db_path=db_path)
            if (
                m.n_cost >= cfg.min_samples
                and m.cost_factor is not None
                and abs(m.cost_factor - 1) > cfg.drift_warn
            ):
                found.append(
                    {
                        "warning": "cost_drift",
                        "tag": tag,
                        "value": round(m.cost_factor, 4),
                        "n": m.n_cost,
                    }
                )
            p50_tag = p50.get(tag)
            if m.n_tps >= cfg.min_samples and m.tps_own is not None and p50_tag:
                ratio = m.tps_own / p50_tag
                if abs(ratio - 1) > cfg.drift_warn:
                    found.append(
                        {"warning": "tps_drift", "tag": tag, "value": round(ratio, 4), "n": m.n_tps}
                    )
            if m.fallback_share is not None and m.fallback_share > cfg.fallback_warn:
                found.append(
                    {"warning": "fallback_share", "tag": tag, "value": round(m.fallback_share, 4)}
                )
        if target is not None and discount_ended(
            store.price_log(con, model, target["top_tag"]), target["written_at"]
        ):
            found.append({"warning": "discount_ended", "tag": target["top_tag"]})
        return found

### Schritt 3 — `lean_herdr/providers/rank.py`

In `refresh` (`@symbol refresh`) die Zeile `# part D: collect here` ersetzen durch:

            observe.collect(con, cfg, with_activity=False, now=now, db_path=db_path)

(`rank` importiert `observe` schon; ein `StoreBusy` oder `StoreError` daraus fangen die `except`-Zweige von
`refresh` wie jeden anderen.)

### Schritt 4 — `lean_herdr/providers/cli.py`

1. Importe: `from lean_herdr.providers import hooks, rank, store` → `from lean_herdr.providers import hooks, observe,
   rank, store`.
2. Vor `def _list_view(` einfügen:

       def _collect(
           cfg: ProvidersSettings,
           *,
           request: Any,
           env: Any,
           now: Callable[[], float],
           db_path: Path | None,
       ) -> str | None:
           """`observe.collect` with `/activity`, before every command (spec 6.6) -- its status."""
           con = store.connect()
           try:
               return observe.collect(
                   con, cfg, with_activity=True, request=request, env=env, now=now, db_path=db_path
               )
           finally:
               con.close()


       def _observed(
           con: sqlite3.Connection,
           consumer: Consumer,
           cfg: ProvidersSettings,
           activity: str | None,
           *,
           now: Callable[[], float],
           db_path: Path | None,
       ) -> dict[str, Any]:
           """A consumer's warnings and the `/activity` status (spec 7.4)."""
           found = observe.warnings(
               con, consumer.consumer, consumer.model, consumer.role, cfg, now=now, db_path=db_path
           )
           return {"warnings": found, "activity": activity}

3. `_list_view`: die Signaturzeile
   `def _list_view(con: sqlite3.Connection, consumer: Consumer, ranking: Ranking) -> dict[str, Any]:` ersetzen durch

       def _list_view(
           con: sqlite3.Connection, consumer: Consumer, ranking: Ranking, observed: dict[str, Any]
       ) -> dict[str, Any]:

   und die Zeile `# part D: warnings and activity here` ersetzen durch `view.update(observed)`.
4. `_check_view`: nach dem Parameter `running: set[str] | None,` den Parameter `observed: dict[str, Any],`
   anfügen; die Zeile `# part D: warnings and activity here` ersetzen durch `view.update(observed)`.
5. `run`: die Zeile `# part D: collect with /activity here` ersetzen durch

           activity = _collect(cfg, request=request, env=env, now=now, db_path=db_path)

   und in der Schleife `for c in found:` des `list`/`check`-Zweigs den Block `views.append(` … `)` ersetzen durch

                   observed = _observed(con, c, cfg, activity, now=now, db_path=db_path)
                   views.append(
                       _list_view(con, c, ranking, observed)
                       if command == "list"
                       else _check_view(con, c, ranking, cfg, running, observed)
                   )

Run: `uv run pytest -q tests/providers` — Expected: PASS.

### Schritt 5 — Messen, prüfen, committen

@call loc("providers/observe providers/rank providers/cli")
@call verify(lean_herdr/providers/observe.py lean_herdr/providers/rank.py lean_herdr/providers/cli.py tests/providers/test_measures.py tests/providers/test_refresh.py tests/providers/test_cli.py)
@call review_change()
@call py_gate(lean_herdr/providers/observe.py lean_herdr/providers/rank.py lean_herdr/providers/cli.py tests/providers/test_measures.py tests/providers/test_refresh.py tests/providers/test_cli.py)
@call commit("lean_herdr/providers/observe.py lean_herdr/providers/rank.py lean_herdr/providers/cli.py tests/providers/test_measures.py tests/providers/test_refresh.py tests/providers/test_cli.py", "feat(providers): collect on every refresh and show measures, warnings and the activity status")
@call remember_decision("lean-herdr providers plan D: rank.refresh collects without /activity first; providers list|check|apply collect with /activity first; list and check carry per consumer warnings (observe.warnings: cost_drift, tps_drift, fallback_share, discount_ended as dicts with warning, tag, value, n) and activity (ok|no_management_key|activity_failed); apply's answer is unchanged.")
@phase-end

@phase "task-7"
## Task 7: `hooks.bind`, `/activity` in `refresh_llm`; `await_task` bindet

**Files:** Modify `lean_herdr/providers/hooks.py`, `lean_herdr/dispatch.py`, `tests/providers/test_hooks.py`,
`tests/test_dispatch_await.py`.

**Consumes:** Tasks 2–4 (`store.bind_session`, `store.bound_sessions`, `observe.collect`); aus Plan C
`store.path`, `store.LLM_BUSY_MS`, `store.SCHEMA_VERSION` und `@symbol read_provider` (Muster für `mode=rw` ohne
`c`), `lean_herdr/providers/hooks.py` (`@symbol refresh_llm` mit der Markierung `# part D: collect with /activity here`;
`@symbol reuse` bindet nichts und bleibt, wie es ist), `tests/providers/test_hooks.py` (`pane`, `given`, `reused`,
`feedback_of`, `refreshes`, `AGENT`, `SLUG`, `AUTO`, `SETTINGS_PATH`); aus Plan AB `opencode.session_path` und
`opencode.ensure_files_dir` (`<agent>.session`: beim Start aus der Antwort von `POST /api/session`, nach einem
`/clear` von `capture_session` geschrieben), `dispatch.await_task` (`@symbol await_task`: Klingel getippt, danach je
Runde nach der Blockade-Prüfung `opencode.capture_session`, nach der Frist `opencode.last_error`),
`tests/test_dispatch_await.py` (`wait`, `created`, `WORKER`, `WORKING`, `served`, `open_order`, `session_path`).
Spec §6.5 (`workspace up`), §7.2 (Tabelle der Anlässe, „Ungebundene Sessions“), §8, §9 (`hooks`, `dispatch`), D16,
D20, D27, D30.

**Interfaces — Produces:**
- `hooks.bind(agent: str) -> None` — liest `opencode.session_path(agent)`; steht dort eine Session, Upsert in
  `session_bind` (`store.bind_session(…, at=time.time())`) über eine eigene Verbindung wie `llm.py`: `mode=rw`
  ohne `c`, `LLM_BUSY_MS`, nur bei `user_version == SCHEMA_VERSION`. Keine Datei oder eine leere → nichts; keine
  Datenbank (kein `[providers]`, kein `openrouter/`-Modell) → nichts, und sie entsteht auch dann nicht; wirft nie.
  Kein `agent list`, keine Herdr-`agent_session` (für opencode 2.0 `null`), nie `find_session`.
- `hooks.reuse` bindet nichts (unverändert aus Plan C): die Session des letzten Auftrags ist am Ende von dessen
  `await_task` gebunden.
- `hooks.refresh_llm` ruft nach den `refresh`-Aufrufen `observe.collect(…, with_activity=True)`; Rückgabe unverändert.
- `dispatch.await_task`: bei jedem Ausgang (Erfolg, abgelaufene Frist, `agent_blocked`, jeder Fehler), nur
  `req.kind == "opencode"`, `hooks.bind(name)` in einem `finally`; `hooks` wird erst im Aufruf importiert.

### Schritt 1 — Tests zuerst

1. `tests/providers/test_hooks.py`: `from lean_herdr.providers import hooks, rank, store` →
   `from lean_herdr.providers import hooks, observe, rank, store`; ans Ende anhängen:

       # -- part D: binding the session, collecting with /activity (plan D) --------------


       def bindings() -> list[tuple[str, str]]:
           if not store.path().exists():
               return []
           con = store.connect()
           found = [(row["session_id"], row["agent"]) for row in store.bound_sessions(con)]
           con.close()
           return found


       def session_file(agent: str, session: str) -> None:
           """`<agent>.session` as the start or `capture_session` writes it."""
           opencode.ensure_files_dir()
           opencode.session_path(agent).write_text(session, encoding="utf-8")


       def a_store() -> None:
           """The store a pane on an `openrouter/` model leaves: `bind` writes into it, never creates it."""
           store.connect().close()


       def test_bind_takes_the_session_out_of_the_agents_session_file(data_dir):
           a_store()
           session_file(AGENT, "ses_9\n")
           hooks.bind(AGENT)
           assert bindings() == [("ses_9", AGENT)]


       def test_each_orders_session_is_bound_once(data_dir):
           """After a typed /clear the file names the next order's session: a second row."""
           a_store()
           session_file(AGENT, "ses_1")
           hooks.bind(AGENT)
           hooks.bind(AGENT)
           session_file(AGENT, "ses_2")
           hooks.bind(AGENT)
           assert bindings() == [("ses_1", AGENT), ("ses_2", AGENT)]


       @pytest.mark.parametrize("content", [None, "", "  \n"], ids=["no-file", "empty", "blank"])
       def test_without_a_session_nothing_is_bound_and_no_store_appears(data_dir, content):
           if content is not None:
               session_file(AGENT, content)
           hooks.bind(AGENT)
           assert not store.path().exists()


       def test_without_a_store_the_session_stays_unbound_and_no_store_appears(data_dir):
           """No `[providers]`, no `openrouter/` model: no store -- and a binding never makes one."""
           session_file(AGENT, "ses_9")
           hooks.bind(AGENT)
           assert not store.path().exists()


       @pytest.mark.parametrize("broken", ["session_path", "bind_session"])
       def test_bind_never_raises(data_dir, monkeypatch, broken):
           def boom(*_a, **_kw):
               raise RuntimeError("anything at all")

           a_store()
           session_file(AGENT, "ses_9")
           monkeypatch.setattr(opencode if broken == "session_path" else store, broken, boom)
           hooks.bind(AGENT)


       def test_reuse_binds_nothing(data_dir, pane, refreshes):
           """The last order's session was bound when its wait ended (spec 7.2)."""
           given(target_top="novita/fp8", loaded_row=(SLUG, "gmicloud/fp8"))
           session_file(AGENT, "ses_last")
           assert feedback_of(reused(pane))["reload"] == "reloaded"
           assert bindings() == []


       def llm_config(tmp_path) -> None:
           config = tmp_path / SETTINGS_PATH
           config.parent.mkdir(parents=True)
           config.write_text('[llm]\nmodel = "a/generator"\n', encoding="utf-8")


       def test_refresh_llm_collects_with_activity_after_ranking(
           data_dir, refreshes, tmp_path, monkeypatch
       ):
           llm_config(tmp_path)
           seen: list[tuple[int, bool]] = []
           monkeypatch.setattr(
               observe,
               "collect",
               lambda con, cfg, **kwargs: seen.append((len(refreshes), kwargs["with_activity"])),
           )
           assert hooks.refresh_llm(tmp_path, AUTO) == {"llm:a/generator": "written"}
           assert seen == [(1, True)]


       def test_a_failed_collection_changes_no_answer(data_dir, refreshes, tmp_path, monkeypatch):
           llm_config(tmp_path)

           def boom(*_a, **_kw):
               raise RuntimeError("opencode.db vanished")

           monkeypatch.setattr(observe, "collect", boom)
           assert hooks.refresh_llm(tmp_path, AUTO) == {"llm:a/generator": "written"}

2. `tests/test_dispatch_await.py`:
   1. Importe: nach `from lean_herdr.orders import fold, message_from` die Zeile
      `from lean_herdr.providers import store` einfügen.
   2. Ans Ende anhängen:

          # -- the session binding (plan D) ------------------------------------------------------


          def bound_to(monkeypatch) -> list[str]:
              """`hooks.bind` recorded instead of run: the agents it was called for."""
              seen: list[str] = []
              monkeypatch.setattr("lean_herdr.providers.hooks.bind", seen.append)
              return seen


          def bound() -> list[tuple[str, str]]:
              """What `session_bind` holds after the wait."""
              con = store.connect()
              found = [(row["session_id"], row["agent"]) for row in store.bound_sessions(con)]
              con.close()
              return found


          def test_a_finished_opencode_order_binds_its_worker(herdr, tmp_path, monkeypatch):
              seen = bound_to(monkeypatch)
              done = ("completed", WORKER, {"message": "done"})
              assert wait(herdr, tmp_path, created(), done, kind="opencode")["ok"] is True
              assert seen == [WORKER]


          def test_an_order_that_is_not_found_still_passes_the_binding(herdr, tmp_path, monkeypatch):
              seen = bound_to(monkeypatch)
              assert wait(herdr, tmp_path, kind="opencode")["error"] == "task_not_found"
              assert len(seen) == 1


          def test_the_deadline_binds_the_session_captured_while_waiting(served, tmp_path):
              h, proc, server = served
              store.connect().close()  # the store the provider choice made; a binding never makes it
              server.routes[("GET", "/api/session/active")] = (200, {"data": {"ses_order": {}}})
              assert open_order(h, proc, tmp_path)["error"] == "no_reply"
              assert bound() == [("ses_order", WORKER)]


          def test_a_blocked_opencode_worker_is_bound_and_otherwise_left_alone(served, tmp_path):
              """The start's session file is all the hook reads: no ring, no server, no second listing."""
              h, proc, server = served
              store.connect().close()
              proc.replies[("agent", "list")] = {
                  "result": {"agents": [{**WORKING, "agent_status": "blocked"}]}
              }
              proc.replies[("agent", "read")] = "Allow this command?\n"
              session_path(WORKER).write_text("ses_start", encoding="utf-8")
              assert open_order(h, proc, tmp_path)["error"] == "agent_blocked"
              assert bound() == [("ses_start", WORKER)]
              assert server.seen == [] and not proc.called_with("agent", "prompt")
              assert len([c for c in proc.calls if c[1:3] == ["agent", "list"]]) == 1


          def test_a_claude_worker_is_never_bound(herdr, tmp_path, monkeypatch):
              seen = bound_to(monkeypatch)
              wait(herdr, tmp_path, created(), ("completed", WORKER, {"message": "done"}))
              assert seen == []

Run: `uv run pytest -q tests/providers/test_hooks.py tests/test_dispatch_await.py` — Expected: FAIL
(`AttributeError: module 'lean_herdr.providers.hooks' has no attribute 'bind'`; in den Frist- und Blockade-Proben
`assert [] == [('ses_…', 'builder-feat-x')]`, in der `refresh_llm`-Probe `assert [] == [(1, True)]`).
`test_reuse_binds_nothing` und `test_a_failed_collection_changes_no_answer` bestehen schon: sie halten fest, was
bleiben muss.

### Schritt 2 — `lean_herdr/providers/hooks.py`

1. Importe: `from lean_herdr.providers import rank, store` → `from lean_herdr.providers import observe, rank, store`;
   vor `import time` die Zeile `import sqlite3` einfügen.
2. Vor `def refresh_llm(` einfügen:

       def bind(agent: str) -> None:
           """Bind the agent's order session to it -- the end of `await_task` (spec 7.2, D20).

           The session comes out of `<agent>.session` alone: the start wrote it from the API, or
           `capture_session` did in a round of the wait. Never `agent list`, never Herdr's
           `agent_session` (null for opencode 2.0), never `find_session`. It only reads a file, so a
           blocked agent is bound like any other (D27). The store opens as `llm.py` opens it --
           `mode=rw` WITHOUT `c`, `LLM_BUSY_MS`: no file, no store or another schema version, and
           nothing is bound. A binding never creates the store.
           """
           try:
               session = opencode.session_path(agent).read_text(encoding="utf-8").strip()
               if not session:
                   return
               con = sqlite3.connect(
                   f"{store.path().absolute().as_uri()}?mode=rw",
                   uri=True,
                   timeout=store.LLM_BUSY_MS / 1000,
               )
           except Exception:  # noqa: BLE001 -- D16: a missed binding costs a measure, never an answer
               return
           try:
               con.execute(f"PRAGMA busy_timeout = {store.LLM_BUSY_MS}")
               if con.execute("PRAGMA user_version").fetchone()[0] == store.SCHEMA_VERSION:
                   store.bind_session(con, session, agent, at=time.time())
                   con.commit()
           except Exception:  # noqa: BLE001 -- D16
               return
           finally:
               con.close()


       def _collect(cfg: ProvidersSettings) -> None:
           """`observe.collect` with `/activity` -- `workspace up`, after ranking the `[llm]` models."""
           try:
               con = store.connect()
           except Exception:  # noqa: BLE001 -- D16
               return
           try:
               observe.collect(con, cfg, with_activity=True)
           except Exception:  # noqa: BLE001 -- D16
               return
           finally:
               con.close()

3. In `refresh_llm` die Zeile `# part D: collect with /activity here` ersetzen durch `_collect(providers_cfg)`.

### Schritt 3 — `lean_herdr/dispatch.py`

In `await_task` (`@symbol await_task`):

1. Direkt nach der Zeile `name = derived` eine Zeile `try:` einfügen (gleiche Einrückung wie `name = derived`).
2. Jede folgende Zeile des Rumpfs — vom `try:`, das `state_dir(root)` auflöst, bis einschließlich der letzten Zeile
   `return order_result(False, req.task_id, state=state, error="no_reply")` — um vier Leerzeichen einrücken. Keine
   Zeile läuft dadurch über 100 Zeichen; `ruff format` ändert danach nichts.
3. Nach dieser letzten Zeile, auf der Einrückung des neuen `try:`, anfügen:

           finally:
               # Every exit, opencode's only: the order's session -- from the start, or captured in a
               # round above -- is bound to its agent, so part D can read its requests (spec 7.2). The
               # hook reads `<name>.session` alone: a blocked agent is bound like any other (D27).
               if req.kind == "opencode":
                   from lean_herdr.providers import hooks

                   hooks.bind(name)

Run: `uv run pytest -q tests/providers/test_hooks.py tests/test_dispatch.py tests/test_dispatch_await.py tests/test_dispatch_uncovered_paths.py tests/providers/test_imports.py`
— Expected: PASS (auch `test_the_worker_path_loads_nothing_of_the_package`: `hooks` kommt erst im Aufruf).

### Schritt 4 — Messen, prüfen, committen

@call loc("dispatch providers/hooks")

Expected zusätzlich: `dispatch` ≤ 700, und zwar Ausgangswert aus Task 1 + 5: `try:`, `finally:`, `if`, Import und
Aufruf (nach Plan C gemessen: 688 → 693). Liegt `dispatch` über 700: die Zahl im Bericht nennen und mit BLOCKED
enden — der Rahmen lässt sich nicht weiter kürzen, ohne `hooks` auch für claude zu laden.

@call verify(lean_herdr/providers/hooks.py lean_herdr/dispatch.py tests/providers/test_hooks.py tests/test_dispatch_await.py)
@call review_change()
@call py_gate(lean_herdr/providers/hooks.py lean_herdr/dispatch.py tests/providers/test_hooks.py tests/test_dispatch_await.py)
@call commit("lean_herdr/providers/hooks.py lean_herdr/dispatch.py tests/providers/test_hooks.py tests/test_dispatch_await.py", "feat(providers): bind each order's opencode session when its wait ends and collect with activity on workspace up")
@call remember_decision("lean-herdr providers plan D: hooks.bind(agent) reads <agent>.session (opencode.session_path) and upserts it into session_bind over its own connection like llm.py (mode=rw without c, LLM_BUSY_MS, same schema version); no file or no store, no binding, and it never creates the store; never agent list, agent_session or find_session; never raises. dispatch.await_task calls it in a finally on every exit for kind opencode, hooks imported on the call; hooks.reuse binds nothing; hooks.refresh_llm collects with /activity after ranking.")
@phase-end

@phase "task-8"
## Task 8: `llm.py` zeichnet jede Antwort auf

**Files:** Modify `lean_herdr/llm.py`, `tests/test_llm.py`.

**Consumes:** Task 2 (`store.record_llm_request`); aus Plan C `llm._provider` (`@symbol _provider`) und `complete`
(`@symbol complete`: der Body `payload`, danach `answer = request(`, `if answer is None:` / `return None`,
`return _content(answer)`); `tests/test_llm.py` (`SpyRequest`, `no_store`); Task 1 (Regel M8). Spec §6.5 (`llm.py`),
§7.2 (Antwort in `llm.complete`), §8, §9 (`llm`).

**Interfaces — Produces:**
- `llm._record(model: str, answer: str) -> None` — `store.record_llm_request(model, answer)`, im Aufruf importiert,
  jede Ausnahme verschluckt
- `llm.complete` ruft `_record(model, answer)` nach jeder Antwort, bevor es sie liest; die Rückgabe bleibt gleich,
  auch wenn die Aufzeichnung wirft
- bedingt (Regel M8): der Body trägt zusätzlich `"usage": {"include": true}`

### Schritt 1 — Tests zuerst

`tests/test_llm.py`, ans Ende anhängen:

    # -- the recorded answer (plan D) ------------------------------------------------------

    #: One chat answer as OpenRouter sends it (shape measured 2026-09-18, plan D task 1).
    SERVED_2026_09_18 = {
        "id": "gen-1789700000-abc",
        "provider": "Google AI Studio",
        "model": "google/gemini-3.8-flash",
        "choices": [{"message": {"content": "feat(x): y"}}],
        "usage": {
            "prompt_tokens": 1200,
            "completion_tokens": 40,
            "total_tokens": 1240,
            "prompt_tokens_details": {"cached_tokens": 1000},
            "cost": 0.000123,
        },
    }


    def served(no_store, request) -> str | None:
        return llm.complete(
            "prompt",
            effort="minimal",
            model="google/gemini-3.8-flash",
            request=request,
            env={openrouter.KEY_ENV: "k"},
            auth_path=no_store,
        )


    def test_the_answer_is_recorded_as_one_llm_request(no_store):
        from lean_herdr.providers import store

        store.connect().close()
        assert served(no_store, SpyRequest(SERVED_2026_09_18)) == "feat(x): y"
        con = store.connect()
        rows = store.observations(con, "google/gemini-3.8-flash", since=0.0)
        con.close()
        assert [(r["source"], r["ref"], r["loader"]) for r in rows] == [
            ("llm", "gen-1789700000-abc", "llm:google/gemini-3.8-flash")
        ]
        row = rows[0]
        assert (row["provider_name"], row["input"], row["cache_read"], row["output"]) == (
            "Google AI Studio",
            200,
            1000,
            40,
        )
        assert row["actual_cost"] == pytest.approx(0.000123)
        assert (row["tag"], row["predicted_cost"], row["tps"]) == (None, None, None)


    def test_a_record_that_raises_changes_no_answer(no_store, monkeypatch):
        from lean_herdr.providers import store

        def boom(*_args, **_kwargs):
            raise RuntimeError("disk full")

        monkeypatch.setattr(store, "record_llm_request", boom)
        assert served(no_store, SpyRequest(SERVED_2026_09_18)) == "feat(x): y"


    def test_without_a_store_the_record_creates_nothing(no_store):
        from lean_herdr.providers import store

        assert served(no_store, SpyRequest(SERVED_2026_09_18)) == "feat(x): y"
        assert not store.path().exists(), "the commit path never creates the store"

Run: `uv run pytest -q tests/test_llm.py` — Expected: FAIL (`test_the_answer_is_recorded_as_one_llm_request`:
`[] == [('llm', …)]`).

### Schritt 2 — `lean_herdr/llm.py`

1. Nach `def _provider(` … (nach dem Ende dieser Funktion) einfügen:

       def _record(model: str, answer: str) -> None:
           """The answer into lean-herdr.db's `request_obs` -- or nothing, never a raise (spec 7.2).

           Imported on the call and nothing of the package but the store, like `_provider`: the
           commit path pays for sqlite3 only here. Who served and what it cost are exact in the
           answer; the store takes nothing else from it.
           """
           try:
               from lean_herdr.providers.store import record_llm_request

               record_llm_request(model, answer)
           except Exception:  # noqa: BLE001 -- a commit never fails over a measurement
               return

2. In `complete` die letzte Zeile `return _content(answer)` ersetzen durch:

           _record(model, answer)
           return _content(answer)

Run: `uv run pytest -q tests/test_llm.py tests/providers/test_imports.py` — Expected: PASS (auch: nach
`import lean_herdr.llm` weder `sqlite3` noch `lean_herdr.providers`).

### Schritt 3 — die Regel aus Mess-Task 8

@call recall_context("lean-herdr providers plan D, task 1: M8 usage.cost include")

Nur bei **Regel M8 = include**; sonst bleibt der Body, wie er ist.

1. In `complete` nach dem Block `provider = _provider(model)` / `if provider is not None:` /
   `payload["provider"] = provider` anfügen:

           # Without it the answer carries no `usage.cost` (measurement 8) -- the exact cost of spec 7.2.
           payload["usage"] = {"include": True}

2. `tests/test_llm.py`, ans Ende anhängen:

       def test_the_request_asks_for_its_cost(no_store):
           spy = SpyRequest(SERVED_2026_09_18)
           served(no_store, spy)
           assert spy.json_body()["usage"] == {"include": True}

Run: `uv run pytest -q tests/test_llm.py` — Expected: PASS.

### Schritt 4 — Messen, prüfen, committen

@call loc("llm")
@call verify(lean_herdr/llm.py tests/test_llm.py)
@call py_gate(lean_herdr/llm.py tests/test_llm.py)
@call commit("lean_herdr/llm.py tests/test_llm.py", "feat(llm): record each answer's provider and exact cost for the provider choice")
@phase-end

@phase "task-9"
## Task 9: README, INSTALL, Abschlussmessung

**Files:** Modify `README.md`, `INSTALL.md`.

**Consumes:** Tasks 2–8; aus Plan C in `README.md` den Abschnitt `## Choosing the provider` (vor
`## What else ships here`), in `INSTALL.md` den Abschnitt `## The provider choice` und die Tabelle unter
`## Files outside the repository` (Zeilen `lean-herdr/opencode/<agent>.session` aus Plan AB und
`lean-herdr/lean-herdr.db` aus Plan C, darunter der Absatz `A pane whose password file is gone …`); Task 5 (Regel
M10). Spec §3, §7.2, §11.

### Schritt 1 — README

`README.md`: vor `## What else ships here` einfügen:

    ## Checking the prediction

    The ranking predicts what a consumer's requests will cost at each endpoint. lean-herdr also keeps what
    happened, in the same `lean-herdr.db`, and lets it correct the endpoints that led:

    - a price history per endpoint -- a new row only when a price, the discount or an override changes, so
      `discount_since` says since when the current discount holds; OpenRouter says neither when a discount
      started nor when it ends;
    - every request of a bound worker session. However `dispatch --await` ends -- the order done, the
      timeout passed, the worker blocked -- it binds the session named in `<agent>.session` to the agent:
      the first session the start created, or the one the pane's server reported running
      (`/api/session/active`) after a typed `/clear`. The requests are read out of opencode.db -- never
      written -- with their tokens, the top the pane had loaded when the request began, and the cost
      predicted at the price of that moment. A request's tok/s estimate is its output over the span from
      its first reasoning (or its first streamed token) to the later of its last reasoning's end and its
      last tool call's start, or without a tool call to the request's end -- a tool's run never counts,
      and a request with neither start has none. Sessions
      no order bound -- interactive opencode, the orchestrator, an order that ended before its session was
      seen -- are not collected;
    - every `llm generate` and pre-review request, with who served it and what it cost, as OpenRouter
      answered;
    - with `$OPENROUTER_MANAGEMENT_KEY` set, OpenRouter's `/activity` bill per day, model and provider,
      fetched at most once a UTC day.

    A UTC day is **clean** for a model when `/activity` billed it, it lies wholly inside `history_days`,
    every request that day ran under one top and carries a prediction, and every opencode session of the
    model that day was bound. A clean day sets the bill against the predictions; every other day the `llm`
    requests count alone. From `min_samples` observations on:

    - `cost_factor` -- actual over predicted cost, held within `[1/cost_factor_cap, cost_factor_cap]` --
      multiplies the endpoint's blended price in the ranking, so falling back to dearer providers shows in
      the price of the top that caused it;
    - the own tok/s median replaces OpenRouter's p50 in the throughput threshold and the switch rule.

    Only endpoints that led ever get corrections; every other one keeps OpenRouter's numbers.

    `lean-herdr providers list` shows per endpoint `mix_price`, `effective_price`, `cost_factor`, `n_cost`,
    `tps_openrouter`, `perf_requests`, `tps_own`, `n_tps`, `fallback_share`, `discount`, `discount_since`
    and `unknown_override`, and per consumer `activity` (`ok`, `no_management_key`, `activity_failed`) and
    `warnings`: `cost_drift`, `tps_drift`, `fallback_share` and `discount_ended`, against `drift_warn` and
    `fallback_warn`. `check` carries the same warnings. Warnings change neither a ranking nor `ok`, and
    never appear in `dispatch` or `workspace up`. Everything older than `history_days` is dropped -- the
    newest price per endpoint excepted -- and so are password and session files untouched that long.

Hat Task 5 **Regel M10 = nur Drift** festgehalten: den Punkt, der mit `- the own tok/s median replaces` beginnt
(eine Zeile), ersetzen durch:

    - the own tok/s median is compared with OpenRouter's p50 (`tps_drift`); the ranking keeps OpenRouter's
      p50, because the estimate out of opencode.db deviates too far to rank by.

### Schritt 2 — INSTALL

1. `INSTALL.md`, im Abschnitt `## The provider choice` ans Ende anfügen:

       `$OPENROUTER_MANAGEMENT_KEY` is optional. With it, `lean-herdr providers list | check | apply` and
       `workspace up` (while `[providers].auto` is on) fetch OpenRouter's `/activity` at most once a UTC day
       to set the bill against the prediction; without it they report `no_management_key` and take the exact
       costs of `llm generate` alone. The key is read from the environment only -- never from the config,
       `auth.json` or a command line. Usage of the same OpenRouter account from another machine lands in that
       bill as if it were this one's; an account used from here alone keeps the comparison honest.

       `dispatch --await` never creates `lean-herdr.db`: whenever it ends for an opencode worker, it binds the
       session named in `<agent>.session` there, so the order's requests can be read later -- if the database
       exists, as it does once a pane started on an `openrouter/` model or `lean-herdr providers` ran. Without
       it nothing is bound.

2. In der Tabelle unter `## Files outside the repository` die Zeile, die mit `` | `lean-herdr/opencode/<agent>.session` | ``
   beginnt, ersetzen durch:

       | `lean-herdr/opencode/<agent>.session` | the session id of that pane's running or last order, bound to the agent in `lean-herdr.db` when `dispatch --await` ends | file 0600 |

   und die Zeile, die mit `` | `lean-herdr/lean-herdr.db` | `` beginnt, durch:

       | `lean-herdr/lean-herdr.db` | endpoints, target orders per role and model, what each pane loaded, the price history, bound sessions, observed requests and `/activity` days | file 0600 |

3. Direkt unter der Tabelle, vor dem Absatz, der mit `A pane whose password file is gone` beginnt, einfügen:

       Each collection of the provider choice -- `lean-herdr providers list | check | apply`, each re-rank
       while `[providers].auto` is on, `workspace up` -- deletes the password and session files untouched for
       `history_days`; a role's `.json` stays.

### Schritt 3 — Abschlussmessung

@call loc("dispatch llm providers/store providers/pricing providers/observe providers/rank providers/hooks providers/cli")

Expected zusätzlich: `dispatch` ≤ 700; jede Datei unter `providers/` < 600.

Run: `uv run pytest -q tests/providers/test_imports.py` — Expected: PASS (nach `import lean_herdr.report` und
`import lean_herdr.dispatch` kein Modul unter `lean_herdr.providers`; nach `import lean_herdr.llm` weder `sqlite3`
noch `lean_herdr.providers`; nach `import lean_herdr.providers.store` kein anderes Paketmodul).

Run: `uv run pytest -q` — Expected: PASS.

@call verify(README.md INSTALL.md)
@call commit("README.md INSTALL.md", "docs: the price history, the observed requests and how they correct the ranking")
@phase-end

@phase "task-10"
## Task 10: Abnahme D und Gesamtabnahme

**Files:** keine in diesem Repository. Wegwerf-Orte: das Repository R = `~/Scripts/lh-feedback-probe` und
`/tmp/lh-d-accept` (Hilfsskripte).

**Consumes:** Tasks 1–9 auf dem Branch dieses Plans (BRANCH = `git branch --show-current`, WT =
`git rev-parse --show-toplevel`, beide im Worktree dieses Plans); eine laufende Herdr-Sitzung; opencode ≥ 2.0.6;
`$OPENROUTER_API_KEY`; `$OPENROUTER_MANAGEMENT_KEY` (Schritt 7; ohne ihn nur 7.2, im Bericht nennen); für jede
Rolle `kind` und `model` nach Vorgabe des Betreibers, der `builder` mit `kind = "opencode"` und einem Modell
`openrouter/<slug>`, das `reasoning` schreibt: `tps` bekommt nur ein Schritt mit einem `reasoning`-Teil oder
`time.streamed`, und `time.streamed` ist selten (Spec §2.6, §7.2, §14; gemessen 2026-09-19 mit opencode 2.0.8:
glm-5.3, deepseek-v4.1-flash, gemini-3.7-flash und gpt-5.6-sol schreiben `reasoning` bei vielen Schritten). Ohne
solches Modell bleibt `n_tps` in 5.8 bei 0.

Fehlt eine Voraussetzung: mit BLOCKED enden und sie nennen. Die Abnahme wird nicht simuliert. Existiert R oder
`/tmp/lh-d-accept` schon: BLOCKED — nichts löschen. Abgedeckt sind die Punkte „D“ der Abnahmetabelle des Index
und die Gesamtabnahme nach Spec §14.

`uv run python /tmp/lh-d-accept/…` läuft in WT; der Store unter lean-ctx' Datenverzeichnis ist maschinenweit
derselbe. `lean-herdr …`-Befehle mit „Darin“ laufen in R (`cd ~/Scripts/lh-feedback-probe && …`). SLUG ist der
Slug des `builder`-Modells ohne `openrouter/`, LLM das aufgelöste `[llm]`-Modell (`lean-herdr providers list` nennt
beide als Verbraucher).

### Schritt 1 — dieses Repository

1. Run: `uv run pytest -q` — Expected: PASS.
2. Run: `uv run lean-herdr workspace check` — Expected: `"ok": true`, keine Warnung, die vor Plan AB nicht da war.

### Schritt 2 — den Stand installieren und die Hilfsskripte

Run: `uv tool install --reinstall "lean-herdr @ git+file:///home/tholo/Scripts/lean-herdr@BRANCH"`

Run: `mkdir -m 700 /tmp/lh-d-accept`

@call d_kit(/tmp/lh-d-accept)

### Schritt 3 — Wegwerf-Repository

1. `mkdir -p ~/Scripts/lh-feedback-probe`; darin `uv init --package --name probe`, `git init -q`,
   `uv add --dev pytest ruff ty`, `git add -A`, `git commit -q -m "chore: empty probe project"`, `git branch -M main`.
2. Darin: `lean-herdr workspace init --trust-claude`; in `.lean-ctx/lean-herdr/config.toml` für jede Rolle `kind`
   und `model` nach Vorgabe eintragen und anhängen:

       [providers]
       auto = true

3. Darin: `wt config approvals add --yes`; `git add -A`; `git commit -q -m "chore: lean-herdr workspace"`.
4. Darin: `lean-herdr workspace up` — Expected: `"ok": true`, `providers_llm` nennt `written` oder `unchanged`.

### Schritt 4 — `price_log` ohne Preisänderung

1. Darin zweimal hintereinander: `lean-herdr providers apply` — Expected: je `"ok": true`.
2. Run: `uv run python /tmp/lh-d-accept/pricelog.py SLUG`

   Expected: je Tag eine Zeile `<tag> 1 <first_seen> <last_seen> True` — der zweite Abruf hat die Zeile
   fortgeschrieben (`last_seen` > `first_seen`), statt eine neue anzulegen. Nennt ein Tag Anzahl `2` und `False`
   (OpenRouter hat zwischen den beiden Abrufen einen Preis geändert): im Bericht nennen, darin noch einmal
   `lean-herdr providers apply` und 4.2 wiederholen — Expected dann für diesen Tag `True`: die jüngste Zeile ist
   fortgeschrieben; die Anzahl bleibt `2`.

### Schritt 5 — zwei Aufträge an denselben Worker

1. Darin: `lean-herdr dispatch builder --worktree probe-d` — Expected: `"ok": true`, `agent` `builder-probe-d`,
   `providers.top` gesetzt.
2. Run: `uv run python /tmp/lh-d-accept/bound.py builder-probe-d` — Expected: `file ses_…` (S1, die erste Session
   aus der API), noch keine Zeile.
3. Einen Auftrag geben und abwarten: darin `lean-herdr dispatch order --to builder-probe-d --message "Create
   notes.txt with one line naming three prime numbers, commit it, then report done."` → Task-ID O1, danach
   `lean-herdr dispatch builder --worktree probe-d --await --task-id O1 --timeout-ms 180000` — Expected:
   `state: "completed"`. 5.2 wiederholen — Expected: `file` S1 und genau eine Zeile mit S1 (am Ende von
   `await_task` gebunden).
4. Run: `/usr/bin/python3 /tmp/lh-d-accept/timed.py ~/Scripts/lh-feedback-probe lean-herdr dispatch builder
   --worktree probe-d` (Wiederverwendung mit `[providers].auto`: `refresh` samt Sammeln, `/clear` getippt, die
   Session-Datei vorher gelöscht) — Expected: erste Zeile `<s> s, exit 0`, danach die Antwort mit `"ok": true`,
   derselbe `pane`. Die Sekunden sind ein Messwert ohne Grenze: die Dauer eines Dispatch samt `refresh`, das je
   Endpoint alle Beobachtungen liest. 5.2 wiederholen — Expected: `file None`, die Zeile mit S1 bleibt.
5. Einen zweiten Auftrag wie in 5.3 (`notes.txt` um eine Zeile mit drei Quadratzahlen ergänzen) → O2, abwarten —
   Expected: `state: "completed"`. 5.2 wiederholen — Expected: `file` S2 ≠ S1 (von `capture_session` über
   `/api/session/active` erfasst) und zwei Zeilen, S1 und S2.
6. Run: `/usr/bin/python3 /tmp/lh-d-accept/timed.py ~/Scripts/lh-feedback-probe lean-herdr providers list` —
   Expected: erste Zeile `<s> s, exit 0` (Messwert ohne Grenze: sammeln und je Endpoint alle Beobachtungen lesen),
   danach die Antwort mit `"ok": true`.
7. 5.2 wiederholen — Expected: die Zeilen von S1 und S2 tragen je `ingested_until` > 0 (aus jeder Session hat das
   Sammeln in 5.6 oder davor mindestens einen Schritt übernommen, also mindestens eine Zeile je Auftrag). Run:
   `uv run python /tmp/lh-d-accept/observed.py builder-probe-d`

   Expected: jede Zeile trägt ein `tag` und `1` in der dritten Spalte; mindestens eine hat ein `tps`. Hat keine
   ein `tps`: Run `uv run python /tmp/lh-d-accept/tps.py` — `steps 0` bei `of` > 0 heißt, die Schritte des Modells
   tragen weder einen `reasoning`-Teil noch `time.streamed` (Voraussetzung verfehlt): im Bericht nennen und mit
   BLOCKED enden, der Betreiber wählt ein Modell, das `reasoning` schreibt. `steps` > 0, aber keine Zeile mit
   `tps`: BLOCKED. `tps.py` zählt alle `builder`-Sessions des Modells, auch die aus Task 1 und aus der Abnahme
   von Plan C; `steps` > 0 belegt also nicht, dass S1 oder S2 einen Schritt mit `reasoning`-Teil haben. Im
   Bericht offen lassen, ob die Näherung aus Task 3 nicht greift oder die beiden Aufträge kein `reasoning`
   geschrieben haben; der Controller klärt es vor dem Fortsetzen.
8. In der Ausgabe von 5.6: beim Verbraucher `builder` hat der Endpoint, dessen `tag` gleich `target` ist,
   `n_tps` > 0 — `target` ist die Spitze, die der Pane geladen hat und die die Requests tragen; `top` ist der
   erste Platz der frischen Rangliste und kann davon abweichen. Tragen die Zeilen aus 5.7 mit `tps` einen anderen
   `tag` (5.4 hat nachgeladen): den Endpoint dieses Tags prüfen.

Nennt 5.5 `file None` oder nur eine Zeile: die Session des zweiten Auftrags wurde nicht erfasst (etwa weil er vor
der ersten Runde nach der Klingel endete) — im Bericht nennen und 5.4–5.5 mit einem längeren Auftrag wiederholen;
bleibt es so: BLOCKED.

### Schritt 6 — `llm generate`

1. Run: `uv run python /tmp/lh-d-accept/llmgen.py ~/Scripts/lh-feedback-probe` — Expected: eine Commit-Zeile.
2. Run: `uv run python /tmp/lh-d-accept/llmrow.py` — Expected: `llm:<LLM>`, das Modell, ein Anbietername und ein
   Betrag > 0.
3. Darin: `lean-herdr providers list` — Expected: beim Verbraucher `llm:<LLM>` hat der Endpoint mit `tag` gleich
   `target` `n_cost` ≥ 1 (`target` hat `llm.py` gesendet und trägt die Zeile aus 6.2, nicht unbedingt `top`).

### Schritt 7 — `/activity`

1. Mit `$OPENROUTER_MANAGEMENT_KEY`: darin `lean-herdr providers check` — Expected: jeder Verbraucher trägt
   `"activity": "ok"`. Run: `uv run python /tmp/lh-d-accept/activitydays.py` — Expected: Anzahl > 0 (das Konto hatte
   in den letzten 30 abgeschlossenen UTC-Tagen Verbrauch), das letzte Datum vor heute.
2. Run: `/usr/bin/python3 /tmp/lh-d-accept/nokey.py ~/Scripts/lh-feedback-probe` — Expected: jeder Verbraucher
   trägt `"activity": "no_management_key"`.
3. Hat Task 1 `model` in `/activity` nicht prüfen können: Task 1, Schritt 5.2 jetzt nachholen
   (`uv run python /tmp/lh-d-accept/activity.py`) und die dortigen Regeln anwenden; weicht die Form ab: BLOCKED.

### Schritt 8 — Gesamtabnahme (Spec §14) und Aufräumen

1. Run: `uv run pytest -q` — Expected: PASS.
2. Darin: `lean-herdr workspace check` — Expected: `"ok": true`, keine Zeile `no OpenRouter key`, keine `store_version`.
3. Die Punkte AB und C der Abnahme-Tabelle im Index sind mit Plan AB, Task 8, und Plan C, Task 14, abgenommen; im
   Bericht deren `remember_decision`-Einträge nennen (`@recall lean-herdr plan AB acceptance (opencode 2.0)` und
   `@recall lean-herdr providers plan C acceptance (opencode 2.0)`).
4. Den Worktree-Workspace von `probe-d` schließen: `<id>` ist `open_workspace_id` des Eintrags mit `branch`
   `probe-d` in `herdr worktree list --cwd ~/Scripts/lh-feedback-probe`; `herdr workspace close <id>`, danach
   darin `wt remove probe-d --yes`. Run: `/usr/bin/python3 /tmp/lh-d-accept/serves.py` — Expected: kein `serve`
   mehr aus dem Pane von `builder-probe-d`. Das Wegwerf-Repository und der Orchestrator bleiben stehen; der
   Betreiber räumt sie ab.
5. Run: `rm -rf /tmp/lh-d-accept`

Im Bericht: die Zeilen aus 4.2, die Ausgaben von `bound.py` aus 5.2–5.5 und 5.7, die Dauern aus 5.4 (Dispatch
samt `refresh`) und 5.6 (`providers list`), die Zeilen aus 5.7, `n_tps` aus 5.8, die Zeile aus 6.2 und `n_cost` aus
6.3, die Ausgaben aus 7.1 und 7.2, jede Eskalation.

@call remember_decision("lean-herdr providers plan D acceptance (opencode 2.0): <probe repo, model, price_log rows per tag, <agent>.session S1 then S2 with both bound at the end of their waits, request_obs rows with tag and prediction from both sessions, n_tps of the loaded top, llm row with provider and actual cost, n_cost of the llm target, dispatch with refresh <s> s, providers list <s> s, activity ok|no_management_key>")

Die Platzhalter in spitzen Klammern durch die beobachteten Werte ersetzen, bevor der Aufruf läuft.
@phase-end
