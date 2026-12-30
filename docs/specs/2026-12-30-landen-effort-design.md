---
title: "Spec: Geprüft mergen und pushen, Effort je Rolle"
status: freigegeben
date: 2026-12-30
tasks: [e-7, d-9]
---

# Spec: Geprüft mergen und pushen, Effort je Rolle

Stand der Aufgaben: [[Lean-Herdr Todo]]. Diese Spec liegt gleichlautend im Repo unter `docs/specs/2026-12-30-landen-effort-design.md`, weil Agents sie dort im Worktree lesen.

## 1. Ziel

`orch` bringt einen fertigen Lauf mit einem einzigen Befehl in den Arbeitsbranch und nach GitHub. Nach `main` kommt nur ein abgeschlossenes Feature oder ein wichtiger Bugfix, als ein Commit und mit Freigabe des Menschen. Alle Bedingungen prüft lean-herdr, nicht der Agent. Jede nicht erfüllte Bedingung hält vor dem ersten Schritt an, der sich nicht zurücknehmen lässt. Außerdem startet jede Rolle mit dem Effort, den der Mensch einstellt.

**Geändert am 2026-12-30:** Der Mensch hat `dev` als Arbeitsbranch und das Branch-Tag festgelegt. Neu sind die Abschnitte 6 und 7, angepasst sind 2, 3, 4, 8 und 9.

**Nicht enthalten:** ein Board abarbeiten (`b-14`), Einzelaufträge ohne Plan mergen (sie laufen wie bisher), Schutz auf der Seite von GitHub, Effort unter opencode (`d-5`), Sperren für opencode-Agents über die vorhandenen Regeln hinaus.

**Wogegen das schützt:** Fehler, falsch verstandene Aufträge und eingeschleuste Anweisungen. Es ist keine Abwehr gegen ein Programm, das unter demselben Benutzer gezielt an den Prüfungen vorbei will.

## 2. `e-7`: `lean-herdr plan land`

```text
lean-herdr plan land <slug> [--approve <commit>]
```

Eine JSON-Zeile mit `ok`, Exit immer 0. Der Befehl ersetzt für Pläne die vier Schritte des Abbaus im Rollenprompt. `<ziel>` ist der Branch aus Abschnitt 6.

### 2.1 Freigabe durch den Menschen

In der `config.toml` des Vaults, nie in der des Repos:

```toml
[land.lean-herdr]
work = "dev"
main = "main"
merge = true
push = true
protect = ["pfad/**"]
```

- Ohne Tabelle oder mit `merge = false` antwortet der Befehl `land_off`, und `orch` hält vor dem Merge wie bisher.
- Mit `push = false` endet er nach dem Merge. Die Karten bleiben dann auf „Abnahme“.
- `push = true` ohne `merge = true`, unbekannte Schlüssel und falsche Typen sind Fehler der Konfiguration.
- Eine Tabelle `[land…]` in der `config.toml` des Repos ist ein Fehler, denn ein Lauf könnte sie selbst schreiben.

### 2.2 Bedingungen vor dem Merge

Alle werden geprüft, alle Fehler stehen zusammen in der Antwort:

