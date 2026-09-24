# lean-herdr: Anbieterwahl und opencode-Server — Teilprojekt „Anbieterwahl“ — Design v1.8

**Stand:** 2026-09-15, v1.2 2026-09-18, v1.3 2026-09-18, v1.4 2026-09-19, v1.5 2026-09-19, v1.6 2026-09-19, v1.7 2026-09-19, v1.8 2026-09-24 · **Status:** beschlossen; Teile A und B implementiert (Plan AB, `main` `741ae0a`), C implementiert (Plan C, `main` `570209f`), D implementiert (Plan D, `main` `5a042d5`)
**Anlass:** Welcher OpenRouter-Anbieter ein Modell bedient, entscheidet heute OpenRouter allein.
Das Teilprojekt fragt die Endpoints je Modell ab, bildet eine Rangliste aus Preis nach Rabatt,
Durchsatz, Latenz und Uptime und richtet sie mit Fallback für opencode-Agents und `llm.py` ein.
Damit eine neue Rangliste in einem laufenden Pane wirkt, bekommt jeder opencode-Pane einen eigenen
erreichbaren Server; dieselbe Schnittstelle ersetzt die Tastendruck-Wege von `/clear`, Klingel
und Inject.
**Änderung v1.1:** Die Rangregel rechnet bedingte Preise (`pricing.overrides`) je Request nach und
liest die Messwerte der Textgenerierung. Teil D hält Preisverlauf und Ist-Werte fest (eigene tok/s,
Ist-Kosten aus `llm.py` und `/activity`), gleicht sie mit der Vorhersage ab und lässt sie in die
Rangliste zurückfließen.
**Änderung v1.2:** Abgleich mit TP2 und der Abnahme-Härtung auf `main` (§2.5). Die Soll-Rangfolge gilt
je (Rolle, Modell) statt je Agentenname; die Tabelle `server` entfällt, der geladene Stand ist die
offene `load_log`-Zeile. Die Anbieterwahl liegt im Unterpaket `lean_herdr/providers/`, der
opencode-Server im Adapter `lean_herdr/opencode.py` (§1.3). Die Blockade-Prüfung der Härtung bleibt
vor jedem Server-Weg.
**Änderung v1.3:** opencode 2.0 (§2.6). Die Oberfläche kennt weder `--port` noch `--model` oder
`--agent`, die Server-API hat keine `/tui/*`-Wege und kein `/instance/dispose` mehr, und Herdr liefert
für opencode keine `agent_session`. Damit startet schon `main` keinen opencode-Worker mehr; Teil A
übernimmt diese Umstellung. Je Pane läuft `opencode serve` als Hintergrundjob der Pane-Shell, die
Oberfläche hängt sich mit `--server` an. Die erste Session legt lean-herdr über die API an (Agent,
Modell, Verzeichnis) und startet die Oberfläche mit `--session` darauf; danach bleibt es bei der
Lebensdauer eines Arbeiters aus `2026-09-01-lean-herdr-design.md`: der Arbeiter lebt weiter, `/clear`
wird zwischen zwei Aufträgen getippt (in 2.0 Alias von `/new`, Agent und Modell bleiben), und PID und
lean-ctx-ID überleben ihn. Die Session-ID eines Auftrags liest lean-herdr beim Server des Panes
(`/api/session/active`). Nachgeladen wird über `POST /api/location/reload` statt `dispose` (§10,
Mess-Task 16). Der Hänger beim ersten Bootstrap (`2026-09-04-lean-herdr-orchestrator-erststart-design.md`)
wird unter 2.0 neu gemessen (Mess-Task 17).
**Nachtrag v1.3, 2026-09-18 (Plan AB, Task 1):** opencode 2.0 schreibt Sessions in die Tabellen
`session_v2` und `session_message` von `opencode.db`, nicht mehr in `session`, `message` und `part`
(§2.6). `find_session` (§4.4) und `export.opencode_messages` (§5) lesen dort. Teil C und §7 (Teil D)
beschreiben `opencode.db` noch in der Form von 1.x; sie werden vor ihren Plänen angepasst.
**Änderung v1.4:** Teil C und §7 (Teil D) lesen `opencode.db` in der Form von 2.0 (§2.6, nachgemessen
am 2026-09-19 mit 2.0.8); damit ist der Nachtrag v1.3 erledigt. Sessions kommen aus `session_v2` statt
`session` (`agent`, `model`, `directory`, `time_created` in gleicher Bedeutung; gefiltert über
`json_extract(model, '$.id')` und `'$.providerID'`, `variant` spielt keine Rolle). Ein Request ist eine
`session_message`-Zeile mit `type = 'assistant'`, gesetztem `data.time.completed` und nicht leerem
`data.tokens` (`data.tokens.input` vorhanden) statt eines `step-finish`-Teils; Tokens kommen aus
`data.tokens`, ein Schritt,
der noch läuft, zählt nicht. `ref` = `session_message.id`; `at` = `time_created / 1000`, der Beginn
des Schritts (unter 1.x sein Ende); `ingested_until` = `time_created` (ms) des zuletzt übernommenen
Requests (§7.1, §7.2). Die tok/s-Näherung (§7.2) teilt `output` (wie bisher Ausgabe plus Reasoning)
durch die Zeit vom frühesten Beginn eines `reasoning`-Teils (sonst `time.streamed`) bis zum spätesten
Ende eines `reasoning`-Teils oder Beginn eines `tool`-Teils (ohne `tool`-Teile bis `time.completed`
des Schritts), weil `time.completed` die Tool-Ausführung einschließt; ohne Beginn bleibt `tps` leer.
Alles andere bleibt: `opencode.db` wird nur gelesen (`mode=ro` ohne `immutable`, wie
`export.opencode_messages` seit Plan AB), keine Latenz und kein bedienender Anbieter daraus. Aus Plan AB
nachgetragen: `last_error` wertet für opencode nur die Fehlerschlüssel auf oberster Ebene jedes Eintrags
aus (`export.find_entry_error`, §5), und ein `OPENCODE_PASSWORD` in der Umgebung des Panes hat Vorrang
vor dem Passwort des Panes (§13).
**Änderung v1.5** (Final-Review Plan C): `hooks` entfernt aus dem Modell des Agents außer dem
Präfix `openrouter/` auch eine Variante (`#…`, §4.2); Abruf, Abgleich mit `opencode.db`, alle
Tabellen und der Schlüssel in `<role>.json` nennen die reine OpenRouter-ID (§6.2, §6.3: `variant`
spielt keine Rolle). `rank.refresh` schreibt das `provider`-Objekt auch ohne Wechsel neu, sobald es
vom gespeicherten abweicht — geänderter `[providers]`-Block, ausgefallener Tag, verschobene Plätze
—; die Spitze wechselt weiter nur nach der Wechselregel, `written_at` bleibt, und laufende Worker
werden weiter nur bei geänderter Spitze nachgeladen (§6.4, §6.5). `default_prompt_tokens = 0`
ergibt einen leeren Default-Request: kein Endpoint hat einen Mischpreis, Grund `no_candidate`
statt einer Division durch null (§6.3 Schritt 4). Gleicher effektiver Mischpreis geht nach
`status` (höher zuerst, ohne `status` zuletzt), erst dann nach `tag` (§6.3 Schritt 7). Ein Tag kann
in der Endpoint-Liste mehrfach vorkommen (mehrere Deployments eines Anbieters, Abnahme C
2026-09-19); lean-herdr fasst sie zu einem Endpoint zusammen und nimmt die Leistungswerte des
schlechteren (§6.3 Schritt 1).
**Änderung v1.6** (Plan D, Task 1, Mess-Task 11, 2026-09-19): `GET /activity` nennt in
`provider_name` den Tag des Endpoints (`deepinfra/fp8`, `google-vertex/global`, `together`), nicht
den Anbieternamen der Endpoint-Liste (`DeepInfra`); `model` ist die Modell-ID, der Permaslug steht
getrennt in `model_permaslug`. Die Chat-Antwort nennt in `provider` den Anbieternamen (`Google`).
Für `fallback_share` zählt eine `/activity`-Zeile deshalb als die Spitze, wenn ihr `provider_name`
gleich dem Tag ist oder normalisiert gleich `endpoint.provider_name` des Tags; `llm`-Zeilen
vergleichen weiter nur normalisiert (§2.4, §7.3, §10).
**Änderung v1.7** (Final-Review Plan D, 2026-09-19): `hooks.bind` wartet auf den Store
`WRITER_BUSY_MS` statt `LLM_BUSY_MS`. `collect` hält die Schreibsperre, während es `opencode.db`
liest; eine Bindung, die nach 200 ms aufgibt, ginge in einem parallelen Plan-Lauf still verloren.
`await_task` liegt nicht im Commit-Pfad, und `bind` legt die Datenbank weiter nie an und wirft nie
(§7.2). Ob `/activity` kurz nach Mitternacht den Vortag schon vollständig liefert, ist nicht
gemessen (§15).
**Änderung v1.8** (`2026-09-24-lean-herdr-lauf-befunde-b-design.md`, nach dem FastAPI-Lauf): Die
Rangliste sortiert nach `score = effektiver Mischpreis / tps^w` statt nach dem Preis allein; `w`
kommt je Verbraucher aus `[providers].speed_weight` (eingebaut `orchestrator = 1.0`,
`default = 0.5`, `llm = 0.0`), `w = 0` ergibt die bisherige Reihenfolge (D33, D34). Ein Endpoint
unter 95 % Uptime fällt als `degraded` aus der Order, solange ein gesunder übrig bleibt (D35,
§6.3 Schritt 7). Bei `w > 0` wechselt die Spitze über eine Score-Hysterese (§6.4). `refresh`
meldet `switched`, `reordered`, `repriced` oder `unchanged` statt `written`; `repriced` schreibt
`predicted_price` und `mix_json` ab 1 % Abweichung (§6.4, §8). D23 bleibt.
**Bezug:** `2026-09-14-lean-herdr-plan-design.md` (§1.1, §13, §16: Teilprojekt Anbieterwahl; §5.5
`PATH`; §7 Plan-Modus); `2026-09-15-lean-herdr-abnahme-haerten-design.md` (`agent_blocked`, Dialoge);
`2026-09-04-lean-herdr-rollenmodelle-und-katalog-design.md` (`openrouter.py`, Katalog, Overlay);
`2026-09-01-lean-herdr-design.md` (Lebensdauer eines Arbeiters, H4, H9);
`2026-09-04-lean-herdr-orchestrator-erststart-design.md` (Hänger beim ersten Bootstrap, Aufwärmen);
`2026-09-03-lean-herdr-auftragslog-design.md` §4 (Datenverzeichnis, `agent_id` als Bereitschaftsbeleg)
**Voraussetzung:** TP2 und die Abnahme-Härtung sind auf `main` (`90945ab`); die Mess-Tasks aus §10
laufen vor dem ersten Code-Task. opencode ≥ 2.0.6 (§2.6).
**Betrifft:** neu `lean_herdr/opencode.py` und das Unterpaket `lean_herdr/providers/` (`__init__.py`,
`store.py`, `pricing.py`, `rank.py`, `observe.py`, `hooks.py`, `cli.py`); geändert `dispatch.py`
(auch `agent_args`), `workspace.py`, `handlers.py`, `herdr.py` (`free_pane` öffentlich, Taste
`ctrl+c`), `export.py` (`session_message` in `opencode.db` ohne `immutable`, §5), `initcmd.py`
(Aufwärmen, nur nach Mess-Task 17, §4.6), `llm.py`, `settings.py`, `cli.py`, `checkcmd.py`;
`lean_herdr/plugin/herdr-plugin.toml` (`min_herdr_version` 0.9.1);
`lean_herdr/templates/config.toml` samt eingecheckter Kopie und Lock; `README.md`, `INSTALL.md`; Tests
(`tests/test_opencode.py`, `tests/providers/`).

---

## 1. Einordnung

### 1.1 Drei Teile

| Teil | Inhalt | Reihenfolge |
|---|---|---|
| A | opencode-Server als gemeinsame Schnittstelle: je Pane ein `opencode serve` mit Passwort je Pane und Port je Server, die erste Session über die API, ein Startweg für alle opencode-Panes, Client | 1 |
| B | Session-ID eines Auftrags erfassen und `session_error` über die Session-API; `/clear`, Klingel und Inject bleiben Tastendruck, `opencode.db` bleibt Fallback | 2 |
| C | Anbieterwahl: Rangliste, Soll-Rangfolge für opencode-Agents und `llm.py`, Nachladen bei Wiederverwendung | 3 |
| D | Preisverlauf, Ist-Werte je Request, Abgleich mit der Vorhersage, Rückkopplung in die Rangliste | 4 |

B nutzt den Server bei jedem Dispatch, bevor C das Nachladen darauf setzt; Fehler der Grundlage
fallen so früh auf. D setzt auf den Spitzen aus C auf; ohne Messwerte rankt C mit den Werten von
OpenRouter. A und B brauchen keine Datenbank, nur die Passwort- und Session-Dateien (§3); C und D
teilen den Speicher aus §3. Für den Plan-Schnitt: Das Schema mit allen Tabellen (§3, §7.1) entsteht
mit C, und C öffnet `load_log` schon beim Start (§6.5), weil der geladene Stand die offene Zeile ist.
Bis C gebaut ist, rufen `dispatch` und `start_orchestrator` `opencode.prepare(agent,
opencode.config_path(role))` direkt; C ersetzt das durch `hooks.launch`. Bis D gebaut ist, liefert
`observe.measures` neutrale Werte (Faktor 1, kein `tps_own`), `refresh` ruft kein `collect`, und
`llm:`-Verbraucher rechnen mit dem Default-Request.

### 1.2 Entscheidungen

