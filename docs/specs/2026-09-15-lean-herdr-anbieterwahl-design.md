# lean-herdr: Anbieterwahl und opencode-Server — Teilprojekt „Anbieterwahl“ — Design v1.2

**Stand:** 2026-09-15, v1.2 2026-09-18 · **Status:** beschlossen, nicht implementiert
**Anlass:** Welcher OpenRouter-Anbieter ein Modell bedient, entscheidet heute OpenRouter allein.
Das Teilprojekt fragt die Endpoints je Modell ab, bildet eine Rangliste aus Preis nach Rabatt,
Durchsatz, Latenz und Uptime und richtet sie mit Fallback für opencode-Agents und `llm.py` ein.
Damit eine neue Rangliste in einem laufenden Pane wirkt, bekommt jede opencode-Instanz einen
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
**Bezug:** `2026-09-14-lean-herdr-plan-design.md` (§1.1, §13, §16: Teilprojekt Anbieterwahl; §5.5
`PATH`; §7 Plan-Modus); `2026-09-15-lean-herdr-abnahme-haerten-design.md` (`agent_blocked`, Dialoge);
`2026-09-04-lean-herdr-rollenmodelle-und-katalog-design.md` (`openrouter.py`, Katalog, Overlay);
`2026-09-01-lean-herdr-design.md` (Lebensdauer eines Arbeiters, H4, H9);
`2026-09-03-lean-herdr-auftragslog-design.md` §4 (Datenverzeichnis, `agent_id` als Bereitschaftsbeleg)
**Voraussetzung:** TP2 und die Abnahme-Härtung sind auf `main` (`90945ab`); die Mess-Tasks aus §10
laufen vor dem ersten Code-Task.
**Betrifft:** neu `lean_herdr/opencode.py` und das Unterpaket `lean_herdr/providers/` (`__init__.py`,
`store.py`, `pricing.py`, `rank.py`, `observe.py`, `hooks.py`, `cli.py`); geändert `dispatch.py`,
`workspace.py`, `handlers.py`, `herdr.py` (`free_pane` öffentlich), `llm.py`, `settings.py`, `cli.py`,
`checkcmd.py`;
`lean_herdr/templates/config.toml` samt eingecheckter Kopie und Lock; `README.md`, `INSTALL.md`; Tests
(`tests/test_opencode.py`, `tests/providers/`).

---

## 1. Einordnung

### 1.1 Drei Teile

| Teil | Inhalt | Reihenfolge |
|---|---|---|
| A | opencode-Server als gemeinsame Schnittstelle: Passwort je Pane, Port je Start, ein Startweg für alle opencode-Panes, Client | 1 |
| B | `/clear`, Klingel, `session_error` und Inject gehen über den Server; Herdr-Weg und `opencode.db` bleiben Fallback | 2 |
| C | Anbieterwahl: Rangliste, Soll-Rangfolge für opencode-Agents und `llm.py`, Nachladen bei Wiederverwendung | 3 |
| D | Preisverlauf, Ist-Werte je Request, Abgleich mit der Vorhersage, Rückkopplung in die Rangliste | 4 |

B nutzt den Server bei jedem Dispatch, bevor C das Nachladen darauf setzt; Fehler der Grundlage
fallen so früh auf. D setzt auf den Spitzen aus C auf; ohne Messwerte rankt C mit den Werten von
OpenRouter. A und B brauchen keine Datenbank, nur die Passwort-Dateien (§3); C und D teilen den
Speicher aus §3. Für den Plan-Schnitt: Das Schema mit allen Tabellen (§3, §7.1) entsteht mit C, und C
öffnet `load_log` schon beim Start (§6.5), weil der geladene Stand die offene Zeile ist. Bis C gebaut
ist, rufen `dispatch` und `start_orchestrator` `opencode.prepare(agent, opencode.config_path(role))`
direkt; C ersetzt das durch `hooks.launch`. Bis D gebaut ist, liefert `observe.measures` neutrale Werte (Faktor 1, kein `tps_own`), `refresh` ruft kein
`collect`, und `llm:`-Verbraucher rechnen mit dem Default-Request.

### 1.2 Entscheidungen

