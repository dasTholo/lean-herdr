# lean-herdr: Anbieterwahl und opencode-Server — Teilprojekt „Anbieterwahl“ — Design v1.0

**Stand:** 2026-09-15 · **Status:** beschlossen, nicht implementiert
**Anlass:** Welcher OpenRouter-Anbieter ein Modell bedient, entscheidet heute OpenRouter allein.
Das Teilprojekt fragt die Endpoints je Modell ab, bildet eine Rangliste aus Preis nach Rabatt,
Durchsatz, Latenz und Uptime und richtet sie mit Fallback für opencode-Agents und `llm.py` ein.
Damit eine neue Rangliste in einem laufenden Pane wirkt, bekommt jede opencode-Instanz einen
erreichbaren Server; dieselbe Schnittstelle ersetzt die Tastendruck-Wege von `/clear`, Klingel
und Inject.
**Bezug:** `2026-09-14-lean-herdr-plan-design.md` (§1.1, §13, §16: Teilprojekt Anbieterwahl);
`2026-09-04-lean-herdr-rollenmodelle-und-katalog-design.md` (`openrouter.py`, Katalog, Overlay);
`2026-09-01-lean-herdr-design.md` (Lebensdauer eines Arbeiters, H4);
`2026-09-03-lean-herdr-auftragslog-design.md` §4 (Datenverzeichnis, `agent_id` als Bereitschaftsbeleg)
**Voraussetzung:** TP2 ist auf `main` gemergt; die Mess-Tasks aus §9 laufen vor dem ersten Code-Task.
**Betrifft:** neu `lean_herdr/store.py`, `lean_herdr/opencode.py`, `lean_herdr/providers.py`;
geändert `dispatch.py`, `workspace.py`, `handlers.py`, `export.py`, `llm.py`, `settings.py`,
`cli.py`, `checkcmd.py`; `lean_herdr/templates/config.toml` samt eingecheckter Kopie und Lock;
`README.md`, `INSTALL.md`; Tests.

---

## 1. Einordnung

### 1.1 Drei Teile

| Teil | Inhalt | Reihenfolge |
|---|---|---|
| A | opencode-Server als gemeinsame Schnittstelle: Port und Passwort je Start, ein Startweg für alle opencode-Panes, Client | 1 |
| B | `/clear`, Klingel, `session_error` und Inject gehen über den Server; Herdr-Weg und `opencode.db` bleiben Fallback | 2 |
| C | Anbieterwahl: Rangliste, Einrichtung für opencode-Agents und `llm.py`, Wechsel bei Wiederverwendung | 3 |

B nutzt den Server bei jedem Dispatch, bevor C den Reload darauf setzt; Fehler der Grundlage
fallen so früh auf. Alle drei Teile teilen den Speicher aus §3.

### 1.2 Entscheidungen

| # | Entscheidung |
|---|---|
| D1 | Die Rangliste ist deterministisch: `GET /models/<id>/endpoints` plus Zahlenvergleich. Kein Server-Tool (`search_models` liefert weder Preis noch Endpoints). |
| D2 | Verbraucher sind `[llm]` (Commit-Generator, Pre-Review-Judge) und opencode-Rollen mit einem Modell `openrouter/<slug>`. `kind = "claude"` bleibt unberührt. |
| D3 | Der OpenRouter-Key ist Voraussetzung. Ohne Key: Grund `no_key`, nichts wird geschrieben, kein Start wird blockiert. |
| D4 | Zugelassen sind die Quantisierungen `fp8`, `mxfp8`, `fp16`, `bf16`, `fp32`, `unknown`; die Liste ist konfigurierbar. |
| D5 | Rangregel: erst Pflichtfilter und Schwellen, dann aufsteigend nach Mischpreis. |
| D6 | Mischpreis = Token-Anteile des Verbrauchers × Preise des Endpoints; die Anteile stammen aus seinen letzten Sessions in `opencode.db` (nur lesend), sonst aus Defaults. |
| D7 | `provider.order` wird festgeschrieben, für Agents und `llm.py`, mit `allow_fallbacks: true`. Auto Exacto ist für diese Requests damit bewusst aus. |
| D8 | Neu gerankt wird beim Start eines opencode-Panes, bei seiner Wiederverwendung, bei `workspace up` und über `lean-herdr providers apply` — nur mit `[providers].auto = true` (ausgenommen `apply`) und frühestens nach `max_age_min`. Nicht bei `no_reply` oder `agent_error`. |
| D9 | Gewechselt wird nur, wenn die bisherige Spitze eine Schwelle verfehlt oder der Kandidat billiger und höchstens `switch_tolerance` langsamer ist. |
| D10 | Eine neue Rangliste wirkt im laufenden Pane über `POST /instance/dispose`, nicht über einen Neustart. |
| D11 | Jeder opencode-Pane bekommt `--port` und ein zufälliges `OPENCODE_SERVER_PASSWORD` je Start. `dispatch`, `workspace up` und der Tastendruck nutzen denselben Startweg. |
| D12 | Teil B stellt `/clear`, Klingel, `session_error` und Inject auf den Server um; ohne Server gilt der heutige Weg. |
| D13 | Speicher ist eine eigene SQLite-Datenbank unter `lean_ctx_data_dir()/lean-herdr/`. In `opencode.db` und in lean-ctx-Speicher schreibt lean-herdr nicht. |
| D14 | Je opencode-Agent eine erzeugte `OPENCODE_CONFIG`, außerhalb des Repos, nur mit dem `provider`-Block. |
| D15 | `sqlite3` und `json` aus der stdlib. Kein `orjson`, kein Turso, kein asyncio. |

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