| # | Entscheidung |
|---|---|
| D1 | Die Rangliste ist deterministisch: `GET /models/<id>/endpoints` plus Zahlenvergleich. Kein Server-Tool (`search_models` liefert weder Preis noch Endpoints). |
| D2 | Verbraucher sind `[llm]` (Commit-Generator, Pre-Review-Judge) und opencode-Rollen mit einem Modell `openrouter/<slug>`. `kind = "claude"` bleibt unberührt. |
| D3 | Der OpenRouter-Key ist Voraussetzung. Ohne Key: Grund `no_key`, nichts wird geschrieben, kein Start wird blockiert. |
| D4 | Zugelassen sind die Quantisierungen `fp8`, `mxfp8`, `fp16`, `bf16`, `fp32`, `unknown`; die Liste ist konfigurierbar. |
| D5 | Rangregel: erst Pflichtfilter und Schwellen, dann aufsteigend nach effektivem Mischpreis (Mischpreis, in Teil D um gemessene Ist-Kosten korrigiert). Seit v1.8 nach Score (D33). |
| D6 | Mischpreis = die letzten Requests des Verbrauchers, nachgerechnet mit dem Preis, der für jeden Request gilt (Basispreis plus zutreffende `pricing.overrides`), geteilt durch ihre Tokens; die Requests stammen aus `opencode.db` (nur lesend) bzw. aus Teil D, sonst gilt ein Default-Request. |
| D7 | `provider.order` wird festgeschrieben, für Agents und `llm.py`, mit `allow_fallbacks: true`. Auto Exacto ist für diese Requests damit bewusst aus. |
| D8 | Neu gerankt wird beim Start eines opencode-Panes über `dispatch` oder `workspace up`, bei seiner Wiederverwendung, bei `workspace up` für die `llm:`-Verbraucher und über `lean-herdr providers apply` — außer bei `apply` nur mit `[providers].auto = true`. Der **Abruf** der Endpoints geschieht je Modell frühestens nach `max_age_min`; die Rangliste selbst entsteht bei jedem Anlass aus dem Bestand. Kein Neu-Ranken bei `no_reply`, `agent_error` oder dem Tastendruck. |
| D9 | Die Soll-Rangfolge wechselt nur, wenn die bisherige Spitze eine Schwelle verfehlt oder der Kandidat billiger und höchstens `switch_tolerance` langsamer ist. Bei `w > 0` seit v1.8 nach Score (§6.4). |
| D10 | Soll und Ist sind getrennt: `consumer_provider` hält die Soll-Rangfolge je (Rolle, Modell), die offene `load_log`-Zeile eines Agents die Spitze, die sein laufender Server geladen hat. Weichen sie bei einer Wiederverwendung ab, lädt der Server über `POST /api/location/reload` nach (D31) — unabhängig von `auto`. Kein Neustart. |
| D11 | Jeder opencode-Pane bekommt ein zufälliges Passwort je Pane und einen Port je Server. Das Passwort liegt in einer Datei mit Modus 0600 und erreicht die Shell über `pane_run`, nie über `argv`; Server und Oberfläche lesen es aus der Umgebung. `dispatch`, `workspace up` und der Tastendruck nutzen denselben Startweg (`opencode.start`). |
| D12 | Teil B erfasst die Session-ID eines Auftrags beim Pane-Server und sucht einen Fehler über die Session-API; ohne Server gilt `opencode.db`. `/clear`, Klingel und Inject bleiben Tastendruck (H4): 2.0 kann die Oberfläche nicht fernsteuern, und nach `/clear` gibt es bis zum ersten Prompt keine Session, in die ein Server-Prompt gehen könnte. |
| D13 | Speicher ist eine eigene SQLite-Datenbank unter `lean_ctx_data_dir()/lean-herdr/`. In `opencode.db` und in lean-ctx-Speicher schreibt lean-herdr nicht. |
| D14 | Je opencode-Rolle eine erzeugte `OPENCODE_CONFIG`, außerhalb des Repos, nur mit `provider`-Blöcken, einem je Modell der Rolle; sie enthält immer die Soll-Rangfolgen. Das ersetzt das Pinning über `opencode.jsonc` aus Plan-Spec §16. |
| D15 | `sqlite3` und `json` aus der stdlib. Kein `orjson`, kein Turso, kein asyncio. |
| D16 | Kein Grund der Anbieterwahl lässt einen Start, `dispatch` oder `workspace up` scheitern. Fatal sind nur `opencode_no_server` (kein Server antwortet, auch nicht nach dem zweiten Versuch auf neuem Port) und `opencode_no_session` (der Server legt die erste Session nicht an): ohne beide kann die Oberfläche weder Agent noch Modell wählen (D29). |
| D17 | `pricing.overrides` (Staffeln nach `min_prompt_tokens`, UTC-Zeitfenster) zählen je Request; Latenz und Durchsatz kommen bevorzugt aus `perf_last_30m_by_workload.text_generation`. |
| D18 | `max_price` ist opt-in (`max_price_factor`, Default aus): der Deckel verhindert teures Ausweichen, lässt aber Requests scheitern, wenn nur teure Anbieter übrig sind. |
| D19 | Teil D schreibt einen Preisverlauf als Änderungsprotokoll. Wie lange ein Rabatt noch gilt, liefert OpenRouter nicht; festgehalten wird, seit wann er gilt und wann er endet. |
| D20 | Ist-Werte eines opencode-Agents zählen für die Spitze, die sein Pane beim Request geladen hatte (Soll-Zuordnung); die Session eines Auftrags wird am Ende von `await_task` an den Agent gebunden, mit der ID aus D30. `opencode.db` kennt weder den bedienenden Anbieter noch echte Kosten (§2.4, §2.6). |
| D21 | Ist-Kosten kommen exakt aus der OpenRouter-Antwort in `llm.py` und, nur mit `$OPENROUTER_MANAGEMENT_KEY`, tageweise aus `GET /activity` an sauberen Tagen (§7.4). |
| D22 | Die Rückkopplung korrigiert nur Endpoints, die Spitze waren: effektiver Mischpreis = Mischpreis × gekappter Kostenfaktor; eigene tok/s ersetzen den OpenRouter-p50 ab `min_samples`. Ausweichen steckt im Faktor, einen eigenen Aufschlag gibt es nicht. |
| D23 | Warnungen (`cost_drift`, `tps_drift`, `fallback_share`, `discount_ended`) stehen nur in `providers list` und `check` und ändern weder Rangfolge noch `ok`. Bestätigt in `2026-09-24-lean-herdr-lauf-befunde-b-design.md` (B6): kein Warnwert wirkt auf den Score. |
| D24 | Eine Soll-Rangfolge gilt je (Verbraucher, Modell), Verbraucher = opencode-Rolle oder `llm:<slug>`. Plan-Worker heißen je Plan anders (`<rolle>-plan-<slug>`), und dieselbe Rolle kann in zwei Projekten verschiedene Modelle fahren; der Mix wird ohnehin je Rolle nachgerechnet (§6.2). |
| D25 | Keine Tabelle `server`: Pane und Port kommen aus `agent list` und dem `argv` der Oberfläche (`--server`), das Passwort aus der Passwort-Datei, die Session aus `<agent>.session` (§4.3); der geladene Stand ist die offene `load_log`-Zeile des Agents. |
| D26 | Paketschnitt (§1.3): `opencode.py` ist ein flacher Adapter ohne Datenbank und importiert nie `providers`; die Anbieterwahl liegt im Unterpaket `lean_herdr/providers/`; Top-Level-Module importieren es nur im Aufruf, `llm.py` nur `providers.store`. Bestehende Module ziehen nicht um. |
| D27 | Die Blockade-Prüfung der Härtung bleibt vor jedem Server-Weg: ein blockierter Agent bekommt weder `refresh` noch Nachladen, `/clear` oder Klingel. `hooks.bind` liest nur die Session-Datei und läuft am Ende von `await_task` auch dann (§7.2). |
| D28 | opencode ≥ 2.0 (§2.6): je Pane ein `opencode serve --hostname 127.0.0.1 --port N` als Hintergrundjob der Pane-Shell, gestartet über `pane_run` nach `PATH` und Passwort; er erbt die Umgebung des Panes (`OPENCODE_CONFIG`, Profil, Rolle, Agentenname, `PATH`) und reicht sie an lean-ctx und die Werkzeuge weiter. Die Oberfläche ist nur Client: `opencode --server http://127.0.0.1:N --session S`. Der geteilte Hintergrund-Service von opencode und `--standalone` werden nicht benutzt. |
| D29 | Agent und Modell wählt die erste Session, nicht die Kommandozeile: beim Start legt lean-herdr sie über `POST /api/session` an (`agent` = Rolle, `model` aus `[roles.<role>].model`, `location` = Verzeichnis des Panes) und startet die Oberfläche darauf. Danach gilt die Lebensdauer eines Arbeiters (`2026-09-01-lean-herdr-design.md`): der Arbeiter lebt weiter, zwischen zwei Aufträgen wird `/clear` getippt, die neue Session erbt Agent und Modell. Kein Neustart der Oberfläche je Auftrag. |
| D30 | Die Session-ID eines Auftrags: beim Start aus der Antwort von `POST /api/session`, nach einem `/clear` aus `GET /api/session/active` des Pane-Servers, solange der Auftrag läuft (`capture_session`, §4.4); festgehalten in `<agent>.session` (0600). Herdrs `agent_session` wird für opencode nicht mehr gelesen. |
| D31 | Nachladen einer neuen Soll-Rangfolge über `POST /api/location/reload` des Pane-Servers, dem Nachfolger von `dispose`; Oberfläche, Server und Pane bleiben. Liest der Reload `OPENCODE_CONFIG` nicht neu (§10, Mess-Task 16), plant ein Nachtrag stattdessen einen neuen Server auf neuem Port. |
| D32 | Der Hänger beim ersten Bootstrap eines Projekts mit Projekt-Plugin (`2026-09-04-lean-herdr-orchestrator-erststart-design.md`: abgebrochener erster Start wärmt, zweiter Versuch trägt) wird unter 2.0 neu gemessen (§10, Mess-Task 17); der zweite Versuch gehört an die Stelle, an der der Hänger jetzt auftritt. |
| D33 | Die Rangfolge geht nach `score = effektiver Mischpreis / tps^w` mit `tps` = effektiver Durchsatz (§7.3). Ein fehlender oder nicht positiver tps-Wert zählt als der niedrigste bekannte unter den Kandidaten; hat keiner einen, gilt `w = 0`. `w = 0` ergibt die Sortierung nach Preis bitgenau. |
| D34 | `w` kommt je Verbraucher aus `[providers].speed_weight`: sein Rollenname, dann `llm` für jeden `llm:`-Verbraucher, dann `default`. Eingebaut `orchestrator = 1.0`, `default = 0.5`, `llm = 0.0`; Einträge des Nutzers ersetzen einzelne Werte. |
| D35 | Weicher Gesundheitsfilter: Ein Kandidat, dessen kleinerer vorhandener Wert von `uptime_30m` und `uptime_1d` unter 95 liegt, fällt als `degraded` heraus, solange ein nicht degradierter übrig bleibt; sonst bleiben alle. Die Schwelle ist fest eingebaut, `status` bleibt reiner Tie-Break. |

### 1.3 Paketschnitt

`lean_herdr/` hat 29 Module nebeneinander (§2.5). Die Anbieterwahl beginnt das erste Unterpaket;
bestehende Module ziehen nicht um (§12, §15).

| Datei | Aufgabe | importiert |
|---|---|---|
| `lean_herdr/opencode.py` | Teil A und B: `files_dir`, `config_path`, `secret_path`, `session_path`, `free_port`, `model_ref`, `serve_line`, `prepare`, `verify`, `start`, `server_for`, `capture_session`, `find_session`, Client `Server`, die Einzeiler `clear` und `last_error` (§4, §5); ein Adapter wie `herdr.py` | stdlib, `herdr`, `export`, `orderlog`; nie `providers` |
| `lean_herdr/providers/__init__.py` | leer | – |
| `providers/store.py` | Pfad der Datenbank, Schema, Verbindungen, Lese- und Schreibfunktionen (§3, §7.1) | stdlib, `orderlog` |
| `providers/pricing.py` | geltende Preise, Kosten eines Requests, Mischpreis; ohne Ein- und Ausgabe (§6.3 Schritt 5) | stdlib |
| `providers/observe.py` | Lesen von `opencode.db`, `collect` samt Aufräumen der `.secret`- und `.session`-Dateien, `/activity`, `measures`, Warnungen (§7) | `store`, `pricing`, `openrouter`, `opencode` (nur `files_dir`), `export` (nur `OPENCODE_DB`) |
| `providers/rank.py` | Abruf, Filter, Schwellen, Nachrechnung, Rangliste, `should_switch`, `refresh`, Schreiben von `<role>.json` (§6.3–§6.5) | `store`, `pricing`, `observe`, `openrouter`, `opencode`, `settings` |
| `providers/hooks.py` | Fassade für `dispatch`, `workspace` und `checkcmd`: `launch`, `reuse`, `bind`, `refresh_llm`, `check` (§6.5); jede liefert den Rückmeldeschlüssel `providers` bzw. Warnungen und wirft nie | `rank`, `observe`, `store`, `opencode`, `join`, `bus` |
| `providers/cli.py` | Verb `providers` (§6.6) | `hooks`, `rank`, `observe`, `store`, `settings` |

**Importregeln:**
- Abhängigkeiten laufen nur `providers → opencode`, nie umgekehrt; innerhalb von `providers/` ohne
  Zyklus (`pricing` ← `observe` ← `rank` ← `hooks` ← `cli`).
- `dispatch`, `workspace` und `checkcmd` importieren `lean_herdr.providers.hooks` erst im Aufruf, wie
  `dispatch.await_task` heute `plancmd`. `report` importiert `dispatch` auf Modulebene, und Worker rufen
  `report` bei jedem Schritt; ein Import auf Modulebene zöge `rank`, `observe`, `pricing` und `store` in
  jeden dieser Aufrufe. `sqlite3` lädt `report` schon heute über `dispatch` → `export` (§2.5).
  `dispatch` darf `opencode` auf Modulebene importieren: es zieht nur stdlib nach, die `openrouter`
  dort schon lädt (`urllib`).
- `llm.py` importiert nur `lean_herdr.providers.store`, im Aufruf; `__init__.py` bleibt leer, damit
  dieser Import nichts weiter nachzieht.
- `cli.VERBS["providers"] = "lean_herdr.providers.cli"`; der Router importiert Pfade und braucht
  keinen Umbau.
- `ProvidersSettings` steht in `settings.py` neben `ModelsSettings`: eine Stelle, eine Strenge.
- Tests spiegeln das Paket: `tests/providers/` (mit `__init__.py`) und `tests/test_opencode.py`.

## 2. Ausgangslage, gemessen am 2026-09-15

opencode 1.18.29, OpenRouter-API, lean-ctx im Addon-Betrieb, Branch `feat/tp2-plan-b` (`b7e6ce6`).

### 2.1 OpenRouter

| Messung | Ergebnis |
|---|---|
| `GET /models/<id>/endpoints` ohne Key | je Endpoint `tag`, `provider_name`, `quantization`, `status`, `pricing` mit `discount`, `uptime_last_5m/30m/1d`, `supported_parameters`, `context_length`; `latency_last_30m` und `throughput_last_30m` sind `null` |
| dasselbe mit Key | Latenz und Durchsatz als `{p50, p75, p90, p99}`; Latenz in **ms** (TTFT), Durchsatz in tok/s |
| Preise | schon rabattiert: deepseek-v3.2 bei GMICloud 0,29 × (1 − 0,28) = 0,2088 $/M; laut Anbieter-Doku gilt `discount` für jede Preisart, auch Cache-Lesen |
| Abrufdauer | 43–49 ms warm, 214–217 ms kalt, 6–18 KB |
| `status` | 0, −2, −5 gesehen, undokumentiert. Anbieter-Doku: Uptime ≥ 95 % normal, 80–94 % „degraded“, < 80 % „down“ (nur Fallback) |
| Preis allein reicht nicht | gemini-3.8-flash: `google-vertex/global/flex` ist am billigsten, hat 84 % Uptime/1d und Latenz-p50 16 s |
| `provider.order` ohne Tools | `["novita/fp8"]` → Novita, `["atlas-cloud/fp8"]` → AtlasCloud |
| `provider.order` mit Tools | 8 von 8 Requests beim bestellten Anbieter; Auto Exacto sortiert ein explizites `order` nicht um |
| Auto Exacto | sortiert jeden Request mit Tools nach Tool-Call-Qualität; Opt-out laut Doku nur `sort: "price"` oder `:floor`; kann mitten in einer Session den Cache verlieren |
| Sticky Routing | wird bei gesetztem `provider.order` nicht genutzt; die feste Reihenfolge hält die Session beim ersten Anbieter |
| Qualitätssignale | `/api/v1/benchmarks` nur pro Modell (Mittel über Endpoints mit `accuracy_stddev`); Tool-Call-Fehlerrate pro Endpoint nur auf der Modellseite, nicht per API |
| Cache-Preise | streuen stärker als Prompt-Preise: deepseek-v3.2 `input_cache_read` 0,022 $/M (gmicloud) bis 0,135 $/M (novita), google-vertex ohne Cache-Preis |
| Server-Tool `search_models` | liefert nur `id`, Name, Beschreibung, Kontext, Modalitäten, Serie; `experimental__`, Umbenennung angekündigt |

### 2.2 opencode (1.18.29; für 2.0 gilt §2.6)

| Messung | Ergebnis |
|---|---|
| `options.provider` je Modell | wirkt: Config mit `only: ["does-not-exist-xyz"]` ergibt „No allowed providers are available …“, 0,00 $ |
| Config-Quellen | werden zusammengeführt; `OPENCODE_CONFIG` liegt unter der Projekt-Config; eine fehlende Datei hinter `OPENCODE_CONFIG` ist unschädlich |
| laufende Instanz, Datei geändert | alte Rangfolge bleibt |
| `POST /instance/dispose` | neue Rangfolge sofort; Oberfläche bleibt `idle`, auch direkt nach `/clear` |
| lean-ctx nach `dispose` | neuer MCP-Prozess nach 1,36 s ohne weiteren Request, neue `agent_id`, alter Registry-Eintrag bleibt; `lean-ctx_ctx_tree` danach `completed` |
| Neustart statt `dispose` | `/exit` + `agent start` im selben Pane: 3,7 s bis `idle` (nicht gewählt) |
| Port | ohne `--port` kein TCP-Port; mit `--port N` lauscht Port N; `herdr pane process-info` zeigt `--port N` im `argv` |
| belegter Port | Instanz hängt ohne Meldung, Herdr meldet trotzdem `idle` und `interactive_ready` |
| zwei Instanzen | je eigene Datei und eigener Port, jede sieht nur ihre Rangfolge |
| Basic-Auth | `OPENCODE_SERVER_PASSWORD`, Nutzer `opencode`: ohne und falsches Passwort 401, richtiges 200 — an `serve` und an der Oberfläche |
| `/tui/execute-command session_new` | wirkt wie `/clear`: die neue Session entsteht beim nächsten Prompt, wie beim Tastendruck |
| ungültiger Befehlsname | `does_not_exist` antwortet `true`, HTTP 200 |
| `/tui/append-prompt` + `/tui/submit-prompt` | Herdr erkennt `working`, dann `idle`; mehrzeiliger Text kommt unverändert an |
| `GET /session/:id/message` | trägt `"error": {"name", "data": {"message", "statusCode"}}` — die Form, die `export.find_error` liest |
| `PATCH /config` | schreibt `config.json` ins Projektverzeichnis; ungeeignet |
| `opencode.db` | WAL, 38 Migrationen (jüngste 2026-06-22, u. a. `reset_v2_session_state`); `session.agent`, `session.model` (JSON mit `id`), `tokens_input/output/reasoning/cache_read/cache_write`, `cost` (1.x; unter 2.0 `session_v2` und `session_message`, §2.6) |
| Token-Mix aus `opencode.db` | Agents 24–99 % Cache-Lesen, Ausgabe ≤ 1 %; `reviewer`/deepseek-v3.2 25 % Eingabe, 74 % Cache-Lesen |

### 2.3 Speicher, Laufzeit, Code

