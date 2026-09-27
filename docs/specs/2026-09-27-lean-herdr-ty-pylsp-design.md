# lean-herdr: ty als `pylsp` über den uv-Einstiegspunkt — Design v1.0

**Datum:** 2026-09-27 · **Status:** abgestimmt, nicht gebaut
**Zweck:** lean-ctx startet seinen Python-Language-Server als `pylsp` ohne Argumente. Heute legt
`workspace init` dafür `.lean-ctx/lean-herdr/bin/pylsp` (`exec ty server "$@"`) ins Projekt, und
`dispatch` stellt das Verzeichnis dem PATH jeder Worker-Pane voran. Die Operator-Session findet den
Wrapper nur, wenn `claude` mit `PATH="$PWD/.lean-ctx/lean-herdr/bin:$PATH"` gestartet wurde; sonst
hat `ctx_refactor` für Python keinen Server. Künftig bringt `uv tool install lean-herdr` ein
`pylsp` mit, das das mitinstallierte `ty` als Server startet — auf jedem PATH, in jeder Session,
ohne separates `uv tool install ty`.
**Refs:**
- `2026-09-14-lean-herdr-plan-design.md` (TP2: `bin/pylsp`, PATH-Voranstellung in `dispatch`)
- `2026-09-27-lean-herdr-pakete-design.md` (A0: Paketstruktur, `adapters/`)
- `2026-09-27-lean-herdr-lauf-befunde-a-design.md` (§5.2 nennt die `PATH`-Zeile in der Pane-Reihenfolge)
**Berührt:**
- `pyproject.toml`, `uv.lock`
- neu: `lean_herdr/adapters/pylsp.py`
- `lean_herdr/workers/dispatch.py` (`WORKER_BIN`, PATH-Zeile)
- `lean_herdr/workspace/templating.py` (`LAYOUT`, `EXECUTABLE`, `RETIRED`, `read_lock`)
- `lean_herdr/workspace/initcmd.py` (`_place`, Stilllegung)
- `lean_herdr/workspace/checkcmd.py` (`install_report`, `lean_md_warnings`, `_template_report`)
- `lean_herdr/templates/bin/pylsp` (entfällt), `lean_herdr/templates/lean-md/lang/python.lmd.md`
- dieses Repo: `.lean-ctx/lean-herdr/bin/pylsp`, `.lean-ctx/lean-herdr/templates.lock.json`,
  `.lean-ctx/lean-md/lang/python.lmd.md`
- `README.md`, `INSTALL.md`
- Tests: `test_plan_templates.py`, `test_initcmd.py`, `test_dispatch.py`, `test_checkcmd_lean_md.py`,
  `test_checkcmd.py`, `test_templating.py`, `test_manifest.py`, neu `test_pylsp.py`

---

## 0. Einordnung

- Läuft vor dem Plan von Teil A. Beide ändern `workers/dispatch.py`; dieser Teil ist klein, und der
  Plan von A ankert danach auf dem Stand ohne PATH-Zeile. Die A-Spec (§5.2) zählt die `PATH`-Zeile
  noch zur Pane-Reihenfolge — der Plan von A lässt sie weg, die Spec bekommt beim Plan einen Vermerk.
- Gewollte Nebenwirkung: lean-ctx nimmt `ty` auch in Python-Projekten ohne lean-herdr als LSP.

## 1. Entscheidungen

| # | Entscheidung |
|---|---|
| Y1 | `[project.scripts]` bekommt `pylsp = "lean_herdr.adapters.pylsp:main"`. `uv tool install` legt es nach `~/.local/bin`, neben `lean-herdr`. |
| Y2 | `ty==0.0.80` wird Laufzeit-Abhängigkeit (`[project].dependencies`) und verlässt die Dev-Gruppe: ein Pin, eine Version für `uv run ty check` und den Server. `uv tool install` installiert `ty` damit in jede Tool-venv mit — auch wenn im System keins liegt. |
| Y3 | `main()` startet `ty` aus dem Programmverzeichnis des eigenen Interpreters (`sysconfig.get_path("scripts")`), nie aus dem PATH. Ein `ty` im System (etwa `uv tool install ty`, heute 0.0.84) stört nicht: lean-herdr legt kein `ty` nach `~/.local/bin`, also keine Kollision, und der Server bleibt auf dem Pin. Gemessen 2026-09-27: in der Projekt-venv ist das `.venv/bin/ty`, vorhanden. |
| Y4 | `main()` ersetzt den Prozess per `os.execv(ty, [ty, "server", *sys.argv[1:]])` — stdin/stdout des LSP gehören danach `ty`. Fehlt `ty` dort: eine Zeile auf stderr (`pylsp: <pfad> is missing -- reinstall lean-herdr, see INSTALL.md`), Exit 127. |
| Y5 | `dispatch` stellt keinen PATH mehr voran: `WORKER_BIN` und `path_line` entfallen, vor dem Agenten läuft nur noch `launch.setup`. |
| Y6 | `bin/pylsp` verlässt `LAYOUT`; `EXECUTABLE` und das `chmod` in `initcmd._place` entfallen mit ihm (kein zweites ausführbares Template). |
| Y7 | Stilllegung statt `lock_malformed`: `templating.RETIRED = frozenset({".lean-ctx/lean-herdr/bin/pylsp"})`. Bestehende Projekte tragen den Eintrag im Lock (§3). |
| Y8 | `check` prüft den Einstiegspunkt statt `ty` im PATH (§4). |

