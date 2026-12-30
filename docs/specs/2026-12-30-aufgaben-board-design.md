---
title: "Spec: Aufgaben-Board"
status: freigegeben
date: 2026-12-30
tasks: [b-2, b-3, b-12, c-1, c-2, c-3]
---

# Spec: Aufgaben-Board

Stand der Aufgaben: [[Lean-Herdr Todo]]. Umfang: `b-12` und `c-1` bis `c-3`, dazu der Ersatz für den Spiegel aus `b-2` und `b-3`.

Diese Spec liegt gleichlautend im Repo unter `docs/specs/2026-12-30-aufgaben-board-design.md`, weil Agents sie dort im Worktree lesen.

## 1. Ziel

Die Aufgaben im Todo sind die Karten eines Kanban-Boards. lean-herdr verschiebt sie nach dem Stand des Laufs und prüft jede Verschiebung von Hand. Der Spiegel mit einer Notiz je Auftrag entfällt.

**Nicht enthalten:** ein ständig laufender Wächter, der Start eines Laufs durch Ziehen, die Freigabe zum Merge durch Ziehen, das automatische Archivieren, ein eigenes Obsidian-Plugin.

## 2. Begriffe

- **Aufgabe:** eine Zeile der obersten Ebene im Todo mit `[id:: …]`. Sie ist eine Karte.
- **Lauf:** ein Plan mit Branch `plan/<slug>`. Er bearbeitet eine oder mehrere Aufgaben.
- **Auftrag:** ein Arbeitsschritt eines Agents. Sein Stand steht im Log von lean-herdr, und nur dort.

## 3. Spalten

| Spalte | Zeichen | Bedingung | Wer verschiebt |
|---|---|---|---|
| Offen | `[ ]` | keine | Mensch |
| Bereit | `[>]` | „Fertig, wenn“ ausgefüllt, alle `dependsOn` erledigt | Mensch |
| In Arbeit | `[/]` | ein Lauf für die Aufgabe existiert | lean-herdr |
| PrePush | `[p]` | alles committet, alle Reviews bestanden: `plan next` antwortet `merge` | lean-herdr |
| Abnahme | `[a]` | der Lauf ist in `main` gemergt, aber noch nicht gepusht | lean-herdr |
| Done | `[x]` | gemergt und gepusht | lean-herdr, ohne Lauf der Mensch |
| Verworfen | `[-]` | eine Unterzeile `Verworfen: <Grund>` | Mensch |

- **Der Push ist die Abnahme:** Nur der Mensch pusht, und vorher prüft er „Fertig, wenn“. Gepusht heißt: Der Plan des Laufs liegt auch auf `origin/main`, nach dem lokal bekannten Stand und ohne Netzzugriff. Hat das Repo kein `origin/main`, reicht der Merge, und der Mensch verschiebt nach Done.
- **Datum:** Wer eine Karte nach Done bringt, ob lean-herdr oder `board move`, setzt auch `[completion:: JJJJ-MM-TT]`, falls es fehlt.
- **Aufgaben ohne Lauf**, zum Beispiel Handgriffe am Rechner, dürfen von Hand nach „In Arbeit“ und „Done“.
- **Nur Aufgaben mit ID** prüft lean-herdr. Zeilen ohne ID und Unteraufgaben fasst es nicht an.
- **Tag `#lh`:** Jede Aufgabe mit ID trägt es am Ende ihres Textes, vor den Feldern. Fehlt es, setzt lean-herdr es beim Abgleich. Das Board zeigt nur Zeilen mit diesem Tag, Unteraufgaben behalten ihr Kästchen und erscheinen nicht als Karten.
- **Erledigte Abhängigkeit:** Die ID fehlt im Todo oder steht dort auf `[x]`, wie in den Regeln des Todos. Das Archiv wird dafür nicht gelesen.
- **`ent-` Aufgaben** verschiebt lean-herdr nie.

## 4. Verknüpfung von Lauf und Aufgabe