| # | Entscheidung |
|---|---|
| D1 | Die Rangliste ist deterministisch: `GET /models/<id>/endpoints` plus Zahlenvergleich. Kein Server-Tool (`search_models` liefert weder Preis noch Endpoints). |
| D2 | Verbraucher sind `[llm]` (Commit-Generator, Pre-Review-Judge) und opencode-Rollen mit einem Modell `openrouter/<slug>`. `kind = "claude"` bleibt unberührt. |
| D3 | Der OpenRouter-Key ist Voraussetzung. Ohne Key: Grund `no_key`, nichts wird geschrieben, kein Start wird blockiert. |
| D4 | Zugelassen sind die Quantisierungen `fp8`, `mxfp8`, `fp16`, `bf16`, `fp32`, `unknown`; die Liste ist konfigurierbar. |
| D5 | Rangregel: erst Pflichtfilter und Schwellen, dann aufsteigend nach effektivem Mischpreis (Mischpreis, in Teil D um gemessene Ist-Kosten korrigiert). |
| D6 | Mischpreis = die letzten Requests des Verbrauchers, nachgerechnet mit dem Preis, der für jeden Request gilt (Basispreis plus zutreffende `pricing.overrides`), geteilt durch ihre Tokens; die Requests stammen aus `opencode.db` (nur lesend) bzw. aus Teil D, sonst gilt ein Default-Request. |
| D7 | `provider.order` wird festgeschrieben, für Agents und `llm.py`, mit `allow_fallbacks: true`. Auto Exacto ist für diese Requests damit bewusst aus. |
| D8 | Neu gerankt wird beim Start eines opencode-Panes über `dispatch` oder `workspace up`, bei seiner Wiederverwendung, bei `workspace up` für die `llm:`-Verbraucher und über `lean-herdr providers apply` — außer bei `apply` nur mit `[providers].auto = true`. Der **Abruf** der Endpoints geschieht je Modell frühestens nach `max_age_min`; die Rangliste selbst entsteht bei jedem Anlass aus dem Bestand. Kein Neu-Ranken bei `no_reply`, `agent_error` oder dem Tastendruck. |
| D9 | Die Soll-Rangfolge wechselt nur, wenn die bisherige Spitze eine Schwelle verfehlt oder der Kandidat billiger und höchstens `switch_tolerance` langsamer ist. |
| D10 | Soll und Ist sind getrennt: `consumer_provider` hält die Soll-Rangfolge je (Rolle, Modell), die offene `load_log`-Zeile eines Agents die Spitze, die seine laufende Instanz geladen hat. Weichen sie bei einer Wiederverwendung ab, lädt die Instanz über `POST /instance/dispose` nach — unabhängig von `auto`. Kein Neustart. |
| D11 | Jeder opencode-Pane bekommt ein zufälliges Passwort je Pane und einen Port je Start. Das Passwort liegt in einer Datei mit Modus 0600 und erreicht die Shell über `pane_run`, nie über `argv`. `dispatch`, `workspace up` und der Tastendruck nutzen denselben Startweg (`opencode.start`). |
| D12 | Teil B stellt `/clear`, Klingel, `session_error` und Inject auf den Server um; ohne Server gilt der heutige Weg. |
| D13 | Speicher ist eine eigene SQLite-Datenbank unter `lean_ctx_data_dir()/lean-herdr/`. In `opencode.db` und in lean-ctx-Speicher schreibt lean-herdr nicht. |
| D14 | Je opencode-Rolle eine erzeugte `OPENCODE_CONFIG`, außerhalb des Repos, nur mit `provider`-Blöcken, einem je Modell der Rolle; sie enthält immer die Soll-Rangfolgen. Das ersetzt das Pinning über `opencode.jsonc` aus Plan-Spec §16. |
| D15 | `sqlite3` und `json` aus der stdlib. Kein `orjson`, kein Turso, kein asyncio. |
| D16 | Kein Grund der Anbieterwahl lässt einen Start, `dispatch` oder `workspace up` scheitern. Fatal ist nur `opencode_no_server` nach dem zweiten Versuch: eine Instanz auf belegtem Port hängt (§2.2). |
| D17 | `pricing.overrides` (Staffeln nach `min_prompt_tokens`, UTC-Zeitfenster) zählen je Request; Latenz und Durchsatz kommen bevorzugt aus `perf_last_30m_by_workload.text_generation`. |
| D18 | `max_price` ist opt-in (`max_price_factor`, Default aus): der Deckel verhindert teures Ausweichen, lässt aber Requests scheitern, wenn nur teure Anbieter übrig sind. |
| D19 | Teil D schreibt einen Preisverlauf als Änderungsprotokoll. Wie lange ein Rabatt noch gilt, liefert OpenRouter nicht; festgehalten wird, seit wann er gilt und wann er endet. |
| D20 | Ist-Werte eines opencode-Agents zählen für die Spitze, die sein Pane beim Request geladen hatte (Soll-Zuordnung); die Session wird über `agent_session` aus `herdr agent list` an den Agent gebunden. `opencode.db` kennt weder den bedienenden Anbieter noch echte Kosten (§2.4). |
| D21 | Ist-Kosten kommen exakt aus der OpenRouter-Antwort in `llm.py` und, nur mit `$OPENROUTER_MANAGEMENT_KEY`, tageweise aus `GET /activity` an sauberen Tagen (§7.4). |
| D22 | Die Rückkopplung korrigiert nur Endpoints, die Spitze waren: effektiver Mischpreis = Mischpreis × gekappter Kostenfaktor; eigene tok/s ersetzen den OpenRouter-p50 ab `min_samples`. Ausweichen steckt im Faktor, einen eigenen Aufschlag gibt es nicht. |
| D23 | Warnungen (`cost_drift`, `tps_drift`, `fallback_share`, `discount_ended`) stehen nur in `providers list` und `check` und ändern weder Rangfolge noch `ok`. |
| D24 | Eine Soll-Rangfolge gilt je (Verbraucher, Modell), Verbraucher = opencode-Rolle oder `llm:<slug>`. Plan-Worker heißen je Plan anders (`<rolle>-plan-<slug>`), und dieselbe Rolle kann in zwei Projekten verschiedene Modelle fahren; der Mix wird ohnehin je Rolle nachgerechnet (§6.2). |
| D25 | Keine Tabelle `server`: Pane, Port und Passwort kommen aus `agent list`, `argv` und der Passwort-Datei (§4.2); der geladene Stand ist die offene `load_log`-Zeile des Agents. |
| D26 | Paketschnitt (§1.3): `opencode.py` ist ein flacher Adapter ohne Datenbank und importiert nie `providers`; die Anbieterwahl liegt im Unterpaket `lean_herdr/providers/`; Top-Level-Module importieren es nur im Aufruf, `llm.py` nur `providers.store`. Bestehende Module ziehen nicht um. |
| D27 | Die Blockade-Prüfung der Härtung bleibt vor jedem Server-Weg: ein blockierter Agent bekommt weder `refresh` noch `session_new`, `dispose`, `/clear` oder Klingel. `bind_session` liest nur das Listing und läuft am Ende von `await_task` auch dann (§7.2). |

### 1.3 Paketschnitt

`lean_herdr/` hat 29 Module nebeneinander (§2.5). Die Anbieterwahl beginnt das erste Unterpaket;
bestehende Module ziehen nicht um (§12, §15).

| Datei | Aufgabe | importiert |
|---|---|---|
| `lean_herdr/opencode.py` | Teil A und B: `files_dir`, `config_path`, `prepare`, `start`, `verify`, `server_for`, Client `Server`, die Einzeiler `clear`, `prompt_or_type`, `last_error` (§4, §5); ein Adapter wie `herdr.py` | stdlib, `herdr`, `export`, `orderlog`; nie `providers` |
| `lean_herdr/providers/__init__.py` | leer | – |
| `providers/store.py` | Pfad der Datenbank, Schema, Verbindungen, Lese- und Schreibfunktionen (§3, §7.1) | stdlib, `orderlog` |
| `providers/pricing.py` | geltende Preise, Kosten eines Requests, Mischpreis; ohne Ein- und Ausgabe (§6.3 Schritt 5) | stdlib |
| `providers/observe.py` | Lesen von `opencode.db`, `collect` samt Aufräumen der `.secret`-Dateien, `/activity`, `measures`, Warnungen (§7) | `store`, `pricing`, `openrouter`, `opencode` (nur `files_dir`) |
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

