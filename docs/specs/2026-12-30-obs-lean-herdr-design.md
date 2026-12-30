---
title: "Spec: Laufumgebung und Oberfläche"
status: freigegeben
date: 2026-12-30
---

# Spec: Laufumgebung und Oberfläche (A + B)

Grundlage: [[Obs-Lean-Herdr-Design]], Stand der Aufgaben: [[Lean-Herdr Todo]].
Umfang: `a-2`, `a-3`, `d-1`, `d-2`, `d-3`, `b-1` bis `b-4`, `b-6`.

Nach der Freigabe kommt diese Spec ins Repo unter `docs/specs/2026-12-30-obs-lean-herdr-design.md`, weil Agents sie dort im Worktree lesen.

## 1. Ziel

Ein Lauf startet mit einem Claude-Orchestrator im Herdr-Terminal in Obsidian. Jeder Auftrag erscheint als Notiz, und die Notizen stimmen auch nach einem Neustart mit dem Auftragslog überein.

**Nicht enthalten:** Eingaben aus Notizen (`b-5`), Skill `lean-herdr` (`b-7`), Vorlagen (`b-8`), Tasks (C), Abschalten von OpenRouter (`d-4`), Lanes und Regeln für `wt` (E). An der Freigabe von Hooks ändert sich nichts, solange `ent-4` offen ist.

## 2. Ausgangslage (geprüft am 2026-12-30)

- Obsidian und der Herdr-Server laufen nativ, `FLATPAK_ID` und `XDG_DATA_HOME` sind leer.
- `atuin`, `wl-copy`, `wl-paste`, `node`, `claude`, `wt`, `lean-ctx` und `lean-md` sind erreichbar. `ruff` und `ty` laufen im Repo über `uv run`.
- `lean-herdr` und `opencode` sind nicht installiert. Das Herdr-Plugin `lean.herdr` zeigt deshalb auf ein fehlendes Manifest.
- Ins Auftragslog schreiben genau vier Stellen: `ordercmd.py` (`created`, `answered`, `canceled`) und `report.py` (alle Meldungen der Agents).
- `obs-herdr` erreicht den Vault auch aus dem Verzeichnis des Code-Repos.
- Das Board von obs-herdr zeigt `status` als freien Text und ordnet `agent` einem laufenden Agent nach Name oder Pane zu.

## 3. Teil A: Laufumgebung

### 3.1 Installation (durch den Menschen)

1. `uv tool install --reinstall "lean-herdr @ git+file:///home/tholo/Scripts/lean-herdr@main"`
2. `lean-herdr workspace check` im Repo ausführen und das Plugin mit der ausgegebenen Zeile `herdr plugin link …` verknüpfen.
3. Den verwaisten Eintrag `artisann.zed-herdr` nur entfernen, wenn er nicht mehr gebraucht wird.

### 3.2 Prüfung auf getrennte Umgebungen

`lean-herdr workspace check` warnt, wenn `FLATPAK_ID` gesetzt ist oder das Datenverzeichnis unter `~/.var/app/` liegt. Die Warnung nennt den Pfad des Auftragslogs.

### 3.3 Benachrichtigungen (`b-6`)

Alle Aufrufe in `herdrplugin/handlers.py` wechseln von `--message <text>` zu `herdr notification show "lean-herdr" --body <text>`. Sie laufen über eine gemeinsame Funktion in `adapters/herdr.py`.

## 4. Teil D1: Modelle im Vault (`d-1`, `d-3`)

### 4.1 Wo steht was?

| Datei | Inhalt |
|---|---|
| `~/.config/lean-herdr/config.toml` | nur `vault = "<absoluter Pfad>"`, gilt für alle Projekte auf diesem Rechner |
| `<vault>/.lean-ctx/lean-herdr/config.toml` | `[roles.<rolle>]` mit `model`, `kind`, `profile` und `shares_reviewed_model` |
| `<repo>/.lean-ctx/lean-herdr/config.toml` | alles Übrige, z. B. Routing, Profile, Wartezeiten |

Der Vault-Pfad steht nicht im Repo, weil er nur auf diesem Rechner stimmt.

### 4.2 Vorrang

Angabe beim Aufruf, dann Vault, dann Repo, dann eingebauter Standard. Entschieden wird je Schlüssel. Der Vault führt, weil von dort aus in die Repos gearbeitet wird.