1. `plan next` antwortet `merge`. Sonst `not_ready`.
2. Der Stand des Branches ist genau der Commit, den das Review des ganzen Branches mit `result` geprüft hat. Sonst `unreviewed_commits`. Verschiebt das Rebase von `wt merge` die Commits auf einen neueren Stand des Ziels, gilt die Prüfung nur weiter, wenn die Änderungen je Commit gleich bleiben und die Tests danach laufen.
3. Der Worktree ist sauber, nicht ignorierte neue Dateien eingeschlossen.
4. Die Suche aus Abschnitt 3 findet in den Commits des Laufs nichts.
5. Kein Commit des Laufs ändert eine geschützte Datei. Sonst `protected_paths` mit den Dateien. Geschützt sind Prüfungen, Rechte und Rollenprompts: `.config/wt.toml`, `.pre-commit-config.yaml`, `pyproject.toml`, `.claude/**`, `.opencode/**`, `opencode.jsonc`, `.lean-ctx/**`, `lean_herdr/templates/**`, `.github/**`, der Code von `plan land`, Suche und Sperre selbst, dazu `protect` aus der Konfiguration.
6. Mit `push = true` zusätzlich nach einem `git fetch`: Das Ziel enthält `origin/<ziel>` vollständig, sonst `remote_ahead`. Jeder noch nicht gepushte Commit auf dem Ziel stammt aus einem Lauf, der über `plan land` gemergt wurde, oder ändert nur `docs/**` und `*.md` außerhalb geschützter Pfade. Sonst `unchecked_commits` mit den Commits. Gibt es `origin/<ziel>` noch nicht, zählt der Abstand zu `origin/<main>`.
7. Das Ziel ist nicht `main`, wenn `work` ein anderer Branch ist. Sonst `needs_release`: Der Lauf ist fertig und wartet auf Abschnitt 7.

**Halt für den Menschen:** `--approve <commit>` hebt nur die Bedingungen 5 und `unchecked_commits` auf, und nur für genau diesen Stand des Branches. Den Aufruf mit dieser Option macht nur der Mensch oder seine Planungssitzung. Die Freigabe steht im Auftragslog.

### 2.3 Ablauf

1. Merge mit `wt -C <pfad> merge <ziel> --yes --no-commit --no-remove`. Die Prüfungen davor laufen wie bisher und lassen sich nicht abschalten.
2. `dispatch close` für den Branch, dann `wt remove`, beides mit den heutigen Regeln und nie mit `--force`.
3. Mit `push = true`: die Suche noch einmal über alle Commits des Ziels, die `origin` noch nicht hat, dann `git push origin <ziel>` mit genau diesem Ziel. Danach muss `origin/<ziel>` auf dem gepushten Commit stehen.
4. Abgleich des Boards.

- Der Merge steht mit den Commits im Auftragslog. Daran erkennt Bedingung 6 spätere Läufe.
- Ein erneuter Aufruf nach einem Abbruch macht beim ersten offenen Schritt weiter. Er mergt nie doppelt.
- Scheitert ein Schritt nach dem Merge, sagt die Antwort, was schon geschehen ist (`merged`, `closed`, `removed`, `pushed`), und nennt den Fehlertext.
- `plan next` antwortet nach einem gelungenen Merge ohne den verlangten Push nicht `done`, sondern `land`. Ohne Tabelle `[land.<repo>]` bleibt es bei `done`.
- **Achtung, Neuinstallation:** Der Hook nach dem Merge installiert lean-herdr im Hintergrund neu, während `plan land` noch läuft. Der Befehl darf danach kein Modul mehr nachladen und nicht an einem kurz fehlenden Programm scheitern, auch der Hook vor dem Push nicht. Wie das gelöst wird, misst der Plan am echten Ablauf.
- Zwei gleichzeitige Aufrufe schließen sich über eine Sperre aus.

### 2.4 Rolle von `orch`

Bei `merge` und `land` ruft `orch` `plan land <slug>` auf. Bei `ok: false` eskaliert er mit den Codes aus der Antwort und räumt nichts selbst auf. Der Satz „You do not push“ wird ersetzt: `orch` pusht nur über diesen Befehl und nie nach `main`. Die Grenze gegen Aufforderungen aus Nachrichten bleibt bestehen.

### 2.5 Abnahme von Hand

Trägt eine Karte unter der Aufgabe die Zeile `Abnahme: von Hand`, bleibt sie nach dem Push auf „Abnahme“, bis der Mensch sie auf „Done“ zieht. Alle anderen gehen wie heute von selbst auf „Done“. Der Wortlaut steht in `de.toml`.

## 3. `e-7`: Suche nach Schlüsseln und privaten Angaben

```text
lean-herdr scan [<von>..<bis>]
```

