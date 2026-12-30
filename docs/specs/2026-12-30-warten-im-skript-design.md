---
title: "Spec: Warten im Skript"
status: freigegeben
date: 2026-12-30
---

# Spec: Warten im Skript

Stand der Aufgaben: [[Lean-Herdr Todo]]. Umfang: `e-6`.

Diese Spec liegt gleichlautend im Repo unter `docs/specs/2026-12-30-warten-im-skript-design.md`, weil Agents sie dort im Worktree lesen.

## 1. Ziel

Unter Claude Code kostet jeder Auftrag genau einen Warteaufruf. Wann das Warten endet, entscheidet `lean-herdr dispatch --await`, nicht der Orchestrator. Er startet den Aufruf, wartet auf die Meldung und liest die Antwort.

**Nicht enthalten:** natives Bash für den Orchestrator (bleibt ausgeschlossen), ein neuer Weg für opencode (`f-2`), Änderungen an lean-ctx.

## 2. Ausgangslage

- `await_task` prüft jede Sekunde und endet selbst bei Ergebnis, Rückfrage, offenem Dialog und verschwundenem Agent. Sonst endet es nach `--timeout-ms`, ohne Angabe nach 300000 ms, mit `no_reply`.
- Ob eine Notiz zu alt ist und wie oft gewartet wird, entscheidet heute der Orchestrator anhand seines Rollenprompts.
- Übergangslösung seit `92ce942`: unter Claude Code Abschnitte von 10 Minuten im Hintergrund, höchstens 6.
- `ctx_shell` beendet einen Hintergrundbefehl spätestens nach 60 Minuten.

## 3. Verhalten von `dispatch --await`

**Ohne `--timeout-ms`** gelten zwei Grenzen, die erste erreichte beendet das Warten:

| Grenze | Einstellung in `[await]` | Vorgabe |
|---|---|---|
| Stille: so lange kam kein neues Ereignis in den Auftrag | `note_max_age_min` | 12 |
| Höchstdauer des Aufrufs | `max_wait_min` (neu) | 55 |

- Die Stille zählt ab dem Start des Aufrufs, und jedes neue Ereignis des Auftrags beginnt sie neu, auch eine Notiz. Gemessen wird mit der monotonen Uhr. So löst ein Ruhezustand des Rechners keinen Fehlalarm aus, und ein wiederholter Aufruf wartet erneut die volle Zeit.
- Die Vorgabe steigt von 10 auf 12, weil Worker spätestens alle 10 Minuten eine Notiz schreiben sollen. Ohne Abstand würde schon eine wenige Sekunden späte Notiz eskalieren.
- Beide Enden antworten mit `error: no_reply`, `last_note_age_min` wie bisher und neu `reason`: `silent` oder `max_wait`.
- Einen Fehler der Agent-Sitzung (`agent_error`) meldet der Aufruf an beiden Grenzen wie bisher statt `no_reply`.
- `max_wait_min` nimmt ganze Zahlen von 1 bis 55 an, alles andere ist `config_error`. Mehr als 55 Minuten passen nicht unter die Grenze von `ctx_shell`, denn nach dem Warten kann noch das Vorab-Review laufen.

**Mit `--timeout-ms`** bleibt alles wie heute, ohne die Prüfung auf Stille und ohne `reason`. Darauf bauen die 90-Sekunden-Abschnitte unter opencode.

Weckruf, Dialog-Prüfung, `agent_gone` und Vorab-Review ändern sich nicht.

## 4. Rollenprompt des Orchestrators

- **Claude Code:** ein Aufruf je Auftrag, ohne `--timeout-ms`, mit `run_in_background=true` und `raw=true` über `ctx_shell`. Danach den Zug beenden. Die Meldung weckt ihn, `ctx_expand` liefert die Antwort. Jedes `no_reply` ist dann das Ende des Wartens und führt zur Eskalation, mit `reason` und `last_note_age_min`. Er zählt keine Aufrufe. Nach `dispatch answer` startet er einen neuen Warteaufruf.
- **opencode:** unverändert Abschnitte von 90 Sekunden mit den Grenzen 7 und 40. Der genannte Vorgabewert von `note_max_age_min` steigt auf 12.
- Die beiden Abläufe stehen getrennt und je Programm vollständig da, sodass keiner den anderen mit Ersatzzahlen umdeutet. Die Übergangslösung aus `92ce942` entfällt.
- Vorlage, Kopie im Repo und Lock-Datei werden zusammen geändert.

## 5. Abnahme

**Tests:** Gates sind `uv run pytest`, `uv run ruff check`, `uv run ruff format --check` und `uv run ty check`. Mit falschen Uhren geprüft werden:

1. Stille ohne jede Notiz endet nach `note_max_age_min` mit `reason: silent`.
2. Eine Notiz kurz vor der Grenze beginnt die Zeit neu.
3. Regelmäßige Notizen enden an `max_wait_min` mit `reason: max_wait`.
4. Eine alte Notiz von vor dem Aufruf beendet ihn nicht sofort.
5. Mit `--timeout-ms` verhält sich der Aufruf wie heute, auch bei alter Notiz.
6. `max_wait_min` mit 0, 56, Text oder Kommazahl ist `config_error`.

**Doku:** `config.toml`-Vorlage, README und die Hilfe von `--timeout-ms` beschreiben beide Grenzen.

**Von Hand, nach dem Merge:** Ein Auftrag von mehr als 10 Minuten kommt unter Claude Code mit einem Warteaufruf aus, und die Antwort ist vollständig.

## 6. Aufteilung

Ein kleiner Plan mit zwei Aufgaben: erst Einstellung und Verhalten (Abschnitt 3), dann Rollenprompt und Doku (Abschnitte 4 und 5).