Die Spec eines Laufs nennt ihre Aufgaben im Frontmatter: `tasks: [b-12, e-5]`. Der Planauftrag trägt den Pfad der Spec schon im Log, daraus ergibt sich die Zuordnung. Gelesen wird die Fassung auf `main`.

Ohne `tasks` läuft alles wie heute, die Antwort enthält dann die Warnung `no_tasks`. Eine unbekannte ID ist ebenfalls eine Warnung (`unknown_task`), kein Abbruch. Beide stehen nur in Antworten, die genau diesen Lauf betreffen: beim Schreiben in einen seiner Aufträge, bei `plan next` und bei `dispatch close`. `board sync` und Aufrufe zu anderen Läufen nennen sie nicht.

## 5. Abgleich

### 5.1 Zeitpunkt

- nach jedem Schreiben ins Auftragslog, wie heute der Spiegel
- bei `plan next`, `dispatch close` und `workspace up`
- wenn `dispatch --await` mit `agent_gone` endet, dabei ohne den Hinweis in Obsidian zu wiederholen
- von Hand mit `lean-herdr board sync`

### 5.2 Ablauf

lean-herdr merkt sich je Aufgabe die zuletzt gesehene Spalte in seinem Zustandsordner. Beim Abgleich gilt:

1. **Zeichen geändert:** Jemand hat die Karte verschoben. Ist die Bedingung der neuen Spalte erfüllt, gilt der Wechsel. Sonst kommt die Karte zurück, mit der Unterzeile `Zurück auf <Spalte>: <was fehlt>`.
2. **Stand des Laufs geändert:** lean-herdr setzt die Spalte, die zum Lauf passt. Nach Done setzt es nur Karten, die in Abnahme stehen: Wer eine Karte nach dem Merge zurückzieht, hält sie damit auch nach dem Push offen. Nach Verworfen verschiebt es nie selbst. Aus Done und Verworfen holt es Karten nur nach Regel 1 zurück.
3. **Erste Begegnung:** Eine bisher unbekannte Aufgabe wird übernommen, wie sie ist.

Die Regeln gelten in dieser Reihenfolge. Hat eine Aufgabe mehrere Läufe, zählt der neueste.

Jeder Wechsel kommt mit Zeit, alter und neuer Spalte, Auslöser und Grund in ein Verlaufslog im Zustandsordner. Als Auslöser steht dort `lean-herdr`, `Befehl` oder `von Hand`. Ob ein Mensch oder ein Agent die Datei geändert hat, ist nicht erkennbar.

### 5.2a Befehle

| Befehl | Wirkung |
|---|---|
| `board sync` | gleicht alle Aufgaben des Projekts ab |
| `board show <id>` | Spalte, Lauf und Verlauf einer Aufgabe |
| `board move <id> <spalte> --reason "…"` | verschiebt mit denselben Bedingungen wie von Hand. Fehlt etwas, bleibt die Karte stehen und die Antwort nennt es. Bei Verworfen setzt der Befehl die Unterzeile mit dem Grund |
| `board add --section "<Überschrift>" --title "…" --done-when "…" [--prefix <buchstaben>]` | legt eine Aufgabe mit der nächsten freien ID an (5.5), mit `#lh`, und nennt die ID |

Jeder Befehl antwortet wie die übrigen mit einer JSON-Zeile und Exit 0. `move` lehnt `ent-` Aufgaben ab.

### 5.3 Unterzeilen

lean-herdr pflegt unter der Aufgabe höchstens diese Zeilen und lässt alle anderen unverändert:

```text
	- Lauf: `<slug>`, Aufgabe 2 von 3, Review
	- Frage: „<Rückfrage des Workers>“
	- Störung: <Agent verschwunden, Auftrag fehlgeschlagen, Eskalation>
	- Zurück auf <Spalte>: <was fehlt>
```

- „Frage“, „Störung“ und „Zurück auf“ verschwinden, sobald sie nicht mehr zutreffen.
- Texte von Agents werden auf eine Zeile von höchstens 200 Zeichen gekürzt und so entschärft, dass sie weder Links, Einbettungen, Felder noch Codeblöcke bilden.

