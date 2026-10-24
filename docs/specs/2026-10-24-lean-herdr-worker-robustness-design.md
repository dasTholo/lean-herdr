# Design: Worker-Robustheit (Warten, Shell, Worktree, Plan-Rollen)

Status:
- 0 Shell-Allowlist: freigegeben.
- 0b ctx_shell verpflichtend: freigegeben (Auftrag des Users). Ursache des Reviewer-Fehlers offen,
  der Fehler wird durch Startcheck und Fallback-Sperre abgefangen.
- A Fortschrittsnotizen und Wartelogik: freigegeben.
- B Worktree-Provisionierung: freigegeben.
- C plan-writer und plan-reviewer: entschieden.

Vorschlag zur Aufteilung: Die Sektionen 0, A, B und C sind unabhängig und könnten als vier
Pläne laufen. Die Entscheidung liegt beim User.

## Ausgangslage

- Ein laufender Builder wurde nach mehreren Minuten als `ESCALATION second full.timeout no_reply`
  mit `last state working` gemeldet, obwohl er sauber arbeitete. Der Orchestrator wartet mit
  `dispatch --await`, und ein beschäftigter Worker antwortet erst nach seinem Turn.
- Ein Reviewer meldete `ctx_shell isn't loadable here` und wich auf `wt step diff` aus.
- Im Worktree `plan-opencode-v2` fehlten Skills, weil `wt switch --base @` nur committetes HEAD
  übernimmt.

## Abschnitt 0: Shell-Allowlist (freigegeben)

- `lean-herdr check` liest die lean-ctx-Config mit `tomllib`, nimmt `shell_allowlist` plus
  `shell_allowlist_extra` und prüft das erste Wort jedes Gate-Befehls.
- Pflichtliste: `herdr`, `wt`, `lean-herdr` (Werkzeuge, die `INSTALL.md` freigibt) und die
  Gate-Programme `uv`, `ruff`, `ty`, `pytest`, `git`. Verifiziert: alle stehen in
  `shell_allowlist` der Config. Für die Gate-Programme gibt es kein neues `lean-ctx allow`.
- Fehlt der Schlüssel `shell_allowlist`, meldet der Check „nicht prüfbar“ statt „fehlt“.
- Pfad der Config: nicht fest verdrahten. Autoritativ ist die Zeile `Config:` in
  `lean-ctx allow --list`. Fallback ist die Auflösung von lean-ctx: `LEAN_CTX_CONFIG_DIR`, dann
  Einzelverzeichnis-Modus (`LEAN_CTX_DATA_DIR` oder Legacy-Installation), dann
  `$XDG_CONFIG_HOME/lean-ctx`, Default `~/.config/lean-ctx`.
- Hinweis: `_check_gateway` in `checkcmd.py:890` nutzt nur `LEAN_CTX_CONFIG_DIR` oder
  `~/.config/lean-ctx` und ignoriert `XDG_CONFIG_HOME` und den Legacy-Pfad. Das ist eine
  Dieser Fix gehört zu Sektion 0 und wird dort umgesetzt.
- Akzeptanz: `lean-herdr check` meldet ein fehlendes Gate-Programm. Fehlt der Schlüssel
  `shell_allowlist`, meldet er „nicht prüfbar“.
- Ersetzt `_check_allowlist` (`checkcmd.py:191`). Dessen Warnung „lean-ctx allow lean-herdr“
  entfällt, sonst laufen zwei Checks parallel.
- Tests: Die Tests in `tests/test_checkcmd.py`, die den alten Hinweis prüfen, werden auf den
  neuen Check umgestellt.
- Doku: `INSTALL.md:40-42` (`lean-ctx allow herdr`, `lean-ctx allow wt`, `lean-ctx allow
  lean-herdr`) bleibt unverändert. Diese Programme müssen erlaubt sein. Der Check prüft sie
  zusammen mit den Gate-Programmen (siehe Pflichtliste oben).

## Abschnitt 0b: ctx_shell verpflichtend (Claude-Seite, Entwurf)

Begründung: Der User will, dass alle Shell-Arbeit der Worker über `ctx_shell` läuft. Die Gates
liefen bisher über Bash. Über `ctx_shell` komprimiert und zählt lean-ctx die Ausgabe. Der
Reviewer-Fehler selbst ist damit nicht erklärt.

- Die Claude-Rollen (`builder.json`, `reviewer.json`, `plan-writer.json`, `plan-reviewer.json`)
  erlauben `mcp__lean-ctx__*` und sperren `mcp__lean-ctx__ctx_patch`, `ctx_edit`, `ctx_refactor`.
  Das spiegelt `opencode.jsonc`, wo `lean-ctx_*` erlaubt ist.
- Startcheck: Jeder Worker ruft als erste Aktion `ctx_shell` mit `echo ready` auf. Schlägt das
  fehl, lädt er das Schema einmal per `ToolSearch` mit `select:mcp__lean-ctx__ctx_shell` und
  versucht es erneut. Schlägt auch das fehl, meldet er `lean-herdr report fail` mit dem exakten
  Fehlertext und beginnt keine Arbeit. Die Meldung „nicht ladbar, also nehme ich Bash“ ist
  ausdrücklich verboten.
- Fallback-Sperre: Shell-Arbeit läuft über `ctx_shell`, nicht über Bash. Dazu zählen die
  Gate-Befehle und `wt step diff`. Ein Ausweichen auf Bash ist kein Fallback, sondern
  Abweichung vom Auftrag und muss dem Orchestrator gemeldet werden.
