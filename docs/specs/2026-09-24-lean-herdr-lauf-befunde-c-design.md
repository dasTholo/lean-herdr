# lean-herdr: Befunde des FastAPI-Laufs, Teil C — Rollen, Rechte, Aufträge, Commits — Design v1.1

**Datum:** 2026-09-24 · **Status:** abgestimmt, nicht gebaut
**v1.1:** nach dem Spec-Review. Die schreibenden Formen von `lint` und `format` ziehen bei claude aus
der gemeinsamen Allowlist zum Builder (§2). `bound` hat eine feste Bedeutung (§7). Veraltete Hinweise
haben eine Altersgrenze (§6). Das Timeout gilt auch für einen claude-Orchestrator (§4). M3 bis M5 kommen
dazu (§9), dazu eine Warnung für eigene Builder-Rollen (§10).
**Zweck:** Die Befunde des FastAPI-Laufs, die in Rollen-Prompts, Templates, `checkcmd`, `ordercmd` und
`llm` liegen, beheben: Reviewer, die die Done-Bar nicht ausführen dürfen (R-2), Worker, die deutsch
antworten (R-3), ein Shell-Timeout, das `orch`s Warten abbricht (T-5), ein Check, der einen festen
Absender verlangt (C-1), Commit-Nachrichten, die den Plan nie erreichen (T-6), ein Auftragsprotokoll
ohne Schritt (C-7), und der fehlende Weg zu einem günstigeren Modell für mechanische Arbeit (P-4).
**Refs:** `docs/runs/2026-09-21-lean-herdr-fastapi-run-befunde.md` (Befund-IDs);
`2026-09-14-lean-herdr-rollen-und-routing-design.md` (B4, B7);
`2026-09-04-lean-herdr-rollenmodelle-und-katalog-design.md` (`--model` vor `[roles.<role>].model`);
`2026-09-03-lean-herdr-llm-commits-design.md` (§1, §2.3, §9);
`2026-09-02-lean-herdr-englisch-und-plugin-design.md` (§3);
`2026-09-15-lean-herdr-anbieterwahl-design.md` (§7.2, `hooks.bind`).
**Berührt:** `lean_herdr/templates/` (opencode.jsonc, claude/*.json, roles/*.md, briefs/*.lmd.md,
lean-md/herdr-recipes.lmd.md, config.toml), `checkcmd.py`, `ordercmd.py`, `dispatch.py`,
`providers/hooks.py`, `llm.py`, `README.md`, `INSTALL.md`, Tests.

---

## 0. Einordnung: drei Teilprojekte

Die Befunde zerfallen in unabhängige Teile, jeder mit eigener Spec, eigenem Plan, eigener Umsetzung.
Reihenfolge nach Operator-Entscheidung: **C → B → A**.

| Teil | Befunde | Inhalt | Stand |
|---|---|---|---|
| **C** | C-1, C-7, P-4, R-2, R-3, T-5, T-6 | Rollen, Rechte, Aufträge, Commits | diese Spec |
| **B** | P-1, P-3, C-5, C-6 + Modellwechsel | Anbieterwahl und mimo-Modelle | eigene Spec, folgt |
| **A** | C-2, C-3, C-4 | Workspace-Layout, Lebensdauer der Worker | eigene Spec, folgt |
| D | R-1, T-1–T-4, T-7, T-8, F14 | nicht in lean-herdr | Anhang A dieser Spec |

Für B und A schon abgestimmt (Operator, 2026-09-24), hier nur festgehalten, damit die Folge-Specs
darauf aufsetzen:

- **B / Modelle:** `llm.py` (Commit-Generator und Judge) → `xiaomi/mimo-v2.6-flash`; Orchestrator und
  Task-Reviewer → `xiaomi/mimo-v2.6-pro`. Beide ersetzen glm-5.3 und deepseek-v4.1-flash. Stand
  2026-09-24: zwei Endpunkte je Modell, `xiaomi/fp8` (Status 0) und `deepinfra/fp8` (Status −2), gleicher
  Preis; flash 0,14/0,28, pro 0,435/0,87 USD pro Mio. Tokens; beide mit `tools` und `reasoning`.
- **A / Layout:** ein Workspace pro Lauf, drei Spalten: links `orch`, Mitte die übrigen Agenten
  untereinander (Lesbarkeit nicht nötig), rechts die Reviewer untereinander (müssen lesbar sein). Das
  kippt „ein Workspace pro Branch“ (Design §Worktree-Schicht, workspace-start §2.1, abnahme §5).

## 1. Entscheidungen

| # | Entscheidung |
|---|---|
| L1 | Der Task-Reviewer darf die Done-Bar ausführen, nur in lesender Form: `{{lean-herdr:test}}*`, `uv run ty check*`, `{{lean-herdr:lint}}` genau, `uv run ruff format --check*`. opencode und claude bekommen dieselbe Liste. Der Plan-Reviewer bleibt ohne Prüfbefehle. Bei claude ziehen die schreibenden Formen von `lint` und `format` dafür aus der gemeinsamen Allowlist in `claude/builder.json` um (§2). |
| L2 | Die Prompts der Reviewer und der Brief `review` nennen die ctx_*-Ersatzbefehle: `ls` → `ctx_tree`, `cat` → `ctx_read`, `grep` → `ctx_search`. |
| L3 | Jeder Worker antwortet englisch: `"language": "English"` in jeder `templates/claude/<role>.json` und ein fester Satz in jeder Rolle und jedem Brief. |
| L4 | `orch` übergibt dem Shell-Werkzeug bei jedem Warten `timeout` = `--timeout-ms` + 60000. opencode kennt dafür keinen Config-Schlüssel. Hat das Werkzeug eine Obergrenze (Claude Code: 600000 ms), wird in Stücken gewartet. |
| L5 | `workspace check` liest den vertrauten Absender aus dem Prompt (`ORCHESTRATOR = <name>`), statt `orch` fest zu verlangen. Kein neuer Config-Schlüssel. |
| L6 | Die Commit-Nachricht des Plans erreicht den Commit als Hinweisdatei im Worktree. Der Generator nimmt sie wörtlich als Betreffzeile und schreibt nur den Rumpf. Scheitert er, ist der Hinweis allein die Nachricht. `-m` bleibt verboten, `wt step commit` bleibt der einzige Commit-Weg. |
| L7 | `--step implement|review` geht auch ohne `--plan`. |
| L8 | Das Ergebnis von `dispatch --await` sagt in `bound`, ob die Session des Workers gebunden wurde. |
| L9 | Ein günstigeres Modell für mechanische Arbeit ist eine eigene Rolle hinter einer eigenen Arbeit. Kein Modell pro Auftrag. README, `INSTALL.md` und das Config-Template beschreiben den Weg vollständig. |
| L10 | Fünf Annahmen werden gemessen, bevor Code entsteht (§9, Task 1 des Plans). Fällt eine anders aus, wird ihr Punkt angepasst. |

## 2. R-2 · Der Reviewer darf die Done-Bar ausführen (L1, L2)

**Heute.**
- opencode `reviewer` (`templates/opencode.jsonc:113-128`) erlaubt nur `report`, `plan brief`, `git
  diff|log|show|status` und `wt step diff`, alles andere ist `deny`.
- `tests/test_worker_permissions.py:291-296` verbietet `ruff format*` und `ty check*` ausdrücklich.
- Der claude-Reviewer (`templates/claude/reviewer.json`) verbietet `Bash({{lean-herdr:lint}}:*)` und
  `Bash(uv run ruff format:*)`, Test und `ty check` hat er. Die beiden Laufzeiten weichen also
  voneinander ab.
- Im Lauf waren deshalb alle Task-Reviews rein statisch. Der glm-Reviewer versuchte immer wieder `ls`
  und `cat`, und die lean-ctx-Policy lehnte ab (P-2: rund 22 Anfragen je Review).

**Neu, opencode.** Hinter `"*": "deny"` im Agenten `reviewer`:

```jsonc
// The done-bar in its reading forms only: no `--fix`, no bare `ruff format`.
"{{lean-herdr:test}}*": "allow",
"uv run ty check*": "allow",
"{{lean-herdr:lint}}": "allow",
"uv run ruff format --check*": "allow",
```

Warum `lint` ohne `*`: Ein `*` ließe `--fix` zu, und dann könnte der Reviewer den Code ändern.
Aufrufe mit Pfad (`ruff check src/`) sind damit verboten. Das ist gewollt, die Done-Bar prüft das
ganze Projekt.

**Neu, claude.**

Die gemeinsame Allowlist `templates/settings.json` (wird zu `.claude/settings.json`, gilt für jeden
claude-Worker) gibt heute `Bash({{lean-herdr:lint}}:*)` und `Bash(uv run ruff format:*)` frei, also
auch `--fix` und das schreibende `ruff format`. Beim Reviewer halten nur die beiden `deny`-Einträge in
`claude/reviewer.json` das zurück. claude-Regeln sind Präfixe, und `deny` gewinnt immer. Ein `deny
Bash(uv run ruff format:*)` würde deshalb auch `--check` sperren. Die schreibenden Formen ziehen darum
aus der gemeinsamen Liste zum Builder um:

| Datei | heute | neu |
|---|---|---|
| `templates/settings.json` (alle claude-Worker) | `allow Bash({{lint}}:*)`, `allow Bash(uv run ruff format:*)` | `allow Bash({{lint}})` genau, `allow Bash(uv run ruff format --check:*)` |
| `claude/builder.json` | – | `allow Bash({{lint}}:*)`, `allow Bash(uv run ruff format:*)` |
| `claude/reviewer.json` | `deny` für `lint:*` und `ruff format:*` | beide `deny` entfallen; die lesenden Formen kommen aus der gemeinsamen Liste |
| `claude/plan-reviewer.json` | `deny` für `lint:*` und `ruff format:*` | `deny Bash({{lint}})` und `deny Bash(uv run ruff format --check:*)`: ohne Prüfbefehle, wie bei opencode |
| `claude/plan-writer.json`, `claude/orchestrator.json` | erben die schreibenden Formen | erben nur die lesenden; der Plan prüft ihre Denies, ob einer entfällt oder angepasst werden muss |

- `Edit`, `Write` und die lean-ctx-Schreibwerkzeuge bleiben für den Reviewer verboten.
- `uv run ruff check --fix` und `uv run ruff format <pfade>` stehen danach in keiner claude-Allowlist
  außer der des Builders. Beim Reviewer lösen sie die normale Nachfrage von Claude Code aus, statt still
  zu laufen. Deshalb nennt der Rollentext das Verbot zusätzlich (unten).
- M3 (§9) misst, dass claude die `allow`-Listen beider Dateien zusammenführt und dass eine exakte
  Regel ohne `:*` nur den nackten Befehl trifft.

**Rollentexte.** `roles/reviewer.md` und `briefs/review.lmd.md` bekommen einen Absatz:
> Run the done-bar yourself: `{{lean-herdr:test}}`, `{{lean-herdr:lint}}`, `uv run ruff format
> --check`, `uv run ty check`. Never `--fix`, never `ruff format` without `--check`. The shell has no
> `ls`, `cat` or `grep`: use `ctx_tree`, `ctx_read` and `ctx_search`.

`roles/plan-reviewer.md` und `briefs/plan-review.lmd.md` bekommen nur den Satz zu den
ctx_*-Ersatzbefehlen.

**Tests.** `test_worker_permissions.py`:
- `test_opencode_reviewer_roles_may_not_run_the_formatter_or_ty_check` (`:291-296`) läuft heute über
  `reviewer` und `plan-reviewer`. Er wird geteilt:
  - `plan-reviewer`: unverändert, keine Prüfbefehle.
  - `reviewer`: Die vier lesenden Formen sind erlaubt. `uv run ruff format*` und
    `{{lean-herdr:lint}}*` mit `*` stehen nicht in der Liste.
- `test_a_claude_role_that_writes_nothing_is_denied_every_writing_grant` (`:398-422`) prüft, dass
  jede nicht schreibende claude-Rolle jede gemeinsame Freigabe außer `kept` verbietet. Nach dem Umzug
  enthält die gemeinsame Liste nur noch lesende Formen:
  - Für `reviewer` kommen `Bash({{lint}})` und `Bash(uv run ruff format --check:*)` in `kept`.
  - Für `plan-reviewer` bleiben sie außerhalb von `kept`, also verboten.
  - Die Docstring-Zeile „the lint command and the formatter write too“ wird neu gefasst: Die
    schreibenden Formen stehen nur noch in `claude/builder.json`.
- Neu:
  - Die gemeinsame `settings.json` enthält keine schreibende Form von `lint` oder `format`.
  - `claude/builder.json` enthält beide.
  - opencode und claude geben dem Reviewer dieselben vier Formen frei.
- `test_roles.py` verlangt den neuen Absatz im Reviewer-Prompt.

## 3. R-3 · Worker antworten englisch (L3)

**Ursache.**
- `~/.claude/settings.json` des Operators setzt `"language": "German"`. claude-Worker lesen die
  Benutzereinstellungen mit, weil `--setting-sources` bewusst nicht gesetzt wird (Rollen-und-Routing
  B4).
- Keine Rolle und kein Brief legt die Antwortsprache fest.
- Die Englisch-Spec (§3) regelt nur Repo-Artefakte, nicht die Ausgabe der Agenten.

**Neu.**
- Jede `templates/claude/<role>.json` (builder, orchestrator, plan-reviewer, plan-writer, reviewer)
  bekommt `"language": "English"` auf oberster Ebene.
- Jede `templates/roles/*.md` und jeder `templates/briefs/*.lmd.md` bekommt den Satz:
  > Every report message, question, verdict and commit is written in English, whatever language the
  > operator's own settings use.
- Der Satz gilt auch für opencode-Worker. Dort gibt es keine Spracheinstellung, der Prompt ist der
  einzige Hebel.

**Tests.**
- `test_language.py` bekommt einen Test, der den Satz wörtlich in jeder ausgelieferten Rolle und
  jedem Brief verlangt.
- `test_templates.py` verlangt `language == "English"` in jeder ausgelieferten `claude/<role>.json`.

## 4. T-5 · Shell-Timeout von `orch` (L4)

**Heute.**
- Das Bash-Werkzeug von opencode bricht nach 120 s ab: `timeout = P.timeout ?? 120000`, gemessen an
  opencode 2.0.14. Einen Config-Schlüssel oder eine Umgebungsvariable dafür gibt es nicht.
- `dispatch --await` wartet standardmäßig 300 s (`dispatch.py:105`), also länger.
- Im Lauf endete `orch`s erstes Warten deshalb mit „Command exceeded timeout of 120000 ms“.

**Neu.** `templates/roles/orchestrator.md` bekommt unter „Waiting“ die Regel:
> Every `lean-herdr dispatch --await … --timeout-ms N` call passes the shell tool a `timeout` of N +
> 60000 milliseconds (the default N is 300000, so 360000). Without it the shell tool stops the wait
> after 120 s. If your shell tool caps its timeout (Claude Code's Bash tool: 600000), keep N at most
> the cap minus 60000 and repeat the wait with the same task id until it ends.

- Das deckt den Orchestrator auf beiden Laufzeiten ab. Eine lange Frist wie die 1800000 ms des Laufs
  wird auf claude zu mehreren Wartezügen, auf opencode bleibt sie einer, sofern M5 das bestätigt.
- Ein wiederholtes Warten mit derselben Task-ID liest das Protokoll neu. **Geprüft (Plan C):**
  `await_task` klingelte bei jedem Aufruf einmal, denn `has_rung` beginnt je Aufruf bei `False`. Das
  galt auch dann, wenn der Worker den Auftrag schon mit `report start` angenommen hatte. Der getippte
  Weckruf reihte sich hinter die laufende Arbeit und kostete einen weiteren Modellschritt. **Regel:** Ein
  Warten klingelt nicht, wenn das letzte Ereignis des Auftrags das `working` des Workers ist. Nach
  `answered` klingelt es wie bisher. `orch` zählt ein `no_reply` am Ende eines Teilstücks nicht als
  zweites `no_reply`.

**Test.** `test_roles.py` verlangt beide Sätze im Orchestrator-Prompt.

## 5. C-1 · `workspace check` liest den Absender (L5)

**Heute.**
- `WORKER_SENTENCES` (`checkcmd.py:80-84`) verlangt wörtlich `ORCHESTRATOR = orch`.
- Eine Rolle, die mit `--from supervisor` beauftragt wird und `ORCHESTRATOR = supervisor` trägt,
  bekommt deshalb immer die Warnung „lacks […]“.
- Im Code wird der Absender nicht geprüft, nur der Prompt des Workers vertraut einem Namen (README
  „the name is a claim, not a proof“).

**Neu.**
- `WORKER_SENTENCES` verliert den `ORCHESTRATOR`-Satz. Die beiden anderen Pflichtsätze nach B7
  bleiben.
- `_role_warnings` (`checkcmd.py:570-614`) sucht im zusammengefassten Prompttext
  `ORCHESTRATOR = (\S+)`:

| Fund | Zeile in `warnings` |
|---|---|
| keine Zeile | `<prompt> lacks ORCHESTRATOR = <name> -- a worker without it trusts no sender` |
| `orch` | nichts |
| anderer Name | `<role> trusts <name>, not orch: every order to it needs --from <name>` |

- Die Zeile bleibt in `warnings`. Warnungen ändern `ok` nicht (`checkcmd.py:803`), ein eigener
  Info-Kanal ist nicht nötig.
- Die Zeile beim anderen Namen ist bewusst neutral formuliert: Sie nennt den Weg, nicht einen Fehler.

**Tests.** `test_checkcmd.py`: eine Rolle ohne Zeile, eine mit `orch`, eine mit `supervisor`. Die
Prompts der ausgelieferten Rollen melden weiterhin nichts.

## 6. T-6 · Die Commit-Nachricht des Plans erreicht den Commit (L6)

**Heute.**
- Das Rezept `commit` (`templates/lean-md/herdr-recipes.lmd.md:21-27`) gibt die Nachricht des Plans
  nur als Prosa weiter: „The commit is about: {{ msg }}“.
- `builder.md` und `briefs/implement.lmd.md` verbieten `-m`.
- Der Generator (`llm.generate`, `llm.py:459-495`) sieht nur den Diff-Prompt von worktrunk.
- `cde428b` („Changes to …“) ist die Ersatznachricht `llm.fallback_message`: Die Erzeugung ist dort
  gescheitert, der Grund stand nur auf stderr.

**Neu, Rezept.**

```
@define commit(paths, msg)
<!-- Stage exactly these paths and commit through worktrunk; the plan's message is the subject -->
Run:
    git add {{ paths }}
Write exactly this one line to `.lean-ctx/lean-herdr/.tmp-commit-hint` in your worktree
(overwrite it if it exists):
    {{ msg }}
Run:
    wt step commit --stage none --yes
If the commit fails, write the hint again before you retry.
@define-end
```

`builder.md` und `briefs/implement.lmd.md` sagen dasselbe:
- Hat die Aufgabe eine Commit-Nachricht, kommt sie unmittelbar vor dem Commit in die Hinweisdatei.
- Nach einem gescheiterten Commit wird sie vor dem nächsten Versuch neu geschrieben.
- `-m` bleibt verboten.
- Mit welchem Werkzeug die Datei entsteht, legt M4 fest (§9).

**Neu, Generator.** In `llm.py`, eine Funktion `take_hint(cwd) -> str | None`:
- Sie liest `<git toplevel von cwd>/.lean-ctx/lean-herdr/.tmp-commit-hint`, entfernt Leerraum und
  Zeilenumbrüche, **löscht die Datei** und gibt die erste nicht leere Zeile zurück. Ist die Datei
  älter als `HINT_MAX_AGE_S` (600 s), wird sie gelöscht, aber nicht verwendet (siehe unten).
- Das Toplevel des *Worktrees* ist gemeint, nicht `canonical_root`: Parallele Builder haben je ihre
  eigene Datei.
- Sie wirft nie. Jeder Fehler (kein Repo, keine Datei, nicht lesbar) ergibt `None`, der Grund geht auf
  stderr, wie bei `file_settings` (§2.3 der llm-commits-Spec: Ein Fehler darf den Commit nicht kosten).

`generate(prompt, …, hint=None)`:
- **Mit Hinweis:** Der System-Prompt bekommt einen Zusatz:
  > The subject line is fixed: `<hint>`. Write only the body, from the diff. Answer with the body
  > alone, or with nothing when the subject says it all.
  - Die Nachricht ist `hint` plus, falls vorhanden, Leerzeile und Rumpf.
  - Antwortet das Modell mit einer eigenen Betreffzeile, die gleich dem Hinweis ist, wird sie
    entfernt.
  - Scheitert der Aufruf oder kommt nichts zurück, ist die Nachricht `hint` allein.
- **Ohne Hinweis:** wie heute.
- `main` ruft `take_hint()` vor `generate()`. Auch im `except`-Zweig gilt: `hint` vor
  `fallback_message`.

**Liegengebliebene und verlorene Hinweise.**
- *Veraltet:* Läuft ein Commit nie bis zum Generator, etwa weil nichts gestaged war, bleibt die Datei
  liegen. Die nächste Erzeugung im selben Worktree würde sie sonst als Betreff nehmen, auch eine
  Squash- oder Merge-Nachricht von worktrunk. Deshalb gilt:
  - `take_hint` nimmt nur einen Hinweis, dessen `mtime` höchstens `HINT_MAX_AGE_S` = 600 s zurückliegt.
  - Einen älteren löscht es und meldet ihn auf stderr, verwendet ihn aber nicht.
  - Das Rezept schreibt den Hinweis unmittelbar vor jedem `wt step commit` neu. Ein alter Hinweis wird
    also überschrieben, bevor er stören kann.
- *Verloren:* Der Hinweis wird beim Lesen gelöscht. Bricht danach ein pre-commit-Hook den Commit ab,
  fehlt er beim zweiten Versuch. Das ist hingenommen: Das Rezept sagt, nach einem gescheiterten Commit
  den Hinweis neu zu schreiben, bevor `wt step commit` wiederholt wird.
- *Sichtbarkeit:* Das Muster `.lean-ctx/lean-herdr/.tmp-*` ist per `TEMP_IGNORE` als ignoriert
  abgesichert, `git add` nimmt die Datei also nicht mit. `_check_temp_leftovers` (`checkcmd.py:456-470`)
  sieht nur das Verzeichnis unter der Wurzel, in der `check` läuft, also den Hinweis eines Worktrees nur
  dann, wenn `check` in diesem Worktree läuft. Eine eigene Suche über alle Worktrees gehört nicht zu C.
  Die Altersgrenze macht einen liegengebliebenen Hinweis ohnehin harmlos.

**Tests.** `test_llm.py`:
- Hinweis, Modell liefert einen Rumpf.
- Hinweis, Modell liefert nichts.
- Hinweis, Modell wirft.
- Hinweis, Modell wiederholt den Betreff.
- Kein Hinweis.
- Die Datei ist danach immer weg.
- Zwei Worktrees mit je einem Hinweis: Jeder liest nur seinen eigenen.
- Ein Hinweis älter als `HINT_MAX_AGE_S`: gelöscht, nicht verwendet, Meldung auf stderr.
- `test_plan_templates.py` verlangt das neue Rezept.

**Umfang.** `llm.py` hat 421 Produktionszeilen (gemessen 2026-09-24).

## 7. C-7 · Auftragsprotokoll lesbarer (L7, L8)

**`--step` ohne `--plan`.**
- `plan_flag_problem` (`ordercmd.py:65-94`) verlangt heute `--plan` und `--step` zusammen.
- Neu:
  - `--step implement` und `--step review` gehen auch allein.
  - `--step plan` und `--step plan-review` brauchen weiter `--plan`.
  - `--plan-task` und `--spec` bleiben an `--plan` gebunden.
  - Ein Auftrag ohne Plan trägt kein `plan_task`.
- `planrun` wertet nur Aufträge mit `plan` aus. Der Plan prüft, dass kein Pfad `step` ohne `plan` als
  Planauftrag liest.
- `roles/orchestrator.md` nennt für Einzelaufträge `--step implement|review`.
- Tests:
  - `test_ordercmd.py` deckt die neuen erlaubten und die weiter verbotenen Kombinationen ab.
  - `test_planrun.py` prüft, dass ein planloser `step` die Plan-Rechnung nicht stört.

**`bound` im Ergebnis von `--await`.**
- `hooks.bind` (`providers/hooks.py:270-300`, heute ohne Rückgabe) gibt zurück:

| Wert | Bedeutung |
|---|---|
| `True` | Eine Session wurde gebunden. |
| `False` | Ein Bind wurde versucht und ist gescheitert, etwa weil der Store belegt war oder ein Fehler auftrat. |
| `None` | Es gab nichts zu binden: ein claude-Worker, oder `<agent>.session` fehlt oder ist leer. |

- `await_task` hat mehrere `return`-Stellen (z. B. `dispatch.py:612`, `:619`, `:645`, `:646`), und der
  `finally`-Zweig (`:647-654`) sieht das Ergebnis nicht. Deshalb bekommt `await_task` eine
  Ergebnisvariable: Jede `return`-Stelle weist zu, `finally` setzt `result["bound"]`, und die Funktion
  gibt die Variable am Ende zurück. Ein Wrapper am einzigen Aufrufer (`dispatch.py:1103`) wäre die
  Alternative. Der Plan wählt die Variante mit weniger Zeilen.
- Ein Ereignis im Auftragsprotokoll kommt bewusst nicht dazu: `orders.fold` müsste es überspringen,
  und `orch` sieht das Ergebnis-JSON ohnehin.
- Tests in `test_dispatch_await.py`:
  - opencode gebunden, opencode Bind gescheitert, opencode ohne Session-Datei, claude;
  - jede `return`-Art von `await_task` trägt `bound`.

**Umfang.** `dispatch.py` hat 693 Produktionszeilen, das Ziel ist 600, erlaubt sind 800. C fügt dort
nur wenige Zeilen hinzu. Das Auslagern von `await_task` gehört zu Teil A.

## 8. P-4 · Günstigere Rolle für mechanische Arbeit (L9)

**Heute.**
- Das Modell hängt an der Rolle.
- `--model` gibt es nur beim Bau eines Workers (`dispatch.py:723`, Rollenmodelle-Spec: „`--model` >
  `[roles.<role>].model`“).
- Ein wiederverwendeter Worker bekommt nur `/clear`, sein Modell bleibt.
- Im Lauf lief der Controller deshalb auch für `uv init` und `cp` auf Opus.

**Neu, nur Doku, kein Code.**
- `README.md` bekommt im Abschnitt über Rollen und Routing einen Unterabschnitt **„A cheaper role for
  mechanical work“**:
  - Das Modell hängt an der Rolle. Ein wiederverwendeter Worker behält es, `/clear` wechselt es nicht.
    `--model` gilt nur beim Bau.
  - Vollständiges Beispiel:
    - `[routing] setup = "lite"`
    - `[roles.lite] kind = "claude"`, `model = "sonnet"`
    - `.lean-ctx/lean-herdr/roles/lite.md` (Kopie der Rolle, Auftrag enger gefasst)
    - `.lean-ctx/lean-herdr/claude/lite.json`
    - `lean-herdr dispatch --work setup …`, danach `dispatch order --to lite-<branch>`
    - Der Rollenname bleibt kurz: herdr nimmt für `<role>-<branch>` höchstens 32 Zeichen, und
      `controller-lite-plan-<Slug mit 12 Zeichen>` sprengt das (Befund des Final-Reviews).
  - Was `workspace check` dazu meldet: fehlendes `kind` oder `model`, eine fehlende Rolle oder
    claude-Datei, der Absender nach §5.
  - Kosten des Wegs: Jede Rolle ist ein eigener Agent mit eigenem Pane. Zwei Rollen im selben
    Worktree sehen dieselben Dateien, aber nicht denselben Gesprächsverlauf.
- `templates/config.toml` bekommt dasselbe Beispiel als auskommentierten Block.
- `INSTALL.md` verweist im Abschnitt zur Rollen-Config auf den README-Abschnitt.

## 9. Messungen vor dem Code (L10)

Task 1 des Plans misst fünf Annahmen, alle ohne Änderung am Repo:

| # | Annahme | Messung | Fällt sie anders aus |
|---|---|---|---|
| M1 | Das opencode-Muster `"uv run ruff check": "allow"` ohne `*` erlaubt genau den nackten Befehl, nicht `uv run ruff check --fix`. Bei gleichzeitigem `"*": "deny"` gewinnt die spezifischere Regel. | Eine Wegwerf-`opencode.jsonc` mit Agent und vier Regeln; die Befehle über `opencode run` anstoßen und Freigabe bzw. Ablehnung ablesen. | `lint` wird für den Reviewer weggelassen. Er bekommt nur Test, `ty check` und `format --check`, und §2 wird angepasst. |
| M2 | `"language": "English"` in einer Datei, die per `--settings` übergeben wird, überstimmt `"language": "German"` aus `~/.claude/settings.json`. | Ein claude-Aufruf mit `--settings <datei>` und einer Frage; die Antwortsprache ablesen. | Nur der Rollensatz bleibt, und §3 nennt das als bekannte Grenze. |
| M3 | claude führt die `allow`-Listen aus `.claude/settings.json` und der per `--settings` übergebenen Rollendatei zusammen. Eine exakte Regel `Bash(uv run ruff check)` ohne `:*` trifft nur den nackten Befehl. | Wegwerf-Projekt mit beiden Dateien; `uv run ruff check` und `uv run ruff check --fix` anstoßen und ablesen, ob freigegeben, nachgefragt oder verboten wird. | Die schreibenden Formen bleiben in der gemeinsamen Liste, der Reviewer verbietet `lint` und `format` wie heute, und der claude-Reviewer bekommt nur Test und `ty check`. §2 nennt die Abweichung zwischen den Laufzeiten. |
| M4 | Ein claude-Builder und ein opencode-Builder können unter der lean-ctx-Policy `.lean-ctx/lean-herdr/.tmp-commit-hint` in ihrem Worktree neu anlegen, mit ihrem Datei-Werkzeug oder `ctx_patch` `op=create`. | Je ein Wegwerf-Worker schreibt die Datei; ablesen, ob sie entsteht. | Das Rezept nennt das Werkzeug, das funktioniert. Geht keines, bekommt `lean-herdr` einen Befehl `llm hint "<msg>"`, der die Datei schreibt, und §6 wird angepasst. |
| M5 | Das Bash-Werkzeug von opencode nimmt einen `timeout` über 600000 ms an. | Ein opencode-Agent führt `sleep 5` mit `timeout` 1860000 aus. | §4 übernimmt die Obergrenze, die für claude gilt, auch für opencode. |

## 10. Auslieferung

- Alle Template-Änderungen erreichen bestehende Projekte über `lean-herdr workspace init` und
  `templates.lock`, wie jede frühere Template-Änderung.
  - Lokal geänderte Rollen behandelt der vorhandene Lock-Mechanismus.
  - Der Plan prüft, dass geänderte Kopien gemeldet und nicht überschrieben werden.
- **Bruch für eigene Builder-Rollen:** Eine Rolle des Projekts, deren `claude/<role>.json` eine Kopie
  von `builder.json` ist (im Lauf `builder-plus`), verliert mit dem Umzug aus §2 `lint:*` und `ruff
  format:*`, weil die gemeinsame Liste sie nicht mehr freigibt. Ihr Gate liefe dann auf die Nachfrage
  von Claude Code. Deshalb:
  - Der README-Upgrade-Hinweis nennt die beiden Zeilen, die eine solche Kopie nachtragen muss.
  - `workspace check` warnt für jede claude-Rolle hinter einer Arbeit `implement*`, deren Datei die
    beiden Freigaben nicht trägt: `claude/<role>.json lacks Bash(<lint>:*) and Bash(uv run ruff
    format:*) -- its gate stops at a permission prompt`.
  - Test in `test_checkcmd.py`.
- Der README nennt im Upgrade-Hinweis:
  - `workspace init` nach dem Update;
  - die neue Rolle aus §8 als Muster;
  - die neuen Rechte des Reviewers.

## 11. Abnahme

- `uv run pytest -q`, `uv run ruff check`, `uv run ruff format --check` und `uv run ty check` sind
  grün.
- Keine Datei in `lean_herdr/` liegt über 800 Produktionszeilen, gemessen als physische Zeilen ohne
  Leer-, Kommentar- und Docstring-Zeilen.
- M1 bis M5 sind gemessen, und ihr Ergebnis steht im Plan.
- Die Praxis zeigt der nächste Lauf: Reviews führen die Done-Bar aus, Worker antworten englisch, und
  Commits tragen die Nachricht des Plans.

## 12. Nicht-Ziele

- Ein Modell pro Auftrag (`dispatch order --model`), siehe L9.
- Ein Config-Schlüssel `trusts` pro Rolle, siehe L5.
- Neue Rechte für den Plan-Reviewer.
- Ein eigenes Ereignis „bound“ im Auftragsprotokoll, siehe §7.
- Änderungen an lean-ctx, opencode oder worktrunk. Was dort liegt, steht in Anhang A.

---

## Anhang A · Für den nächsten Lauf und für lean-ctx (Teil D)

Diese Befunde liegen nicht im Code von lean-herdr. Sie gehören in den Plan des nächsten Laufs oder in
eine Meldung an lean-ctx.

| Befund | Maßnahme | Ort |
|---|---|---|
| R-1 | `on_miss` und `controller.md` sagen: Ein Schritt, der sich nicht wie geschrieben ausführen lässt, ist ein Befund und braucht ein OK (`report ask`), bevor es einen Ausweg gibt. Die pauschale Zeile „native Read, Write and Edit“ entfällt. | Lauf-Plan |
| T-1 | Schritte mit `printf … >> datei` werden auf ctx_patch oder eine Skriptdatei umgestellt. | Lauf-Plan |
| T-2 | Byte-Vergleiche und Prozesslisten laufen über ctx_read oder Skriptdateien. Kein natives Edit unter lean-ctx. | Lauf-Plan |
| T-3 | `snap` und `st` werden als Skriptdateien ausgeliefert. Keine `$(…)`-Rezepte, auch nicht im Monitor. | Lauf-Plan |
| T-4 | Das Rezept `say` liest opencode-Panes mit `--source visible`. | Lauf-Plan |
| T-7 | Kein `grep -x` auf `opencode models`. | Lauf-Plan |
| F14 | Ein Task erzwingt eine Ablehnung, damit `implement-plus` / `builder-plus` einmal läuft. | Lauf-Plan |
| T-8 | ctx_session hält höchstens 20 Befunde, und automatisch erfasste Lesungen verdrängen sie. Befunde eines Laufs brauchen einen eigenen Speicher (ctx_knowledge), oder die automatischen Lesungen gehören nicht in `findings`. | Meldung an lean-ctx, der Operator entscheidet |