**Später:** Ein Projektordner im Vault, z. B. `Noosphere/`, kann eine eigene `.lean-ctx/lean-herdr/config.toml` mit denselben Schlüsseln haben. Sie gilt nur für das Repo dieses Projekts und steht zwischen Aufruf und Vault: Der Vault liefert die Standards, der Projektordner die Anpassungen. Offen ist, wo die Zuordnung von Ordner und Repo steht. Aus dem Namen ableiten lässt sie sich nicht sicher.

### 4.3 Fehlerfälle

| Fall | Verhalten |
|---|---|
| kein `vault` eingetragen | wie heute, nur das Repo zählt, kein Spiegel |
| `vault` eingetragen, Datei fehlt oder ist kaputt | `config_error` mit Pfad, es startet nichts |
| anderer Schlüssel in der Vault-Datei | `config_error` mit Namen des Schlüssels |
| Schlüssel steht im Vault und im Repo | Vault gilt, `workspace check` warnt |

Das Zusammenführen geschieht in einer Funktion in `settings.py`. Alle Stellen, die heute die `config.toml` des Repos für Rollen lesen, benutzen sie, auch die Taste im Herdr-Plugin und `workspace check`.

### 4.4 Startwerte

| Rolle | `kind` | `model` |
|---|---|---|
| orchestrator | claude | opus |
| builder | claude | sonnet |
| lite | claude | sonnet |
| reviewer | claude | opus |
| plan-writer | claude | opus |
| plan-reviewer | claude | opus, `shares_reviewed_model = true` |

opencode bleibt als `kind` erlaubt, seine Konfiguration im Repo bleibt unverändert.

## 5. Teil D2: Orchestrator auf Claude (`d-2`)

- **Start:** Der Orchestrator bekommt dieselben Argumente wie ein Claude-Worker: Modell, `--append-system-prompt-file roles/orchestrator.md` und `--settings claude/orchestrator.json`. Das heutige `--agent orchestrator` entfällt für Claude. Ist kein Modell gesetzt, wird es weiterhin weggelassen.
- **Vorprüfung:** Fehlt Rollenprompt oder Settings-Datei, antwortet der Start mit `no_agent_config`, bevor ein Pane entsteht.
- **Rechte:** `claude/orchestrator.json` erlaubt, was `opencode.jsonc` dem Orchestrator erlaubt: `lean-herdr dispatch`, `plan next|show|check`, `herdr worktree list`, `herdr workspace report-metadata`, `wt`, `git status`, `git log` und die lesenden lean-ctx-Werkzeuge. Die heutigen Verbote bleiben, `git push` kommt dazu.
- **Prompt:** `roles/orchestrator.md` nennt die lean-ctx-Werkzeuge so, dass beide Programme sie finden (Claude: `mcp__lean-ctx__ctx_shell`, opencode: `lean-ctx_ctx_shell`).
- **Wartegrenze:** opencode begrenzt den Orchestrator auf 60 Schritte, für Claude ist hier nichts Entsprechendes vorgesehen. Der Prompt nennt deshalb selbst eine Grenze: höchstens 40 Wartezyklen je Auftrag, danach Eskalation.

**Bekannte Grenze:** Verbote wie `Bash(herdr agent:*)` greifen nicht für Befehle über `ctx_shell`. Das ist bei opencode heute genauso. Dort schützt nur der Prompt.

## 6. Teil B: Spiegel in Obsidian

### 6.1 Überblicksbefehl (`b-1`)

`lean-herdr overview` liest das ganze Auftragslog des Projekts und gibt eine JSON-Zeile aus:

```json
{"ok": true, "repo": "lean-herdr", "orders": [
  {"task_id": "o-…", "run": "<slug>", "step": "implement", "plan_task": "3",
   "to_agent": "builder-plan-x", "state": "working", "after": null,
   "created_at": "…", "updated_at": "…", "last_message": "…",
   "verdict": null, "agent_alive": true}]}
```

- `run` ist der Plan-Slug, bei Aufträgen ohne Plan `null`.
- `verdict` wird genauso ermittelt wie bei `dispatch --await`, es gibt dafür keine zweite Regel.
- `agent_alive` ist `null`, wenn Herdr nicht antwortet. Der Spiegel zeigt den Auftrag dann nicht als `interrupted` an.
- Ein beschädigter Auftrag erscheint mit `error` statt `state`. Die anderen Aufträge bleiben lesbar.
- Der Befehl schreibt nichts.

