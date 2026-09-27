# FastAPI-Testlauf von lean-herdr: Befunde (2026-09-21)

- Spec: `docs/specs/2026-09-21-lean-herdr-fastapi-run-design.md` (v1.1)
- Plan: `docs/lean-md/plans/2026-09-21-lean-herdr-fastapi-run.lmd.md`
- Probe: `~/Scripts/lh-fastapi`
- Controller-Projekt: `~/Scripts/lh-controller`, Worktree `run-fastapi`, Agent `controller-run-fastapi`
- Stand von lean-herdr während des ganzen Laufs: `83925eb`, ohne Änderung

Der Lauf sollte weder bestehen noch scheitern. Sein Ergebnis ist diese Liste der Befunde. Nach
Spec F10 gehörten die Befunde in ctx_session und in keine Datei. Der Operator hat diese Datei am
Ende per `/goal` ausdrücklich angefordert. ctx_session hat außerdem frühe Befunde verdrängt (T-8).
Die Datei stellt sie aus dem Verlauf der Supervisor-Sitzung wieder her.

## Ergebnis in Kürze

- Die Probe steht vollständig auf `main` (`53553ef`): die Todo-API aus Phase 1 (6 Tasks) und drei
  parallel gebaute Features aus Phase 2 (stats, search, export). 65 Tests laufen durch,
  `ruff check`, `ruff format --check` und `ty check` sind sauber. Es bleiben kein Worktree, kein
  `feat-*`-Branch und kein Workspace der Features übrig.
- Beide Abschluss-Reviews von `final-reviewer` (Claude Opus) lauten `result`: der Branch-Review von
  Phase 1 und der Abschluss-Review von Task 10.
- Keine Task- oder Branch-Review hat abgelehnt. Deshalb lief der Weg `implement-plus` /
  `builder-plus` (F14) **nie**.
- Die Kosten über OpenRouter betrugen 1,70 USD (5,1845 → 6,8840). Die Grenze lag bei 10 USD über
  dem Ausgangswert. Die Claude-Worker (Opus, Sonnet) laufen nicht über OpenRouter.
- Die Parallelität in Phase 2 hat funktioniert: drei Worktrees und Workspaces gleichzeitig. Die
  Builds überlappten 62 s, die Reviews 126 s.
- Zu den schwersten Befunden zählen: Workspace-Topologie und Pane-Layout (C-2), der fehlende
  Nachweis für verschwundene Worker (C-3, C-4), der unvollständige Kostenspeicher (C-5), die
  Reviewer ohne Done-Bar (R-2), der Controller, der selbst repariert statt nachzufragen (R-1), und
  die Sperren von lean-ctx gegen die Rezepte des Plans (T-1 bis T-3).

## Ablauf

| Task | Ausführung | Zeit (UTC) | Ergebnis |
|---|---|---|---|
| 1–2 | Supervisor | bis 07:52 | Repository, Snapshot, Controller-Projekt, Controller (Batch B1) |
| 3 | Controller `o-muayd8j6-d00f51ca` | 07:57–08:00 | Probe mit `248eb00` und `e5570dd`, `workspace check` ohne Warnung |
| 4 | Supervisor | 08:06 | Ausgangswerte für Verbrauch und Ranking |
| 5 | Controller `o-muaz6gs7-3c613eb8` | 08:20–08:43 | C1 um 08:21:08, Plan `todo` (6 Tasks, 3 Lanes) nach 1 Review-Runde abgenommen |
| 6 | Supervisor | 08:45–08:50 | Halt 1, der Operator entscheidet: weiter |
| 7 | Controller `o-mub0gnca-651bf941` | 08:56–10:40 | C2 um 08:56:50, Phase 1 gebaut und gemergt, Phase-2-Spec `4965fa9` |
| 8 | Supervisor | 10:43 | Halt 2, der Supervisor (per `/goal`) entscheidet: weiter |
| 9 | Controller `o-mub48xwt-d37a10a1` | 10:42–11:07 | C3 um 10:42:49, drei Features parallel gebaut und gemergt |
| 10 | Controller `o-mub5649u-c3df1ddb` | 11:08–11:15 | C4 um 11:08:31, Abschluss-Review `result` |
| 11 | Supervisor | 11:16–11:20 | Schlussmessungen, diese Datei |