### 2.2 opencode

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
| `opencode.db` | WAL, 38 Migrationen (jüngste 2026-06-22, u. a. `reset_v2_session_state`); `session.agent`, `session.model` (JSON mit `id`), `tokens_input/output/reasoning/cache_read/cache_write`, `cost` |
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
| `GET /activity` | Management-Key; letzte 30 abgeschlossene UTC-Tage je Datum, Modell und Endpoint: `provider_name`, `endpoint_id` (UUID, in der Endpoint-API nicht vorhanden), `requests`, `prompt_tokens`, `completion_tokens`, `reasoning_tokens`, `usage` (USD); keine Cache-Tokens |
| `GET /key` | Verbrauch und Limits, kein Hash des Keys; `api_key_hash` für `/activity` nur über die Management-API |
| `GET /generation` | `provider_name`, `total_cost`, `cache_discount`, `upstream_inference_cost`, `latency`, `generation_time`; braucht die Generation-ID |
| Chat-Antwort | `provider` und `usage.cost` samt `cost_details` (OpenAPI `ChatUsage`, openrouter-rs `CompletionsResponse`) |
| `cost` in `opencode.db` | Katalogpreis von models.dev × Tokens: 170 von 170 Requests (01.–15.09.) exakt; kein bedienender Anbieter und keine Generation-ID in `message` oder `part` |
| Zeiten in `opencode.db` | `step-start` entsteht mit dem ersten Token (Abstand 2–4 ms), also keine Latenz; tok/s vom ersten bis zum letzten Teil plausibel (gemini-3.7-flash ≈ 250, deepseek-v4.1-flash ≈ 170) |
| Requests lesen | über `part_session_idx` die Requests aus 20 Sessions in 0,1 ms; reviewer/deepseek-v4.1-flash 19–20k Prompt-Tokens je Request |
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
  verlieren so keinen Block; opencode liest nur den Block seines `--model`. `permission` und
  `mcp` verwaltet lean-ctx in den opencode-Configs; die Datei berührt sie nie. Ohne Zeile existiert sie
  nicht (unschädlich, §2.2).
- `<agent>.secret` — das Passwort des Panes. `observe.collect` löscht Dateien, deren mtime älter als
  `history_days` ist (§7.2 Schritt 5); fehlt die Datei eines noch laufenden Panes, gilt der Weg ohne
  Server (§5).

Die Auftragslogs liegen je Repo unter `lean-herdr/<repo>/orders` (§2.5); ein Repo namens `opencode`
teilte sich den Ordner mit diesen Dateien. Das wird hingenommen: die Namen kollidieren nicht
(`orders/` gegen `*.secret`, `*.json`), und jede Datei trägt 0600.

**Eine neuere Schema-Version** als der Code kennt, macht die Datenbank unbenutzbar: jeder Leser nimmt
den Fallback, `workspace check` meldet `store_version`.

## 4. Teil A: opencode-Server

### 4.1 Startweg

`opencode.prepare(agent, config) -> Launch` mit `env`, `setup`, `args`, `port`, `secret`:

1. Passwort über `secrets.token_urlsafe(24)` in `<agent>.secret` (0600).
2. Freier Port über `bind(("127.0.0.1", 0))`.
3. `env = {"OPENCODE_CONFIG": str(config)}` für `pane_split`; `config` = `opencode.config_path(role)`,
   den `hooks.launch` übergibt (§6.5).
4. `setup = 'export OPENCODE_SERVER_PASSWORD="$(cat <shlex-quotierter Pfad von <agent>.secret>)"'`
   für `pane_run` nach dem Split — derselbe Weg wie TP2s `PATH`-Zusatz, als eigene Zeile nach ihr,
   beide vor dem Start. Scheitert eine der Zeilen: `pane_run_failed` wie in TP2. Das Passwort steht nie
   in `argv`, nie im `env` von `create_workspace` und nie im Scrollback.
5. `args = ["--port", str(port)]`, angehängt an die opencode-Argumente.

`prepare` schreibt nichts in die Datenbank; die `load_log`-Zeile öffnet `hooks.launch` (§6.5).

`opencode.start(herdr, name, launch, *, retry, verify_timeout_s, **start_kwargs)` ersetzt für
`kind = "opencode"` den Aufruf von `herdr.start_agent` in `dispatch()` (neuer Pane) und in
`workspace.start_orchestrator()` (damit `workspace up` und `handle_bootstrap`): `start_agent` mit den
Argumenten des Aufrufers plus `launch.args` und demselben `blocked`-Callback, danach
`opencode.verify(port, secret, timeout_s)` = `GET /global/health` bis HTTP 200, höchstens bis zur
Frist des Aufrufers. Die Fehler von `start_agent` (`agent_blocked` samt `dialog`,
`agent_start_failed`, `opencode_stuck` mit eigenem zweiten Versuch) kommen davor und gehen unverändert
zurück. `start_orchestrator` gibt `launch.env` nur an `pane_split`, nicht an `create_workspace`; das
bisherige `env` (Profil, Rolle) geht wie heute an beide.

| Aufrufer | `verify` scheitert |
|---|---|
| `dispatch()`, `workspace up` (`retry=True`) | erst `blocked(pane)` (Dialog → `agent_blocked` samt `dialog`, kein `ctrl-c`, D27), dann `herdr.free_pane` (heute `_free_pane`, wird öffentlich), zweiter `start_agent` im selben Pane mit neuem Port (gleiches Passwort, das die Shell schon exportiert hat; `blocked` wie beim ersten), erneut `verify`; scheitert auch das: `ok: false`, `error: "opencode_no_server"` |
| Tastendruck (`handle_bootstrap`, `retry=False`) | kein zweiter Versuch; `verify` nur im Restbudget von `KEYSTROKE_READY_TIMEOUT_S`; Notification `lean-herdr: opencode_no_server` |

### 4.2 Wiederfinden

`opencode.server_for(herdr, agent, entry=None) -> Server | None`: Pane aus `entry` (dem Eintrag aus
`agent_list`, den der Aufrufer schon hat) oder aus einem eigenen `agent_list`, `--port` aus dem `argv`
von `pane_process_info`, Passwort aus `<agent>.secret`. Fehlt eins davon, ist die Antwort `None`. Eine
von Hand gestartete Instanz mit `--port`, aber ohne unser Passwort, antwortet 401: jede Methode liefert
dann `False` bzw. `None`, und §5 nimmt den Weg ohne Server.

