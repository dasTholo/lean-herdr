# lean-herdr: Befunde des FastAPI-Laufs, Teil B — Anbieterwahl, Kostenspeicher, mimo — Design v1.1

**Datum:** 2026-09-24 · **Status:** abgestimmt, nicht gebaut
**v1.1:** nach dem Spec-Review.
- Der weiche Filter prüft nur die Uptime, nicht mehr den Status (B5).
- Bei `w > 0` wird über eine Score-Hysterese gewechselt (B4).
- Der Judge wird gemessen (M3).
- Festgelegt sind außerdem: `bound` bei claude, `repriced` bei einem alten Preis von 0 und der
  Umfang der Tests (§8).
**Zweck:** Die Befunde des FastAPI-Laufs beheben, die in der Anbieterwahl liegen:
- Das Ranking wählt allein nach Preis. Dadurch führten ein Orchestrator-Endpunkt mit 4,8 tok/s und ein
  Endpunkt mit Status −5 (P-1).
- Die Warnungen wirken nicht auf das Ranking (P-3).
- `orch` fehlt im Kostenspeicher (C-5).
- `providers apply` meldet nicht, was es getan hat (C-6).
- Dazu der abgestimmte Wechsel von glm-5.3 und deepseek-v4.1-flash auf die mimo-Modelle.
**Refs:**
- `docs/runs/2026-09-21-lean-herdr-fastapi-run-befunde.md` (Befund-IDs)
- `2026-09-24-lean-herdr-lauf-befunde-c-design.md` (§0: Aufteilung A/B/C, Modellwahl; §7: `bound`)
- `2026-09-15-lean-herdr-anbieterwahl-design.md` (§6.3 Ranking, §6.4 Wechsel, D16, D21–D24)
**Berührt:**
- `providers/rank.py`, `providers/cli.py`, `settings.py`, `workspace.py`, `llm.py`, `opencode.py`
  (Docstring)
- `templates/config.toml`, `README.md`
- Tests
- `2026-09-15-lean-herdr-anbieterwahl-design.md` (wird fortgeschrieben, §8)

---

## 0. Einordnung

Teil B aus §0 der C-Spec. Die Reihenfolge war C → B → A, und C ist umgesetzt. Die Modellwahl stand schon
am 2026-09-24 fest (C-Spec §0):
- `llm.py` → `xiaomi/mimo-v2.6-flash`;
- Orchestrator und Task-Reviewer → `xiaomi/mimo-v2.6-pro`.

## 1. Entscheidungen

| # | Entscheidung |
|---|---|
| B1 | Das Ranking sortiert nach `score = effective_price / tps^w` statt nach `effective_price`. `w = 0` ergibt die heutige Sortierung bitgenau (B5 und B7 ändern das Verhalten unabhängig von `w`). |
| B2 | `w` kommt aus einem neuen Schlüssel `[providers].speed_weight`, einer Tabelle von Consumer-Schlüssel → Gewicht. Eingebaut sind `orchestrator = 1.0`, `default = 0.5`, `llm = 0.0`. Einträge des Nutzers ersetzen einzelne Werte. |
| B3 | Fehlt einem Kandidaten der tps-Wert, zählt der niedrigste bekannte tps-Wert unter den Kandidaten. Hat keiner einen, gilt `w = 0`. |
| B4 | Bei `w > 0` wechselt `should_switch`, sobald `score_neu ≤ (1 − switch_tolerance) · score_aktuell` gilt (Score-Hysterese, ohne Schutzbedingungen für tps und Latenz). Bei `w = 0` gilt die heutige Regel unverändert. |
| B5 | Weicher Gesundheitsfilter: Ein Kandidat mit einer Uptime unter 95 % fällt als `degraded` heraus, solange ein gesunder Kandidat übrig bleibt. Die Schwelle 95 ist fest eingebaut. Der Status bleibt reiner Tie-Break. |
| B6 | `fallback_share` und `tps_drift` bleiben reine Warnungen (D23 bestätigt). |
| B7 | `rank.refresh` meldet `switched`, `reordered`, `repriced` oder `unchanged`. `written` entfällt. `repriced` schreibt `predicted_price` und `mix_json` ab einer Abweichung von 1 %. |
| B8 | `start_orchestrator` bindet `orch` nach dem Start und im Zweig `already_running`. Das Ergebnis trägt `bound`. |
| B9 | Bei opencode-Workern bleibt `actual_cost` leer, und das README sagt das. Kein Abruf über `/generation`. |
| B10 | `llm.DEFAULT_MODEL` wird `xiaomi/mimo-v2.6-flash`, für den Commit-Generator und, falls M3 es trägt, auch für den Judge. Das Template schlägt `openrouter/xiaomi/mimo-v2.6-pro` für orchestrator und reviewer vor, auskommentiert. Kein eingebauter Rollen-Default. |
| B11 | Vier Annahmen werden gemessen, bevor Code entsteht (§7). Fällt eine anders aus, wird ihr Punkt angepasst. |