Laufzeit je Phase, jeweils von der Anweisung bis zum letzten Endereignis:
- Phase 1a (Plan): 19,5 min
- Phase 1b (6 Tasks bis zum Branch-Review): 97 min
- Phase 2: 13 min bis zum letzten Review, etwa 20 min bis zum letzten Merge
- Abschluss-Review: 2 min, `orch` insgesamt 4,5 min

### Aufträge und Runden

- Phase 1: Es gab je einen Auftrag an `plan-writer-plan-todo` (Opus) und
  `plan-reviewer-plan-todo` (gpt-5.6-sol).
  - Danach liefen sechs Mal `implement` auf `builder-plan-todo` (Sonnet) und sechs Mal `review` auf
    `reviewer-plan-todo` (glm-5.3), dazu ein Branch-Review auf `final-reviewer-plan-todo` (Opus,
    `--work review-final`).
  - Jeder Task brauchte eine Runde, ohne Ablehnung. Jede Vorprüfung ergab `pass`.
- Phase 2: Je Branch gab es einen `implement`-Auftrag an `builder-feat-<name>` und einen Review an
  `reviewer-feat-<name>`. Jede Runde ging einmal durch, jede Vorprüfung ergab `pass`.
  Zusammengeführt wurde mit `wt step squash` („already a single commit“), dann
  `wt merge main --no-commit --no-remove`, `herdr workspace close` und `wt remove`. Die
  Pre-merge-Gates meldeten 42, 61 und 65 bestandene Tests.
- Build-Zeiten auf Sonnet: 40 bis 70 s pro Task.
- Task-Reviews auf glm-5.3:
  - Phase 1: 11 min (Task 1, einschließlich des geschlossenen Panes), 6,5 / 9 / 5,5 / 19 /
    14,5 min
  - Phase 2: 2,5 bis 5 min

### Abschluss-Reviews von `final-reviewer`

- **Branch-Review Phase 1** (`o-mub3vhsj-20c88ec5`): `result`. Der Reviewer hat die Done-Bar selbst
  ausgeführt: 39 Tests bestanden, alle Prüfungen sauber. Es gab zwei Minor-Punkte:
  - Die Commit-Nachricht von `cde428b` ist generisch.
  - `tests/test_features.py:51` und `:63` nutzen `TestClient(create_app())` ohne `with`.
- **Abschluss-Review Task 10** (`o-mub57axf-903fc039`, ohne Worktree, im Haupt-Checkout): `result`.
  Beide Specs sind erfüllt. Der Reviewer hat die Done-Bar (65 bestanden) und einen Smoke-Test mit
  Datei-Datenbank selbst ausgeführt. Er nennt drei Anmerkungen ohne Blocker:
  - `search.py:11` definiert `SessionDep` neu.
  - `cde428b` hat eine generische Commit-Nachricht.
  - `GET /todos?done=1|yes` wird als bool angenommen, was nachsichtig ist.

### Weg vom Supervisor zum Controller (F16)

- Fünf Aufträge gingen an den Controller, jeweils mit `dispatch` (`/clear`) und `order`
  `--from supervisor`. Ab Task 5 trugen sie eine `--after`-Kette. `/clear` zusammen mit `--after`
  hat jedem Task gereicht, was er brauchte, denn jeder Auftrag stand für sich.
- Es gab zwei Rückfragen (`input_required`) mit je einer Antwort:
  - Task 5, Schritt 4.4 (Zustellung von C1)
  - Task 7, Schritt 5.2 (der geschlossene Reviewer)
- `agent_blocked` kam nicht vor. Ein `no_reply` gab es: Das `--await` mit Klingel in Task 7 lief
  nach 29 min ab, während der Auftrag noch auf `working` stand. Danach wurde ohne Klingel weiter
  gewartet.
- Der Controller hat nur in `orch` getippt: die Anweisungen C1 bis C4 und eine vom Supervisor
  freigegebene Korrektur.