### 4.3 Client

`Server` spricht über `urllib` mit Basic-Auth (`opencode:<passwort>`), Frist je Aufruf 5 s, wirft nie.

| Methode | Aufruf | Antwort |
|---|---|---|
| `health()` | `GET /global/health` | `bool` |
| `execute(command)` | `POST /tui/execute-command {"command"}` | `bool` |
| `prompt(text)` | `POST /tui/append-prompt {"text"}`, dann `POST /tui/submit-prompt` | `"sent"`, `"appended"` (Absenden gescheitert) oder `None` (Anhängen gescheitert) |
| `messages(session_id)` | `GET /session/{id}/message` | Liste oder `None` |
| `dispose()` | `POST /instance/dispose` | `bool` |

`SESSION_NEW = "session_new"` ist eine Konstante; ein Test schreibt den Wert fest, weil die API jeden
Namen mit `true` beantwortet.

## 5. Teil B: bestehende Stellen

Nur `kind = "opencode"`. Ohne Server (`server_for` gibt `None`) gilt der heutige Weg. Server-Weg und
Fallback liegen zusammen in `opencode.py`; jede Stelle ruft eine Funktion. Für `kind = "claude"`
gehen die Funktionen ohne `server_for` direkt den heutigen Weg; `kind = None` (Inject: dort steht die
Art des Ziels nicht fest) lässt `server_for` entscheiden — ein claude-Pane hat kein `--port` und
bekommt `None`.

| Stelle | Funktion | Neu | Fallback |
|---|---|---|---|
| `dispatch()`, Zweig „vorhandener Agent“ | `clear(herdr, kind, name, entry)` | `execute(SESSION_NEW)` | bei `None`-Server oder `False`: `agent_prompt(name, "/clear", wait=False)` (H4) |
| `await_task()`, Klingel | `prompt_or_type(herdr, kind, name, text)` | `prompt(WAKE_PROMPT…)` | nur bei `None`: `agent_prompt(…, wait=False)` |
| `await_task()`, Frist abgelaufen | `last_error(herdr, kind, name, listing, root)` | `messages(session_id)` → `export.find_error` | bei `None`: `export.session_error` über `opencode.db` |
| `handlers.handle_inject` | `prompt_or_type(herdr, None, name, text)` | `prompt(digest)` | nur bei `None`: `agent_prompt(…, wait=False)` |

Liefert `prompt` `"appended"`, gibt es keinen Fallback: der Text steht schon im Prompt und stünde
sonst doppelt dort. Der Worker wacht dann nicht auf, und `await_task` endet wie heute mit
`no_reply`.

Der Fallback von `session_error` bleibt nötig: ein abgestürzter Worker hat keinen Server mehr, und
genau dann wird nach dem Fehler gesucht. `WAKE_PROMPT` und `find_error` bleiben unverändert.

Die Blockade-Prüfung der Härtung bleibt, wo sie ist: vor `clear` im Zweig „vorhandener Agent“ und in
jeder Runde von `await_task` vor der Klingel. Ein blockierter Agent bekommt weder den Server- noch den
Tastendruck-Weg (D27).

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
| opencode-Rolle | Rollenname | Modell, mit dem der Agent startet (`[roles.<role>].model`), nur mit Präfix `openrouter/`, ohne das Präfix | `tools` | `step-finish`-Teile der letzten `mix_sessions` Sessions in `opencode.db` mit `session.agent = <role>` |
| Commit-Generator, Judge | `llm:<slug>` | aufgelöstes `model` und `prereview_model` auf Datei-Ebene (config > Overlay > eingebauter Default), Slug wie konfiguriert | `reasoning` | `request_obs` mit `source = 'llm'` und `loader` = diesem `consumer` aus den letzten `history_days` (§7.1); sonst Default-Request aus `llm_mix_*` |

Ausgelassen: `kind = "claude"`, opencode-Rollen ohne Präfix `openrouter/`, ein Orchestrator mit
leerem `model`. Ein Modell, das nur über `$LEAN_HERDR_LLM_MODEL` kommt, hat keine Zeile und läuft
ohne `provider`-Objekt.

Eine Soll-Rangfolge gilt je (`consumer`, Modell): alle Agents einer Rolle mit demselben Modell teilen
sie, gleich unter welchem Namen (`builder`, `builder-feat-x`, `builder-plan-<slug>`) und in welchem
Projekt. `providers list|check|apply` gehen die Verbraucher der Config dieses Projekts durch — jede
Rolle mit `kind = "opencode"` und `openrouter/`-Modell, dazu die aufgelösten `[llm]`-Modelle; Zeilen
anderer Projekte bleiben unberührt. `model` ist in `consumer_provider`, `endpoint`, `load_log` und
`request_obs` immer der Slug ohne `openrouter/`; `hooks` entfernt das Präfix aus dem Modell des
Agents.

### 6.3 Rangregel

`rank.rank(consumer, model)` liefert Rangliste und Soll-Kandidaten:

1. **Abruf:** Ist das jüngste `fetched_at` des Modells älter als `max_age_min` (oder `apply`):
   `GET /models/<slug>/endpoints` mit Key über `openrouter.request`, Frist 3 s, die Zeilen in
   `endpoint` ersetzen und `price_log` fortschreiben (§7.2). Sonst gilt der Bestand. Die Schritte 2–7
   laufen immer.
2. **Pflichtfilter:** `supported_parameters` enthält den Pflichtparameter; `quantization` steht in
   `quantizations`.
3. **Schwellen:** Uptime ist `uptime_30m` und `uptime_1d`, soweit vorhanden, beide ≥ `min_uptime`;
   effektiver Durchsatz (§7.3: eigener p50 ab `min_samples`, sonst `throughput_p50`) ≥
   `min_throughput_p50`; `latency_p50_ms / 1000 ≤ max_latency_p50_s`. Fehlt jeder Messwert zu einer
   gesetzten Schwelle, ist sie nicht bestanden.
