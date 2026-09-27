# lean-herdr: Paketstruktur (Teil A0) — Design v1.0

**Datum:** 2026-09-27 · **Status:** abgestimmt, nicht gebaut
**Zweck:** 27 der 30 Module, die flach in `lean_herdr/` liegen, ziehen in Unterpakete nach Zuständigkeit um.
Das Verhalten ändert sich nicht. Dazu kommt das Auslagern von `await_task` aus `dispatch.py`, das die
C-Spec (§7) Teil A zugewiesen hat. Teil A schreibt seine neuen Module (`layout.py`, `agent_gone`,
Server-Lebensdauer) danach gleich an ihren endgültigen Ort.
**Refs:**
- `2026-09-24-lean-herdr-lauf-befunde-c-design.md` (§0: Aufteilung A/B/C; §7: `await_task` gehört zu A)
- `2026-09-24-lean-herdr-lauf-befunde-b-design.md` (§10: Layout und Lebensdauer sind Teil A)
- Teil A (Workspace-Layout, C-2 bis C-4): eigene Spec, folgt
**Berührt:**
- jedes Modul in `lean_herdr/` außer `providers/` und `templates/`, per `git mv`
- `lean_herdr/cli.py` (`VERBS`)
- `lean_herdr/providers/*.py`: Das Paket bleibt, wo es ist, aber seine Importe verschobener Module ändern sich
  (`hooks`, `observe`, `rank`, `cli`, `store`)
- `lean_herdr/templates/config.toml` (ein Kommentar)
- alle Tests, die ein verschobenes Modul importieren oder patchen, dazu `tests/test_language.py:168` (§3)

---

## 0. Einordnung

- A0 läuft vor Teil A, in einem eigenen Worktree. Die Spec von A entsteht parallel dazu und nennt schon
  die Pfade dieser Spec.
- Der Plan von A entsteht erst auf dem `main` nach dem Merge von A0: Seine Code-Anker müssen auf die
  neuen Pfade zeigen.
- A0 und A laufen nicht parallel in Code. A0 ändert fast jede Datei, A ändert `dispatch`, `worktree`,
  `workspace` und ihre Tests.

## 1. Entscheidungen

| # | Entscheidung |
|---|---|
| P1 | Verschieben, nicht umbenennen: Jedes Modul behält seinen Dateinamen (`orders/orderlog.py`, `plan/plan.py`). Verweise wie `dispatch.py:123` in Specs und Plänen bleiben per Dateiname auffindbar. Ausnahmen: `__main__.py` (P5) und der neue Teil `awaiting.py` (P7). |
| P2 | Die Zielstruktur steht in §2. `settings.py` und `cli.py` bleiben oben. |
| P3 | Jedes neue Unterpaket bekommt ein leeres `__init__.py`, ohne Re-Exporte. Wer ein Paket importiert, lädt keines seiner Module mit (`cli.py`: Verb-Module werden erst beim Aufruf importiert, und `report` läuft bei jedem Schritt eines Workers). |
| P4 | Keine Kompatibilitäts-Shims unter den alten Pfaden. Außer den Tests importiert niemand diese Module. Nutzer rufen nur `lean-herdr <verb>` auf, und der Einstiegspunkt `lean_herdr.cli:main` bleibt. |
| P5 | `lean_herdr/plugin/` bleibt ein reines Datenverzeichnis mit nur `herdr-plugin.toml`, am selben Pfad. Die Python-Seite des Plugins zieht nach `lean_herdr/herdrplugin/`, und `__main__.py` wird dort `main.py`. `lean_herdr/__main__.py` bleibt als Einzeiler, der `herdrplugin.main.main` aufruft. |
| P6 | `templating.TEMPLATES` wird am Paket verankert statt an der eigenen Datei: `Path(lean_herdr.__file__).resolve().parent / "templates"`, wie `checkcmd.install_report` es schon tut. `templates/` bleibt, wo es ist. |
| P7 | `AwaitRequest`, `verdict`, `_worker_root`, `_result_for_state` und `await_task` ziehen unverändert aus `dispatch.py` nach `workers/awaiting.py` (§5). |
| P8 | Die Tests bleiben flach in `tests/` (plus `tests/providers/` wie heute). Es ändern sich nur Importe und `patch`-Ziele. |
| P9 | Kein Verhalten ändert sich. Die gesammelte Testzahl bleibt gleich (Stand 2026-09-27: 2055 gesammelt, 12 abgewählt), dazu kommen die Tests aus §7. Kein Test wird entfernt oder abgeschwächt, um grün zu werden. |