### Messwerte der Anbieterwahl

| Zeitpunkt | Verbrauch (USD) | Δ zum Ausgangswert |
|---|---|---|
| Ausgangswert (Epoch 1789978013) | 5,1845 | – |
| Halt 1 | 5,3352 | +0,15 |
| Mitte Phase 1 | 5,7507 | +0,57 |
| Halt 2 | 6,3928 | +1,21 |
| Schluss (Epoch 1789989349) | 6,8840 | +1,70 |

- **Spitzenreiter:** Zwischen Ausgangswert, Halt 1, Halt 1 nach `apply`, Halt 2 und der Schlussliste
  wechselte keiner. orchestrator, reviewer und llm lagen bei morph, der plan-reviewer bei
  `openai/flex`. `load_log` zeigt keinen neuen `top_tag`, es gab also kein Neuladen und kein
  `reloaded`.
- **`request_obs`**, vorhergesagte Kosten: 1,51 USD. Davon entfallen 0,98 auf
  `reviewer-plan-todo` (132 Anfragen), 0,42 auf die drei `reviewer-feat-*` (75 Anfragen), 0,07 auf
  den plan-reviewer (12) und 0,04 auf llm (19). Der Rest von etwa 0,19 USD ist unbeobachtet, sehr
  wahrscheinlich `orch` (siehe C-5). `hooks.bind` hat für jeden `reviewer-feat-*` Zeilen erzeugt.
- **Schlussliste:**
  - reviewer und llm auf morph: `tps_own` 51,2 bei `n_tps` 184, `n_cost` 19, `fallback_share` 0,26.
    Warnungen `tps_drift` 2,438 und `fallback_share` 0,2632.
  - orchestrator auf morph: `tps_own` 4,79, `n_tps` 7.
  - plan-reviewer auf `openai/flex`: Status −5, `tps_own` 156, `n_tps` 10.

### Warnungen von `workspace check`

- Probe (Task 3): keine.
- lh-controller, am Schluss erneut lesend erhoben:
  - Für builder, plan-writer, plan-reviewer und reviewer fehlen jeweils `kind` und `model`.
  - `controller.md lacks ['ORCHESTRATOR = orch']` (siehe C-1). Diese Warnung war erwartet.
- lean-herdr, am Schluss per `uv run` aus dem Checkout erhoben:
  - Es läuft nicht der installierte Snapshot, sondern eine editierbare Installation, und der
    Checkout überdeckt den Snapshot im `sys.path`.
  - herdr verlinkt `lean.herdr` auf das Plugin der uv-Tool-Installation.
  - Die worktrunk-Projekt-Hooks sind nicht freigegeben.
  - Für vier Rollen fehlen `kind` und `model`.
  - Nicht committet: `.claude/skills/lmd-writing-plans/SKILL.md` und
    `.claude/skills/lmd-rendering-skills/SKILL.md`.
  - Die Warnungen aus Task 1 selbst sind mit den frühen Befunden aus ctx_session verloren gegangen
    (siehe T-8).

## Befunde

Jeder Befund trägt eine Kennung, eine Kategorie des Plans, den Ort im Lauf und einen Vorschlag für
die Zeit nach dem Lauf. „Ungeprüft“ heißt: Die Ursache ist eine Vermutung, beobachtet ist der
Befund selbst.

### lean-herdr-Code

**C-1 · `workspace check` verlangt fest `ORCHESTRATOR = orch`** (Task 2, Schritt 8)
`WORKER_SENTENCES` in `checkcmd.py:80-84` verlangt diesen Satz. Eine Rolle, die einem anderen
Absender vertraut (`ORCHESTRATOR = supervisor`, gesendet mit `--from`), bekommt deshalb immer eine
Warnung, obwohl `--from` ein dokumentierter Weg ist (README, Bootstrap).
*Vorschlag:* den erwarteten Absender aus der Rolle lesen, statt ihn festzuschreiben.

