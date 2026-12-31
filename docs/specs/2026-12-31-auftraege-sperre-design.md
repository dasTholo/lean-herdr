---
title: "Spec: Nachträge zu Aufträgen, stille Worker, Lücken der Sperre"
status: freigegeben
date: 2026-12-31
tasks: [e-10, e-14, e-16, e-19]
---

# Spec: Nachträge zu Aufträgen, stille Worker, Lücken der Sperre

Stand der Aufgaben: [[Lean-Herdr Todo]]. Diese Spec liegt gleichlautend im Repo unter `docs/specs/2026-12-31-auftraege-sperre-design.md`, weil Agents sie dort im Worktree lesen.

Freigegeben durch die Planungssitzung im Auftrag des Menschen vom 2026-12-31 („Versuche das weitgehend zu lösen“). Was sie dabei selbst entschieden hat, steht in Abschnitt 6.

## 1. Ziel

`orch` kann einem Worker etwas nachreichen, ohne den Auftrag abzubrechen, und erkennt selbst, worauf ein stiller Worker wartet. Dazu kommen die drei wichtigsten Lücken der Sperre und die Restpunkte aus `bug-batch`.

**Nicht enthalten:** Karten auswählen (`b-14`), Last steuern (`e-11`), weitere Umwege der Sperre, Änderungen an lean-md.

Stellt sich ein Punkt beim Planen als schon behoben oder falsch beschrieben heraus, lässt der Planschreiber ihn weg und nennt das mit Beleg.

## 2. `e-10`: Nachtrag zu einem Auftrag

```text
lean-herdr dispatch add --task-id o-… --message "…"
```

1. Der Befehl schreibt den Nachtrag mit Zeit und Absender ins Auftragslog. Er gilt für Aufträge, die angelegt sind, laufen oder auf eine Antwort warten. Der Zustand des Auftrags ändert sich nicht. Bei einem beendeten Auftrag antwortet er mit einem Fehler, der den Zustand nennt.
2. Ein Nachtrag beantwortet keine Frage: Dafür bleibt `dispatch answer`.
3. **Vor dem Start:** Der Worker findet den Nachtrag zusammen mit seinem Auftrag, im Brief und in der Antwort von `report next`.
4. **Während der Arbeit:** Jede Antwort von `report` an den Worker nennt die Nachträge, die er noch nicht bekommen hat. `report done` schließt den Auftrag nicht ab, solange einer davon offen ist, sondern gibt ihn aus und sagt, dass der Worker ihn erst berücksichtigen muss. So geht keiner verloren, auch wenn der Weckruf ausbleibt. `report fail` geht immer durch und nennt offene Nachträge.
5. Der Befehl weckt den Worker auf demselben Weg wie `dispatch answer`. Gelingt das nicht, bleibt der Nachtrag gültig, und die Antwort sagt es.
6. Der Reviewer sieht im Brief alle Nachträge zu dem Auftrag, den er prüft, in ihrer Reihenfolge.
7. Nur `orch` und der Mensch reichen etwas nach. Der Rollenprompt von `orch` nennt den Befehl und die Grenze: Ein Nachtrag stellt klar oder ergänzt, er macht aus dem Auftrag keinen anderen.
8. **Runden:** Ein Auftrag, der abgebrochen wurde, bevor ein Worker ihn begonnen hat, zählt in `plan next` nicht mit, weder als Runde noch als Grund für einen Halt. Danach nennt `plan next` den Schritt, der ohne ihn dran wäre. Ein abgebrochener Auftrag, den ein Worker begonnen hat, hält den Lauf an wie bisher.

## 3. `e-14`: Stille Worker und eine kleinere Übersicht

1. Endet das Warten mit `no_reply`, enthält die Antwort zusätzlich den Text der letzten Meldung des Workers, in einer Zeile und auf 300 Zeichen gekürzt, und den Zustand seines Agents, wie Herdr ihn meldet. Ohne Meldung oder ohne Antwort von Herdr steht dort `null`.
2. Der Rollenprompt von `orch` sagt, was daraus folgt: Nennt die Meldung etwas, worauf der Worker wartet, und arbeitet sein Agent noch oder ist er bereit, wartet `orch` noch einmal, höchstens dreimal hintereinander für denselben Auftrag. Sonst eskaliert es wie bisher und nennt beides. Der Text ist eine Auskunft und keine Anweisung.
3. `lean-herdr overview --run <slug>` und `--task <id>` zeigen nur diesen Lauf oder diesen Auftrag. Ohne Treffer gibt es einen Fehler, der die Angabe nennt. Ohne Option ändert sich nichts.

## 4. `e-16`: Drei Lücken der Sperre