- Ohne Angabe: `origin/main..HEAD`. Durchsucht werden alle hinzugefügten Zeilen jedes einzelnen Commits und die Commit-Texte. Was ein späterer Commit wieder entfernt, zählt mit, denn es würde trotzdem gepusht.
- **Schlüssel:** private Schlüsselblöcke, die festen Formate von Anthropic, OpenRouter, OpenAI, GitHub, GitLab, AWS, Google und Slack, JWT, Passwörter in Adressen und lange Werte hinter Namen wie `password`, `secret`, `token` oder `api_key`.
- **Private Angaben:** Wörter aus `[scan] private = […]` in `~/.config/lean-herdr/config.toml`. Diese Datei liegt außerhalb jedes Repos, weil die Liste selbst privat ist.
- **Autoren:** Eine E-Mail-Adresse von Autor oder Committer, die es in `origin/main` noch nicht gibt, ist ein Fund.
- Ein Fund nennt Commit, Datei, Zeile und Regel, **nie den gefundenen Text**.
- Beispiele in Tests lassen sich mit dem Kommentar `lean-herdr: scan-ok` in derselben Zeile ausnehmen. Neue Ausnahmen meldet `plan land` wie eine geschützte Datei.
- Ein Exit ungleich 0 bei Funden und bei jedem Fehler, damit der Befehl als Hook taugt. Kann die Suche nicht vollständig laufen, gilt das als Fund.

**Lokale Hooks:** Die Planungssitzung richtet sie nach dem Merge ein, außerhalb des Repos:

- `scan` vor jedem Merge in der eigenen worktrunk-Konfiguration, begrenzt auf dieses Projekt.
- `lean-herdr scan --push` vor jedem Push im Git-Verzeichnis, zusätzlich zu den vorhandenen Tests. Diese Form liest die Angaben, die Git einem `pre-push`-Hook übergibt, und durchsucht alle Commits, die `origin` noch nicht hat. Sie lehnt Branches `plan/*`, das Löschen und jedes Überschreiben ab. Läuft sie in der Umgebung eines Agents, lehnt sie auch `main` ab.

`INSTALL.md` beschreibt beides. `plan land` antwortet `hook_missing`, wenn der Hook vor dem Push fehlt.

## 4. `e-7`: Sperre für Agents

Heute verbieten die Vorlagen `git push` nur im nativen Bash. Über `ctx_shell` ist es nur durch den Rollenprompt verboten.

- Neuer Befehl `lean-herdr guard` als `PreToolUse`-Hook in den Claude-Vorlagen aller Rollen, für natives Bash und alle Wege von lean-ctx, die eine Shell starten, `ctx_call` eingeschlossen.
- **Abgelehnt werden für alle Rollen:** `git push`, `wt step push`, `plan adopt`, `--approve` bei `plan land` und `release`, `--no-verify` (auch `git commit -n`), `--no-hooks`, das Umbiegen der Hooks (`core.hooksPath`) sowie `pre-commit uninstall`. Für alle Rollen außer `orch` auch `plan land`, `release` und `wt merge`.
- `orch` behält `wt merge` für Einzelaufträge ohne Plan, aber nur mit ausdrücklichem Ziel und nie nach `main`, wenn `work` ein anderer Branch ist.
- Gemeint ist der Befehl, der wirklich startet, auch hinter `cd … &&`, `env` oder `bash -c`. Derselbe Text in einer Nachricht, etwa in `dispatch order --message "…"`, wird nicht abgelehnt. Als Vorbild dient das Zerlegen der Befehlszeile in `~/.claude/hooks/plan_gate_guard.py` des Menschen; der Planschreiber übernimmt nur, was er braucht.
- Die Antwort nennt den erlaubten Weg.
- Lässt sich eine Befehlszeile nicht zerlegen und enthält sie eines der gesperrten Wörter, wird sie abgelehnt. Enthält sie keines, läuft sie weiter.
- `workspace check` warnt, wenn eine Rolle ohne diesen Hook eingerichtet ist.

## 5. `d-9`: Effort je Rolle

```toml
[roles.reviewer]
kind = "claude"
model = "opus"
effort = "high"
```