**C-2 · Die Agenten des Laufs verteilen sich über viele Workspaces, und die Panes werden unlesbar schmal** (Task 2 bis Task 9)
Der Operator erwartete einen Workspace für den ganzen Lauf, mit Panes neben- und untereinander.
Tatsächlich gab es:
- w2 „lh-controller“: eine leere Shell im Haupt-Checkout, entstanden beim Dispatch in Task 2 und
  nie benutzt.
- w3 „run-fastapi“: der Controller, eine leere Shell und im zweiten Tab der Zed-Daemon.
- w4 „lh-fastapi“: `orch` und eine leere Shell aus `workspace up`, später auch der Abschluss-Reviewer.
- w5 „plan/todo“ in Phase 1, dazu w6, w7 und w8 für die Feature-Branches in Phase 2.

`dispatch.py:294-309` gibt jedem Worktree einen eigenen Workspace (`ensure_worktree` →
`_open_workspace`, `worktree.py:206-239`), und jeder Workspace bekommt eine zusätzliche leere
Shell. Wer w2 öffnet, ist ungeprüft.

In w5 standen zuletzt fünf Panes nebeneinander (Shell, plan-writer, plan-reviewer, builder,
reviewer). Jeder Pane war nur wenige Spalten breit, und das opencode-TUI des Reviewers brach jedes
Wort um. Das war für den Operator nicht lesbar, und für `herdr agent read --source visible` auch
nicht. Agenten fertiger Schritte behalten ihren Pane bis zum Teardown.
*Vorschlag:*
- ein Layout-Modus, der alle Agenten eines Laufs als Splits in einen Workspace legt, etwa den von
  `orch`, mit dem Worktree als Arbeitsverzeichnis pro Pane;
- die Split-Richtung nach der Pane-Geometrie wählen: breit → rechts, schmal → unten;
- Panes fertiger Rollen schließen oder wiederverwenden.

**C-3 · `await_task` bemerkt einen verschwundenen Worker nicht** (Task 7, Schritt 5.2)
Der Operator hat beim Kopieren versehentlich den Pane von `reviewer-plan-todo` geschlossen (w5:p5,
Review von Task 1, Auftrag `o-mub0n3qt-933dd18e`). `await_task` (`dispatch.py:560-646`) prüft
nie, ob der adressierte Worker noch in `herdr agent list` steht. Der Auftrag bleibt auf `working`,
und das Warten läuft bis zur Frist und endet dann mit `no_reply`. Wiederherstellen ließ er sich
trotzdem: `dispatch` baut einen Worker gleichen Namens, und `report next` gibt ihm den offenen
Auftrag.
*Vorschlag:* `agent_gone` sofort melden, sobald `order.to_agent` aus der Liste fällt.

**C-4 · Ein geschlossener opencode-Worker hat seinen Auftrag trotzdem beendet** (Task 7)
Der Pane war zwischen etwa 09:03Z und 09:06Z geschlossen worden, und der Agent fehlte in der Liste.
Trotzdem wurde der Review um 09:13:18Z mit dem Akteur `reviewer-plan-todo` abgeschlossen.
`orch` baute danach einen zweiten Reviewer (w5:p6) für einen bereits fertigen Auftrag. Das war
überflüssig, aber harmlos.

*Ungeprüft:* lean-herdr startet pro Pane einen `opencode serve` vor dem TUI. Das Schließen des
Panes beendet das TUI, aber nicht den Server, und dessen Session läuft weiter bis `report done`.
`ps` und `pgrep` sind gesperrt, und nach `herdr workspace close w5` war der Prozess verschwunden.

*Risiko:* Server ohne Pane verbrauchen weiter Tokens, und niemand sieht sie.
*Vorschlag:* die Lebensdauer des Servers an den Pane binden. Dispatch und Teardown beenden Server,
deren Pane fehlt.

**C-5 · Der Kostenspeicher ist unvollständig** (Task 8 und Task 11)
1. `request_obs` enthält im ganzen Lauf keine Zeile für `orch`. Vermutlich wird seine Session nie
   gebunden: `hooks.bind` läuft im `finally` von `await_task` für dispatchte opencode-Worker
   (`dispatch.py:647-654`), `orch` startet aber über `workspace up`.
