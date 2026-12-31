---
title: "Spec: Bug-Runde nach land-effort und kind-prio"
status: freigegeben
date: 2026-12-31
tasks: [e-15, e-18, c-16, e-17, d-12]
---

# Spec: Bug-Runde nach land-effort und kind-prio

Stand der Aufgaben: [[Lean-Herdr Todo]]. Diese Spec liegt gleichlautend im Repo unter `docs/specs/2026-12-31-bug-runde-design.md`, weil Agents sie dort im Worktree lesen.

Freigegeben durch die Planungssitzung im Auftrag des Menschen vom 2026-12-31 („Versuche das weitgehend zu lösen“). Was sie dabei selbst entschieden hat, steht in Abschnitt 7.

## 1. Ziel

Bekannte Fehler aus den letzten beiden Läufen beheben, bevor neue Funktionen darauf aufbauen. Keine neuen Befehle und keine neuen Schlüssel.

**Nicht enthalten:** die Umwege der Sperre (`e-16`), Abhängigkeiten zwischen zwei Projekten (`c-17`), Änderungen an lean-md.

Stellt sich ein Punkt beim Planen als schon behoben oder falsch beschrieben heraus, lässt der Planschreiber ihn weg und nennt das mit Beleg.

## 2. `e-15`: `workspace init` in einem Worktree

1. In einem verknüpften Worktree schreiben `workspace init`, `--update` und `--force` alle Dateien und die Lock-Datei in diesen Worktree. Der Haupt-Checkout bleibt unverändert. Das gilt auch für `lean-md skill install --local`.
2. `--trust-claude`, `--link-plugin` und `--approve-hooks` gelten für die ganze Maschine oder das ganze Repo. In einem Worktree antworten sie mit einem Fehler, der den Haupt-Checkout nennt, und ändern nichts.
3. `root` in der Antwort nennt den Ordner, in den geschrieben wurde. Aus einem Unterordner gilt der Worktree, zu dem er gehört.
4. Im Haupt-Checkout ändert sich nichts.

## 3. `e-18`: Der Brief gibt den Plan zeichengleich wieder

Messung vom 2026-12-31 mit dem installierten lean-md: In einem Codeblock wird `@name` am Zeilenanfang ausgewertet, ebenso hinter einem Aufzählungszeichen mit Leerraum (`+    @property`) und jedes `{{ … }}`. Statt der Zeile steht dort `<!-- lmd:{{ }} eval err: … -->`. Unverändert bleiben `+@cache`, ` @property` und eingerückte Decorators ohne Diff-Zeichen. Der Exit-Code ist 0.

1. Code, den der Plan in einem Codeblock zeigt, kommt in `plan brief` zeichengleich an, auch in den drei Fällen oben. Gewollte Ersetzungen durch `@call` und die Variablen der Rezepte arbeiten weiter wie heute.
2. Bleibt trotzdem eine solche Fehlermeldung in einem Brief übrig, scheitert `plan brief` mit `render_failed` und nennt Phase und Meldung. Ein Worker bekommt nie einen Brief mit einer verlorenen Zeile.
3. `plan check` prüft jede Phase des Plans genauso und meldet einen Fehler mit der Phase, möglichst mit der Zeile. Zitiert ein Plan so eine Meldung nur als Text, ist das kein Fehler.
4. Wie das gelöst wird, entscheidet der Planschreiber nach einer Messung. Geht Punkt 1 nur teilweise, gelten Punkt 2 und 3, und der Plan nennt die Schreibweise, die ankommt. Diese steht dann im Rollenprompt des Planschreibers.

Dazu aus `e-17`:

5. Der Brief für einen Builder nennt für die Durchsicht der eigenen Änderung `wt step diff` mit dem Commit, auf dem der Auftrag begann. Ohne Ziel vergleicht `wt` mit dem Default-Branch und zeigt fremde Commits.
6. `lean-herdr llm prereview` ohne `--base` nimmt das Ziel des Laufs oder, wo es keines gibt, den Arbeitsbranch aus `[land.<repo>]`.

## 4. `c-16`: Board

1. Wird eine nach „Bereit“ gezogene Karte zurückgestellt, bleibt die Zeile mit dem Grund stehen, auch wenn ihr Blocker im selben Abgleich fertig wird. Sie verschwindet wie bisher beim nächsten Verschieben der Karte.
2. Tags werden ohne Rücksicht auf Groß- und Kleinschreibung erkannt, wie in Obsidian: `#Typ/Bug` ist die Art `bug`. Das gilt für Art und Bereich und für den vorderen Teil des Branch-Tags. Der Name eines Branches behält seine Schreibweise. Die Zeile des Menschen wird nicht umgeschrieben.
3. Bevor eine Karte wegen einer nicht gefundenen ID aus „Bereit“ zurückfällt, liest lean-herdr die anderen Notizen noch einmal. Eine Karte, die währenddessen ins Archiv gewandert ist, gilt dann als gelöst.
4. Drei fehlende Tests: Titel in `board show` ohne die gelesenen Tags, `board add` lehnt eine falsche Art oder Priorität vor `ids_unreadable` ab, `plan next` antwortet `git_failed`, wenn Git beim Suchen des Plans auf dem Ziel scheitert.
5. Texte: README zu `board add` (verlorenes Subjekt) und „the first five by id“ (gemeint ist die Reihenfolge von `dependsOn`), Docstring von `tests/test_ranking.py` und von `_Budget` in `runs.py`, der verdeckte Import `refusal` in `board.py`.