- Rechte: Heute erlaubt keine Claude-Rolle `mcp__lean-ctx__ctx_shell`. Das ist eine Ursache,
  die das Muster des Fehlers erklären kann. In einer unbeaufsichtigten Pane wird eine fehlende
  Freigabe zu einem blockierten Worker. Die Freigabe ist daher Teil dieser Änderung, nicht
  optional.
- Probelauf (Haiku, Reviewer-Settings): `ctx_shell` direkt aufrufbar, kein `ToolSearch` nötig.
  `ls` wurde von der Allowlist blockiert.
- Akzeptanz: Ein Haiku-Probe mit der Reviewer-Settings-Datei führt `ctx_shell` mit
  `echo probe-ok` aus, und die Gates laufen über `ctx_shell`.

## Abschnitt A: Fortschrittsnotizen und Wartelogik (Vorschlag)

- Neuer Verb `lean-herdr report note --task <id> --message <text>`. Er hängt an den Order-Log
  (`orders/orderlog.py`) ein Ereignis `note` mit Zeitstempel an. Der Status der Order bleibt
  unverändert.
- Freigabe: `report note *` steht in den Allowlists von `builder`, `reviewer`, `plan-writer`
  und `plan-reviewer`, in `claude/*.json` und in `opencode.jsonc`.
- Ein Worker schreibt während seines Turns `lean-herdr report note`.
  Die Rollen-Prompts von builder, reviewer, plan-writer und plan-reviewer verlangen eine Notiz
  mindestens alle 10 Minuten während langer Arbeit.
- Config: `[await]` mit `note_max_age_min = 10` und `max_cycles = 3`. Fehlt der Abschnitt, gelten
  diese Werte.
- Wartelogik: Läuft die `--timeout-ms`-Frist eines `dispatch --await` ab, ohne Antwort, prüft der
  Await die letzte Notiz der Order. Ist sie jünger als `note_max_age_min`, wartet er eine weitere
  Frist, höchstens `max_cycles` Mal. Sonst antwortet er wie bisher mit `no_reply`. Eine Notiz
  verlängert nicht rückwirkend.
- Die Eskalation nennt das Alter der letzten Notiz, oder „keine Notiz“.
- Akzeptanz: Eine Notiz bei T-5 Minuten verhindert die Eskalation bei T+10 Minuten. Ohne Notiz
  bleibt die Eskalation wie bisher.
- Trade-off: `orders/report.py` begründet die Grenze der Subcommands ausdrücklich. Ein neuer Verb
  ändert den Gate und muss in `claude/*.json` und `opencode.jsonc` freigegeben werden.

## Abschnitt B: Worktree-Provisionierung (Vorschlag)

- Gemessen: `wt switch --base @` übernimmt nur committetes HEAD. Acht Skill-Verzeichnisse unter
  `.claude/skills/` sind gitignored und fehlen im Worktree. Rollen, Briefs und Claude-Settings
  sind getrackt. `.lean-ctx/lean-herdr/config.toml` ist uncommitted geändert.
- Vorschlag: `dispatch` kopiert nach dem Anlegen des Worktrees die Dateien, die eine Rolle
  braucht, aus dem Repo, ohne zu committen. Die Liste liegt in
  `lean_herdr/templates/worktree-files.toml`, eine Tabelle pro Rolle mit Pfaden relativ zum
  Repo-Root. Format:

  ```toml
  [builder]
  files = [
    ".claude/skills/herdr/SKILL.md",
    ".claude/skills/lmd-brainstorm/SKILL.md",
    ".lean-ctx/lean-herdr/config.toml",
  ]
  ```

  `reviewer`, `plan-writer` und `plan-reviewer` bekommen dieselbe Liste. Die acht
  Skill-Verzeichnisse werden vollständig aufgenommen.
- Kopierregel: Eine Datei wird nur kopiert, wenn sie im Worktree fehlt. Bestehende Dateien
  werden nie überschrieben. Fehlt eine Quelldatei, bricht `dispatch` mit Fehler ab, statt den
  Worker ohne Skill zu starten.
- Akzeptanz: Nach `dispatch` für eine Rolle sind alle Dateien der Liste im Worktree, und keine
  bestehende Datei wurde geändert.
- Alternative: Skills ent-ignorieren und committen. Verworfen, weil die Historie sonst
  Skill-Dateien aufnimmt.

## Abschnitt C: plan-writer und plan-reviewer (entschieden)

- Rollen, Templates und Claude-Settings bleiben erhalten.
- Die Panes von plan-writer und plan-reviewer schließt der Orchestrator, sobald der jeweilige
  Schritt abgeschlossen ist (`done`, `result` oder `escalate`). Der nächste Schritt startet sie
  neu. Außerhalb eines Plans gibt es keine Plan-Worker-Panes.
- Offen: Welcher Befehl schließt nur die Panes einer Rolle? Laut Orchestrator-Rolle schließt
  `lean-herdr dispatch close --worktree <branch>` die Panes eines Branches. Ob sich das nach
  Rolle filtern lässt, ist nicht geprüft.
- Akzeptanz: Nach einem `result` existiert keine Pane mit Rolle plan-writer oder plan-reviewer.

## Offene Punkte

- Ob ein Claude-Worker im echten Lauf den lean-ctx-MCP-Server sieht, ist ungeklärt. Der User-Scope
  (`~/.claude.json`) ist gesperrt und wurde nicht gelesen. Sektion 0b ist eine Anforderung des
  Users, keine Behebung dieses Fehlers.
- Die Aufteilung in vier Pläne ist ein Vorschlag, noch nicht entschieden.
- Der Probe-Agent `probe-haiku` in Pane `w3:pD` ist geschlossen.
