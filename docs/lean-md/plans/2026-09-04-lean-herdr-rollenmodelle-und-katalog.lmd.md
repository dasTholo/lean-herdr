@lean-md
consumer: ai
crp: compact

@var test_cmd default="uv run pytest -q" desc="project test runner command"
@var lint_cmd default="uv run ruff check ." desc="project lint gate"
@import .lean-ctx/lean-md/plan-recipes /

# lean-herdr — Modelle aus der Config, curl raus, Katalog rein

Quelle: `docs/specs/2026-09-04-lean-herdr-rollenmodelle-und-katalog-design.md` (v1.0).
Render je Task:
`lean-md render docs/lean-md/plans/2026-09-04-lean-herdr-rollenmodelle-und-katalog.lmd.md --phase task-N`.

## Goal

Drei Dinge, in der Reihenfolge, die die Spec in §8 begründet.

**Teil B (Task 1–2):** Die eine HTTP-Stelle des Projekts ist ein `curl`-Subprozess
mit zwei temporären Dateien. Sie wird eine `urllib`-Funktion in einem neuen Modul
`openrouter.py`. Der Grund ist nicht Geschwindigkeit, sondern §1.2: `bin/herdr-llm`
läuft mit `#!/usr/bin/env python3` auf dem **System-Interpreter** bei jedem Commit
in jedem Repository dieser Maschine — dort sind `httpx` und `tomli_w` ABSENT.
Nur die stdlib trägt.

**Teil A (Task 3–5):** Welches Modell Builder und Reviewer bekommen, entscheidet
heute der Orchestrator im Lauf, nach einer Prosa-Tabelle in seinem eigenen Prompt,
in der `sonnet` hart steht. Es gibt keinen Ort, an dem `builder = X` steht.
`[roles.builder]` und `[roles.reviewer]` **gibt es längst** — sie bekommen zwei
Schlüssel dazu, `model` und `kind`. `[workspace].model` und `[workspace].kind`
ziehen nach `[roles.orchestrator]` um.

**Teil C (Task 6–9):** Ein Modellkatalog, der ein einziges deterministisches GET
ist: „billigstes Modell, das Reasoning kann und die gesetzten Schwellen erfüllt".
Er schreibt ein Overlay `models.auto.toml`, das **unter** `config.toml` liegt —
die Hand des Operators überlebt jeden Tagescheck.

## Architecture

```
lean_herdr/
  openrouter.py NEU  BASE_URL, ENDPOINT, KEY_ENV, AUTH_PATH,
                     api_key(), request()                          (Task 1)
  llm.py        ~    complete() ueber request(); _tempfile() weg;
                     runner= wird request=                          (Task 2)
                ~    file_settings() liest geschichtet               (Task 7)
  settings.py   ~    RoleSettings.model/.kind/.shares_builder_model,
                     KIND_BY_ROLE, MOVED_TO_ORCHESTRATOR,
                     model_warnings(); WorkspaceSettings nur label   (Task 3)
                +    OVERLAY_PATH, ModelsSettings, models_settings(),
                     [models] in ROOT_KEYS                           (Task 6)
                +    llm_settings_layered()                          (Task 7)
  dispatch.py   ~    main() fuellt --model/--kind aus der Config;
                     warnings-Schluessel in der Reviewer-Zeile       (Task 4)
                ~    await_task(request=), llm_settings_layered()   (Task 2, 7)
  workspace.py  ~    start_orchestrator(model=, kind=)               (Task 5)
                ~    workspace_up haengt den Tagescheck an           (Task 9)
  handlers.py   ~    handle_bootstrap reicht role.model/.kind        (Task 5)
  initcmd.py    ~    kind aus [roles.orchestrator]                   (Task 5)
                +    _check_overlay_ignored()                        (Task 9)
  catalog.py    NEU  fetch(), recommend(), write_overlay()           (Task 8)
                +    check(), build_parser(), main()                 (Task 9)
  cli.py        ~    VERBS["models"]                                 (Task 9)
  templates/config.toml ~ neue Bloecke                     (Task 3, 5, 6)

tests/test_openrouter.py NEU  api_key + request                     (Task 1)
tests/test_llm.py        ~    SpyRunner wird SpyRequest, kleiner     (Task 2)
tests/test_settings.py   ~    Rollenfelder, Umzug, Warnung           (Task 3)
                         +    [models], llm_settings_layered         (Task 6, 7)
tests/test_dispatch.py   ~    Flag schlaegt Datei, Datei fuellt Flag (Task 4)
tests/test_workspace.py  ~    model/kind einzeln durchgereicht       (Task 5)
tests/test_handlers.py   ~    der Tastendruck nimmt dieselbe Quelle  (Task 5)
tests/test_initcmd.py    ~    kind-Quelle; die .gitignore-Warnung    (Task 5, 9)
tests/test_catalog.py    NEU  fetch/recommend/write_overlay/check    (Task 8, 9)
tests/fixtures/openrouter-models.sample.json NEU                     (Task 8)
tests/test_cli.py        ~    das vierte Verb                        (Task 9)
.gitignore               ~    die eine Zeile                         (Task 9)
README.md                ~    Praezedenz + [models] + models-Verb (Task 5, 7, 9)
.lean-ctx/lean-herdr/roles/orchestrator.md ~ die Tabelle faellt      (Task 5)
```

Der Modulschnitt und seine harte Regel (Spec §2):

```
openrouter.py   <- llm.py        (complete)
                <- catalog.py    (fetch)

llm.py  IMPORTIERT  catalog.py  NIEMALS.
        Der Commit-Pfad laeuft unter /usr/bin/python3 bei jedem Commit;
        Katalog-Code hat dort nichts zu suchen. Task 8 haelt die Linie
        mit einem eigenen Test.
```

Die Praezedenzkette nach Task 7 — eine Ebene mehr, und sie liegt **unten**:

```
[llm].model:  --model  >  $LEAN_HERDR_LLM_MODEL  >  config.toml [llm].model
              >  models.auto.toml [llm].model  >  DEFAULT_MODEL
```

## Global Constraints

- **Reihenfolge zwingend:** Task 2 setzt 1 voraus (`llm.py` ruft `openrouter.request`).
  Task 4 setzt 3 voraus (`main()` liest `settings.kind`/`.model`). Task 5 setzt 3
  voraus. Task 7 setzt 6 voraus (`OVERLAY_PATH`). Task 8 setzt 1 und 6 voraus
  (`request()`, `ModelsSettings`). Task 9 setzt 8 voraus. Task 6 ist von 3
  unabhängig, steht aber danach, weil beide `settings.py` anfassen.
- **Jeder Teil ist abbrechbar.** Bricht Teil C ab, steht das Projekt trotzdem
  besser da: curl ist weg, die Modelle stehen in der Config, und es liegt keine
  ungetrackte Datei herum, die niemand ignoriert hat — deshalb sitzen die
  `.gitignore`-Zeile und die `_warnings()`-Meldung am **Ende** von Teil C und nicht
  davor. Vorgezogen wären sie eine Regel ohne Gegenstand.
- **`request()` und `complete()` werfen nie.** `None` ist jeder Fehlschlag: kein
  Key, Prompt über dem Cap, Transport gescheitert, HTTP-Fehler, unparsbarer Body,
  leerer String. Ein `raise` erreichte worktrunk als gescheitertes
  `commit.generation.command`, und das ist fatal. Dieselbe Regel gilt für
  `catalog.fetch()` und `catalog.check()`.
- **Eine ehrliche Abweichung, kein Befund im Review:** curls `max-time` war eine
  **Gesamtfrist**, `urlopen(timeout=)` ist ein **Socket-Timeout pro
  Blockier-Operation**. Ein Server, der alle 19 s ein Byte schickt, läuft bei
  `GENERATE_TIMEOUT_S = 20.0` unbegrenzt weiter. Für einen nicht-streamenden
  Einzelrequest gegen OpenRouter irrelevant; wer eine harte Gesamtfrist braucht,
  braucht einen Watchdog. Die Abweichung steht als Kommentar an der Stelle und
  wird nicht verschwiegen.
- **Das Sicherheitsargument wird stärker, nicht schwächer.** Der Zeichenfilter auf
  dem Key (`'"\\\n\r'`) bleibt, seine Begründung dreht sich: aus „darf nicht in
  eine curl-Config-Zeile" wird „ein `\n` in einem Header-Wert ist eine
  Header-Injection". `http.client` weist solche Werte selbst zurück — mit einem
  `ValueError` aus einer Funktion, deren Vertrag „never raises" lautet. Die Prüfung
  bleibt deshalb explizit und vorgelagert. Der Key steht danach nicht mehr in einer
  temporären Datei, sondern nur noch im Prozessspeicher.
- **Anker statt Zeilennummern, ausnahmslos.** Neun Tasks kürzen und verlängern
  dieselben Dateien — Task 2 nimmt allein rund 50 Zeilen aus `llm.py` —, also ist
  jede Zahl aus der Zeit vor dem Nachbartask falsch. Der Plan benutzt deshalb
  `@symbol body name=<fn>` (aufgelöst gegen den Index), `@read <pfad> mode=map`
  oder `mode=signatures` für den Überblick und `@call patch(<pfad>, <was>)` für
  jede Nicht-Symbol-Stelle — das liest zur Laufzeit `mode=anchored` und patcht über
  LINE:HASH. Wer beim Ausführen eine Zeilennummer einsetzt, baut den Defekt wieder
  ein. **`@symbol name=main` funktioniert nicht** — fünf Module dieses Pakets haben
  eine `main`, und der Index kann sie nicht trennen; dort ist `mode=signatures` der
  Anker. Auch bestehende Tests werden über ihren **Namen** benannt, nie über ihre
  Zeile.
- **Drei bewusste Abweichungen von der Spec, alle begründet:**
  1. **`catalog.fetch()` sendet keinen API-Key.** Spec §2 begründet den Umzug von
     `api_key()` damit, dass „beide Verbraucher es brauchen"; §1.4 misst dagegen,
     dass `/models` ohne Key antwortet. Gemessen schlägt begründet: `api_key()`
     zieht um, weil es OpenRouter-Wissen ist und das Modul nach dem heißt, mit dem
     es spricht — `fetch()` ruft es nicht. Ein Key-Zwang ließe eine öffentliche
     Katalogabfrage auf einer Maschine ohne Key scheitern.
  2. **`dispatch.main()` liest die Config jetzt VOR `missing_flags()`.** Sie muss
     `--model`/`--kind` erfüllen können; später gelesen würde sie einen Aufruf
     ablehnen, den die Datei beantwortet. Der Preis ist sichtbar und angenommen:
     ein kaputter Config-Wert erreicht den Aufrufer jetzt auch dann als
     `config_error:`, wenn die Kommandozeile zusätzlich einen Usage-Fehler trägt.
     Von beiden ist die unlesbare Config der größere — und die, die sonst stumm
     bliebe. `test_a_usage_error_still_wins_over_a_broken_config` schreibt heute das
     Gegenteil fest und wird in Task 4 mitgedreht.
  3. **`catalog.check()` bekommt `settings`, `efforts` und `force`**, wo Spec §5.1
     nur `(*, root, now, request)` nennt. Ohne `settings` müsste es die Config selbst
     lesen (ein zweiter Leser für eine Regel, die einen hat), ohne `efforts` könnte
     es die Prüfung aus §1.5 nicht machen, und ohne `force` gäbe es kein
     `models apply`, das §5.5 ausdrücklich unabhängig von `[models].auto` verlangt.
- **`[default]` trägt die neuen Rollenschlüssel mit.** `ALLOWED` wird aus den
  `RoleSettings`-Feldern gebaut, also sind `model`, `kind` und
  `shares_builder_model` auch unter `[default]` gültig — ein `[default].model` setzt
  damit **jede** Rolle auf einmal, den Orchestrator eingeschlossen. Das ist die
  Mechanik, die `profile` und `direction` schon haben, und sie ist gewollt; ein
  Test in Task 3 hält sie fest, damit sie nicht als Zufall gelesen wird.
