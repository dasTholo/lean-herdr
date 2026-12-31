---
title: "Spec: Vorab-Review und Commit-Texte über Claude, Restpunkte"
status: freigegeben
date: 2026-12-31
tasks: [d-4, e-20, c-17]
---

# Spec: Vorab-Review und Commit-Texte über Claude, Restpunkte

Stand der Aufgaben: [[Lean-Herdr Todo]]. Diese Spec liegt gleichlautend im Repo unter `docs/specs/2026-12-31-claude-vorpruefung-design.md`, weil Agents sie dort im Worktree lesen.

Freigegeben durch die Planungssitzung im Auftrag des Menschen vom 2026-12-31 („Versuche das weitgehend zu lösen“). Grundlage für Abschnitt 2 ist die Entscheidung des Menschen vom 2026-12-30: Vorab-Review und Commit-Texte laufen über Claude, ohne OpenRouter-Schlüssel. Was die Planungssitzung selbst entschieden hat, steht in Abschnitt 5.

## 1. Ziel

Ein Lauf stellt von sich aus keine Anfrage an OpenRouter, und trotzdem gibt es wieder ein Vorab-Review und brauchbare Commit-Texte. Dazu kommen die Restpunkte aus `orders-guard` und der Fehler `c-17`.

**Nicht enthalten:** opencode und OpenRouter ausbauen (bleiben Option, `d-5`), Karten auswählen (`b-14`), Last steuern (`e-11`).

Stellt sich ein Punkt beim Planen als schon behoben oder falsch beschrieben heraus, lässt der Planschreiber ihn weg und nennt das mit Beleg.

## 2. `d-4`: Claude statt OpenRouter

1. **Schalter:** `[llm]` in der `config.toml` bekommt den Schlüssel `provider` mit den Werten `claude` und `openrouter`. Vorgabe ist `claude`, auch ohne `config.toml`. Ein anderer Wert ist ein `config_error`. Auf dem Weg eines Commits gilt: Ist die `config.toml` nicht lesbar oder falsch, weiß niemand, welchen Anbieter der Mensch gewählt hat. Dann wird keiner gefragt, und der Text kommt wie in Punkt 4 ohne Modell zustande.
2. **Aufruf:** Mit `claude` startet lean-herdr das Programm `claude` einmal ohne Oberfläche. Der Prompt geht über stdin, nie über die Befehlszeile. Der Aufruf hat keine Werkzeuge, keine MCP-Server, keine Hooks, lädt keine Einstellungen und keine `CLAUDE.md`, speichert keine Sitzung und läuft in einem leeren temporären Ordner. Er erbt nichts von der Rolle des Agents, in dessen Pane er läuft.
3. **Modell und Effort:** Vorgabe ist `haiku` für beide Aufgaben. Die Reihenfolge der Quellen in `llm.py` bleibt. Ein Modellname, der nur zum anderen Anbieter passt, wird nicht verschickt: Mit `claude` zählen `models.auto.toml` und Namen mit Schrägstrich nicht, und es gilt die nächste Quelle. Ein Effort-Wert, den Claude nicht kennt, wird weggelassen.
4. **Fehler:** Fehlt `claude`, ist es nicht angemeldet, läuft die Zeit ab oder ist die Antwort leer, gilt das bisherige Verhalten: Commit-Text aus der Vorgabe des Builders oder aus den Dateinamen, Vorab-Review `skipped`. Eine Fehlermeldung von Claude wird nie zum Commit-Text.
5. **Keine Anfrage an OpenRouter:** Mit `claude` fragt weder `llm generate` noch das Vorab-Review noch `workspace up` dort an, solange keine Rolle ein Modell von OpenRouter nutzt. Der Hinweis auf den fehlenden Schlüssel entfällt.
6. **Mit `openrouter`** bleibt alles wie bisher, samt Modellkatalog und Rangfolge der Anbieter.
7. **Größe:** Die bisherigen Grenzen bleiben. Ein übersprungenes Vorab-Review wegen eines zu großen Diffs ist kein Fehler.
8. README, INSTALL und die Vorlage der `config.toml` beschreiben den Schalter. `workspace check` warnt, wenn mit `claude` das Programm fehlt.