### 5.4 Schreiben

- Welches Todo zu welchem Repo gehört, steht in der `config.toml` des Vaults. So kann später auch Noosphere ein eigenes Board bekommen:

```toml
[board.lean-herdr]
todo = "Lean-Herdr/Lean-Herdr Todo.md"
archive = "Lean-Herdr/Lean-Herdr Todo Erledigt.md"
solo = "Lean-Herdr/Einzelaufträge.md"
```

- Fehlt die Tabelle für ein Repo, gibt es dort kein Board und keinen Fehler. Pfade müssen im Vault liegen.
- Die heutige Version lehnt unbekannte Tabellen in dieser Datei ab. Der Eintrag kommt deshalb erst nach dem Merge hinein.
- Aus dem Archiv werden nur die vergebenen IDs gelesen, für 5.5. Kein Befehl gibt Inhalte des Archivs aus.
- Geschrieben wird wie heute: unter der Sperre, über eine Hilfsdatei, und nur wenn sich die Notiz seit dem Lesen nicht geändert hat.
- Ein Fehler beim Abgleich hält nie einen Auftrag auf. Er wird zur Warnung in der Antwort.

### 5.5 Eindeutige IDs

Eine ID gibt es im ganzen Vault nur einmal, denn das Tasks-Plugin unterscheidet bei `id` und `dependsOn` nicht nach Projekten. Es zählen die Todos und Archive aller Tabellen `[board.…]` in der `config.toml` des Vaults.

- **Anlegen:** `board add` übernimmt den Buchstabenteil von den Aufgaben des Abschnitts und nimmt dazu die nächste Nummer nach der höchsten im ganzen Vault vergebenen. Ist der Abschnitt leer oder uneinheitlich, verlangt der Befehl `--prefix`. Suchen und Schreiben laufen unter einer Sperre, die für alle Projekte gilt.
- **Prüfen:** Der Abgleich findet doppelte IDs, auch von Hand angelegte. Die Antwort enthält die Warnung `duplicate_id` mit ID und Notizen, und unter der Aufgabe im eigenen Todo steht `Störung: ID doppelt, auch in <Notiz>`. Solange das so ist, verschiebt lean-herdr diese Aufgabe nicht, und `board move` lehnt sie ab.
- **Nie ändern:** lean-herdr vergibt keine bestehende ID um. Das entscheidet der Mensch.
- Ein nicht lesbares Todo eines anderen Projekts ist beim Abgleich eine Warnung. `board add` bricht dann ab, weil die ID nicht sicher frei ist.

## 6. Einzelaufträge

Aufträge ohne Plan stehen in einer eigenen Notiz, dem Eintrag `solo` aus 5.4, eine Zeile je Auftrag:

```text
- [/] implement: <Anfang des Auftragstexts> #lh  [id:: o-…]
```

- Offene Aufträge stehen in „In Arbeit“, abgeschlossene in „Done“, abgebrochene und fehlgeschlagene in „Verworfen“. Fragen und Störungen stehen darunter wie in 5.3, bei einem fehlgeschlagenen Auftrag also der Grund.
- Die Notiz entsteht ganz aus dem Log. Verschieben von Hand hat keine Wirkung und wird beim nächsten Abgleich überschrieben.
- Alle offenen Aufträge bleiben stehen, von den beendeten nur die letzten 20.

## 7. Board in Obsidian

- Plugin „Tasks Kanban“ (`djiit/obsidian-tasks-kanban`, geprüft wurde 0.15.1) auf dem vorhandenen Tasks-Plugin.
- Die Zeichen `>`, `p` und `a` werden im Tasks-Plugin als eigene Status angelegt.
- Ein gespeichertes Board mit den sieben Spalten, gefiltert auf das Todo und die Einzelaufträge und auf `tag includes #lh`. Das Archiv bleibt draußen.
- Installation durch den Menschen, die Einrichtung nur nach seiner Zustimmung.

## 8. Was entfällt