## 2. P-1 · Geschwindigkeit im Score (B1–B4)

**Heute.**
- `rank.rank` sortiert die Kandidaten, die alle Filter bestehen, nach `(effective_price, -status, tag)`
  (`rank.py:353-356`).
- Durchsatz wirkt nur als harte Schwelle `min_throughput_p50` (`rank.py:256-257`), Standard 0 = aus.
- Der erste Schreibvorgang nimmt immer den billigsten Kandidaten, egal wie langsam er ist
  (`should_switch`, `rank.py:370-404`).
- Im Lauf führte beim Orchestrator morph mit 4,8 tok/s gemessen, obwohl `deepinfra/fp8` bei 11 %
  Aufpreis 44 bis 51 tok/s lieferte.

**Neu, Score.**
- `tps` eines Kandidaten ist `Candidate.throughput`, also `observe.effective_throughput`: die eigene
  Messung ab `n_tps >= min_samples`, sonst der p50 von OpenRouter.
- Reihenfolge in `rank.rank`: (1) alle Kandidaten bauen, mit den harten Filtern (`_excluded`); (2) der
  weiche Filter aus §3 setzt `degraded`; (3) `score` für die übrigen; (4) sortieren.
- `score = effective_price / tps^w`.
  - Für das Minimum aus B3 zählen nur Kandidaten, die nach Schritt 2 noch ohne `excluded` sind.
  - Ein `tps <= 0` gilt wie ein fehlender Wert.
- Sortierung: `(score, -status, tag)`. Ein fehlender Status steht wie heute hinten.
- `Candidate` bekommt das Feld `score`. `effective_price` und `predicted_price` bleiben Preise.
- `providers list` zeigt `score` pro Endpunkt und `speed_weight` pro Consumer.

**Neu, Gewicht (B2).**

```toml
[providers]
speed_weight = { orchestrator = 1.0, default = 0.5, llm = 0.0 }
```

- Auflösung für einen Consumer:
  1. sein Rollenname;
  2. `llm` für jeden Consumer `llm:<slug>`;
  3. `default`.
- Die eingebaute Tabelle ist die oben gezeigte. Die Tabelle des Nutzers wird darübergelegt:
  `speed_weight = { reviewer = 1.0 }` ändert nur den Reviewer.
- Speicherung: `ProvidersSettings.speed_weight` ist ein nach Schlüssel sortiertes `tuple[tuple[str,
  float], ...]`, wie `quantizations` unveränderlich (`settings.py:543-546`).
  - Die eingebaute Tabelle wird beim Parsen hineingemischt.
  - Ein Config ohne Schlüssel und `ProvidersSettings()` sind damit gleich. Tests, die mit
    `ProvidersSettings()` vergleichen, bleiben gültig.
  - `rank.speed_weight(consumer, cfg) -> float` löst auf.
- Validierung in `settings.providers_settings`:
  - Die Tabelle muss eine Tabelle sein.
  - Jeder Schlüssel ist `default`, `llm` oder ein Rollenname (`[a-z][a-z0-9_-]*`).
  - Jeder Wert ist eine Zahl ≥ 0 und kein bool.
  - Verstöße sind ein `SettingsError`, wie bei jedem anderen Schlüssel.
- `default` und `llm` sind damit als Rollennamen für die Gewichtung reserviert. Das README nennt das.
- Begründung der Defaults:
  - `orchestrator`: Jeder Denkschritt blockiert den ganzen Lauf.
  - Worker, `default`: Geschwindigkeit zählt, der Preis aber auch.
  - `llm`: Commit-Nachrichten sind kurz, der Preis entscheidet.

