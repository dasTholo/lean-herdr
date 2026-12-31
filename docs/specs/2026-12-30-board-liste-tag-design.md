---
title: "Spec: Aufgaben als JSON mit Ketten, Tag je Projekt"
status: freigegeben
date: 2026-12-30
tasks: [c-5, b-19]
---

# Spec: Aufgaben als JSON mit Ketten, Tag je Projekt

Stand der Aufgaben: [[Lean-Herdr Todo]]. Diese Spec liegt gleichlautend im Repo unter `docs/specs/2026-12-30-board-liste-tag-design.md`, weil Agents sie dort im Worktree lesen.

## 1. Ziel

`orch` beantwortet die Frage nach offenen, angefangenen und abgeschlossenen Aufgaben mit einem Befehl, ohne das Todo zu lesen. Mehrere Projekte im selben Vault haben je einen eigenen Tag und trotzdem ein gemeinsames Board.

**Nicht enthalten:** Karten auswählen und abarbeiten sowie geänderte Bedingungen für „Bereit“ (`b-14`), selbst mergen und pushen (`e-7`), mehrere Orchestratoren (`e-8`), Abhängigkeiten auf Aufgaben anderer Projekte.

## 2. `c-5`: `lean-herdr board list`

```text
lean-herdr board list [--column <Spalte>] [--section <Überschrift>] [--archive]
```

Der Befehl liest nur. Er ändert weder Todo noch Gedächtnis noch Verlauf. Die Antwort ist wie bei den anderen Befehlen eine JSON-Zeile mit `ok`, Exit immer 0.

**Beispiel:**

```json
{"ok": true,
 "counts": {"Offen": 24, "Bereit": 0, "In Arbeit": 4, "PrePush": 0, "Abnahme": 9, "Done": 0, "Verworfen": 1},
 "tasks": [
  {"id": "b-14", "title": "…", "column": "Offen", "section": "B Aufbau und Oberfläche",
   "waits_for": ["c-2", "c-3", "e-7"], "waits_for_all": ["c-2", "c-1", "c-3", "e-7"], "blocks_all": []}]}
```

**Felder je Aufgabe:**

| Feld | Inhalt |
|---|---|
| `id`, `title`, `column` | wie bei `board show` |
| `section` | die nächste Überschrift über der Aufgabe, `null` ohne Überschrift |
| `waits_for` | direkte Abhängigkeiten, die noch nicht erledigt sind |
| `waits_for_all` | dasselbe über alle Stufen |
| `blocks_all` | alle Aufgaben, die noch auf diese warten, über alle Stufen |
| `run` | `slug`, `phase`, `question`, `trouble` wie bei `board show`, `null` ohne Lauf |
| `run_unknown` | nur wenn der Lauf nicht lesbar ist, dann `true` und kein `run` |

**Regeln:**

1. **Erledigt** ist eine Abhängigkeit nach derselben Regel wie bei „Bereit“: Ihre ID steht nicht mehr im Todo oder die Aufgabe steht auf „Done“. Beide Stellen benutzen dieselbe Funktion.
2. Ist eine Aufgabe selbst erledigt, sind `waits_for` und `waits_for_all` leer, und sie hält niemanden auf. Die Kette endet an ihr.
3. Eine verworfene Aufgabe, an der noch andere hängen, gilt nicht als erledigt. Sie bleibt in deren `waits_for` sichtbar.
4. Eine offene Unteraufgabe mit ID kann eine Abhängigkeit sein, ist aber keine Karte. Sie steht in `waits_for`, hat aber keinen eigenen Eintrag. Die Kette endet an ihr.
5. **Kreise:** Hängen Aufgaben im Kreis voneinander ab, meldet eine Warnung `dependency_cycle: b-1 -> b-2 -> b-1`. Es gibt eine je Gruppe von Aufgaben, die alle voneinander abhängen, mit einem kürzesten Kreis dieser Gruppe. Die Listen bleiben endlich und nennen die Aufgabe selbst nicht.
6. **Tippfehler:** Eine Abhängigkeit, deren ID in keiner Todo- und Archivnotiz des Vaults vorkommt, meldet `unknown_dependency: b-14 -> x-9`. Sind Notizen nicht lesbar, entfällt diese Prüfung und die vorhandene Warnung `ids_unreadable` erscheint.
7. Die Reihenfolge ist die des Todos. In den Ketten folgt auf jede Aufgabe zuerst ihre eigene Kette, jede ID einmal.
8. `--column` nimmt dieselben Namen wie `board move`. `--section` vergleicht wie `board add` und schließt tiefere Überschriften ein. Unbekannte Namen geben `unknown_column` und `unknown_section`.
9. Die Filter wählen nur aus, welche Aufgaben in `tasks` stehen. `counts` und die Ketten rechnen immer mit dem ganzen Todo.
10. Aufgaben mit `ent-` stehen mit in der Liste. Doppelte und falsch gesetzte IDs melden dieselben Warnungen wie ein Abgleich, höchstens fünf und die Zahl der übrigen. Ein Zyklus steht dabei vor allen anderen.
11. Der Befehl hält die vorhandene Grenze von vier Sekunden für Git und lean-md ein.