- Auftrags- und Laufnotizen, die Base und `lean-herdr mirror sync` samt Code und Tests. Sperre, Schreibweg und Hinweis werden weiterverwendet.
- `lean-herdr overview` und der Hinweis in Obsidian bei Rückfrage oder Fehlschlag bleiben.
- Der Ordner `Lean-Herdr/Läufe` bleibt liegen. Der Mensch entscheidet nach der Abnahme, ob er in den Papierkorb kommt.
- Offene Abnahmen von `b-2` und `b-3` werden durch die Abnahme dieser Spec ersetzt, `b-12` geht in 5.1 auf. `b-1` und `b-4` bleiben eigene Abnahmen.

## 9. Regeln für Agents

- Agents setzen das Zeichen einer Aufgabe nicht mehr selbst, sondern nutzen `board move`. „Done“ bei Aufgaben ohne Lauf setzen sie nur auf ausdrückliche Ansage des Menschen. Die Regeln „Stand“, „Abhaken“, „Ändern“ und „Neues“ im Todo werden nach dem Merge angepasst.
- Archiviert wird nicht mehr sofort, sondern wenn der Mensch es sagt. Sonst wäre die Spalte Done immer leer.
- Die Rollenprompts verweisen heute auf den Spiegel und auf `interrupted`. Diese Stellen werden mit Vorlage, Kopie und Lock-Datei angepasst: Das Board ist für den Menschen, Agents lesen Aufträge weiter über lean-herdr.
- Eine verschobene Karte ist keine Freigabe. Merge, Push und `ent-` Entscheidungen gibt der Mensch im Chat oder Terminal frei.

## 10. Vorab geklärt

- **V1, bestanden am 2026-12-30:** Eigene Zeichen erscheinen in eigenen Spalten. Ziehen von Offen nach Bereit hat genau `[ ]` durch `[>]` ersetzt, Ziehen von Abnahme nach Done hat zusätzlich `[completion:: 2026-12-30]` ergänzt.
- **V2, bestanden am 2026-12-30:** Unteraufgaben mit Kästchen erscheinen als eigene Karten. Mit dem Filter auf `#lh` sind sie weg.
- **V3, bestanden am 2026-12-30:** Während `obs-herdr` zwölf Zeilen in die offene Notiz eintrug, änderte der heutige Schreibweg (`write_note`) neunmal eine Karte. Keine Zeile und keine Änderung ging verloren, Editor und Datei waren danach gleich. Über `obs-herdr note update` dasselbe Ergebnis. Nicht geprüft: Eingaben Taste für Taste.

## 11. Abnahme

1. Ein Lauf bewegt seine Karte ohne Zutun von „In Arbeit“ über „PrePush“ nach „Abnahme“.
2. Eine Karte, die vor Merge und Push auf „Done“ gezogen wird, kommt beim nächsten Abgleich mit Begründung zurück. Nach dem Push geht sie beim nächsten Abgleich von selbst nach „Done“, mit Datum.
3. Eine Rückfrage und ein geschlossenes Agent-Fenster stehen unter der Aufgabe und verschwinden danach wieder.
4. Eigener Text unter einer Aufgabe bleibt unverändert.
5. Ein Einzelauftrag erscheint und wandert nach „Done“.
6. Unter `Läufe` entsteht nichts Neues.
7. `board add` legt eine Aufgabe mit freier ID an, `board move` verschiebt sie mit Grund, und `board show` zeigt beides.
8. Ohne `[board.<repo>]` verhält sich lean-herdr wie ohne Vault: kein Fehler, keine Notiz.

Punkte 1 bis 6 prüft der Mensch nach dem Merge am echten Vault, alles andere decken Tests ab. Gates sind `uv run pytest`, `uv run ruff check`, `uv run ruff format --check` und `uv run ty check`.

## 12. Aufteilung

Vorschlag, eine Lane:

1. Todo lesen und schreiben: Aufgaben, Unterzeilen, Einstellungen
2. Spalten, Bedingungen, Zustand und Verlauf
3. Befehle `board sync | show | move | add`
4. Aufrufstellen und Einzelaufträge, Spiegel entfernen
5. Rollenprompts und Doku
