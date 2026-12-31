---
title: "Spec: orch arbeitet das Board ab"
status: freigegeben
date: 2026-12-31
tasks: [b-14]
---

# Spec: `orch` arbeitet das Board ab

Stand der Aufgabe: `b-14` in [[Lean-Herdr Todo]]. Vom Menschen freigegeben am 2026-12-31. Diese Spec liegt gleichlautend im Repo unter `docs/specs/`.

## 1. Ziel

Der Mensch zieht Karten nach „Bereit“ und sagt `orch` einmal: „Arbeite das Board ab.“ `orch` holt sich die nächste Karte, führt den Lauf bis zum Merge und nimmt dann die nächste, bis nichts mehr frei ist.

**Nicht enthalten:** Bugs aus „Offen“ ohne Freigabe und Wege ohne Plan (`d-7`, `d-8`), Last steuern (`e-11`), Bereiche mit Pfaden (`c-13`), mehrere Orchestratoren (`e-8`), Issues von GitHub, Freigabe nach `main`.

## 2. „Bereit“ ist die Freigabe

1. „Bereit“ verlangt nur noch „Fertig, wenn“. Offene Vorgänger verhindern es nicht mehr, sie stehen weiter hinter dem Titel (`Wartet auf: …`). So gibt der Mensch eine ganze Kette auf einmal frei.
2. `orch` nimmt nur Karten aus „Bereit“ und schiebt selbst keine dorthin.
3. Zieht der Mensch eine Karte heraus, bevor ihr Lauf begonnen hat, wird sie nicht genommen. Danach läuft sie weiter, bis er den Lauf anhält.
4. Hängt eine freigegebene Karte an einer, die nicht freigegeben oder verworfen ist, bleibt sie liegen, und die Antwort nennt die fehlende Karte. Zeigen Karten im Kreis aufeinander, nennt lean-herdr den Kreis.

## 3. Die nächste Karte

```text
lean-herdr board next                      zeigt, was dran wäre, und ändert nichts
lean-herdr board take <id> [--with <id>…]  übernimmt die Karte für einen Lauf
```

1. **Reihenfolge:** wie `board list --ranked`: Priorität, dann Art, dann die Zahl der wartenden Karten, sonst die oberste. Genommen wird die erste, deren Vorgänger alle gelöst sind.
2. **`board next`** nennt die Karte mit ihrem Text, ihre Spec, falls es eine gibt, mögliche Begleiter und jede übersprungene Karte aus „Bereit“ mit dem Grund.
3. **`board take`** prüft alles noch einmal und hält Karten, Text und Slug im Auftragslog fest. Zwei Aufrufe gleichzeitig bekommen nie dieselbe Karte. Was der Mensch danach am Text ändert, gilt für diesen Lauf nicht mehr.
4. Einen angefangenen Lauf setzt `orch` zuerst fort. Erst dann nimmt es eine neue Karte.

## 4. Spec oder Kartentext

1. **Mit Spec:** Nennt eine Spec die Karte in `tasks` und steht sie auf `status: freigegeben`, ist sie der Auftrag. Alle ihre Karten laufen zusammen, auch wenn es mehr als drei sind. Ist eine davon nicht freigegeben, beginnt der Lauf nicht. Ein Entwurf zählt nicht als Spec.
2. **Ohne Spec:** Eine kleine Karte läuft mit ihrem Text. lean-herdr legt daraus eine kurze Spec im Branch des Laufs an, mit Titel, Unterpunkten und „Fertig, wenn“. Planen, Prüfen und Landen bleiben damit wie bei jedem Lauf.
3. **Klein** heißt: „Fertig, wenn“ ist prüfbar, nichts steht unter „Zu klären“, und die Karte passt in einen Plan mit höchstens drei Aufgaben. „Zu klären“ prüft lean-herdr, den Rest beurteilt `orch`. Im Zweifel gilt sie als groß.
4. **Zu groß oder unklar:** `orch` gibt die Karte mit einem Grund zurück. Sie bleibt in „Bereit“, darunter steht `Spec fehlt: <Grund>`, und sie wird übersprungen, bis sie eine Spec hat oder ihr Text sich ändert. Auch der Planschreiber kann sie so zurückgeben.
5. Der Kartentext landet mit der kurzen Spec im öffentlichen Repo. Der Scan auf Schlüssel und private Wörter läuft deshalb schon vor dem ersten Auftrag. Findet er etwas, beginnt der Lauf nicht.

## 5. Zusammen laufen

1. Legt eine Spec fest, welche Karten zusammengehören, gilt keine Grenze.
2. Bündelt `orch` selbst, führt die wichtigste Karte den Lauf an, und höchstens zwei weitere kleine fahren mit. Sie müssen in „Bereit“ stehen, denselben Ziel-Branch haben und zur ersten gehören: direkter Vorgänger oder Nachfolger in der Kette, oder dasselbe Tag `#teil/…`.
3. Eine Karte darf auf eine andere aus demselben Lauf warten. Der Plan baut sie dann in dieser Reihenfolge.
4. lean-herdr schlägt Begleiter vor und lehnt unzulässige ab, `orch` entscheidet.