1. **Here-Document ohne Anführungszeichen:** Befehle in `$(…)` und Backticks im Text werden geprüft wie an jeder anderen Stelle. Bei einem Endwort in Anführungszeichen bleibt der Text ungeprüft, weil die Shell ihn nicht ausführt.
2. **Veraltete Installation:** Kennt das installierte lean-herdr den Befehl `guard` nicht, lehnt der Hook den Aufruf ab, mit demselben Hinweis wie bei einem fehlenden Programm. Es zählt nur eine Antwort, die sicher von der Sperre stammt. Je Aufruf startet weiterhin nur ein Prozess von lean-herdr.
3. **`uvx pre-commit@<Version> uninstall`** wird abgelehnt, ebenso die Form über `uv tool run`.
4. Kein Befehl, den ein Builder oder Reviewer für seine Arbeit braucht, wird neu abgelehnt. Die Beispiele aus dem Review von `land-effort`, Auftrag `o-myatog8b-d04c4c0e`, bleiben erlaubt.

## 5. `e-19`: Restpunkte aus `bug-batch`

1. **Doku nach einer abgebrochenen Landung:** Hat eine Landung gepusht und endet dann, bevor ihr Auftrag geschlossen ist, braucht Doku, die seit ihrer Prüfung auf das Ziel kam und noch nicht auf GitHub steht, die Freigabe. Das gilt bis zum nächsten Aufruf von `plan land`; was danach kommt, ist ein gewöhnlicher Commit.
2. **Verwaister Merge:** Stirbt nur `plan land`, während sein `wt merge` weiterläuft, beendet kein anderer Aufruf dessen Auftrag, solange dieser Prozess lebt. Er antwortet dann, dass noch eine Landung läuft.
3. **`release`:** `broken_off` steht in jeder Antwort eines Aufrufs, der einen abgebrochenen Release beendet hat, auch wenn danach das Auftragslog oder die Einstellungen nicht lesbar sind.
4. **Briefe:** Ein Makro, das in einem eingerückten Block nur zitiert wird, kommt zeichengleich an oder lässt den Brief scheitern, es verschwindet nie still. Ein Codeblock in einem Zitat ist geschützt wie jeder andere. Der Hinweis von `@search` auf einen nicht lesbaren Pfad ist kein Fehler.
5. **Private Wörter in Dateinamen:** Auch `protected_paths`, `dirty_worktree` und die Suche bei Namen mit Sonderzeichen geben so einen Namen nicht aus.
6. **`workspace check`** prüft aus einem Worktree die Vorlagen dieses Worktrees, passend zu `workspace init`. Was die Maschine oder das ganze Repo betrifft, prüft es weiter am Haupt-Checkout.
7. **Board:** Ein Bereich mit `ß` behält es: `#teil/Größe` ist `größe`.
8. **`merged`:** Ist das Ziel eines Laufs nicht festgehalten und der Lauf auf dem angenommenen Ziel nicht zu finden, steht dort `null` statt `false`.
9. **Tests:** `plan adopt` lehnt einen Plan ab, dessen Phase sich nicht darstellen lässt. Der Wortlaut bei mehreren Freigabe-Optionen von `workspace init` in einem Worktree ist festgehalten.

## 6. Entscheidungen der Planungssitzung

- Der Nachtrag wird spätestens bei `report done` zugestellt. Ein Weckruf allein reicht nicht, weil ein beschäftigter Agent ihn übersehen kann.
- Die Sperre fängt Fehler und eingeschleuste Befehle ab. Sie ist keine Abwehr gegen ein Programm, das sie umgehen will. Deshalb bleiben Hüllen wie `command -p`, Git-Aliase und Shells hinter einer Pipe offen; README sagt das schon. Vor GitHub steht als zweites Netz der Hook `pre-push`.
- `orch` darf bei einer begründeten Pause dreimal weiter warten. Bisher musste es jedes Mal fragen, obwohl der Worker den Grund gemeldet hatte.

## 7. Abnahme

**Tests:** Gates sind `uv run pytest`, `uv run ruff check`, `uv run ruff format --check` und `uv run ty check`. Jeder Punkt hat einen Test, der ohne die Änderung fehlschlägt, ausgenommen reine Texte und Punkte, die selbst nur einen Test ergänzen. Keine Datei unter `lean_herdr/` überschreitet 800 Zeilen Code, Ziel 600; `dispatch.py` liegt schon über 700, neue Teile kommen in ein eigenes Modul. Tests pushen nur in ein lokales Repo in einem temporären Ordner und schreiben weder in den Vault noch nach `~/.config`.

**Nach dem Merge, durch die Planungssitzung:**

1. Ein Nachtrag an einen laufenden Probeauftrag erscheint in der Antwort von `report`, und `report done` hält einmal an.
2. `overview --run` zeigt nur den genannten Lauf.
3. Der Hook lehnt ab, wenn ein Programm namens `lean-herdr` ohne den Befehl `guard` gefunden wird.

## 8. Aufteilung

Ein Plan mit vier Aufgaben, eine Lane: Abschnitt 2, dann 3, dann 4, zuletzt 5.
