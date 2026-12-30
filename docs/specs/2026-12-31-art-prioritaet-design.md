---
title: "Spec: Art und Priorität je Aufgabe, Blocker auf der Karte"
status: freigegeben
date: 2026-12-31
tasks: [c-6, c-12, c-7, e-9]
---

# Spec: Art und Priorität je Aufgabe, Blocker auf der Karte

Stand der Aufgaben: [[Lean-Herdr Todo]]. Diese Spec liegt gleichlautend im Repo unter `docs/specs/2026-12-31-art-prioritaet-design.md`, weil Agents sie dort im Worktree lesen.

Freigegeben durch die Planungssitzung im Auftrag des Menschen vom 2026-12-31 („Versuche das weitgehend zu lösen“). Was sie dabei selbst entschieden hat, steht in Abschnitt 7.

## 1. Ziel

lean-herdr kennt zu jeder Karte Art, Priorität und Bereich und nennt eine eindeutige Reihenfolge. Der Mensch sieht auf dem Board, worauf eine blockierte Karte wartet. Dazu kommen zwei kleine Bugs.

**Nicht enthalten:** Karten auswählen und abarbeiten (`b-14`), Bereiche festlegen und prüfen (`c-13`), das Formular (`c-8`).

**Voraussetzung:** Der Lauf `land-effort` ist in `dev`. Beide ändern `board/config.py` und `board/listing.py`.

## 2. `c-6`: Art, Priorität und Bereich lesen

```toml
[board.lean-herdr]
type_tag = "#typ"
types = ["bug", "feature", "deps", "docs", "chore", "research"]
area_tag = "#teil"
```

1. Alle drei Schlüssel sind freiwillig, die Werte oben sind die Vorgaben. `types` legt zugleich die Reihenfolge fest. Eine leere Liste, doppelte Namen, falsche Typen, ein ungültiges Tag und gleiche oder ineinander liegende Tags (`tag`, `type_tag`, `area_tag`, `branch_tag`) sind Fehler der Konfiguration.
2. **Art:** genau ein Tag `#typ/<name>` in der Titelzeile. Ohne Tag ist die Art `null`, ohne Warnung. Eine unbekannte Art meldet `unknown_type: c-6: #typ/foo`, mehrere `ambiguous_type: c-6: bug, docs`. In beiden Fällen ist die Art `null`.
3. **Priorität:** das Feld `[priority:: …]` des Tasks-Plugins mit `highest`, `high`, `medium`, `low` oder `lowest`. Ohne Feld gilt `normal`, zwischen `medium` und `low`, wie im Plugin. Ein unbekannter Wert oder mehrere Felder melden `unknown_priority` beziehungsweise `ambiguous_priority` und zählen als `normal`.
4. **Bereich:** alle Tags `#teil/<name>`, null oder mehr. Hier werden sie nur gelesen, nichts wird geprüft.
5. Zitate in einem Code-Span sind keine Tags. lean-herdr ändert an vorhandenen Karten weder Art, Priorität noch Bereich.
6. Die Titel in allen Antworten enthalten diese Tags nicht mehr, auch nicht das Branch-Tag.

## 3. `c-6`: Reihenfolge und Ausgabe

```text
lean-herdr board list [--type <Art>] [--priority <Stufe>] [--ranked] …
lean-herdr board add … [--type <Art>] [--priority <Stufe>]
```

1. Neue Felder je Aufgabe: `type`, `priority`, `priority_effective` und `areas`.
2. **`priority_effective`** ist die höchste Priorität aus der eigenen und denen aller noch nicht abgeschlossenen Karten, die über alle Stufen auf diese warten. Verworfene und erledigte Karten vererben nichts. Kreise bleiben endlich. Die Notiz ändert sich dadurch nicht.
3. **`--ranked`** sortiert nach: `priority_effective`, Reihenfolge der Art in `types` (ohne Art zuletzt), Anzahl der noch nicht abgeschlossenen Karten in `blocks_all` (mehr zuerst), Stellung im Todo. Ohne die Option bleibt die Reihenfolge des Todos.
4. `--type` und `--priority` filtern wie `--column`, `--priority` nach der eigenen Stufe. Alle Filter lassen sich verbinden. `counts`, Vererbung und Ketten rechnen immer mit dem ganzen Todo. Unbekannte Werte geben `unknown_type` und `unknown_priority` mit den erlaubten Werten. Mit `--archive` zusammen sind die neuen Optionen ein `usage_error`.
5. `board add` schreibt Art und Priorität so, dass das Tasks-Plugin alle Felder liest: Tags vor den Feldern, `[priority:: …]` hinter der ID. `normal` schreibt kein Feld. Ein ungültiger Wert legt keine Karte an.
6. Der Rollenprompt von `orch` nennt `--ranked` für die Frage, was als Nächstes dran ist. Auswählen und Starten bleibt beim Menschen, bis `b-14` gebaut ist.

## 4. `c-12`: Blocker auf der Karte