## 6. Ein Lauf nach dem anderen

1. Der Rollenprompt bekommt die Anweisung „Arbeite das Board ab“. Ohne sie bleibt alles wie heute: `orch` hört nach einem Lauf auf und sucht sich keine Arbeit.
2. **Frische Sitzung je Lauf:** Ist ein Lauf gelandet, startet lean-herdr `orch` neu und gibt ihm die Anweisung wieder. So gilt nach einem Merge gleich die neue Version, und alte Läufe füllen nicht das Gedächtnis. Beendet wird nur die eigene Sitzung von `orch`, und nur ohne offenen Auftrag.
3. **Grenze:** höchstens fünf Läufe je Anweisung, einstellbar in der `config.toml` des Vaults.
4. **Ende:** Ist nichts mehr frei, hört `orch` auf und meldet, was fertig ist und was warum liegen blieb. Es fragt nicht regelmäßig nach neuen Karten.
5. **Anhalten:** `lean-herdr board pause` lässt den laufenden Lauf zu Ende gehen und verhindert den nächsten, `board resume` hebt das auf. Aufheben darf es nur der Mensch.

## 7. Wenn etwas hängt

1. Braucht ein Lauf den Menschen, stehen Frage oder Störung unter der Karte. Panes und Worktree bleiben stehen.
2. Danach nimmt `orch` noch Karten, die nicht an der angehaltenen hängen und kein Tag `#teil/…` mit ihr teilen. Hält auch ein zweiter Lauf an, hört es ganz auf.
3. Ohne die Erlaubnis zum Mergen (`merge = false`) hört `orch` nach einem Lauf auf. Sonst bauten die nächsten auf einem alten Stand auf.
4. Geschützte Dateien, `main` und `ent-`-Aufgaben brauchen weiter den Menschen. Eine Karte in „Bereit“ gibt nichts davon frei.

## 8. Entscheidungen des Menschen vom 2026-12-31

**A. Wann gilt ein Vorgänger als gelöst?** Für den Start genügt es, dass er in denselben Ziel-Branch gemergt ist, also auf „Abnahme“ steht. Ausnahme: Trägt er die Zeile `Abnahme: von Hand`, zählt erst „Done“. Was „Done“ bedeutet, ändert sich nicht: gemergt und gepusht.

**B. Nach einem angehaltenen Lauf weitermachen?** Ja, wie in Abschnitt 7.

**C. Wie viele Läufe je Anweisung?** Höchstens fünf, einstellbar. Die Grenze schützt davor, dass ein Fehler unbemerkt viele Läufe kostet.

**Außerdem:** Ketten werden auf einmal freigegeben, Karten dürfen gemeinsam mit einer größeren Spec laufen, kleine Karten brauchen keine Spec. Nach „Bereit“ darf jede Karte mit „Fertig, wenn“, auch eine große ohne Spec. Sie bleibt dort liegen, bis die Spec da ist.

## 9. Abnahme

**Tests:** Gates sind `uv run pytest`, `uv run ruff check`, `uv run ruff format --check` und `uv run ty check`. Jeder Punkt hat einen Test, der ohne die Änderung fehlschlägt, ausgenommen reine Texte. Tests nutzen nur einen Vault und ein lokales Repo in einem temporären Ordner und starten weder Herdr noch `claude`. Keine Datei unter `lean_herdr/` überschreitet 800 Zeilen Code, Ziel 600.

**Nach dem Merge, durch die Planungssitzung:**

1. `board next` am echten Board nennt dieselbe Karte wie eine Auszählung von Hand und ändert nichts.
2. In einem Probe-Repo mit eigenem Vault, lokalem `origin` und eingeschaltetem `merge` und `push` stellt `orch` zwei abhängige Karten aus „Bereit“ nacheinander fertig, ohne weitere Anweisung.
3. Dort bleibt eine Karte mit „Zu klären“ liegen und wird gemeldet, und `board pause` verhindert den nächsten Lauf.

Erst danach schaltet der Mensch `merge` und `push` für lean-herdr ein. „Fertig, wenn“ von `b-14` ist erfüllt, wenn `orch` auch dort zwei Karten nacheinander fertigstellt.

## 10. Aufteilung

Zwei Pläne, damit jeder überschaubar bleibt:

1. **Auswählen:** Abschnitte 2, 3 und 5, dazu die Frage A. Danach zeigt `board next` schon, was dran wäre, gestartet wird noch von Hand.
2. **Abarbeiten:** Abschnitte 4, 6 und 7.