## 5. `e-17`: Landen, Release, Suche, Ziel

1. **`plan land`:** Ist der Lauf schon gemergt, nennt jede Antwort `merged: true`, auch eine mit Fehler.
2. **`plan land`:** Es landet nur, was geprüft wurde. Steht der Branch direkt vor dem Merge auf einem anderen Commit als bei der Prüfung, hält der Befehl vor dem Merge an. Zeigt sich erst danach ein Unterschied, wird nicht gepusht, auch wenn er nur Doku betrifft.
3. **`release`:** Endet ein Release, bevor `main` verschoben ist, wird sein Auftrag als fehlgeschlagen beendet. Wurde das Programm dabei abgeschossen, holt der nächste Aufruf das nach und sagt es in seiner Antwort.
4. **`release`:** Ein Konflikt beim Zurückmergen bleibt in der Antwort stehen, auch wenn danach noch ein Aufruf von Git scheitert.
5. **`scan`:** Die Namen neuer und umbenannter Dateien werden mit denselben Regeln durchsucht wie ihr Inhalt. Der Fund wiederholt den Namen nicht, sondern nennt Commit und Regel und sagt, dass es um einen Dateinamen geht.
6. **Ziel:** Trägt keiner der durchsuchten Branches die Spec, antwortet `dispatch` mit `no_spec` statt still den Arbeitsbranch zu nehmen.
7. **`plan next`:** Ist die Tabelle `[land.<repo>]` fehlerhaft, antwortet der Befehl mit `config_error` und bricht nicht ab.
8. **Rollenprompt von `orch`:** Er sagt, dass ein Branch nach der Landung auf einem anderen Branch als dem Default-Branch stehen bleibt, und nennt den Befehl zum Löschen, der nur einen vollständig gemergten Branch löscht. Lässt die Rolle diesen Befehl nicht zu, bleibt das Löschen beim Menschen, und der Prompt sagt das.
9. **Doku und Tests:** INSTALL nennt für einen frischen Klon zuerst das Auschecken von `dev`. README sagt, dass `dispatch` das Modell aus `--model` nennt, wenn es gesetzt ist. Dazu die Tests, die im Review von `land-effort` als fehlend genannt wurden: angehaltener Push bei fehlerhafter Tabelle `[land]`, der neue Satz im Rollenprompt, Vergleich der Momentaufnahme auch nach einer gescheiterten Prüfung.

## 6. `d-12`: Rollenprompt von `lite`

`.lean-ctx/lean-herdr/roles/lite.md` heißt „Role: Lite“ und enthält den Satz „When a command fails, report fail with its exact error text; never work around it.“ Ein Test prüft beides.

## 7. Entscheidungen der Planungssitzung

- `init` arbeitet im Worktree, statt dort abzulehnen: Builder brauchen genau das, wenn sie eine Vorlage ändern.
- Der Fehler aus `e-18` gehört eigentlich in lean-md. lean-herdr schützt sich trotzdem selbst, weil es mit der installierten Fassung arbeiten muss.
- Ein Dateiname mit einem privaten Wort wird im Fund nicht wiederholt, sonst stünde das Wort im Log.
- Die strengere Regel in Abschnitt 5.2 gilt auch für Doku. Was ohne Prüfung landet, soll der Mensch sehen, bevor es auf GitHub steht.

## 8. Abnahme

**Tests:** Gates sind `uv run pytest`, `uv run ruff check`, `uv run ruff format --check` und `uv run ty check`. Jeder Punkt hat einen Test, der ohne die Änderung fehlschlägt, ausgenommen reine Texte und Punkte, die selbst nur einen Test ergänzen. Keine Datei unter `lean_herdr/` überschreitet 800 Zeilen Code, Ziel 600. Tests pushen nur in ein lokales Repo in einem temporären Ordner und schreiben weder in den Vault noch nach `~/.config`.

**Nach dem Merge, durch die Planungssitzung:**

1. `workspace init --update` in einem Wegwerf-Worktree lässt den Haupt-Checkout unverändert.
2. Der Brief zu einem Plan mit `@property` in einem Diff enthält die Zeile, und kein Brief enthält `eval err`.
3. Ein Abgleich am echten Board ändert nur, was dieser Lauf verlangt.

## 9. Aufteilung

Ein Plan mit vier Aufgaben, eine Lane: Abschnitt 2 mit 6, dann 3, dann 4, zuletzt 5.