| Messung | Ergebnis |
|---|---|
| lean-ctx-Aufräumer | `purge_stale_indices`/`prune_graph_caches` nur `graphs/`, `prune_bm25_caches` nur `vectors/`, `sweep_stale_sessions` nur `rd/`; `lean-ctx uninstall` löscht das ganze Datenverzeichnis (Code-Durchsicht) |
| lean-ctx-Wissen | `knowledge/<hash>/knowledge.json`, Kappe, Zerfall, Injektion in Agent-Kontexte — ungeeignet für Ports, Passwörter, Ranglisten |
| Importkosten `/usr/bin/python3` 3.14.7 | `sys` 10,3 ms, `sqlite3` 14,4 ms, `json` 17,1 ms, `orjson` 27,5 ms (Arch-Paket) |
| Turso | `turso` 41,7 ms Import plus `SyntaxWarning`; Anleitung: „No multi-process access“, `--experimental-multiprocess-wal` nicht produktionsreif; pyturso 0.7.2 |
| `orjson.loads` | 16 µs gegenüber 45 µs (`json`) für 6,8 KB |
| `herdr.pane_split` | einzige Stelle für `--env`; `agent start` kennt kein `--env` (H9) |
| `start_orchestrator` | reicht dasselbe `env` an `create_workspace` (workspaceweit) und an `pane_split` |
| `handle_bootstrap` | `retry_on_hang=False`, Budget `KEYSTROKE_READY_TIMEOUT_S` = 6 s |
| `workspace_up` | kehrt ohne `[models].auto` vor dem Katalog-Check zurück |
| `join.resolve_agent_id` | verwirft Registry-Einträge, deren Prozess nicht mehr im Ahnenbaum des Panes liegt |
| Produktions-LOC | `dispatch.py` 629, `checkcmd.py` 408, `llm.py` 347, `settings.py` 326, `workspace.py` 245, `catalog.py` 245, `herdr.py` 230, `handlers.py` 157, `export.py` 109, `cli.py` 49, `openrouter.py` 46 |

### 2.4 Nachmessung v1.1, 2026-09-15

| Messung | Ergebnis |
|---|---|
| `pricing` im Endpoint | live `prompt`, `completion`, `input_cache_read`, `input_cache_write`, `discount`; laut OpenAPI zusätzlich `input_cache_write_1h` und `overrides` |
| Ablauf eines Rabatts | nicht vorhanden: `discount` ist nur der Faktor „Preis × (1 − discount)“; `expiration_date` gibt es nur für Modelle (Abkündigung). deepseek-v3.2: gmicloud 0,28, streamlake 0,25, venice 0,187 |
| `pricing.overrides` | Einträge mit den Bedingungen `min_prompt_tokens` (Prompt-Tokens des Requests echt größer), `utc_start`/`utc_end` (HHMM, halboffen, darf über Mitternacht laufen) und `utc_days`; spätere Einträge gewinnen je Preisschlüssel, fehlende Schlüssel erben den Basispreis. Live: qwen3-coder bei `alibaba/opensource` ab 32 000 Prompt-Tokens 1,755/8,775 $/M, ab 128 000 2,925/14,625 $/M |
| `perf_last_30m_by_workload` | je Workload `latency` (ms) und `throughput` (tok/s) als Perzentile, dazu `request_count`; nur mit Key |
| `provider`-Objekt | `preferred_max_latency.p50` in **Sekunden**; `max_price` in $/M für `prompt` und `completion`; `allow_fallbacks: true` weicht nach der Liste auf beliebige Anbieter aus (deepseek-v3.2: 0,21 bis 3 $/M) |
| `GET /activity` | Management-Key; letzte 30 abgeschlossene UTC-Tage je Datum, Modell und Endpoint: `provider_name` (der Tag des Endpoints, etwa `deepinfra/fp8`; Änderung v1.6), `endpoint_id` (UUID, in der Endpoint-API nicht vorhanden), `requests`, `prompt_tokens`, `completion_tokens`, `reasoning_tokens`, `usage` (USD); keine Cache-Tokens |
| `GET /key` | Verbrauch und Limits, kein Hash des Keys; `api_key_hash` für `/activity` nur über die Management-API |
| `GET /generation` | `provider_name`, `total_cost`, `cache_discount`, `upstream_inference_cost`, `latency`, `generation_time`; braucht die Generation-ID |
| Chat-Antwort | `provider` und `usage.cost` samt `cost_details` (OpenAPI `ChatUsage`, openrouter-rs `CompletionsResponse`) |
| `cost` in `opencode.db` | 1.18.29: Katalogpreis von models.dev × Tokens: 170 von 170 Requests (01.–15.09.) exakt; kein bedienender Anbieter und keine Generation-ID in `message` oder `part`. Unter 2.0 ebenso weder Anbieter noch Generation-ID in `session_message` (§2.6) |
| Zeiten in `opencode.db` | 1.18.29: `step-start` entsteht mit dem ersten Token (Abstand 2–4 ms), also keine Latenz; tok/s vom ersten bis zum letzten Teil plausibel (gemini-3.7-flash ≈ 250, deepseek-v4.1-flash ≈ 170). Für 2.0 gelten Zeiten und tok/s aus §2.6 |
| Requests lesen | 1.18.29: über `part_session_idx` die Requests aus 20 Sessions in 0,1 ms; reviewer/deepseek-v4.1-flash 19–20k Prompt-Tokens je Request. Unter 2.0 trägt `session_message` den Index `(session_id, type, seq)` (§2.6); Dauer nicht gemessen |
| `agent_session` | ändert sich bei jedem `/clear` (`export.session_id_from_agent_list`); `dispatch` liest es heute nur nach abgelaufener Frist |
| Arbeitsverzeichnis | Worker im Build-Modus laufen in ihrem Worktree, andere im Repo-Root: `session.directory` ordnet nicht eindeutig zu |
| openrouter-rs | Rust-SDK (MIT), Stand 2026-09-08; Referenz für `specs/openrouter/openapi-baseline.json` und `src/types/provider.rs`. Kein Code übernommen (`dependencies = []`, Python) |

### 2.5 Nachmessung v1.2, 2026-09-18

`main` = `90945ab`: TP2 und die Abnahme-Härtung sind gemergt.

| Messung | Ergebnis |
|---|---|
| Produktions-LOC (Zählung wie `@define loc` im Härtungsplan) | `dispatch.py` 662, `checkcmd.py` 541, `llm.py` 396, `plancmd.py` 380, `settings.py` 334, `plan.py` 308, `workspace.py` 267, `report.py` 249, `herdr.py` 246, `catalog.py` 245, `handlers.py` 157, `export.py` 109, `dialogs.py` 87, `cli.py` 50, `openrouter.py` 46; 29 Module mit 5624 LOC, alle flach unter `lean_herdr/` |
| Importe | `report`, `plancmd`, `planrun`, `workspace`, `checkcmd` und `catalog` importieren `dispatch` auf Modulebene; `plancmd` ↔ `dispatch` ist ein Zyklus, aufgelöst über einen Import im Aufruf (`dispatch.await_task`); `cli.VERBS` nennt Importpfade; nach `import lean_herdr.report` steht `sqlite3` schon in `sys.modules` (`dispatch` → `export`), nach `import lean_herdr.llm` nicht |
| Paketierung | `[tool.hatch.build.targets.wheel] packages = ["lean_herdr"]` nimmt Unterverzeichnisse mit, wie heute `templates/` und `plugin/` |
| Umzug der Adapter | `herdr`, `leanctx`, `worktree`, `openrouter`, `dialogs`, `export`, `join` stehen als Modulpfad rund 100-mal in rund 24 Dateien unter `lean_herdr/` und `tests/` |
| Blockade (Härtung) | `dispatch` meldet für einen vorhandenen Agent mit `agent_status = "blocked"` `agent_blocked` samt `dialog`, bevor `/clear` getippt wird; `await_task` prüft in jeder Runde vor der Klingel (ein `agent list` je Runde); `start_agent` bekommt einen `blocked`-Callback |
| `PATH` für Worker (TP2) | `dispatch` tippt nach dem Split `export PATH=<bin>:"$PATH"` über `pane_run`, nur wenn `.lean-ctx/lean-herdr/bin` existiert; Fehler `pane_run_failed` |
| Agent-Namen | im Plan-Modus `<rolle>-plan-<slug>`, jeder Plan bringt neue Namen; `herdr agent list` ist serverweit, Agent-Namen sind dort eindeutig, Rollennamen nicht |
| Rechte | opencode-`bash` (`"*": "deny"`) und `.claude/settings.json` sind Allowlists; kein Eintrag nennt `lean-herdr providers` |
| `opencode.jsonc`-Template | kein `provider`-Block, also nichts, was `OPENCODE_CONFIG` überdeckt (§2.2) |
| Datenverzeichnis | die Auftragslogs liegen je Repo unter `lean-herdr/<repo>/orders` (`orderlog.state_dir`) |

### 2.6 Nachmessung v1.3, 2026-09-18: opencode 2.0

opencode 2.0.6 (2.0.8 verfügbar), herdr 0.9.1. Die Tabellen §2.2 und §2.4 beschreiben 1.18.29; wo sie
dieser Tabelle widersprechen, gilt diese. Die Zeilen zu `opencode.db` (Aufbau, Zeiten eines Schritts,
tok/s) hat v1.4 am 2026-09-19 mit 2.0.8 ergänzt, gemessen an einer echten `opencode.db`, nur lesend:
50 Sessions in `session_v2`, 471 Einträge in `session_message`, davon 403 `assistant`.

| Messung | Ergebnis |
|---|---|
| Oberfläche `opencode` | kennt nur `--standalone`, `--server`, `--auto`, `--continue`, `--session`, `--prompt`; `--port`, `--model` und `--agent` enden mit „Unrecognized flag“, bevor etwas startet, und `herdr agent start` läuft in seine Frist. Das trifft `dispatch.agent_args` (`--model`, `--agent`) und `start_orchestrator` auf `main`: kein opencode-Worker startet |
| Standardbetrieb | ohne Flag verbindet sich jede Oberfläche mit einem geteilten Hintergrund-Service je Benutzer (`opencode serve --service`, `127.0.0.1:49374`); dessen Umgebung sieht keine Pane. `opencode debug config` startet ihn |
| `--standalone` | startet als Kind `opencode serve --stdio --port 0` (Zufallsport, nur über `/proc` sichtbar) mit eigenem Zufallspasswort in `OPENCODE_PASSWORD`; ein vorgegebenes `OPENCODE_SERVER_PASSWORD` oder `OPENCODE_PASSWORD` gilt dort nicht (401) |
| `opencode serve --hostname 127.0.0.1 --port N` | lauscht auf N; mit `OPENCODE_SERVER_PASSWORD` Basic-Auth, Nutzer `opencode`: ohne und mit falschem Passwort 401, mit richtigem 200 |
| `opencode --server http://127.0.0.1:N` | Oberfläche als Client, mit dem Passwort aus der Umgebung verbunden; Herdr meldet `agent_started` samt `interactive_ready`, danach `idle`, `working`, `done` |
| Server-API | `GET /api/info` → `{"version", "pid", "urls", "paths"}`. Kein `/tui/*` mehr (`/tui/append-prompt` → 405, im Programm nicht vorhanden); `/global/health` liefert die Web-Oberfläche (HTML); `/instance/dispose` gibt es nicht. OpenAPI: `https://opencode.ai/v2/openapi.json` |
| `POST /api/session` | `{"title", "agent", "model": {"id", "providerID"}, "location": {"directory"}}` → `{"data": {"id": "ses_…", …}}`. Eine laufende Oberfläche zeigt die neue Session nicht |
| `opencode --server URL --session S` | die Oberfläche öffnet S |
| `POST /api/session/{S}/prompt` | `{"text"}` → 200 mit der Eingabe (`delivery: "steer"`); läuft im Server, die Oberfläche auf S zeigt Frage und Antwort; Herdr sieht `working`, dann `done` |
| `GET /api/session/{S}/message` | `{"data": [...], "cursor"}`; Einträge mit `type` `user`, `assistant` (`content`, `finish`, `cost`, `tokens`, `model`, `agent`) und `idle` (`outcome`) |
| `GET /api/session`, `/api/session/active` | die Liste enthält alle Sessions der geteilten `opencode.db`, auch anderer Server und Projekte; `active` nur die gerade laufenden dieses Prozesses |
| `/clear` getippt | Alias von `/new`: die Oberfläche geht auf den Startbildschirm, die neue Session entsteht beim nächsten Prompt, Agent und Modell bleiben |
| `agent_session` in `herdr agent list` | für opencode 2.0 `null`, vor und nach einem Prompt |
| `opencode.db` | Pfad unverändert (`opencode debug paths db`). Sessions von 2.0 stehen in `session_v2` (Spalten wie `session`, u. a. `id`, `directory`, `agent`, `model`, `time_created`, `time_updated`, `tokens_input/output/reasoning/cache_read/cache_write`, `cost`, dazu `time_idle` und `idle_outcome`; `model` ist JSON mit `id` und `providerID`, teils mit `variant` `default` oder `high`) und `session_message` (`id`, `session_id`, `type`, `seq`, `time_created`, `time_updated`, `data`; Indizes `(session_id, seq)` UNIQUE, `(session_id, type, seq)`, `(session_id, time_created, id)`, `(time_created)`). `type` ist `user`, `assistant`, `idle` oder `synthetic`; `data` trägt die Felder des Eintrags aus `GET /api/session/{S}/message` ohne `type`. Ein `assistant`-Eintrag ist ein Schritt, also ein Request: `agent`, `model` (`id`, `providerID`, `variant`; `id` stimmte bei allen 403 mit `session_v2.model` überein), `tokens` (`input`, `output`, `reasoning`, `cache.read`, `cache.write` — die Form des `step-finish` von 1.x; leer bei zwei Fehler-Einträgen), `cost`, `time.created`/`time.completed` (`streamed` nur bei 10 von 403), `finish` (`tool-calls`, `stop`, `error` oder fehlt), `snapshot`, `rawFinish`, `content` aus `text`, `reasoning` und `tool`, im Fehlerfall `finish: "error"` und `error` (`type`, `message`). Die Spalte `time_created` ist `data.time.created`, der Beginn des Schritts in ms. Keine Anbieter-Angabe und keine Generation-ID. Inhaltsteile: `text` `{type, text}` ohne Zeit; `reasoning` `{type, text, state, time: {created, completed}}`; `tool` `{type, id, name, state: {status, input, content, metadata, error}, time: {created, completed}, providerState}`, `status` `completed` oder `error`, Namen etwa `bash`, `lean-ctx_ctx_read`, `lean-ctx_ctx_tree`; ein gescheiterter Tool-Aufruf steht als `content[].state.error` im Eintrag (§5). `session`, `message` und `part` schreibt 2.0 nicht mehr; ihre Sessions stehen migriert in `session_v2` (Plan AB, Task 1, M9/M14) |
| Zeiten eines Schritts | `time.completed` des Eintrags ≈ spätestes `time.completed` seiner `tool`-Teile + 0,02 s: es schließt die Tool-Ausführung ein (Tool-Dauer p50 0,26 s, bis 600 s). `time.created` eines `tool`-Teils ≈ spätestes `time.completed` der `reasoning`-Teile (p50 −0,02 s). Von `time.created` des Schritts bis zu seinem ersten Inhaltsteil (≈ erstes Token) p50 1–5 s je Modell; zwischen zwei Schritten einer Session ≈ 0 s |
| tok/s aus `opencode.db` | nach der Regel aus §7.2, p50 (n): gemini-3.7-flash 242 (36), glm-5.3 220 (54), gpt-5.6-sol 136 (20), deepseek-v4.1-flash 125 (108), gemini-3.8-flash 321 (8). Etwa 55 % der Schritte bekommen einen Wert; die übrigen haben keinen `reasoning`-Teil. Über die ganze Schrittdauer (`completed − created`) p50 34–51, unbrauchbar. Unter 1.18.29: gemini-3.7-flash ≈ 250, deepseek-v4.1-flash ≈ 170 (§2.4) |
| Umgebung | gelesen werden `OPENCODE_CONFIG` und `OPENCODE_SERVER_PASSWORD` (Alias `OPENCODE_PASSWORD`, der Vorrang hat); die Oberfläche nimmt beide Passwort-Variablen aus der Umgebung ihrer Kinder |
| `herdr pane send-keys P ctrl-c` | `invalid_key: unsupported key ctrl-c`; `ctrl+c` und `C-c` gehen. `herdr._free_pane` auf `main` sendet `ctrl-c` |
| Oberfläche beenden | zweimal `ctrl+c` beendet sie; Herdr trägt den Agent danach aus `agent list` aus |
| Pane schließen | beendet einen `serve` im Vordergrund des Panes |
| `Model.Ref` | laut OpenAPI `{"id", "providerID", "variant"?}`; Sessions tragen `variant: "default"`; `opencode run --model` nimmt `provider/model#variant` |
| `opencode service status`, `service stop` | `status` antwortet `stopped` oder mit der URL des laufenden Service; `stop` beendet ihn |