**Neu, Wechsel (B4).** `should_switch(target, ranking, cfg)` bekommt `w` über den Consumer der Zeile.
Unverändert bleibt:
- Ohne Zeile wird geschrieben.
- Ist die Spitze ausgeschlossen oder weg, wird gewechselt. Das schließt `degraded` aus §3 ein.

Die Vergleichsregel hängt von `w` ab:

| `w` | Wechsel, wenn |
|---|---|
| `= 0` | heutige Regel: billiger UND tps ≥ (1−t)·aktuell UND Latenz ≤ (1+t)·aktuell; ein fehlender Messwert gilt als erfüllt |
| `> 0` | `score_neu ≤ (1 − t) · score_aktuell` |

- `t` ist `switch_tolerance` (0.25). Bei `w > 0` bedeutet es: Der neue Kandidat muss um mindestens 25 %
  besser sein. Das verhindert ein Hin- und Herspringen, wenn sich die Messwerte leicht bewegen.
- Bei `w > 0` steckt tps schon im Score. Die Latenz bis zum ersten Token zählt nicht mehr. Sonst könnte
  ein Projekt mit gespeicherter Spitze nie auf einen Endpunkt wechseln, der schneller ist, aber später
  antwortet. Genau das verlangt P-1.
- Im Lauf lag der Orchestrator bei morph mit 4,8 tok/s. `deepinfra/fp8` hatte 1,11-fachen Preis und
  47 tok/s. Mit `w = 1` ist sein Score rund 0,11-mal so groß, also wird gewechselt.
- Der erste Schreibvorgang nimmt den besten Score.
- Der Kommentar zu `switch_tolerance` im Template und im README nennt beide Bedeutungen.

**Tests** (`tests/providers/test_rank.py`, `test_refresh.py`, `tests/test_settings.py`):
- `w = 0` ergibt dieselbe Reihenfolge wie heute.
- Mit `w = 1` führt der schnellere von zwei Kandidaten, obwohl er etwas teurer ist.
- Ein fehlender tps-Wert zählt als Minimum. Fehlt er überall, zählt allein der Preis.
- Die Auflösung nach Rolle, `llm` und `default`.
- Die Validierung: bool, negative Zahl, keine Tabelle, ungültiger Schlüssel.
- `should_switch` bei `w > 0`:
  - 30 % besser → Wechsel;
  - 10 % besser → kein Wechsel;
  - besserer Score bei höherer Latenz → Wechsel.
- `should_switch` bei `w = 0`: die bestehenden Tests unverändert.

## 3. P-1 und P-3 · Gesundheit (B5, B6)

**Heute.**
- Der Status entscheidet nur bei exakt gleichem Preis.
- Die Uptime wird nur gefiltert, wenn `min_uptime > 0` gesetzt ist (Standard 0, `settings.py:568`).
- Im Lauf führte beim Plan-Reviewer `openai/flex` mit Status −5 und 73 % Uptime.

**Neu (B5).**
- Nach den harten Filtern (`_excluded`) gilt ein Kandidat als *degraded*, wenn der kleinere der
  vorhandenen Werte von `uptime_30m` und `uptime_1d` unter `HEALTHY_UPTIME` = 95.0 (Prozent) liegt.
  Fehlen beide Werte, ist der Kandidat nicht degraded.
- Der Status zählt hier nicht. Seine Bedeutung ist undokumentiert (Anbieterwahl-Spec §2.1, offen), und
  er bleibt reiner Tie-Break. So bleibt `deepinfra/fp8` bei mimo (Status −2, gleicher Preis) im
  Ranking. `openai/flex` aus dem Lauf fällt trotzdem heraus, und zwar über seine 73 % Uptime.
- Bleibt mindestens ein nicht degradierter Kandidat übrig, bekommen die degradierten
  `excluded = "degraded"`. Sonst bleiben alle im Ranking.
- Der weiche Filter führt also nie zu `no_candidate`.
- Ein Spitzenreiter, der degraded wird, ist „excluded“. `should_switch` wechselt dann wie heute bei jeder
  ausgeschlossenen Spitze.
