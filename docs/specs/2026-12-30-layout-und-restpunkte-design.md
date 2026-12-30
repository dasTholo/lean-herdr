---
title: "Spec: Layout reparieren, Restpunkte des Spiegels"
status: freigegeben
date: 2026-12-30
---

# Spec: Layout reparieren, Restpunkte des Spiegels

Stand der Aufgaben: [[Lean-Herdr Todo]]. Umfang: `b-9`, `b-10`, `b-11`.

Diese Spec liegt gleichlautend im Repo unter `docs/specs/2026-12-30-layout-und-restpunkte-design.md`, weil Agents sie dort im Worktree lesen.

## 1. Ziel

Von Hand geschlossene Panes halten keinen Lauf mehr auf, und `orch` steht nach einem Neustart wieder links. Dazu kommen vier kleine Punkte aus den Reviews des Plans `mirror`.

**Nicht enthalten:** Eingaben aus Notizen (`b-5`), OpenRouter (`d-4`), fertige Pläne direkt ausführen (`e-5`), neue Einstellungen in der `config.toml`.

## 2. `b-9`: `dispatch`, wenn nur noch `orch` übrig ist

**Ursache:** `layout.place` sucht im fremden Layout ein Pane, das nicht `orch` gehört. Gibt es keins, endet der Aufruf mit `no_anchor_pane`.

**Verhalten:** Besteht der Tab nur noch aus dem Pane `run.left`, baut `place` die beiden fehlenden Spalten rechts davon neu auf und platziert den Worker danach wie im vollständigen Layout.

- Breiten wie beim ersten Aufbau: `orch` etwa 30 %, Mitte 20 %, rechts 50 %.
- Die beiden neuen Panes sind Platzhalter mit den Labels aus `LABELS`. Die Spalte des Workers verliert ihren Platzhalter wie bisher, die andere behält ihn.
- `orch` wird nie geschlossen, neu gestartet oder umbenannt.
- Die Antwort trägt kein `layout: degraded`.
- Alles läuft unter der vorhandenen Sperre `locked`.
- Scheitert ein Split, lautet der Fehler `pane_split_failed`. Der nächste Aufruf muss danach trotzdem einen Worker platzieren können, notfalls `degraded`.
- `no_anchor_pane` bleibt für den Fall, dass Herdr für das Anker-Pane gar kein Layout liefert.

Fehlt nur eine der beiden Spalten, bleibt es beim heutigen Verhalten (`degraded`).

## 3. `b-11`: `orch` nach einem Neustart links

**Ursache:** Schließt jemand das Pane von `orch`, fehlt der Platz mit dem Label `ORCH_LABEL`. `layout._into_slot` teilt dann das erste Pane und lässt `orch` rechts davon stehen, `degraded`.

**Verhalten:** Ohne freien Platz stellt `_into_slot` die linke Spalte wieder her, wenn alle Bedingungen gelten:

1. Der Tab hat genau zwei Spalten.
2. Die linke Spalte besteht aus genau einem Pane.
3. Der Tab gehört erkennbar zu lean-herdr: Mindestens ein Pane trägt ein Label aus `LABELS`, oder in einem läuft ein Agent mit Namen aus `herdr agent list`.

Dann wird das linke Pane nach rechts geteilt, mit dem Verhältnis aus `SKELETON_RATIOS[1]` sowie cwd und Umgebung von `orch`, und beide Panes tauschen den Platz. Das neue Pane bekommt `ORCH_LABEL`. Das ist derselbe Weg wie in `build_skeleton`. Das bisherige linke Pane behält Label, Inhalt und einen laufenden Agent und steht danach in der Mitte.

- Gelingt der Tausch, trägt die Antwort kein `layout: degraded`. Scheitert er, startet `orch` trotzdem, `degraded`.
- In jedem anderen Fall bleibt es beim heutigen Verhalten. Ein fremdes Layout wird nicht umgebaut.
- Der Weg über die Taste (`handle_bootstrap`) nutzt denselben Kern und verhält sich gleich.

## 4. `b-10`: Restpunkte des Spiegels

### 4.1 Mehrzeiliger Wert mit Leerzeile

`notes._merge_values` ersetzt den Wert eines eigenen Schlüssels und lässt dessen Folgezeilen weg, hört aber bei einer Leerzeile auf. Der Rest des alten Werts bleibt dann ohne Schlüssel stehen, und das Frontmatter ist kaputt.

**Verhalten:** Leerzeilen innerhalb eines solchen Werts gehören dazu und fallen mit weg. Eine Leerzeile, auf die ein neuer Schlüssel oder das Ende des Frontmatters folgt, bleibt stehen. Mehrzeilige Werte unter fremden Schlüsseln bleiben unverändert, auch mit Leerzeilen.

### 4.2 BOM am Anfang der Notiz

Beginnt eine Notiz mit einem BOM (`U+FEFF`), erkennt `notes.merge` ihr Frontmatter nicht und setzt ein zweites davor.

**Verhalten:** Ein BOM am Anfang wird beim Zusammenführen entfernt. Das vorhandene Frontmatter wird erkannt und nur an den eigenen Schlüsseln geändert. Eine Notiz, die nur aus einem BOM besteht, gilt als leer.

### 4.3 `overview` schreibt nichts

Ist die Markerdatei `root` im Zustandsordner vorhanden, aber leer, füllt `state_dir` sie beim Aufruf von `lean-herdr overview`.

**Verhalten:** `overview` legt nichts an und ändert nichts, auch bei fehlender oder leerer Markerdatei. Nennt der Marker ein anderes Repo, bleibt der Fehler `state_root_mismatch`. Die schreibenden Befehle und `state_dir` selbst verhalten sich wie bisher.

### 4.4 Test für das Recht des Orchestrators

`tests/test_worker_permissions.py` prüft für den Orchestrator unter opencode auch das Muster `lean-herdr overview *`. Am Recht selbst ändert sich nichts.

## 5. Abnahme

**Tests:** Gates sind `uv run pytest`, `uv run ruff check`, `uv run ruff format --check` und `uv run ty check`. Jeder Punkt aus den Abschnitten 2 bis 4 hat einen Test, der ohne die Änderung fehlschlägt. Ausnahme ist 4.4, dort fehlt nur der Test. Herdr wird durch das vorhandene Double ersetzt. Vorhandene Tests zum fremden Layout bleiben gültig, geändert werden nur solche, die das bisherige Verhalten aus den Abschnitten 2 und 3 festschreiben.

**Doku:** Die Stellen im README zu `layout: degraded` und `workspace up` beschreiben das neue Verhalten.

**Von Hand, nach dem Merge:**

1. Alle Panes außer `orch` schließen, dann einen Auftrag starten: Der Worker läuft, und das Layout hat wieder drei Spalten.
2. Das Pane von `orch` schließen und `lean-herdr workspace up` ausführen: `orch` steht links, die Antwort enthält kein `degraded`.

## 6. Aufteilung

Ein Plan mit wenigen kleinen Aufgaben: Layout (Abschnitte 2 und 3) und Spiegel (Abschnitt 4). Beide Teile berühren keine gemeinsamen Dateien.