Offen und in §10 gemessen: ob `serve` `OPENCODE_CONFIG` samt `options.provider` lädt und ob
`POST /api/location/reload` die Datei neu liest, wie er auf einen belegten Port reagiert, ob ein
Hintergrund-`serve` mit dem Pane endet, wo lean-ctx läuft und ob seine `agent_id` über den Ahnenbaum
des Panes auflösbar bleibt, wie lange `serve` bis 200 und die Oberfläche bis `idle` brauchen, welche
Form `GET /api/session/active` und ein Fehler in `GET /api/session/{S}/message` haben, und ob und wo
der erste Bootstrap eines Projekts mit Projekt-Plugin hängt (`2026-09-04-…-erststart-design.md`).

## 3. Speicher (`providers/store.py`)

**Ort:** `lean_ctx_data_dir()/lean-herdr/lean-herdr.db`. Die einzige Auflösung ist `store.path()`,
gebaut auf `orderlog.lean_ctx_data_dir()`; keine zweite Konstante daneben. `store.py` importiert nur
stdlib und `orderlog`.

**Rechte:** `lean-herdr/opencode/` entsteht mit Modus 0700, Datenbank, Passwort- und Config-Dateien
mit 0600.

**Betrieb:** `journal_mode = WAL`, `busy_timeout = 2000` ms für Schreiber, `PRAGMA user_version = 1`.
Jeder Zugriff öffnet eine kurze Verbindung; Schreibzugriffe laufen in einer Transaktion. `llm.py`
öffnet mit `mode=rw` ohne `c` (legt die Datei nie an), `busy_timeout = 200` ms, liest die
Soll-Rangfolge und schreibt je Request eine Zeile in `request_obs` (§7.2); jeder Fehler wird
verschluckt (§8; das Öffnen prüft §10, Mess-Task 3). Alle `REAL`-Zeitstempel (`started_at`, `fetched_at`, `written_at`, §7.1) sind
Epoch-Sekunden UTC.

```sql
CREATE TABLE endpoint (
  model TEXT NOT NULL, tag TEXT NOT NULL,
  provider_name TEXT, quantization TEXT, status INTEGER,
  prompt REAL, completion REAL, cache_read REAL, cache_write REAL, discount REAL,
  overrides_json TEXT,              -- pricing.overrides wie geliefert; NULL = keine
  uptime_30m REAL, uptime_1d REAL, throughput_p50 REAL, latency_p50_ms REAL,
  perf_requests INTEGER,            -- request_count der Textgenerierung; NULL ohne Workload-Block
  tools INTEGER NOT NULL, reasoning INTEGER NOT NULL, context_length INTEGER,
  fetched_at REAL NOT NULL,
  PRIMARY KEY (model, tag)
);
CREATE TABLE consumer_provider (    -- Soll-Rangfolge je (Verbraucher, Modell)
  consumer        TEXT NOT NULL,    -- opencode-Rolle oder 'llm:<slug>'
  model           TEXT NOT NULL,
  top_tag         TEXT NOT NULL,
  provider_json   TEXT NOT NULL,    -- das provider-Objekt, wie gesendet
  mix_json        TEXT NOT NULL,    -- Grundlage der Nachrechnung: Quelle, Anzahl Requests, Token-Anteile
  predicted_price REAL NOT NULL,    -- effektiver Mischpreis der Spitze beim Schreiben, $/M
  written_at      REAL NOT NULL,    -- seit wann diese Spitze Soll ist
  PRIMARY KEY (consumer, model)
);
```

`endpoint` wird je Modell in einer Transaktion ersetzt; `throughput_p50` und `latency_p50_ms` stammen
aus `perf_last_30m_by_workload.text_generation`, fehlt der Block, aus `throughput_last_30m` und
`latency_last_30m`. `consumer_provider` wird per Upsert geschrieben; eine Rolle behält ihre Zeilen
für andere Modelle, zwei Projekte mit derselben Rolle und verschiedenen Modellen überschreiben
einander also nicht. Die Tabellen von Teil D stehen in §7.1.

**Dateien** unter `lean_ctx_data_dir()/lean-herdr/opencode/`, aufgelöst nur über
`opencode.files_dir()` (gebaut auf `orderlog.lean_ctx_data_dir()`):
- `<role>.json` — erzeugte `OPENCODE_CONFIG` einer Rolle, Pfad `opencode.config_path(role)`, ganz
  geschrieben (`mkstemp` + `os.replace`), Inhalt ausschließlich
  `{"provider": {"openrouter": {"models": {"<slug>": {"options": {"provider": {…}}}, …}}}}` mit einem
  Block je `consumer_provider`-Zeile der Rolle. Jede geänderte Zeile schreibt die ganze Datei aus allen
  Zeilen der Rolle neu (`rank.refresh`), in derselben Schreibtransaktion (`BEGIN IMMEDIATE`: Zeile
  schreiben, alle Zeilen der Rolle lesen, Datei ersetzen, `COMMIT`) — zwei gleichzeitige `refresh`
  verlieren so keinen Block; eine Session nutzt nur den Block ihres Modells. `permission` und
  `mcp` verwaltet lean-ctx in den opencode-Configs; die Datei berührt sie nie. Ohne Zeile existiert sie
  nicht (unschädlich, §2.2). Gelesen wird sie vom Server des Panes beim Start (D28).
- `<agent>.secret` — das Passwort des Panes.
- `<agent>.session` — die ID der Session des laufenden bzw. letzten Auftrags: beim Start aus der
  API (§4.2), nach einem `/clear` aus `capture_session` (§4.4); `opencode.clear` löscht sie vor dem
  Tippen. Ganz geschrieben, 0600; `last_error` (§5) und `hooks.bind` (§7.2) lesen sie.

`observe.collect` löscht `.secret`- und `.session`-Dateien, deren mtime älter als `history_days` ist
(§7.2 Schritt 5); fehlt die Passwort-Datei eines noch laufenden Panes, gilt der Weg ohne Server (§5).

Die Auftragslogs liegen je Repo unter `lean-herdr/<repo>/orders` (§2.5); ein Repo namens `opencode`
teilte sich den Ordner mit diesen Dateien. Das wird hingenommen: die Namen kollidieren nicht
(`orders/` gegen `*.secret`, `*.session`, `*.json`), und jede Datei trägt 0600.

**Eine neuere Schema-Version** als der Code kennt, macht die Datenbank unbenutzbar: jeder Leser nimmt
den Fallback, `workspace check` meldet `store_version`.

## 4. Teil A: opencode-Server

Je opencode-Pane ein eigener `opencode serve` als Hintergrundjob der Pane-Shell; die Oberfläche hängt
sich als Client an und zeigt zuerst die Session, die lean-herdr über die API angelegt hat (D28, D29).
Der Server erbt die Umgebung des Panes: `OPENCODE_CONFIG` (§3), Profil, Rolle und Agentenname aus
`pane_split`, `PATH` aus TP2 und das Passwort. Werkzeuge und lean-ctx laufen im Server, nicht in der
Oberfläche (§10, Mess-Task 15). Schließt der Pane, endet mit der Shell auch der Server — zsh schickt
seinen Jobs beim Beenden ein SIGHUP. Überlebt ein Hintergrund-`serve` das Schließen doch (Mess-Task
15), hängt `serve_line` ein `trap "kill $! 2>/dev/null" EXIT HUP` an, das den Server mit der Shell
beendet. Danach lebt der Arbeiter wie in `2026-09-01-lean-herdr-design.md`: `/clear` zwischen zwei
Aufträgen, kein Neustart.

### 4.1 Vorbereitung

`opencode.prepare(agent, config) -> Launch` mit `env`, `setup`, `port`, `secret`:

1. Passwort über `secrets.token_urlsafe(24)` in `<agent>.secret` (0600).
2. Freier Port über `bind(("127.0.0.1", 0))` (`opencode.free_port()`).
3. `env = {"OPENCODE_CONFIG": str(config)}` für `pane_split`; `config` = `opencode.config_path(role)`,
   den `hooks.launch` übergibt (§6.5).
4. `setup = 'export OPENCODE_SERVER_PASSWORD="$(cat <shlex-quotierter Pfad von <agent>.secret>)"'`
   für `pane_run` nach dem Split — derselbe Weg wie TP2s `PATH`-Zusatz, als eigene Zeile nach ihr,
   beide vor dem Server. Scheitert eine der Zeilen: `pane_run_failed` wie in TP2. Das Passwort steht nie
   in `argv`, nie im `env` von `create_workspace` oder `pane_split` und nie im Scrollback.

`prepare` wirft nie: scheitert das Schreiben (`OSError`), kommt
`Launch(env={CONFIG_ENV: …}, setup="", port=0, secret="")`, und `start` meldet für opencode
`opencode_no_server`, ohne etwas zu starten — ohne Server kann die Oberfläche weder Agent noch Modell
wählen (D16, D29). `opencode.NO_SERVER = Launch(env={}, setup="", port=0, secret="")` ist die
Vorbelegung für claude. `prepare` schreibt nichts in die Datenbank; die `load_log`-Zeile öffnet
`hooks.launch` (§6.5).

### 4.2 Startweg

`opencode.start(herdr, name, launch, *, pane, agent_args, role, model, cwd, retry, verify_timeout_s,
**start_kwargs) -> dict` ersetzt den Aufruf von `herdr.start_agent` in `dispatch()` (neuer Pane) und in
`workspace.start_orchestrator()` (damit `workspace up` und `handle_bootstrap`); `start_kwargs` sind die
übrigen Argumente von `start_agent` (`kind`, Fristen, `blocked`), `name` ist der Herdr-Agentenname,
`role` der opencode-Agent.

- `kind = "claude"`: `start_agent(herdr, name, pane=pane, agent_args=agent_args, **start_kwargs)`,
  Antwort unverändert.
- `kind = "opencode"`:
  1. `launch.port == 0` → `{"ok": False, "error": "opencode_no_server"}`, nichts gestartet.
  2. `pane_run(pane, serve_line(port))` mit
     `serve_line(port) = "opencode serve --hostname 127.0.0.1 --port <port> > /dev/null 2>&1 &"`.
     Scheitert `pane_run`: `pane_run_failed`.
  3. `verify(port, secret, timeout_s)` = `GET /api/info` mit Basic-Auth bis HTTP 200, höchstens bis
     `verify_timeout_s` nach dem Tippen; mindestens ein Versuch, auch bei einer Frist ≤ 0.
  4. `session = Server(port, secret).create_session(agent=role, model=model_ref(model),
     directory=cwd)` mit der Frist `SESSION_TIMEOUT_S`: hier lädt der Server die `location` des
     Verzeichnisses samt Projekt-Plugin, also den Bootstrap, der in 1.x beim ersten Mal hing (D32).
  5. Scheitert Schritt 3 oder 4 und `retry=True`: `pane_run(pane, "kill %% 2>/dev/null")` beendet
     den Server dieses Versuchs (ohne Job wirkungslos) — ein abgebrochener Bootstrap wärmt das Projekt
     wie in 1.x —, dann neuer freier Port und Schritte 2 bis 4 noch einmal. Scheitert auch das, oder
     bei `retry=False` schon der erste Versuch: `opencode_no_server` (Schritt 3) bzw.
     `opencode_no_session` (Schritt 4). Die Oberfläche läuft zu diesem Zeitpunkt noch nicht; ein
     `free_pane` braucht es nicht.
  6. `<name>.session` schreiben (§3), dann `start_agent(herdr, name, pane=pane,
     agent_args=[*agent_args, "--server", "http://127.0.0.1:<port>", "--session", session],
     **start_kwargs)`. Die Fehler von `start_agent` (`agent_blocked` samt `dialog`,
     `agent_start_failed`, `opencode_stuck` mit eigenem zweiten Versuch) gehen unverändert zurück; bei
     Erfolg trägt die Antwort zusätzlich `session`.

Wo der Hänger beim ersten Bootstrap unter 2.0 sitzt — Server-Start, `create_session` oder Oberfläche
—, misst Mess-Task 17; `SESSION_TIMEOUT_S` kommt aus Mess-Task 13. Sitzt er woanders als in Schritt 4,
legt der Plan den zweiten Versuch dorthin.

`opencode.model_ref(model)`: `"openrouter/z-ai/glm-5.3"` → `{"providerID": "openrouter",
"id": "z-ai/glm-5.3"}` (am ersten `/` geteilt, ein `#<variante>` am Ende wird `"variant"`); leer oder
ohne `/` → `None`, die Session nimmt dann das Standardmodell des Servers (ein Orchestrator mit leerem
`model`). `dispatch.agent_args` liefert für opencode `[]`; `start_orchestrator` setzt weder `--agent`
noch `--model`.

`start_orchestrator` gibt `launch.env` nur an `pane_split`, nicht an `create_workspace`; das bisherige
`env` (Profil, Rolle) geht wie heute an beide.

| Aufrufer | Server oder erste Session scheitert |
|---|---|
| `dispatch()`, `workspace up` (`retry=True`) | zweiter Server auf neuem Port im selben Pane; scheitert auch er: `ok: false`, `opencode_no_server` bzw. `opencode_no_session` |
| Tastendruck (`handle_bootstrap`, `retry=False`) | kein zweiter Versuch; nur im Restbudget von `KEYSTROKE_READY_TIMEOUT_S`; Notification mit dem Fehler |

Reicht `KEYSTROKE_READY_TIMEOUT_S` für Server, erste Session und Oberfläche nicht (§10, Mess-Task 13),
hebt der Plan den Wert an, bevor er `handle_bootstrap` umstellt.

### 4.3 Wiederfinden

`opencode.server_for(herdr, agent, entry=None) -> Server | None`: Pane aus `entry` (dem Eintrag aus
`agent_list`, den der Aufrufer schon hat) oder aus einem eigenen `agent_list`; aus
`pane_process_info` der Vordergrundprozess, dessen `argv` `--server http://127.0.0.1:<port>` trägt,
daraus der Port; das Passwort aus `<agent>.secret`; die Session aus `<agent>.session`, falls vorhanden.
Fehlt Port oder Passwort, ist die Antwort `None`, sonst `Server(port, secret, session=S oder None)`.
Das `--session` im `argv` zeigt nur die erste Session und wird nicht gelesen: nach einem `/clear` ist es
veraltet. Eine Oberfläche an einem Server ohne unser Passwort bekommt 401: jede Methode liefert dann
`False` bzw. `None`, und §5 nimmt den Weg ohne Server.

### 4.4 Session erfassen

`opencode.capture_session(herdr, name, entry=None) -> str | None`: `srv = server_for(…)`; ohne Server
`None`. Sonst `srv.active()`: steht dort genau eine Session, schreibt die Funktion sie nach
`<name>.session` und gibt sie zurück; keine oder mehrere → `None`, die Datei bleibt. Der Server gehört
genau zu diesem Pane (D28), `active` nennt nur Sessions dieses Prozesses (§2.6): eine laufende Session
dort ist die des Auftrags.

`opencode.clear(herdr, kind, name)`: für opencode zuerst `<name>.session` löschen — die Session des
letzten Auftrags ist am Ende von dessen `await_task` gebunden (§7.2), und eine liegengebliebene Datei
führte `last_error` in den falschen Auftrag —, dann wie heute `agent_prompt(name, "/clear",
wait=False)` (H4). Für claude nur das Tippen.

`opencode.find_session(role, directory, since) -> str | None`: die jüngste Session in `session_v2`
von `opencode.db` (`mode=ro` ohne `immutable`, §2.6) mit `agent = role`, `directory = directory` und
`time_created ≥ since`; `None` bei fehlender, gesperrter oder fremd geformter Datenbank. Nur Fallback
für `last_error` (§5), nie für eine Bindung.

### 4.5 Client

`Server(port, secret, *, session=None, timeout_s=CALL_TIMEOUT_S)` spricht über `urllib` mit
Basic-Auth (`opencode:<passwort>`) mit `http://127.0.0.1:<port>`, Frist je Aufruf 5 s, wirft nie.

| Methode | Aufruf | Antwort |
|---|---|---|
| `info()` | `GET /api/info` | das JSON-Objekt oder `None` |
| `health()` | `info()` | `bool` |
| `create_session(*, agent, model, directory, timeout_s=SESSION_TIMEOUT_S)` | `POST /api/session {"agent", "model" (nur wenn nicht `None`), "location": {"directory"}}` | `data.id` oder `None` |
| `active()` | `GET /api/session/active` | Liste der Session-IDs oder `None` (Form aus Mess-Task 9) |
| `messages()` | `GET /api/session/{session}/message` | `data` als Liste oder `None`; ohne `session` `None` |
| `reload()` | `POST /api/location/reload` | `bool` (Antwort erst, wenn alle Orte neu gebaut sind, §2.6) |

### 4.6 Aufwärmen in `workspace init`