## 2. Zielstruktur

```
lean_herdr/
  __init__.py
  __main__.py        Einzeiler: python -m lean_herdr -> herdrplugin.main (P5)
  cli.py             Router, Einstiegspunkt, bleibt
  settings.py        von fast allen gebraucht, bleibt oben
  adapters/          externe Systeme: herdr, opencode, lean-ctx, OpenRouter, worktrunk
  orders/            das Auftragsprotokoll und beide Seiten davon
  workers/           Worker bauen und auf sie warten
  plan/              Plan-Modus
  workspace/         up, init, check und die Templates dazu
  llm/               das kleine Modell und der Katalog
  herdrplugin/       die Handler des herdr-Plugins
  plugin/            herdr-plugin.toml, nur Daten (P5)
  providers/         Ort unverändert, neue Importe
  templates/         unverändert
```

| Heute | Neu | Produktions-LOC (2026-09-27) |
|---|---|---|
| `herdr.py` | `adapters/herdr.py` | 247 |
| `opencode.py` | `adapters/opencode.py` | 373 |
| `export.py` | `adapters/export.py` | 116 |
| `openrouter.py` | `adapters/openrouter.py` | 46 |
| `leanctx.py` | `adapters/leanctx.py` | 106 |
| `bus.py` | `adapters/bus.py` | 121 |
| `join.py` | `adapters/join.py` | 100 |
| `worktree.py` | `adapters/worktree.py` | 110 |
| `dialogs.py` | `adapters/dialogs.py` | 87 |
| `orderlog.py` | `orders/orderlog.py` | 211 |
| `orders.py` | `orders/orders.py` | 96 |
| `ordercmd.py` | `orders/ordercmd.py` | 147 |
| `report.py` | `orders/report.py` | 249 |
| `dispatch.py` | `workers/dispatch.py` + `workers/awaiting.py` | 707, danach etwa 560 + 150 |
| `plan.py` | `plan/plan.py` | 308 |
| `planrun.py` | `plan/planrun.py` | 193 |
| `plancmd.py` | `plan/plancmd.py` | 380 |
| `workspace.py` | `workspace/workspace.py` | 307 |
| `initcmd.py` | `workspace/initcmd.py` | 224 |
| `checkcmd.py` | `workspace/checkcmd.py` | 580 |
| `templating.py` | `workspace/templating.py` | 136 |
| `llm.py` | `llm/llm.py` | 477 |
| `catalog.py` | `llm/catalog.py` | 245 |
| `__main__.py` | `herdrplugin/main.py` | 24 |
| `handlers.py` | `herdrplugin/handlers.py` | 160 |
| `digest.py` | `herdrplugin/digest.py` | 35 |
| `config.py` | `herdrplugin/config.py` | 52 |

- Die Produktions-LOC sind physische Zeilen ohne Leer-, Kommentar- und Docstring-Zeilen (AGENTS.md).
- `config.py` liest die `HERDR_*`-Umgebung der Plugin-Handler, und nur `__main__` und `handlers`
  importieren es. Deshalb gehört es zum Plugin, nicht nach oben.
- `templating.py` benutzen nur `initcmd` und `checkcmd`.
- Die Abhängigkeiten zwischen den Paketen bleiben, wie sie sind. Heute importiert z. B. `adapters/opencode`
  `lean_ctx_data_dir` aus `orders/orderlog`, und `llm` liest `providers.store`. A0 führt keine
  Schichtregel ein und prüft keine.

## 3. Importe

- Jeder Import eines verschobenen Moduls bekommt den neuen Pfad:
  - Kopfzeilen-Importe (`from lean_herdr.dispatch import …`);
  - Importe im Funktionsaufruf, von denen es viele gibt (Spec 1.3 der Anbieterwahl: `report` zahlt
    sonst bei jedem Schritt);
  - `from lean_herdr import X`, wo `X` ein verschobenes Modul ist. Aus `from lean_herdr import plan`
    wird `from lean_herdr.plan import plan`. Ohne diese Änderung bekäme der Aufrufer das Paket statt
    des Moduls, und der Fehler zeigte sich erst beim ersten Attributzugriff.