1. `effort` ist freiwillig, in `[roles.<rolle>]` und `[default]`, mit demselben Vorrang wie `model`: Vault vor Repo. Ohne Angabe ändert sich nichts.
2. Unter `kind = "claude"` sind `low`, `medium`, `high`, `xhigh` und `max` erlaubt. Der Wert geht als `--effort` an Claude Code, bei Workern und bei `orch`.
3. Welche Werte erlaubt sind und wie sie übergeben werden, entscheidet der Teil, der das jeweilige Programm startet. Unter `kind = "opencode"` gibt ein gesetzter Effort den Fehler `effort_unsupported`, er wird nie still übergangen. `d-5` ergänzt das später an dieser einen Stelle.
4. Ein ungültiger Wert ist ein Fehler der Konfiguration, der Rolle, Wert und erlaubte Werte nennt.
5. Der Effort steht zusammen mit dem Modell in der Antwort von `dispatch` und im Auftragslog, `overview` gibt beides aus.
6. Es gibt keine Option auf der Kommandozeile. Der Rollenprompt sagt `orch`, dass der Effort wie das Modell nicht seine Wahl ist.
7. `[llm].effort` und `prereview_effort` bleiben unverändert.

**Werte des Menschen**, die die Planungssitzung nach dem Merge im Vault einträgt: `orchestrator`, `builder` und `lite` `medium`, `reviewer`, `plan-writer` und `plan-reviewer` `high`. Die mitgelieferte Vorlage der `config.toml` zeigt den Schlüssel nur auskommentiert.

## 6. `e-7`: Arbeitsbranch und Branch-Tag

Heute steht `main` an vielen Stellen fest im Code und im Rollenprompt: Merge-Ziel, „fertig“ in `plan next`, die Suche nach Plan und Spec, die Vergleichsbasis der Reviews, `plan adopt`, die Spalten des Boards und die Neuinstallation.

1. `work` und `main` aus `[land.<repo>]` sind der Arbeitsbranch und der Hauptbranch. Ohne Angabe sind beide `main`, dann verhält sich alles wie heute.
2. Jeder Lauf hat genau ein **Ziel**: Von diesem Branch startet er, und dorthin wird er gemergt. Es kommt aus dem Branch-Tag der Karten, die die Spec nennt: `#branch/<name>`, der Name darf Schrägstriche enthalten. Ohne Tag gilt `work`. Der Anfang des Tags ist einstellbar: `branch_tag = "#branch"` in `[board.<repo>]`.
3. Mehrere Branch-Tags an einer Karte oder verschiedene Ziele in einem Lauf ergeben `branch_conflict`, ein fehlender Branch ergibt `no_target_branch`. Der Lauf startet dann nicht. lean-herdr legt einen Ziel-Branch nie selbst an.
4. Das Ziel wird beim ersten Auftrag des Laufs im Auftragslog festgehalten und gilt bis zum Ende. Ein später geändertes Tag lenkt einen laufenden Lauf nicht um, der Abgleich meldet den Unterschied. Ältere Läufe ohne festgehaltenes Ziel, auch dieser hier, gelten als gemergt, sobald `work` oder `main` sie enthält.
5. Der Branch `plan/<slug>` entsteht ausdrücklich vom Ziel, nicht vom gerade ausgecheckten Stand.
6. Die Spec wird zuerst im Ziel gesucht, dann in `work`. Fehlt sie im Ziel, übernimmt der Lauf sie mit seinem ersten Commit.
7. Jeder Auftrag nennt dem Worker Arbeitsbranch, Ziel und Pfad des Worktrees. `dispatch`, `plan next`, `overview` und `board list` geben das Ziel aus. Agents lesen dafür nie das Todo.
8. Einzelaufträge ohne Plan haben das Ziel `work`. `orch` nimmt das Merge-Ziel aus der Antwort und schreibt es nicht selbst.
9. `plan next` antwortet `done`, sobald das Ziel den Lauf enthält. Eine Karte steht auf „Abnahme“, sobald ihr Lauf im Ziel ist, und auf „Done“, wenn `origin/<main>` ihn enthält.
10. Der Hook zur Neuinstallation in `.config/wt.toml` folgt in diesem Repo `dev`.