- **Die Pflicht bleibt Pflicht.** `--model` und `--kind` bleiben in `dispatch`
  erfüllungs-, nicht wegfallpflichtig: ein Worker, der stillschweigend auf dem
  Default-Modell seiner Runtime baut, kostet echtes Geld, und niemand sieht es.
  Der Orchestrator behält seine Ausnahme (`model = ""` heißt „kein `--model` an
  opencode"), weil sie dort seit jeher gilt und die Keystroke-Route sie braucht.
- **Gleiches Modell für Builder und Reviewer ist erlaubt, aber sichtbar.** Eine
  **Warnung**, kein Verbot; `ok` bleibt `true`, nichts bricht.
  `[roles.reviewer].shares_builder_model = true` macht sie still.
- **`shares_builder_model` ist ein `bool` und gehört NICHT zu `_NO_BOOL`.** Hier ist
  ein `bool` der richtige Typ, kein durchgerutschter.
- **Das Overlay wird vollständig neu geschrieben, nie in-place bearbeitet**, und es
  trägt **nur `model`**, nie `prereview_model`. Die stdlib hat keinen TOML-Writer,
  und `tomli_w` ist auf `/usr/bin/python3` ABSENT — eine Datei, die wir vollständig
  selbst erzeugen, braucht keinen. Ein zweiter automatisch gesetzter Schlüssel
  höbe genau die Trennung auf, für die es `prereview_model` gibt.
- **Beide Verbraucher müssen `llm_settings_layered()` nehmen** — `llm.file_settings()`
  und `dispatch.main()`. Läse nur einer das Overlay, benutzten Commit-Generator und
  Prereview-Judge verschiedene Modelle, sobald ein Overlay existiert: genau der
  Drift, den der `THE TWO CHAINS`-Block ausschließt. Was die beiden **nicht** teilen,
  bleibt Absicht: `file_settings()` schluckt jeden Fehler (dort kostete er einen
  Commit), `dispatch.main()` lässt ihn als `config_error:` durch.
- **`dispatch.main()` liest `config.toml` weiterhin GENAU EINMAL.**
  `test_main_loads_the_config_once_for_both_modes` ist der Wächter; deshalb nimmt
  `llm_settings_layered()` die bereits gelesenen Rohdaten als zweites Argument.
- **`[models]` muss in `settings.ROOT_KEYS`.** `_check_root()` weist jeden
  unbekannten Schlüssel der obersten Ebene ab — ohne diesen einen Eintrag scheitert
  **jede** Config, die den neuen Block trägt.
- **Gleiche Strenge wie überall in `settings.py`:** unbekannter Schlüssel, falscher
  Typ, negative Schwelle → `SettingsError`, nie ein stiller Rückfall.
- **Der Tagescheck ist nie blockierend und Opt-in.** `[models].auto = false` ist der
  Default; ohne ihn holt `up` nichts und schreibt nichts. Netzfehler, HTTP-Fehler,
  unparsbare Antwort → die Datei bleibt, `up` läuft weiter, der Grund steht in
  seiner JSON-Zeile. `models check` und `models apply` sind ausdrückliche Befehle
  und laufen unabhängig von `auto`.
- **Zwei Verwerfungsregeln in `recommend()`, beide leicht zu übersehen:**
  ein Kandidat muss **beide** aufgelösten Effort-Stufen in
  `reasoning.supported_efforts` führen (§1.5: `google/gemini-3.8-flash` kann kein
  `minimal`, während `GENERATE_EFFORT = "minimal"` gesetzt ist), und ein Modell
  **ohne** `benchmarks.artificial_analysis` erfüllt eine gesetzte Index-Schwelle
  **nicht** — fehlende Evidenz ist kein Bestehen.
- **`DEFAULT_MODEL` bleibt `google/gemini-3.8-flash`.** Der Wert ist mit einer
  Messreihe belegt; ihn ohne neue Messung zu ersetzen, würfe diese Belege weg. Der
  Tagescheck darf ihn überstimmen — die Konstante zu ändern ist eine eigene
  Entscheidung.
- **Non-Goals** (Ablehnungsgrund im Review, kein Versäumnis): **kein Tool-Calling**
  in `llm.py` (verworfen mit der Messung aus §1.4) · **keine server-seitigen
  OpenRouter-Subagents** · **kein `httpx`** · **kein Wechsel von `DEFAULT_MODEL`** ·
  `templates/opencode.jsonc` wird **nicht** angefasst (opencode nimmt das Modell vom
  CLI, nicht aus `agent.<name>`) · **keine Paginierung** im Katalog (serverseitig
  sortiert, eine Seite reicht) · **kein `search=`- und kein `category=`-Parameter**
  (§1.4: ignoriert bzw. HTTP 400) · keine Übersetzungsläufe, kein Refactoring nebenbei.
- **`test_language.py` gilt unverändert:** alles außerhalb `docs/` ist Englisch —
  Code, Kommentare, Docstrings, Testnamen, Commit-Messages, `roles/*.md`, `README.md`.
- **Kein `lean_herdr/`-Modul über 800 Produktions-LOC** (Ziel 600). Produktions-LOC =
  physische Zeilen minus Leer-, Kommentar- und Docstring-Zeilen; gemessen, nie
  `wc -l`. Gemessene Ausgangslage (§1.6): `llm.py` 352, `dispatch.py` 529,
  `settings.py` 191. `llm.py` **schrumpft** in Task 2.

@phase "task-1"
## Task 1: `openrouter.py` — der Key und der eine Request

**Warum zuerst:** Teil B ist in sich abgeschlossen, berührt keine Config und schafft
die `request()`-Funktion, auf der Teil C steht. `api_key()` liegt heute in `llm.py`,
ist aber OpenRouter-Wissen und nicht Completion-Wissen; das Modul heißt nach dem, mit
dem es spricht — wie `herdr.py` und `leanctx.py`.

**Files:** Erstelle `lean_herdr/openrouter.py` und `tests/test_openrouter.py`.
`lean_herdr/llm.py` und `tests/test_llm.py` bleiben in diesem Task **unberührt** —
sie folgen in Task 2.

**Interfaces — Produces:**

- `openrouter.BASE_URL: str`, `openrouter.ENDPOINT: str`
- `openrouter.KEY_ENV: str`, `openrouter.AUTH_PATH: Path`
- `openrouter.api_key(env: Any = None, auth_path: Any = None) -> str | None`
- `openrouter.request(url: str, *, method: str = "GET", headers: dict[str, str] | None = None, body: str | None = None, timeout_s: float) -> str | None`

**Consumes:** nur stdlib — `json`, `os`, `sys`, `urllib.request`, `urllib.error`,
`pathlib.Path`, `typing.Any`. **Kein** Import aus `lean_herdr`. Das Modul ist die
Wurzel des Teilbaums und muss auf dem System-Interpreter tragen.

### Schritt 1 — die Vorlage ansehen, die umzieht

@symbol body name=api_key

`api_key()` wird **unverändert** übernommen: derselbe Rumpf, derselbe Docstring, nur
die beiden Konstanten `KEY_ENV` und `AUTH_PATH` reisen mit. Kein Verhalten ändert
sich in diesem Task.

### Schritt 2 — die Datei anlegen

Neuer Code, `lean_herdr/openrouter.py` vollständig:

    """Everything this project knows about OpenRouter: the key, and the one request.

    Two consumers, and the split is the point. `llm.py` runs on the SYSTEM
    interpreter -- worktrunk starts `bin/herdr-llm generate` as
    `commit.generation.command` in every repository on this machine, and
    that interpreter has no httpx and no tomli_w. `catalog.py` asks the same
    host for its model list. Both need the base url and the same never-raising
    error profile; only one of them needs a key.

    `api_key()` moved here out of llm.py, where it was Completion knowledge
    by accident. A module is named after what it speaks to.

    Nothing here raises. `None` is every failure there is, and each caller
    turns it into its own safe behaviour -- a fallback commit message, an
    untouched overlay. A raise would reach worktrunk as a failed generation
    command, and a failed command is fatal.
    """

    from __future__ import annotations

    import json
    import os
    import sys
    import urllib.error
    import urllib.request
    from pathlib import Path
    from typing import Any

    BASE_URL = "https://openrouter.ai/api/v1"
    ENDPOINT = f"{BASE_URL}/chat/completions"

    KEY_ENV = "OPENROUTER_API_KEY"

    #: opencode's credential store, read only when $OPENROUTER_API_KEY is
    #: absent. Shape verified: {"openrouter": {"key": ..., "type": ...}}.
    AUTH_PATH = Path.home() / ".local/share/opencode/auth.json"


    def api_key(env: Any = None, auth_path: Any = None) -> str | None:
        """`$OPENROUTER_API_KEY`, else opencode's store, else None.

        None is not an error here. Every caller answers it with a safe
        behaviour of its own -- a fallback message, a skipped pre-review --
        never with an exception. A missing key must not break a commit.
        """
        environ = os.environ if env is None else env
        key = (environ.get(KEY_ENV) or "").strip()
        if key:
            return key
        path = AUTH_PATH if auth_path is None else Path(auth_path)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        entry = data.get("openrouter") if isinstance(data, dict) else None
        stored = entry.get("key") if isinstance(entry, dict) else None
        if not isinstance(stored, str) or not stored.strip():
            return None
        return stored.strip()


    def request(
        url: str,
        *,
        method: str = "GET",
        headers: dict[str, str] | None = None,
        body: str | None = None,
        timeout_s: float,
    ) -> str | None:
        """One HTTP round trip as text, or None. Never raises.

        None means "no usable answer" for every reason there is: DNS, a
        refused connection, a socket timeout, a non-2xx status, bytes we
        cannot decode. The caller cannot tell those apart and does not need
        to -- it needs to not crash.

        The key never touches the filesystem and never touches argv: it
        arrives inside `headers` and stays in this process's memory. Its
        predecessor wrote it into a 0600 curl config file -- `ps` never saw
        it there either, but the filesystem did.

        The one behaviour that is NOT a port of curl: `max-time` was a TOTAL
        deadline, `timeout=` here is a SOCKET timeout, i.e. a deadline per
        blocking operation. A server dribbling one byte every 19 s keeps a
        20 s call alive forever. For a single non-streaming request against
        OpenRouter that is theoretical; a hard total deadline needs a
        watchdog, and no caller in this tree asks for one.
        """
        payload = None if body is None else body.encode("utf-8")
        req = urllib.request.Request(url, data=payload, method=method)
        for name, value in (headers or {}).items():
            req.add_header(name, value)
        try:
            with urllib.request.urlopen(req, timeout=timeout_s) as response:
                raw = response.read()
        except (OSError, ValueError) as exc:
            # OSError is the wide net on purpose: urllib.error.URLError
            # descends from it, HTTPError (a non-2xx status) descends from
            # URLError, and a socket timeout IS an OSError. ValueError is the
            # belt -- a malformed url, or a header value http.client refuses,
            # neither of which may leave a function whose whole contract is
            # "never raises".
            #
            # The line on stderr is the cheap cure for the failure mode the
            # spec names: a network error that vanishes into a fallback
            # message looks exactly like a missing key.
            print(f"lean-herdr: {url} did not answer: {exc}", file=sys.stderr)
            return None
        # `replace`, never strict: one byte that is not UTF-8 in an error page
        # would otherwise raise out of here as a UnicodeDecodeError -- which is
        # a ValueError, and would arrive too late to be caught above.
        return raw.decode("utf-8", errors="replace")

### Schritt 3 — die Tests

Neue Datei `tests/test_openrouter.py`. Der Netzzugriff wird über
`monkeypatch.setattr(openrouter.urllib.request, "urlopen", ...)` abgefangen — kein
Test in dieser Datei erreicht das Netz.

    """`openrouter.request` never reaches the network in here, and never raises."""

    import io
    import json
    import urllib.error

    import pytest

    from lean_herdr import openrouter


    class FakeResponse(io.BytesIO):
        """What urlopen's context manager yields: a readable with a close."""

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.close()
            return False


    def urlopen_returning(raw: bytes, recorder: dict):
        def fake(req, timeout=None):
            recorder["url"] = req.full_url
            recorder["method"] = req.get_method()
            recorder["headers"] = dict(req.header_items())
            recorder["body"] = req.data
            recorder["timeout"] = timeout
            return FakeResponse(raw)

        return fake


    def test_a_get_carries_url_method_and_timeout(monkeypatch):
        seen: dict = {}
        monkeypatch.setattr(
            openrouter.urllib.request, "urlopen", urlopen_returning(b"{}", seen)
        )
        assert openrouter.request("https://x/y", timeout_s=3.5) == "{}"
        assert seen["url"] == "https://x/y"
        assert seen["method"] == "GET"
        assert seen["body"] is None
        assert seen["timeout"] == 3.5


    def test_a_post_carries_headers_and_an_encoded_body(monkeypatch):
        seen: dict = {}
        monkeypatch.setattr(
            openrouter.urllib.request,
            "urlopen",
            urlopen_returning(json.dumps({"ok": True}).encode(), seen),
        )
        got = openrouter.request(
            openrouter.ENDPOINT,
            method="POST",
            headers={"Authorization": "Bearer k", "Content-Type": "application/json"},
            body='{"model": "m"}',
            timeout_s=20.0,
        )
        assert json.loads(got) == {"ok": True}
        assert seen["method"] == "POST"
        assert seen["body"] == b'{"model": "m"}'
        # add_header title-cases the name; the value must survive verbatim.
        assert seen["headers"]["Authorization"] == "Bearer k"


    @pytest.mark.parametrize(
        "boom",
        [
            urllib.error.URLError("no route"),
            urllib.error.HTTPError("https://x", 400, "Bad Request", {}, None),
            TimeoutError("timed out"),
            ValueError("unknown url type"),
        ],
        ids=["transport", "http-error", "timeout", "bad-url"],
    )
    def test_every_failure_is_none_and_none_of_them_raise(monkeypatch, boom):
        def fake(req, timeout=None):
            raise boom

        monkeypatch.setattr(openrouter.urllib.request, "urlopen", fake)
        assert openrouter.request("https://x", timeout_s=1.0) is None


    def test_a_body_that_is_not_utf8_is_replaced_not_raised(monkeypatch):
        monkeypatch.setattr(
            openrouter.urllib.request, "urlopen", urlopen_returning(b"caf\xe9", {})
        )
        assert openrouter.request("https://x", timeout_s=1.0) == "caf�"

Dazu ziehen die vorhandenen `api_key`-Tests aus `tests/test_llm.py` **unverändert**
hier herein, mit `llm.api_key` → `openrouter.api_key` und `llm.KEY_ENV` →
`openrouter.KEY_ENV`. Finde sie:

@call callers("api_key")

**Wichtig:** In diesem Task werden sie **kopiert**, nicht verschoben — `llm.api_key`
existiert noch und beide Kopien laufen grün. Task 2 löscht die alten.

@call tdd(test_a_get_carries_url_method_and_timeout)

### Verify & Close

@call verify(lean_herdr/openrouter.py tests/test_openrouter.py)
@call gate(lean_herdr/openrouter.py tests/test_openrouter.py)
@call commit("lean_herdr/openrouter.py tests/test_openrouter.py", "feat(openrouter): one urllib request, and the key that moved with it")
@call remember_decision("lean_herdr/openrouter.py owns BASE_URL/ENDPOINT/KEY_ENV/AUTH_PATH, api_key() and request(). request() never raises: None for DNS, refused, socket timeout, non-2xx, undecodable bytes. It imports NOTHING from lean_herdr -- it has to run on the system interpreter. urlopen's timeout is per-operation, not total; that deviation from curl's max-time is documented at the call site.")
@phase-end

@phase "task-2"
## Task 2: `llm.py` — curl raus, die Injektion wechselt

**Warum jetzt:** `request()` steht. Dieser Task ist netto ein **Abbau**: zwei
temporäre Dateien, ein `try/finally`, ein `errors="replace"`-Kommentar und der
Kunstgriff, mit dem der Test-Spy heute die curl-Config aus dem Dateisystem liest,
verschwinden alle.

@call recall_context("openrouter.request contract")

**Files:** Ändere `lean_herdr/llm.py`, `lean_herdr/dispatch.py`, `tests/test_llm.py`.

**Interfaces — Produces (geänderte Signaturen):**

- `llm.complete(prompt, *, effort, model=DEFAULT_MODEL, timeout_s=GENERATE_TIMEOUT_S, request=openrouter.request, env=None, auth_path=None) -> str | None`
- `llm.generate(prompt, *, model=None, effort=None, timeout_s=GENERATE_TIMEOUT_S, request=openrouter.request, env=None, auth_path=None, settings=None) -> str`
- `llm.prereview(order, diff, *, model=None, effort=None, timeout_s=PREREVIEW_TIMEOUT_S, request=openrouter.request, env=None, auth_path=None, settings=None) -> tuple[str, str]`
- `llm.prereview_result(order, *, branch, worktree_list, settings=None, runner=subprocess.run, **kwargs) -> dict[str, str]`
- `dispatch.await_task(..., runner=subprocess.run, request=openrouter.request, llm_cfg=None)`

**Consumes:** `openrouter.request`, `openrouter.api_key`, `openrouter.ENDPOINT`.

**Was ENTFÄLLT:** `llm._tempfile()` samt beider Aufrufe · der `try/finally` mit den
zwei `unlink(missing_ok=True)` · `errors="replace"` und der Kommentar über strikte
Dekodierung beider Pipes · der Kommentar über curls `max-time = 0` · der Import
`tempfile` · `llm.api_key`, `llm.KEY_ENV`, `llm.AUTH_PATH` (Task 1 hat sie).

**Was BLEIBT unberührt:** `MAX_PROMPT_BYTES`, `_content()`, `_unfence()`,
`fallback_message()`, `_first()`, alle Timeout-Konstanten, beide Präzedenzketten,
`DEFAULT_MODEL`, `MODEL_ENV`, `PREREVIEW_MODEL_ENV` — und `subprocess` selbst, denn
`wt_diff()` braucht es weiterhin und dort ist es richtig.

### Schritt 1 — den Ist-Zustand ansehen

@symbol body name=complete

@read lean_herdr/llm.py mode=map

Die drei Stellen: der Modul-Docstring (er sagt „over curl"), der Importblock und
`complete()`. `map` statt eines Zeilenbereichs, hier und überall sonst in diesem
Plan: neun Tasks kürzen und verlängern dieselben Dateien, und eine Zahl aus der
Zeit vor dem Nachbartask zeigt daneben.

### Schritt 2 — Docstring und Importe

@call patch("lean_herdr/llm.py", "module docstring line 1 and the import block")

Erste Docstring-Zeile neu:

    """The one HTTP call in this project: a small model, over urllib.

Und im Absatz darunter, statt des Satzes über `runner`:

    `request` is injectable throughout -- the pattern from
    `worktree.wt_switch()`, and `runner` still is where a real subprocess
    is left: `wt_diff()`. No test in this repository reaches the network.

Importe: `import tempfile` fällt weg, `from lean_herdr.openrouter import ENDPOINT,
api_key` und `from lean_herdr import openrouter` kommen dazu. Beide werden
gebraucht: `ENDPOINT` und `api_key` beim Namen im Rumpf, `openrouter.request` als
Vorgabewert der Injektion. Die Konstanten `ENDPOINT`, `KEY_ENV` und `AUTH_PATH`
werden in `llm.py` **gelöscht** — `ENDPOINT` bleibt über den Import erreichbar, die
anderen beiden haben hier keinen Leser mehr.

### Schritt 3 — `complete()` neu

Der Rumpf ab `body = json.dumps(...)` wird ersetzt. Neuer Code:

    def complete(
        prompt: str,
        *,
        effort: str,
        model: str = DEFAULT_MODEL,
        timeout_s: float = GENERATE_TIMEOUT_S,
        request: Any = openrouter.request,
        env: Any = None,
        auth_path: Any = None,
    ) -> str | None:
        """One completion, or None. Never raises, never blocks forever.

        None means "no usable answer" for every reason there is: no key, a
        prompt over the cap, the transport failing, an HTTP error, a body we
        cannot parse, an empty string. The callers turn that into their own
        safe behaviour. A raise here would reach worktrunk as a failed
        generation command, and a failed command is fatal (spec 2.3).

        The key never reaches `argv` and never reaches the filesystem. It
        goes into an Authorization header inside this process and nowhere
        else -- `ps` could not see it before either, but a temporary file
        could be read.
        """
        environ = os.environ if env is None else env
        if len(prompt.encode("utf-8")) > MAX_PROMPT_BYTES:
            return None
        key = api_key(environ, auth_path)
        # NOTE: this function resolves NOTHING but the key. Model and effort
        # arrive decided -- `_first()` at the call site is the one precedence
        # rule, and a second chain here would drift from it (M3).
        #
        # A key with a newline or a carriage return in it is a header
        # INJECTION, not a formatting problem. `http.client` refuses such a
        # value itself -- but with a ValueError, out of a function whose whole
        # contract is "never raises". The quote and the backslash stay in the
        # set for the same reason they were there under curl: no real
        # OpenRouter key looks like this, and a header we assembled wrong is
        # worse than no call at all.
        if not key or any(char in key for char in '"\\\n\r'):
            return None
        answer = request(
            ENDPOINT,
            method="POST",
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
            },
            body=json.dumps(
                {
                    "model": model,
                    "messages": [{"role": "user", "content": prompt}],
                    "reasoning": {"effort": effort},
                }
            ),
            timeout_s=timeout_s,
        )
        if answer is None:
            return None
        return _content(answer)

### Schritt 4 — die drei Aufrufer durchreichen

In `generate()`: `runner: Any = subprocess.run` wird `request: Any =
openrouter.request`, und `runner=runner` im `complete(...)`-Aufruf wird
`request=request`.

In `prereview()`: dieselbe zwei Änderungen.

In `prereview_result()`: `runner` **bleibt** — es geht an `wt_diff(path,
runner=runner)`. Die Zeile

    ruling, note = prereview(
        order, diff, runner=runner, settings=settings, **kwargs
    )

verliert ihr `runner=runner`:

    # `runner` stops here: it belongs to `wt_diff` above, and the model call
    # takes `request` instead -- which arrives through **kwargs when a caller
    # injects one.
    ruling, note = prereview(order, diff, settings=settings, **kwargs)

In `dispatch.await_task()` kommt ein Parameter dazu, direkt neben `runner`:

    #: The HTTP injection for the pre-review's model call. `runner` above
    #: still drives `wt step diff`; without this second seam a
    #: `--prereview` test would reach the real network.
    request: Any = openrouter.request,

und der `llm.prereview_result(...)`-Aufruf bekommt `request=request` neben
`runner=runner`. `dispatch.py` importiert dafür `from lean_herdr import openrouter`.

### Schritt 5 — der Spy wird einfacher

`tests/test_llm.py`, Modul-Docstring und `SpyRunner`:

@symbol body name=SpyRunner

**`SpyRunner` wird NICHT umbenannt — `SpyRequest` tritt daneben.** Der Spy bedient
heute zwei Rollen, und nur eine davon zieht um: den Modellaufruf (verschwindet) und
`wt_diff`, das weiterhin ein echtes `subprocess.run` fährt — drei Tests reichen ihn
genau dafür: `test_a_failing_wt_diff_is_none`, `test_wt_diff_carries_its_own_timeout`
und `test_a_decode_error_the_replacement_missed_is_skipped_not_a_crash`. Ein Rename
bräche sie, und die neue Signatur `(url, *, method, headers, body, timeout_s)` kann
einen `subprocess.run`-Aufruf gar nicht annehmen.

Also: `SpyRunner` bleibt, um `wt_diff` herum, und schrumpft auf das, was dieser
Zweck braucht (`calls`, `timeouts`, `raises`, `returncode` — der `--config`-Block in
seinem `__call__` fällt weg, weil ihn niemand mehr füttert). `SpyRequest` kommt neu
dazu. Der Kunstgriff „liest die curl-Config, während curl liefe, weil das der
einzige Moment ist, in dem die Datei noch existiert" entfällt vollständig — der Spy
sieht Header und Body direkt als Argumente. Neuer Code, neben `SpyRunner`:

    """The one network call in this tree -- and not one test reaches it.

    `request` is injected for the model call; the spy sees the header and the
    body as ARGUMENTS. Its predecessor had to read a curl config file off the
    disk while curl would have been running, which was the only moment that
    file still existed.

    `SpyRunner` below it stays, and it is not a leftover: `wt_diff()` still
    runs a real subprocess, so it still needs a `subprocess.run` double. Two
    seams, two doubles -- that is the shape of the module now.
    """

    class SpyRequest:
        """Replaces openrouter.request and records what it was handed.

        Everything the old SpyRunner could only learn from a temp file --
        that the key is in the header and not in argv, that the body is the
        payload we built -- is a plain argument here.
        """

        def __init__(self, reply=None, raises=None):
            self.urls: list[str] = []
            self.methods: list[str] = []
            self.headers: list[dict] = []
            self.bodies: list[str | None] = []
            self.timeouts: list[float] = []
            self.reply = reply
            self.raises = raises

        def __call__(self, url, *, method="GET", headers=None, body=None, timeout_s):
            self.urls.append(url)
            self.methods.append(method)
            self.headers.append(dict(headers or {}))
            self.bodies.append(body)
            self.timeouts.append(timeout_s)
            if self.raises is not None:
                raise self.raises
            return None if self.reply is None else json.dumps(self.reply)

Die Testabsichten bleiben, die Namen ändern sich an zwei Stellen. Finde die zwei
`@pytest.mark.parametrize`-Blöcke, deren `ids=` die Zeichenkette `curl` führen —
**nicht** über eine Zeilennummer: `SpyRunner` oben in dieser Datei ist zu diesem
Zeitpunkt schon ersetzt, und jede Zahl von vorher zeigt daneben.

@call patch("tests/test_llm.py", 'the two parametrize blocks whose ids carry "curl-failed" and "no-curl"')

Die ids `"curl-failed"` und `"no-curl"` behalten ihre Absicht und wechseln den
Namen: „Transport gescheitert" heißt jetzt `"transport-failed"` und wird durch
`SpyRequest(reply=None)` ausgedrückt (die Funktion gibt `None` zurück, so wie
`request()` es bei jedem Fehlschlag tut); „Client nicht vorhanden" gibt es nicht
mehr — an seine Stelle tritt `"url-error"` mit
`SpyRequest(raises=urllib.error.URLError("no route"))`, das prüft, dass `complete()`
auch eine **durchgereichte** Ausnahme nicht nach außen lässt.

**Sechs Tests hängen an der curl-Datei und überleben nicht unverändert.** Sie sind
namentlich genannt, weil `SpyRequest` weder `.calls` noch `.config_texts` noch
`.config_modes` hat und ein Implementer sonst sechsmal rät, ob löschen oder
umschreiben richtig ist:

| Test | heute | danach |
|---|---|---|
| `test_the_config_file_is_0600_and_gone_afterwards` | `spy.config_modes == [0o600]`, beide Dateien weg | **löschen** — es gibt keine Datei mehr, deren Modus oder Verschwinden man prüfen könnte. Die Zusage, die sie trug, steht jetzt im `complete()`-Docstring und wird von der Zeile darunter geprüft |
| `test_the_key_never_reaches_argv` | Key nicht in `spy.calls` | **umschreiben**: der Key steht in `spy.headers[0]["Authorization"]` und **nicht** in `spy.urls[0]` — dieselbe Absicht, an der Naht, die es jetzt gibt |
| `test_a_sub_second_timeout_survives_into_curls_config` | `"max-time = 0.5\n" in spy.config_texts[0]` | **umschreiben** auf `spy.timeouts == [0.5]`, und umbenennen (`..._survives_into_the_request`) |
| `test_generate_without_a_key_never_calls_curl` | `spy.calls == []` | **umschreiben** auf `spy.urls == []`, umbenennen (`..._never_calls_the_endpoint`) |
| `test_a_key_that_would_break_the_config_line_is_refused` | Zeichenfilter | **bleibt**, umbenannt: `test_a_key_that_would_inject_a_header_is_refused`. Die Prüfung ist dieselbe, ihre Begründung ist neu (§4.3) |
| `test_the_model_call_is_made_with_a_lenient_decode` | `DecodingRunner` auf `complete()` | **löschen** — die Eigenschaft sitzt jetzt eine Schicht tiefer und wird von `test_a_body_that_is_not_utf8_is_replaced_not_raised` in `tests/test_openrouter.py` geprüft |

`DecodingRunner` selbst **bleibt**: `test_the_diff_is_fetched_with_a_lenient_decode`
benutzt ihn für `wt_diff`, und dort ist `errors="replace"` auf einem echten
Subprozess weiterhin die richtige Frage. Nur der zweite seiner beiden Aufrufer geht.

`test_the_real_chain_answers_at_all` bleibt der einzige Test, der das Netz berührt,
und bleibt aus CI ausgeschlossen. Er wechselt nur die Injektion — er reicht gar
keine, er nimmt den echten Default.

Die aus `test_llm.py` nach `test_openrouter.py` kopierten `api_key`-Tests werden
hier jetzt **gelöscht** (Task 1 hat sie dort angelegt).

@call tdd(test_the_key_travels_in_a_header_and_never_in_a_file)

### Verify & Close

@call verify(lean_herdr/llm.py lean_herdr/dispatch.py tests/test_llm.py)
@call review_change()
@call gate(lean_herdr/llm.py lean_herdr/dispatch.py tests/test_llm.py)
@call commit("lean_herdr/llm.py lean_herdr/dispatch.py tests/test_llm.py", "refactor(llm): the model call over urllib, and two temp files fewer")
@call remember_decision("llm.complete/generate/prereview take `request=`, not `runner=`. prereview_result and dispatch.await_task keep `runner=` for wt_diff AND take `request=` for the model call -- both seams are needed or a --prereview test hits the real network. llm.api_key/KEY_ENV/AUTH_PATH are gone; they live in openrouter.py.")
@phase-end

@phase "task-3"
## Task 3: `settings.py` — Rollen bekommen `model` und `kind`

**Warum jetzt:** Teil A beginnt. Die kleinstmögliche Änderung: `[roles.builder]` und
`[roles.reviewer]` sind vorhandene Tabellen, die zwei Schlüssel dazubekommen. Es
entsteht keine neue Struktur, und wer die Datei heute liest, findet die neuen Zeilen
dort, wo er sie erwartet.

**Files:** Ändere `lean_herdr/settings.py`, `lean_herdr/templates/config.toml`,
`.lean-ctx/lean-herdr/config.toml`, `tests/test_settings.py`.

**Interfaces — Produces:**

- `RoleSettings.model: str = ""`, `RoleSettings.kind: str = ""`,
  `RoleSettings.shares_builder_model: bool = False`
- `settings.KIND_BY_ROLE: dict[str, str]`
- `settings.MOVED_TO_ORCHESTRATOR: tuple[str, ...]`
- `settings.model_warnings(data: dict[str, Any] | None = None) -> list[str]`
- `WorkspaceSettings` trägt nur noch `label: str = "{repo}"`

**Consumes:** `KINDS`, `_TYPES`, `_NO_BOOL`, `ALLOWED`, `_validate()`,
`_check_root()`, `settings_for()`, `workspace_settings()`.

### Schritt 1 — die drei Stellen ansehen, die wachsen

@read lean_herdr/settings.py mode=map

@symbol body name=workspace_settings

### Schritt 2 — `RoleSettings` und seine Tabellen

@call patch("lean_herdr/settings.py", "RoleSettings, _TYPES, KIND_BY_ROLE")

Neben `PROFILE_BY_ROLE` tritt:

    #: The orchestrator's built-in runtime, so the keystroke route
    #: (handlers.handle_bootstrap) keeps behaving exactly as it does today
    #: without reading a thing. Workers have NO built-in kind: they say it,
    #: by flag or by config, or `dispatch` refuses -- a worker started on the
    #: wrong runtime resolves a role prompt that is not written for it.
    KIND_BY_ROLE = {"orchestrator": "opencode"}

`RoleSettings` bekommt drei Felder ans Ende:

        #: "" is "not set", the same spelling LlmSettings uses, so a caller
        #: can fall through with a plain `or`. `None` would need a second
        #: spelling for one state and a second check at every level.
        model: str = ""
        kind: str = ""
        #: Only [roles.reviewer] has a reader for this one, and that is the
        #: same price `direction` already pays under [roles.orchestrator]:
        #: ALLOWED is built from these fields, so every key is legal under
        #: every role. Setting it elsewhere changes nothing -- it does not
        #: quietly change something else either.
        shares_builder_model: bool = False

`_TYPES` wächst um `"model": str, "kind": str, "shares_builder_model": bool`.
`_NO_BOOL` bleibt **unverändert**: `model` und `kind` sind `str`, an denen ein `bool`
schon an `isinstance` scheitert, und bei `shares_builder_model` ist der `bool` der
richtige Typ.

`_validate()` bekommt eine Prüfung:

        if values.kind and values.kind not in KINDS:
            raise SettingsError(
                f"{role}: kind={values.kind!r}, allowed: {list(KINDS)}"
            )

`settings_for()` setzt den eingebauten `kind` mit:

        values = RoleSettings(
            profile=PROFILE_BY_ROLE.get(role, DEFAULT_PROFILE),
            kind=KIND_BY_ROLE.get(role, ""),
        )

### Schritt 3 — `WorkspaceSettings` schrumpft, und der Umzug bekommt eine Adresse

`WorkspaceSettings` verliert `kind` und `model`; der Docstring verliert die beiden
Absätze, die sie begründeten, und bekommt einen, der den Umzug festhält:

    @dataclass(frozen=True)
    class WorkspaceSettings:
        """`[workspace]` -- what `lean-herdr workspace up` needs to start.

        One key, and that is the whole table now: `kind` and `model` moved to
        `[roles.orchestrator]`, where the other two things
        `start_orchestrator` reads already live (`profile`,
        `ready_timeout_s`). Splitting one pane's settings across two tables
        was the accident; the label is a caption for the workspace, not for
        the agent, and stays.

        What is NOT here: `direction`, `ratio` and `focus`. The orchestrator
        pane takes `pane_split`'s own defaults. That is what the keystroke
        does today and the one path both callers share; naming it here keeps
        it a decision rather than an oversight, in a module whose whole
        purpose is that a wrong file never stays silent.
        """

        label: str = "{repo}"

Über `workspace_settings()`:

    #: Keys that USED to live under `[workspace]`. The generic complaint --
    #: "unknown keys ['model']; allowed: ['label']" -- is true and useless:
    #: it sends the reader hunting for a typo instead of to the new home.
    #: This is the sort of message this module writes anyway; whoever writes
    #: `direction = "links"` and silently gets `right` will hunt the bug in
    #: the wrong place.
    MOVED_TO_ORCHESTRATOR = ("model", "kind")

und im Rumpf von `workspace_settings()`, **vor** der `unknown`-Prüfung:

        moved = [key for key in MOVED_TO_ORCHESTRATOR if key in block]
        if moved:
            raise SettingsError(
                "; ".join(
                    f"workspace.{key} has moved to [roles.orchestrator].{key}"
                    for key in moved
                )
            )

Die `kind`-Validierung am Ende von `workspace_settings()` (`if values.kind not in
KINDS`) fällt weg — sie steht jetzt in `_validate()`.

### Schritt 4 — die Warnung, die zwei Verbraucher teilen

Neuer Code, unter `settings_for()`:

    def model_warnings(data: dict[str, Any] | None = None) -> list[str]:
        """What a config earns without being wrong. A list, empty is normal.

        The reviewer's value is that it is a DIFFERENT model -- different
        blind spots. That sentence used to stand in the orchestrator's role
        prompt, where it governed a choice the orchestrator made in the run.
        Once the config decides, the prompt cannot enforce it any more, so it
        becomes a warning here -- and a warning, never a refusal: two workers
        on one model is a legitimate thing to want, it just must not happen
        by accident.

        Raises whatever `settings_for()` raises. Both callers read the file
        once and validated already; a second, quieter error path here would
        be a second rule for one thing (M3).
        """
        builder = settings_for("builder", data)
        reviewer = settings_for("reviewer", data)
        if (
            not builder.model
            or builder.model != reviewer.model
            or reviewer.shares_builder_model
        ):
            return []
        return [
            f"builder and reviewer both run on {builder.model!r} -- the "
            "reviewer earns its keep by having different blind spots. Set "
            "[roles.reviewer].shares_builder_model = true if this is meant."
        ]

### Schritt 5 — das Template

`lean_herdr/templates/config.toml`, in der Form, die die Datei schon hat. Der
`[default]`-Block bleibt unverändert; die drei Rollenblöcke und `[workspace]` werden:

    # [roles.orchestrator]
    # profile = "minimal"
    # kind  = "opencode"   # claude | opencode -- built-in for THIS role only
    # model = ""           # empty: no --model at all

    # [roles.builder]
    # direction = "down"
    # kind  = "claude"     # workers have no built-in kind -- say it here or
    # model = "sonnet"     # pass --kind/--model on every dispatch

    # [roles.reviewer]
    # ratio = 0.3
    # kind  = "opencode"
    # model = ""           # a DIFFERENT model than the builder: different
    #                      # blind spots is the whole point of the second pass
    # shares_builder_model = false   # true: same model as the builder, meant

und der `[workspace]`-Block am Ende:

    # [workspace] describes the pane `lean-herdr workspace up` opens for the
    # orchestrator. `kind` and `model` moved to [roles.orchestrator].

    # [workspace]
    # label = "{repo}"     # herdr workspace label; {repo} = directory name, optional

`tests/test_templates.py` hält dieses Template byte-identisch gegen die Kopie in
`.lean-ctx/lean-herdr/config.toml` — **beide** Dateien müssen denselben neuen Text
tragen.

### Schritt 6 — die Tests

`tests/test_settings.py` bekommt:

- `model`/`kind` unter `[roles.builder]` kommen an; `kind = "gpt"` ist ein
  `SettingsError`, der `KINDS` nennt.
- `settings_for("orchestrator").kind == "opencode"` ohne jede Datei;
  `settings_for("builder").kind == ""`.
- `[workspace] model = "x"` und `kind = "claude"` erzeugen je einen `SettingsError`,
  dessen Text `[roles.orchestrator]` nennt; beide zusammen nennen beide.
- `[workspace] label = "x"` funktioniert weiter.
- `[default] model = "x"` erreicht **jede** Rolle — Builder, Reviewer und
  Orchestrator. Das ist die Mechanik von `ALLOWED`, und der Test hält sie fest,
  damit niemand sie später für einen Unfall hält.
- `model_warnings` als Tabelle über die drei Zeilen aus Spec §3.2: verschieden →
  `[]`; gleich und nicht bestätigt → genau eine Zeile, die den Slug nennt; gleich
  und `shares_builder_model = true` → `[]`. Dazu die vierte Zeile, die die Tabelle
  nicht nennt und die leicht durchrutscht: **beide leer** → `[]` (kein gesetztes
  Modell ist kein geteiltes Modell).

@call tdd(test_workspace_model_names_its_new_home)
@call tdd(test_two_roles_on_one_model_warn_unless_confirmed)

### Verify & Close

@call verify(lean_herdr/settings.py lean_herdr/templates/config.toml tests/test_settings.py)
@call gate(lean_herdr/settings.py lean_herdr/templates/config.toml .lean-ctx/lean-herdr/config.toml tests/test_settings.py)
@call commit("lean_herdr/settings.py lean_herdr/templates/config.toml .lean-ctx/lean-herdr/config.toml tests/test_settings.py", "feat(settings): a model and a kind per role, and one address for the two that moved")
@call remember_decision("RoleSettings now carries model/kind/shares_builder_model; KIND_BY_ROLE gives ONLY the orchestrator a built-in kind (opencode). WorkspaceSettings is label alone -- [workspace].model/.kind raise a SettingsError naming [roles.orchestrator]. settings.model_warnings(data) is the ONE producer of the shared-model warning; dispatch and initcmd both read it.")
@phase-end

@phase "task-4"
## Task 4: `dispatch.py` — die Config erfüllt die Pflichtflags

**Warum jetzt:** Task 3 hat die Schlüssel; hier bekommen sie ihren Leser.
`missing_flags()` mit cc=45 bleibt **unangetastet** — gefüllt wird davor.

@call recall_context("RoleSettings model kind KIND_BY_ROLE")

**Files:** Ändere `lean_herdr/dispatch.py`, `tests/test_dispatch.py`.

**Interfaces — Produces:** keine neue Funktion. `dispatch main()` erhält die
Präzedenz und den additiven `warnings`-Schlüssel.

**Consumes:** `settings.settings_for`, `settings.model_warnings`,
`dispatch.LOG_COMMANDS`, `dispatch.missing_flags`.

### Schritt 1 — die Reihenfolge in `main()`, wie sie heute ist

@read lean_herdr/dispatch.py mode=signatures

Heute läuft `missing_flags()` **vor** dem Config-Lesen. Das kehrt sich um, und das
ist die eine sichtbare Nebenwirkung dieses Tasks (siehe Global Constraints).

Der Anker ist `signatures` und keine Zeilennummer: Task 2 hat `await_task()` weiter
oben in derselben Datei um einen Parameter erweitert, also stimmt jede Zahl aus der
Zeit davor nicht mehr. `@symbol name=main` geht hier ebenfalls **nicht** — `main`
heißen fünf Funktionen in diesem Paket, und der Index kann sie nicht auseinander
halten. `signatures` nennt die aktuellen Zeilen, Schritt 2 holt die Anker.

### Schritt 2 — auffüllen, dann prüfen

@call patch("lean_herdr/dispatch.py", "main(): the block from parse_args to missing_flags")

Der Kopf von `main()` wird:

        args = build_parser().parse_args(argv)
        # Read once, hand to both modes: the wait mode has to ring the agent
        # the build mode started, and the name comes from here. SETTINGS_PATH
        # is RELATIVE -- anchored on anything but the canonical root the file
        # would silently not be found as soon as `lean-herdr dispatch` runs
        # from a subdirectory or a worktree.
        #
        # BEFORE missing_flags(), and that is new: the file can now SATISFY
        # --model and --kind, so reading it afterwards would reject a call the
        # config answers. The price is real and accepted: a broken config value
        # now reaches the caller as `config_error:` even when the command line
        # ALSO has a usage error. Of the two that is the bigger one, and the
        # one that would otherwise stay silent.
        root = canonical_root()
        raw = read_settings(root / SETTINGS_PATH)
        settings = settings_for(args.command, raw)
        # Validated HERE, in the one consumer that has a reader for the
        # complaint: a SettingsError from this line leaves main() as
        # `config_error: <reason>` on stdout. llm.file_settings() deliberately
        # swallows the same error -- there it would cost a commit -- so without
        # this call a typo in `[llm]` would be silent everywhere.
        llm_cfg = llm_settings(raw)
        if args.command not in LOG_COMMANDS:
            # Precedence, at ONE place, and only for the role modes:
            #   kind:  --kind  > [roles.<role>].kind  -> else missing_flags()
            #   model: --model > [roles.<role>].model -> else missing_flags()
            # `order`/`answer`/`cancel`/`remember` are left out on purpose:
            # they REFUSE --kind and --model as stray flags, and a
            # `[default].kind` would otherwise turn every one of them into a
            # usage error nobody typed.
            args.kind = args.kind or settings.kind or None
            if not args.waiting:
                # Build mode only. Under --await a --model is itself a stray
                # flag, so filling it from the file would break a valid wait
                # call -- with a value the wait mode never even reads.
                args.model = args.model or settings.model or None
        missing = missing_flags(args)
        if missing:
            result = {"ok": False, "error": f"usage_error: {missing}"}
        else:
            sender = args.from_agent or ORCHESTRATOR_AGENT
            if args.command == "order":
                ...

Die Zeilen `root = canonical_root()` … `llm_cfg = llm_settings(raw)` und `sender =
…` verschwinden aus dem `else`-Zweig; alles darunter bleibt Zeile für Zeile, wie es
ist. `dispatch()` selbst löst weiterhin **nichts** auf: es bekommt einen
`DispatchRequest` mit fertig entschiedenen Werten — dasselbe Prinzip, das
`complete()` trägt.

### Schritt 3 — die Warnung reist mit der Reviewer-Zeile

Im `else`-Zweig, direkt nach dem `result = dispatch(...)`-Aufruf:

            else:
                result = dispatch(
                    DispatchRequest(
                        role=args.command,
                        kind=args.kind,
                        model=args.model,
                        role_file=args.role_file,
                        worktree=args.worktree,
                        profile=args.profile,
                    ),
                    herdr=Herdr(),
                    root=root,
                    cwd=root,
                    settings=settings,
                )
                # Additive, and only where a reader exists: the orchestrator
                # reads the reviewer's dispatch line, so that is where a
                # warning about the reviewer's model gets seen. `ok` is
                # untouched -- a shared model is a warning, never a refusal.
                notes = model_warnings(raw) if args.command == "reviewer" else []
                if notes:
                    result = {**result, "warnings": notes}

### Schritt 4 — die Tests

`tests/test_dispatch.py` bekommt:

- `--model` schlägt `[roles.builder].model` (Flag gewinnt).
- Fehlt `--model`, füllt `[roles.builder].model` es auf, und `dispatch()` sieht den
  Wert im `DispatchRequest`.
- Dasselbe Paar für `--kind`.
- Beides leer, in Flag und Datei → unverändert
  `usage_error: build mode needs --model`.
- `--await` mit `[roles.builder].model` gesetzt bleibt **gültig** — der Wert wird
  dort nicht eingesetzt. Das ist der Test, der die Ausnahme aus Schritt 2 festhält.
- `order` mit `[default].kind = "claude"` in der Datei bleibt **gültig** — der
  zweite Test für dieselbe Ausnahme, auf der anderen Seite.
- Ein `reviewer`-Build mit gleichem Modell wie der Builder trägt genau einen
  `warnings`-Eintrag; `ok` bleibt, was es war. Ein `builder`-Build derselben Config
  trägt **keinen** — dort liest ihn niemand.
- `test_main_loads_the_config_once_for_both_modes` muss unverändert grün bleiben.
  Finde ihn und lies, was er zählt:

@call callers("read_settings")

**Ein bestehender Test pinnt die GEGENTEILIGE Invariante und muss mitgedreht
werden** — er ist kein Kollateralschaden, sondern die Stelle, an der die
Entscheidung aus Schritt 2 festgeschrieben ist:

`tests/test_dispatch.py::test_a_usage_error_still_wins_over_a_broken_config`
sagt heute in seinem eigenen Docstring: *„Ordering must not shift: missing flags
are validated BEFORE the config is even loaded, so a broken config never masks a
usage error."* Nach diesem Task gilt das Gegenteil, und zwar bewusst. Der Test
wird umgeschrieben, nicht gelöscht:

    def test_a_broken_config_wins_over_a_usage_error(monkeypatch, tmp_path, capsys):
        """Ordering DID shift, and this test is where that is written down.

        The config is read before missing_flags() now, because it can satisfy
        --model and --kind; reading it later would reject a call the file
        answers. So a config this process cannot read reaches the caller even
        when the command line is also wrong. That is the bigger of the two
        complaints, and the only one that would otherwise be silent -- the
        usage error is still there the next time the operator types it.
        """
        root = tmp_path / "repo"
        _write_config(root, '[default]\ndirection = "links"\n')
        monkeypatch.setattr(
            "lean_herdr.dispatch.canonical_root", lambda *a, **kw: root
        )

        code = main(["builder", "--kind", "claude"])  # also missing --model

        assert code == 0
        result = json.loads(capsys.readouterr().out.strip())
        assert result["ok"] is False
        assert result["error"].startswith("config_error:"), result["error"]

Die beiden Ausnahmen aus Schritt 2 sind die Stelle, an der ein Implementer am
ehesten das Falsche baut — sie bekommen Code, nicht nur eine Absicht. Sie folgen
dem Muster, das die `main()`-Tests dieser Datei schon haben (`_write_config` mit
Unterstrich, ein gepatchtes `canonical_root`, `capsys`); **`run_dispatch` ist hier
der falsche Helfer**, der fährt `dispatch()` und nicht `main()`, und die Präzedenz
sitzt in `main()`:

    BUILDER_CONFIG = '[roles.builder]\nkind = "claude"\nmodel = "sonnet"\n'


    def _line(argv, root, monkeypatch, capsys):
        """main(argv) against a config at `root` -- the one JSON line, parsed."""
        monkeypatch.setattr(
            "lean_herdr.dispatch.canonical_root", lambda *a, **kw: root
        )
        assert main(argv) == 0
        return json.loads(capsys.readouterr().out.strip())


    def test_await_does_not_take_a_model_from_the_file(monkeypatch, tmp_path, capsys):
        """`--model` is a STRAY flag under --await, so the file must not set it.

        Filling it would turn a valid wait call into
        `usage_error: --await does not take --model` -- with a value the wait
        mode never reads in the first place.
        """
        root = tmp_path / "repo"
        _write_config(root, BUILDER_CONFIG)

        got = _line(
            ["builder", "--await", "--task-id", "o-1"], root, monkeypatch, capsys
        )

        assert "usage_error" not in str(got.get("error", "")), got


    def test_a_log_command_takes_no_kind_from_the_file(monkeypatch, tmp_path, capsys):
        """`order` refuses --kind as stray, so [default].kind must not reach it.

        Without the LOG_COMMANDS guard a single `[default] kind = "claude"`
        would break every `order`, `answer`, `cancel` and `remember` call in
        the project -- with a flag nobody typed.
        """
        root = tmp_path / "repo"
        _write_config(root, '[default]\nkind = "claude"\n')

        got = _line(
            ["order", "--to", "builder", "--message", "do it"],
            root, monkeypatch, capsys,
        )

        assert "does not take --kind" not in str(got.get("error", "")), got

@call tdd(test_the_config_fills_a_missing_model_flag)
@call tdd(test_await_does_not_take_a_model_from_the_file)
@call tdd(test_a_log_command_takes_no_kind_from_the_file)

### Verify & Close

@call verify(lean_herdr/dispatch.py tests/test_dispatch.py)
@call review_change()
@call gate(lean_herdr/dispatch.py tests/test_dispatch.py)
@call commit("lean_herdr/dispatch.py tests/test_dispatch.py", "feat(dispatch): let the config satisfy --model and --kind, and warn on one model for two roles")
@call remember_decision("dispatch.main() reads the config BEFORE missing_flags() so the file can satisfy --model/--kind. Filling happens ONLY for role modes, and --model ONLY in build mode: log commands and --await both refuse those flags as stray. The shared-model warning rides an additive `warnings` key on the REVIEWER's build line, where the orchestrator reads it; `ok` is never touched.")
@phase-end

@phase "task-5"
## Task 5: die drei Aufrufer, der Rollenprompt und das README

**Warum jetzt:** Teil A schließt. `[workspace].kind` hat nach Task 3 keinen Leser
mehr — bis dieser Task ihn umhängt, ist `workspace up` in einem Projekt mit
`[workspace] kind = …` ein `config_error`. Die drei Aufrufer wandern deshalb
zusammen, nicht einzeln.

@call recall_context("KIND_BY_ROLE and the moved workspace keys")

**Files:** Ändere `lean_herdr/workspace.py`, `lean_herdr/handlers.py`,
`lean_herdr/initcmd.py`, `.lean-ctx/lean-herdr/roles/orchestrator.md`,
`lean_herdr/templates/roles/orchestrator.md`, `README.md`,
`tests/test_workspace.py`, `tests/test_handlers.py`, `tests/test_initcmd.py`.

**Interfaces — Produces:**

- `workspace.start_orchestrator(*, herdr, root, settings, profile, model, kind, workspace_id, ready_timeout_s, retry_on_hang=True, waiter=wait_for_agent_id) -> dict[str, Any]`
- `initcmd._warnings(root: Path, *, data: dict[str, Any], runner: Any = subprocess.run) -> list[str]`

**Consumes:** `settings.settings_for`, `settings.workspace_settings`,
`settings.model_warnings`, `workspace.missing_agent_config`.

### Schritt 1 — die Signatur und die vier Stellen, die `settings.kind`/`.model` lesen

@symbol body name=start_orchestrator

@call callers("start_orchestrator")

### Schritt 2 — `start_orchestrator` bekommt beide einzeln

`model` und `kind` werden **einzeln** durchgereicht, so wie heute schon `profile`
und `ready_timeout_s` aus `[roles.orchestrator]` kommen. Die Signatur zeigt dann,
was die Funktion wirklich braucht; `settings: WorkspaceSettings` bleibt für `label`.

@call patch("lean_herdr/workspace.py", "start_orchestrator signature and its three uses of settings.kind/.model")

Neue Signatur und Docstring-Zusatz:

    def start_orchestrator(
        *,
        herdr: Herdr,
        root: Path,
        settings: WorkspaceSettings,
        profile: str,
        model: str,
        kind: str,
        workspace_id: str | None,
        ready_timeout_s: float,
        retry_on_hang: bool = True,
        waiter: Callable[..., str | None] = wait_for_agent_id,
    ) -> dict[str, Any]:
        """Start the orchestrator. Never raises; the result carries `ok`.

        `model` and `kind` arrive one by one, like `profile` and
        `ready_timeout_s` before them and out of the same table --
        `[roles.orchestrator]`. `settings` is down to the one thing that is
        about the WORKSPACE and not about the agent: its label.

        `workspace_id=None` means "find the workspace for `root`, or create
        one" -- the `up` path. A given id means "use exactly this one and
        create nothing" -- the keystroke path.

        `retry_on_hang=False` takes the second attempt away: a hang is then
        reported at once instead of being sat out. That is the keystroke's path
        -- `handle_bootstrap` runs inside Herdr's handler process, which is the
        wrong place to block (handlers.KEYSTROKE_READY_TIMEOUT_S), and the cold
        start is a deliberately accepted false alarm there. It costs that path
        nothing: the aborted first attempt warms the project anyway, so the next
        press is the one that carries.
        """

Drei Stellen im Rumpf wechseln die Quelle, sonst nichts:

- `problem = missing_agent_config(root, settings.kind)` → `missing_agent_config(root, kind)`
- `if settings.model:` → `if model:` und `["--model", settings.model, *agent_args]` → `["--model", model, *agent_args]`
- `start_agent(..., kind=settings.kind, ...)` → `kind=kind`

Der Kommentar über `agent_args` bleibt, wie er ist — er begründet, warum hier
`dispatch.agent_args()` **nicht** benutzt wird, und das gilt unverändert.

### Schritt 3 — die drei Aufrufer

`workspace.workspace_up()`, im `return start_orchestrator(...)`:

        return start_orchestrator(
            herdr=herdr if herdr is not None else Herdr(),
            root=base,
            settings=workspace_settings(data),
            profile=role.profile,
            model=role.model,
            kind=role.kind,
            workspace_id=None,
            ready_timeout_s=role.ready_timeout_s,
        )

`handlers.handle_bootstrap()` bekommt dieselben zwei Zeilen an derselben Stelle
(`model=role.model, kind=role.kind`), alles andere dort bleibt unverändert —
`retry_on_hang=False` und der Kommentar darüber eingeschlossen. Der Tastendruck
liest damit dieselbe Quelle wie `up`; ohne Config liefert `settings_for` die
eingebauten Vorgaben, und `KIND_BY_ROLE` macht das unverändert `opencode` bei leerem
`model` — also genau das heutige Verhalten.

`initcmd.workspace_init()` — hier ändern sich zwei Dinge, und beide hängen daran,
dass die Config **einmal** gelesen und dann von zwei Lesern benutzt wird:

@symbol body name=workspace_init

Das Config-Lesen wandert **vor** `_warnings()`, und `kind` kommt aus der Rollen-
statt der Workspace-Tabelle:

        # ONE read, two readers below: the warning list and the warm-up
        # decision. `data` stays `{}` when the file is unreadable -- init has
        # already written its files at this point, and a config we cannot
        # parse is not a reason to lose that report.
        warnings: list[str] = []
        try:
            data = read_settings(base / SETTINGS_PATH)
            kind = settings_for("orchestrator", data).kind
        except SettingsError as exc:
            # A config we cannot read is not a reason to fail `init` -- the files
            # are already written. It only means we cannot tell whether opencode
            # is the runtime here, so the warm-up is skipped and said so.
            warnings.append(f"no warm-up: {exc}")
            data, kind = {}, ""
        warnings = _warnings(base, data=data, runner=runner) + warnings
        warmed = _warm_opencode(base, runner=runner) if kind == "opencode" else False

Der Import in `initcmd.py` wechselt `workspace_settings` gegen `settings_for`.

`_warnings()` bekommt den Parameter und die Warnung aus §3.2 — dieselbe, die
`dispatch` in seiner Reviewer-Zeile führt, aus derselben einen Quelle:

    def _warnings(
        root: Path, *, data: dict[str, Any], runner: Any = subprocess.run
    ) -> list[str]:
        """The README checklist as lines. Nothing here changes anything.

        The three foreign checks each live in their own function: they share
        nothing but the `runner`, and four independent checks in one body sat
        over the complexity threshold and could only be tested through `init`.

        `data` is the settings file, already read. The config-derived warnings
        come out of `settings`, never out of a second reading here -- one
        producer per rule (M3), and `dispatch` reads the very same one for the
        reviewer's build line.
        """
        found: list[str] = []
        for binary, why in (
            ("herdr", "panes, agents and workspaces"),
            ("wt", "one worktree per branch, merge and cleanup"),
            ("lean-ctx", "agent bus, project memory, tool profiles"),
        ):
            if shutil.which(binary) is None:
                found.append(f"{binary} is not on PATH -- needed for {why}")
        checks = (
            _check_allowlist(runner),
            _check_approvals(root, runner),
            _check_plugins(runner),
        )
        found.extend(line for line in checks if line is not None)
        found.extend(model_warnings(data))
        return found

`model_warnings` wird dafür aus `lean_herdr.settings` importiert. Ein `SettingsError`
kann von dort nicht mehr kommen: `data` ist entweder validiert oder `{}`.

### Schritt 4 — der Rollenprompt

`.lean-ctx/lean-herdr/roles/orchestrator.md` **und** die Template-Kopie
`lean_herdr/templates/roles/orchestrator.md` (`tests/test_templates.py` hält sie
byte-identisch). Der Abschnitt „Model choice — your judgement" mit der Tabelle, die
`sonnet` hart nennt, entfällt. An seine Stelle tritt:

    ## Model and runtime — not your choice

    Which model and which runtime a worker gets stands in
    `.lean-ctx/lean-herdr/config.toml`, under `[roles.builder]` and
    `[roles.reviewer]`. **Leave `--kind` and `--model` off your dispatch
    calls** -- the file fills them in. Pass one only to override the file for
    a single call, and say why when you do.

    If the file names no model for a role, `dispatch` answers
    `usage_error: build mode needs --model` and builds nothing. That is
    deliberate: a worker quietly running on its runtime's default model costs
    real money and nobody sees it.

    The reviewer earns its keep by having **different blind spots** than the
    builder -- a different model, not a second opinion from the same one. If
    the config gives both the same model, your reviewer dispatch line carries
    a `warnings` entry saying so. It is a warning, not a refusal: report it
    and carry on.

    The pre-review is not a third worker: it is a flag on the builder's wait
    call, and the model behind it is small and cheap. It may block, it may
    never approve -- the strong reviewer runs in every case, `pass` or not.

Die drei Aufrufbeispiele in „### 1. Build the worker" und „### 3. Let it wait"
verlieren `--kind <claude|opencode>` und `--model <model>`:

    lean-herdr dispatch <role> \
      --role-file .lean-ctx/lean-herdr/roles/<role>.md \
      [--worktree <branch>] [--profile <p>]

    lean-herdr dispatch <role> --await \
      --task-id o-… [--worktree <branch>] [--timeout-ms 300000]

Das Beispiel unter Punkt 3 der „Sequence per task" (`--kind claude`) verliert das
Flag ebenso.

`tests/test_roles.py` und `tests/test_role_prohibitions.py` prüfen Zusagen dieser
Prompts — lauf sie und passe an, was auf die entfernten Zeilen zeigt:

@call test(test_roles)
@call test(test_role_prohibitions)

### Schritt 5 — README

`README.md`: Der Abschnitt über den Work-Order-Pfad zeigt die Dispatch-Aufrufe. Die
`[workspace]`-Beschreibung nennt `kind` und `model` — beides zieht nach
`[roles.orchestrator]`. Finde die Stellen:

@call patch("README.md", "the [workspace] block and the dispatch call examples")

Ein neuer Absatz, direkt bei der Beschreibung der Config:

    Which model and which runtime each role gets is configured per role, in
    `[roles.orchestrator]`, `[roles.builder]` and `[roles.reviewer]`:

        [roles.builder]
        kind  = "claude"
        model = "sonnet"

        [roles.reviewer]
        kind  = "opencode"
        model = "<a different one>"   # different blind spots is the point
        # shares_builder_model = true # confirm the same model on purpose

    `--kind` and `--model` on a `dispatch` call beat the file; with neither,
    `dispatch` refuses to build. A worker quietly running on its runtime's
    default model costs real money and nobody sees it. The orchestrator is the
    one exception: an empty `model` means no `--model` at all, which is what
    the keystroke has always done.

### Schritt 6 — die Tests

- `tests/test_workspace.py`: `start_orchestrator` bekommt `model`/`kind` einzeln;
  ein leeres `model` lässt `--model` ganz weg; `kind = "claude"` erreicht sowohl
  `missing_agent_config` (das dann `None` gibt, weil nur opencode geprüft wird) als
  auch `start_agent`. `workspace_up` nimmt beide aus `[roles.orchestrator]`.
- `tests/test_handlers.py`: der Tastendruck nimmt dieselbe Quelle; ohne Config
  bleibt es `opencode` und leeres Modell.
- `tests/test_initcmd.py`: `[roles.orchestrator].kind = "claude"` schaltet das
  Aufwärmen ab; `[workspace].kind = "claude"` ist jetzt ein `SettingsError` und
  landet als `no warm-up: …` in den Warnungen; die shared-model-Warnung erscheint
  in `warnings`, wenn `[roles.builder].model == [roles.reviewer].model` — und
  **nicht**, wenn `shares_builder_model = true` gesetzt ist. Die bestehenden
  `_warnings()`-Tests bekommen alle den neuen `data=`-Parameter.

@call tdd(test_up_takes_model_and_kind_from_the_orchestrator_role)
@call tdd(test_init_warns_when_builder_and_reviewer_share_a_model)

### Verify & Close

@call verify(lean_herdr/workspace.py lean_herdr/handlers.py lean_herdr/initcmd.py)
@call review_change()
@call gate(lean_herdr/workspace.py lean_herdr/handlers.py lean_herdr/initcmd.py README.md)
@call commit("lean_herdr/workspace.py lean_herdr/handlers.py lean_herdr/initcmd.py .lean-ctx/lean-herdr/roles/orchestrator.md lean_herdr/templates/roles/orchestrator.md README.md tests/test_workspace.py tests/test_handlers.py tests/test_initcmd.py", "feat(workspace): the orchestrator's model and kind come from its own role table")
@call remember_decision("start_orchestrator takes model= and kind= one by one from [roles.orchestrator]; WorkspaceSettings is only `label`. initcmd reads the config ONCE and hands it to both readers: settings_for('orchestrator').kind for the warm-up, and _warnings(root, data=, runner=) which now also carries settings.model_warnings(data) -- the same shared-model warning dispatch puts on the reviewer's build line. The orchestrator role prompt no longer names a model; it tells the orchestrator to leave --kind/--model off.")
@phase-end

@phase "task-6"
## Task 6: `settings.py` — der `[models]`-Block und der Ort des Overlays

**Warum jetzt:** Teil C beginnt bei der Konfiguration, nicht beim Netz. Ohne
`[models]` in `ROOT_KEYS` scheitert **jede** Config, die den neuen Block trägt —
`_check_root()` weist heute jeden unbekannten Schlüssel der obersten Ebene ab.

**Files:** Ändere `lean_herdr/settings.py`, `lean_herdr/templates/config.toml`,
`.lean-ctx/lean-herdr/config.toml`, `tests/test_settings.py`.

**Interfaces — Produces:**

- `settings.OVERLAY_PATH: Path`
- `settings.ModelsSettings` (frozen dataclass, 7 Felder)
- `settings.MODELS_ALLOWED: frozenset[str]`
- `settings.models_settings(data: dict[str, Any] | None = None) -> ModelsSettings`
- `settings.ROOT_KEYS` wächst um `"models"`

**Consumes:** `_check_root()`, `SettingsError`.

### Schritt 1 — wohin es kommt

@read lean_herdr/settings.py mode=map

@symbol body name=llm_settings

`models_settings()` folgt dem Muster von `llm_settings()` Zeile für Zeile: Block
holen, Tabellentyp prüfen, unbekannte Schlüssel, Typen, Werte — und jeder Verstoß
ist ein `SettingsError`.

### Schritt 2 — der Pfad, neben `SETTINGS_PATH`

    #: RELATIVE to the repo root, exactly like SETTINGS_PATH, and joined onto
    #: canonical_root() by whoever reads it. Written by `lean-herdr models
    #: apply` and by the daily check in `workspace up` -- never by hand.
    #:
    #: It sits BESIDE config.toml because that is where an operator looks for
    #: configuration. That choice has a price the alternative would not have:
    #: the file is machine-local and must never be shared, so a .gitignore
    #: rule has to name it. A blanket `.lean-ctx/` would untrack the four
    #: files in there that are tracked on purpose, so the rule has to hit this
    #: one name (task 9).
    OVERLAY_PATH = Path(".lean-ctx") / "lean-herdr" / "models.auto.toml"

`ROOT_KEYS` wird:

    #: The only five keys the top level of the file may carry.
    ROOT_KEYS = ("default", "roles", "llm", "workspace", "models")

### Schritt 3 — `ModelsSettings` und ihr Leser

Neuer Code, unter `llm_settings()`:

    @dataclass(frozen=True)
    class ModelsSettings:
        """`[models]` -- what the daily catalogue check is allowed to do.

        `auto = false` is the default and it is the whole safety: without
        that one box ticked, nothing is fetched and nothing is written, and
        `workspace up` does exactly what it does today. `models check` and
        `models apply` are express commands and run regardless.

        Every threshold defaults to "no threshold". `max_prompt_price = 0.0`
        therefore means NO LIMIT, not "free models only" -- the reading that
        would be a nasty surprise, and the one an operator has to be told
        about in the template comment.

        `requires` goes to the endpoint's `supported_parameters` filter and
        deliberately does NOT carry `tools`: `[llm].model` serves two pure
        completion jobs without a single tool, and demanding tool support
        would rule out cheap candidates for no gain. `reasoning` is in there
        because `complete()` always sends a reasoning block and the endpoint
        refuses to have it switched off.
        """

        auto: bool = False
        max_age_h: float = 24.0
        min_coding_index: float = 0.0
        min_intelligence_index: float = 0.0
        max_prompt_price: float = 0.0
        min_context: int = 0
        requires: tuple[str, ...] = ("reasoning",)


    MODELS_ALLOWED = frozenset(f.name for f in fields(ModelsSettings))

    #: `[models]` numbers where a bool must not slip through: `isinstance(True,
    #: int)` is True, so `min_context = true` would become a live threshold of
    #: 1. Same defect `_NO_BOOL` catches for the role table, same cure.
    _MODELS_NUMBERS = (
        "max_age_h",
        "min_coding_index",
        "min_intelligence_index",
        "max_prompt_price",
        "min_context",
    )


    def models_settings(data: dict[str, Any] | None = None) -> ModelsSettings:
        """`[models]` out of the settings file. No section: every default.

        Same strictness as everywhere in this module: an unknown key, a wrong
        type or a negative threshold is a SettingsError, never a silent
        fallback. A threshold nobody meant is worse than no threshold -- it
        would quietly pick a different model and cost money for a reason
        nobody can find.
        """
        table = _check_root({} if data is None else data)
        block = table.get("models")
        if block is None:
            return ModelsSettings()
        if not isinstance(block, dict):
            raise SettingsError(
                f"models: section is not a table, but {type(block).__name__}"
            )
        unknown = sorted(set(block) - MODELS_ALLOWED)
        if unknown:
            raise SettingsError(
                f"models: unknown keys {unknown}; allowed: {sorted(MODELS_ALLOWED)}"
            )
        values = dict(block)
        if "auto" in values and not isinstance(values["auto"], bool):
            raise SettingsError(
                f"models.auto: {values['auto']!r} is "
                f"{type(values['auto']).__name__}, not bool"
            )
        for key in _MODELS_NUMBERS:
            if key not in values:
                continue
            number = values[key]
            if isinstance(number, bool) or not isinstance(number, (int, float)):
                raise SettingsError(
                    f"models.{key}: {number!r} is {type(number).__name__}, "
                    "not a number"
                )
            if number < 0:
                raise SettingsError(f"models.{key}={number!r} is negative")
        if "min_context" in values:
            if not isinstance(values["min_context"], int):
                raise SettingsError(
                    f"models.min_context={values['min_context']!r} is not a "
                    "whole number"
                )
        if "requires" in values:
            wanted = values["requires"]
            if not isinstance(wanted, list) or not all(
                isinstance(item, str) for item in wanted
            ):
                raise SettingsError(
                    f"models.requires={wanted!r} is not a list of strings"
                )
            # A tuple, because the dataclass is frozen and a list in a frozen
            # dataclass is a mutable field on an immutable object -- the sort
            # of thing that works until somebody appends to it.
            values["requires"] = tuple(wanted)
        return ModelsSettings(**values)

### Schritt 4 — das Template

`lean_herdr/templates/config.toml` und `.lean-ctx/lean-herdr/config.toml`, am Ende,
in der Form, die die Datei schon hat:

    # [models] lets `lean-herdr workspace up` keep [llm].model current from
    # OpenRouter's catalogue. It writes .lean-ctx/lean-herdr/models.auto.toml,
    # which loses to this file: an explicit [llm].model here survives every
    # check. Off by default -- without `auto = true` nothing is fetched and
    # nothing is written. `lean-herdr models check | apply` run either way.

    # [models]
    # auto = false                 # true: `workspace up` may refresh the overlay
    # max_age_h = 24.0             # older than this: fetch again
    # min_coding_index = 0.0       # benchmarks.artificial_analysis, 0 = no floor
    # min_intelligence_index = 0.0 # dito
    # max_prompt_price = 0.0       # USD per token. 0.0 is NO LIMIT, not "free only"
    # min_context = 0              # context_length, 0 = no floor
    # requires = ["reasoning"]     # supported_parameters. `tools` is NOT in here:
    #                              # both jobs on [llm].model use zero tools

### Schritt 5 — die Tests

`tests/test_settings.py`: je ein Fehlerfall pro Schlüssel — `auto = "yes"`,
`max_age_h = "24"`, `min_coding_index = -1`, `min_context = true`,
`min_context = 1.5`, `requires = "reasoning"` (String statt Liste),
`requires = [1]`, ein unbekannter Schlüssel; dazu der Beweis, dass `[models]` in
`ROOT_KEYS` steht (eine Config **nur** mit `[models]` lädt, statt an `_check_root()`
zu scheitern), und dass `requires` als `tuple` ankommt.

@call tdd(test_models_block_is_a_known_root_key)
@call tdd(test_a_negative_threshold_is_a_settings_error)

### Verify & Close

@call verify(lean_herdr/settings.py lean_herdr/templates/config.toml tests/test_settings.py)
@call gate(lean_herdr/settings.py lean_herdr/templates/config.toml .lean-ctx/lean-herdr/config.toml tests/test_settings.py)
@call commit("lean_herdr/settings.py lean_herdr/templates/config.toml .lean-ctx/lean-herdr/config.toml tests/test_settings.py", "feat(settings): a [models] block, and the path the overlay lives at")
@call remember_decision("settings.OVERLAY_PATH = .lean-ctx/lean-herdr/models.auto.toml, relative to the repo root like SETTINGS_PATH. ModelsSettings: auto=False, max_age_h=24.0, min_coding_index/min_intelligence_index/max_prompt_price=0.0, min_context=0, requires=('reasoning',). max_prompt_price 0.0 means NO LIMIT. `models` is in ROOT_KEYS -- without it every config carrying the block fails.")
@phase-end

@phase "task-7"
## Task 7: `llm_settings_layered()` — eine Ebene mehr, und sie liegt unten

**Warum jetzt:** Der Pfad steht (Task 6). Diese Funktion verdrahtet das Overlay,
**bevor** irgendetwas es schreibt: wer die Datei von Hand anlegt, sieht die Wirkung
sofort, und Task 8 muss nicht zwei Dinge auf einmal beweisen.

@call recall_context("settings.OVERLAY_PATH and ModelsSettings")

**Files:** Ändere `lean_herdr/settings.py`, `lean_herdr/llm.py`,
`lean_herdr/dispatch.py`, `lean_herdr/templates/config.toml`,
`.lean-ctx/lean-herdr/config.toml`, `README.md`, `tests/test_settings.py`,
`tests/test_llm.py`, `tests/test_dispatch.py`.

**Interfaces — Produces:**

- `settings.llm_settings_layered(root: str | Path, data: dict[str, Any] | None = None) -> LlmSettings`

**Consumes:** `settings.OVERLAY_PATH`, `settings.SETTINGS_PATH`,
`settings.read_settings`, `settings.llm_settings`.

### Schritt 1 — die Funktion

Neuer Code, direkt unter `llm_settings()`:

    def llm_settings_layered(
        root: str | Path, data: dict[str, Any] | None = None
    ) -> LlmSettings:
        """`models.auto.toml` UNDER `config.toml`. One function, both consumers.

        The overlay is what the daily check wrote; `[llm]` in config.toml is
        what the operator wrote, and the operator wins. That order is the
        whole reason the overlay is a second FILE and not surgery on the
        first: an explicit `model` in config.toml survives every check, and
        no automatic run has to parse and preserve a human's line.

        An empty string in the foreground still means "not set" -- the same
        rule `llm._first()` follows -- so `model = ""` in config.toml lets the
        overlay through instead of blanking it.

        `data` is config.toml ALREADY READ. `dispatch.main()` hands it in
        because it read the file for its RoleSettings anyway, and
        `test_main_loads_the_config_once_for_both_modes` counts that read.

        BOTH consumers must call this -- `llm.file_settings()` and
        `dispatch.main()`. If only one read the overlay, the commit generator
        and the pre-review judge would run on different models the moment one
        exists: exactly the drift the THE TWO CHAINS block exists to prevent.
        """
        base = Path(root)
        below = llm_settings(read_settings(base / OVERLAY_PATH))
        above = llm_settings(
            read_settings(base / SETTINGS_PATH) if data is None else data
        )
        return LlmSettings(
            **{
                f.name: getattr(above, f.name) or getattr(below, f.name)
                for f in fields(LlmSettings)
            }
        )

### Schritt 2 — die beiden Aufrufer

`llm.file_settings()` — nur die eine Zeile im `try`:

@symbol body name=file_settings

    base = Path(root) if root is not None else canonical_root(cwd)
    return llm_settings_layered(base)

Der `except`-Block bleibt Wort für Wort und deckt jetzt **beide** Dateien: ein
kaputtes Overlay ist kein kaputter Commit, sondern ein ignoriertes Overlay. Der
Docstring bekommt einen Satz dazu:

    Two files now, one rule: `models.auto.toml` below, `config.toml` above.
    The error tolerance covers both -- a broken overlay costs the defaults,
    never the commit.

`dispatch.main()` — die Zeile `llm_cfg = llm_settings(raw)` wird

            # The SAME layering llm.file_settings() applies, out of the same
            # function. Read the overlay in only one of the two and the commit
            # generator and the pre-review judge would run on different models
            # as soon as one exists. `raw` is handed in so config.toml is still
            # read exactly once (test_main_loads_the_config_once_for_both_modes).
            llm_cfg = llm_settings_layered(root, raw)

und der Import in `dispatch.py` wechselt `llm_settings` gegen
`llm_settings_layered`.

### Schritt 3 — die fünf Stellen, die die Kette beschreiben

Die Kette ist an fünf Stellen beschrieben, und der `THE TWO CHAINS`-Block nennt sich
selbst die Autorität und erklärt eine fehlende Ebene zum Defekt. **Alle fünf** werden
mitgeführt.

**1. `llm.py`, `THE TWO CHAINS`:** ein Kommentarblock, also kein Symbol — und eine
Zeilennummer wäre hier besonders falsch, weil Task 2 aus derselben Datei rund 50
Zeilen entfernt hat.

@call patch("lean_herdr/llm.py", "the THE TWO CHAINS comment block above AUTH_PATH")

Die beiden Modell-Zeilen bekommen die neue Ebene:

    #     generate()  model:   --model  >  $LEAN_HERDR_LLM_MODEL  >  [llm].model
    #                          >  models.auto.toml [llm].model  >  DEFAULT_MODEL
    #     generate()  effort:  --effort  >  [llm].effort  >  GENERATE_EFFORT
    #
    #     prereview() model:   --model  >  $LEAN_HERDR_PREREVIEW_MODEL
    #                          >  [llm].prereview_model  >  $LEAN_HERDR_LLM_MODEL
    #                          >  [llm].model  >  models.auto.toml [llm].model
    #                          >  DEFAULT_MODEL
    #     prereview() effort:  --effort  >  [llm].prereview_effort
    #                          >  PREREVIEW_EFFORT

Und ein vierter Absatz zu den drei „deliberate and not a gap"-Punkten:

    # The overlay sits BELOW config.toml on purpose and is not a fifth
    # spelling of the same thing: it is what a machine wrote, and the
    # operator's own line has to beat it. `llm_settings_layered()` is the one
    # place that merges the two; the levels above it never see two files.

**2. `templates/config.toml` und `.lean-ctx/lean-herdr/config.toml`,
`[llm]`-Kommentar:** beide Ketten bekommen `> models.auto.toml model` vor
`> built-in`, und der Absatz am Ende bekommt eine Zeile:

    # `models.auto.toml` beside this file is written by `lean-herdr models`
    # and loses to every line here. See [models] below.

**3. und 4. `llm.py`, die beiden argparse-Hilfetexte:**

@symbol body name=build_parser

    help="generate: beats $LEAN_HERDR_LLM_MODEL, then [llm].model in "
         ".lean-ctx/lean-herdr/config.toml, then the same key in "
         "models.auto.toml beside it, then the built-in default. "
         "prereview: beats $LEAN_HERDR_PREREVIEW_MODEL, then "
         "[llm].prereview_model, then those same four",

**5. `README.md`, beide Stellen:** Zeile 88 und der Absatz um Zeile 154.

@call patch("README.md", "both precedence descriptions for [llm].model")

### Schritt 4 — die Tests

`tests/test_settings.py`, für `llm_settings_layered` gegen `tmp_path`:

- nur Overlay → sein Wert kommt an.
- nur `config.toml` → sein Wert kommt an.
- beide → `config.toml` gewinnt, Feld für Feld.
- `config.toml` mit `model = ""` und Overlay mit einem Wert → das Overlay kommt
  durch (leer heißt „nicht gesetzt").
- keine der beiden Dateien → alle Defaults.
- `data=` gereicht → `config.toml` wird **nicht** gelesen (der Beweis:
  `data` widerspricht der Datei, und `data` gewinnt).
- Ein kaputtes Overlay wirft `SettingsError` — hier, in `settings.py`.

`tests/test_llm.py`: `file_settings()` **ignoriert** ein kaputtes Overlay und gibt
die Defaults, mit einer Zeile auf stderr.

`tests/test_dispatch.py`: ein kaputter `[llm]`-Wert in `config.toml` erreicht den
Aufrufer weiterhin als `config_error:`; ein kaputtes **Overlay** ebenso — dort ist
`dispatch.main()` der Verbraucher mit einem Leser für die Klage. Und:
`test_main_loads_the_config_once_for_both_modes` bleibt grün.

@call tdd(test_config_toml_beats_the_overlay_field_by_field)
@call tdd(test_an_empty_value_in_the_foreground_lets_the_overlay_through)

### Verify & Close

@call verify(lean_herdr/settings.py lean_herdr/llm.py lean_herdr/dispatch.py)
@call review_change()
@call gate(lean_herdr/settings.py lean_herdr/llm.py lean_herdr/dispatch.py README.md)
@call commit("lean_herdr/settings.py lean_herdr/llm.py lean_herdr/dispatch.py lean_herdr/templates/config.toml .lean-ctx/lean-herdr/config.toml README.md tests/test_settings.py tests/test_llm.py tests/test_dispatch.py", "feat(settings): one layered read for [llm], with the machine's file underneath the operator's")
@call remember_decision("settings.llm_settings_layered(root, data=None) merges models.auto.toml (below) under config.toml (above), empty string = not set. BOTH consumers call it: llm.file_settings() and dispatch.main() -- dispatch hands `raw` in so config.toml is still read exactly once. The chain now has five levels and is described in five places; llm.py's THE TWO CHAINS block is the authority.")
@phase-end

@phase "task-8"
## Task 8: `catalog.py` — holen, wählen, schreiben

**Warum jetzt:** `request()` steht (Task 1), `ModelsSettings` und `OVERLAY_PATH`
stehen (Task 6), das Overlay wird bereits gelesen (Task 7). Dieser Task erzeugt es.

@call recall_context("openrouter.request and ModelsSettings")

**Files:** Erstelle `lean_herdr/catalog.py`, `tests/test_catalog.py`,
`tests/fixtures/openrouter-models.sample.json`.

**Interfaces — Produces:**

- `catalog.CATALOG_URL: str`, `catalog.CATALOG_LIMIT: int`, `catalog.CATALOG_TIMEOUT_S: float`
- `catalog.SLUG_RE: re.Pattern[str]`
- `catalog.fetch(*, requires, limit=CATALOG_LIMIT, timeout_s=CATALOG_TIMEOUT_S, request=openrouter.request) -> list[dict] | None`
- `catalog.recommend(models, *, thresholds: ModelsSettings, efforts: Sequence[str]) -> dict | None`
- `catalog.write_overlay(model: str, *, root: Path, stamp: str | None = None) -> Path`

**Consumes:** `openrouter.request`, `settings.ModelsSettings`,
`settings.OVERLAY_PATH`, `settings.SETTINGS_PATH`.

**Die Regel aus Spec §2, die dieser Task hält:** `llm.py` importiert `catalog`
**niemals**. Der Commit-Pfad läuft unter `/usr/bin/python3` bei jedem Commit;
Katalog-Code hat dort nichts zu suchen. Ein Test hält die Linie.

### Schritt 1 — die Fixture

Neue Datei `tests/fixtures/openrouter-models.sample.json` — eine gekürzte echte
Antwort vom 2026-09-04, vier Einträge, in der Reihenfolge, in der der Server sie bei
`sort=pricing-low-to-high` liefert. Sie deckt alle vier Verwerfungsgründe ab:

    {
      "data": [
        {
          "id": "cheap/no-benchmarks",
          "context_length": 128000,
          "pricing": {"prompt": "0.00000002", "completion": "0.00000008"},
          "supported_parameters": ["reasoning", "tools"],
          "reasoning": {
            "mandatory": true,
            "supported_efforts": ["minimal", "low", "medium", "high"],
            "default_effort": "low"
          }
        },
        {
          "id": "cheap/no-minimal-effort",
          "context_length": 1000000,
          "pricing": {"prompt": "0.00000005", "completion": "0.0000002"},
          "supported_parameters": ["reasoning", "tools"],
          "reasoning": {
            "mandatory": true,
            "supported_efforts": ["high", "medium", "low"],
            "default_effort": "medium"
          },
          "benchmarks": {
            "artificial_analysis": {
              "intelligence_index": 41.0,
              "coding_index": 38.5,
              "agentic_index": 30.2
            }
          }
        },
        {
          "id": "mid/small-context",
          "context_length": 32000,
          "pricing": {"prompt": "0.0000001", "completion": "0.0000004"},
          "supported_parameters": ["reasoning"],
          "reasoning": {
            "mandatory": true,
            "supported_efforts": ["minimal", "low", "medium", "high"],
            "default_effort": "low"
          },
          "benchmarks": {
            "artificial_analysis": {
              "intelligence_index": 55.0,
              "coding_index": 52.0,
              "agentic_index": 44.0
            }
          }
        },
        {
          "id": "good/all-clear",
          "context_length": 400000,
          "pricing": {"prompt": "0.0000003", "completion": "0.0000012"},
          "supported_parameters": ["reasoning", "tools"],
          "reasoning": {
            "mandatory": true,
            "supported_efforts": ["minimal", "low", "medium", "high"],
            "default_effort": "medium"
          },
          "benchmarks": {
            "artificial_analysis": {
              "intelligence_index": 61.5,
              "coding_index": 58.0,
              "agentic_index": 49.0
            }
          }
        }
      ],
      "total_count": 261
    }

Die Preise stehen als **String** in der Antwort — das ist keine Nachlässigkeit der
Fixture, sondern die Form, die der Endpunkt liefert, und der Grund für `_number()`
unten.

### Schritt 2 — das Modul

Neuer Code, `lean_herdr/catalog.py`:

    """OpenRouter's model catalogue: fetch it, pick one, write the overlay.

    One deterministic GET and a comparison of numbers, and deliberately not
    more. The endpoint sorts by price server-side and filters by
    `supported_parameters` server-side, so "the cheapest model that can
    reason and clears these floors" is a url plus a loop. A tool-calling
    model in front of that would be paying an LLM to choose query parameters
    a flag expresses exactly (spec 1.4).

    `llm.py` must NEVER import this module. The commit path runs on the
    system interpreter at every commit in every repository on this machine;
    catalogue code has no business there. The dependency goes the other way
    round and only that way: catalog -> openrouter, catalog -> settings.
    """

    from __future__ import annotations

    import json
    import re
    import urllib.parse
    from collections.abc import Sequence
    from datetime import UTC, datetime
    from pathlib import Path
    from typing import Any

    from lean_herdr import openrouter
    from lean_herdr.settings import OVERLAY_PATH, SETTINGS_PATH, ModelsSettings

    CATALOG_URL = f"{openrouter.BASE_URL}/models"

    #: One page is enough: the sort happens on the server, so the cheapest
    #: candidates are at the front and paging would only fetch more expensive
    #: ones we would never pick. `total_count` was 261 on 2026-09-04.
    CATALOG_LIMIT = 200

    #: `workspace up` opens the working day and does not wait longer than this
    #: for a price comparison.
    CATALOG_TIMEOUT_S = 10.0

    #: What a model slug may contain. The catalogue is a third party and this
    #: string goes into a TOML file we assemble by hand -- a quote or a newline
    #: in it would not be an escaping bug, it would be a config file that means
    #: something else. Every slug the endpoint served on 2026-09-04 matches.
    SLUG_RE = re.compile(r"[A-Za-z0-9._:/-]+\Z")


    def fetch(
        *,
        requires: Sequence[str],
        limit: int = CATALOG_LIMIT,
        timeout_s: float = CATALOG_TIMEOUT_S,
        request: Any = openrouter.request,
    ) -> list[dict[str, Any]] | None:
        """The catalogue page, cheapest first -- or None. Never raises.

        None means "no usable answer", from every cause there is: the
        transport, an HTTP error, a body that is not the shape we expect.
        Same profile as `llm.complete()`, and for the same reason -- the
        caller turns it into an untouched overlay, not into a failure.

        What is deliberately NOT sent, both measured 2026-09-04: `search=` is
        accepted and then IGNORED (two different queries came back
        byte-identical), so a name filter has to happen on this side; and
        `category=programming` answers HTTP 400.

        No API key. The endpoint answers this without one, and demanding a key
        would make a public catalogue lookup fail on a machine that has none.
        """
        query = {"sort": "pricing-low-to-high", "limit": str(limit)}
        if requires:
            query["supported_parameters"] = ",".join(requires)
        raw = request(
            f"{CATALOG_URL}?{urllib.parse.urlencode(query)}", timeout_s=timeout_s
        )
        if raw is None:
            return None
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            return None
        data = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(data, list):
            return None
        return [entry for entry in data if isinstance(entry, dict)]


    def _number(value: Any) -> float | None:
        """A JSON number or a numeric string as a float. None: not a number.

        The string branch is not defensive programming: `pricing.prompt`
        arrives as `"0.0000001"`, a string, while `context_length` arrives as
        an int. Both are compared against a float threshold here.
        """
        if isinstance(value, bool):
            return None
        if isinstance(value, (int, float)):
            return float(value)
        if isinstance(value, str):
            try:
                return float(value)
            except ValueError:
                return None
        return None


    def _clears(
        entry: dict[str, Any],
        *,
        thresholds: ModelsSettings,
        efforts: Sequence[str],
    ) -> bool:
        """Every threshold, and the two rules that are easy to miss.

        MISSING EVIDENCE IS NOT A PASS. A model without
        `benchmarks.artificial_analysis` fails a set index threshold, and a
        model that does not list its supported efforts fails the effort check.
        The alternative -- treating "unknown" as "fine" -- would pick exactly
        the models nobody measured.

        `efforts` is a TUPLE, never one value. The overlay writes
        `[llm].model`, and that one key serves BOTH jobs: the commit generator
        on `effort`, and -- down the fallback chain -- the pre-review judge on
        `prereview_effort`. A candidate has to carry BOTH resolved levels, or
        the next commit comes back as an HTTP error that looks exactly like a
        missing key (spec 1.5).
        """
        slug = entry.get("id")
        if not isinstance(slug, str) or not SLUG_RE.match(slug):
            return False
        reasoning = entry.get("reasoning")
        supported = (
            reasoning.get("supported_efforts") if isinstance(reasoning, dict) else None
        )
        if efforts:
            if not isinstance(supported, list):
                return False
            if any(level not in supported for level in efforts):
                return False
        if thresholds.min_context:
            context = _number(entry.get("context_length"))
            if context is None or context < thresholds.min_context:
                return False
        if thresholds.max_prompt_price:
            pricing = entry.get("pricing")
            price = (
                _number(pricing.get("prompt")) if isinstance(pricing, dict) else None
            )
            if price is None or price > thresholds.max_prompt_price:
                return False
        bench = entry.get("benchmarks")
        nested = bench.get("artificial_analysis") if isinstance(bench, dict) else None
        indices = nested if isinstance(nested, dict) else {}
        for key, floor in (
            ("coding_index", thresholds.min_coding_index),
            ("intelligence_index", thresholds.min_intelligence_index),
        ):
            if not floor:
                continue
            value = _number(indices.get(key))
            if value is None or value < floor:
                return False
        return True


    def recommend(
        models: Sequence[dict[str, Any]],
        *,
        thresholds: ModelsSettings,
        efforts: Sequence[str],
    ) -> dict[str, Any] | None:
        """The FIRST entry that clears every threshold, or None.

        First, not best: `fetch()` asked for `pricing-low-to-high`, so the
        first survivor IS the cheapest one. Sorting again here would be a
        second ordering rule that can drift from the server's (M3).
        """
        return next(
            (
                entry
                for entry in models
                if _clears(entry, thresholds=thresholds, efforts=efforts)
            ),
            None,
        )


    def write_overlay(model: str, *, root: Path, stamp: str | None = None) -> Path:
        """Write `models.auto.toml` WHOLE. Returns the path. Raises on a bad slug.

        Never edited in place, and that is not a shortcut: the stdlib has no
        TOML writer, and `tomli_w` is ABSENT on the system interpreter this
        project's commit path runs on. A file we generate completely, every
        time, needs neither -- and nothing here ever parses one back before
        overwriting it.

        Only `model` is written, NEVER `prereview_model`. The judge falls back
        to `model` anyway, and a second automatically set key would undo the
        very separation it exists for: raising `model` to make the judge
        smarter raises the generator's bill on every commit. Whoever wants a
        different judge sets `prereview_model` by hand, and no automatic run
        touches it.

        The ValueError is the one raise in this module, and it cannot reach
        the commit path: nothing on that path calls this. `check()` catches
        it, so the express commands do not crash either.
        """
        if not SLUG_RE.match(model):
            raise ValueError(f"not a usable model slug: {model!r}")
        when = stamp or datetime.now(UTC).isoformat(timespec="seconds")
        path = Path(root) / OVERLAY_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            f"# written by `lean-herdr models` on {when}. Do not edit --\n"
            "# the next run overwrites this file. Your own choice belongs in\n"
            f"# {SETTINGS_PATH}, which wins over this one.\n"
            "[llm]\n"
            f'model = "{model}"\n',
            encoding="utf-8",
        )
        return path

### Schritt 3 — die Tests

Neue Datei `tests/test_catalog.py`. Kein Test erreicht das Netz: `fetch()` bekommt
eine injizierte `request`-Funktion, die die Fixture liefert.

    """The catalogue, against a recorded answer. No test in here reaches the network."""

    import json
    from pathlib import Path

    import pytest

    from lean_herdr import catalog
    from lean_herdr.settings import OVERLAY_PATH, ModelsSettings

    FIXTURE = Path(__file__).parent / "fixtures" / "openrouter-models.sample.json"


    def sample() -> list[dict]:
        return json.loads(FIXTURE.read_text(encoding="utf-8"))["data"]


    class FakeRequest:
        def __init__(self, reply=None):
            self.urls: list[str] = []
            self.reply = reply

        def __call__(self, url, *, method="GET", headers=None, body=None, timeout_s):
            self.urls.append(url)
            return self.reply

`fetch`:
- Die Fixture kommt als Liste von vier Dicts an.
- Die URL trägt `sort=pricing-low-to-high`, `limit` und
  `supported_parameters=reasoning` — und trägt **kein** `search` und **kein**
  `category`. Das ist der Test, der Spec §1.4 festhält.
- `request` gibt `None` → `fetch` gibt `None`.
- Antwort ist kein JSON → `None`. Antwort ist JSON ohne `data` → `None`.
  Antwort hat `data` als String → `None`.

`recommend` als Tabelle über die Fixture. **Jede Zeile nennt ihre Schwellen
vollständig** — nichts trägt sich aus der Zeile darüber fort; alles Ungenannte ist
der Default, also „keine Schwelle". Als Parametrisierung geschrieben ist genau das
der Unterschied zwischen einem grünen und einem roten Test:

| Schwellen (vollständig) | Efforts | Erwartung | warum |
|---|---|---|---|
| keine | `()` | `cheap/no-benchmarks` | das erste, nichts filtert |
| keine | `("minimal", "low")` | `cheap/no-benchmarks` | führt beide Stufen |
| `min_coding_index=30` | `("minimal",)` | `mid/small-context` | #1 hat **keinen** `benchmarks`-Block, #2 kann kein `minimal` |
| `min_coding_index=30` | `()` | `cheap/no-minimal-effort` | ohne Effort-Anspruch reicht sein Index 38.5 |
| `min_context=100000` | `("minimal",)` | `cheap/no-benchmarks` | 128000 ≥ 100000, und ohne Index-Schwelle schadet der fehlende `benchmarks`-Block nicht |
| `min_context=100000` **und** `min_coding_index=30` | `("minimal",)` | `good/all-clear` | #1 fällt am Index, #2 am Effort, #3 am Kontext (32000) |
| `max_prompt_price=0.00000001` | `()` | `None` | keiner ist so billig |
| `min_intelligence_index=99` | `()` | `None` | keiner erreicht das |

Die vorletzte Zeile ist die einzige, die `good/all-clear` erzwingt, und sie ist der
Grund, warum die Fixture vier Einträge hat statt zwei: erst zwei Schwellen zusammen
schieben alle drei billigeren aus dem Weg, jeden aus einem anderen Grund.

`write_overlay`:
- gegen `tmp_path`: die Datei landet unter `OVERLAY_PATH`, trägt `[llm]`, `model =
  "<slug>"`, den Zeitstempel im Kopf und **kein** `prereview_model`.
- `settings.llm_settings(read_settings(<die Datei>))` liest genau diesen Slug wieder
  — der Beweis, dass wir gültiges TOML schreiben, ohne einen Writer zu haben.
- Ein zweiter Aufruf überschreibt vollständig: der alte Slug steht nicht mehr drin.
- `write_overlay('a"b', root=tmp_path)` wirft `ValueError`.

Und der Test, der die Schnittlinie hält:

    def test_llm_does_not_import_the_catalogue():
        """Spec section 2, and the one rule a human misses while reading.

        `bin/herdr-llm` runs on the system interpreter at every commit in
        every repository on this machine. Catalogue code there would be an
        import cost on a path that has no use for it -- and the module reaches
        urllib.parse and datetime that llm.py deliberately does not.
        """
        source = Path(catalog.__file__).with_name("llm.py").read_text(encoding="utf-8")
        assert "catalog" not in source

@call tdd(test_a_model_without_benchmarks_fails_a_set_index_threshold)
@call tdd(test_a_model_that_cannot_do_the_effort_is_dropped)
@call tdd(test_llm_does_not_import_the_catalogue)

### Verify & Close

@call verify(lean_herdr/catalog.py tests/test_catalog.py)
@call gate(lean_herdr/catalog.py tests/test_catalog.py)
@call commit("lean_herdr/catalog.py tests/test_catalog.py tests/fixtures/openrouter-models.sample.json", "feat(catalog): one GET, a comparison of numbers, and an overlay written whole")
@call remember_decision("catalog.fetch sends sort=pricing-low-to-high + limit + supported_parameters, NEVER search (ignored) or category (HTTP 400), and no API key. recommend() takes the FIRST survivor because the server already sorted. Two rejection rules: a model must list BOTH resolved efforts, and a model without benchmarks.artificial_analysis FAILS a set index threshold. write_overlay writes model only, never prereview_model, and raises ValueError on a slug outside SLUG_RE. llm.py must never import catalog -- tests/test_catalog.py holds that line.")
@phase-end

@phase "task-9"
## Task 9: der Tagescheck, das Verb, und die eine Zeile im `.gitignore`

**Warum zuletzt:** Erst hier entsteht eine Datei, die ignoriert werden müsste.
Vorgezogen wäre die `.gitignore`-Regel eine Regel ohne Gegenstand.

@call recall_context("catalog.fetch recommend write_overlay contract")

**Files:** Ändere `lean_herdr/catalog.py`, `lean_herdr/workspace.py`,
`lean_herdr/cli.py`, `lean_herdr/initcmd.py`, `.gitignore`, `README.md`,
`tests/test_catalog.py`, `tests/test_workspace.py`, `tests/test_cli.py`,
`tests/test_initcmd.py`.

**Interfaces — Produces:**

- `catalog.check(*, root: Path, settings: ModelsSettings, efforts: Sequence[str], force: bool = False, now: float | None = None, request=openrouter.request) -> dict[str, Any]`
- `catalog.build_parser() -> argparse.ArgumentParser`
- `catalog.main(argv: list[str] | None = None) -> int`
- `cli.VERBS["models"] = "lean_herdr.catalog"`
- `initcmd._check_overlay_ignored(root: Path, runner: Any) -> str | None`

**Consumes:** `catalog.fetch/recommend/write_overlay`, `settings.models_settings`,
`settings.llm_settings_layered`, `settings.OVERLAY_PATH`, `llm.GENERATE_EFFORT`,
`llm.PREREVIEW_EFFORT`, `llm.DEFAULT_MODEL`, `dispatch._Parser`,
`dispatch.UsageError`, und `initcmd._warnings(..., data=...)` aus Task 5 — dieser
Task fügt dort nur die vierte Prüfung ein, den Parameter gibt es schon.

### Schritt 1 — `check()`

Neuer Code in `lean_herdr/catalog.py`, unter `write_overlay()`:

    #: The reasons `check()` can give. Every one of them leaves the overlay
    #: exactly as it was; only `written` changes a file.
    #:   auto_off      -- [models].auto is false and this was not `apply`
    #:   fresh         -- the overlay is younger than max_age_h
    #:   no_catalog    -- the endpoint gave nothing usable
    #:   no_candidate  -- nobody cleared the thresholds
    #:   bad_slug      -- the winner's id is not one we will write
    #:   write_failed  -- the filesystem said no
    #:   written       -- a new overlay is on disk


    def _outcome(
        reason: str, *, model: str | None = None, written: bool = False
    ) -> dict[str, Any]:
        return {"written": written, "model": model, "reason": reason}


    def check(
        *,
        root: Path,
        settings: ModelsSettings,
        efforts: Sequence[str],
        force: bool = False,
        now: float | None = None,
        request: Any = openrouter.request,
    ) -> dict[str, Any]:
        """Fetch, recommend, write -- or say why it did none of it. Never raises.

        The STAMP is the overlay's own mtime. No second file and no second
        piece of state that can go stale on its own.

        `force=True` is `models apply`: an express command, which runs
        regardless of `[models].auto` and regardless of the age. Without it
        this is the daily check `workspace up` makes, and `auto = false` --
        the default -- means it does nothing at all and costs nothing.

        Nothing here is allowed to be fatal. `up` opens the working day, and
        a catalogue that did not answer is not a failed `up`: the file stays
        as it is, the reason travels in the answer, and the built-in default
        carries the day as it did before.
        """
        if not (settings.auto or force):
            return _outcome("auto_off")
        path = Path(root) / OVERLAY_PATH
        if not force and settings.max_age_h:
            try:
                age_h = ((now or time.time()) - path.stat().st_mtime) / 3600.0
            except OSError:
                # No file yet -- or one we cannot stat. Either way there is
                # nothing to be fresh, so fetch.
                age_h = None
            if age_h is not None and age_h < settings.max_age_h:
                return _outcome("fresh")
        models = fetch(requires=settings.requires, request=request)
        if models is None:
            return _outcome("no_catalog")
        winner = recommend(models, thresholds=settings, efforts=efforts)
        if winner is None:
            return _outcome("no_candidate")
        slug = str(winner.get("id") or "")
        try:
            write_overlay(slug, root=Path(root))
        except ValueError:
            return _outcome("bad_slug", model=slug)
        except OSError:
            return _outcome("write_failed", model=slug)
        return _outcome("written", model=slug, written=True)

`import time` kommt oben dazu.

### Schritt 2 — das Verb

Neuer Code am Ende von `lean_herdr/catalog.py`. Die Form ist die des Hauses: eine
JSON-Zeile auf stdout, Exit **immer** 0.

    def build_parser() -> argparse.ArgumentParser:
        p = _Parser(
            prog="lean-herdr models",
            description="Show, check or apply OpenRouter's cheapest fitting model.",
        )
        p.add_argument("command", choices=("list", "check", "apply"))
        p.add_argument(
            "--limit",
            type=int,
            default=10,
            help="list: how many survivors to show (default 10)",
        )
        return p


    def main(argv: list[str] | None = None) -> int:
        """Output: one JSON line on stdout. Exit ALWAYS 0.

        `list` and `check` touch the network and write nothing. `apply`
        writes, and it writes regardless of `[models].auto`: `auto` is the
        permission for `up` to do this by itself, never a gate on an express
        command somebody typed.
        """
        result: dict[str, Any]
        try:
            args = build_parser().parse_args(argv)
            root = canonical_root()
            data = read_settings(root / SETTINGS_PATH)
            cfg = models_settings(data)
            llm_cfg = llm_settings_layered(root, data)
            # BOTH resolved levels, because the one key the overlay writes
            # serves both jobs. The fallbacks are llm.py's constants, and they
            # are imported rather than respelled -- a second spelling would
            # drift the day one of them changes (M3).
            efforts = (
                llm_cfg.effort or llm.GENERATE_EFFORT,
                llm_cfg.prereview_effort or llm.PREREVIEW_EFFORT,
            )
            if args.command == "list":
                models = fetch(requires=cfg.requires)
                if models is None:
                    result = {"ok": False, "error": "no_catalog"}
                else:
                    survivors = [
                        entry
                        for entry in models
                        if _clears(entry, thresholds=cfg, efforts=efforts)
                    ]
                    result = {
                        "ok": True,
                        "efforts": list(efforts),
                        "total": len(survivors),
                        "models": [
                            {
                                "id": entry.get("id"),
                                "prompt_price": (entry.get("pricing") or {}).get(
                                    "prompt"
                                ),
                                "context_length": entry.get("context_length"),
                            }
                            for entry in survivors[: args.limit]
                        ],
                    }
            elif args.command == "check":
                models = fetch(requires=cfg.requires)
                if models is None:
                    result = {"ok": False, "error": "no_catalog"}
                else:
                    winner = recommend(models, thresholds=cfg, efforts=efforts)
                    result = {
                        "ok": winner is not None,
                        "model": None if winner is None else winner.get("id"),
                        "efforts": list(efforts),
                        "current": llm_cfg.model or llm.DEFAULT_MODEL,
                    }
            else:
                outcome = check(
                    root=root, settings=cfg, efforts=efforts, force=True
                )
                result = {"ok": outcome["written"], **outcome}
        except UsageError as exc:
            result = {"ok": False, "error": f"usage_error: {exc}"}
        except SettingsError as exc:
            result = {"ok": False, "error": f"config_error: {exc}"}
        except BusError as exc:
            result = {"ok": False, "error": str(exc)}
        except Exception as exc:  # noqa: BLE001 -- never abort the caller
            result = {"ok": False, "error": f"models_crashed: {exc}"}
        sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
        return 0

`_Parser` und `UsageError` werden aus `lean_herdr.dispatch` importiert — dieselbe
Klasse, die `dispatch` und `workspace` benutzen, kein dritter Nachbau. Dazu
`import argparse`, `import sys`, `from lean_herdr import llm`,
`from lean_herdr.bus import BusError, canonical_root`,
`from lean_herdr.settings import SettingsError, llm_settings_layered,
models_settings, read_settings`.

**Der Import `from lean_herdr import llm` steht hier und ist die erlaubte Richtung.**
Verboten ist nur die andere: `llm.py` importiert `catalog` nicht.

`lean_herdr/cli.py`, `VERBS`:

    VERBS = {
        "dispatch": "lean_herdr.dispatch",
        "models": "lean_herdr.catalog",
        "report": "lean_herdr.report",
        "workspace": "lean_herdr.workspace",
    }

`USAGE` wird `"usage: lean-herdr {dispatch|models|report|workspace} ...\n"`.

Und die **erste Zeile des Modul-Docstrings** von `cli.py` zählt die Verben auf —
„One binary, three verbs: `lean-herdr dispatch | report | workspace`". Sie wird:

    """One binary, four verbs: `lean-herdr dispatch | models | report | workspace`.

Ebenso der Docstring von `catalog.py` aus Task 8: sein letzter Absatz behauptet, die
Abhängigkeit laufe „catalog -> openrouter, catalog -> settings" und nur so. Mit dem
Verb kommen `llm` und `dispatch` dazu, also wird der Satz wahr gehalten:

    `llm.py` must NEVER import this module. The commit path runs on the
    system interpreter at every commit in every repository on this machine;
    catalogue code has no business there. The dependency runs the other way
    and only that way: catalog -> openrouter, settings, llm and dispatch --
    the last two for the CLI at the bottom, which reuses their constants and
    their parser rather than growing a third copy.

### Schritt 3 — der Haken in `workspace up`

@symbol body name=workspace_up

Der `return start_orchestrator(...)` wird aufgeteilt:

        data = read_settings(path)
        role = settings_for("orchestrator", data)
        # Validated even when `auto` is off: a typo in [models] must not stay
        # silent, which is this module's whole promise. workspace.main() turns
        # a SettingsError from here into `config_error:`.
        models = models_settings(data)
        result = start_orchestrator(
            herdr=herdr if herdr is not None else Herdr(),
            root=base,
            settings=workspace_settings(data),
            profile=role.profile,
            model=role.model,
            kind=role.kind,
            workspace_id=None,
            ready_timeout_s=role.ready_timeout_s,
        )
        if not models.auto:
            return result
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

        llm_cfg = llm_settings_layered(base, data)
        return {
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

Der Importblock von `workspace.py` bekommt `models_settings` und
`llm_settings_layered` aus `lean_herdr.settings`. `models_settings` steht oben, weil
es auf **jedem** `up` läuft — auch bei `auto = false`, sonst bliebe ein Tippfehler
in `[models]` stumm. `llm_settings_layered` könnte hinter das Tor, steht aber
daneben: `settings` ist ein Modul, das `workspace` ohnehin importiert, also kostet
der Name nichts. Nur `catalog.check` und die zwei Effort-Konstanten stehen im
Funktionsrumpf — die ziehen `urllib` und `llm` nach.

### Schritt 4 — die eine Zeile, und die Warnung für fremde Projekte

`.gitignore` dieses Repositories bekommt am Ende:

    # machine-local, written by `lean-herdr models` -- never shared
    .lean-ctx/lean-herdr/models.auto.toml

Ein pauschales `.lean-ctx/` ginge **nicht**: `git ls-files .lean-ctx/lean-herdr/`
zeigt vier absichtlich getrackte Dateien — `config.toml` und die drei Rollenprompts
—, die eine solche Regel mit untrackte. Die Regel muss den einen Namen treffen.

Für **fremde** Projekte hängt `workspace init` nichts an — ein `.gitignore` gehört
dem Projekt, nicht uns, und das ist dieselbe Regel, die `initcmd` überall hält
(„preconditions are REPORTED, never repaired"). Neuer Code in
`lean_herdr/initcmd.py`, neben den drei anderen Prüfungen:

    def _check_overlay_ignored(root: Path, runner: Any) -> str | None:
        """`[models].auto` is on and git does not ignore the overlay.

        `git check-ignore` is asked rather than `.gitignore` read, because the
        answer is git's and not ours: a rule can sit in a parent directory, in
        `.git/info/exclude` or in a global excludes file, and a text search
        would raise a false alarm on every one of them.

        `init` does NOT append the line itself. A `.gitignore` belongs to the
        project, and this module writes only its own files -- the operator
        gets the exact line and decides.
        """
        answer = _read(
            runner, "git", "check-ignore", "-v", str(OVERLAY_PATH), cwd=root
        )
        if answer is None or answer.strip():
            # None: no git at all, so no verdict. Non-empty: git named the
            # rule that covers it, which is exactly what we wanted.
            return None
        return (
            f"[models].auto is on and git does not ignore {OVERLAY_PATH} -- "
            "it is machine-local and must not be shared. Add to .gitignore: "
            f"{OVERLAY_PATH}"
        )

`_warnings()` hat den `data`-Parameter seit Task 5; hier kommt die vierte Prüfung in
sein `checks`-Tupel — die einzige, die an einem Config-Wert hängt:

        checks = (
            _check_allowlist(runner),
            _check_approvals(root, runner),
            _check_plugins(runner),
            # Guarded by the config, unlike its three neighbours: without
            # `[models].auto` no overlay is ever written, and a rule for a file
            # that cannot exist would be noise in every project that never
            # switched the feature on.
            _check_overlay_ignored(root, runner)
            if models_settings(data).auto
            else None,
        )

`initcmd.py` importiert dafür **beides** aus `lean_herdr.settings`:
`models_settings` für das Tor und `OVERLAY_PATH` für die Meldung —
`_check_overlay_ignored` nennt den Pfad zweimal und darf ihn nicht abschreiben.
`data` ist an dieser Stelle entweder validiert oder `{}` (Task 5), also kann
`models_settings` hier keinen `SettingsError` mehr werfen.

### Schritt 5 — README

Ein neuer Abschnitt hinter dem `[llm]`-Teil:

    ## Keeping the model current

    `[llm].model` can be kept current from OpenRouter's catalogue: the cheapest
    model that can reason and clears the floors you set.

        lean-herdr models list     # what would qualify, cheapest first
        lean-herdr models check    # the winner, and what runs today
        lean-herdr models apply    # write it

    `apply` writes `.lean-ctx/lean-herdr/models.auto.toml`, which loses to
    `[llm]` in `config.toml`: an explicit `model` there survives every check.
    The file is machine-local -- add it to `.gitignore`:

        .lean-ctx/lean-herdr/models.auto.toml

    With `[models].auto = true`, `lean-herdr workspace up` does the same by
    itself, at most once every `max_age_h`, after the orchestrator is already
    running and never blocking it. Without that key -- the default -- `up`
    fetches nothing and writes nothing. A candidate must support both efforts
    the two jobs resolve to, and a model with no
    `benchmarks.artificial_analysis` block does not clear an index floor:
    missing evidence is not a pass.

### Schritt 6 — die Tests

`tests/test_catalog.py`:
- `check` mit `auto=False`, `force=False` → `auto_off`, kein Netzaufruf
  (die injizierte `request` wurde nie gerufen).
- `check` mit `auto=False`, `force=True` → holt.
- gestellte `mtime`: Overlay jünger als `max_age_h` → `fresh`, kein Netzaufruf;
  älter → holt; `max_age_h = 0` → holt immer.
- kein Overlay vorhanden → holt.
- `request` gibt `None` → `no_catalog`, und die Datei ist **unverändert**.
- Schwellen, die niemand erfüllt → `no_candidate`, Datei unverändert.
- Erfolg → `written: true`, Slug in der Antwort, Datei auf der Platte.
- `main(["check"])` und `main(["apply"])` schreiben genau eine JSON-Zeile und geben
  0 zurück; `main(["nope"])` gibt `usage_error` und ebenfalls 0.

  **`main()` hat bewusst KEINE `request`-Naht** — es ist der Einstiegspunkt und
  löst alles selbst auf, wie `dispatch.main()` und `workspace.main()` auch. Ein
  Test darf es deshalb nie ungepatcht rufen: sonst geht `check` ins echte Netz und
  `apply` schreibt in das echte Repository, gegen die Zusage dieses Plans, dass
  kein Test das Netz erreicht. Gepatcht wird **am Modul**, nicht am Argument:

      monkeypatch.setattr("lean_herdr.catalog.canonical_root", lambda *a, **kw: root)
      monkeypatch.setattr("lean_herdr.catalog.fetch", lambda **kw: sample())

  und für `apply` zusätzlich `lean_herdr.catalog.check`, wenn der Test nur die
  JSON-Form prüfen will. Dasselbe Muster benutzen die `main()`-Tests in
  `tests/test_dispatch.py` für `canonical_root` bereits — der einzige Unterschied
  ist, dass hier eine zweite Naht dazukommt, weil hinter dieser eine ein Socket
  sitzt.

`tests/test_cli.py` prüft bereits, dass jedes `VERBS`-Ziel importierbar ist —
`models` läuft dort automatisch mit. Dazu ein Test, dass `lean-herdr models …` an
`catalog.main` durchgereicht wird.

`tests/test_workspace.py`: `up` mit `auto=false` ruft den Katalog **nicht** und die
Antwort trägt keinen `models`-Schlüssel; mit `auto=true` trägt sie ihn, und ein
Katalog, der nicht antwortet, lässt `ok` unangetastet.

`tests/test_initcmd.py`: die Meldung erscheint, wenn `[models].auto` gesetzt ist und
`git check-ignore` nichts sagt — und **nicht**, wenn `auto` aus ist, nicht, wenn git
die Datei ignoriert, und nicht, wenn git fehlt.

@call tdd(test_auto_off_touches_neither_the_network_nor_the_file)
@call tdd(test_a_fresh_overlay_is_not_refetched)
@call tdd(test_the_gitignore_warning_only_appears_when_auto_is_on)

### Verify & Close

@call verify(lean_herdr/catalog.py lean_herdr/workspace.py lean_herdr/cli.py lean_herdr/initcmd.py)
@call review_change()
@call gate(lean_herdr/catalog.py lean_herdr/workspace.py lean_herdr/cli.py lean_herdr/initcmd.py .gitignore README.md)
@call commit("lean_herdr/catalog.py lean_herdr/workspace.py lean_herdr/cli.py lean_herdr/initcmd.py .gitignore README.md tests/test_catalog.py tests/test_workspace.py tests/test_cli.py tests/test_initcmd.py", "feat(catalog): a daily check on `up`, a `models` verb, and the one line that keeps the overlay local")
@call remember_decision("catalog.check() stamps freshness off the overlay's own mtime -- no second state file. Reasons: auto_off, fresh, no_catalog, no_candidate, bad_slug, write_failed, written; every one but the last leaves the file alone. `models apply` writes regardless of [models].auto; `auto` is only the permission for `workspace up` to do it by itself, AFTER the orchestrator is up and merged in additively. initcmd asks `git check-ignore`, never reads .gitignore, and never appends to it.")
@phase-end
