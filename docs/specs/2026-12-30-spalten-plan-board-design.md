---
title: "Spec: Fehlende Spalte, fertiger Plan, Restpunkte des Boards"
status: freigegeben
date: 2026-12-30
tasks: [b-13, e-5, b-18]
---

# Spec: Fehlende Spalte, fertiger Plan, Restpunkte des Boards

Stand der Aufgaben: [[Lean-Herdr Todo]]. Diese Spec liegt gleichlautend im Repo unter `docs/specs/2026-12-30-spalten-plan-board-design.md`, weil Agents sie dort im Worktree lesen.

## 1. Ziel

Eine einzelne von Hand geschlossene Spalte kommt beim nächsten Auftrag wieder. Ein vom Menschen freigegebener Plan läuft ohne Planauftrag und Plan-Review. Das Board hält auch bei einem hängenden Git keinen Agent lange auf.

**Nicht enthalten:** selbst mergen und pushen (`e-7`), ein Board abarbeiten (`b-14`), neue Einstellungen in der `config.toml`.

## 2. `b-13`: Eine fehlende Spalte

**Ursache:** `layout.place` baut Spalten nur neu auf, wenn `run.left` allein im Tab steht. Fehlt genau eine, gilt das Layout als fremd (`degraded`).

**Verhalten:** `place` stellt die fehlende Spalte her und platziert den Worker danach wie im vollständigen Layout, wenn alle Bedingungen gelten:

1. Der Tab hat genau zwei Spalten, die linke besteht nur aus `run.left`.
2. Es ist eindeutig, welche Spalte noch da ist. Das ergibt sich aus dem Label eines Platzhalters oder aus den benannten Agents darin, deren Rolle über `column_for` zu einer Spalte gehört. Alle erkennbaren Panes müssen dieselbe Spalte nennen, und mindestens eines muss erkennbar sein.

In jedem anderen Fall bleibt es beim heutigen Verhalten.

- **Mitte fehlt:** `run.left` nach rechts teilen, Verhältnis `SKELETON_RATIOS[1]`. Das neue Pane ist der Platzhalter der Mitte.
- **Rechts fehlt:** `run.left` ebenso teilen und das neue Pane nach unten in so viele Panes teilen, wie die vorhandene Spalte hat. Dann jedes Pane der vorhandenen Spalte mit einem neuen tauschen (`pane swap`). Die vorhandenen Panes stehen danach in derselben Reihenfolge in der Mitte, von den neuen bleibt rechts eines als Platzhalter, die übrigen werden geschlossen.
- Platzhalter bekommen ihr Label aus `LABELS` und öffnen in `root`.
- Kein Pane mit laufendem Agent wird geschlossen, umbenannt oder neu gestartet.
- Die Antwort trägt kein `layout: degraded`. Alles läuft unter `locked`.
- Scheitert ein Schritt, werden die neuen, leeren Panes wieder geschlossen, soweit möglich. Der Worker wird trotzdem platziert, dann `degraded`.
- `pane swap` verschiebt den Fokus. Stand er vorher auf einem Pane dieses Tabs, bekommt dieses ihn nach dem Umbau zurück, sonst tippt der Mensch plötzlich ins falsche Fenster. Gelingt das nicht, steht es als `note` in der Antwort, ohne `degraded`.

**Gemessen am 2026-12-30 am echten Herdr:** `pane move` ändert innerhalb eines Tabs nichts (`changed: false`). `pane swap` zwischen den Spalten funktioniert, laufende Programme überleben es, und das Ergebnis hat drei Spalten mit etwa 23, 16 und 60 % der Breite.

## 3. `e-5`: Fertigen Plan direkt ausführen

Neuer Befehl:

```text
lean-herdr plan adopt <slug> --spec <pfad>
```

Er hält fest, dass der Mensch den Plan auf dem Branch `plan/<slug>` freigegeben hat. `plan next` beginnt danach mit Aufgabe 1.

**Der Befehl lehnt ab**, mit einem eigenen Fehlercode je Fall, wenn

- der Branch `plan/<slug>` oder der Plan darauf fehlt,
- `plan check` Fehler meldet; sie stehen in der Antwort,
- die Spec nicht auf `main` liegt,
- es zu diesem Slug schon andere Aufträge als Freigaben gibt oder der Plan schon in `main` ist. Solange noch keine Aufgabe beauftragt ist, darf der Mensch einen geänderten Plan also erneut freigeben, es gilt die neueste Freigabe.