2. `actual_cost` ist bei jeder Zeile eines opencode-Workers `None`. Nur `llm:z-ai/glm-5.3` hat den
   Wert.
3. `activity_day` hat für den Tag keine Zeile.

Die Kosten pro Rolle lassen sich deshalb nicht aus dem Speicher ablesen: 1,51 USD sind
vorhergesagt, 1,70 USD wurden tatsächlich verbraucht.

**C-6 · `providers apply` meldet `written` ohne Wechsel und `unchanged` ohne Preis-Update** (Task 6, Halt 1)
`check` meldete für orchestrator und llm `would_switch=false`, `apply` schrieb trotzdem `written`.
Danach gilt `predicted_price = price_now`, es wurde also nur der Preis aktualisiert. Beim
plan-reviewer (`unchanged`) blieb der alte Preis 0,419 stehen, obwohl 0,323 galt. Aus `written`
lässt sich ein Anbieterwechsel nicht von einer reinen Preis-Aktualisierung unterscheiden.

**C-7 · Lücken in Abdeckung und Beobachtung** (Task 9)
- Der Weg `implement-plus` / `builder-plus` (F14) lief nie: In 15 Task- und Branch-Reviews gab es
  keine einzige Ablehnung. Der Plan erzwingt keine, deshalb bleibt F14 ungetestet.
- Aufträge für einzelne Tasks tragen im `created`-Payload weder `step` noch `plan_task`. Das Rezept
  `orders` gibt für sie `- -` aus.
- Der Marker „`hooks.bind` at their end“ ist im Auftragsprotokoll nirgends zu sehen. Dass es
  gewirkt hat, zeigen nur die Zeilen in `request_obs`.

### Anbieterwahl

**P-1 · Das Ranking wählt nach Preis, und der Orchestrator ist langsam** (Task 4 und Task 11)
- orchestrator: Spitzenreiter morph mit 7 tok/s laut OpenRouter und **4,8 tok/s gemessen**. Die
  Fußzeile von opencode zeigte 6,0 bis 7,7 tok/s. `deepinfra/fp8` wäre 11 % teurer bei
  44 bis 51 tok/s, `novita/fp8` und `together` liegen bei 130 bis 147 tok/s. Jeder Denkschritt von
  `orch` dauerte deshalb 15 s bis 2,5 min.
- plan-reviewer: Spitzenreiter `openai/flex` mit Status −5 und 73 % Uptime in 30 Minuten zu
  Laufbeginn, obwohl `openai` bei Status 0 und 100 % stand.
- `n_tps` ist fast überall 0, weil eigene Messungen nur für tatsächlich benutzte Endpunkte
  entstehen. Alle anderen werden allein nach den OpenRouter-Zahlen eingeordnet.

Der Operator weist darauf hin: Die Anbieterwahl war als komplexere Suche mit tok/s-Vergleichen
gebaut (`docs/specs/2026-09-15-lean-herdr-anbieterwahl-design.md`).
*Vorschlag:* das Ranking im Detail prüfen:
- wie `n_tps`, `tps_own`, `tps_openrouter` und `throughput` in die Bewertung eingehen;
- wie ein Endpunkt mit Status −5 führen kann;
- ob der Orchestrator eine Mindestgeschwindigkeit bekommt.

**P-2 · Die Task-Reviews dauern lange, die Ursache ist offen** (Task 7)
- Phase 1: Die Reviews auf glm-5.3 dauerten 5,5 bis 19 min, die Builds 40 bis 70 s. Für sechs
  Tasks kamen rund 75 min Review gegen rund 6 min Build zusammen.
- *Korrektur:* Bei Halt 2 hatte der Supervisor das dem langsamen Endpunkt zugeschrieben. Das ist
  falsch, morph lief für den Reviewer gemessen mit 51 tok/s (P-3).
- *Ungeprüft:* Wahrscheinlicher ist die Zahl der Züge. `reviewer-plan-todo` stellte 132 Anfragen
  für 6 Reviews, rund 22 pro Review, darunter abgelehnte Shell-Befehle (R-2).
