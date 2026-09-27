# lean-herdr: Befunde des FastAPI-Laufs, Teil A — ein Workspace pro Lauf, Lebensdauer der Worker — Design v1.0

**Datum:** 2026-09-27 · **Status:** abgestimmt, nicht gebaut
**Zweck:** Die Befunde des FastAPI-Laufs beheben, die im Workspace-Layout und in der Lebensdauer der
Worker liegen:
- Die Agenten eines Laufs verteilen sich über viele Workspaces, und die Panes werden unlesbar schmal
  (C-2).
- `await_task` bemerkt einen verschwundenen Worker nicht (C-3).
- Ein opencode-Server überlebt seinen geschlossenen Pane und arbeitet weiter (C-4).

**Refs:**
- `docs/runs/2026-09-21-lean-herdr-fastapi-run-befunde.md` (Befund-IDs)
- `2026-09-24-lean-herdr-lauf-befunde-c-design.md` (§0: Aufteilung, Layout-Vorgabe; §7: `bound`)
- `2026-09-24-lean-herdr-lauf-befunde-b-design.md` (§10: Layout und Lebensdauer sind Teil A)
- `2026-09-27-lean-herdr-pakete-design.md` (Teil A0: Paketstruktur, alle Pfade hier sind die nach A0)

**Berührt:**
- `workers/layout.py` (neu), `workers/dispatch.py`, `workers/awaiting.py`
- `adapters/opencode.py`, `adapters/worktree.py`, `adapters/herdr.py`, `adapters/dialogs.py`
- `providers/observe.py` (`_forget_files`)
- nur falls M6 es verlangt: `plan/plancmd.py`, `llm/llm.py`
- `workspace/workspace.py`, `workspace/checkcmd.py`, `herdrplugin/handlers.py`, `settings.py`
- `templates/roles/orchestrator.md`, `templates/opencode.jsonc`, `templates/claude/orchestrator.json`,
  `templates/config.toml`
- `README.md`, `INSTALL.md`
- Tests

**Löst ab** (ohne die Dateien umzuschreiben): „ein Workspace pro Branch“ in
`2026-09-01-lean-herdr-design.md` (Worktree-Schicht), `2026-09-03-lean-herdr-workspace-start-design.md`
§2.1 und `2026-09-15-lean-herdr-abnahme-haerten-design.md` §5.

---

## 0. Einordnung

- Teil A ist der letzte der Folge C → B → A (C-Spec §0). C und B sind umgesetzt.
- A setzt auf A0 auf: Der Plan von A entsteht erst auf dem `main` nach dem Merge von A0, damit seine
  Code-Anker auf die neuen Pfade zeigen.
- Die Layout-Vorgabe stammt vom Operator (2026-09-24): ein Workspace pro Lauf, drei Spalten, links
  `orch`, in der Mitte die übrigen Agenten untereinander (Lesbarkeit nicht nötig), rechts die Reviewer
  untereinander (müssen lesbar sein).

## 1. Entscheidungen

| # | Entscheidung |
|---|---|
| A1 | Ein Workspace pro Lauf, aufgelöst nach §2.6: der Workspace, in dem `orch` läuft, sonst der des Projekt-Roots, sonst ein neuer mit Gerüst. `dispatch` landet immer dort, auch mit `--worktree` und auch, wenn der Aufrufer in einem anderen Workspace sitzt. `herdr worktree open` entfällt, ein Worktree liefert nur noch den `cwd` des Panes. |
| A2 | Das Gerüst `[orch | Platzhalter Mitte | Platzhalter rechts]`, etwa 30/20/50 der Breite, entsteht bei `workspace up` und auf dem Tastenweg (§2.2). |
| A3 | Rechts steht jede Rolle hinter einer Arbeit, deren Name `review` als Bestandteil zwischen Bindestrichen trägt (`"review" in work.split("-")`): `review`, `plan-review`, `review-final`, also `reviewer`, `plan-reviewer`, `final-reviewer`. In der Mitte steht jede andere Rolle. Kein neuer Config-Schlüssel. |
| A4 | Platzieren: Der erste Agent einer Spalte teilt ihren Platzhalter nach unten, danach schließt der Platzhalter. Jeder weitere teilt den höchsten Pane der Spalte nach unten. Schließt der letzte Pane einer Spalte, entsteht vorher ein neuer Platzhalter. Jede Spalte hat so immer mindestens einen Pane. |
| A5 | Die Spalte eines bestehenden Panes folgt aus der Geometrie (§2.3), nicht aus Namen. Weicht das Layout ab, teilt `place` den größten Pane und meldet `layout: "degraded"`. |
| A6 | Layout lesen und teilen läuft unter `flock` auf `<state_dir>/layout.lock`, höchstens 10 s, sonst `layout_busy`. |
| A7 | Worker-Panes bleiben bis zum Teardown ihres Branches und werden wie heute per `/clear` wiederverwendet. Der neue Befehl `lean-herdr dispatch close --worktree <branch>` schließt sie und ersetzt `herdr workspace close` im Teardown von `orch` (§3.3). |
| A8 | `await_task` meldet `agent_gone`, sobald `order.to_agent` in zwei aufeinanderfolgenden gültigen Runden in `herdr agent list` fehlt. `orch` eskaliert und baut nichts selbst nach (§4). |
| A9 | Die Lebensdauer von `opencode serve` hängt am Pane: eine Schutzzeile nach `serve_line` mit `.pid`-Datei und `EXIT`-Trap, auch für den Server von `orch`, dazu `reap` als Netz in Python (§5). |
| A10 | `direction` und `ratio` wirken für keine Rolle mehr, auch nicht für den Orchestrator. Sie bleiben gültige Schlüssel, damit keine Config bricht, und `workspace check` warnt, wenn sie gesetzt sind. `focus` bleibt. |
| A11 | Neun Annahmen werden gemessen, bevor Code entsteht (§7). Fällt eine anders aus, wird ihr Punkt angepasst. |