**Archiv:** Mit `--archive` kommt `archived` hinzu, eine Liste nur aus `id`, `title` und `done` (Datum aus dem Feld `completion`, sonst `null`). Kein anderer Text der Archivnotiz verlässt den Befehl, auch nicht in Fehlern. Ohne die Option sagt die Antwort nichts über das Archiv. Mit `--column` oder `--section` zusammen ist sie ein `usage_error`.

**`orch`:** Die Claude- und opencode-Vorlagen erlauben den Befehl dort, wo sie `board show` erlauben. Der Rollenprompt sagt: Fragen nach dem Stand der Aufgaben beantwortet `board list`, nicht das Lesen des Todos. `--archive` nur, wenn der Mensch ausdrücklich nach erledigten Aufgaben fragt.

## 3. `b-19`: Tag je Projekt

Neuer, freiwilliger Schlüssel in der `config.toml` des Vaults:

```toml
[board.noo-kugel]
todo = "Noo-Kugel/Noo-Kugel Todo.md"
archive = "Noo-Kugel/Noo-Kugel Todo Erledigt.md"
solo = "Noo-Kugel/Einzelaufträge.md"
tag = "#lh/noo-kugel"
```

1. Ohne `tag` gilt `#lh`. Vorhandene Einträge funktionieren unverändert.
2. Erlaubt sind `#lh` und genau eine Stufe darunter: `#lh/<name>` mit Buchstaben, Ziffern, `-` und `_`, davon mindestens ein Zeichen keine Ziffer. Alles andere ist ein Fehler der Konfiguration, der Schlüssel und Wert nennt. So findet `tag includes #lh` immer alle Projekte und `tag includes #lh/noo-kugel` nur eines.
3. Der Abgleich setzt den eingestellten Tag. Steht an der Aufgabe schon `#lh` oder ein anderer Tag unter `#lh/`, ersetzt er ihn an derselben Stelle. Mehrere davon werden zu einem. Andere Tags des Menschen bleiben unberührt.
4. Zitate im Text der Aufgabe sind keine Tags: `` `#lh` `` in einem Code-Span bleibt stehen und zählt nicht.
5. `board add` und die Notiz der Einzelaufträge benutzen denselben Tag. Titel in Antworten enthalten keinen Tag dieser Familie.
6. Ein zweiter Abgleich ändert nichts mehr.
7. Die Archivnotiz wird nicht umgeschrieben.
8. Fehlerhafte Werte in der Tabelle eines anderen Projekts verhalten sich wie dessen andere Fehler heute.

Das README beschreibt den Schlüssel und die beiden Filter, für ein Projekt und für alle.

## 4. Restpunkte aus dem Lauf `cols-adopt`

1. `_refocus` meldet Erfolg, wenn `pane layout` nicht lesbar ist. Es soll dann die vorhandene `note` geben.
2. `plan adopt` nennt bei einem Timeout von Git irreführende Codes. Ein Timeout oder ein Fehler von Git selbst heißt `git_failed`, nicht `no_branch`, `no_plan` oder `no_spec`.
3. Das README sagt, wie man mit `dispatch cancel` weiterkommt, wenn `plan adopt` zwischen seinen Einträgen abbricht.

## 5. Abnahme

**Tests:** Gates sind `uv run pytest`, `uv run ruff check`, `uv run ruff format --check` und `uv run ty check`. Jeder Punkt hat einen Test, der ohne die Änderung fehlschlägt, ausgenommen Doku. Keine Datei unter `lean_herdr/` überschreitet 800 Zeilen Code. `board list` kommt in ein eigenes Modul, `board/board.py` bekommt nur den Aufruf.

**Nach dem Merge, durch die Planungssitzung:**

1. `lean-herdr board list` am echten Todo: Anzahl und Ketten stimmen mit der Notiz überein, die Notiz bleibt unverändert.
2. In der `config.toml` des Vaults `tag = "#lh/lean-herdr"` setzen: Ein Abgleich stellt alle Karten um, das Board „Aufgaben“ zeigt sie weiter.
3. `orch` beantwortet die Frage nach offenen Aufgaben mit diesem Befehl.

## 6. Aufteilung

Ein Plan mit drei kleinen Aufgaben, eine je Abschnitt 2 bis 4, eine Lane. Der Tag (Abschnitt 3) kommt zuerst, weil die Titel der Liste davon abhängen.