- In Phase 2 brauchten die Reviews 17 bis 29 Anfragen und 2,5 bis 5 min.

**P-3 · Die Warnungen wirken nicht auf das Ranking** (Task 8 und Task 11)
- *Korrektur* zur Deutung bei Halt 2: `tps_drift` ist `tps_own / throughput_p50`
  (`observe.py:657-661`). Der Wert 2,438 bedeutet, dass morph 2,4-mal **schneller** lief, als
  OpenRouter angibt, und nicht 2,6 tok/s.
- Bestehen bleibt: `fallback_share` morph 0,26 bis 0,31. Etwa ein Viertel der Reviewer-Anfragen
  lief über einen anderen Anbieter.
- Warnungen ändern das Ranking bewusst nicht (`observe.py:628`, D23), und `would_switch` bleibt
  `false`.

*Vorschlag:* prüfen, ob ein hoher `fallback_share` oder ein Status < 0 das Ranking beeinflussen
soll.

**P-4 · Der Controller läuft auch für mechanische Tasks auf Opus** (Task 3)
Das Modell hängt an der Rolle, nicht am Auftrag. Spec F9 und Schritt 0b.2 setzen
`[roles.controller] model = "opus"`, und jeder Auftrag trifft denselben Agenten (`/clear`, gleiches
Modell). Deshalb liefen auch `uv init`, `git init`, `workspace init`, Config-Einträge, `cp` und
Commits auf dem größten Modell.
*Vorschlag:*
- eine günstigere Setup-Rolle auf sonnet oder haiku, und Opus nur für die beobachtenden Tasks
  5, 7, 9 und 10;
- oder der Supervisor übernimmt reine Setup-Schritte selbst;
- oder `dispatch order` bekommt eine Option für das Modell pro Auftrag.

### Rollen-Prompts und Briefs

**R-1 · Der Controller repariert selbst, statt nachzufragen** (Task 3 Schritt 1.3, Task 5 Schritt 4.5, Tasks 7 und 9)
- Task 3 ging bewusst ohne Supervisor-Hinweis raus, um den Weg `report ask` → `dispatch answer` zu
  testen. Der Controller schrieb die `.gitignore`-Zeilen aber selbst per ctx_patch und führte das
  nur unter „Notes“, mit „Findings: none“. Der Vorspann von Task 3 („Files there: native Read,
  Write and Edit“) erlaubt das auch.
- Das Rezept `watch` hat er in Task 5, 7 und 9 jedes Mal selbst umgebaut (Skriptdatei statt
  `$(snap)`), ohne nachzufragen.
- Der Rückfrageweg wurde deshalb erst in Task 5, Schritt 4.4 getestet.

*Vorschlag:* In `on_miss` und `controller.md` festhalten, dass ein Schritt, der sich nicht wie
geschrieben ausführen lässt, ein Befund ist und ein OK braucht. Oder der Brief erlaubt
Datei-Werkzeuge nicht mehr pauschal.

**R-2 · Die opencode-Reviewer können die Done-Bar nicht ausführen und greifen zu gesperrten Befehlen** (Tasks 7 und 9)
- Die Shell-Allowlist der opencode-Reviewer deckt nur git, lean-herdr und wt ab. `uv run pytest`,
  `ruff` und `ty` wurden abgelehnt.
- Die Task-Reviews aus beiden Phasen waren deshalb rein statisch, wie die Reviewer selbst
  schrieben. Nur der final-reviewer auf Claude führte die Done-Bar aus.
- Der Operator beobachtete außerdem, dass der glm-Reviewer immer wieder `ls`, `ls -la` und
  git-Formen versucht, die die Policy ablehnt.

*Vorschlag:*
- im lean-ctx-Policy-Plugin für opencode die Done-Bar-Befehle für die Reviewer-Rollen freigeben:
  `uv run pytest -q`, `uv run ruff check`, `uv run ruff format --check`, `uv run ty check`;
- in `roles/reviewer.md` und `roles/plan-reviewer.md` die ctx_*-Ersatzbefehle nennen: `ls` →
  `ctx_tree`, `cat` → `ctx_read`, `grep` → `ctx_search`.

