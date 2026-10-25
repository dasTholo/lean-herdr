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
  `ctx_shell`), Sequence 1, 2, 3, 5 und 6, Progress notes, Language, BOUNDARY.
  Sequence 4 bleibt, wird aber durch den Abschnitt „Scope“ überschrieben (siehe unten).
- **Commit:** bei `implement` wie in Sequence 4 des Builders über `wt step commit
  --stage none --yes`. Bei `setup` nur, wenn der Auftrag einen Commit ausdrücklich verlangt.
- **Außerhalb des Scopes:** Die Rolle führt den Auftrag nicht aus und meldet ihn
  immer mit `report ask`. Sie rät nicht. `report fail` ist nur für einen Fehler im
  Ausführen gedacht, nicht für einen Auftrag außerhalb des Scopes.
- **Fehler:** `report fail` mit dem exakten Fehlertext. Keine Umgehung.

## Komponenten

| Datei | Inhalt |
|---|---|
| `.lean-ctx/lean-herdr/roles/lite.md` | Builder-Kopie plus Abschnitt „Scope“ |
| `.lean-ctx/lean-herdr/claude/lite.json` | Kopie von `claude/builder.json` |
| Allowlist (lean-ctx) | `uv init` und `cp`, falls sie fehlen. Eintrag über `lean-ctx allow` durch den Betreiber, eigene Aufgabe vor Test 2. Die Rolle ändert die Allowlist nie selbst |

### Wortlaut des Abschnitts „Scope“ in `lite.md`

Der Abschnitt steht in der Rollendatei auf Englisch, direkt nach der Einleitung:

    ## Scope

    You do mechanical work only: `setup` steps (`uv init`, copying files, the
    skeleton the order names) and `implement` steps whose order states the exact
    change (a rename, a config value, a copy from a named source). Follow the
    order exactly.

    You do not do test-first work, refactoring or any design decision. Where the
    order leaves a choice open, or asks for more than these steps, do not decide:

        lean-herdr report ask --task o-… --message "<what is out of scope or unclear>"

    and stop. Never guess.

Die Änderung an der kopierten Sequence 4 erfolgt direkt in der Zeile, nicht über den Abschnitt. Der
Abschnitt „Scope“ nennt die Regel nur:

- „Work: TDD, no refactoring outside the order“ wird zu „Work: do the exact change
  the order states. No test-first work.“
- Der Commit bei `setup` gilt nur, wenn der Auftrag ihn verlangt (siehe oben).

Sequence 3 (`plan brief`) und der `.tmp-commit-hint` aus Sequence 4 bleiben unverändert.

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
