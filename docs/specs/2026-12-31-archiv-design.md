---
title: "Spec: Erledigtes ins Archiv, Hook-Vorlage, Restpunkte"
status: freigegeben
date: 2026-12-31
tasks: [c-14, c-10, a-9, e-21]
---

# Spec: Erledigtes ins Archiv, Hook-Vorlage, Restpunkte

Stand der Aufgaben: [[Lean-Herdr Todo]]. Diese Spec liegt gleichlautend im Repo unter `docs/specs/2026-12-31-archiv-design.md`, weil Agents sie dort im Worktree lesen.

Freigegeben durch die Planungssitzung im Auftrag des Menschen vom 2026-12-31 („Versuche das weitgehend zu lösen“). Was sie dabei selbst entschieden hat, steht in Abschnitt 6.

## 1. Ziel

Die Notizen des Boards zeigen nur, was noch offen ist oder gerade fertig wurde. Fertiges wandert mit einem Befehl oder von selbst ins Archiv, ohne dass etwas verloren geht oder doppelt steht. Dazu kommen die Hook-Vorlage für andere Projekte und die Restpunkte aus `claude-judge`.

**Nicht enthalten:** Karten auswählen (`b-14`), Last steuern (`e-11`), das Eintragen des neuen Schlüssels im Vault (`c-11`), alte Notizen im Papierkorb.

Stellt sich ein Punkt beim Planen als schon behoben oder falsch beschrieben heraus, lässt der Planschreiber ihn weg und nennt das mit Beleg.

## 2. `c-14`: Erledigte Aufgaben archivieren

```text
lean-herdr board archive [--dry-run]
```

1. Der Befehl verschiebt jede Karte auf „Done“ samt allen eingerückten Zeilen darunter aus der Todo in die Archivnotiz des Boards, unter die gleichnamige Überschrift. Fehlt die Überschrift dort, legt er sie am Ende an, auf derselben Ebene. Der Text kommt zeichengleich an.
2. Verworfene Karten, `ent-`-Aufgaben, Aufgaben ohne ID und Karten mit doppelter ID bleiben stehen. Dasselbe gilt für eine Karte mit einer offenen Unteraufgabe; die Antwort nennt sie mit dem Grund.
3. **Reihenfolge und Abbruch:** Zuerst wird das Archiv geschrieben, dann die Todo. Bricht der Vorgang dazwischen ab, führt ihn der nächste Aufruf zu Ende: Steht die Karte zeichengleich im Archiv, wird sie nur noch aus der Todo entfernt. Steht dort dieselbe ID mit anderem Text, ändert der Befehl diese Karte nicht und meldet sie. Zu keinem Zeitpunkt fehlt eine Karte in beiden Notizen.
4. Beide Notizen werden geschrieben wie bisher die Todo: Ändert der Mensch oder Obsidian sie gleichzeitig, geht keine Änderung verloren. Alle übrigen Zeilen bleiben Byte für Byte gleich, samt Zeilenenden, Einbettungen und Einstellungen am Ende der Notiz.
5. Die Antwort nennt IDs, Überschriften und Gründe, nie einen Text aus dem Archiv, auch nicht in einer Fehlermeldung.
6. `--dry-run` schreibt nichts und nennt, was verschoben würde.
7. Abhängigkeiten auf eine archivierte Karte gelten weiter als erledigt. Der Abgleich legt eine archivierte Karte nicht neu an und warnt nicht wegen ihres Laufs.
8. Aufrufen dürfen ihn der Mensch, die Planungssitzung und `orch`. Der Rollenprompt von `orch` nennt ihn an einer Stelle: einmal vor dem ersten Auftrag eines neuen Laufs. Scheitert er, geht der Lauf trotzdem weiter.

## 3. `c-10`: Fertige Einzelaufträge

1. `[board.<repo>]` bekommt den Schlüssel `solo_archive`, den Pfad einer Notiz im Vault. Er ist freiwillig. Fehlt er, bleibt alles wie heute. Der Pfad darf keine der anderen Notizen dieses oder eines anderen Boards sein.
2. Mit dem Schlüssel zeigt die Notiz der Einzelaufträge nur offene und gescheiterte Aufträge. Fertige und abgebrochene stehen in der Archivnotiz, die neuesten zuerst.
3. Die Archivnotiz schreibt lean-herdr als Ganzes aus dem Auftragslog, mit einer eigenen ersten Zeile, die sie als solche ausweist. Eine fremde Notiz unter diesem Pfad wird nicht überschrieben, wie schon heute bei den Einzelaufträgen.
4. Sie enthält alle fertigen Einzelaufträge aus dem Log, nicht nur die letzten 20. Ändert sich nichts, wird nicht geschrieben.
5. Ordner, die fehlen, legt lean-herdr an, aber nur innerhalb des Vaults.