### 2.3 Speicher und Laufzeit

| Messung | Ergebnis |
|---|---|
| lean-ctx-Aufräumer | `purge_stale_indices`/`prune_graph_caches` nur `graphs/`, `prune_bm25_caches` nur `vectors/`, `sweep_stale_sessions` nur `rd/`; `lean-ctx uninstall` löscht das ganze Datenverzeichnis (Code-Durchsicht) |
| lean-ctx-Wissen | `knowledge/<hash>/knowledge.json`, Kappe, Zerfall, Injektion in Agent-Kontexte — ungeeignet für Ports, Passwörter, Ranglisten |
| Importkosten `/usr/bin/python3` 3.14.7 | `sys` 10,3 ms, `sqlite3` 14,4 ms, `json` 17,1 ms, `orjson` 27,5 ms (Arch-Paket) |
| Turso | `turso` 41,7 ms Import plus `SyntaxWarning`; Anleitung: „No multi-process access“, `--experimental-multiprocess-wal` nicht produktionsreif; pyturso 0.7.2 |
| `orjson.loads` | 16 µs gegenüber 45 µs (`json`) für 6,8 KB |
| Produktions-LOC | `dispatch.py` 629, `checkcmd.py` 408, `llm.py` 347, `settings.py` 326, `workspace.py` 245, `catalog.py` 245, `herdr.py` 230, `handlers.py` 157, `export.py` 109, `cli.py` 49, `openrouter.py` 46 |

## 3. Speicher (`store.py`)

**Ort:** `lean_ctx_data_dir()/lean-herdr/lean-herdr.db`. Die einzige Auflösung ist `store.path()`,
gebaut auf `orderlog.lean_ctx_data_dir()`; keine zweite Konstante daneben.

**Betrieb:** `journal_mode = WAL`, `busy_timeout = 2000` ms, `PRAGMA user_version = 1`. Jeder Zugriff
öffnet eine kurze Verbindung; Schreibzugriffe laufen in einer Transaktion. `llm.py` öffnet mit
`mode=ro` und legt die Datei nie an. `store.py` importiert nur stdlib und `orderlog`.

```sql
CREATE TABLE server (
  agent      TEXT PRIMARY KEY,   -- Herdr-Agentenname
  root       TEXT NOT NULL,      -- kanonischer Projekt-Root
  pane       TEXT NOT NULL,
  port       INTEGER NOT NULL,
  password   TEXT NOT NULL,
  started_at REAL NOT NULL
);
CREATE TABLE endpoint (
  model TEXT NOT NULL, tag TEXT NOT NULL,
  provider_name TEXT, quantization TEXT, status INTEGER,
  prompt REAL, completion REAL, cache_read REAL, cache_write REAL, discount REAL,
  uptime_30m REAL, uptime_1d REAL, throughput_p50 REAL, latency_p50_ms REAL,
  tools INTEGER NOT NULL, reasoning INTEGER NOT NULL, context_length INTEGER,
  fetched_at REAL NOT NULL,
  PRIMARY KEY (model, tag)
);
CREATE TABLE consumer_provider (
  consumer      TEXT PRIMARY KEY, -- Agentenname oder 'llm:<slug>'
  model         TEXT NOT NULL,
  top_tag       TEXT NOT NULL,
  provider_json TEXT NOT NULL,     -- das provider-Objekt, wie gesendet
  mix_json      TEXT NOT NULL,     -- die verwendeten Anteile
  written_at    REAL NOT NULL
);
```