`initcmd._warm_opencode` bricht heute ein `opencode debug agent orchestrator` nach `WARM_TIMEOUT_S`
ab, damit der erste Start nicht am Plugin-Bootstrap hängt (`2026-09-04-…-erststart-design.md`). Unter
2.0 laufen `debug`-Befehle über den geteilten Hintergrund-Service und starten ihn (§2.6, `debug
config`); den soll lean-herdr nicht benutzen (D28, §12), und ob er den Pane-Server wärmt, ist offen.
Mess-Task 17 misst beides. Startet das Aufwärmen den Service, oder hängt der erste Start trotz
`warmed: true`, wärmt `init` stattdessen über denselben Weg wie ein Pane: ein Kindprozess
`opencode serve --hostname 127.0.0.1 --port <frei>` mit `cwd` = Wurzel und einem Zufallspasswort nur in
seiner Umgebung (nie in `argv`), `verify`, dann `create_session(agent=orchestrator, directory=Wurzel)`
mit der Frist `WARM_TIMEOUT_S` — der Abbruch ist wie in 1.x das Aufwärmen —, zuletzt den Kindprozess
beenden (SIGTERM, nach 3 s SIGKILL). Wirft nie; `warmed` meldet, ob der Server antwortete.

## 5. Teil B: bestehende Stellen

Nur `kind = "opencode"`; für `kind = "claude"` bleibt jede Stelle, wie sie ist. 2.0 lässt die
Oberfläche nicht fernsteuern, und nach `/clear` gibt es bis zum ersten Prompt keine Session: `/clear`,
Klingel und Inject bleiben deshalb der Tastendruck von heute (D12). Teil B erfasst die Session eines
Auftrags und sucht dort den Fehler.

| Stelle | Funktion | Server-Weg | ohne Server |
|---|---|---|---|
| `dispatch()`, Zweig „vorhandener Agent“ | `clear(herdr, kind, name)` (§4.4) | — | `<name>.session` löschen, `/clear` tippen (H4) |
| `await_task()`, Klingel | unverändert `agent_prompt(…, wait=False)` | — | — |
| `await_task()`, jede Runde nach der Klingel, bis erfasst | `capture_session(herdr, name)` | `GET /api/session/active` | nichts |
| `await_task()`, Frist abgelaufen | `last_error(herdr, kind, name, listing, root, *, role, rang_at)` | Session aus `<name>.session`, sonst `find_session(role, <Verzeichnis des Workers>, rang_at)`; `messages()` → `export.find_entry_error` | `export.session_error` über `session_message` in `opencode.db` mit derselben Session |
| `handlers.handle_inject` | unverändert `agent_prompt(…, wait=False)` | — | — |

`rang_at` ist die Wanduhrzeit der Klingel (Epoch-Sekunden); `find_session` fängt den Auftrag, der
scheitert, bevor eine Runde ihn als laufend sieht — etwa ein Modell, das kein Anbieter bedient.
`WAKE_PROMPT` und `find_error` bleiben unverändert; `find_error` findet den Fehler in der Form von 2.0
in der API und in `session_message` (Mess-Task 14, gemessen 2026-09-18). Für opencode geben `last_error`
und `export.session_error` die Einträge aber an `export.find_entry_error`, das `find_error` nur die
Fehlerschlüssel auf oberster Ebene jedes Eintrags zeigt (Final-Review von Plan AB): ein gescheiterter
Tool-Aufruf steht unter 2.0 als `content[].state.error` im Eintrag und ist kein Fehler des Agents.
Für claude liest `last_error` die Session wie heute aus dem Listing. `export.opencode_messages` liest
die Zeilen der Session aus `session_message` nach `seq` und gibt je Zeile `data` samt `type` aus der
Spalte zurück (die Form der API-Einträge). Es öffnet `opencode.db` mit `mode=ro` ohne `immutable=1`:
mit `immutable` liest SQLite die WAL-Datei nicht und sieht die jüngsten Nachrichten nicht (auf einer
WAL-Datenbank nachgestellt, 2026-09-18) — genau die des abgestürzten Auftrags, nach dessen Fehler
gesucht wird.

Die Blockade-Prüfung der Härtung bleibt, wo sie ist: vor `/clear` im Zweig „vorhandener Agent“ und in
jeder Runde von `await_task` vor der Klingel. `capture_session` liest nur und läuft nach dieser
Prüfung.

## 6. Teil C: Anbieterwahl

### 6.1 Konfiguration `[providers]`

Neuer Root-Schlüssel `providers` in `settings.ROOT_KEYS`, `ProvidersSettings` mit derselben Strenge
wie `ModelsSettings` (unbekannter Schlüssel, falscher Typ, Wert außerhalb des Bereichs →
`SettingsError`).

| Schlüssel | Typ, Bereich | Default |
|---|---|---|
| `auto` | bool | `false` |
| `max_age_min` | Zahl > 0; Abruf der Endpoints je Modell höchstens so oft | `10.0` |
| `min_uptime` | 0–100, 0 = keine Schwelle | `0.0` |
| `min_throughput_p50` | ≥ 0 tok/s, 0 = keine Schwelle | `0.0` |
| `max_latency_p50_s` | ≥ 0 s, 0 = keine Obergrenze | `0.0` |
| `quantizations` | Liste aus den OpenRouter-Werten | `["fp8", "mxfp8", "fp16", "bf16", "fp32", "unknown"]` |
| `switch_tolerance` | 0 ≤ t < 1 | `0.25` |
| `mix_sessions` | Ganzzahl ≥ 1 | `20` |
| `mix_input`, `mix_cache_read`, `mix_cache_write`, `mix_output` | je 0–1; Summe der drei Prompt-Anteile > 0 | `0.30`, `0.69`, `0.0`, `0.01` |
| `llm_mix_input`, `llm_mix_output` | je 0–1; `llm_mix_input` > 0 | `0.97`, `0.03` |
| `default_prompt_tokens` | Ganzzahl ≥ 0; Prompt-Tokens des Default-Requests (§6.3 Schritt 4) | `20000` |
| `max_price_factor` | 0 = aus, sonst ≥ 1 | `0.0` |
| `history_days` | Ganzzahl ≥ 1; Aufbewahrung von Teil D | `30` |
| `min_samples` | Ganzzahl ≥ 1; eigene Messungen, ab denen die Rückkopplung wirkt | `20` |
| `cost_factor_cap` | ≥ 1; Kappung des Kostenfaktors auf `[1/cap, cap]` | `2.0` |
| `drift_warn` | 0 < x < 1 | `0.2` |
| `fallback_warn` | 0–1 | `0.1` |

Das Template trägt den Block auskommentiert, mit Kopfzeile „needs an OpenRouter key“ und dem Hinweis,
dass OpenRouter selbst unter 95 % Uptime herabstuft. Der Management-Key für `/activity` (§7.2) kommt
nur aus `$OPENROUTER_MANAGEMENT_KEY`, nie aus der Config, aus `auth.json` oder `argv`.

`[providers]` liest, wer heute `[roles]` und `[llm]` aus derselben Datei liest (`dispatch.main`,
`workspace_up`, `handle_bootstrap`), und reicht `ProvidersSettings` als `providers_cfg` an `hooks`;
`RoleSettings` heißt weiter `settings`. Ein ungültiger Block ist wie jeder andere Fehler dieser Datei
`config_error` vor dem Start (der Tastendruck verhält sich dabei wie heute); D16 gilt für Gründe zur
Laufzeit.

### 6.2 Verbraucher

| Verbraucher | `consumer` | Modell | Pflichtparameter | Nachgerechnete Requests |
|---|---|---|---|---|
| opencode-Rolle | Rollenname | Modell, mit dem der Agent startet (`[roles.<role>].model`), nur mit Präfix `openrouter/`, ohne das Präfix | `tools` | `assistant`-Schritte (§7.2 Schritt 1) der letzten `mix_sessions` Sessions in `session_v2` von `opencode.db` mit `agent = <role>` |
| Commit-Generator, Judge | `llm:<slug>` | aufgelöstes `model` und `prereview_model` auf Datei-Ebene (config > Overlay > eingebauter Default), Slug wie konfiguriert | `reasoning` | `request_obs` mit `source = 'llm'` und `loader` = diesem `consumer` aus den letzten `history_days` (§7.1); sonst Default-Request aus `llm_mix_*` |

Ausgelassen: `kind = "claude"`, opencode-Rollen ohne Präfix `openrouter/`, ein Orchestrator mit
leerem `model`. Ein Modell, das nur über `$LEAN_HERDR_LLM_MODEL` kommt, hat keine Zeile und läuft
ohne `provider`-Objekt.

Eine Soll-Rangfolge gilt je (`consumer`, Modell): alle Agents einer Rolle mit demselben Modell teilen
sie, gleich unter welchem Namen (`builder`, `builder-feat-x`, `builder-plan-<slug>`) und in welchem
Projekt. `providers list|check|apply` gehen die Verbraucher der Config dieses Projekts durch — jede
Rolle mit `kind = "opencode"` und `openrouter/`-Modell, dazu die aufgelösten `[llm]`-Modelle; Zeilen
anderer Projekte bleiben unberührt. `model` ist in `consumer_provider`, `endpoint`, `load_log` und
`request_obs` immer der Slug ohne `openrouter/`; `hooks` entfernt das Präfix und eine Variante
(`#…`, §4.2) aus dem Modell des Agents.

### 6.3 Rangregel

`rank.rank(consumer, model)` liefert Rangliste und Soll-Kandidaten:

1. **Abruf:** Ist das jüngste `fetched_at` des Modells älter als `max_age_min` (oder `apply`):
   `GET /models/<slug>/endpoints` mit Key über `openrouter.request`, Frist 3 s, die Zeilen in
   `endpoint` ersetzen und `price_log` fortschreiben (§7.2). Sonst gilt der Bestand. Die Schritte 2–7
   laufen immer. Ein Tag kann mehrfach vorkommen (mehrere Deployments eines Anbieters); lean-herdr
   fasst sie zu einem Endpoint an der Stelle des ersten zusammen und nimmt die Leistungswerte des
   schlechteren — je Uptime-Fenster und beim Durchsatz den kleinsten, bei der Latenz den größten
   bekannten Wert, `perf_requests` als Summe, ein fehlender Wert zählt nicht —, Preise, `status` und
   alles Übrige vom ersten Eintrag.
2. **Pflichtfilter:** `supported_parameters` enthält den Pflichtparameter; `quantization` steht in
   `quantizations`.
3. **Schwellen:** Uptime ist `uptime_30m` und `uptime_1d`, soweit vorhanden, beide ≥ `min_uptime`;
   effektiver Durchsatz (§7.3: eigener p50 ab `min_samples`, sonst `throughput_p50`) ≥
   `min_throughput_p50`; `latency_p50_ms / 1000 ≤ max_latency_p50_s`. Fehlt jeder Messwert zu einer
   gesetzten Schwelle, ist sie nicht bestanden.
4. **Requests:** die Requests aus §6.2, je Request `at` (UTC), `input`, `cache_read`, `cache_write`
   und `output` (Ausgabe plus Reasoning). opencode: die letzten `mix_sessions` Sessions in
   `session_v2` (`mode=ro` ohne `immutable`) mit passendem `agent`,
   `json_extract(model, '$.providerID') = 'openrouter'` und `json_extract(model, '$.id') = <slug>`
   (`variant` spielt keine Rolle), nach `time_updated` absteigend, dann ihre Requests aus
   `session_message` wie in §7.2 Schritt 1 (`at` = Beginn des Schritts). Keine Requests oder
   Tokensumme 0 → ein Default-Request zum Zeitpunkt jetzt mit `P = default_prompt_tokens`
   Prompt-Tokens: opencode verteilt `P` im Verhältnis `mix_input : mix_cache_read : mix_cache_write`,
   normiert auf deren Summe, und setzt
   `output = P · mix_output / (mix_input + mix_cache_read + mix_cache_write)`; `llm:` setzt
   `input = P` und `output = P · llm_mix_output / llm_mix_input`. Mit `P = 0` ist der
   Default-Request leer: die Anteile im Mix sind 0, kein Endpoint hat einen Mischpreis, der Grund
   ist `no_candidate`.
5. **Mischpreis** (`pricing.py`): Je Request gelten die Basispreise, darüber in Reihenfolge jeder
   Eintrag aus `overrides_json`, dessen Bedingungen alle zutreffen — `min_prompt_tokens` <
   `input + cache_read + cache_write`; `at` im Fenster `[utc_start, utc_end)`, bei
   `utc_start > utc_end` über Mitternacht; UTC-Wochentag von `at` als englischer Name in Kleinbuchstaben
   (`monday` … `sunday`, wie in der OpenAPI) in `utc_days`, falls gesetzt.
   Spätere Einträge gewinnen je Preisschlüssel, fehlende Schlüssel erben. Ein Eintrag mit
   unbekanntem Bedingungsschlüssel zählt nicht (`unknown_override`). Preise in `overrides` gelten wie
   die Basispreise als rabattiert (§10, Mess-Task 7). Kosten je Request =
   `input·prompt + cache_read·cache_read_preis + cache_write·cache_write_preis + output·completion`;
   fehlt ein Cache-Preis, gilt der Prompt-Preis. Mischpreis = Σ Kosten / Σ Tokens, in $/M.
6. **Effektiver Mischpreis:** Mischpreis × Kostenfaktor des Endpoints (§7.3; ohne genug Messungen 1).
7. **Ergebnis:** Ein Kandidat, der Schritt 2 und 3 besteht, fällt als `degraded` heraus, wenn der
   kleinere vorhandene Wert von `uptime_30m` und `uptime_1d` unter 95 liegt, solange ein nicht
   degradierter übrig bleibt; sonst bleiben alle (nie `no_candidate`, D35). Für die übrigen gilt
   `score = effektiver Mischpreis / tps^w` (D33, D34). Aufsteigend nach Score, gleicher Score
   nach `status` absteigend
   (0 vor −2 vor −5, ohne `status` zuletzt), dann nach `tag`. Das
   `provider`-Objekt ist `{"order": [tags…], "allow_fallbacks": true, "quantizations": […]}`, dazu
   `"preferred_min_throughput": {"p50": x}` in tok/s und `"preferred_max_latency": {"p50": y}` in
   Sekunden, wenn die jeweilige Schwelle gesetzt ist, und bei `max_price_factor > 0`
   `"max_price": {"prompt": p, "completion": c}` = höchster Prompt- bzw. Completion-Preis der Tags in
   `order`, Preise aus `overrides` eingeschlossen, × Faktor, in $/M. Kein Endpoint übrig → Grund
   `no_candidate`.

### 6.4 Wechselregel

`should_switch(soll, kandidat) -> bool` mit `soll` = Zeile (`consumer`, Modell) in `consumer_provider`:

- keine Zeile → schreiben, ohne Vergleich;
- `soll.top_tag` besteht Filter oder Schwellen nicht mehr oder ist `degraded` → wechseln;
- `kandidat == soll.top_tag` → nicht wechseln;
- sonst bei `w = 0` wechseln, wenn effektiver Mischpreis(kandidat) < effektiver Mischpreis(soll.top_tag) **und**
  `durchsatz(kandidat) ≥ (1 − t)·durchsatz(soll.top_tag)` **und**
  `latency_p50(kandidat) ≤ (1 + t)·latency_p50(soll.top_tag)` mit `t = switch_tolerance` und
  `durchsatz` als effektivem Durchsatz (§7.3); fehlt einer der vier Messwerte, zählt die Bedingung
  als erfüllt (beide haben die Schwellen aus §6.3 schon bestanden);
- sonst bei `w > 0` wechseln, wenn `score(kandidat) ≤ (1 − t)·score(soll.top_tag)`; die Latenz
  zählt dann nicht, tps steckt schon im Score.

Ohne Wechsel bleibt die Spitze, auch wenn sich die Plätze dahinter verschoben haben. `refresh`
bildet das `provider`-Objekt dann mit ihr vorn und den übrigen Kandidaten in Rangfolge dahinter und
schreibt Zeile und `<role>.json` nur, wenn es vom gespeicherten abweicht (geänderter
`[providers]`-Block, ausgefallener Tag, verschobene Plätze): neues `provider_json`, `mix_json` und
`predicted_price`, `top_tag` und `written_at` bleiben. Laufende Worker lädt `hooks.reuse` weiter nur
bei geänderter Spitze nach (§6.5); ein `llm:`-Verbraucher behält dabei seine `load_log`-Zeile.

`refresh` meldet in dieser Reihenfolge, was es getan hat: `switched` (keine Zeile oder Wechsel),
`reordered` (Spitze gleich, `provider`-Objekt anders), `repriced` (beides gleich, aber
`predicted_price` der Spitze weicht um mindestens 1 % ab oder fehlte: nur die Zeile mit
`predicted_price` und `mix_json`, keine Datei, keine `load_log`-Zeile, `written_at` bleibt) oder
`unchanged`. Die Schwelle von 1 % hält eine neue Session, die den Mix nur wenig verschiebt, vom
Schreiben ab.

### 6.5 Abläufe