- Zeichenketten mit Modulpfaden:
  - `cli.VERBS`: `dispatch` → `lean_herdr.workers.dispatch`, `llm` → `lean_herdr.llm.llm`, `models` →
    `lean_herdr.llm.catalog`, `plan` → `lean_herdr.plan.plancmd`, `plugin` →
    `lean_herdr.herdrplugin.main`, `report` → `lean_herdr.orders.report`, `workspace` →
    `lean_herdr.workspace.workspace`. `providers` bleibt.
  - `herdrplugin/main.py` lädt die Handler per `importlib.import_module("lean_herdr.handlers")`
    (`__main__.py:39`). Daraus wird `"lean_herdr.herdrplugin.handlers"`.
  - `monkeypatch.setattr("lean_herdr.…")`, `patch("lean_herdr.…")` und `importlib.import_module` in den
    Tests. Im Stand vom 2026-09-27 sind das rund 250 Stellen.
- Zyklen, die heute Importe im Funktionsaufruf umgehen (`dispatch` ↔ `plancmd`, `planrun` → `dispatch`),
  bleiben so. Der Umzug schafft keinen neuen, bis auf den in §5 gelösten.
- Pfade mit Schrägstrich:
  - `tests/test_language.py:168` prüft `"lean_herdr/bus.py" in rels` (aus `git ls-files`). Das wird im
    Commit `adapters` zu `"lean_herdr/adapters/bus.py"`.
  - `lean_herdr/llm.py` in `test_llm.py:35`, `:366`, `:398`, `:552` und `lean_herdr/digest.py` in
    `test_digest.py:17`, `:31` sind Testdaten (Diffstat-Zeilen), keine Verweise auf den Ort. Sie bleiben
    unverändert.
- **Nachweis nach dem Umzug**, jede Suche mit `ctx_search` über `lean_herdr/` und `tests/`, und jede
  findet nichts:
  1. Alte Punkt-Pfade, direkt hinter `lean_herdr.`:
     `lean_herdr\.(herdr|opencode|export|openrouter|leanctx|bus|join|worktree|dialogs|orderlog|ordercmd|report|dispatch|planrun|plancmd|initcmd|checkcmd|templating|catalog|handlers|digest|config)\b`.
     Neue Pfade tragen den Paketnamen dazwischen (`lean_herdr.adapters.herdr`) und treffen das Muster
     nicht. Nach jedem Paket-Commit läuft die Suche mit den Modulnamen dieses Pakets.
  2. Die vier Namen, die Paket und Modul teilen, nur in einer gültigen Form:
     `lean_herdr\.(llm|plan|workspace|orders)\b(?!\.(llm|catalog|plan|planrun|plancmd|workspace|initcmd|checkcmd|templating|orders|orderlog|ordercmd|report)\b|\s+import\b)`.
     `from lean_herdr.plan import plan` ist gültig und wird vom `import`-Zweig ausgenommen.
     Ein veralteter Verweis wie `"lean_herdr.llm.prereview_result"` beginnt mit einem neuen
     Paketnamen und würde von Muster 1 nicht erfasst.
  3. Die Import-Falle: `from lean_herdr import [^\n]*\b(herdr|opencode|export|openrouter|leanctx|bus|join|worktree|dialogs|orderlog|orders|ordercmd|report|dispatch|plan|planrun|plancmd|workspace|initcmd|checkcmd|templating|llm|catalog|handlers|digest|config)\b`.
     Bei den meisten Namen fiele ein Rest als ImportError auf. Still bleibt er nur bei `llm`, `plan`,
     `workspace` und `orders`, weil dort das Paket importiert wird. Heute betroffen: `catalog.py:34`,
     `dispatch.py:22`, `test_catalog.py:8`, `test_llm.py:23`, `providers/test_hooks.py:14`,
     `test_handlers.py:9`, `test_workspace.py:13`.
  4. Schrägstrich-Pfade: `lean_herdr/(bus|…|config)\.py` außerhalb der Testdaten oben.

## 4. Plugin und Installation (P5, P6)