`endpoint` wird je Modell in einer Transaktion ersetzt. `server` und `consumer_provider` werden per
Upsert geschrieben; Zeilen beendeter Agents bleiben stehen und werden beim nächsten Start desselben
Namens überschrieben.

**Erzeugte opencode-Config:** `lean_ctx_data_dir()/lean-herdr/opencode/<agent>.json`, ganz geschrieben
(`mkstemp` + `os.replace`), Inhalt ausschließlich
`{"provider": {"openrouter": {"models": {"<slug>": {"options": {"provider": {…}}}}}}}`. `permission`
und `mcp` verwaltet lean-ctx in den opencode-Configs; die Datei berührt sie nie.

**Eine neuere Schema-Version** als der Code kennt, macht die Datenbank unbenutzbar: jeder Leser nimmt
den Fallback, `workspace check` meldet `store_version`.

## 4. Teil A: opencode-Server

### 4.1 Startweg

`opencode.prepare(root, agent) -> Launch` mit `env`, `args`, `port`, `password`:

1. freier Port über `bind(("127.0.0.1", 0))`, Passwort über `secrets.token_urlsafe(24)`;
2. Upsert in `server`;
3. `env = {"OPENCODE_SERVER_PASSWORD": password, "OPENCODE_CONFIG": <Config-Pfad des Agents>}`,
   `args = ["--port", str(port)]`.

`dispatch()` (neuer Pane) und `workspace.start_orchestrator()` (damit `workspace up` und
`handle_bootstrap`) rufen `prepare` für `kind = "opencode"`, geben `env` an `pane split` und hängen
`args` an die Agent-Argumente. Nach erfolgreichem `start_agent` prüft `opencode.verify(port,
password, timeout_s)` `GET /global/health` bis HTTP 200, höchstens bis zur `ready_timeout_s` des Aufrufers. Scheitert das, heißt der Fehler
`opencode_no_server`: Pane freimachen (`_free_pane`), genau ein zweiter Versuch mit neuem Port und
Passwort, danach geht der Fehler an den Aufrufer.

### 4.2 Wiederfinden

`opencode.server_for(herdr, agent) -> Server | None`: Pane aus `agent_list`, `--port` aus dem
`argv` von `pane_process_info`, Zeile aus `server`. Stimmen Port und Zeile nicht überein oder fehlt
eins davon, ist die Antwort `None`.

### 4.3 Client

`Server` spricht über `urllib` mit Basic-Auth (`opencode:<password>`), Frist je Aufruf 5 s, wirft nie.

| Methode | Aufruf | Antwort |
|---|---|---|
| `health()` | `GET /global/health` | `bool` |
| `execute(command)` | `POST /tui/execute-command {"command"}` | `bool` |
| `prompt(text)` | `POST /tui/append-prompt {"text"}`, dann `POST /tui/submit-prompt` | `bool` |
| `messages(session_id)` | `GET /session/{id}/message` | Liste oder `None` |
| `dispose()` | `POST /instance/dispose` | `bool` |

`SESSION_NEW = "session_new"` ist eine Konstante; ein Test schreibt den Wert fest, weil die API jeden
Namen mit `true` beantwortet.

## 5. Teil B: bestehende Stellen

Nur `kind = "opencode"`; ohne Server (`server_for` gibt `None`) oder bei `False`/`None` gilt der
heutige Weg.

| Stelle | Neu | Fallback |
|---|---|---|
| `dispatch()`, Zweig „vorhandener Agent“ | `execute(SESSION_NEW)` | `agent_prompt(name, "/clear", wait=False)` (H4) |
| `await_task()`, Klingel | `prompt(WAKE_PROMPT…)` | `agent_prompt(…, wait=False)` |
| `await_task()`, Frist abgelaufen | `messages(session_id)` → `export.find_error` | `export.session_error` über `opencode.db` |
| `handlers.handle_inject` | `prompt(digest)` | `agent_prompt(…, wait=False)` |