4. **Requests:** die Requests aus §6.2, je Request `at` (UTC), `input`, `cache_read`, `cache_write`
   und `output` (Ausgabe plus Reasoning). opencode: die letzten `mix_sessions` Sessions (`mode=ro`)
   mit passendem `session.agent` und `json_extract(model, '$.id') = <slug>`, nach `time_updated`
   absteigend, dann ihre `step-finish`-Teile. Keine Requests oder Tokensumme 0 → ein
   Default-Request zum Zeitpunkt jetzt mit `P = default_prompt_tokens` Prompt-Tokens: opencode
   verteilt `P` im Verhältnis `mix_input : mix_cache_read : mix_cache_write`, normiert auf deren Summe,
   und setzt `output = P · mix_output / (mix_input + mix_cache_read + mix_cache_write)`; `llm:` setzt
   `input = P` und `output = P · llm_mix_output / llm_mix_input`.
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
7. **Ergebnis:** aufsteigend nach effektivem Mischpreis, gleicher Preis nach `tag`. Das
   `provider`-Objekt ist `{"order": [tags…], "allow_fallbacks": true, "quantizations": […]}`, dazu
   `"preferred_min_throughput": {"p50": x}` in tok/s und `"preferred_max_latency": {"p50": y}` in
   Sekunden, wenn die jeweilige Schwelle gesetzt ist, und bei `max_price_factor > 0`
   `"max_price": {"prompt": p, "completion": c}` = höchster Prompt- bzw. Completion-Preis der Tags in
   `order`, Preise aus `overrides` eingeschlossen, × Faktor, in $/M. Kein Endpoint übrig → Grund
   `no_candidate`.

### 6.4 Wechselregel

`should_switch(soll, kandidat) -> bool` mit `soll` = Zeile (`consumer`, Modell) in `consumer_provider`:

- keine Zeile → schreiben, ohne Vergleich;
- `soll.top_tag` besteht Filter oder Schwellen nicht mehr → wechseln;
- `kandidat == soll.top_tag` → nicht wechseln;
- sonst wechseln, wenn effektiver Mischpreis(kandidat) < effektiver Mischpreis(soll.top_tag) **und**
  `durchsatz(kandidat) ≥ (1 − t)·durchsatz(soll.top_tag)` **und**
  `latency_p50(kandidat) ≤ (1 + t)·latency_p50(soll.top_tag)` mit `t = switch_tolerance` und
  `durchsatz` als effektivem Durchsatz (§7.3); fehlt einer der vier Messwerte, zählt die Bedingung
  als erfüllt (beide haben die Schwellen aus §6.3 schon bestanden).

Ohne Wechsel bleibt `consumer_provider` unverändert, auch wenn sich die Plätze dahinter verschoben
haben.

### 6.5 Abläufe

**`rank.refresh(consumer, model)`** = `observe.collect` ohne `/activity` (§7.2) + `rank` +
`should_switch` + bei Wechsel: Zeile in `consumer_provider` schreiben, für eine Rolle `<role>.json`
aus allen Zeilen der Rolle neu schreiben (§3), bei `llm:`-Verbrauchern zusätzlich die `load_log`-Zeile
wechseln. Ergebnis ein Grund (§8). `refresh` berührt keine laufende Instanz.

**Neuer opencode-Pane** (`dispatch`, `workspace up`): `hooks.launch(root, agent, role, model,
providers_cfg)` — bei `auto` `refresh(role, model)`, dann `opencode.prepare(agent,
opencode.config_path(role))`, dann schließt `load_log` die offene Zeile des Agents und öffnet eine
neue mit `role`, `model` und der Soll-Spitze zu diesem Zeitpunkt (oder `NULL`). Ohne
`openrouter/`-Modell nur `prepare`, kein `refresh`, keine `load_log`-Zeile. Danach §4.1: Split mit
`launch.env`, `pane_run` mit `PATH` (nur `dispatch`, falls `bin`, wie in TP2) und `launch.setup`,
`opencode.start`. Die Instanz lädt die Soll-Rangfolge beim Start.

**Tastendruck:** `hooks.launch` ohne `refresh`; §4.1 mit der vorhandenen Soll-Rangfolge.

**Wiederverwendeter Pane** (`dispatch()`, Zweig „vorhandener Agent“, nur `kind = "opencode"`):

1. Blockade-Prüfung der Härtung wie heute. Bei `agent_blocked` endet `dispatch` sofort, ohne einen
   der folgenden Schritte (D27).
2. `hooks.reuse(herdr, entry, role, model, providers_cfg, *, registry_path)` mit `entry` = Eintrag aus
   dem `agent_list`, den `dispatch` schon hat, und dem `registry_path`, den `dispatch()` wie heute für
   den Waiter auflöst (in Tests injiziert, sonst `default_registry_path()`) und durchreicht:
   1. `store.bind_session` mit der `agent_session` aus `entry` (§7.2) — vor jedem `session_new`, damit
      die Session des letzten Auftrags gebunden ist; kein weiterer `agent list`.
   2. Bei `auto`: `refresh(role, model)`.
   3. `soll` = Zeile (`role`, `model`) in `consumer_provider`, `ist` = offene `load_log`-Zeile des
      Agents. Fehlt `ist`, gilt `ist.top_tag` als `NULL`, und der Modellvergleich unten entfällt.
   4. Nachladen ist nötig, wenn `soll` existiert und `soll.top_tag ≠ ist.top_tag` — unabhängig von
      `auto`, auch nach `providers apply`.
      - `srv = opencode.server_for(herdr, agent, entry)` ist `None` → Grund `no_server`; kein
        Nachladen.
      - `ist.model ≠ model` → Grund `model_changed`; kein Nachladen (die Instanz läuft mit einem
        anderen `--model`); die Soll-Rangfolge wirkt beim nächsten Start.
      - sonst: aktuelle `agent_id` einmal über `join.resolve_agent_id` auflösen (Registry aus
        `registry_path` über `bus`), `execute(SESSION_NEW)`, `dispose()`. Gelingt `dispose`: `load_log` wechselt die Zeile auf `soll.top_tag`, Grund
        `reloaded`, Rückgabe `exclude = <vorherige agent_id>` für den Waiter
        (`wait_for_agent_id(…, exclude=…)`, neuer Parameter), der nur eine andere `agent_id` nimmt.
        Scheitert `dispose`: Grund `reload_failed`, `load_log` unverändert, beim nächsten Dispatch
        neuer Versuch.