- `min_uptime` bleibt ein harter, expliziter Filter mit Standard 0.
- Die Order an OpenRouter enthält nur die Kandidaten, die bestehen. `allow_fallbacks: true` bleibt, also
  kann OpenRouter degradierte Endpunkte weiter als Fallback nutzen.
  - Einschränkung: Mit `max_price_factor > 0` berechnet `_provider` `max_price` nur aus den Kandidaten,
    die bestehen. Ein teurerer, degradierter Fallback kann dann über der Grenze liegen. Das ist
    hingenommen, denn `max_price_factor` ist standardmäßig aus.

**P-3 (B6).**
- `fallback_share`, `tps_drift`, `cost_drift` und `discount_ended` bleiben Warnungen in `list` und
  `check` (D23).
- Der Aufpreis durch Fallbacks wirkt bereits über `cost_factor` (D22).
- Ein Endpunkt, der zu oft ausweicht, zeigt das meist auch an seiner Uptime. Das deckt B5 ab.

**Tests:**
- 73 % Uptime neben 99 % → `degraded`.
- Status −5 bei 99 % Uptime → nicht degraded, nur hinten beim Tie-Break.
- Nur degradierte Kandidaten → alle bleiben drin, kein `no_candidate`.
- Eine fehlende Uptime → gesund.
- Eine degradierte Spitze → `switched`.

## 4. C-6 · `apply` und `refresh` melden, was passiert ist (B7)

**Heute.**
- `rank.refresh` (`rank.py:432-519`) gibt `written` zurück, bei einem Wechsel ebenso wie bei einer
  neuen Reihenfolge.
- Es gibt `unchanged` zurück, bevor irgendetwas geschrieben wird (`rank.py:493-494`), und lässt damit
  `predicted_price` und `mix_json` veraltet stehen.
- Im Lauf blieb beim Plan-Reviewer so 0,419 stehen, obwohl 0,323 galt.

**Neu.** Der Grund wird in dieser Reihenfolge bestimmt:

| reason | Wann | Schreibt |
|---|---|---|
| `switched` | keine Zeile vorhanden, oder `should_switch` | Zeile, `<role>.json`; bei `llm:` die `load_log`-Zeile (wie heute) |
| `reordered` | Spitze gleich, `provider_json` anders | Zeile und `<role>.json`; `written_at` bleibt; bei `llm:` nur die Zeile |
| `repriced` | Spitze und `provider_json` gleich, und `predicted_price` hat sich bewegt (Regel unten) | nur die Zeile (`predicted_price`, `mix_json`); keine Datei, keine `load_log`-Zeile; `written_at` bleibt |
| `unchanged` | sonst | nichts |

- „Bewegt“ heißt: `old` fehlt oder ist 0, und `new != old`; sonst `|new − old| / old ≥ REPRICE_SHARE`
  (0.01). Es wird nie durch 0 geteilt.
- Warum 1 %: Jede neue Session verschiebt den Mix ein wenig. Ohne Schwelle würde fast jeder Dispatch
  mit `auto` die Zeile neu schreiben.
- `providers apply`:
  - liest vor jedem `refresh` die Zielzeile des Consumers;
  - ergänzt jeden Eintrag um `predicted_price` nach dem Refresh;
  - ergänzt bei `switched` `from` (`null` ohne vorherige Zeile) und `to`;
  - setzt `ok = all(reason in {"switched", "reordered", "repriced", "unchanged"})`.
  - Die beiden Lesungen öffnen eigene Verbindungen außerhalb der Transaktion von `refresh`. Das reicht
    für die Anzeige, gleichzeitige Refreshes können einen Zwischenstand zeigen.
- `providers check` zeigt neben `predicted_price` und `price_now` auch `score_target` und
  `score_candidate`, denn `would_switch` richtet sich bei `w > 0` nach dem Score.
- Hooks, Dispatch und `workspace up` reichen den Grund unverändert als `feedback["refresh"]` bzw. in
  `providers_llm` weiter. Dort kommt keine Logik dazu.