## 2. C-2 · Das Layout (A1–A6)

### 2.1 Heute

- `dispatch --worktree B` ruft `ensure_worktree` auf: `wt switch`, dann `herdr worktree open`
  (`worktree._open_workspace`). Das ergibt einen Workspace pro Branch, und jeder bringt eine leere
  Root-Shell mit.
- `anchor_pane` nimmt irgendeinen Pane dieses Workspaces, und der Worker teilt ihn mit der `direction`
  seiner Rolle, Standard `right`.
- Ohne `--worktree` teilt `dispatch` den Workspace des Aufrufers (`--current`).
- Im Lauf entstanden so sieben Workspaces. In w5 standen fünf Panes nebeneinander, und das opencode-TUI
  des Reviewers brach jedes Wort um.

**Wofür der Workspace pro Branch da war, und was ihn ersetzt:**

| Zweck (`anchor_pane`, Docstring) | Neu |
|---|---|
| Teardown in einem Schritt: `herdr workspace close` schloss alle Panes des Branches, ein Worker im Workspace von `orch` bliebe als Waise stehen | `dispatch close --worktree B` schließt genau die Panes der Agenten des Branches, samt Servern (§3.3) |
| Der Worktree als Arbeitsverzeichnis | jeder Pane bekommt den Worktree-Pfad direkt beim Split als `--cwd`; isoliert ist ein Worker durch sein Verzeichnis, nicht durch seinen Workspace |

Der Workspace bleibt damit nur eine Anzeige-Einheit. Jedes Projekt hat seinen eigenen, weil
`find_workspace(root)` am Repo-Root hängt.

### 2.2 Das Gerüst

`layout.build_skeleton(herdr, workspace_id, *, cwd, env) -> SkeletonResult` baut das Gerüst in einem
Aufruf, **bevor** `orch` startet, und gibt den Pane zurück, in dem `orch` starten soll:

1. Das Gerüst entsteht nur in einem Workspace mit **genau einem** Pane. Dieser Pane ist R.
2. R nach rechts teilen: `[R | X]`.
3. R noch einmal nach rechts teilen, mit `cwd` und `env` von `orch` (heute `workspace.py:273`:
   `LEAN_CTX_TOOL_PROFILE`, `LEAN_CTX_ROLE`, `launch.env`): `[R | Y | X]`.
4. `pane swap` Y ↔ R: `[Y | R | X]`. Getauscht werden zwei Shells, noch läuft dort kein Agent.
5. `pane rename`: Y bekommt `lean-herdr: orch`, R `lean-herdr: agents`, X `lean-herdr: reviewers`.
6. Die Antwort nennt Y. `start_orchestrator` startet `orch` darin wie heute („nie im Root-Pane“ bleibt
   wahr: Y ist ein geteilter Pane).

- Die `--ratio`-Werte für 30/20/50 legt M2 fest.
- Läuft `orch` schon (`already_running`), wird nichts umgebaut.
- **Hat der Workspace mehr als einen Pane**, entsteht kein Gerüst. Trägt ein Pane das Label
  `lean-herdr: orch` und läuft darin kein Agent (ein Gerüst ohne `orch`, §2.6, oder ein beendeter
  `orch`), startet `orch` dort. Sonst wird der erste Pane des Workspaces geteilt, wie heute
  `anchor_pane`, und das Ergebnis trägt `layout: "degraded"`.
- Ein Workspace **ohne** Pane ergibt `no_anchor_pane` wie heute.
- Scheitert `swap`, startet `orch` trotzdem in Y, eben in der Mitte: `ok: true`, `layout: "degraded"`.
- Der Tastenweg (`handle_bootstrap`) nimmt dieselbe Funktion für den Workspace, in dem die Taste
  gedrückt wurde. §2.6 sorgt dafür, dass danach auch `dispatch` diesen Workspace nimmt.
- `anchor_pane` zieht aus `adapters/worktree.py` nach `workers/layout.py` um und bleibt für diesen Fall.

### 2.3 Spalten erkennen

- Split nach unten ändert nur Höhen (M4). Alle Panes einer Spalte teilen deshalb dieselbe `x`-Koordinate
  aus `herdr pane layout`.
- Nach A4 hat jede Spalte immer mindestens einen Pane. Ein Workspace nach dem Gerüst hat also genau drei
  Gruppen gleicher `x`, von links nach rechts `orch`, Mitte und rechts.
- Die linke Gruppe muss den Pane von `orch` (oder den Slot `lean-herdr: orch`) enthalten. Sonst gilt das
  Layout als abweichend.