Der Fallback von `session_error` bleibt nötig: ein abgestürzter Worker hat keinen Server mehr, und
genau dann wird nach dem Fehler gesucht. `WAKE_PROMPT` und `find_error` bleiben unverändert.

## 6. Teil C: Anbieterwahl

### 6.1 Konfiguration `[providers]`

Neuer Root-Schlüssel `providers` in `settings.ROOT_KEYS`, `ProvidersSettings` mit derselben Strenge
wie `ModelsSettings` (unbekannter Schlüssel, falscher Typ, Wert außerhalb des Bereichs →
`SettingsError`).

| Schlüssel | Typ, Bereich | Default |
|---|---|---|
| `auto` | bool | `false` |
| `max_age_min` | Zahl > 0 | `10.0` |
| `min_uptime` | 0–100, 0 = keine Schwelle | `0.0` |
| `min_throughput_p50` | ≥ 0 tok/s, 0 = keine Schwelle | `0.0` |
| `max_latency_p50_s` | ≥ 0 s, 0 = keine Obergrenze | `0.0` |
| `quantizations` | Liste aus den OpenRouter-Werten | `["fp8", "mxfp8", "fp16", "bf16", "fp32", "unknown"]` |
| `switch_tolerance` | 0 ≤ t < 1 | `0.25` |
| `mix_sessions` | Ganzzahl ≥ 1 | `20` |
| `mix_input`, `mix_cache_read`, `mix_cache_write`, `mix_output` | je 0–1, Summe > 0 | `0.30`, `0.69`, `0.0`, `0.01` |
| `llm_mix_input`, `llm_mix_output` | je 0–1, Summe > 0 | `0.97`, `0.03` |

Das Template trägt den Block auskommentiert, mit Kopfzeile „needs an OpenRouter key“ und dem Hinweis,
dass OpenRouter selbst unter 95 % Uptime herabstuft.

### 6.2 Verbraucher

| Verbraucher | `consumer` | Modell | Pflichtparameter | Anteile |
|---|---|---|---|---|
| opencode-Agent | Herdr-Agentenname | `[roles.<role>].model` ohne Präfix `openrouter/` | `tools` | aus `opencode.db` für `session.agent = <role>` |
| Commit-Generator, Judge | `llm:<slug>` | aufgelöstes `model` und `prereview_model` auf Datei-Ebene (config > Overlay > eingebauter Default) | `reasoning` | `llm_mix_*` |

Ausgelassen: `kind = "claude"`, Modelle ohne Präfix `openrouter/`, ein Orchestrator mit leerem
`model`. Ein Modell, das nur über `$LEAN_HERDR_LLM_MODEL` kommt, hat keine Zeile und läuft ohne
`provider`-Objekt.

### 6.3 Rangregel

1. **Abruf:** `GET /models/<slug>/endpoints` mit Key über `openrouter.request`, Frist 3 s; die Zeilen
   in `endpoint` ersetzen. Ist `fetched_at` jünger als `max_age_min`, gilt der Bestand.
2. **Pflichtfilter:** `supported_parameters` enthält den Pflichtparameter; `quantization` steht in
   `quantizations`.
3. **Schwellen:** Uptime ist `uptime_30m` und `uptime_1d`, soweit vorhanden, beide ≥ `min_uptime`;
   `throughput_p50 ≥ min_throughput_p50`; `latency_p50_ms / 1000 ≤ max_latency_p50_s`. Fehlt jeder
   Messwert zu einer gesetzten Schwelle, ist sie nicht bestanden.
4. **Anteile:** die letzten `mix_sessions` Sessions in `opencode.db` (`mode=ro`) mit passendem
   `session.agent` und `json_extract(model, '$.id') = <slug>`, nach `time_updated` absteigend;
   Summen `a_in = tokens_input`, `a_read = tokens_cache_read`, `a_write = tokens_cache_write`,
   `a_out = tokens_output + tokens_reasoning`, normiert. Keine Session oder Summe 0 → Defaults.
5. **Mischpreis:** `a_in·prompt + a_read·cache_read + a_write·cache_write + a_out·completion`;
   fehlt `cache_read` oder `cache_write`, zählen diese Tokens zum Prompt-Preis.
6. **Ergebnis:** aufsteigend nach Mischpreis, gleicher Preis nach `tag`. Das `provider`-Objekt ist
   `{"order": [tags…], "allow_fallbacks": true, "quantizations": […]}`, dazu
   `"preferred_min_throughput": {"p50": x}` und `"preferred_max_latency": {"p50": y}`, wenn die
   jeweilige Schwelle gesetzt ist. Kein Endpoint übrig → Grund `no_candidate`.