Gemessen am 2026-12-31 mit dem Commit `3d30867`, je Aufruf 2,3 bis 4,0 Sekunden, `haiku`: zwei passende Commit-Texte, Vorab-Review `pass`, und mit einer eingebauten Debug-Zeile `reject` mit dem richtigen Grund. Die Aufrufe laufen über die Anmeldung des Menschen bei Claude.

## 3. `e-20`: Restpunkte aus `orders-guard`

1. Der Kommentar in `cli.py` sagt richtig, dass die Sperre immer antwortet und der Hook sich darauf verlässt.
2. Board und `release` lesen die Spec eines Laufs nur aus Aufträgen, die `plan next` zählt. Dasselbe gilt für das Ziel eines Laufs. `plan adopt` lehnt wegen eines vor dem Start abgebrochenen Auftrags nicht ab.
3. `merge_back_conflict` und die Ausgabe von `wt` in `merge_failed`, `rebase_failed` und `checks_failed` geben kein privates Wort und keinen Schlüssel aus. Der Rest der Ausgabe bleibt lesbar.
4. `report` mit `--agent` vermerkt keinen Nachtrag als zugestellt. `report next` nennt nie einen beendeten Auftrag.
5. Das Vorab-Review kennt die Nachträge aller Runden derselben Arbeit.
6. Rollenprompt von `orch`: Unter opencode beginnen beim weiteren Warten beide Zählungen neu, die 40 und die 7. Die Zeile „Last note“ ist eindeutig. Eine Eskalation wegen `no_reply` nennt überall dieselben Angaben, und die Ausnahme für das weitere Warten steht auch dort.
7. README sagt, dass die Nachträge aller Runden nur in einem Plan im Brief stehen. Das Auftragslog unterscheidet, ob eine Landung nach dem Push oder erst beim Aufräumen abbrach.
8. Eine Verschiebung wie `$((1 << 2))` in einem Here-Document führt nicht zur Ablehnung.
9. Ein Test zeigt, dass `cancel` und `answer` im zweiten Anlauf gelingen.

## 4. `c-17`: Karten anderer Projekte

Hängt eine Karte von einer offenen Karte in der Todo eines anderen Projekts ab, zählt diese als offen und wird mit ihrer Spalte genannt. Als erledigt gilt eine ID, die in keiner Todo des Vaults als offene Aufgabe steht, aber im Vault vorkommt. Eine ID, die es nirgends gibt, bleibt `unknown_dependency`. In den Archiven sucht lean-herdr dafür nur nach der ID, Texte gibt es von dort nicht aus.

## 5. Entscheidungen der Planungssitzung

- `claude` ist die Vorgabe und nicht nur eine Möglichkeit, weil der Mensch so entschieden hat und ohne Schlüssel sonst jeder Lauf ohne Vorab-Review bliebe.
- `haiku` auch für das Vorab-Review: Es soll billig sein, ein falsches `pass` fängt der Reviewer ab. `prereview_model` stellt es um.
- Schlägt Claude fehl, fragt lean-herdr nicht ersatzweise OpenRouter. Sonst gingen Diffs unbemerkt an einen Anbieter, den der Mensch abgewählt hat.

## 6. Abnahme

**Tests:** Gates sind `uv run pytest`, `uv run ruff check`, `uv run ruff format --check` und `uv run ty check`. Jeder Punkt hat einen Test, der ohne die Änderung fehlschlägt, ausgenommen reine Texte und Punkte, die selbst nur einen Test ergänzen. Kein Test startet das echte `claude` oder geht ins Netz. Keine Datei unter `lean_herdr/` überschreitet 800 Zeilen Code, Ziel 600; der Aufruf von Claude kommt in ein eigenes Modul. Tests pushen nur in ein lokales Repo in einem temporären Ordner und schreiben weder in den Vault noch nach `~/.config`.

**Nach dem Merge, durch die Planungssitzung:**

1. `lean-herdr llm generate` schreibt zu einem echten Prompt einen passenden Text, ohne OpenRouter-Schlüssel und ohne Anfrage dorthin.
2. `lean-herdr llm prereview` lehnt einen Diff mit eingebautem Debug-Rest ab und lässt den sauberen durch.
3. Mit einem `PATH` ohne `claude` entsteht trotzdem ein Commit-Text.

## 7. Aufteilung

Ein Plan mit drei Aufgaben, eine Lane: Abschnitt 2, dann 3, dann 4.