- Platzhalter werden an ihrem Label erkannt (M8).
- Der „höchste Pane“ einer Spalte ist der mit dem größten `rect.height`, bei Gleichstand der untere.
- **Welcher Tab:** `herdr pane layout` kennt nur `--pane` und liefert den Tab dieses Panes. Gelesen wird
  immer mit dem Pane von `orch` bzw. dem Slot, also im Tab von `orch`. Andere Tabs des Workspaces (im Lauf
  der zweite Tab mit dem Zed-Daemon) bleiben unberührt.
- Ist der Tab gezoomt (`zoomed: true`), hängt das Verhalten an M9: Liefert `pane layout` dann die echten
  Rechtecke, bleibt alles gleich, sonst gilt das Layout als abweichend. lean-herdr hebt keinen Zoom auf.

### 2.4 Platzieren und Freigeben

`layout.place(herdr, workspace_id, column, *, cwd, env) -> PlaceResult` mit Pane-ID oder Fehler, unter der
Sperre:

1. `pane layout` lesen und die Spalten nach §2.3 bilden.
2. Genau drei Gruppen:
   - Ist der einzige Pane der Spalte ein Platzhalter: ihn nach unten teilen (neuer Pane mit `cwd` und
     `env`), dann den Platzhalter schließen. Scheitert das Schließen, bleibt er stehen, und das Ergebnis
     trägt `layout_note`.
   - Sonst den höchsten Pane der Spalte nach unten teilen, auf halber Höhe.
3. Layout abweichend (nicht genau drei Gruppen, oder `orch` nicht links): den größten Pane nach Fläche
   teilen, außer dem Pane von `orch`, nach rechts, wenn er mehr als doppelt so viele Spalten wie Zeilen
   hat, sonst nach unten. Das Ergebnis trägt `layout: "degraded"`.

`layout.release(herdr, workspace_id, panes) -> ReleaseResult`, unter der Sperre:
- Für jeden Pane: Ist er der letzte seiner Spalte, wird er zuerst nach unten in einen neuen Platzhalter
  mit dem Label der Spalte geteilt. Dann wird der Pane geschlossen.
- Ein Pane, der schon fehlt, zählt als geschlossen.
- In einem Layout ohne drei Gruppen wird ohne Platzhalter geschlossen.

`layout.column_for(role, work_roles) -> "middle" | "right"` nach A3.

`find_workspace` zieht aus `workspace/workspace.py` nach `workers/layout.py`. `workspace.py` importiert
schon aus `dispatch.py` (`workspace.py:27`), und `dispatch` braucht die Funktion jetzt auch. Im Modul
`workspace` bliebe sonst ein Zyklus.

### 2.5 Sperre

- `fcntl.flock` auf `<state_dir>/layout.lock`, also im Zustandsverzeichnis des Repos (`state_dir(root)`),
  mit einer Frist von 10 s. Danach gibt es `layout_busy`, und nichts wird geteilt.
- Stirbt ein Prozess mit der Sperre, gibt der Kernel sie frei.
- Das deckt die parallelen Dispatches aus Phase 2 ab (Lauf-Spec F3).

### 2.6 Der Workspace des Laufs

`layout.run_workspace(herdr, root, *, settings) -> RunWorkspace` (Workspace-ID und Anker-Pane), in dieser
Reihenfolge:

1. **`orch` läuft:** Sein Eintrag in `herdr agent list` nennt `workspace_id` und `pane_id`. Der Anker
   ist der Pane von `orch`. Das deckt auch den Tastenweg: `orch` sitzt dort, wo die Taste gedrückt
   wurde, und jeder `dispatch` folgt ihm.
2. **Kein `orch`, aber ein Workspace für `root`:** `find_workspace(root)` wie heute (erst
   `worktree.checkout_path`, dann `cwd` eines Panes). Anker ist der Slot `lean-herdr: orch`, wenn es ihn
   gibt, sonst der erste Pane.
3. **Weder noch:** `create_workspace` und `build_skeleton` ohne `orch`. Der Slot bleibt eine Shell mit dem
   Label `lean-herdr: orch`. So bekommt ein Projekt ohne eigenen `orch`, etwa `lh-controller` im
   FastAPI-Lauf mit einem Supervisor von außen, trotzdem das Layout. Ein späteres `workspace up` startet
   `orch` im Slot (§2.2).

`dispatch` nimmt immer diese Funktion. `start_orchestrator` nimmt Schritt 2 und 3, weil es selbst `orch`
startet.

## 3. Dispatch, Schließen, Teardown (A1, A7)

### 3.1 `dispatch --work W [--worktree B]`

1. Ziel ist `layout.run_workspace(root)` (§2.6), mit dem kanonischen Haupt-Checkout als `root`. Scheitert
   das Anlegen, gibt es `no_run_workspace` mit herdrs Fehlertext.
2. `--worktree B`: `adapters/worktree.ensure_worktree` legt ihn per `wt switch` an oder findet ihn in
   `herdr worktree list`. Das Ergebnis ist nur noch ein Pfad. `_open_workspace` entfällt, ebenso
   `WorktreeOpenFailed` und der Fehler `worktree_open_failed`. `anchor_pane` zieht nach `layout.py` (§2.2).
3. Einen bestehenden Agenten gleichen Namens verwendet `dispatch` wie heute per `/clear` wieder. Sein
   Pane bleibt, wo er ist.