### 6.2 Notizen (`b-2`)

Ort im Vault: `Lean-Herdr/Läufe/<repo>/<lauf>/`. Aufträge ohne Plan liegen unter `Einzelaufträge`.

| Notiz | Name | Inhalt |
|---|---|---|
| Lauf | `Lauf <slug>.md` | Spec, Zahl der Aufträge je Zustand, offene Rückfragen, Links auf die Aufträge |
| Auftrag | `<step>-<plan_task>-<task_id>.md`, fehlende Teile entfallen | Auftragstext, Verlauf, letzte Meldung, Urteil |

**Was lean-herdr gehört:**

- die Frontmatter-Schlüssel `agent`, `status`, `state`, `run`, `task_id`, `verdict`, `updated_at`
- der Block zwischen `<!-- lean-herdr:start -->` und `<!-- lean-herdr:end -->`

Alles andere in der Notiz bleibt unverändert. Fehlt eine der beiden Marken, schreibt lean-herdr nur das Frontmatter und meldet eine Warnung.

| `state` im Log | `status` in der Notiz |
|---|---|
| `created` | `created` |
| `working` | `working` |
| `input-required` | `input-required` |
| `completed` | `completed` |
| `failed` | `failed` |
| `canceled` | `canceled` |
| nicht abgeschlossen, Agent fehlt | `interrupted` |

`status` übernimmt die Werte aus dem Log, übersetzt wird nichts. Nur `interrupted` kommt dazu. Es ist eine reine Anzeige, das Log ändert sich dadurch nicht.

**Texte von Agents sind Daten.** Auftragstext und Meldungen stehen immer in einem Textblock mit einem Zaun, der länger ist als jeder Zaun im Inhalt. So kann eine Meldung weder `dataviewjs` noch `herdr`-Codeblöcke noch Einbettungen auslösen oder die Endmarke fälschen.

**Sprache:** Schlüssel, Statuswerte, Variablen und Code sind englisch, die übrigen Texte in den Notizen deutsch. Alle deutschen Texte stehen in einer einzigen Vorlagendatei, `lean_herdr/templates/notes/de.toml`. Nur diese Datei wird in `tests/test_language.py` ausgenommen, der Test verbietet sonst Deutsch außerhalb von `docs/`.

Die Sprachregel in der `AGENTS.md` des Repos wird an die neue Fassung angepasst: Specs deutsch, Pläne englisch.

**Token sparen:**

- Die Laufnotiz listet nur nicht abgeschlossene Aufträge auf. Abgeschlossene stehen in `Lauf <slug> Erledigt.md` und sind in der Laufnotiz nur eingebettet: sichtbar für den Menschen, nicht beim Lesen der Datei.
- `Lean-Herdr/Läufe/**` kommt nicht in den Suchindex von lean-ctx.
- Agents lesen den Stand über `lean-herdr overview` und `report`, nicht aus den Notizen. Die Rollenprompts bekommen dazu die Regel: Notizen mit dem Namen `* Erledigt.md` nicht öffnen und Links oder Einbettungen darauf nicht folgen, außer der Mensch verlangt es ausdrücklich.

### 6.3 Schreiben

1. Nach jedem der vier Schreibvorgänge ins Log aktualisiert lean-herdr die Auftragsnotiz und die Laufnotiz.
2. Der Inhalt wird unter einer Sperre je Projekt frisch aus dem Log gebildet. Gleichzeitige Meldungen überschreiben sich dadurch nicht mit altem Stand.
3. lean-herdr schreibt die Dateien direkt in den Vault, jeweils erst in eine temporäre Datei und dann per Umbenennen. Obsidian muss dafür nicht laufen.
4. Geschrieben wird nur unterhalb von `Lean-Herdr/Läufe/<repo>/`. Führt ein Name oder Symlink hinaus, wird nicht geschrieben.
5. Direkt vor dem Umbenennen wird die Notiz noch einmal gelesen. Hat sie sich inzwischen geändert, beginnt der Vorgang einmal neu.
6. **Ein Fehler hält nie einen Auftrag auf.** Die Antwort bleibt `ok: true` und bekommt einen Eintrag in `warnings`.