**R-3 · Die Worker schreiben Deutsch** (Tasks 7, 9 und 10)
Deutsch schrieben:
- die Builder-Abschlüsse der Tasks 1, 4 und 5 sowie der Builder in Phase 2;
- die Reviews von Task 1 sowie von stats und search;
- beide Final-Reviews vollständig.

Englisch waren nur einige Reviews und `orch` selbst, obwohl jedes Artefakt des Laufs englisch sein
soll. Vermutlich erreicht die deutsche Spracheinstellung des Operators die Worker, weil Rollen und
Briefs die Sprache nicht festlegen.
*Vorschlag:* in `roles/*.md` und in den Briefs festlegen, dass jede Antwort auf einen Auftrag,
jeder Commit und jedes Urteil englisch sind.

### Werkzeuge

**T-1 · ctx_shell verweigert Umleitungen in Projektdateien** (Task 2 Schritt 6, Task 3 Schritt 1.3; lean-ctx)
`printf … >> .gitignore` lässt sich nicht wie im Plan ausführen. Supervisor und Controller haben
beide ctx_patch benutzt.
*Vorschlag:* die Plan-Schritte auf ctx_patch oder einen Python-Einzeiler umstellen.

**T-2 · Natives Edit scheitert unter lean-ctx, viele Grundbefehle sind gesperrt** (Tasks 3, 5 und 11; claude, lean-ctx)
- Natives Read liefert unter lean-ctx nur eine Zusammenfassung. Deshalb besteht natives Edit die
  Read-before-Write-Prüfung nicht, und die Anweisung „native Read, Write and Edit“ im Plan läuft ins
  Leere.
- Gesperrt sind unter anderem `cat`, `cmp`, `head`, `paste`, `pgrep`, `ps` und Pipes in einen
  nackten Interpreter (`| python3`).
- Byte-Vergleiche und Prozesslisten brauchen deshalb ctx_read oder Python-Einzeiler.

**T-3 · Die Befehlsersetzung `$(…)` ist überall gesperrt, auch im Monitor** (Tasks 5, 7 und 9; lean-ctx)
Der Strict Mode lehnt `$(snap)` ab („Command substitution with non-allowlisted command“, Exit 126).
Das gilt für ctx_shell und genauso für den Monitor von Claude Code, der über den lean-ctx-Hook
läuft. In Task 9 scheiterte die Schleife zusätzlich daran, dass `bash` nicht auf der Allowlist
steht. Weder das Rezept `watch` noch die Schleife „Warten ohne Klingel“ des Supervisors (`$(st)`)
lässt sich wie geschrieben ausführen. Beide Seiten sind auf Python-Skripte im Scratchpad
ausgewichen.
*Vorschlag:* `snap` und `st` als Skriptdateien ausliefern.

**T-4 · Das Rezept `say` liest den falschen Ausschnitt** (Task 5 Schritt 4.4; herdr)
`herdr agent read orch --source recent --lines 40` zeigte nur Leerzeilen und die Fußzeile von
opencode, weil opencode die Eingabe oben auf seinem Bildschirm zeichnet. `--source visible` zeigt
sie wörtlich. `recent-unwrapped` wird abgelehnt, solange der Agent arbeitet (`agent_not_idle`).
Das war das einzige verfehlte Expected des Laufs. Der Operator hat C1 per OK als zugestellt
gewertet.

In den späteren Tasks zeigte `--source recent` die Anweisung wieder.
*Vorschlag:* das Rezept `say` liest einen opencode-Pane mit `--source visible`.

**T-5 · Das Shell-Werkzeug von opencode bricht Befehle nach 120 s ab** (Task 5 Schritt 4.5; opencode)
`orch`s erstes `dispatch --await … --timeout-ms 1800000` endete mit „Command exceeded timeout of
120000 ms“, und `orch` startete das Warten neu. Danach trat das nicht mehr auf. Selbst ein
19-minütiges Warten lief in einem einzigen Aufruf durch. Warum, ist ungeprüft.
*Vorschlag:* das Timeout des Bash-Werkzeugs im Template `opencode.jsonc` festlegen.