**`rank.refresh(consumer, model)`** = `observe.collect` ohne `/activity` (§7.2) + `rank` +
`should_switch` + bei Wechsel, geändertem `provider`-Objekt oder um mindestens 1 % bewegtem Preis
(§6.4): Zeile in `consumer_provider` schreiben; bei Wechsel oder geändertem `provider`-Objekt
zusätzlich für eine Rolle `<role>.json` aus allen Zeilen der Rolle neu schreiben (§3), bei
`llm:`-Verbrauchern mit Wechsel zusätzlich die `load_log`-Zeile wechseln; bei `repriced` nur die
Zeile. Ergebnis ein Grund (§8). `refresh` berührt keine laufende Instanz.

**Neuer opencode-Pane** (`dispatch`, `workspace up`): `hooks.launch(root, agent, role, model,
providers_cfg)` — bei `auto` `refresh(role, model)`, dann `opencode.prepare(agent,
opencode.config_path(role))`, dann schließt `load_log` die offene Zeile des Agents und öffnet eine
neue mit `role`, `model` und der Soll-Spitze zu diesem Zeitpunkt (oder `NULL`). Ohne
`openrouter/`-Modell nur `prepare`, kein `refresh`, keine `load_log`-Zeile. Danach §4.1 und §4.2:
Split mit `launch.env`, `pane_run` mit `PATH` (nur `dispatch`, falls `bin`, wie in TP2) und
`launch.setup`, `opencode.start` (Server, erste Session, Oberfläche). Der Server lädt die
Soll-Rangfolge beim Start.

**Tastendruck:** `hooks.launch` ohne `refresh`; §4.1 und §4.2 mit der vorhandenen Soll-Rangfolge.

**Wiederverwendeter Pane** (`dispatch()`, Zweig „vorhandener Agent“, nur `kind = "opencode"`):

1. Blockade-Prüfung der Härtung wie heute. Bei `agent_blocked` endet `dispatch` sofort, ohne einen
   der folgenden Schritte (D27).
2. `hooks.reuse(herdr, entry, role, model, providers_cfg, *, registry_path)` mit `entry` = Eintrag aus
   dem `agent_list`, den `dispatch` schon hat, und dem `registry_path`, den `dispatch()` wie heute für
   den Waiter auflöst (in Tests injiziert, sonst `default_registry_path()`) und durchreicht:
   1. Bei `auto`: `refresh(role, model)`.
   2. `soll` = Zeile (`role`, `model`) in `consumer_provider`, `ist` = offene `load_log`-Zeile des
      Agents. Fehlt `ist`, gilt `ist.top_tag` als `NULL`, und der Modellvergleich unten entfällt.
   3. Nachladen ist nötig, wenn `soll` existiert und `soll.top_tag ≠ ist.top_tag` — unabhängig von
      `auto`, auch nach `providers apply`.
      - `srv = opencode.server_for(herdr, agent, entry)` ist `None` → Grund `no_server`; kein
        Nachladen.
      - `ist.model ≠ model` → Grund `model_changed`; kein Nachladen (die Oberfläche arbeitet mit dem
        Modell ihrer ersten Session weiter, `/clear` übernimmt es); die Soll-Rangfolge wirkt beim
        nächsten Start.
      - sonst: aktuelle `agent_id` einmal über `join.resolve_agent_id` auflösen (Registry aus
        `registry_path` über `bus`), dann `srv.reload()`. Gelingt er: `load_log` wechselt die Zeile auf
        `soll.top_tag`, Grund `reloaded`, Rückgabe `exclude = <vorherige agent_id>` für den Waiter
        (`wait_for_agent_id(…, exclude=…)`, neuer Parameter), der nur eine andere `agent_id` nimmt —
        nur, wenn Mess-Task 16 zeigt, dass lean-ctx beim Reload neu startet; sonst entfällt `exclude`.
        Scheitert er: Grund `reload_failed`, `load_log` unverändert, beim nächsten Dispatch neuer
        Versuch.
3. `opencode.clear(herdr, req.kind, name)` (§4.4): `<name>.session` löschen, `/clear` tippen. Die
   Reihenfolge ist Absicht: `reload` antwortet erst, wenn die Orte neu gebaut sind, und die neue
   Session nach `/clear` beginnt mit den neuen Diensten.

`exclude` sichert das Fenster, bevor der alte MCP-Prozess endet; danach verwirft
`join.resolve_agent_id` dessen Eintrag ohnehin.

Liest `reload` die Datei nicht neu (Mess-Task 16), plant ein Nachtrag zu Plan C stattdessen einen
neuen Server auf neuem Port: Oberfläche beenden (`free_pane`), `serve_line` auf neuem Port, `verify`,
den alten Server erst danach beenden, erste Session anlegen und die Oberfläche mit `--server` und
`--session` neu starten (D31).

**`workspace up`:** bei `[providers].auto` `hooks.refresh_llm` = `refresh` für die `llm:`-Verbraucher — unabhängig von
`[models].auto`, also nicht hinter dessen frühem Rücksprung — und danach `observe.collect` mit
`/activity` (§7.2).

**`llm.py`:** nach der Auflösung des Modells `store.read_provider("llm:<slug>", <slug>)`; vorhanden →
Feld `provider` im Request; jeder Fehler → kein Feld. Nach der Antwort `store.record_llm_request`
(§7.2). `llm.py` importiert aus dem Unterpaket nur `lean_herdr.providers.store`, im Aufruf, und nie
`opencode.py` (§1.3).

**`checkcmd`:** eine Zeile `hooks.check(root)` liefert die Warnungen aus §8 (fehlender Key,
`store_version`).

**Rückmeldung:** `dispatch`, `start_orchestrator` und `workspace up` tragen einen zusätzlichen
Schlüssel `providers` mit `{"refresh": <Grund>, "reload": <Grund oder null>, "top": <tag oder null>}`;
er ändert `ok` nie (D16).

### 6.6 CLI

`lean-herdr providers list|check|apply`, eine JSON-Zeile auf stdout, Exit immer 0 (wie `models`);
neuer Eintrag `cli.VERBS["providers"] = "lean_herdr.providers.cli"`. Die Befehle gehen die
Verbraucher dieses Projekts durch (§6.2). Nur der Betreiber ruft sie: die Allowlists in
`opencode.jsonc` und `.claude/settings.json` bekommen keinen Eintrag, kein Agent darf sie aufrufen.

| Befehl | Wirkung |
|---|---|
| `list` | `observe.collect` mit `/activity`; je Verbraucher die Rangliste mit Mischpreis, effektivem Mischpreis, Messwerten, `status` und Ausschlussgrund, dazu Kennzahlen und Warnungen (§7.3, §7.4); schreibt keine Soll-Rangfolge |
| `check` | `observe.collect` mit `/activity`; je Verbraucher, ob `should_switch` wechseln würde, ob Soll und Ist eines laufenden Panes abweichen, `consumer_provider.predicted_price` gegen den effektiven Mischpreis der Spitze jetzt, und die Warnungen aus §7.4; schreibt keine Soll-Rangfolge |
| `apply` | `observe.collect` mit `/activity`, dann je Verbraucher `refresh` mit erzwungenem Abruf, unabhängig von `auto` und `max_age_min` — samt `should_switch` und `load_log`-Wechsel für `llm:`-Verbraucher; schreibt Soll-Rangfolgen und Config-Dateien; laufende Panes laden bei ihrer nächsten Wiederverwendung nach (§6.5 Schritt 2.3) |

## 7. Teil D: Verlauf, Ist-Abgleich und Rückkopplung

Teil D hält fest, was die Rangliste vorhergesagt hat und was tatsächlich eintrat, und korrigiert damit
die Messwerte der Endpoints, die Spitze waren (D19–D23). Module: `providers/pricing.py` (ohne Ein- und
Ausgabe: geltende Preise, Kosten eines Requests, Mischpreis; auch für §6.3) und `providers/observe.py`
(Erfassung, `/activity`, Kennzahlen, Warnungen). `providers/store.py` bekommt die Lese- und Schreibfunktionen
dazu.

### 7.1 Tabellen

Gleiche Datenbank, gleiche `user_version = 1`: v1.0 ist nie ausgeliefert worden. Alle `REAL`-Zeitstempel
sind Epoch-Sekunden UTC; nur `ingested_until` ist wie `session_message.time_created` in Millisekunden.

```sql
CREATE TABLE price_log (            -- Änderungsprotokoll der Preise, keine Zeile je Abruf
  model TEXT NOT NULL, tag TEXT NOT NULL,
  first_seen REAL NOT NULL, last_seen REAL NOT NULL,
  prompt REAL, completion REAL, cache_read REAL, cache_write REAL,
  discount REAL, overrides_json TEXT,
  PRIMARY KEY (model, tag, first_seen)
);
CREATE TABLE load_log (             -- welche Spitze ein Lader wann geladen hatte; offene Zeile = Ist
  loader          TEXT NOT NULL,    -- Agentenname oder 'llm:<slug>'
  role            TEXT,             -- Rolle des Agents; NULL bei 'llm:<slug>'
  model           TEXT NOT NULL,
  top_tag         TEXT,
  loaded_at       REAL NOT NULL,
  ended_at        REAL,             -- NULL = aktuell
  PRIMARY KEY (loader, loaded_at)
);
CREATE TABLE session_bind (         -- opencode-Session → Herdr-Agent
  session_id     TEXT PRIMARY KEY,
  agent          TEXT NOT NULL,
  bound_at       REAL NOT NULL,
  ingested_until INTEGER NOT NULL DEFAULT 0  -- session_message.time_created (ms) des zuletzt übernommenen Requests
);
CREATE TABLE request_obs (          -- ein beobachteter Request
  source         TEXT NOT NULL,     -- 'opencode' | 'llm'
  ref            TEXT NOT NULL,     -- session_message.id | OpenRouter-Generation-ID
  loader         TEXT NOT NULL,     -- Agentenname oder 'llm:<slug>' (wie load_log)
  model          TEXT NOT NULL,
  tag            TEXT,              -- Spitze aus load_log zum Zeitpunkt at
  provider_name  TEXT,              -- nur llm: wer tatsächlich bedient hat
  at             REAL NOT NULL,     -- Epoch-Sekunden UTC; opencode: Beginn des Schritts
  input INTEGER, cache_read INTEGER, cache_write INTEGER, output INTEGER,
  tps            REAL,              -- nur opencode: Näherung (§7.2); llm: leer
  predicted_cost REAL,              -- Kosten zum Preis von tag zum Zeitpunkt at (§6.3 Schritt 5)
  actual_cost    REAL,              -- nur llm: usage.cost
  PRIMARY KEY (source, ref)
);
CREATE TABLE activity_day (         -- nur mit $OPENROUTER_MANAGEMENT_KEY
  date TEXT NOT NULL, model TEXT NOT NULL, provider_name TEXT NOT NULL,
  requests INTEGER, usage REAL, fetched_at REAL NOT NULL,
  PRIMARY KEY (date, model, provider_name)
);
```

### 7.2 Erfassung

| Anlass | Schreiber | Wirkung |
|---|---|---|
| Endpoint-Abruf (§6.3 Schritt 1) | `rank` → `store` | je Tag: Preise, `discount` und `overrides_json` gleich der jüngsten `price_log`-Zeile → deren `last_seen` fortschreiben; sonst neue Zeile |
| Start (`hooks.launch`, §6.5), `reloaded` (§6.5), Wechsel eines `llm:`-Verbrauchers in `refresh` | `hooks` bzw. `rank` → `store` | offene `load_log`-Zeile des Laders schließen (`ended_at`), neue öffnen |
| `await_task` endet (jeder Ausgang, `hooks.bind` in einem `finally`), nur `kind = "opencode"` | `dispatch` → `hooks.bind` → `store.bind_session` | die Session aus `<agent>.session` (beim Start aus der API, sonst von `capture_session` in einer Runde dieses Wartens, §4.4); Upsert; ohne Datei nichts. Die Datenbank öffnet `bind` wie `llm.py` mit `mode=rw` ohne `c`, wartet aber `WRITER_BUSY_MS` (Änderung v1.7): gibt es sie nicht (kein `[providers]`, kein `openrouter/`-Modell), bindet es nichts und legt sie nicht an. Kein `agent list`, keine Herdr-`agent_session` (§2.6), nie `find_session` |
| Antwort in `llm.complete` | `llm` → `store.record_llm_request` | `request_obs` mit `source = 'llm'`, `ref` = Antwort-`id`, `loader = 'llm:<model>'`, `model` = Slug, `at` = Zeitpunkt der Antwort, `provider_name` = `provider`, `cache_read` = `usage.prompt_tokens_details.cached_tokens` (fehlt es: 0), `input` = `usage.prompt_tokens` − `cache_read`, `cache_write` = 0, `output` = `usage.completion_tokens`, `actual_cost` = `usage.cost`; `tps`, `tag` und `predicted_cost` bleiben leer. `tps` bleibt leer, weil die messbare Dauer die Wartezeit bis zum ersten Token enthält. Rückgabe von `complete` unverändert |
| `refresh`, `workspace up`, `providers list`, `check`, `apply` | `observe.collect` | siehe unten |

`observe.collect(with_activity)`:

1. **opencode:** Für jede Session in `session_bind` ihre Requests aus `opencode.db` (`mode=ro` ohne
   `immutable`, wie `export.opencode_messages`, §5): Zeilen in `session_message` mit
   `type = 'assistant'`, gesetztem `data.time.completed`, nicht leerem `data.tokens`
   (`data.tokens.input` vorhanden) und `time_created > ingested_until`, nur bei `session_v2.model` mit `providerID` `openrouter`. Ein
   Schritt, der noch läuft, zählt nicht; die Schritte einer Session laufen nacheinander, ein unfertiger
   ist also der jüngste seiner Session und wird beim nächsten `collect` übernommen. Je Request eine
   Zeile in `request_obs`: `ref` = `session_message.id`, `loader` = Agent, `model` = Slug,
   `at` = `time_created / 1000` (Beginn des Schritts; unter 1.x war es das Ende), Tokens aus
   `data.tokens` (`output` = Ausgabe plus Reasoning), `tag` aus der `load_log`-Zeile des Agents mit
   `model` = Slug, die `at` enthält. `tps` = `output` / (Ende − Beginn) des Schritts in Sekunden;
   Beginn = frühestes `time.created` seiner `reasoning`-Teile, sonst `time.streamed`; Ende = spätestes
   der `time.completed` seiner `reasoning`-Teile und der `time.created` seiner `tool`-Teile, ohne
   `tool`-Teile `time.completed` des Eintrags — der schließt die Tool-Ausführung ein (§2.6). Ohne
   Beginn, unter 20 Ausgabetokens oder 0,2 s bleibt `tps` leer. Danach `ingested_until` auf
   `time_created` des zuletzt übernommenen Requests fortschreiben.
2. **llm:** Zeilen ohne `tag` bekommen die Spitze der `load_log`-Zeile von `llm:<model>` mit gleichem
   `model`, die `at` enthält.
3. **Vorhersage:** Zeilen ohne `predicted_cost` bekommen die Kosten nach §6.3 Schritt 5 mit der
   `price_log`-Zeile von `tag`, die zum Zeitpunkt `at` galt (jüngste mit `first_seen ≤ at`). Ohne
   `tag` oder Preis bleibt der Wert leer.
4. **Activity:** nur mit `with_activity` und `$OPENROUTER_MANAGEMENT_KEY`, höchstens einmal je
   UTC-Tag (jüngstes `fetched_at` vor dem heutigen UTC-Tag): `GET /activity`, Frist 3 s, `activity_day`
   je Datum ersetzen; Zeilen mit gleichem (Datum, Modell, `provider_name`) werden summiert.
   `refresh` ruft `collect` ohne `with_activity` — ein Dispatch wartet nie auf `/activity`.
5. **Aufräumen:** `request_obs`, `activity_day` und `session_bind` älter als `history_days`,
   geschlossene `load_log`-Zeilen mit `ended_at` älter als `history_days`, offene eines Agents (`role`
   gesetzt) mit `loaded_at` älter als `history_days` und ohne `request_obs` seit `history_days` (Agents
   beendeter Pläne) — offene Zeilen von `llm:<slug>` bleiben, weil nur ein Wechsel sie neu öffnet;
   aus `price_log` Zeilen mit `last_seen` älter als `history_days`, außer der jüngsten je (Modell, Tag);
   `<agent>.secret`- und `<agent>.session`-Dateien mit mtime älter als `history_days` (§3).

Ungebundene Sessions (interaktives opencode, der Orchestrator, Aufträge, deren Session weder beim
Start noch über `capture_session` bekannt wurde) werden nicht erfasst. Eine Latenz wird nicht gemessen
(§2.4, §12), auch nicht aus dem Abstand zwischen `time.created` eines Schritts und seinem ersten
Inhaltsteil unter 2.0 (§2.6).

### 7.3 Kennzahlen und Rückkopplung

`observe.measures(model, tag)` über `request_obs` und `activity_day` der letzten `history_days`:

| Kennzahl | Berechnung |
|---|---|
| `tps_own`, `n_tps` | Median und Anzahl von `request_obs.tps` mit diesem `model` und `tag`; Zeilen mit leerem `tps` (§7.2) zählen nicht |
| `cost_factor`, `n_cost` | Σ Ist / Σ Vorhersage über zwei Quellen. Saubere Tage (§7.4), deren `request_obs` dieses Tag tragen: Ist = Σ `usage` des Modells an diesem Datum, Vorhersage = Σ `predicted_cost` aller `request_obs` des Modells an diesem Datum (beide Quellen), Anzahl = deren Requests. Alle übrigen Tage: `llm`-Zeilen dieses Tags mit `actual_cost` und `predicted_cost`, je Zeile ein Request — an einem sauberen Tag zählen sie nur über den Tag. Σ Vorhersage = 0 → kein Faktor |
| `fallback_share` | Saubere Tage: Anteil der `requests` der `/activity`-Zeilen, deren `provider_name` weder gleich dem Tag noch normalisiert gleich `endpoint.provider_name` des Tags ist (`/activity` nennt den Tag, Änderung v1.6). Alle übrigen Tage: Anteil der `llm`-Zeilen dieses Tags mit anderem `provider_name`; Zeilen ohne `provider_name` zählen nicht. Beides nach Requests gewichtet; an einem sauberen Tag zählen `llm`-Zeilen nur über den Tag. Anbieter-Namen aus Chat-Antwort, Endpoint und `/activity` werden normalisiert verglichen (Kleinbuchstaben, nur `a–z` und `0–9`: `GMICloud` = `GMI Cloud`; §10, Mess-Task 11) |
| `discount_since` | ist der `discount` der jüngsten `price_log`-Zeile > 0: `first_seen` der ältesten Zeile der ununterbrochenen Folge mit genau diesem `discount`; sonst leer |
| `discount_ended(seit)` | eine `price_log`-Zeile des Tags mit `first_seen` > `seit` hat einen kleineren `discount` als ihre Vorgängerin |

Wirkung auf die Rangregel:

- **Durchsatz:** `n_tps ≥ min_samples` → `tps_own` ist der effektive Durchsatz in §6.3 Schritt 3 und
  §6.4; sonst `throughput_p50`.
- **Preis:** `n_cost ≥ min_samples` → effektiver Mischpreis = Mischpreis ×
  `clamp(cost_factor, 1/cost_factor_cap, cost_factor_cap)`; sonst Faktor 1.
- Ausweichen bekommt keinen eigenen Aufschlag: die Ist-Kosten enthalten die ausgewichenen Requests,
  der Faktor bildet sie ab.
- Messwerte entstehen nur für Endpoints, die Spitze waren. Die Rückkopplung korrigiert eine aktuelle
  oder frühere Spitze, nie einen ungenutzten Kandidaten; er behält die OpenRouter-Werte.

### 7.4 Saubere Tage, Warnungen, Ausgabe

Ein UTC-Datum ist für ein Modell **sauber**, wenn alle Bedingungen gelten: Für (Datum, Modell) gibt es
Zeilen in `activity_day` — das heutige Datum ist also nie sauber, ohne `$OPENROUTER_MANAGEMENT_KEY`
kein Datum. `opencode.db` ist lesbar, und jede Session in `session_v2` mit diesem Modell (`providerID`
`openrouter`) und einem Request (§7.2 Schritt 1) an diesem Datum steht in `session_bind`. Jede
`request_obs`-Zeile des Modells an diesem Datum hat `tag` und `predicted_cost`, und alle tragen
dasselbe `tag`. Der erste Tag des Fensters (`history_days` zurück) ist nie sauber: er ist nur
angeschnitten, und seine frühen Requests fehlen in `request_obs`. Nutzung desselben Keys außerhalb
dieses Rechners bleibt unsichtbar (§15); Sessions des Orchestrators und interaktive opencode-Sessions
mit demselben Modell machen ein Datum unsauber (§12).

Warnungen gelten je Verbraucher (`consumer`, Modell) für die aktuelle Soll-Spitze und die Spitzen der
letzten `history_days` aus den `load_log`-Zeilen seiner Lader (bei einer Rolle: gleiche `role`, bei
`llm:` gleicher `loader`; jeweils gleiches Modell). Sie stehen nur in `providers list` und `check` und
ändern weder Rangfolge noch `ok`:

| Grund | Bedingung |
|---|---|
| `cost_drift` | `n_cost ≥ min_samples` und abs(`cost_factor` − 1) > `drift_warn` |
| `tps_drift` | `n_tps ≥ min_samples`, `throughput_p50` vorhanden und abs(`tps_own` / `throughput_p50` − 1) > `drift_warn` |
| `fallback_share` | `fallback_share` > `fallback_warn` |
| `discount_ended` | `discount_ended(seit)` der aktuellen Soll-Spitze mit `seit` = `consumer_provider.written_at` |

`providers list` nennt je Endpoint zusätzlich `mix_price`, `effective_price`, `cost_factor`, `n_cost`,
`tps_openrouter`, `perf_requests`, `tps_own`, `n_tps`, `fallback_share`, `discount`, `discount_since` und
`unknown_override`; je Verbraucher `warnings` und `activity` (`ok`, `no_management_key` oder
`activity_failed`).

## 8. Fehlerbild

| Situation | Grund | Verhalten |
|---|---|---|
| `llm.py`: Datenbank fehlt, gesperrt, fremde Version | — | kein `provider`-Objekt, keine Aufzeichnung, keine Ausnahme |
| `auto = false` (außer `apply`) | `auto_off` | kein `refresh` |
| Soll unverändert | `unchanged` | nichts geschrieben |
| Soll gewechselt oder neu | `switched` | Zeile und Config-Datei geschrieben; bei `llm:` die `load_log`-Zeile |
| Spitze gleich, `provider`-Objekt anders | `reordered` | Zeile und Config-Datei geschrieben, `written_at` bleibt; bei `llm:` nur die Zeile |
| Spitze und Objekt gleich, Preis um ≥ 1 % bewegt | `repriced` | nur die Zeile (`predicted_price`, `mix_json`) |
| kein Key | `no_key` | nichts geschrieben |
| Netz-, HTTP- oder Parsefehler beim Abruf | `no_endpoints` | Bestand bleibt; Rangliste aus dem Bestand, falls vorhanden |
| kein Endpoint besteht | `no_candidate` | Soll bleibt |
| Datenbank nach `busy_timeout` belegt | `store_busy` | Soll bleibt, Start läuft weiter |
| Nachladen ohne Server | `no_server` | Soll bleibt, wirkt beim nächsten Start |
| Modell der Oberfläche weicht ab | `model_changed` | kein Nachladen; die Soll-Rangfolge wirkt beim nächsten Start |
| `POST /api/location/reload` scheitert | `reload_failed` | `load_log` unverändert, Versuch beim nächsten Dispatch |
| Agent blockiert (Härtung) | `agent_blocked` | wie heute; kein `refresh`, kein Nachladen, weder Server- noch Tastendruck-Weg (D27) |
| `pane_run` für Passwort oder Server scheitert | `pane_run_failed` | wie TP2: kein Agent im Pane |
| Passwort-Datei fehlt (aufgeräumt), Oberfläche ohne `--server` oder Server antwortet 401 | — | Weg ohne Server (§5); beim Nachladen `no_server` |
| `prepare` scheitert (Passwort-Datei nicht schreibbar) | `opencode_no_server` | `ok: false`, nichts gestartet |
| Server antwortet zweimal nicht (`dispatch`, `workspace up`) | `opencode_no_server` | `ok: false`; die Oberfläche wurde nicht gestartet |
| erste Session scheitert zweimal (`dispatch`, `workspace up`) | `opencode_no_session` | `ok: false`; die Oberfläche wurde nicht gestartet |
| Server oder erste Session scheitert (Tastendruck) | `opencode_no_server` bzw. `opencode_no_session` | Notification, kein Agent |
| keine andere `agent_id` bis zur Frist | `no_agent_id` | wie heute |
| `workspace check` bei `[providers].auto = true` | — | meldet fehlenden Key und `store_version` |
| `opencode.db` fehlt, gesperrt oder ohne erwartete Tabellen und Spalten | `no_sessions` | Nachrechnung mit Default-Request; `collect` übernimmt nichts aus opencode; kein Datum ist sauber |
| kein `$OPENROUTER_MANAGEMENT_KEY` | `no_management_key` | kein `/activity`; Kostenfaktor nur aus `llm`-Zeilen; Info, keine Warnung |
| Netz-, HTTP- oder Parsefehler bei `/activity` | `activity_failed` | Bestand bleibt; neuer Versuch beim nächsten Anlass mit `with_activity` |
| Aufzeichnung in `llm.py` scheitert | — | Rückgabe unverändert; der Request fehlt in `request_obs` |
| `provider` fehlt in der Antwort | — | Zeile ohne `provider_name` |
| `provider_name` gehört zu keinem Endpoint des Modells | — | zählt als ausgewichen |
| `override` mit unbekannter Bedingung | `unknown_override` | Eintrag zählt nicht; `list` nennt Modell und Tag |
| keine `load_log`-Zeile zum Zeitpunkt eines Requests | — | `tag` und `predicted_cost` leer; die Zeile zählt für keine Kennzahl und macht ihr Datum unsauber |
| Session eines Auftrags nicht erfasst (Auftrag endete vor der ersten Runde, kein Server) | — | keine Bindung; `last_error` sucht über `find_session` |

## 9. Tests

Tests für `providers/` liegen in `tests/providers/test_<modul>.py` (mit `__init__.py`), für
`opencode.py` in `tests/test_opencode.py`.

- `store`: temporäres Datenverzeichnis über `LEAN_CTX_DATA_DIR`; Schema samt §7.1, Upsert je
  (`consumer`, Modell), Ersetzen je Modell, belegte Datenbank mit zwei Verbindungen, fremde `user_version`, Dateirechte 0600/0700, Leser
  mit `mode=rw` ohne Anlegen; `price_log` ohne neue Zeile bei gleichen Preisen, mit neuer Zeile bei
  geändertem `discount` oder `overrides_json`; `load_log` schließt und öffnet; `bind_session` als
  Upsert; `record_llm_request` legt die Datei nicht an und verschluckt eine belegte Datenbank;
  Aufräumen behält die jüngste `price_log`-Zeile je (Modell, Tag).
- `pricing`: Tabellentests für die geltenden Preise — `min_prompt_tokens` erst bei echt größer,
  Zeitfenster halboffen und über Mitternacht, `utc_days` mit und ohne Fenster, spätere Einträge
  gewinnen je Schlüssel, fehlende Schlüssel erben, unbekannte Bedingung zählt nicht; Kosten mit
  fehlendem Cache-Preis; Mischpreis über mehrere Requests; Default-Request aus `mix_*` und
  `llm_mix_*`. Fixture qwen3-coder/`alibaba/opensource` vom 2026-09-15.
- `rank`: Fixtures aus den Messungen von §2 (deepseek-v3.2 mit und ohne Key, GLM 4.6 mit
  `status` −2/−5, gemini-3.8-flash mit Tier-Endpoints, ein Endpoint mit `perf_last_30m_by_workload`);
  eine Fixture-`opencode.db` mit `session_v2` und `session_message` in der Form von 2.0 (§2.6, auch
  `model` mit und ohne `variant`); Tabellentests für Abruf nur bei
  veralteten Daten, Filter, Schwellen mit effektivem Durchsatz, fehlende Messwerte, Nachrechnung,
  effektiver Mischpreis mit gekapptem Faktor, `should_switch` (keine Zeile für ein neues Modell der
  Rolle), `max_price` bei `max_price_factor` 0 und > 0, Einheiten (`preferred_max_latency` in s),
  `no_key`, `no_candidate`; dieselbe Rolle mit zwei Modellen (zwei Projekte): zwei Zeilen, eine
  `<role>.json` mit zwei Blöcken, ein Wechsel schreibt die Datei aus allen Zeilen der Rolle neu.
- `observe`: dieselbe Fixture-`opencode.db`; nur gebundene Sessions, Wasserstand `ingested_until`,
  ein laufender Schritt (ohne `time.completed`) erst beim nächsten `collect` übernommen, `tag` aus
  `load_log`, `predicted_cost` aus der `price_log`-Zeile zum Zeitpunkt, tok/s-Näherung (Beginn aus
  `reasoning` oder `time.streamed`, ohne Beginn leer; Ende mit und ohne `tool`-Teile) mit den Grenzen
  20 Tokens und 0,2 s; `llm`-Zeilen bekommen `tag`; `/activity`-Fixture (datiert) mit zwei
  Endpoints desselben `provider_name`, höchstens ein Abruf je UTC-Tag, keiner ohne Key oder ohne
  `with_activity`; saubere und unsaubere Tage (ohne `activity_day`-Zeilen, heute, mit leerem `tag`, bei unlesbarer
  `opencode.db`); `session_message.time_created` in ms gegen Zeitstempel in Sekunden; `tag` nur aus
  `load_log`-Zeilen desselben Modells; `cost_factor` mit `min_samples`, Kappung und
  Σ Vorhersage 0; `fallback_share`; `discount_since`, `discount_ended` ab `written_at`; alle Warnungen
  aus §7.4 je (`consumer`, Modell); Aufräumen nach `history_days` samt offener `load_log`-Zeilen von
  Agents ohne Requests (nie `llm:`) und `.secret`- und `.session`-Dateien nach mtime.
- `hooks`: `launch` öffnet `load_log` mit `role` und Soll-Spitze, ohne `openrouter/`-Modell keine
  Zeile; `reuse` vergleicht Soll (`role`, Modell) mit der offenen `load_log`-Zeile, fehlendes Ist,
  `model_changed`, `no_server`, `reload()` nur beim Nachladen, `reloaded` samt `load_log`-Wechsel,
  `reload_failed`, `exclude` nur bei `reloaded` (und nur, wenn Mess-Task 16 eine neue `agent_id`
  zeigt); `bind` liest `<agent>.session` und bindet; `check`; keine Funktion wirft.
- `opencode`: Client gegen einen `http.server` im Thread (Basic-Auth, `info`, `create_session` samt
  Body mit und ohne Modell und eigener Frist, `active`, `messages`, `reload`, Fristen); `model_ref`;
  `serve_line`; `server_for` mit `process-info`-Fixtures (`--server`, fremder Host, `--session` im
  `argv` wird nicht gelesen), Session aus `<agent>.session`, `entry` ohne eigenen `agent list`,
  fehlender Passwort-Datei und 401; `start`: claude unverändert, opencode tippt `serve_line`,
  `verify` und erste Session vor dem Start der Oberfläche, zweiter Versuch mit `kill %%` und neuem
  Port nach schweigendem Server und nach gescheiterter Session, keiner bei `retry=False`,
  `port == 0` → `opencode_no_server` ohne `pane_run`, `opencode_no_session`, `agent_args` mit
  `--server` und `--session`, `<name>.session` geschrieben, `agent_blocked`, `agent_start_failed` und
  `opencode_stuck` unverändert; `capture_session` mit keiner, genau einer und zwei laufenden Sessions;
  `clear` löscht die Session-Datei nur für opencode und tippt `/clear` ohne `--wait`; `find_session`
  gegen eine Fixture-`opencode.db` mit `session_v2` (Rolle, Verzeichnis, Zeitgrenze, fehlende
  Datenbank); `last_error` mit Server, mit Datei, mit `find_session`, ohne Server über
  `session_message`, und `kind = "claude"` ohne `server_for`; `setup` enthält den Pfad, nie das
  Passwort.
- `herdr`: `free_pane` sendet `ctrl+c`.
- `dispatch`: Herdr-Doubles aus `tests/doubles.py` — `env` ohne Passwort, `pane_run` erst mit `PATH`
  (falls `bin`), dann mit `setup`, dann `serve_line`; `agent_args` für opencode leer, die Oberfläche
  startet mit `--server` und `--session`; zweiter Versuch nach schweigendem Server mit neuem Port;
  Wiederverwendung: `/clear` getippt, Session-Datei vorher gelöscht; Soll = Ist ohne `reload`,
  Soll ≠ Ist (`reloaded` samt `load_log`, `reload_failed`, `no_server`, `model_changed`), `reload`
  vor `/clear`; blockierter Agent: kein `reuse`, kein `/clear`, kein Server-Aufruf; `exclude` im
  Waiter; `await_task` erfasst die Session nach der Klingel und hört danach auf zu fragen, nie für
  `kind = "claude"`; `last_error` mit `rang_at`; `hooks.bind` im `finally` bei jedem Ausgang von
  `await_task` (Erfolg, abgelaufene Frist, `agent_blocked`), nie für claude; Schlüssel `providers`
  ändert `ok` nicht.
- Importe, je in einem frischen Interpreter: nach `import lean_herdr.report` und nach
  `import lean_herdr.dispatch` steht kein Modul unter `lean_herdr.providers` in `sys.modules`; nach
  `import lean_herdr.llm` weder `sqlite3` noch `lean_herdr.providers`; nach
  `import lean_herdr.providers.store` kein anderes Modul aus `providers/`; `lean_herdr.opencode`
  importiert nichts aus `providers/`.