### 6.4 Wechselregel

`should_switch(bisher, kandidat) -> bool` mit `bisher = consumer_provider.top_tag`:

- keine Zeile → schreiben, kein Reload (der Pane startet ohnehin mit der neuen Datei);
- `bisher` besteht Filter oder Schwellen nicht mehr → wechseln;
- `kandidat == bisher` → nicht wechseln;
- sonst wechseln, wenn Mischpreis(kandidat) < Mischpreis(bisher) **und**
  `throughput_p50(kandidat) ≥ (1 − t)·throughput_p50(bisher)` **und**
  `latency_p50(kandidat) ≤ (1 + t)·latency_p50(bisher)` mit `t = switch_tolerance`; fehlt einer der
  vier Messwerte, zählt die Bedingung als erfüllt.

Ohne Wechsel bleibt `consumer_provider` unverändert, auch wenn sich die Plätze dahinter verschoben
haben.

### 6.5 Abläufe

**Neuer opencode-Pane:** `providers.refresh(agent)` (bei `auto` und veralteten Daten) schreibt
`consumer_provider` und die Config-Datei → §4.1.

**Wiederverwendeter Pane** (`dispatch()`, Zweig „vorhandener Agent“):

1. `refresh(agent)` bei `auto` und veralteten Daten, dann `should_switch`.
2. Kein Wechsel: `execute(SESSION_NEW)` (§5).
3. Wechsel: Config-Datei neu schreiben → `execute(SESSION_NEW)` → `dispose()` → erst dann
   `consumer_provider` aktualisieren. Der Waiter akzeptiert nur eine `agent_id`, die sich von der
   vorherigen unterscheidet.

**`workspace up`:** nach dem Katalog-Check `refresh` für die `llm:`-Verbraucher.

**`llm.py`:** nach der Auflösung des Modells `store.read_provider("llm:<slug>")`; vorhanden → Feld
`provider` im Request; jeder Fehler → kein Feld. `llm.py` importiert weder `providers.py` noch
`opencode.py`.

### 6.6 CLI

`lean-herdr providers list|check|apply`, eine JSON-Zeile auf stdout, Exit immer 0 (wie `models`).

| Befehl | Wirkung |
|---|---|
| `list` | je Verbraucher die Rangliste mit Mischpreis, Messwerten, `status` und Ausschlussgrund; schreibt nichts |
| `check` | je Verbraucher, ob `should_switch` wechseln würde; schreibt nichts |
| `apply` | rankt unabhängig von `auto` und `max_age_min`, schreibt Zeilen und Config-Dateien; laufende Panes übernehmen das bei ihrer nächsten Wiederverwendung |

## 7. Fehlerbild

| Situation | Verhalten |
|---|---|
| `llm.py`: Datenbank fehlt, gesperrt, fremde Version | kein `provider`-Objekt, keine Ausnahme |
| `refresh` ohne Key | `no_key`; nichts geschrieben |
| Netz-, HTTP- oder Parsefehler beim Abruf | `no_endpoints`; Bestand bleibt |
| kein Endpoint besteht | `no_candidate`; Bestand bleibt |
| Datenbank nach `busy_timeout` belegt | `store_busy`; Bestand bleibt, Start läuft weiter |
| `verify` scheitert | `opencode_no_server`, ein zweiter Versuch mit neuem Port, dann Fehler |
| `server_for` findet keinen passenden Server | Fallback nach §5 |
| `dispose` scheitert | vorherige Config-Datei wiederherstellen, `consumer_provider` unverändert, Grund `reload_failed` |
| keine neue `agent_id` bis zur Frist | `no_agent_id` wie heute |
| `workspace check` bei `[providers].auto = true` | meldet fehlenden Key und `store_version` |

## 8. Tests

- `store`: temporäres Datenverzeichnis über `LEAN_CTX_DATA_DIR`; Schema, Upsert, Ersetzen je Modell,
  belegte Datenbank mit zwei Verbindungen, fremde `user_version`.
- `providers`: Fixtures aus den Messungen von §2 (deepseek-v3.2 mit und ohne Key, GLM 4.6 mit
  `status` −2/−5, gemini-3.8-flash mit Tier-Endpoints); eine Fixture-`opencode.db` mit Tabelle
  `session`; Tabellentests für Filter, Schwellen, fehlende Messwerte, Mischpreis, `should_switch`,
  `no_key`, `no_candidate`.