## 2. Der Einstiegspunkt

`lean_herdr/adapters/pylsp.py`, ein Modul, eine Funktion:

```python
def main() -> None:
    ty = Path(sysconfig.get_path("scripts")) / "ty"
    if not ty.is_file():
        print(f"pylsp: {ty} is missing -- reinstall lean-herdr, see INSTALL.md", file=sys.stderr)
        raise SystemExit(127)
    os.execv(ty, [str(ty), "server", *sys.argv[1:]])
```

Kein Import aus dem übrigen Paket: Der Server startet bei jeder Code-Navigation, und nichts davon
braucht `settings` oder `cli`.

## 3. Stilllegung von `bin/pylsp`

- **`read_lock`** akzeptiert `files`-Schlüssel aus `LAYOUT`-Zielen **und** `RETIRED`. Alles andere
  bleibt `LockError` wie heute.
- **`init --update` und `init --force`** gehen nach dem Legen der Templates jeden stillgelegten
  Eintrag im Lock durch:
  - Datei fehlt → Eintrag weg.
  - Datei ist kein Symlink, ihr sha256 gleicht dem Lock-Eintrag → Datei löschen, Eintrag weg; sie
    steht im Bericht unter `removed`.
  - sonst (von Hand geändert, Symlink auf dem Weg) → Datei bleibt, Eintrag weg; sie steht im Bericht
    unter `skipped`.
  Ein leeres `bin/`-Verzeichnis bleibt stehen (git kennt es nicht).
- **`removed`** ist ein neuer Schlüssel der `workspace_init`-Antwort, immer vorhanden (sortierte
  Liste, leer, wenn nichts ging), im Erfolgsfall wie im Zweig `init_stopped`. Die Stilllegung läuft
  auch nach einem Stopp mitten in `_lay_templates`, vor `write_lock`.
- **`init` ohne Flag** lässt stillgelegte Einträge und Dateien unangetastet; `_lay_templates` reicht
  unbekannte Einträge schon heute unverändert durch (`entries = dict(files)`), neuer Code ist dafür
  nicht nötig.
- **Lock nicht lesbar** (`lock_blocked`, Symlink): Es gibt keine stillgelegten Einträge, `init`
  räumt nichts. `check` meldet eine stillgelegte Datei dann als „edited or unknown“ — gewollt, die
  Hand des Operators entscheidet.
- **`check`** (`_template_report`): Für jede stillgelegte Datei, die noch da ist, eine Warnung —
  - Lock-Eintrag gleicht der Datei: `<pfad> is retired: lean-herdr workspace init --update removes it`
  - sonst: `<pfad> is retired and was edited or is unknown -- delete it by hand`
- **Dieses Repo** läuft im Zuge der Umsetzung selbst `init --update`: `bin/pylsp` und sein
  Lock-Eintrag verschwinden, `lang/python.lmd.md` wird neu gerendert. Das Löschen per `git rm`
  landet im selben Commit wie die Lock-Änderung (sonst scheitert
  `test_templates.py::test_this_repository_carries_its_lock` dazwischen). `init --update` ruft auch
  `_install_lean_md(refresh=True)` — Änderungen an den Skills im Diff sind erwartet und werden
  gesichtet, nicht blind committet.

## 4. `check`

- **`install_report`** prüft zusätzlich, analog zu `lean-herdr`:
  - `which("pylsp")` fehlt → `pylsp is not on PATH -- lean-ctx has no Python language server; reinstall lean-herdr, see INSTALL.md`
  - löst auf einen Pfad außerhalb der Tool-venv auf → `` `pylsp` on PATH resolves to <pfad>, outside <base> -- another language server shadows lean-herdr's ty ``
  - `<base>/bin/ty` fehlt → `ty is missing from <base>/bin -- pylsp cannot start; reinstall lean-herdr`
  `<base>` ist der vorhandene Seam `prefix` (Default `sys.prefix`); in einer Linux-venv ist
  `<base>/bin` genau das, was `sysconfig.get_path("scripts")` in §2 liefert. `which` ist der
  vorhandene Seam, der jetzt auch nach `pylsp` gefragt wird. Die Prüfungen laufen nur, wenn die
  Installation eine Tool-venv ist (`tool` wahr); in einer Entwicklungs-venv meldet
  `install_report` schon „no uv tool venv“.