## 4. `a-9`: Hook nach dem Merge

1. Die mitgelieferte `wt.toml` enthält keinen Hook, der lean-herdr aus dem Projekt installiert. `workspace init` legt in einem anderen Projekt also keinen an.
2. Das Repo lean-herdr behält seinen Hook. Er steht dort als eigene Änderung, und `workspace init --update` entfernt ihn nicht.
3. In einem Projekt, das die alte Vorlage unverändert übernommen hat, nimmt `workspace init --update` den Hook heraus. README sagt, was für das Repo lean-herdr selbst gilt.

## 5. `e-21`: Restpunkte aus `claude-judge`

1. `push_failed`, `git_failed` und `check_broken` geben kein privates Wort und keinen Schlüssel aus, nach derselben Regel wie `merge_failed`.
2. Ist die Todo eines anderen Projekts nicht lesbar, zählt eine Abhängigkeit, die nicht in der eigenen Todo steht, als ungeklärt: Die Karte darf nicht nach „Bereit“, und die Antwort nennt den Grund. Nur wenn die eigene Archivnotiz gelesen wurde und die ID enthält, gilt die Abhängigkeit weiter als erledigt; Archive anderer Projekte zählen dafür nicht. Eine Karte, die schon weiter ist, wird deswegen nicht zurückgeschoben.
3. Auf dem Weg eines Commits gilt eine `config.toml`, die ein Link ins Leere ist, als nicht lesbar. Ein Fehler von Git, der nicht „kein Repository“ bedeutet, führt ebenfalls dazu, dass kein Anbieter gefragt wird. Auch der schon vorhandene Zweig dafür bekommt einen Test.
4. Das Vorab-Review einer Runde bekommt die Nachträge bis zu dieser Runde, nicht die späterer Runden.
5. README und INSTALL sagen genau, welche Fehler in der `config.toml` die Anfrage aufhalten, nennen das nicht antwortende Git und sind an den genannten Stellen klar formuliert.

Bewusst nicht geändert: der Wortlaut im Log bei einer Landung, deren Push jemand anders nachholte, der Ausgangspunkt eines schon angelegten Plan-Branchs und die verzögerte Aktualisierung über Projektgrenzen. Alle drei sind selten und ohne Folgen für das Ergebnis.

## 6. Entscheidungen der Planungssitzung

- Archiviert wird durch einen Befehl und nicht beim Abgleich. Der Mensch soll Fertiges bis zum nächsten Lauf auf dem Board sehen, so steht es in den Regeln der Todo.
- Eine Karte mit offener Unteraufgabe bleibt stehen, weil die Unteraufgabe sonst im Archiv vergessen würde.
- `solo_archive` ist freiwillig, damit eine ältere `config.toml` weiter gilt.
- Abgebrochene Einzelaufträge gehören ins Archiv: Niemand muss dort noch etwas tun. Gescheiterte bleiben sichtbar.

## 7. Abnahme

**Tests:** Gates sind `uv run pytest`, `uv run ruff check`, `uv run ruff format --check` und `uv run ty check`. Jeder Punkt hat einen Test, der ohne die Änderung fehlschlägt, ausgenommen reine Texte und Punkte, die selbst nur einen Test ergänzen. Für Abschnitt 2 bricht ein Test den Vorgang zwischen beiden Schreibvorgängen ab und prüft danach, dass keine Karte fehlt oder doppelt ist. Keine Datei unter `lean_herdr/` überschreitet 800 Zeilen Code, Ziel 600; das Archivieren kommt in ein eigenes Modul. Tests arbeiten nur mit einem Vault in einem temporären Ordner, pushen nur in ein lokales Repo dort und schreiben nicht nach `~/.config`.

**Nach dem Merge, durch die Planungssitzung:**

1. `board archive --dry-run` am echten Board nennt genau die Karten auf „Done“ und ändert nichts.
2. An einer Kopie der Todo und einem leeren Archiv verschiebt der Befehl diese Karten; Todo und Archiv zusammen enthalten danach dieselben Zeilen wie vorher.
3. `workspace init` in einem neuen Probe-Repo legt keinen Hook an, der lean-herdr installiert.

## 8. Aufteilung

Ein Plan mit vier Aufgaben, eine Lane: Abschnitt 2, dann 3, dann 4, zuletzt 5.