3. Ohne `reloaded`, oder mit `reloaded`, wenn `execute(SESSION_NEW)` `False` lieferte:
   `opencode.clear(…)` (§5).

`exclude` sichert das Fenster, bevor der alte MCP-Prozess endet; danach verwirft
`join.resolve_agent_id` dessen Eintrag ohnehin.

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
| `apply` | `observe.collect` mit `/activity`, dann je Verbraucher `refresh` mit erzwungenem Abruf, unabhängig von `auto` und `max_age_min` — samt `should_switch` und `load_log`-Wechsel für `llm:`-Verbraucher; schreibt Soll-Rangfolgen und Config-Dateien; laufende Panes laden bei ihrer nächsten Wiederverwendung nach (§6.5 Schritt 2.4) |

## 7. Teil D: Verlauf, Ist-Abgleich und Rückkopplung

Teil D hält fest, was die Rangliste vorhergesagt hat und was tatsächlich eintrat, und korrigiert damit
die Messwerte der Endpoints, die Spitze waren (D19–D23). Module: `providers/pricing.py` (ohne Ein- und
Ausgabe: geltende Preise, Kosten eines Requests, Mischpreis; auch für §6.3) und `providers/observe.py`
(Erfassung, `/activity`, Kennzahlen, Warnungen). `providers/store.py` bekommt die Lese- und Schreibfunktionen
dazu.

### 7.1 Tabellen