Probe am echten Board vom 2026-12-31: Tasks Kanban zeigt nur die Titelzeile, eine Unterzeile ist dort nicht zu sehen. Eine Angabe in Klammern am Ende des Titels ist gut lesbar.

```text
- [ ] Titel (Wartet auf: c-6 (Offen), e-7 (In Arbeit), 1 von 3 gelöst) #lh/lean-herdr  [id:: b-14]  [dependsOn:: …]
```

1. Der Abgleich schreibt die Angabe hinter den Titel, vor die Tags und Felder am Zeilenende. Er ändert sie, sobald sich eine Abhängigkeit bewegt, und entfernt sie, wenn alle gelöst sind. Der Wortlaut steht in `de.toml`.
2. Genannt werden die direkten Abhängigkeiten, die noch nicht gelöst sind, in der Reihenfolge von `dependsOn`, jede einmal, mit ihrer Spalte. Ab der sechsten steht nur noch die Anzahl der übrigen (`und 2 weitere`). „n von m gelöst“ zählt alle, jede einmal.
3. **Drei Zustände:** gelöst, offen und **nicht gefunden**. Eine ID, die in keiner Todo- und Archivnotiz des Vaults vorkommt, erscheint als `x-9 (nicht gefunden)` und gilt nicht mehr als gelöst: Sie steht in `waits_for`, und „Bereit“ lehnt die Karte ab. Sind Notizen des Vaults nicht lesbar, gilt sie weiter als gelöst wie heute, denn dann ist sie vielleicht nur archiviert. Alle Stellen benutzen dieselbe Funktion.
4. Karten auf „Done“ und „Verworfen“ tragen keine Angabe. Karten mit `ent-` bekommen sie wie alle anderen, verschoben werden sie weiterhin nie. Bei einer doppelten ID bleibt die Zeile, wie sie ist.
5. Titel in Antworten, im Auftragslog und im Verlauf enthalten die Angabe nicht. Text des Menschen in Klammern bleibt stehen, auch wenn er mit „Wartet auf:“ beginnt, aber nicht die ganze Form hat.
6. Lehnt lean-herdr „Bereit“ ab, nennt es die Blocker in derselben Form mit Spalte.
7. Ein zweiter Abgleich ändert nichts mehr. Hängt eine Karte nur an sich selbst oder in einem Kreis, bleibt die Angabe stehen, und `dependency_cycle` meldet `board list` wie bisher.

## 5. `c-7`: Doppelte ID

Eine Karte auf „Done“ hat auch bei doppelter ID leere `waits_for`, `waits_for_all` und `blocks_all`. Die Warnung `duplicate_id` bleibt.

## 6. `e-9`: `plan adopt` bei einem Fehler von Git

1. Schlägt ein Aufruf von Git beim Laden oder Vergleichen des Plans fehl, antwortet lean-herdr `git_failed`. Der Fehler darf weder als unveränderter Plan noch als fehlende Datei durchgehen. Der Planschreiber sucht alle Aufrufe auf diesem Weg ab, auch `git diff`.
2. Jede Antwort `git_failed` enthält den Fehlertext von Git, in einer Zeile und gekürzt.
3. Liegt `--spec` außerhalb des Repos, sagt die Antwort genau das statt `git_failed`.

## 7. Entscheidungen der Planungssitzung

- Die Angabe steht in der Titelzeile. Die bestätigte Form „Wartet auf: …“ bleibt, nur der Ort ist anders, weil die Unterzeile auf dem Board unsichtbar ist. An der Karte war das als offene Frage festgehalten.
- Eine fehlende Art ist keine Warnung, sonst verdeckt sie bei den vielen alten Karten die echten.
- Kurze Beschreibungen je Art und Bereich (Idee aus Operon) kommen mit `c-13`, wo Agents sie brauchen.

## 8. Abnahme

**Tests:** Gates sind `uv run pytest`, `uv run ruff check`, `uv run ruff format --check` und `uv run ty check`. Jeder Punkt hat einen Test, der ohne die Änderung fehlschlägt, ausgenommen Doku. Keine Datei unter `lean_herdr/` überschreitet 800 Zeilen Code, Ziel 600; Lesen von Art und Priorität sowie die Reihenfolge kommen in ein eigenes Modul. README und Vorlage der `config.toml` beschreiben die Schlüssel.

**Nach dem Merge, durch die Planungssitzung:**

1. `board list --ranked` am echten Todo: Die Reihenfolge stimmt mit einer Rechnung von Hand für die ersten zehn Karten überein.
2. Nach einem Abgleich zeigt das Board „Aufgaben“ an `b-14` die Blocker mit Spalte. Ein zweiter Abgleich lässt die Notiz unverändert, und das Tasks-Plugin erkennt weiter alle Felder.

## 9. Aufteilung

Ein Plan mit vier Aufgaben, eine Lane: Abschnitt 2, dann 3, dann 4 mit 5, zuletzt 6.
