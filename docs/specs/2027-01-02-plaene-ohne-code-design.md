---
title: "Spec: Pläne sagen, was gebaut wird"
status: freigegeben
date: 2027-01-02
tasks: [e-31]
---

# Spec: Pläne sagen, was gebaut wird

Stand der Aufgaben: [[Lean-Herdr Todo]]. Diese Spec liegt gleichlautend im Repo unter `docs/specs/`.

Der Mensch hat am 2027-01-02 die Richtung vorgegeben: Der Plan sagt, was gebaut wird, die eigentliche Arbeit und die Entscheidungen dabei macht der Builder. Was die Planungssitzung selbst entschieden hat, steht in Abschnitt 8.

## 1. Ziel

Der Planschreiber beschreibt Verhalten, Schnittstellen und Fertig-Kriterien. Der Builder entwirft und schreibt den Code. Welches Modell eine Aufgabe baut, richtet sich nach ihrer Schwierigkeit.

**Heute:** Der Planschreiber baut alle Aufgaben in einer Wegwerfkopie fertig und schreibt die Diffs in den Plan. Die Builder von `board-next` spielten sie mit einem Skript ein. In sechs Läufen brauchten die Pläne rund 300 Minuten und die Builder rund 100, und alle 24 Aufgaben gingen an dasselbe Modell.

**Nicht enthalten:** ein gemeinsames Review für mehrere Aufgaben, parallele Lanes, Änderungen am Skill `lmd-writing-plans`, alte Pläne umschreiben.

## 2. Was in einem Plan steht

Diese Regeln stehen in der Planvorlage `herdr-plan-template.lmd.md` und gelten vor jeder anderen Anleitung, auch vor `lmd-writing-plans`, das neuen Code wörtlich verlangt.

1. **Kein Quelltext**, auch nicht als Entwurf, Pseudocode oder Diff. Stattdessen eine Anweisung:
   - wo: Datei und Symbol, mit Verweis auf den bestehenden Code;
   - was: das Verhalten mit Eingaben, Ergebnissen, Grenzen und Fehlern als feste Werte;
   - was bleibt: Aufrufer, Formate und Verhalten, die sich nicht ändern dürfen;
   - warum: der Abschnitt der Spec.
2. **Schnittstellen**, die eine andere Aufgabe braucht, stehen mit Name und Signatur da, je eine Zeile, ohne Rumpf.
3. **Entscheidungen**, welche die Spec nicht trifft und die nur diese Aufgabe betreffen, lässt der Plan dem Builder. Er zählt sie nicht als offene Fragen auf.
4. **Ausnahme mechanische Änderung:** Code darf dastehen, wenn die genaue Stelle genannt ist, es höchstens 10 Zeilen je Stelle sind, keine neue Logik dazukommt und nichts zu entscheiden bleibt. Beispiele: Umbenennung, Konstante, Import, Übersetzung, eine Zeile in einer Doku.
5. **Tests** stehen als Tabelle: Name, gegeben, Aktion, erwartet, warum vorher rot. Ausgeschrieben wird ein Test nur, wenn es auf seine genaue Form ankommt. Die Tabelle ist das Mindeste, der Builder ergänzt eigene Tests.
6. **Wörtlich bleiben:** Befehle mit erwartetem Ergebnis, Commit-Betreffs, JSON-Formen, Schlüssel, Texte für den Menschen und Zahlen aus der Spec.
7. Die Beispielaufgabe der Vorlage zeigt genau diese Form.

## 3. Planschreiber und Planprüfung

1. Der Planschreiber baut die Aufgaben nicht vor und spielt den Plan nicht zur Probe durch. Eine Probe ist nur erlaubt, wenn eine Frage weder aus dem Code noch aus einer Doku zu beantworten ist, etwa wie sich ein fremdes Programm verhält. In den Plan kommt die Erkenntnis, nicht der Code der Probe.
2. Das steht in seinem Rollenprompt und in seinem Auftrag.
3. Für die Planprüfung ist fehlender Code kein Mangel. Sie lehnt ab, wenn eine Aufgabe Quelltext gegen Abschnitt 2 enthält, wenn ein Verhalten, eine Schnittstelle oder ein Fertig-Kriterium fehlt, oder wenn Arbeit und Schwierigkeit nicht zusammenpassen.
4. `plan check` meldet im Teil einer Aufgabe:
   - einen Diff als **Fehler**;
   - jeden Codeblock über 20 Zeilen als **Warnung**, mit Zeile. Die Planprüfung sieht die Warnung und entscheidet. Eingerückte Blöcke und solche mit Zaun zählen gleich.
5. Ein Lauf, dessen Plan schon geprüft oder vom Menschen freigegeben ist, läuft nach den alten Regeln zu Ende, das Landen eingeschlossen.

## 4. Builder und Review