- Das kehrt eine bisherige Entscheidung um: `test_a_new_mix_alone_writes_nothing` hält heute fest, dass
  ein neuer Mix allein nichts schreibt. Neu ist das `repriced`, sobald der Preis um mindestens 1 %
  abweicht. §6.4 der Anbieterwahl-Spec wird fortgeschrieben.

**Tests:**
- Etwa 17 Stellen erwarten heute `"written"`: `tests/providers/test_refresh.py` (8), `test_hooks.py`
  (7) und `test_cli.py` (2). Dazu kommt vorgetäuschtes Feedback in `tests/test_dispatch.py:1744,1854`
  und `tests/test_workspace.py:1077-1080`. Jede Stelle bekommt den zutreffenden Grund. Andere
  `written`-Felder in `catalog.py`, `initcmd.py` und `dialogs.py` haben damit nichts zu tun.
- Neu:
  - ein neuer Mix mit ≥ 1 % Abweichung → `repriced`, `<role>.json` unverändert;
  - < 1 % → `unchanged`;
  - `apply` trägt bei einem Wechsel `from` und `to`, bei jedem Grund `predicted_price`.

## 5. C-5 · `orch` im Kostenspeicher (B8, B9)

**Heute.**
- `hooks.bind` läuft nur im `finally` von `await_task` (`dispatch.py:666-676`).
- `workspace up` startet `orch` über `hooks.launch` (`workspace.py:245`), ohne zu binden.
  `opencode.start` schreibt `orch.session` zwar, doch `collect` liest nur gebundene Sessions
  (`observe.py:461-466`).
- Folgen:
  - `orch` fehlt in `request_obs`. Im Lauf waren das etwa 0,19 USD, die keinem Consumer zugeordnet
    waren.
  - Eine ungebundene Session desselben Modells macht einen Tag für `/activity` unsauber
    (`observe.py:529-549`).
- Bei opencode-Zeilen ist `actual_cost` immer `None`, und `activity_day` hat für heute nie eine Zeile.
  Beides ist gewollt: opencode.db speichert keine Generation-ID (Anbieterwahl-Spec D21), und `/activity`
  enthält nur abgeschlossene UTC-Tage.

**Neu (B8).** In `start_orchestrator`, nur für `kind == "opencode"`:
- Nach erfolgreichem `waiter` ruft es `hooks.bind(ORCHESTRATOR_AGENT)` auf.
- Im Zweig `already_running` ruft es dasselbe auf. Damit wird auch ein `orch` gebunden, der vor dem
  Update gestartet wurde. `bind_session` ist ein Upsert.
- Die Ergebnisse mit `ok: True` tragen `bound`, wie in C-Spec §7:
  - `True`: gebunden;
  - `False`: versucht und gescheitert;
  - `None`: nichts zu binden, also ein claude-Orchestrator oder eine fehlende oder leere
    `orch.session`.
- Ergebnisse mit `ok: False` (`no_agent_id`, Startfehler) tragen kein `bound`.
- `bind` wirft nie (D16). `ok` hängt nicht an `bound`.
- Der Tastenweg (`handle_bootstrap`) bindet ebenfalls. `bind` wartet höchstens `store.WRITER_BUSY_MS` =
  2000 ms, und das nur, wenn `collect` gerade schreibt. Das Budget des Tastenwegs beträgt
  `handlers.KEYSTROKE_READY_TIMEOUT_S` = 6 s. Der seltene schlimmste Fall ist hingenommen. Ohne Bind
  bliebe ein per Taste gestarteter `orch` bis zum nächsten `workspace up` unsichtbar.

**Neu (B9).** Das README bekommt im Abschnitt zu `providers` einen Absatz „Where the costs come from“:
- `llm:` liefert echte Kosten pro Anfrage (`usage.cost`).
- opencode-Rollen liefern geschätzte Kosten pro Anfrage aus Token und Preisliste. Die echten Kosten
  gibt es nur als Tagesrechnung über `/activity`.
- `/activity` braucht `OPENROUTER_MANAGEMENT_KEY`, enthält nur abgeschlossene UTC-Tage und wird
  höchstens einmal pro Tag abgerufen.

**Tests** (`tests/test_workspace.py`):
- `up` mit opencode bindet und trägt `bound`.
- `already_running` bindet.
- claude bindet nicht, `bound` ist `None`.
- `no_agent_id` trägt kein `bound`.
- Ein Fehlschlag beim Binden (`False`) lässt `ok` bei `True`.