- `opencode`: Client gegen einen `http.server` im Thread (Basic-Auth, Health, Execute, Prompt,
  Messages, Dispose, Fristen); `server_for` mit `process-info`-Fixtures; `SESSION_NEW`.
- `dispatch`/`workspace`/`handlers`: Herdr-Doubles aus `tests/doubles.py` — `env` und `args` beim
  Start, zweiter Versuch nach `opencode_no_server`, Wiederverwendung mit und ohne Wechsel,
  `reload_failed`, alle Fallbacks aus §5.
- `llm`: `provider` im Request bei vorhandener Zeile; fehlende oder kaputte Datenbank ändert nichts.
- `settings`: `[providers]` mit allen Grenzfällen aus §6.1.
- Kein Test ruft echtes opencode, Herdr oder das Netz.

## 9. Mess-Tasks am Anfang des Plans

1. Produktions-LOC nach dem TP2-Merge neu messen; `dispatch.py` bekommt nur Aufrufe.
2. Importkosten von `store.py` auf `/usr/bin/python3` messen (Commit-Pfad).
3. Weicht die opencode-Version von 1.18.29 ab: `session_new`, `dispose` mit Rückkehr von lean-ctx,
   Hänger bei belegtem Port, Basic-Auth und die Form von `session.model` erneut messen.
4. Registry-Einträge von lean-ctx vor und nach zehn `dispose` zählen (nur beobachten).

## 10. Doku

| Datei | Änderung |
|---|---|
| `README.md` | opencode-Server je Pane (Port, Passwort, Datenbank); Anbieterwahl mit Rangregel, Wechselregel, `[providers]`, `lean-herdr providers` |
| `INSTALL.md` | OpenRouter-Key als Voraussetzung für `[providers]`; Ort von `lean-herdr.db` und der erzeugten Configs |
| `templates/config.toml` | Block `[providers]` auskommentiert; eingecheckte Kopie byte-identisch, Lock-Eintrag |

## 11. Nicht-Ziele

- OpenRouter-Server-Tools, Auto Exacto als Sortierung, Qualitätssignale pro Endpoint
- Claude-Worker über OpenRouter
- neu ranken bei `no_reply` oder `agent_error`; automatischer Neustart von Agents
- Wechsel des Modells (nur der Endpoint wechselt)
- Schreiben in `opencode.db`, in lean-ctx-Speicher oder über `PATCH /config`
- Turso, `orjson`, asyncio
- `session_id` für Sticky Routing
- Aufräumen der lean-ctx-Registry
- Reload laufender Panes durch `providers apply`

## 12. Randbedingungen

- Keine Datei unter `lean_herdr/` über 800 Produktions-LOC, Ziel 600; die Logik liegt in den drei
  neuen Modulen.
- `dependencies = []` bleibt; der Commit-Pfad nutzt nur stdlib und wirft nie.
- Code, Kommentare, Tests, README, INSTALL und Commits Englisch; diese Spec Deutsch.
- Eingecheckte Kopien bleiben byte-identisch mit ihren Templates.
- Messwerte und Preise in Tests tragen ihr Datum.

## 13. Abnahme

- Alle Tests grün, `workspace check` ohne neue Fehler.
- In einem Wegwerf-Repo unter `~/Scripts`: opencode-Worker mit `openrouter/`-Modell über `dispatch`;
  `lean-herdr providers list` zeigt die Rangliste; ein erzwungener Wechsel bei Wiederverwendung
  führt zu `session_new` und `dispose`, eine neue `agent_id` erscheint, ein `ctx_tree`-Aufruf des
  Workers ist `completed`.
- Ein direkter Request mit dem `provider`-Objekt aus `consumer_provider` wird vom ersten Anbieter der
  Liste bedient.
- `llm generate` sendet das `provider`-Objekt seines Modells.

## 14. Offen für später

- Turso ab 1.0, sobald Zugriff aus mehreren Prozessen nicht mehr experimentell ist (Dateiformat
  kompatibel, kein Datenumzug).
- Tool-Call-Qualität pro Endpoint in der Rangregel, sobald OpenRouter sie per API liefert.
- Bedeutung von `status`, sobald dokumentiert.
- Weitere Herdr-Wege über den Server, etwa Status und Abbruch.