**Heute, gemessen 2026-09-27:**
- `uv tool install --reinstall "lean-herdr @ git+file:///…@main"` baut über hatchling ein Wheel mit
  `packages = ["lean_herdr"]`. Alles unter `lean_herdr/` wird mitgeliefert, also auch `templates/` und
  `plugin/herdr-plugin.toml` (geprüft von `test_manifest.py:156`).
- Der Operator verlinkt einmal `herdr plugin link <tool-venv>/…/site-packages/lean_herdr/plugin`
  (INSTALL.md:157).
- `workspace check` vergleicht den Link mit `Path(install["package"]) / "plugin"` (`checkcmd.py:501`).
  `install["package"]` kommt aus `lean_herdr.__file__` (`checkcmd.py:394`).
- Das Manifest ruft nur `lean-herdr plugin <sub>` über den PATH auf. herdr lädt aus dem Verzeichnis
  keinen Python-Code.

**Neu:**
- `lean_herdr/plugin/` behält nur `herdr-plugin.toml`, am selben Pfad. Jeder bestehende
  `herdr plugin link` bleibt nach dem Reinstall gültig, ohne neu zu verlinken. herdr sieht in seinem
  Verzeichnis weder `__init__.py` noch `__pycache__`.
- `checkcmd.py:501`, `INSTALL.md:157` und die drei Tests in `test_checkcmd.py:404-449` bleiben
  unverändert.
- `templating.TEMPLATES` nach P6. Sonst zeigte der Pfad nach dem Umzug auf
  `lean_herdr/workspace/templates`, das es nicht gibt.
- `lean_herdr/__main__.py`:

```python
"""`python -m lean_herdr` -- the plugin handlers, as before the move to herdrplugin/."""

from lean_herdr.herdrplugin.main import main

if __name__ == "__main__":
    raise SystemExit(main())
```

  Der Plan prüft, dass die bisherige Datei auch nichts anderes tut (`__main__.py:46`).
- Nach dem Merge reicht der gewohnte Weg aus INSTALL.md („Updating“). `--reinstall` ersetzt das
  Paketverzeichnis, die alten flachen Module verschwinden also.

## 5. `await_task` nach `workers/awaiting.py` (P7)

- Es ziehen um: `AwaitRequest`, `verdict`, `_worker_root`, `_result_for_state`, `await_task` und die
  Konstanten, die nur sie benutzen. Konstanten, die auch der Bau-Modus benutzt, bleiben in
  `dispatch.py`. Das gilt etwa für `DEFAULT_TIMEOUT_MS`: `dispatch.py:105` sagt, es gebe davon genau eine
  Kopie.
- `awaiting.py` importiert aus `dispatch.py` (etwa `agent_name` und die gemeinsamen Konstanten).
- `dispatch.py` importiert `awaiting` deshalb **nicht** im Kopf, sonst entstünde ein Zyklus. `main()`
  importiert `AwaitRequest` und `await_task` im Aufruf, wie es das Projekt an vielen Stellen tut.
- Folgen für die Tests:
  - Die Spione `monkeypatch.setattr("lean_herdr.dispatch.await_task", …)` (`test_dispatch.py:559`,
    `:625`, `:759`, `:846`, `test_dispatch_await.py:690`) patchen danach
    `lean_herdr.workers.awaiting.await_task`. `main()` liest den Namen erst beim Aufruf aus dem Modul
    und trifft so den Spion.
  - `test_dispatch_await.py` und `test_dispatch_prereview.py` importieren aus `awaiting`.
- `planrun.py:12` importiert `verdict` aus `awaiting`.
- Die Docstring-Verweise `dispatch.verdict()` (`llm.py:185`), `dispatch._worker_root()` (`llm.py:709`)
  und `dispatch._result_for_state()` (`orders.py:78`) nennen `awaiting`.
- `awaiting.py` braucht aus `dispatch.py` nur `agent_name` und `DEFAULT_TIMEOUT_MS` (geprüft im
  Spec-Review). `POLL_INTERVAL_S`, `WAKE_PROMPT` und `VERDICT_RE` benutzt nur der Warte-Code, sie ziehen
  mit um.
- Kein Zeichen der Funktionskörper ändert sich im Commit `awaiting`. Der Plan prüft das mit einem
  Vergleich der Funktionskörper vor und nach dem Umzug, etwa über `ast.get_source_segment`.