- **`lean_md_warnings`**: Die Zeile `ty is not on PATH -- …bin/pylsp…` entfällt.

## 5. Doku

- `INSTALL.md`: Die Tabellenzeile `ty` entfällt. Die Zeile `lean-herdr` nennt beide Einstiegspunkte
  (`lean-herdr`, `pylsp`) und den Satz „`ty` kommt als Abhängigkeit mit; kein eigenes
  `uv tool install ty`“. Hinweis: Ein schon installiertes python-lsp-server als uv-Tool belegt
  `pylsp`, `uv tool install` verweigert dann — erst jenes entfernen.
- `README.md` (§ Templates, heute Zeilen 401 und 411): `bin/pylsp` fällt aus der Liste; ein Satz, dass
  `pylsp` mit der Installation kommt.
- `templates/lean-md/lang/python.lmd.md` Zeile 10: lean-ctx startet `pylsp`, das lean-herdr installiert
  und das `ty server` startet.

## 6. Tests

- `test_pylsp.py`:
  - `main` ruft `os.execv` mit `<scripts>/ty` und `["…/ty", "server", *argv]` (`os.execv`,
    `sysconfig.get_path` und `sys.argv` gestubbt; `ty` als Datei in `tmp_path`)
  - fehlendes `ty` → Exit 127, die Zeile auf stderr, kein `execv`
- `test_manifest.py`: `ENTRY_POINT` (geprüft in
  `test_the_entry_point_still_points_at_a_callable_main`) bekommt den Eintrag
  `pylsp = "lean_herdr.adapters.pylsp:main"`; dessen `importlib`/`callable`-Prüfung deckt dann auch
  ihn. Neu: `ty==0.0.80` steht unter `dependencies`, nicht in der Dev-Gruppe.
- `test_dispatch.py`, drei Tests hängen an der PATH-Zeile:
  - `test_the_worker_bin_is_exported_in_the_pane_before_the_agent_starts` wird ersetzt: mit
    vorhandenem `.lean-ctx/lean-herdr/bin` tippt `dispatch` keine `export PATH`-Zeile.
  - `test_a_failed_path_export_starts_no_agent` entfällt; `pane_run_failed` deckt weiter
    `test_a_failed_password_line_starts_no_server_and_no_agent`.
  - `test_the_path_line_comes_first_then_the_password_then_the_server` wird zu: erst die
    Passwort-Zeile, dann die Server-Zeile.
  - Die Kommentare an `WORKER_BIN` und an der PATH-Zeile gehen mit dem Code.
- `test_templating.py`: `read_lock` akzeptiert einen `RETIRED`-Schlüssel; ein anderer fremder
  Schlüssel bleibt `LockError`.
- `test_initcmd.py`: `test_init_makes_pylsp_executable` entfällt. Neu: `--update` löscht die
  unveränderte stillgelegte Datei und den Eintrag; lässt eine geänderte liegen und streicht den
  Eintrag; ohne Flag bleibt beides; Datei fehlt → nur der Eintrag geht.
- `test_checkcmd.py`: die drei Warnungen aus §4 und die zwei aus §3; keine davon bei gesunder
  Installation. Gesund heißt: Die Fixture `prefix_with` legt neben `bin/lean-herdr` auch
  `bin/pylsp` und `bin/ty` an, sonst kippt
  `test_a_snapshot_reached_through_a_symlink_on_path_warns_about_nothing`.
- `test_checkcmd_lean_md.py`: `test_no_ty` entfällt.
- `test_plan_templates.py`: die beiden `pylsp`-Tests entfallen, mit ihnen der Import von
  `EXECUTABLE` (und `os`, falls sonst ungenutzt); der Modul-Docstring verliert „pylsp“.
- Die Byte-Gleichheit Template ↔ eigene Kopie (`test_templates.py`) hält, weil dieses Repo §3 durchläuft.

## 7. Abnahme

- Tests, `ruff check`, `ruff format --check`, `ty check` grün.
- **M1 frische Installation ohne System-`ty`:** `uv tool install` des Branches mit eigenem
  `UV_TOOL_DIR` und `UV_TOOL_BIN_DIR` im Scratchpad. Danach: `<tool-venv>/bin/ty --version` meldet
  0.0.80; `<bin>/pylsp` beantwortet ein LSP-`initialize` auf stdin (Prozess läuft, Antwort kommt).
- **M2 Operator-Session:** nach Merge und `uv tool install --reinstall` zeigt `lean-ctx doctor`
  unter „LSP“ für Python `~/.local/bin/pylsp` (diese Zeile gibt es, gesehen 2026-09-27 mit dem
  Projekt-Wrapper); in einer ohne `PATH=…` gestarteten Session liefert `ctx_refactor references`
  Fundstellen.
- `lean-herdr workspace check` in diesem Repo: keine der Warnungen aus §3/§4.
