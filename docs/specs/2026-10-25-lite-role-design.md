# Design: die lite-Rolle für mechanische Schritte

Stand: 2026-10-25. Status: vom Nutzer freigegeben, Umsetzung noch offen.

## Ziel

`[routing] setup = "lite"` verweist auf `[roles.lite]`. Die Rolle fehlt aber:
`roles/lite.md` und `claude/lite.json` existieren nicht, `dispatch --work setup`
schlägt deshalb fehl. Die Rolle soll mechanische Arbeit auf einem günstigeren
Modell erledigen: `uv init`, Dateien kopieren und einfache `implement`-Schritte,
deren Auftrag sie konkret vorgibt.

## Entscheidungen

- **Scope:** `setup`-Schritte (`uv init`, `cp`, Gerüst anlegen) und einfache
  `implement`-Schritte nach konkreter Vorgabe, etwa Umbenennungen, Config-Werte
  oder Kopien nach genauer Anweisung. Kein TDD, kein Refactoring, keine
  Designentscheidung.
- **Form:** `roles/lite.md` ist eine Kopie von `roles/builder.md` mit einem neuen
  Abschnitt „Scope“. Die Kopie bleibt bewusst vollständig, weil die
  Sicherheitsregeln (Trust, BOUNDARY) bei einem günstigeren Modell nicht gekürzt
  werden sollen.
- **Übernommen ohne Änderung:** Trust (`ORCHESTRATOR = orch`), Shell (alles über
  `ctx_shell`), Sequence 1, 2, 5 und 6, Progress notes, Language, BOUNDARY.
- **Commit:** bei `implement` wie beim Builder über `wt step commit --stage none
  --yes`. Bei `setup` nur, wenn der Auftrag einen Commit verlangt.
- **Außerhalb des Scopes:** Die Rolle führt den Auftrag nicht aus, sondern
  antwortet mit `report ask` oder beendet ihn mit `report fail`. Sie rät nicht.
- **Fehler:** `report fail` mit dem exakten Fehlertext. Keine Umgehung.

## Komponenten

| Datei | Inhalt |
|---|---|
| `.lean-ctx/lean-herdr/roles/lite.md` | Builder-Kopie plus Abschnitt „Scope“ |
| `.lean-ctx/lean-herdr/claude/lite.json` | Kopie von `claude/builder.json` |
| Allowlist (lean-ctx) | `uv init` und `cp`, falls sie fehlen. Eintrag über `lean-ctx allow`, nicht durch die Rolle selbst |

## Datenfluss

Der Orchestrator sendet einen Auftrag mit `dispatch order --to lite-<branch>`.
Die Rolle liest ihn über `report next`, prüft den Scope, arbeitet und meldet
`report done`, `report ask` oder `report fail`. Ablauf und Befehle entsprechen
dem Builder.

## Fehlerbehandlung

- Auftrag außerhalb des Scopes: `report ask`, keine Ausführung.
- Unklarer Auftrag: `report ask`, keine Annahme.
- Fehlgeschlagener Befehl: `report fail` mit dem exakten Fehlertext.

## Tests

1. `lean-herdr workspace check` meldet keine fehlende Rollendatei für `lite`.
2. Probelauf: `dispatch --work setup` auf einem Wegwerf-Branch. Die Rolle muss
   `uv init` ausführen und `report done` melden.
3. Negativprobe: ein Auftrag mit Designentscheidung führt zu `report ask`, nicht
   zu einer Änderung.

## Nicht im Umfang

- Der `post-merge`-Hook für das uv-tool-Snapshot. Er ist eigenständig umgesetzt
  und nicht Teil dieser Spec.
- Eine Generierung von `lite.md` aus dem Builder-Template. Das wäre ein zusätzlicher
  Mechanismus ohne Bedarf.