Bei `input-required` und `failed` zeigt lean-herdr zusätzlich einen Hinweis über `obs-herdr workspace notice`, mit höchstens 2 Sekunden Wartezeit. Ist Obsidian nicht erreichbar, entfällt er.

### 6.4 Abgleich nach einem Neustart (`b-4`)

`lean-herdr mirror sync` erzeugt alle Notizen des Projekts neu aus dem Log und setzt `interrupted`, wo der Agent fehlt. `lean-herdr workspace up` ruft den Abgleich am Ende auf. Unterbrochene Aufträge setzt nur der Mensch über den Orchestrator fort oder bricht sie ab.

### 6.5 Board (`b-3`)

Eine Base unter `Lean-Herdr/Läufe/Läufe.base` zeigt die Auftragsnotizen in der Ansicht „Herdr task board“ (`type: herdr-agent-board`). Gefiltert wird auf den Ordner und den Schlüssel `task_id`, damit die Laufnotizen nicht erscheinen. Die Base wird einmal angelegt und danach nicht mehr überschrieben. Der Knopf „Dispatch“ wird nicht genutzt: Er schickt den Notiztext direkt an den Agent, am Auftragslog vorbei.

## 7. Zuerst zu prüfen

Diese Annahmen werden vor dem Bau ausprobiert. Schlägt eine fehl, wird die Spec angepasst.

| Nr. | Frage | Betrifft | Ergebnis |
|---|---|---|---|
| V1 | Startet `herdr agent start --kind claude` mit Rollenprompt und Settings, und gelten die Verbote? | 5 | Ja, mit Plan 1 abgenommen am 2026-12-30 |
| V2 | Was passiert mit ungespeichertem Text, wenn lean-herdr eine in Obsidian geöffnete Notiz auf der Platte ändert? | 6.3 | Obsidian führt beides zusammen, nichts geht verloren. Geprüft am 2026-12-30 mit Text vor, in und direkt hinter dem Block von lean-herdr. Der getippte Text steht erst einige Sekunden später auf der Platte |
| V3 | Wie heißt die Board-Ansicht in einer `.base`, und übernimmt Obsidian eine direkt angelegte Datei? | 6.5 | `herdr-agent-board`. Ja, die Karte erscheint sofort |
| V4 | Überleben Agents das Schließen des nativen Obsidian? | 6.4 | Ja. Geprüft am 2026-12-30: Nach dem Neustart von Obsidian liefen Herdr-Server, Orchestrator, Builder und Reviewer als dieselben Prozesse weiter, Sessions und Layout unverändert. In dem Moment war kein Auftrag offen |

## 8. Abnahme

**Tests:** Gates sind `uv run pytest` und `uv run ruff check`. `obs-herdr` und Herdr werden in Tests durch Doubles ersetzt, Notizen landen in einem temporären Ordner. Abgedeckt sind Vorrang und Fehlerfälle der Konfiguration, die Argumente des Orchestrators, `overview` mit beschädigtem Auftrag, bösartige Meldungstexte, Fremdtext in Notizen, gleichzeitiges Schreiben, Pfade außerhalb des Zielordners und ein nicht beschreibbarer Vault.

**Von Hand:**

1. `herdr plugin list` zeigt für `lean.herdr` keine Warnung.
2. Eine Änderung in der `config.toml` im Vault wirkt beim nächsten Start der Rolle.
3. `lean-herdr workspace up` startet den Orchestrator auf Claude Opus, und er steuert einen kleinen Auftrag bis zum Review.
4. Das Board zeigt den Auftrag in jedem Zustand richtig, eigener Text in der Notiz bleibt stehen.
5. Obsidian wird während eines Laufs geschlossen und wieder geöffnet. Nach dem Abgleich stimmen Notizen und Log überein.

## 9. Aufteilung

| Plan | Inhalt | Ergebnis |
|---|---|---|
| 1 | V1, dann Abschnitte 3 bis 5 | Läufe mit Claude, Modelle im Vault |
| 2 | V2 bis V4, dann Abschnitt 6 | Oberfläche in Obsidian |

Plan 2 beginnt erst, wenn Plan 1 abgenommen ist.