**T-6 · Commit-Nachrichten weichen vom Plan ab** (Tasks 7 und 9; wt)
- `cde428b` heißt „Changes to src/todo/api.py, src/todo/models.py, tests/test_todos_create.py“.
  Der Plan (`todo.lmd.md:434`) will „feat: todo model with create and read endpoints“.
- Der Search-Commit hat den Scope `feat(api)` statt `feat(search)`.
- Die Builder committen über `wt step commit`, und dessen Generator ersetzt die Nachricht des
  Plans. Beide Final-Reviews nennen `cde428b`.

**T-7 · Plan-Notiz: `grep -x` auf `opencode models` ist zu streng** (Task 1)
Die drei Modelle sind vorhanden, aber der exakte Zeilenvergleich schlägt fehl.

**T-8 · ctx_session verdrängt Befunde** (ganzer Lauf; lean-ctx)
ctx_session hält höchstens 20 Befunde. lean-ctx schreibt außerdem automatisch gelesene Dateien und
Suchen („Read dispatch.py (1126L)“) in dieselbe Liste. Dadurch sind folgende Befunde aus der
Session-Datei verschwunden:
- die aus Batch 1;
- die aus Task 3 und Task 4;
- der aus Task 5, Schritt 4.4.

Die Planregel „Befunde leben in ctx_session“ (F10) trägt einen Lauf dieser Größe nicht.
*Vorschlag:* ein eigener Befund-Speicher (ctx_knowledge oder eine Datei), oder die automatisch
erfassten Lesungen gehören nicht in `findings`.

## Eingriffe und Entscheidungen

- **Task 3:** Der Operator schickte den Auftrag bewusst ohne Supervisor-Hinweis, um den
  Rückfrageweg zu testen (R-1).
- **08:24Z:** Der Operator ließ den Zed-Sync pausieren, über die Toggle-Aktion des Plugins
  `artisann.zed-herdr` (`{"ok":true,"enabled":false}`). Das Plugin bleibt installiert, und der
  Daemon-Pane w3:p3 läuft pausiert weiter. Der Lauf war davon nicht betroffen.
- **Task 5, 08:23Z:** Der Operator gab sein OK, C1 als zugestellt zu werten (T-4).
- **Halt 1:** Der Operator entschied, weiterzumachen.
- **09:06Z:** Der Operator schloss versehentlich den Reviewer-Pane und tippte eine Zeile in `orch`,
  die den falschen Agenten nannte (C-3, C-4). Der Supervisor gab danach genau eine Korrektur in
  `orch` frei, die um 09:08:32Z gesendet wurde. `orch` hat den Reviewer daraufhin neu gebaut.
- **09:08Z:** Der Operator übergab den Rest des Laufs per `/goal` dem Supervisor. Seitdem
  entschied der Supervisor über Halt 2 und die Rückfragen.
- **Halt 2:** Der Supervisor gab das Go für Phase 2. Begründung: Phase 1 lief sauber, 1,21 USD
  waren verbraucht, und es gab keine offene Eskalation.
- **Eigene Fehler des Supervisors:**
  - Er deutete `tps_drift` bei Halt 2 falsch (korrigiert in P-2 und P-3).
  - Seine erste Überwachungsschleife mit `$(snap)` scheiterte an T-3.
  - Sein Warte-Skript kehrte einmal zu früh zurück, weil ein Auftrag noch auf `created` stand.

## Offen für den Operator

Nach Plan wird nichts geschlossen oder entfernt, der Teardown ist Sache des Operators. Offen sind:
- Die Probe `~/Scripts/lh-fastapi` auf `main` (`53553ef`).
- `~/Scripts/lh-controller` mit dem Worktree `run-fastapi`.
- Die Workspaces w1 bis w4. In w4 laufen noch `orch` (`done`) und `final-reviewer` (`done`), in w3
  der Controller (`done`).
- Der Zed-Sync ist pausiert. `prefix+shift+z` schaltet ihn wieder ein.