4. Vor einem neuen Agenten läuft `opencode.reap()` ohne Namen (§5.3): Es beendet nur Server, deren Shell
   tot ist.
5. Ein neuer Agent bekommt seinen Pane aus `layout.place(column_for(role))`. Danach bleibt der Ablauf wie
   heute: `PATH`-Zeile, `launch.setup`, bei opencode `serve_line` und direkt danach `guard_line` (§5.2),
   dann der Start.

### 3.2 `dispatch --await`

Wie heute, dazu `agent_gone` nach §4.

### 3.3 `dispatch close --worktree B`

1. Die Kandidaten sind die exakten Namen `agent_name(role, B, settings=<Rolle>)` für jede Rolle aus
   `work_roles` und jede Rolle mit einem Abschnitt `[roles.<role>]`. So ist auch ein Worker erfasst, der
   über einen Rollennamen statt einer Arbeit gebaut wurde. Kein Suffix-Vergleich: `-x` träfe
   `builder-x` und `builder-feat-x` zugleich.
2. Getroffen sind die Kandidaten, die in `herdr agent list` stehen.
3. Hat einer von ihnen einen offenen Auftrag im Auftragsprotokoll, gibt es `open_orders` mit den IDs, und
   nichts wird geschlossen. Gefunden wird das wie in `report` (`_folded`, `newest_open`): alle Aufträge
   des Repos falten (`orders.fold`), `to_agent` unter den Getroffenen, `Order.is_open`
   (`orders.py:109-111`). Ein offener Auftrag nach `agent_gone` oder aus einem abgebrochenen Lauf
   blockiert also den Teardown, bis ihn jemand mit `lean-herdr dispatch cancel` schließt. Die Antwort
   nennt diesen Befehl.
4. Sonst zuerst `layout.release` für ihre Panes, danach `reap(agents=<Getroffene>, force=True)`. Die
   Reihenfolge ist Absicht: Vor dem Schließen leben Shell und Agent noch, und die Waisenregel aus §5.3
   griffe nicht. `force` beendet die Server der genannten Agenten auch dann, wenn ihre Shell noch lebt,
   aber nur nach der `cmdline`-Prüfung. Hängt das Ende eines Servers am Trap und läuft der nicht (M1),
   räumt `force` ihn trotzdem ab.
5. Die Antwort nach Hauskontrakt, eine JSON-Zeile mit Exit 0:
   `{"ok": true, "closed": [{"agent": …, "pane": …}], "reaped": [...]}`.
6. Ohne getroffene Agenten: `ok: true`, `closed: []`. Der Befehl ist idempotent.

`missing_flags` verlangt für `close` genau `--worktree`.

### 3.4 Teardown von `orch`

`templates/roles/orchestrator.md`, „Teardown and merge“:

| Einzel-Task | Plan |
|---|---|
| 1. Verdikt prüfen | – |
| 2. `herdr worktree list --cwd <repo_root>` → `path` des Branches | 1. dasselbe |
| 3. `wt -C <path> step squash --stage none --yes` | – |
| 4. `wt -C <path> merge main --yes --no-commit --no-remove` | 2. dasselbe |
| 5. `lean-herdr dispatch close --worktree <branch>` | 3. dasselbe |
| 6. `wt -C <repo_root> remove <branch> --yes` | 4. dasselbe |

- Scheitert Schritt 3 oder 4, endet der Teardown dort, wie heute.
- Scheitert Schritt 5 (auch mit `open_orders`), entfällt Schritt 6, und `orch` eskaliert mit dem Text
  der Antwort. Die Panes würden sonst ihren `cwd` verlieren.
- `esc=` setzt `orch` per `herdr workspace report-metadata` auf den Workspace des Laufs. Die ID ist
  `$HERDR_WORKSPACE_ID`, die herdr in jeden Pane legt, also auch in den von `orch`. Das gilt auch für den
  allgemeinen Abschnitt „Escalation“ (`orchestrator.md:294-299`), der die ID heute aus
  `open_workspace_id` liest. Die Erwartung in `test_role_prohibitions.py:351` ändert sich mit.
- Eskalationsliste: „a failed `herdr workspace close`“ wird zu „a failed `lean-herdr dispatch close`“,
  und `agent_gone` kommt dazu (§4). Bei `open_orders` nennt die Eskalation `lean-herdr dispatch cancel`.
- Die Zeile „Of `herdr` you run `worktree list`, `workspace close` and `workspace report-metadata`“
  verliert `workspace close`.

**Rechte.**
- `templates/opencode.jsonc`, Agent `orchestrator`: `"herdr workspace close *"` entfällt.
  `lean-herdr dispatch close` fällt unter die bestehende Freigabe `"lean-herdr dispatch *"`
  (`opencode.jsonc:38`).
- `templates/claude/orchestrator.json`: Der Plan prüft, ob dort ein `herdr workspace close` steht, und
  nimmt es heraus.

## 4. C-3 · `agent_gone` (A8)

**Heute.** `await_task` (`workers/awaiting.py`) prüft in jeder Runde über `blocked_dialog`, ob der
Worker vor einem Dialog wartet. Ob er noch existiert, prüft es nie. Ein geschlossener Pane endete im Lauf
nach der Frist mit `no_reply`.