- `workspace`: `env` von `create_workspace` ohne Passwort-Bezug; `llm:`-`refresh` bei
  `[providers].auto` auch ohne `[models].auto`; `collect` mit `/activity` nur bei `[providers].auto`.
- `handlers`: Tastendruck ohne `refresh` und ohne zweiten Versuch; Inject unverändert getippt.
- `llm`: `provider` im Request bei vorhandener Zeile; fehlende oder kaputte Datenbank ändert nichts;
  Antwort-Fixture mit `id`, `provider` und `usage` → `record_llm_request` mit den Feldern aus §7.2;
  Rückgabe von `complete` gleich, auch wenn die Aufzeichnung wirft.
- `settings`: `[providers]` mit allen Grenzfällen aus §6.1, auch Prompt-Anteile mit Summe 0.
- `cli`: Verb `providers` in `VERBS` mit dem Pfad `lean_herdr.providers.cli`, `list|check|apply` mit
  Doubles, nur Verbraucher der Config dieses Projekts, Felder aus §7.4 in `list`; `checkcmd`: fehlender
  Key und `store_version`.
- Rechte: kein Allowlist-Eintrag in `opencode.jsonc` und `settings.json` nennt `lean-herdr providers`.
- Kein Test ruft echtes opencode, Herdr oder das Netz.

## 10. Mess-Tasks am Anfang des Plans

1. Produktions-LOC vor dem ersten und nach dem letzten Code-Task messen (Zählung wie `@define loc` im
   Härtungsplan; Ausgangsstand §2.5). `dispatch.py` bekommt nur Aufrufe und bleibt ≤ 700; der Plan
   verteilt dieses Budget auf die Tasks, die `dispatch.py` berühren, und misst nach jeder.
2. Importkosten von `providers/store.py` auf `/usr/bin/python3` messen (Commit-Pfad), dazu
   `python -X importtime -c 'import lean_herdr.report'` vor und nach der Änderung: kein Modul unter
   `lean_herdr.providers` erscheint, die Summe wächst höchstens um `opencode` (danach als Test
   festgeschrieben, §9).
3. `llm.py`: öffnet `/usr/bin/python3` die WAL-Datenbank mit `mode=rw` ohne `c`, wenn weder `-wal`
   noch `-shm` existiert und kein Schreiber offen ist, und während ein Schreiber offen ist? Wie lange
   dauert dabei ein Insert in `request_obs`? Scheitert eine Variante, legt der Plan Lese- und
   Schreibweg fest, bevor §14 geprüft wird.
4. In einem frisch gesplitteten zsh-Pane nach der `PATH`-Zeile aus TP2: `export
   OPENCODE_SERVER_PASSWORD="$(cat …)"` über `pane_run`, dann `serve_line(N)`. Antwortet
   `GET /api/info` mit dem Passwort 200, ohne und mit falschem 401? Verbindet sich die Oberfläche mit
   `--server http://127.0.0.1:N --session S` (`agent_started`)? Steht das Passwort weder im Scrollback
   noch in `pane process-info`, und zeigt `process-info` die Oberfläche im Vordergrund mit `--server`,
   URL, `--session` und S als je eigenem `argv`-Element?
5. opencode-Version ≥ 2.0.6; die Tabellen `session_v2` und `session_message` und die Felder eines
   `assistant`-Eintrags (`tokens`, `cost`, `time`, `content`) sind für 2.0.6 gemessen, dazu für 2.0.8
   die Zeiten der `reasoning`- und `tool`-Teile, aus denen §7.2 `tps` rechnet (§2.6); alles wird bei
   jeder anderen Version erneut gemessen.
6. Registry-Einträge von lean-ctx vor und nach zehn `POST /api/location/reload` zählen (nur
   beobachten).
7. Gilt `discount` auch für die Preise in `overrides`? Einen Endpoint mit beidem suchen; bis dahin
   gelten sie wie die Basispreise als bereits rabattiert. Prüft OpenRouter `max_price` gegen den
   Override-Preis?
8. Enthält die Chat-Antwort `usage.cost` ohne `"usage": {"include": true}`? Falls nicht, sendet
   `llm.py` den Parameter mit.
9. Eine Session über `POST /api/session` mit `agent` = Rolle aus der `opencode.jsonc` des Projekts und
   `model` = Model-Ref: zeigt die Oberfläche mit `--session` sie, und meldet Herdr nach einem getippten
   Prompt `working` und dann `done`? Welche Form hat `GET /api/session/active`, und nennt es während
   des Laufs genau diese Session? Nach getipptem `/clear` und einem getippten Prompt: nennt `active`
   die neue Session, und tragen beide in `session_v2` `agent` = Rolle und dasselbe Modell?
10. Liegt die tok/s-Näherung aus `opencode.db` (Regel in §7.2, Werte vom 2026-09-19 in §2.6) für eine
    Spitze in der Größenordnung ihres OpenRouter-p50? Weicht sie systematisch ab, legt der Plan fest,
    dass `tps_own` nur für `tps_drift` zählt und nicht in §6.3/§6.4.
11. Schreiben `provider` in der Chat-Antwort, `provider_name` der Endpoints und `provider_name` in
    `/activity` denselben Anbieter gleich, und ist `model` in `/activity` der Slug oder ein Permaslug?
    Weichen sie ab, legt der Plan die Zuordnung fest — sonst zählt jeder `llm`-Request als
    ausgewichen und `activity_day` passt zu keinem Modell. Gemessen 2026-09-19 (Plan D, Task 1):
    `model` ist die Modell-ID; Chat-Antwort und Endpoint-Liste nennen den Anbieternamen, `/activity`
    den Tag des Endpoints — Zuordnung in §7.3 (Änderung v1.6).
12. `serve` auf einem belegten Port: endet er mit Fehler, oder hängt er? Beendet `kill %%` ihn in
    beiden Fällen, und antwortet danach ein zweiter `serve` auf neuem Port? Falls nicht, legt der Plan
    fest, wie der zweite Versuch in `opencode.start` den Pane frei bekommt.
13. Dauer: `serve` bis `GET /api/info` 200; `POST /api/session` bis zur Antwort (kaltes und warmes
    Projekt); die Oberfläche mit `--server` und `--session` bis `idle`. Reicht
    `KEYSTROKE_READY_TIMEOUT_S` (6 s) für Server, erste Session und Oberfläche? Daraus
    `SESSION_TIMEOUT_S`.
14. Wie steht ein Fehler einer Session (etwa ein Modell, das kein Anbieter bedient) in
    `GET /api/session/{S}/message` und in `session_message.data` von `opencode.db`, und findet
    `export.find_error` ihn in beiden? Falls nicht, legt der Plan fest, wie `last_error` ihn liest.
    (Gemessen 2026-09-18; `last_error` liest seit dem Final-Review von Plan AB über
    `export.find_entry_error`, §5.)
15. Läuft lean-ctx als Kind des Hintergrund-`serve`, und löst `join.resolve_agent_id` seine
    `agent_id` über den Ahnenbaum des Panes auf? Überleben PID der Oberfläche und `agent_id` ein
    getipptes `/clear` (wie in `2026-09-01-lean-herdr-design.md` für 1.x gemessen)? Endet `serve` mit
    `herdr pane close`?
16. Lädt `serve` die Datei hinter `OPENCODE_CONFIG` aus der Pane-Umgebung samt `options.provider`
    (eine Config mit `"only": ["does-not-exist-xyz"]` für ein Modell → ein Prompt mit diesem Modell
    scheitert mit „No allowed providers …“, 0 $)? Wirkt eine geänderte Datei nach
    `POST /api/location/reload` ohne neuen Server, bleibt die Oberfläche dabei `idle`, und startet
    lean-ctx dabei neu (neue `agent_id`, wie bei `dispose` in 1.x)? Liest der Reload die Datei nicht
    neu: BLOCKED, und der Nachtrag aus §6.5 (neuer Server) wird geplant.
17. Hängt der erste Bootstrap eines Projekts mit Projekt-Plugin (frisches Wegwerf-Repo nach
    `lean-herdr workspace init`) unter 2.0 noch, und wo — Server-Start, `POST /api/session` oder
    Oberfläche? Wärmt ein abgebrochener erster Versuch wie in 1.x, sodass der zweite trägt? Startet
    das Aufwärmen von `workspace init` den geteilten Service, und hängt der erste Start trotz
    `warmed: true` (§4.6)? Und was bedeutet „2 plugins failed“ in der Fußzeile der Oberfläche (§2.6)?

## 11. Doku

| Datei | Änderung |
|---|---|
| `README.md` | opencode-Server je Pane (`serve` als Hintergrundjob, Port, Passwort, erste Session über die API, Oberfläche mit `--server` und `--session`, `/clear` zwischen Aufträgen, Session-ID über `active`, Nachladen über `location/reload`, opencode ≥ 2.0); Anbieterwahl mit Rangregel samt `overrides`, Wechselregel, Soll und Ist, `[providers]`, `lean-herdr providers`; Teil D: Preisverlauf, Ist-Abgleich, Kennzahlen, Rückkopplung, saubere Tage, Warnungen |
| `INSTALL.md` | opencode ≥ 2.0.6; OpenRouter-Key als Voraussetzung für `[providers]`; `$OPENROUTER_MANAGEMENT_KEY` optional für `/activity`; Ort von `lean-herdr.db`, der erzeugten Configs, Passwort- und Session-Dateien |
| `templates/config.toml` | Block `[providers]` auskommentiert, samt der Schlüssel aus v1.1; eingecheckte Kopie byte-identisch, Lock-Eintrag |

## 12. Nicht-Ziele

- OpenRouter-Server-Tools, Auto Exacto als Sortierung, Qualitätssignale pro Endpoint
- Claude-Worker über OpenRouter
- neu ranken bei `no_reply`, `agent_error` oder dem Tastendruck; Neustart von Agents außerhalb eines
  Dispatch
- der geteilte Hintergrund-Service von opencode, `--standalone`, `opencode mini`; ein Neustart der
  Oberfläche je Auftrag (Lebensdauer eines Arbeiters, `2026-09-01-lean-herdr-design.md`); Klingel und
  Inject über die Session-API
- Herdrs `agent_session` für opencode; Session-Suche über `GET /api/session` (die Liste umfasst die
  ganze `opencode.db`, §2.6); `find_session` für eine Bindung
- Wechsel des Modells durch die Anbieterwahl (nur der Endpoint wechselt; das Modell kommt aus der
  Config)
- Schreiben in `opencode.db`, in lean-ctx-Speicher oder über `PATCH /config`
- Turso, `orjson`, asyncio
- `session_id` für Sticky Routing
- Aufräumen der lean-ctx-Registry
- Nachladen laufender Panes außerhalb ihrer Wiederverwendung
- Restlaufzeit eines Rabatts (OpenRouter liefert sie nicht)
- Latenzmessung aus `opencode.db`; `GET /generation` je Request
- Kostenprognose je Auftrag oder Plan
- lokaler Proxy zwischen opencode und OpenRouter; Ausprobieren von Kandidaten ohne Messwerte
- eigener Ausweich-Aufschlag neben dem Kostenfaktor
- Warnungen in der Rückmeldung von `dispatch` oder `workspace up`
- Bindung von Orchestrator- und interaktiven opencode-Sessions (sie machen ein Datum mit demselben
  Modell unsauber)
- openrouter-rs als Abhängigkeit oder übernommener Code
- `input_cache_write_1h` (opencode unterscheidet 1-h- und 5-min-Cache-Schreiben nicht)
- Soll-Rangfolge je Agentenname oder je Projekt (D24)
- Umzug bestehender Module in Unterpakete (§15)
- neue Allowlist-Einträge für `lean-herdr providers`

## 13. Randbedingungen

- Keine Datei unter `lean_herdr/` über 800 Produktions-LOC, Ziel 600; die Logik liegt in
  `opencode.py` und unter `providers/`, jede Datei dort unter 600; `dispatch.py` (662, §2.5) höchstens
  700.
- Importrichtung nur `providers → opencode`; Top-Level-Module importieren `providers` nur im Aufruf,
  `llm.py` nur `providers.store`; `providers/__init__.py` bleibt leer (§1.3).
- `dependencies = []` bleibt; der Commit-Pfad nutzt nur stdlib und wirft nie.
- Geheimnisse stehen nie in `argv`, nie im Scrollback, nie in einem workspaceweiten `env`; der
  Management-Key steht nur in der Umgebung.
- Setzt die Umgebung des Panes `OPENCODE_PASSWORD` (etwa aus einem Shell-Profil), hat dieser Alias
  Vorrang vor dem `OPENCODE_SERVER_PASSWORD` aus `setup` (§2.6, §4.1), und jeder opencode-Pane endet
  mit `opencode_no_server`; `INSTALL.md` warnt davor, `setup` bleibt unverändert.
- Code, Kommentare, Tests, README, INSTALL und Commits Englisch; diese Spec Deutsch.
- Eingecheckte Kopien bleiben byte-identisch mit ihren Templates.
- Messwerte und Preise in Tests tragen ihr Datum.

## 14. Abnahme

- Alle Tests grün, `workspace check` ohne neue Fehler.
- In einem Wegwerf-Repo unter `~/Scripts` mit opencode ≥ 2.0.6: `workspace up` startet den
  Orchestrator mit eigenem Server; ein opencode-Worker mit `openrouter/`-Modell über `dispatch` hat
  einen eigenen Server (Passwort weder in `argv` noch im Scrollback), seine erste Session trägt Rolle
  und Modell; der nächste Dispatch an denselben Worker tippt `/clear`, der Worker behält PID und
  `agent_id`, und `<agent>.session` nennt danach die Session des neuen Auftrags.
- `lean-herdr providers list` zeigt die Rangliste; nach `lean-herdr providers apply` mit geänderter
  Spitze lädt der Server des Workers beim nächsten Dispatch über `location/reload` nach (Grund
  `reloaded`), ein `ctx_tree`-Aufruf des Workers ist `completed`.
- Ein direkter Request mit dem `provider`-Objekt aus `consumer_provider` wird vom ersten Anbieter der
  Liste bedient.
- `llm generate` sendet das `provider`-Objekt seines Modells.
- Nach zwei Dispatches an denselben Worker stehen seine Requests mit `tag` und `predicted_cost` in
  `request_obs`; `providers list` zeigt für die Spitze `n_tps > 0` (dafür braucht mindestens ein
  Schritt einen `reasoning`-Teil oder `time.streamed`, §7.2).
- Nach `llm generate` steht eine `request_obs`-Zeile mit `provider_name` und `actual_cost`;
  `providers list` zeigt `n_cost ≥ 1` für die Spitze des `llm:`-Verbrauchers.
- Zwei Abrufe ohne Preisänderung ergeben eine `price_log`-Zeile mit fortgeschriebenem `last_seen`.
- Mit `$OPENROUTER_MANAGEMENT_KEY` füllt `providers check` `activity_day`; ohne meldet es
  `no_management_key`.
- Ein Plan-Lauf (TP2) mit einem opencode-Worker mit `openrouter/`-Modell läuft bis `done`; nach
  `providers apply` mit geänderter Spitze lädt der Worker bei der nächsten Task nach (`reloaded`), und
  `opencode/<role>.json` trägt den Block seines Modells.

## 15. Offen für später

- Paketstruktur für den Rest in einem eigenen Spec: `runtime/` für die Adapter (`herdr`, `leanctx`,
  `worktree`, `openrouter`, `dialogs`, `export`, `join`, `opencode`), `plan/` für `plan`, `planrun`,
  `plancmd`, `orders/` für `orders`, `orderlog`, `ordercmd`, `report`; dabei den Zyklus `plancmd` ↔
  `dispatch` auflösen. Rund 100 Modulpfade in rund 24 Dateien (§2.5).
- Turso ab 1.0, sobald Zugriff aus mehreren Prozessen nicht mehr experimentell ist (Dateiformat
  kompatibel, kein Datenumzug).
- Tool-Call-Qualität pro Endpoint in der Rangregel, sobald OpenRouter sie per API liefert.
- Bedeutung von `status`, sobald dokumentiert.
- Weitere Herdr-Wege über den Server, etwa Status und Abbruch (`/api/session/{S}/interrupt`), und die
  Blockade über offene Rückfragen der Session (`/api/session/{S}/permission`, `/api/form`) statt über
  den Bildschirm.
- Eigener OpenRouter-Key für lean-herdr und `/activity?api_key_hash=`: jeder Tag wird sauber.
- Kostenprognose je Auftrag aus den Ist-Werten.
- Drift-Check der gelesenen OpenRouter-Felder gegen die OpenAPI-Baseline von openrouter-rs (Idee aus
  `scripts/openapi_drift.py`).
- `input_cache_write_1h`, sobald opencode es unterscheidet.
- Ob `/activity` kurz nach Mitternacht UTC den Vortag schon vollständig liefert. Holt der eine Abruf
  des Tages ihn unvollständig, zählt der Vortag bis zum nächsten Abruf mit zu niedrigen Ist-Kosten als
  sauber (Kostenfaktor gekappt, erst ab `min_samples`); sonst ein Tag Karenz, bevor ein Datum sauber
  sein kann.