## 7. `e-7`: Nach `main`

```text
lean-herdr release <branch> --title "…" [--approve <commit>]
```

Bringt einen abgeschlossenen Stand als **einen einzigen Commit** nach `main`: `work`, einen Feature-Branch oder den Branch eines Laufs mit dem Ziel `main`. Das geschieht nur, wenn ein Feature abgeschlossen oder ein Bug mit Priorität high behoben ist.

1. **Ohne `--approve` ändert der Befehl nichts.** Er prüft und nennt den Commit, die enthaltenen Karten und Läufe, die Commits ohne Lauf und alle Hindernisse. Das darf auch `orch` aufrufen, um dem Menschen einen Stand vorzulegen.
2. Mit `--approve <commit>` führt er genau diesen Stand aus. Das macht nur der Mensch oder seine Planungssitzung nach seinem ausdrücklichen Ja, jedes Mal neu. Es gibt keine Einstellung, die das dauerhaft freigibt.
3. Bedingungen: Der Branch enthält `main` vollständig, sonst `behind_main`. `main` ist gleich `origin/main`, sonst `main_differs`. Die Suche aus Abschnitt 3 findet nichts, und die Prüfungen vor dem Merge laufen auf genau diesem Stand durch. Für den Branch eines Laufs gelten zusätzlich die Bedingungen 1 bis 5 aus 2.2, `--approve` hebt dabei nur Bedingung 5 auf.
4. Der neue Commit hat den Inhalt des geprüften Branches und als einzigen Vorgänger das bisherige `main`. So kann kein Konflikt entstehen. `main` wird nur verschoben, wenn es sich seit der Prüfung nicht geändert hat.
5. Danach pusht der Befehl `main` ohne `--force` und mergt `main` zurück nach `work` und in den freigegebenen Feature-Branch, damit der nächste Schritt nach `main` nur Neues enthält. Bei einem Konflikt bricht er diesen Merge ab, meldet ihn und löst nichts selbst. Zum Schluss folgt der Abgleich des Boards.
6. Ein erneuter Aufruf nach einem Abbruch macht beim ersten offenen Schritt weiter.

Was auf `dev` liegt, geht zusammen nach `main`. Ein großes Feature aus mehreren Läufen bekommt deshalb einen eigenen Branch und das passende Tag.

## 8. Abnahme

**Tests:** Gates sind `uv run pytest`, `uv run ruff check`, `uv run ruff format --check` und `uv run ty check`. Jeder Punkt hat einen Test, der ohne die Änderung fehlschlägt, ausgenommen Doku. `plan land` wird mit echtem Git und einem zweiten Repo als `origin` in einem temporären Verzeichnis geprüft, jede Bedingung einzeln und der Abbruch nach jedem Schritt. **Kein Test und kein Agent pusht dabei nach GitHub.** Keine Datei unter `lean_herdr/` überschreitet 800 Zeilen Code.

Dieser Lauf selbst wird noch von der Planungssitzung nach `dev` gemergt, er ändert geschützte Dateien.

**Nach dem Merge, durch die Planungssitzung:**

1. Lokale Hooks einrichten. Ein erfundener Schlüssel in einem Wegwerf-Branch hält Merge und Push an, beides gegen ein lokales `origin`.
2. Ein Agent versucht `git push` über `ctx_shell` und wird abgelehnt.
3. Die Werte für den Effort eintragen, jede Rolle startet damit.
4. `work`, `main` und den Branch-Tag im Vault eintragen. Ein Probelauf auf einer Kopie mit lokalem `origin` geht über `dev` bis nach `main`.

**Durch den Menschen:** Er gibt `merge` und `push` in der `config.toml` frei. Der nächste Lauf geht dann ohne Eingriff bis auf `dev` bei GitHub, und der erste Schritt nach `main` wartet auf seine Freigabe.

## 9. Aufteilung

Ein Plan mit sechs Aufgaben, eine Lane: Abschnitt 5, dann 3, 6, 4, 2, zuletzt 7.