**Neu.**
- In jeder Runde liest `await_task` die Agentenliste einmal und gibt sie auch an die Dialog-Prüfung
  weiter, also kein zweiter Aufruf. `blocked_dialog` (`adapters/dialogs.py`) bekommt dazu einen
  Parameter `listing`.
- Eine Runde ist gültig, wenn herdr geantwortet hat. `Herdr.agent_list()` macht aus einem toten Socket
  (`{}`) eine leere Liste (`herdr.py:310-312`), wie `workspace_list()`. `await_task` und `reap` lesen
  deshalb roh (`herdr.run("agent", "list")`), so wie `start_orchestrator` es für `workspace list` tut.
  Eine Runde ohne Antwort zählt nicht (M5).
- Fehlt `order.to_agent` in zwei aufeinanderfolgenden gültigen Runden, endet das Warten mit
  `order_result(False, task_id, state=…, error="agent_gone")`.
  - Findet `opencode.last_error` einen Fehler in der Session, kommt er als `detail` dazu. So wird ein
    Absturz von einem geschlossenen Pane unterscheidbar.
  - `reap` läuft für genau diesen Agenten.
  - `bound` steht wie bei jedem anderen Ausgang dabei (C-Spec §7).
- Ein Auftrag, dessen Worker nie gebaut wurde, endet ebenso mit `agent_gone`, statt bis zur Frist zu
  warten.

**`orch`.**
- `agent_gone` kommt in die Eskalationsliste von `roles/orchestrator.md`.
- `orch` baut keinen Worker nach und wartet nicht erneut. Ein geschlossener Pane ist fast immer ein
  Eingriff eines Menschen, und der Mensch entscheidet.
- Die Eskalation nennt den Weg zurück: `lean-herdr dispatch --work <work> --worktree <branch>` baut
  einen Worker gleichen Namens, und `report next` gibt ihm den offenen Auftrag (Befund C-3).

## 5. C-4 · Lebensdauer von `opencode serve` (A9)

### 5.1 Heute

- `serve_line` startet `opencode serve --hostname 127.0.0.1 --port <p> > /dev/null 2>&1 &` als
  Hintergrundjob der Pane-Shell (`adapters/opencode.py`).
- Die Session läuft im Server, das TUI ist nur ein Client. Im Lauf schloss der Operator den Pane des
  Reviewers, der Server arbeitete weiter, und der Review wurde sieben Minuten später fertig.
- Warum zsh den Job nicht per HUP beendet hat, ist offen (M1).

### 5.2 Die Schutzzeile

Direkt nach `serve_line` tippt lean-herdr `opencode.guard_line(agent, port)` in die Pane-Shell. Das
geschieht in `_first_session`, das Worker und `orch` teilen. Auch der Server von `orch` ist damit
geschützt:

```sh
lh_srv=$!; printf '%s %s %s\n' "$lh_srv" "$$" <port> > '<files_dir>/<agent>.pid'; trap 'kill "$lh_srv" 2>/dev/null' EXIT
```

- Die Zeile besteht nur aus POSIX und Builtins: `printf`, Umleitung, `trap`, `kill`, `$!`, `$$`.
- Die Pane-Shell ist das interaktive `$SHELL` des Operators (herdr `default_shell` leer). lean-ctx
  sperrt dort nichts: Seine Allowlist gilt für die Werkzeuge der Agenten, und `shell-hook.zsh` legt nur
  komprimierende Aliase für `cat`, `ls`, `grep`, `git`, `uv` usw. an. Keiner davon kommt in der Zeile vor.
- `$!` steht erst beim Ausführen fest. Die Zeile hält ihn deshalb in `lh_srv` fest, schreibt ihn in die
  Datei, und der Trap liest dieselbe Variable. Die genaue Form legt der Plan nach M1 fest.
- Kein `HUP`-Trap: Er ersetzte das Standardverhalten „Shell beendet sich“.
- `<agent>.pid` liegt in `files_dir()` neben `<agent>.secret`. Die Umleitung legt die Datei mit der
  `umask` der Shell an, nicht mit 0600. Geschützt ist sie durch das Verzeichnis (0700,
  `ensure_files_dir`), und sie enthält kein Geheimnis. Das Aufräumen nach `history_days`
  (`providers/observe.py`, `_forget_files`, `observe.py:422-430`) bezieht sie ein, wie `.secret` und
  `.session`.
- Bei einem Neustart nach `KILL_JOB_LINE` (zweiter Versuch) wird die Zeile erneut getippt und
  überschreibt Datei und Trap.

### 5.3 Das Netz: `reap`

`opencode.reap(*, agents=None, force=False) -> list[dict]`:
- liest `<files_dir>/*.pid`, bei gegebenem `agents` nur deren Dateien;
- ohne `force` gilt ein Server nur dann als verwaist, wenn seine Shell-PID nicht mehr lebt
  (`/proc/<shell>` fehlt). Ein fehlender Agent in `agent list` zählt **nicht**: Ein paralleler
  `dispatch` tippt `serve_line` und `guard_line` bis zu 2 × (45 + 12) s, bevor `start_agent` seinen
  Agenten registriert, und ein „Agent fehlt“ würde dessen Server mitten im Start beenden. Die
  Shell-Regel gilt ohne Ansehen des Projekts: Die `.pid`-Dateien anderer Projekte liegen im selben
  `files_dir()`, aber ein Server mit toter Shell ist überall verwaist;