Gleiche Datenbank, gleiche `user_version = 1`: v1.0 ist nie ausgeliefert worden. Alle `REAL`-Zeitstempel
sind Epoch-Sekunden UTC; nur `ingested_until` ist wie `part.time_created` in Millisekunden.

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
  ingested_until INTEGER NOT NULL DEFAULT 0  -- part.time_created (ms) des zuletzt übernommenen Requests
);
CREATE TABLE request_obs (          -- ein beobachteter Request
  source         TEXT NOT NULL,     -- 'opencode' | 'llm'
  ref            TEXT NOT NULL,     -- part.id | OpenRouter-Generation-ID
  loader         TEXT NOT NULL,     -- Agentenname oder 'llm:<slug>' (wie load_log)
  model          TEXT NOT NULL,
  tag            TEXT,              -- Spitze aus load_log zum Zeitpunkt at
  provider_name  TEXT,              -- nur llm: wer tatsächlich bedient hat
  at             REAL NOT NULL,     -- Epoch-Sekunden UTC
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
| `await_task` endet (jeder Ausgang, `hooks.bind` in einem `finally`), nur `kind = "opencode"` | `dispatch` → `hooks.bind` → `store.bind_session` | `agent_session` aus einem `herdr.agent_list()`-Aufruf (nach abgelaufener Frist derselbe Aufruf wie für `session_error`); Upsert; ohne Session-ID nichts |
| wiederverwendeter Pane vor `session_new` (§6.5 Schritt 2.1), nur `kind = "opencode"` | `hooks.reuse` → `store.bind_session` | `agent_session` aus dem Listing-Eintrag, den `dispatch` schon hat; Upsert; ohne Session-ID nichts |
| Antwort in `llm.complete` | `llm` → `store.record_llm_request` | `request_obs` mit `source = 'llm'`, `ref` = Antwort-`id`, `loader = 'llm:<model>'`, `model` = Slug, `at` = Zeitpunkt der Antwort, `provider_name` = `provider`, `cache_read` = `usage.prompt_tokens_details.cached_tokens` (fehlt es: 0), `input` = `usage.prompt_tokens` − `cache_read`, `cache_write` = 0, `output` = `usage.completion_tokens`, `actual_cost` = `usage.cost`; `tps`, `tag` und `predicted_cost` bleiben leer. `tps` bleibt leer, weil die messbare Dauer die Wartezeit bis zum ersten Token enthält. Rückgabe von `complete` unverändert |
| `refresh`, `workspace up`, `providers list`, `check`, `apply` | `observe.collect` | siehe unten |

`observe.collect(with_activity)`:

1. **opencode:** Für jede Session in `session_bind` die `step-finish`-Teile aus `opencode.db`
   (`mode=ro`) mit `time_created > ingested_until`, nur bei `session.model` mit `providerID`
   `openrouter`. Je Teil eine Zeile in `request_obs`: `loader` = Agent, `model` = Slug,
   `at` = `time_created / 1000`, Tokens aus `tokens` (`output` = Ausgabe plus Reasoning), `tag` aus der
   `load_log`-Zeile des Agents mit `model` = Slug, die `at` enthält. `tps` = `output` / (Ende − Beginn)
   des Schritts in Sekunden;
   Beginn = frühestes `time.start` seiner `text`- und `reasoning`-Teile, sonst `time_created` seines
   ersten Teils; Ende = spätestes `time.end`, sonst `time_created` seines letzten Tool-Teils. Unter
   20 Ausgabetokens oder 0,2 s bleibt `tps` leer. Danach `ingested_until` fortschreiben.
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
   `<agent>.secret`-Dateien mit mtime älter als `history_days` (§3).

Ungebundene Sessions (interaktives opencode, Arbeit ohne `await_task` und ohne spätere
Wiederverwendung) werden nicht erfasst. Eine Latenz wird nicht gemessen (§2.4).

### 7.3 Kennzahlen und Rückkopplung

`observe.measures(model, tag)` über `request_obs` und `activity_day` der letzten `history_days`:

| Kennzahl | Berechnung |
|---|---|
| `tps_own`, `n_tps` | Median und Anzahl von `request_obs.tps` mit diesem `model` und `tag` |
| `cost_factor`, `n_cost` | Σ Ist / Σ Vorhersage über zwei Quellen. Saubere Tage (§7.4), deren `request_obs` dieses Tag tragen: Ist = Σ `usage` des Modells an diesem Datum, Vorhersage = Σ `predicted_cost` aller `request_obs` des Modells an diesem Datum (beide Quellen), Anzahl = deren Requests. Alle übrigen Tage: `llm`-Zeilen dieses Tags mit `actual_cost` und `predicted_cost`, je Zeile ein Request — an einem sauberen Tag zählen sie nur über den Tag. Σ Vorhersage = 0 → kein Faktor |
| `fallback_share` | Saubere Tage: Anteil der `requests` bei einem anderen `provider_name` als `endpoint.provider_name` des Tags. Alle übrigen Tage: Anteil der `llm`-Zeilen dieses Tags mit anderem `provider_name`; Zeilen ohne `provider_name` zählen nicht. Beides nach Requests gewichtet; an einem sauberen Tag zählen `llm`-Zeilen nur über den Tag |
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
kein Datum. `opencode.db` ist lesbar, und jede Session darin mit diesem Modell (`providerID`
`openrouter`) und einem `step-finish` an diesem Datum steht in `session_bind`. Jede `request_obs`-Zeile
des Modells an diesem Datum hat `tag` und `predicted_cost`, und alle tragen dasselbe `tag`. Nutzung
desselben Keys außerhalb dieses Rechners bleibt unsichtbar (§15); Sessions des Orchestrators und
interaktive opencode-Sessions mit demselben Modell machen ein Datum unsauber (§12).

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
| Soll gewechselt oder neu | `written` | Zeile und Config-Datei geschrieben |
| kein Key | `no_key` | nichts geschrieben |
| Netz-, HTTP- oder Parsefehler beim Abruf | `no_endpoints` | Bestand bleibt; Rangliste aus dem Bestand, falls vorhanden |
| kein Endpoint besteht | `no_candidate` | Soll bleibt |
| Datenbank nach `busy_timeout` belegt | `store_busy` | Soll bleibt, Start läuft weiter |
| Nachladen ohne Server | `no_server` | Soll bleibt, wirkt beim nächsten Start |
| Modell der Instanz weicht ab | `model_changed` | kein Nachladen |
| `dispose` scheitert | `reload_failed` | `load_log` unverändert, Versuch beim nächsten Dispatch |
| Agent blockiert (Härtung) | `agent_blocked` | wie heute; kein `refresh`, kein Nachladen, weder Server- noch Tastendruck-Weg (D27) |
| `pane_run` für das Passwort scheitert | `pane_run_failed` | wie TP2: kein Agent im Pane |
| Passwort-Datei fehlt (aufgeräumt) oder Server antwortet 401 | — | Weg ohne Server (§5); beim Nachladen `no_server` |
| `verify` scheitert zweimal (`dispatch`, `workspace up`) | `opencode_no_server` | `ok: false` |
| `verify` scheitert (Tastendruck) | `opencode_no_server` | Notification, Agent läuft ohne Server weiter |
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
| keine `agent_session` für den Agent | — | keine Bindung |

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
  eine Fixture-`opencode.db` mit `session`, `message` und `part`; Tabellentests für Abruf nur bei
  veralteten Daten, Filter, Schwellen mit effektivem Durchsatz, fehlende Messwerte, Nachrechnung,
  effektiver Mischpreis mit gekapptem Faktor, `should_switch` (keine Zeile für ein neues Modell der
  Rolle), `max_price` bei `max_price_factor` 0 und > 0, Einheiten (`preferred_max_latency` in s),
  `no_key`, `no_candidate`; dieselbe Rolle mit zwei Modellen (zwei Projekte): zwei Zeilen, eine
  `<role>.json` mit zwei Blöcken, ein Wechsel schreibt die Datei aus allen Zeilen der Rolle neu.
- `observe`: dieselbe Fixture-`opencode.db`; nur gebundene Sessions, Wasserstand `ingested_until`,
  `tag` aus `load_log`, `predicted_cost` aus der `price_log`-Zeile zum Zeitpunkt, tok/s-Näherung mit
  den Grenzen 20 Tokens und 0,2 s; `llm`-Zeilen bekommen `tag`; `/activity`-Fixture (datiert) mit zwei
  Endpoints desselben `provider_name`, höchstens ein Abruf je UTC-Tag, keiner ohne Key oder ohne
  `with_activity`; saubere und unsaubere Tage (ohne `activity_day`-Zeilen, heute, mit leerem `tag`, bei unlesbarer
  `opencode.db`); `time_created` in ms gegen Zeitstempel in Sekunden; `tag` nur aus `load_log`-Zeilen
  desselben Modells; `cost_factor` mit `min_samples`, Kappung und
  Σ Vorhersage 0; `fallback_share`; `discount_since`, `discount_ended` ab `written_at`; alle Warnungen
  aus §7.4 je (`consumer`, Modell); Aufräumen nach `history_days` samt offener `load_log`-Zeilen von
  Agents ohne Requests (nie `llm:`) und `.secret`-Dateien nach mtime.
- `hooks`: `launch` öffnet `load_log` mit `role` und Soll-Spitze, ohne `openrouter/`-Modell keine
  Zeile; `reuse` bindet aus `entry` ohne weiteren `agent list`, vergleicht Soll (`role`, Modell) mit der
  offenen `load_log`-Zeile, fehlendes Ist, `exclude` nur bei `reloaded`; `check`; keine Funktion wirft.
- `opencode`: Client gegen einen `http.server` im Thread (Basic-Auth, Health, Execute, Prompt mit
  `"sent"`/`"appended"`/`None`, Messages, Dispose, Fristen); `server_for` mit `process-info`-Fixtures,
  `entry` ohne eigenen `agent list`, fehlender Passwort-Datei und 401; `start` reicht `agent_blocked`,
  `agent_start_failed` und `opencode_stuck` durch, zweiter Versuch mit neuem Port und demselben
  `blocked`, keiner bei `retry=False`; `clear`, `prompt_or_type`, `last_error` mit Server, Fallback und
  `kind = "claude"` ohne `server_for`; `SESSION_NEW`; `setup` enthält den Pfad, nie das Passwort.
- `dispatch`: Herdr-Doubles aus `tests/doubles.py` — `env` ohne Passwort, `pane_run` erst mit `PATH`
  (falls `bin`), dann mit `setup`, `args` mit `--port`; zweiter Versuch nach `opencode_no_server` mit
  neuem Port; Wiederverwendung mit Soll = Ist, Soll ≠ Ist (`reloaded` samt `load_log`, `reload_failed`,
  `no_server`, `model_changed`); blockierter Agent: kein `reuse`, kein `clear`, kein Server-Aufruf;
  `exclude` im Waiter; alle Fallbacks aus §5 samt `"appended"` ohne Fallback; `hooks.bind` im `finally`
  bei jedem Ausgang von `await_task` (Erfolg, abgelaufene Frist, `agent_blocked`) und vor `session_new`,
  nie für `kind = "claude"`; Schlüssel `providers` ändert `ok` nicht.
- Importe, je in einem frischen Interpreter: nach `import lean_herdr.report` und nach
  `import lean_herdr.dispatch` steht kein Modul unter `lean_herdr.providers` in `sys.modules`; nach
  `import lean_herdr.llm` weder `sqlite3` noch `lean_herdr.providers`; nach
  `import lean_herdr.providers.store` kein anderes Modul aus `providers/`; `lean_herdr.opencode`
  importiert nichts aus `providers/`.
- `workspace`: `env` von `create_workspace` ohne Passwort-Bezug; `llm:`-`refresh` bei
  `[providers].auto` auch ohne `[models].auto`; `collect` mit `/activity` nur bei `[providers].auto`.
- `handlers`: Tastendruck ohne `refresh` und ohne zweiten Versuch; Inject über den Server und Fallback.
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
4. `pane_run` mit `export OPENCODE_SERVER_PASSWORD="$(cat …)"` in einem frisch gesplitteten
   zsh-Pane, nach der `PATH`-Zeile aus TP2: erreicht das Passwort opencode (`health` 200), und steht
   es nicht im Scrollback?
5. Weicht die opencode-Version von 1.18.29 ab: `session_new`, `dispose` mit Rückkehr von lean-ctx,
   Hänger bei belegtem Port, Basic-Auth, die Form von `session.model` und die Felder von
   `step-finish`, `text` und `reasoning` (`tokens`, `time`) erneut messen.
6. Registry-Einträge von lean-ctx vor und nach zehn `dispose` zählen (nur beobachten).
7. Gilt `discount` auch für die Preise in `overrides`? Einen Endpoint mit beidem suchen; bis dahin
   gelten sie wie die Basispreise als bereits rabattiert. Prüft OpenRouter `max_price` gegen den
   Override-Preis?
8. Enthält die Chat-Antwort `usage.cost` ohne `"usage": {"include": true}`? Falls nicht, sendet
   `llm.py` den Parameter mit.
9. Ändert sich `agent_session` in `herdr agent list` nach `session_new` über den Server (Teil B) wie
   nach `/clear`, und zeigt es am Ende von `await_task` auf die Session des Auftrags?
10. Liegt die tok/s-Näherung aus `opencode.db` für eine Spitze in der Größenordnung ihres
    OpenRouter-p50? Weicht sie systematisch ab, legt der Plan fest, dass `tps_own` nur für `tps_drift`
    zählt und nicht in §6.3/§6.4.
11. Schreiben `provider` in der Chat-Antwort, `provider_name` der Endpoints und `provider_name` in
    `/activity` denselben Anbieter gleich, und ist `model` in `/activity` der Slug oder ein Permaslug?
    Weichen sie ab, legt der Plan die Zuordnung fest — sonst zählt jeder `llm`-Request als
    ausgewichen und `activity_day` passt zu keinem Modell.
12. Beendet `_free_pane` (`ctrl-c`) eine opencode-Instanz, die am belegten Port hängt (§2.2)? Falls
    nicht, legt der Plan fest, wie der zweite Versuch in `opencode.start` den Pane frei bekommt — sonst
    endet er als `agent_start_failed` statt `opencode_no_server`.

## 11. Doku

| Datei | Änderung |
|---|---|
| `README.md` | opencode-Server je Pane (Port, Passwort, Datenbank); Anbieterwahl mit Rangregel samt `overrides`, Wechselregel, Soll und Ist, `[providers]`, `lean-herdr providers`; Teil D: Preisverlauf, Ist-Abgleich, Kennzahlen, Rückkopplung, saubere Tage, Warnungen |
| `INSTALL.md` | OpenRouter-Key als Voraussetzung für `[providers]`; `$OPENROUTER_MANAGEMENT_KEY` optional für `/activity`; Ort von `lean-herdr.db`, der erzeugten Configs und Passwort-Dateien |
| `templates/config.toml` | Block `[providers]` auskommentiert, samt der Schlüssel aus v1.1; eingecheckte Kopie byte-identisch, Lock-Eintrag |

## 12. Nicht-Ziele

- OpenRouter-Server-Tools, Auto Exacto als Sortierung, Qualitätssignale pro Endpoint
- Claude-Worker über OpenRouter
- neu ranken bei `no_reply`, `agent_error` oder dem Tastendruck; automatischer Neustart von Agents
- Wechsel des Modells (nur der Endpoint wechselt)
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
- Code, Kommentare, Tests, README, INSTALL und Commits Englisch; diese Spec Deutsch.
- Eingecheckte Kopien bleiben byte-identisch mit ihren Templates.
- Messwerte und Preise in Tests tragen ihr Datum.

## 14. Abnahme

- Alle Tests grün, `workspace check` ohne neue Fehler.
- In einem Wegwerf-Repo unter `~/Scripts`: opencode-Worker mit `openrouter/`-Modell über `dispatch`;
  `lean-herdr providers list` zeigt die Rangliste; nach `lean-herdr providers apply` mit geänderter
  Spitze führt der nächste Dispatch an denselben Worker zu `session_new` und `dispose` (Grund
  `reloaded`), eine neue `agent_id` erscheint, ein `ctx_tree`-Aufruf des Workers ist `completed`.
- Ein direkter Request mit dem `provider`-Objekt aus `consumer_provider` wird vom ersten Anbieter der
  Liste bedient.
- `llm generate` sendet das `provider`-Objekt seines Modells.
- Nach zwei Dispatches an denselben Worker stehen seine Requests mit `tag` und `predicted_cost` in
  `request_obs`; `providers list` zeigt für die Spitze `n_tps > 0`.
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
- Weitere Herdr-Wege über den Server, etwa Status und Abbruch.
- Eigener OpenRouter-Key für lean-herdr und `/activity?api_key_hash=`: jeder Tag wird sauber.
- Kostenprognose je Auftrag aus den Ist-Werten.
- Drift-Check der gelesenen OpenRouter-Felder gegen die OpenAPI-Baseline von openrouter-rs (Idee aus
  `scripts/openapi_drift.py`).
- `input_cache_write_1h`, sobald opencode es unterscheidet.