1. Der Auftrag `implement.lmd.md` verlangt das Verhalten, die Schnittstellen und die Grenzen aus Aufgabe, Plan und Spec. Alles andere entscheidet der Builder: Aufbau, Hilfsfunktionen, interne Namen, zusätzliche Tests. Er nennt ihm dafür auch den Pfad der Spec.
2. Er fragt nur, wenn er von der Spec, einer gemeinsamen Schnittstelle oder einer Grenze des Plans abweichen müsste oder wenn zwei Vorgaben sich widersprechen.
3. Braucht das Verhalten eine Datei, welche die Aufgabe nicht nennt, darf er sie ändern und nennt sie im Bericht. Geschützte Dateien (Vorlagen, ihre Kopien, Rollen, Hooks, `config.toml`) ändert er nur, wenn der Plan sie nennt.
4. Der Bericht bekommt die Zeile `decisions:` für Entscheidungen, die das Review kennen sollte. Eine Entscheidung allein macht aus `DONE` kein `DONE_WITH_CONCERNS`.
5. Das Review misst am Verhalten, an den Schnittstellen und an den Fertig-Kriterien. Ein anderer Weg als erwartet ist kein Fund, und nötiger Hilfscode ist kein „Extra“. Weil der Builder die Tests jetzt selbst schreibt, prüft es besonders, ob sie ohne die Änderung rot wären. Für die Vorprüfung durch das kleine Modell gilt beim Weg dasselbe.

## 5. Modell je Aufgabe

| Arbeit | Wofür | Rolle | Modell, Effort |
|---|---|---|---|
| `setup` | mechanisch nach Abschnitt 2.4 | `lite` | Sonnet, medium |
| `implement` | gewöhnliche Aufgabe | `builder` | Sonnet, medium |
| `implement-hard` | schwierig: gemeinsame Schnittstelle, versteckte Bedingung, Nebenläufigkeit, Sicherheit, Dateiformat | `builder-hard` | Opus, medium |

1. Der Planschreiber wählt je Aufgabe. Steckt in einer schwierigen Aufgabe ein mechanischer Teil, der allein stehen kann, wird er eine eigene Aufgabe. Im Zweifel gilt die höhere Stufe.
2. Der Auftrag an den Planschreiber nennt zu jeder Arbeit Rolle, Modell und Effort und sagt, wofür die drei gedacht sind.
3. `implement-hard` ist wie `setup` nicht eingebaut, sondern wird je Projekt in `[routing]` eingeschaltet. Fehlt sie, nimmt der Plan `implement`. So ändert ein Update kein fremdes Projekt. Die README erklärt das Einrichten.
4. In diesem Repo entstehen `roles/builder-hard.md` und `claude/builder-hard.json`. Ein Test hält beide bis auf die Überschrift gleich mit denen des Builders, damit sie nicht auseinanderlaufen.
5. Modell und Effort stehen im Vault. Diesen Eintrag macht die Planungssitzung nach dem Merge, keine Aufgabe des Plans.

## 6. Nächste Stufe nach einer Ablehnung

1. Lehnt das Review eine Aufgabe ab, nennt `plan next` für die nächste Runde die nächste Stufe: `setup` → `implement` → `implement-hard`. Ist sie im Projekt nicht eingerichtet oder gibt es keine höhere, bleibt die Arbeit gleich.
2. Keine höhere Stufe lösen aus: `DONE_WITH_CONCERNS`, eine Ablehnung der Vorprüfung, nicht committete Änderungen und Runden für den ganzen Branch.
3. Solange der neue Auftrag läuft, nennt `plan next` bei `await` dieselbe Arbeit wie beim Erteilen. Sonst weckt `orch` den falschen Worker.
4. Nach der zweiten Ablehnung geht es wie heute an den Menschen. Auch ein Auftrag, der mit `fail` endet, geht wie heute an den Menschen.
5. `plan show` nennt die Arbeit aus dem Plan und, wenn sie abweicht, die der letzten Runde.

## 7. Abnahme

1. Ein Plan mit einem Diff fällt bei `plan check` durch, einer mit einem langen Codeblock bekommt die Warnung, und die Beispielaufgabe der Vorlage bekommt weder Fehler noch Warnung.
2. Ein Lauf, dessen alter Plan voller Diffs schon geprüft ist, läuft ohne neuen Fehler weiter.
3. Nach einer Ablehnung nennt `plan next` die höhere Stufe, und `await` nennt sie ebenso.
4. Der Plan zu dieser Spec folgt selbst schon Abschnitt 2 und 3.
5. **Probelauf:** `e-30`, `e-28` und `b-21` werden zusammen nach den neuen Regeln geplant und gebaut. Danach vergleicht die Planungssitzung mit den sechs alten Läufen: Zeit für Plan, Bau und Review, Zahl der Ablehnungen, Funde nach dem Merge. Erst mit diesem Ergebnis ist `e-31` fertig.

## 8. Eigene Entscheidungen

1. Die Regeln aus Abschnitt 2 und die Stufen stammen aus einem anderen Projekt des Menschen. Ob die Läufe dort damit besser wurden, ist nicht gemessen, deshalb der Probelauf.
2. Dort übernimmt das stärkere Modell, sobald eine Aufgabe nicht mit `DONE` endet. Hier erst nach einer Ablehnung im Review, weil die Builder `DONE_WITH_CONCERNS` oft nur für Kleinigkeiten melden.
3. Mechanisches geht an Sonnet statt an Haiku, weil `lite` nach Vorgabe des Menschen bei Sonnet bleibt.
4. Der Diff ist ein Fehler, der lange Block nur eine Warnung: Ein Programm kann einen erlaubten ausgeschriebenen Test nicht sicher von verbotenem Code unterscheiden.
5. Bei `implement-hard` prüft Opus die Arbeit von Opus. Das Review verliert dort den Vorteil eines anderen Modells. Das wird in Kauf genommen und beim Probelauf beobachtet.