**Wirkung:**

- Die Freigabe steht im Auftragslog als abgeschlossener Planauftrag mit Spec und dem Commit, auf dem der Plan geprüft wurde, und ist dort als Freigabe durch den Menschen erkennbar. Sie bekommt keinen Worker und kein Pane.
- `plan next` behandelt sie wie einen Plan mit bestandenem Review. Ein Lauf ohne Freigabe verhält sich wie bisher.
- Unterscheidet sich die Plandatei an der Spitze des Branches von der freigegebenen, bevor Aufgabe 1 beauftragt ist, eskaliert `plan next` mit dem Grund `plan_changed`. Danach gilt dasselbe wie bei einem geprüften Plan heute.
- `plan show`, `overview` und das Board zeigen den Lauf wie jeden anderen, das Board über `tasks` in der Spec.
- Fehlt der Worktree zu `plan/<slug>`, legt ihn der erste Auftrag an, auf dem vorhandenen Branch. Wie das heute geschieht, prüft der Plan. Der Branch wird nie neu erzeugt.

**Rechte:** Den Befehl ruft nur der Mensch oder seine Planungssitzung auf. Die Rollenprompts verbieten ihn `orch` und allen Workern, und ihre Claude- und opencode-Vorlagen verweigern ihn. `orch` bekommt danach nur den Slug genannt; sein Prompt beschreibt diesen Einstieg.

## 4. `b-18`: Restpunkte des Boards

1. **Gesamtzeit:** Ein Abgleich wartet beim Lesen der Läufe insgesamt höchstens 4 Sekunden auf Git und lean-md. Jeder Aufruf bekommt nur die Restzeit. Läufe, die bis dahin nicht gelesen sind, gelten als `run_unknown`: Ihre Karten bleiben stehen, und die Warnung nennt den Grund. `plan next` selbst behält seine bisherigen Zeiten.
2. **Beschädigtes Auftragslog:** Der Abgleich überspringt den Auftrag wie bisher, meldet ihn aber als `order_damaged: <id>`.
3. **Zwei Fehler zugleich:** Schlagen die Notiz der Einzelaufträge und das Todo beide fehl, nennt die Antwort beide.
4. **Falscher Lauf:** `dispatch close` nennt Warnungen eines Laufs nur für dessen Branch `plan/<slug>`, nicht für einen Branch, der wie der Slug heißt.
5. **Test des ganzen Wegs:** Ein Test führt eine Karte mit echtem Git in einem temporären Repo von „Offen“ über „In Arbeit“, „PrePush“ und „Abnahme“ bis „Done“. Nur lean-md und Herdr dürfen ersetzt sein.
6. **Doku:** Das README sagt, dass die Archivnotiz vor dem Eintragen von `[board.<repo>]` vorhanden sein muss und leer sein darf. Der Kommentar zu `LOCK_TIMEOUT_S` nennt alle Wartezeiten.

## 5. Abnahme

**Tests:** Gates sind `uv run pytest`, `uv run ruff check`, `uv run ruff format --check` und `uv run ty check`. Jeder Punkt hat einen Test, der ohne die Änderung fehlschlägt, ausgenommen Doku und 4.5. Herdr wird durch das vorhandene Double ersetzt. Keine Datei unter `lean_herdr/` überschreitet 800 Zeilen Code.

**Von Hand, nach dem Merge:**

1. Den Platzhalter der mittleren Spalte schließen, dann einen Auftrag starten: drei Spalten, kein `degraded`. Dasselbe mit der rechten Spalte, während in der Mitte ein Agent läuft.
2. Einen kleinen Plan von Hand schreiben, mit `plan adopt` freigeben und `orch` den Slug nennen: Der erste Auftrag ist Aufgabe 1.
3. Während dieses Laufs wandern die Karten `b-13`, `e-5` und `b-18` ohne Eingriff von „In Arbeit“ bis „Abnahme“.

## 6. Aufteilung

Ein Plan mit drei kleinen Aufgaben, eine je Abschnitt 2 bis 4, eine Lane.