- mit `force` (nur mit `agents`) zählt jeder genannte Server als verwaist, unabhängig von seiner Shell;
- vor jedem Signal prüft es, dass `/proc/<pid>/cmdline` `opencode` und `serve` und `--port <port>`
  enthält. Eine fremde oder wiederverwendete PID fasst es nicht an;
- dann `SIGTERM`, und die `.pid`-Datei wird gelöscht;
- es wirft nie. Jeder Eintrag der Antwort nennt `agent`, `pid` und `result` (`terminated`, `gone`,
  `foreign`, `alive`).

Aufrufer:
- `dispatch` vor jedem neuen Agenten: `reap()`, nur tote Shells.
- `dispatch close`: `reap(agents=<Branch>, force=True)`, nach dem Schließen der Panes (§3.3).
- `await_task` bei `agent_gone`: `reap(agents=[<Agent>], force=True)`. Der Agent ist weg, sein Server
  hat keinen Grund mehr zu laufen, auch wenn die Shell noch lebt, etwa nach einem Absturz des TUI.

Kein `ps`, kein `pgrep`: lean-herdr liest `/proc` selbst. Beide Befehle sind unter lean-ctx gesperrt
(Befund T-2), gelten aber ohnehin nur für die Werkzeuge der Agenten.

## 6. Fehlerfälle

| Fall | Verhalten |
|---|---|
| `herdr agent list` antwortet `{}` | Die Runde zählt nicht für `agent_gone`. `reap` hängt ohnehin nicht an der Liste. |
| Split in `place` scheitert | `pane_split_failed` wie heute, nichts ist gestartet. |
| Platzhalter lässt sich nicht schließen | Er bleibt, und das Ergebnis trägt `layout_note`. |
| `swap` in `build_skeleton` scheitert | `ok: true`, `layout: "degraded"`. |
| Sperre nach 10 s nicht zu bekommen | `layout_busy`, nichts geteilt. |
| Workspace von vor dem Update, `orch` läuft | kein Umbau; `place` arbeitet im Modus `degraded`. Das Gerüst entsteht erst in einem Workspace mit genau einem Pane. Der Upgrade-Hinweis sagt deshalb: den alten Workspace und die Branch-Workspaces schließen, dann `workspace up`. |
| `workspace up` oder Taste in einem Workspace mit mehreren Panes | Slot `lean-herdr: orch` ohne Agent → `orch` startet dort; sonst Split des ersten Panes und `layout: "degraded"` (§2.2). |
| `dispatch close` mit offenem Auftrag | `open_orders`, nichts geschlossen. |
| `dispatch close` ohne Agenten | `ok: true`, `closed: []`. |
| `reap` findet eine fremde PID | `foreign`, kein Signal. |
| Tastenweg (Budget `KEYSTROKE_READY_TIMEOUT_S`, 6 s) | Das Gerüst kostet fünf lokale herdr-Aufrufe. M2 misst die Dauer. |

## 7. Messungen vor dem Code (A11)

Task 1 des Plans misst neun Annahmen, alle ohne Änderung am Repo, in einem Wegwerf-Workspace:

| # | Annahme | Messung | Fällt sie anders aus |
|---|---|---|---|
| M1 | `herdr pane close` beendet die Pane-Shell so, dass ein `trap … EXIT` läuft. Ein Hintergrundjob überlebt ohne Trap (C-4 reproduziert) und stirbt mit Trap. | Pane mit `sleep 1000 &` ohne und mit Trap, Pane schließen, `/proc/<pid>` prüfen; dasselbe einmal mit echtem `opencode serve`. | Läuft der Trap nicht, entfällt er. `guard_line` schreibt nur die `.pid`, und `reap` ist der einzige Weg (§5.3). |
| M2 | Die Bedeutung von `pane split --ratio` (Anteil des neuen oder des alten Panes) erlaubt 30/20/50 mit zwei Splits, sonst mit `pane resize`. Das Gerüst braucht auf dem Tastenweg unter 1 s. | Gerüst von Hand bauen, Rechtecke aus `pane layout` ablesen, Zeit messen. | Die Konstanten in `layout.py` folgen der Messung; `resize` kommt dazu, wenn nötig. |
| M3 | `pane swap` tauscht zwei Shell-Panes, und beide behalten ihre Pane-ID, ihren `cwd` und ihr `env`. | Zwei Shells, swap, danach `pane list` und in jedem Pane `printenv` des gesetzten Werts. | `orch` startet in einem neu angelegten linken Pane, und §2.2 wird angepasst. |
| M4 | Ein Split nach unten ändert nur Höhen. Schließt der letzte Pane einer Spalte, nachdem darunter ein Platzhalter geteilt wurde, behält die Spalte `x` und Breite. | Split und Close, Rechtecke vorher und nachher. | `release` legt den Platzhalter anders an, etwa per `pane move`, und §2.4 wird angepasst. |
| M5 | Nach `pane close` fehlt der Agent sofort in `agent list`, und ein toter herdr-Server ergibt `{}`, keine leere Liste. | Pane schließen und Liste lesen; Socket auf einen toten Pfad zeigen lassen. | Das Kriterium in §4 wird angepasst. |
| M6 | `herdr worktree list` nennt `path` auch für einen Worktree, den nur `wt switch` angelegt hat. | `wt switch --create` im Wegwerf-Repo, dann die Liste. | Jeder Leser dieser Liste liest den Pfad aus `wt list --format json`: `ensure_worktree`, Teardown-Schritt 2, `_worker_root`, `plan/plancmd._worktree_path` (`plancmd.py:459-494`, für `prereview_input`) und `llm.prereview_result` (`llm.py:732-737`). Sonst würde `--prereview` still zu `skipped: worktree_unresolved`. |
| M7 | Das herdr-Plugin `worktrunk` (herdr-worktrunk) öffnet bei `wt switch --create` keinen Workspace von selbst. | `workspace list` vor und nach `wt switch --create`. | `dispatch` schließt einen solchen Workspace sofort, oder INSTALL.md nennt die Plugin-Einstellung. |
| M8 | `pane rename` setzt `label`, und `pane list` liefert es zurück. | Umbenennen, Liste lesen. | Platzhalter werden über ihre Lage erkannt (einziger Pane einer Spalte ohne Agent). |
| M9 | `pane layout` liefert in einem gezoomten Tab die echten Rechtecke aller Panes, nicht nur den gezoomten. | Tab zoomen, `pane layout` lesen. | Ein gezoomter Tab gilt als abweichend (§2.3), `place` teilt nach der `degraded`-Regel. |