- Im späteren Commit `plan` ändert sich in `await_task` der Import im Aufruf
  `from lean_herdr.plancmd import prereview_input` zu `lean_herdr.plan.plancmd`. Das ist eine
  Pfadänderung wie jede andere und kein Bruch von P7.

## 6. Doku und Templates

- `README.md:384` und `:394` bleiben richtig (`lean_herdr/plugin/…`, `lean_herdr/templates/`).
  `README.md:574` nennt `lean_herdr/settings.py`, der Pfad bleibt ebenfalls.
- `templates/config.toml:71` („Read by lean_herdr/llm.py alone“) → `lean_herdr/llm/llm.py`.
  - Das ist eine Template-Änderung. Bestehende Projekte bekommen sie über
    `lean-herdr workspace init --update` und `templates.lock`, wie jede andere Template-Änderung.
  - Die Kopie dieses Repos unter `.lean-ctx/lean-herdr/config.toml` wird im selben Commit mitgezogen.
- Specs und Pläne unter `docs/` sind Aufzeichnungen und werden nicht umgeschrieben (P1).
- Die Regel in AGENTS.md („no `lean_herdr/` file above 800 production LOC“) gilt für jede Datei unter
  `lean_herdr/`, auch in Unterpaketen. Der Wortlaut deckt das schon ab, AGENTS.md bleibt unverändert.

## 7. Tests

**Bestehende Tests:** nur neue Importe und `patch`-Ziele (§3, §5). `test_manifest.py:47`, `:67` und
`:78` importieren `HANDLERS` und `main` aus `lean_herdr.__main__`. Sie ziehen auf
`lean_herdr.herdrplugin.main` um. `test_main_survives_a_missing_handlers_module` patcht
`importlib.import_module` und bleibt sonst gleich.

**Neu** (in `test_manifest.py` bzw. `test_cli.py`):
- `lean_herdr/plugin/` enthält im Checkout genau `herdr-plugin.toml`, also kein `.py` und kein
  `__init__.py`.
- Das gebaute Wheel enthält `lean_herdr/plugin/herdr-plugin.toml` und keine `.py`-Datei unter
  `lean_herdr/plugin/`. Das ist eine Erweiterung von `test_the_wheel_ships_the_templates`
  (`-m integration`).
- Kein Modul mehr liegt flach in `lean_herdr/` außer `__init__`, `__main__`, `cli` und `settings`. Das
  hält die Struktur fest.
- Die Pakete `adapters`, `orders`, `workers`, `plan`, `workspace`, `llm`, `herdrplugin` und `providers`
  haben je ein `__init__.py`. Keines der neuen importiert etwas (P3). Die Liste ist ausdrücklich, damit
  `templates/` und `plugin/` nicht als Pakete gezählt werden.
- `templating.TEMPLATES` existiert und enthält `config.toml`.
- `python -m lean_herdr` deckt schon `test_python_m_from_the_checkout_still_reaches_the_handlers`
  (`test_manifest.py:98`) ab. Der Test bleibt und prüft danach den Einzeiler aus §4.
- `test_cli.py` importiert schon heute jeden Wert aus `VERBS`, das deckt die neuen Pfade ab.

## 8. Umsetzung

- Mit `git mv` verschieben, damit `git log --follow` die Geschichte behält.
- Ein Commit pro Paket, jeder für sich grün:
  1. `adapters`
  2. `orders`
  3. `workers` (Umzug von `dispatch.py`, noch ohne Auslagern)
  4. `awaiting` (Auslagern nach §5)
  5. `plan`
  6. `workspace`
  7. `llm`
  8. `herdrplugin`
  9. die neuen Tests aus §7
- Pro Commit laufen `uv run pytest -q`, `uv run ruff check`, `uv run ruff format --check` und
  `uv run ty check`.
- Der Diff jedes Commits zeigt außer `git mv` nur geänderte Modulpfade (Ausnahmen: §4 `TEMPLATES`, §5,
  §6, §7).

### 8.1 Werkzeuge (lean-ctx, geprüft 2026-09-27)

