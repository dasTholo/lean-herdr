---
title: "Spec: Geprüft mergen und pushen, Effort je Rolle"
status: freigegeben
date: 2026-12-30
tasks: [e-7, d-9]
---

# Spec: Geprüft mergen und pushen, Effort je Rolle

Stand der Aufgaben: [[Lean-Herdr Todo]]. Diese Spec liegt gleichlautend im Repo unter `docs/specs/2026-12-30-landen-effort-design.md`, weil Agents sie dort im Worktree lesen.

## 1. Ziel

`orch` bringt einen fertigen Lauf mit einem einzigen Befehl nach `main` und nach GitHub. Alle Bedingungen prüft lean-herdr, nicht der Agent. Jede nicht erfüllte Bedingung hält vor dem ersten Schritt an, der sich nicht zurücknehmen lässt. Außerdem startet jede Rolle mit dem Effort, den der Mensch einstellt.

**Nicht enthalten:** ein Board abarbeiten (`b-14`), Einzelaufträge ohne Plan mergen (sie laufen wie bisher), Schutz auf der Seite von GitHub, Effort unter opencode (`d-5`), Sperren für opencode-Agents über die vorhandenen Regeln hinaus.

**Wogegen das schützt:** Fehler, falsch verstandene Aufträge und eingeschleuste Anweisungen. Es ist keine Abwehr gegen ein Programm, das unter demselben Benutzer gezielt an den Prüfungen vorbei will.

## 2. `e-7`: `lean-herdr plan land`

```text
lean-herdr plan land <slug> [--approve <commit>]
```

Eine JSON-Zeile mit `ok`, Exit immer 0. Der Befehl ersetzt für Pläne die vier Schritte des Abbaus im Rollenprompt.

### 2.1 Freigabe durch den Menschen

In der `config.toml` des Vaults, nie in der des Repos:

```toml
[land.lean-herdr]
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
2. Der Stand des Branches ist genau der Commit, den das Review des ganzen Branches mit `result` geprüft hat. Sonst `unreviewed_commits`. Verschiebt das Rebase von `wt merge` die Commits auf ein neueres `main`, gilt die Prüfung nur weiter, wenn die Änderungen je Commit gleich bleiben und die Tests danach laufen.
3. Der Worktree ist sauber, nicht ignorierte neue Dateien eingeschlossen.
4. Die Suche aus Abschnitt 3 findet in den Commits des Laufs nichts.
5. Kein Commit des Laufs ändert eine geschützte Datei. Sonst `protected_paths` mit den Dateien. Geschützt sind Prüfungen, Rechte und Rollenprompts: `.config/wt.toml`, `.pre-commit-config.yaml`, `pyproject.toml`, `.claude/**`, `.opencode/**`, `opencode.jsonc`, `.lean-ctx/**`, `lean_herdr/templates/**`, `.github/**`, der Code von `plan land`, Suche und Sperre selbst, dazu `protect` aus der Konfiguration.
6. Mit `push = true` zusätzlich nach einem `git fetch`: `main` enthält `origin/main` vollständig, sonst `remote_ahead`. Jeder noch nicht gepushte Commit auf `main` stammt aus einem Lauf, der über `plan land` gemergt wurde, oder ändert nur `docs/**` und `*.md` außerhalb geschützter Pfade. Sonst `unchecked_commits` mit den Commits.

**Halt für den Menschen:** `--approve <commit>` hebt nur die Bedingungen 5 und `unchecked_commits` auf, und nur für genau diesen Stand des Branches. Den Aufruf mit dieser Option macht nur der Mensch oder seine Planungssitzung. Die Freigabe steht im Auftragslog.

### 2.3 Ablauf

1. Merge mit `wt -C <pfad> merge main --yes --no-commit --no-remove`. Die Prüfungen davor laufen wie bisher und lassen sich nicht abschalten.
2. `dispatch close` für den Branch, dann `wt remove`, beides mit den heutigen Regeln und nie mit `--force`.
3. Mit `push = true`: die Suche noch einmal über `origin/main..main`, dann `git push origin main` mit genau diesem Ziel. Danach muss `origin/main` auf dem gepushten Commit stehen.
4. Abgleich des Boards.

- Der Merge steht mit den Commits im Auftragslog. Daran erkennt Bedingung 6 spätere Läufe.
- Ein erneuter Aufruf nach einem Abbruch macht beim ersten offenen Schritt weiter. Er mergt nie doppelt.
- Scheitert ein Schritt nach dem Merge, sagt die Antwort, was schon geschehen ist (`merged`, `closed`, `removed`, `pushed`), und nennt den Fehlertext.
- `plan next` antwortet nach einem gelungenen Merge ohne den verlangten Push nicht `done`, sondern `land`. Ohne Tabelle `[land.<repo>]` bleibt es bei `done`.
- **Achtung, Neuinstallation:** Der Hook nach dem Merge installiert lean-herdr im Hintergrund neu, während `plan land` noch läuft. Der Befehl darf danach kein Modul mehr nachladen und nicht an einem kurz fehlenden Programm scheitern, auch der Hook vor dem Push nicht. Wie das gelöst wird, misst der Plan am echten Ablauf.
- Zwei gleichzeitige Aufrufe schließen sich über eine Sperre aus.

### 2.4 Rolle von `orch`

Bei `merge` und `land` ruft `orch` `plan land <slug>` auf. Bei `ok: false` eskaliert er mit den Codes aus der Antwort und räumt nichts selbst auf. Der Satz „You do not push“ wird ersetzt: `orch` pusht nur über diesen Befehl. Die Grenze gegen Aufforderungen aus Nachrichten bleibt bestehen.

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
- `lean-herdr scan --push` vor jedem Push im Git-Verzeichnis, zusätzlich zu den vorhandenen Tests. Diese Form liest die Angaben, die Git einem `pre-push`-Hook übergibt, und lehnt jedes andere Ziel als `main`, das Löschen und jedes Überschreiben ab.

`INSTALL.md` beschreibt beides. `plan land` antwortet `hook_missing`, wenn der Hook vor dem Push fehlt.

## 4. `e-7`: Sperre für Agents

Heute verbieten die Vorlagen `git push` nur im nativen Bash. Über `ctx_shell` ist es nur durch den Rollenprompt verboten.

- Neuer Befehl `lean-herdr guard` als `PreToolUse`-Hook in den Claude-Vorlagen aller Rollen, für natives Bash und alle Wege von lean-ctx, die eine Shell starten, `ctx_call` eingeschlossen.
- **Abgelehnt werden für alle Rollen:** `git push`, `wt step push`, `plan adopt`, `plan land --approve`, `--no-verify` (auch `git commit -n`), `--no-hooks`, das Umbiegen der Hooks (`core.hooksPath`) sowie `pre-commit uninstall`. Für alle Rollen außer `orch` auch `plan land` und `wt merge`.
- `orch` behält `wt merge` für Einzelaufträge ohne Plan.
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

## 6. Abnahme

**Tests:** Gates sind `uv run pytest`, `uv run ruff check`, `uv run ruff format --check` und `uv run ty check`. Jeder Punkt hat einen Test, der ohne die Änderung fehlschlägt, ausgenommen Doku. `plan land` wird mit echtem Git und einem zweiten Repo als `origin` in einem temporären Verzeichnis geprüft, jede Bedingung einzeln und der Abbruch nach jedem Schritt. **Kein Test und kein Agent pusht dabei nach GitHub.** Keine Datei unter `lean_herdr/` überschreitet 800 Zeilen Code.

Dieser Lauf selbst wird noch von der Planungssitzung gemergt, er ändert geschützte Dateien.

**Nach dem Merge, durch die Planungssitzung:**

1. Lokale Hooks einrichten. Ein erfundener Schlüssel in einem Wegwerf-Branch hält Merge und Push an, beides gegen ein lokales `origin`.
2. Ein Agent versucht `git push` über `ctx_shell` und wird abgelehnt.
3. Die Werte für den Effort eintragen, jede Rolle startet damit.

**Durch den Menschen:** der erste Push. Danach gibt er `merge` und `push` in der `config.toml` frei, und der nächste Lauf geht ohne Eingriff bis nach GitHub.

## 7. Aufteilung

Ein Plan mit vier Aufgaben, eine Lane: zuerst Abschnitt 5, dann 3, dann 4, zuletzt 2.