## 8. Tests

**Testdoppel.** `tests/doubles.py` bekommt `FakeLayout`: Panes mit Rechtecken, dazu `pane split` (rechts
und unten, mit `ratio`), `close`, `swap`, `rename`, `layout` und `list`, eingehängt in `FakeProc`. Die
Layout-Tests prüfen Geometrie, nicht Aufruflisten.

**Neu:**
- `tests/test_layout.py`:
  - `column_for`: `review`, `plan-review` und `review-final` rechts, `implement`, `plan` und
    `implement-plus` in der Mitte, `[routing]` des Projekts zählt.
  - Das Gerüst ergibt drei `x`-Gruppen mit den drei Labels und entsteht nur bei genau einem Pane.
  - `run_workspace`: `orch` läuft → sein Workspace, auch wenn `find_workspace` einen anderen fände; kein
    `orch` → `find_workspace`; nichts → neuer Workspace mit Gerüst und leerem Slot.
  - Ein Slot `lean-herdr: orch` ohne Agent wird für `orch` genommen.
  - Die linke Gruppe ohne `orch` oder Slot gilt als abweichend, und `degraded` teilt nie den Pane von
    `orch`.
  - `pane layout` wird mit dem Pane von `orch` gelesen, ein zweiter Tab bleibt unberührt.
  - Der erste Agent einer Spalte ersetzt den Platzhalter, weitere teilen den höchsten Pane. Drei Reviewer
    ergeben die Höhen ½, ¼, ¼.
  - `release` des letzten Panes einer Spalte hinterlässt einen Platzhalter.
  - Ohne drei Gruppen: `degraded`, der größte Pane wird geteilt, breit nach rechts, schmal nach unten.
  - Gehaltene Sperre → `layout_busy`. Zwei `place` hintereinander teilen nie denselben Pane.
- `tests/test_dispatch.py`:
  - Das Ziel ist `run_workspace(root)`, auch aus einem Worktree-`cwd`.
  - Ein Worker mit Worktree bekommt dessen `cwd`, und `herdr worktree open` wird nie aufgerufen.
  - Wiederverwendung ändert das Layout nicht.
  - `dispatch close`: exakte Namen (`builder-x` ≠ `builder-feat-x`), auch für eine Rolle nur aus
    `[roles.<role>]`; `open_orders` blockiert und nennt `dispatch cancel`; idempotent; erst `release`,
    dann `reap(force=True)`, und `reaped` nennt einen Server, dessen Shell beim Aufruf noch lebte;
    `missing_flags` ohne `--worktree`.
- `tests/test_dispatch_await.py`:
  - `agent_gone` nach zwei gültigen Runden ohne Agent, nicht nach einer.
  - `{}` (roh gelesen) zählt nicht.
  - `blocked_dialog` bekommt die Liste der Runde und ruft `agent list` nicht selbst auf.
  - `reap(force=True)` für genau diesen Agenten.
  - `detail` aus `last_error`.
  - `bound` auch bei `agent_gone`.
  - Ein nie gebauter Worker endet mit `agent_gone`.
- `tests/test_opencode.py`:
  - `guard_line` enthält nur `printf`, `trap`, `kill` und Variablen, kein `$(`, kein Backtick und keinen
    der Aliase aus `shell-hook.zsh`.
  - `reap`: `terminated` nur bei passender `cmdline`; `foreign`, `gone` und fehlende Dateien werfen nie.
  - `reap()` ohne `force` lässt einen Server mit lebender Shell stehen, auch wenn sein Agent (noch) nicht
    in `agent list` steht, also während eines parallelen Starts.
  - `guard_line` läuft auch beim Start von `orch` (gemeinsames `_first_session`).