| Schritt | Werkzeug | Anmerkung |
|---|---|---|
| Wirkungsradius eines Pakets vor dem Umzug | `ctx_impact action=analyze` je Modul | nennt die abhängigen Dateien, gegen die der Nachweis läuft |
| Verschieben | `git mv` über `ctx_shell` | hält die Geschichte |
| Fundstellen alter Pfade | `ctx_search` mit `anchored=true` und den Mustern aus §3 | liefert `LINE:HASH`-Anker für den nächsten Schritt |
| Umschreiben | `ctx_patch` mit `ops[]` über alle Fundstellen eines Pakets, anker-basiert | hash-geprüft, ohne `sed` (unter lean-ctx gesperrt, Befund T-2); `replace_all` pro Datei nur für Pfade, die kein anderer Pfad als Präfix enthält |
| Verweise prüfen | `ctx_refactor action=references` auf verschobene Symbole, etwa `await_task`, `verdict`, `AwaitRequest`, `TEMPLATES` | läuft über `ty server`: lean-ctx startet für Python ein Programm namens `pylsp`, und `.lean-ctx/lean-herdr/bin/pylsp` ist der Wrapper `exec ty server "$@"` (gemessen 2026-09-14: `references` und `definition` gehen). Das Verzeichnis muss **vor** dem Start von lean-ctx vorn im `PATH` stehen. In einem Worker-Pane setzt `dispatch` das. In einer Session von Hand wird sie mit `PATH="$PWD/.lean-ctx/lean-herdr/bin:$PATH"` gestartet. |
| Nachweis | `ctx_search` mit den vier Mustern aus §3, danach die Done-Bar | |

Nicht benutzt:
- `ctx_refactor move_preview` / `move_apply`: verlangt eine laufende JetBrains-IDE
  (`BACKEND_REQUIRED`, gemessen 2026-09-27). Installiert ist nur RustRover, ohne PyCharm.
- `rename` / `rename_apply`: gehen laut der Messung vom 2026-09-14 ebenfalls nur über JetBrains.

**Die vier doppelten Namen:** `lean_herdr.plan` ist ein Präfix von `lean_herdr.plan.plan`. Eine
zweite Ersetzung auf derselben Datei würde ihn also verdoppeln (`lean_herdr.plan.plan.plan`). Für
`llm`, `plan`, `workspace` und `orders` gilt deshalb:
- Umgeschrieben wird nur anker-basiert, jede Fundstelle genau einmal.
- Ein zweiter Durchlauf auf derselben Datei beginnt mit einer neuen `ctx_search`, niemals mit einem
  `replace_all`.

## 9. Abnahme

- `uv run pytest -q` ist grün. Gesammelt werden 2055 Tests plus die aus §7, abgewählt bleiben 12.
- `uv run ruff check`, `uv run ruff format --check` und `uv run ty check` sind grün.
- `uv run pytest -q -m integration tests/test_manifest.py` ist grün (Wheel-Inhalt).
- Keine Datei unter `lean_herdr/` liegt über 800 Produktionszeilen. `workers/dispatch.py` liegt unter
  dem Stand vor A0.
- Die vier Suchen aus §3 finden nichts.
- `ctx_refactor action=references` auf `await_task`, `verdict` und `AwaitRequest` zeigt nur Aufrufer,
  die aus `lean_herdr.workers.awaiting` importieren.
- Nach dem Merge auf `main`:
  - `uv tool install --reinstall "lean-herdr @ git+file:///home/tholo/Scripts/lean-herdr@main"`;
  - `lean-herdr workspace check` meldet keine Plugin-Warnung, der Link ist unverändert;
  - `herdr plugin list` zeigt keine Zeile mit `warning:`;
  - `lean-herdr report --help` und `lean-herdr plan show --help` antworten, ein Worker-Verb läuft also
    aus dem Snapshot.

## 10. Nicht-Ziele

- Umbenennen von Modulen, Funktionen oder Konstanten, außer nach P5 und P7.
- Eine Schichtregel zwischen den Paketen oder ein Test, der sie erzwingt.
- Re-Exporte in `__init__.py` und Shims unter alten Pfaden (P3, P4).
- Das Spiegeln der Paketstruktur in `tests/` (P8).
- Irgendeine Verhaltensänderung, auch keine aus Teil A.
- Das Umschreiben alter Specs und Pläne.