## 6. Modellwechsel (B10)

- `llm.DEFAULT_MODEL` = `"xiaomi/mimo-v2.6-flash"` (`llm.py:56`). Mitgezogen werden:
  - die übrigen Erwähnungen in `llm.py` (`:49`, `:100`, `:167-168`);
  - der Docstring in `opencode.py:150-151`;
  - der `[llm]`-Kommentar in `templates/config.toml:79`;
  - `README.md:194`.
- `DEFAULT_MODEL` ist zugleich die Untergrenze des Judges (`prereview()`). Die Tabelle in
  `llm.py:152-172` hält für jeden bisherigen Default-Wechsel die Messung des Judges fest: Fehlalarme auf
  einem sauberen Diff bei `PREREVIEW_EFFORT = "low"`. M3 misst das für mimo-flash.
  - Besteht mimo-flash, bekommt die Tabelle eine Zeile für mimo.
  - Besteht es nicht, bekommt der Judge eine eigene Konstante `PREREVIEW_DEFAULT_MODEL =
    "z-ai/glm-5.3"` als Untergrenze. Der Generator wechselt trotzdem, und die Tabelle nennt den Grund.
- `tests/test_workspace.py:390,397` und `tests/test_opencode.py` übergeben glm-5.3 als ausdrückliches
  Modell und nehmen den Default nicht an. Sie bleiben. Die Fixture `tests/providers/fixtures/glm-5.3-2026-09-19.json` und die Tests dazu
  bleiben, weil sie das Falten eines doppelt gelisteten Tags prüfen und nicht den Default.
- `templates/config.toml`: `[roles.orchestrator]` und `[roles.reviewer]` bekommen je eine
  auskommentierte Zeile `# model = "openrouter/xiaomi/mimo-v2.6-pro"` mit Verweis auf das README.
  `plan-reviewer` bleibt `""`. Ohne Config bleibt alles beim Server-Default.
- Das README nennt die Empfehlung samt Stand der Endpunkte vom 2026-09-24 (C-Spec §0).
- Orchestrator und Reviewer auf demselben Modell sind erlaubt: Die Warnung zum geteilten Modell betrifft
  nur einen Reviewer und die Rolle, die er prüft.

## 7. Messungen vor dem Code (B11)

Task 1 des Plans misst vier Annahmen, alle ohne Änderung am Repo:

| # | Annahme | Messung | Fällt sie anders aus |
|---|---|---|---|
| M1 | Beide mimo-Slugs haben Endpunkte mit `tools` und `reasoning`, und `opencode models` listet `openrouter/xiaomi/mimo-v2.6-pro`. | `GET /models/<slug>/endpoints` mit dem Key; `opencode models` durchsuchen, ohne `grep -x` (T-7). | Der Wechsel betrifft nur das Modell, das es gibt. §6 wird angepasst. |
| M2 | `lean-herdr llm generate` liefert mit mimo-flash und dem eingebauten `effort = "minimal"` eine Nachricht. | Ein Aufruf auf einen kleinen Diff mit `--model xiaomi/mimo-v2.6-flash`. | Der eingebaute Default für effort wird der kleinste Wert, den mimo annimmt. §6 nennt das. |
| M3 | Der Judge (`prereview()`) meldet mit mimo-flash bei `PREREVIEW_EFFORT = "low"` auf einem sauberen Diff keinen Fehlalarm, gemessen wie die bisherigen Zeilen in `llm.py:152-172`. | Dieselbe Messung wie bei den früheren Defaults, mit `--model xiaomi/mimo-v2.6-flash`. | Der Judge behält glm-5.3 als eigene Untergrenze (§6). |
| M4 | Status, Uptime, tps und Latenz der heutigen Endpunkte beider mimo-Modelle ergeben mit B1 bis B5 eine sinnvolle Order. | `providers list` gegen eine Wegwerf-Config mit beiden Modellen; `status`, `uptime_*`, `throughput`, `latency_s` und `score` ablesen. | Ein Ergebnis, das der Absicht von P-1 widerspricht, etwa ein langsamer Endpunkt an der Spitze bei `w = 1`, wird zum Befund, und die Defaults aus B2 werden angepasst. |