- `tests/providers/test_observe.py`: `_forget_files` räumt `.pid` nach `history_days` wie `.secret`.
- `tests/test_workspace.py`: `up` baut das Gerüst und startet `orch` im Slot; `already_running` baut
  nichts um; ein gescheiterter `swap` ergibt `degraded`; mehrere Panes ohne Slot ergeben `degraded`; der
  Tastenweg baut dasselbe Gerüst; `no_anchor_pane` bleibt für einen Workspace ohne Pane
  (`test_workspace.py:186` bleibt).
- `tests/test_role_prohibitions.py`: `esc=` nimmt `$HERDR_WORKSPACE_ID`, auch im Abschnitt „Escalation“
  (`:351`).
- `tests/test_checkcmd.py`: Warnung, wenn eine Rolle `direction` oder `ratio` setzt.
- `tests/test_role_prohibitions.py`, `tests/test_config_files.py`, `tests/test_worker_permissions.py`:
  Der Teardown nutzt `dispatch close` vor `wt remove`, und `herdr workspace close *` fehlt in den Rechten
  von `orch`.
- **Integration** (`-m integration`, echter herdr in einem Wegwerf-Workspace): Gerüst, zwei Agenten in
  der Mitte, drei rechts, `release`, dann die Rechtecke aus `pane layout` gegen die Sollwerte.

**Entfallen** mit ihrem Code: die Tests für `_open_workspace`, `worktree_open`, das `no_anchor_pane`
eines Worktree-Dispatch und `worktree_open_failed` (heute in `test_worktree.py`, `test_herdr.py:208`,
`test_dispatch.py:1439`, `test_dispatch_uncovered_paths.py:317`). Die Tests für `anchor_pane` ziehen mit
der Funktion nach `test_layout.py`. Dazu entfallen die
Erwartungen an `open_workspace_id` in den Worktree-Fixtures. Jeder Commit, der einen Test entfernt, nennt
ihn und das Verhalten, das es nicht mehr gibt. Kein Test wird entfernt, um grün zu werden.

## 9. Doku, Templates, Auslieferung

- `README.md`:
  - ein Abschnitt „One workspace per run“ mit Skizze der drei Spalten;
  - `dispatch close`, `agent_gone`, `.pid` und `reap`;
  - die Teardown-Reihenfolge;
  - der Upgrade-Hinweis: `workspace init --update`, der neue Teardown, `direction` und `ratio` ohne
    Wirkung; für das Gerüst den alten Workspace des Projekts und alle Branch-Workspaces schließen, dann
    `workspace up`, sonst läuft das Layout `degraded`.
- `INSTALL.md`: herdr-worktrunk nach M7 (bleibt Voraussetzung oder entfällt), `<agent>.pid` in der
  Tabelle „Files outside the repository“.
- `templates/roles/orchestrator.md`: §3.4 und §4.
- `templates/opencode.jsonc`, `templates/claude/orchestrator.json`: §3.4.
- `templates/config.toml`: Der Kommentar zu `direction` und `ratio` sagt, dass sie keine Wirkung mehr
  haben.
- Alle Template-Änderungen erreichen Projekte über `workspace init --update` und `templates.lock`.
- **Umfang:** `workers/layout.py` neu, geschätzt 150 bis 200 Produktionszeilen. `workers/dispatch.py`
  gewinnt `close` und verliert die Worktree-Öffnung. `adapters/worktree.py` schrumpft. Keine Datei nähert
  sich 600.

## 10. Abnahme

- `uv run pytest -q`, `uv run ruff check`, `uv run ruff format --check` und `uv run ty check` sind grün.
- `uv run pytest -q -m integration tests/test_layout.py` ist grün.
- M1 bis M9 sind gemessen, und ihr Ergebnis steht im Plan.
- Keine Datei unter `lean_herdr/` liegt über 800 Produktionszeilen.
- Die Praxis zeigt der nächste Lauf:
  - ein Workspace pro Projekt;
  - rechts lesbare Reviewer;
  - ein geschlossener Pane ergibt sofort `agent_gone`, und kein Server überlebt seinen Pane;
  - nach dem Teardown steht kein Pane des Branches mehr.

## 11. Nicht-Ziele

- Selbstheilung eines von Hand umgebauten Layouts (Neuordnen per `pane move`).
- Panes fertiger Rollen vor dem Teardown schließen, etwa `plan-writer` nach dem Plan-Review.
- Ein Layout-Schlüssel in der Config (Spalten, Breiten).
- Automatischer Neubau eines verschwundenen Workers durch `orch`.
- Ein Wächterprozess pro Server.
- Parallele Lanes im Plan-Modus (TP3).
- Zwei Projekte mit je eigenem `orch` gleichzeitig auf einem herdr-Server: **Teil D**. Agentennamen
  gelten schon heute serverweit: `start_orchestrator` sucht `orch` in der ganzen `agent list`, und ein
  zweites Projekt bekäme `already_running` mit dem `orch` des ersten. Ebenso kollidierten
  `builder-feat-x` aus zwei Projekten. A ändert daran nichts. `run_workspace` (§2.6) und
  `dispatch close` (§3.3) rechnen aber nur mit `agent_name()` und dem Namen von `orch`, und ein
  Projektkürzel aus D kommt dort ohne weiteren Umbau an.
- Die übrigen Punkte aus Teil D (C-Spec Anhang A).