## 8. Auslieferung

- **Config:** `speed_weight` ist neu und optional. Eine bestehende Config ohne diesen Schlüssel bekommt
  die eingebauten Gewichte. Das Ranking ändert sich also für jedes Projekt mit `[providers].auto` oder
  bei einem `providers apply`. Der README-Upgrade-Hinweis sagt das und nennt
  `speed_weight = { orchestrator = 0.0, default = 0.0 }` als Weg zurück zum reinen Preis-Ranking.
- **Bestehende Tests:** Mit `default = 0.5` als eingebautem Wert und B5 ohne Schalter ändern sich die
  Erwartungen jedes Fixture-Tests, der eine Rolle mit `ProvidersSettings()` rankt (`test_rank.py`,
  `test_refresh.py`, `test_cli.py`). Die Fixtures enthalten `venice/fp8` unter 95 % Uptime
  (`test_rank.py:295`) sowie Endpunkte mit Status −2 und −5. Regel für den Plan:
  - Tests, die Preis-Semantik prüfen, bekommen über ihren Helfer `speed_weight` = 0 für jeden
    Consumer.
  - Erwartungen, die B5 verschiebt, werden neu gesetzt, jede mit einem Satz zum Grund.
  - Kein Test wird entfernt, um grün zu werden.
- **Store:** Das Schema bleibt. `score` wird nicht gespeichert, sondern bei jedem Ranking neu berechnet.
- **Ausgabe:** `written` gibt es nicht mehr. Wer die JSON-Ausgabe von `providers apply` auswertet, liest
  die neuen Gründe. Das steht im README-Upgrade-Hinweis.
- **Anbieterwahl-Spec** `2026-09-15-lean-herdr-anbieterwahl-design.md` wird fortgeschrieben (neue
  Versionszeile):
  - §6.3 Schritt 7: Score und weicher Filter;
  - §6.4: die vier Gründe und `repriced`;
  - D23: bestätigt, Verweis auf diese Spec;
  - neue Entscheidungen für B1, B2 und B5.
- **Umfang** (Produktionszeilen, gemessen 2026-09-24): `rank.py` 411, `settings.py` 443,
  `workspace.py` 300, `llm.py` 477, `providers/cli.py` 256. Der Zuwachs liegt geschätzt bei unter 60
  Zeilen insgesamt, keine Datei nähert sich 600.

## 9. Abnahme

- `uv run pytest -q`, `uv run ruff check .`, `uv run ruff format --check .` und `uv run ty check` sind
  grün.
- Keine Datei in `lean_herdr/` liegt über 800 Produktionszeilen, gemessen ohne Leer-, Kommentar- und
  Docstring-Zeilen.
- M1 bis M4 sind gemessen, und ihr Ergebnis steht im Plan.
- `lean-herdr providers list` in diesem Repo zeigt `score` und `speed_weight`.
- Die Praxis zeigt der nächste Lauf:
  - Der Orchestrator läuft auf dem schnelleren Endpunkt.
  - Kein Endpunkt unter 95 % Uptime führt, solange ein gesunder da ist.
  - `request_obs` hat Zeilen für `orch`.
  - `apply` unterscheidet einen Wechsel von einer Preisaktualisierung.

## 10. Nicht-Ziele

- Ein Abruf über `/generation` pro Anfrage für opencode (Anbieterwahl-Spec: außerhalb des Umfangs).
- `fallback_share` im Score (B6).
- Schwellen pro Rolle für `min_throughput_p50`, `max_latency_p50_s` oder `min_uptime`. Pro Rolle gibt
  es nur `speed_weight`.
- Ein Bind bei jedem `collect` für alle `.session`-Dateien (verworfener Weg B zu C-5).
- Eingebaute Modelle für Rollen (B10).
- Eine Warnung für `speed_weight`-Schlüssel, die keine bekannte Rolle nennen. Ein Tippfehler bleibt dann
  ohne Wirkung. `providers list` zeigt das tatsächlich verwendete Gewicht pro Consumer.
- Der Status als Gesundheitsmerkmal (B5).
- Workspace-Layout und die Lebensdauer der Worker: Teil A.
