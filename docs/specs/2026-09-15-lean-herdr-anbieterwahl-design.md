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
`2026-09-01-lean-herdr-design.md` (Lebensdauer eines Arbeiters, H4, H9);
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
| A | opencode-Server als gemeinsame Schnittstelle: Passwort je Pane, Port je Start, ein Startweg für alle opencode-Panes, Client | 1 |
| B | `/clear`, Klingel, `session_error` und Inject gehen über den Server; Herdr-Weg und `opencode.db` bleiben Fallback | 2 |
| C | Anbieterwahl: Rangliste, Soll-Rangfolge für opencode-Agents und `llm.py`, Nachladen bei Wiederverwendung | 3 |

B nutzt den Server bei jedem Dispatch, bevor C das Nachladen darauf setzt; Fehler der Grundlage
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
| D8 | Neu gerankt wird beim Start eines opencode-Panes über `dispatch` oder `workspace up`, bei seiner Wiederverwendung, bei `workspace up` für die `llm:`-Verbraucher und über `lean-herdr providers apply` — außer bei `apply` nur mit `[providers].auto = true`. Der **Abruf** der Endpoints geschieht je Modell frühestens nach `max_age_min`; die Rangliste selbst entsteht bei jedem Anlass aus dem Bestand. Kein Neu-Ranken bei `no_reply`, `agent_error` oder dem Tastendruck. |
| D9 | Die Soll-Rangfolge wechselt nur, wenn die bisherige Spitze eine Schwelle verfehlt oder der Kandidat billiger und höchstens `switch_tolerance` langsamer ist. |
| D10 | Soll und Ist sind getrennt: `consumer_provider` hält die Soll-Rangfolge, `server.loaded_top_tag` die Spitze, die die laufende Instanz geladen hat. Weichen sie bei einer Wiederverwendung ab, lädt die Instanz über `POST /instance/dispose` nach — unabhängig von `auto`. Kein Neustart. |
| D11 | Jeder opencode-Pane bekommt ein zufälliges Passwort je Pane und einen Port je Start. Das Passwort liegt in einer Datei mit Modus 0600 und erreicht die Shell über `pane_run`, nie über `argv`. `dispatch`, `workspace up` und der Tastendruck nutzen denselben Startweg. |
| D12 | Teil B stellt `/clear`, Klingel, `session_error` und Inject auf den Server um; ohne Server gilt der heutige Weg. |
| D13 | Speicher ist eine eigene SQLite-Datenbank unter `lean_ctx_data_dir()/lean-herdr/`. In `opencode.db` und in lean-ctx-Speicher schreibt lean-herdr nicht. |
| D14 | Je opencode-Agent eine erzeugte `OPENCODE_CONFIG`, außerhalb des Repos, nur mit dem `provider`-Block; sie enthält immer die Soll-Rangfolge. |
| D15 | `sqlite3` und `json` aus der stdlib. Kein `orjson`, kein Turso, kein asyncio. |
| D16 | Kein Grund der Anbieterwahl lässt einen Start, `dispatch` oder `workspace up` scheitern. Fatal ist nur `opencode_no_server` nach dem zweiten Versuch: eine Instanz auf belegtem Port hängt (§2.2). |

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

## 3. Speicher (`store.py`)

**Ort:** `lean_ctx_data_dir()/lean-herdr/lean-herdr.db`. Die einzige Auflösung ist `store.path()`,
gebaut auf `orderlog.lean_ctx_data_dir()`; keine zweite Konstante daneben. `store.py` importiert nur
stdlib und `orderlog`.

**Rechte:** `lean-herdr/opencode/` entsteht mit Modus 0700, Datenbank, Passwort- und Config-Dateien
mit 0600.

**Betrieb:** `journal_mode = WAL`, `busy_timeout = 2000` ms für Schreiber, `PRAGMA user_version = 1`.
Jeder Zugriff öffnet eine kurze Verbindung; Schreibzugriffe laufen in einer Transaktion. `llm.py`
öffnet mit `mode=rw` ohne `c` (legt die Datei nie an), `busy_timeout = 200` ms, und liest nur (§9).

```sql
CREATE TABLE server (
  agent          TEXT PRIMARY KEY,  -- Herdr-Agentenname
  root           TEXT NOT NULL,     -- kanonischer Projekt-Root
  pane           TEXT NOT NULL,
  port           INTEGER NOT NULL,
  loaded_model   TEXT,              -- Slug, mit dem die Instanz läuft; NULL ohne openrouter-Modell
  loaded_top_tag TEXT,              -- Spitze der geladenen Rangfolge; NULL = keine
  started_at     REAL NOT NULL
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
CREATE TABLE consumer_provider (    -- Soll-Rangfolge
  consumer      TEXT PRIMARY KEY,   -- Agentenname oder 'llm:<slug>'
  model         TEXT NOT NULL,
  top_tag       TEXT NOT NULL,
  provider_json TEXT NOT NULL,      -- das provider-Objekt, wie gesendet
  mix_json      TEXT NOT NULL,      -- die verwendeten Anteile
  written_at    REAL NOT NULL
);
```

`endpoint` wird je Modell in einer Transaktion ersetzt. `server` und `consumer_provider` werden per
Upsert geschrieben; Zeilen beendeter Agents bleiben stehen und werden beim nächsten Start desselben
Namens überschrieben.

**Dateien je Agent** unter `lean_ctx_data_dir()/lean-herdr/opencode/`:
- `<agent>.json` — erzeugte `OPENCODE_CONFIG`, ganz geschrieben (`mkstemp` + `os.replace`), Inhalt
  ausschließlich `{"provider": {"openrouter": {"models": {"<slug>": {"options": {"provider": {…}}}}}}}`
  mit der Soll-Rangfolge. `permission` und `mcp` verwaltet lean-ctx in den opencode-Configs; die
  Datei berührt sie nie. Ohne Soll-Rangfolge existiert sie nicht (unschädlich, §2.2).
- `<agent>.secret` — das Passwort des Panes.

**Eine neuere Schema-Version** als der Code kennt, macht die Datenbank unbenutzbar: jeder Leser nimmt
den Fallback, `workspace check` meldet `store_version`.

## 4. Teil A: opencode-Server

### 4.1 Startweg

`opencode.prepare(root, agent) -> Launch` mit `env`, `setup`, `args`, `port`:

1. Passwort über `secrets.token_urlsafe(24)` in `<agent>.secret` (0600).
2. Freier Port über `bind(("127.0.0.1", 0))`.
3. `env = {"OPENCODE_CONFIG": <Pfad von <agent>.json>}` für `pane_split`.
4. `setup = 'export OPENCODE_SERVER_PASSWORD="$(cat <shlex-quotierter Pfad von <agent>.secret>)"'`
   für `pane_run` direkt nach dem Split — derselbe Weg wie TP2s `PATH`-Zusatz. Das Passwort steht nie
   in `argv`, nie im `env` von `create_workspace` und nie im Scrollback.
5. `args = ["--port", str(port)]`, angehängt an die opencode-Argumente.
6. Upsert in `server` mit `loaded_model` und `loaded_top_tag` aus der Soll-Rangfolge zu diesem
   Zeitpunkt (oder `NULL`).

`dispatch()` (neuer Pane) und `workspace.start_orchestrator()` (damit `workspace up` und
`handle_bootstrap`) rufen `prepare` für `kind = "opencode"`. `start_orchestrator` gibt `env` nur an
`pane_split`, nicht an `create_workspace`.

Nach erfolgreichem `start_agent` prüft `opencode.verify(port, secret, timeout_s)` `GET
/global/health` bis HTTP 200, höchstens bis zur Frist des Aufrufers. Die bestehenden Fehler von
`start_agent` (`agent_start_failed`, `opencode_stuck` mit eigenem zweiten Versuch) kommen davor und
bleiben unverändert.

| Aufrufer | `verify` scheitert |
|---|---|
| `dispatch()`, `workspace up` | `_free_pane`, zweiter `start_agent` im selben Pane mit neuem Port (gleiches Passwort, `server` aktualisiert), erneut `verify`; scheitert auch das: `ok: false`, `error: "opencode_no_server"` |
| Tastendruck (`handle_bootstrap`) | kein zweiter Versuch; `verify` nur im Restbudget von `KEYSTROKE_READY_TIMEOUT_S`; Notification `lean-herdr: opencode_no_server` |

### 4.2 Wiederfinden

`opencode.server_for(herdr, agent) -> Server | None`: Pane aus `agent_list`, `--port` aus dem `argv`
von `pane_process_info`, Zeile aus `server`, Passwort aus `<agent>.secret`. Fehlt eins davon oder
stimmt der Port nicht mit der Zeile überein, ist die Antwort `None`.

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

Nur `kind = "opencode"`. Ohne Server (`server_for` gibt `None`) gilt der heutige Weg.

| Stelle | Neu | Fallback |
|---|---|---|
| `dispatch()`, Zweig „vorhandener Agent“ | `execute(SESSION_NEW)` | bei `None`-Server oder `False`: `agent_prompt(name, "/clear", wait=False)` (H4) |
| `await_task()`, Klingel | `prompt(WAKE_PROMPT…)` | nur bei `None`: `agent_prompt(…, wait=False)` |
| `await_task()`, Frist abgelaufen | `messages(session_id)` → `export.find_error` | bei `None`: `export.session_error` über `opencode.db` |
| `handlers.handle_inject` | `prompt(digest)` | nur bei `None`: `agent_prompt(…, wait=False)` |

Liefert `prompt` `"appended"`, gibt es keinen Fallback: der Text steht schon im Prompt und stünde
sonst doppelt dort. Der Worker wacht dann nicht auf, und `await_task` endet wie heute mit
`no_reply`.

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
| `max_age_min` | Zahl > 0; Abruf der Endpoints je Modell höchstens so oft | `10.0` |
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
| opencode-Agent | Herdr-Agentenname | `[roles.<role>].model`, nur mit Präfix `openrouter/`, ohne das Präfix | `tools` | aus `opencode.db` für `session.agent = <role>` |
| Commit-Generator, Judge | `llm:<slug>` | aufgelöstes `model` und `prereview_model` auf Datei-Ebene (config > Overlay > eingebauter Default), Slug wie konfiguriert | `reasoning` | `llm_mix_*` |

Ausgelassen: `kind = "claude"`, opencode-Rollen ohne Präfix `openrouter/`, ein Orchestrator mit
leerem `model`. Ein Modell, das nur über `$LEAN_HERDR_LLM_MODEL` kommt, hat keine Zeile und läuft
ohne `provider`-Objekt.

### 6.3 Rangregel

`providers.rank(consumer)` liefert Rangliste und Soll-Kandidaten:

1. **Abruf:** Ist das jüngste `fetched_at` des Modells älter als `max_age_min` (oder `apply`):
   `GET /models/<slug>/endpoints` mit Key über `openrouter.request`, Frist 3 s, die Zeilen in
   `endpoint` ersetzen. Sonst gilt der Bestand. Die Schritte 2–6 laufen immer.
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

`should_switch(soll, kandidat) -> bool` mit `soll` = Zeile in `consumer_provider`:

- keine Zeile, oder `soll.model` ≠ Modell des Verbrauchers → schreiben, ohne Vergleich;
- `soll.top_tag` besteht Filter oder Schwellen nicht mehr → wechseln;
- `kandidat == soll.top_tag` → nicht wechseln;
- sonst wechseln, wenn Mischpreis(kandidat) < Mischpreis(soll.top_tag) **und**
  `throughput_p50(kandidat) ≥ (1 − t)·throughput_p50(soll.top_tag)` **und**
  `latency_p50(kandidat) ≤ (1 + t)·latency_p50(soll.top_tag)` mit `t = switch_tolerance`; fehlt einer
  der vier Messwerte, zählt die Bedingung als erfüllt (beide haben die Schwellen aus §6.3 schon
  bestanden).

Ohne Wechsel bleibt `consumer_provider` unverändert, auch wenn sich die Plätze dahinter verschoben
haben.

### 6.5 Abläufe

**`refresh(consumer)`** = `rank` + `should_switch` + bei Wechsel: `consumer_provider` und
`<agent>.json` schreiben. Ergebnis ein Grund (§7). `refresh` berührt keine laufende Instanz.

**Neuer opencode-Pane** (`dispatch`, `workspace up`): bei `auto` `refresh(agent)`, dann §4.1. Die
Instanz lädt die Soll-Rangfolge beim Start; `server.loaded_*` wird aus ihr gesetzt.

**Tastendruck:** kein `refresh`; §4.1 mit der vorhandenen Soll-Rangfolge.

**Wiederverwendeter Pane** (`dispatch()`, Zweig „vorhandener Agent“):

1. Bei `auto`: `refresh(agent)`.
2. `srv = server_for(agent)`, `soll` = Zeile in `consumer_provider`, `ist` = Zeile in `server`.
3. Nachladen ist nötig, wenn `soll` existiert und `soll.top_tag ≠ ist.loaded_top_tag` — unabhängig
   von `auto`, auch nach `providers apply`.
   - `srv` ist `None` → Grund `no_server`; weiter mit Schritt 4 ohne Nachladen.
   - `soll.model ≠ ist.loaded_model` → Grund `model_changed`; kein Nachladen (die Instanz läuft mit
     einem anderen `--model`); die Soll-Rangfolge wirkt beim nächsten Start.
   - sonst: aktuelle `agent_id` einmal über `join.resolve_agent_id` auflösen, `execute(SESSION_NEW)`,
     `dispose()`. Gelingt `dispose`: `server.loaded_top_tag = soll.top_tag`, Grund `reloaded`; der
     Waiter (`wait_for_agent_id(…, exclude=<vorherige agent_id>)`, neuer Parameter) nimmt nur eine
     andere `agent_id`. Scheitert `dispose`: Grund `reload_failed`, `server` unverändert, beim nächsten
     Dispatch neuer Versuch.
4. Ohne Nachladen: §5 (`execute(SESSION_NEW)` oder `/clear`).

`exclude` sichert das Fenster, bevor der alte MCP-Prozess endet; danach verwirft
`join.resolve_agent_id` dessen Eintrag ohnehin.

**`workspace up`:** bei `[providers].auto` `refresh` für die `llm:`-Verbraucher — unabhängig von
`[models].auto`, also nicht hinter dessen frühem Rücksprung.

**`llm.py`:** nach der Auflösung des Modells `store.read_provider("llm:<slug>")`; vorhanden → Feld
`provider` im Request; jeder Fehler → kein Feld. `llm.py` importiert weder `providers.py` noch
`opencode.py`.

**Rückmeldung:** `dispatch`, `start_orchestrator` und `workspace up` tragen einen zusätzlichen
Schlüssel `providers` mit `{"refresh": <Grund>, "reload": <Grund oder null>, "top": <tag oder null>}`;
er ändert `ok` nie (D16).

### 6.6 CLI

`lean-herdr providers list|check|apply`, eine JSON-Zeile auf stdout, Exit immer 0 (wie `models`);
neuer Eintrag in `cli.VERBS`.

| Befehl | Wirkung |
|---|---|
| `list` | je Verbraucher die Rangliste mit Mischpreis, Messwerten, `status` und Ausschlussgrund; schreibt nichts |
| `check` | je Verbraucher, ob `should_switch` wechseln würde und ob Soll und Ist eines laufenden Panes abweichen; schreibt nichts |
| `apply` | rankt unabhängig von `auto` und `max_age_min`, schreibt Soll-Rangfolgen und Config-Dateien; laufende Panes laden bei ihrer nächsten Wiederverwendung nach (§6.5 Schritt 3) |

## 7. Fehlerbild

| Situation | Grund | Verhalten |
|---|---|---|
| `llm.py`: Datenbank fehlt, gesperrt, fremde Version | — | kein `provider`-Objekt, keine Ausnahme |
| `auto = false` (außer `apply`) | `auto_off` | kein `refresh` |
| Soll unverändert | `unchanged` | nichts geschrieben |
| Soll gewechselt oder neu | `written` | Zeile und Config-Datei geschrieben |
| kein Key | `no_key` | nichts geschrieben |
| Netz-, HTTP- oder Parsefehler beim Abruf | `no_endpoints` | Bestand bleibt; Rangliste aus dem Bestand, falls vorhanden |
| kein Endpoint besteht | `no_candidate` | Soll bleibt |
| Datenbank nach `busy_timeout` belegt | `store_busy` | Soll bleibt, Start läuft weiter |
| Nachladen ohne Server | `no_server` | Soll bleibt, wirkt beim nächsten Start |
| Modell der Instanz weicht ab | `model_changed` | kein Nachladen |
| `dispose` scheitert | `reload_failed` | `server` unverändert, Versuch beim nächsten Dispatch |
| `verify` scheitert zweimal (`dispatch`, `workspace up`) | `opencode_no_server` | `ok: false` |
| `verify` scheitert (Tastendruck) | `opencode_no_server` | Notification, Agent läuft ohne Server weiter |
| keine andere `agent_id` bis zur Frist | `no_agent_id` | wie heute |
| `workspace check` bei `[providers].auto = true` | — | meldet fehlenden Key und `store_version` |

## 8. Tests

- `store`: temporäres Datenverzeichnis über `LEAN_CTX_DATA_DIR`; Schema, Upsert, Ersetzen je Modell,
  belegte Datenbank mit zwei Verbindungen, fremde `user_version`, Dateirechte 0600/0700, Leser mit
  `mode=rw` ohne Anlegen.
- `providers`: Fixtures aus den Messungen von §2 (deepseek-v3.2 mit und ohne Key, GLM 4.6 mit
  `status` −2/−5, gemini-3.8-flash mit Tier-Endpoints); eine Fixture-`opencode.db` mit Tabelle
  `session`; Tabellentests für Abruf nur bei veralteten Daten, Filter, Schwellen, fehlende
  Messwerte, Mischpreis, `should_switch` (auch `model` geändert), `no_key`, `no_candidate`.
- `opencode`: Client gegen einen `http.server` im Thread (Basic-Auth, Health, Execute, Prompt mit
  `"sent"`/`"appended"`/`None`, Messages, Dispose, Fristen); `server_for` mit `process-info`-Fixtures
  und fehlender Passwort-Datei; `SESSION_NEW`; `setup` enthält den Pfad, nie das Passwort.
- `dispatch`: Herdr-Doubles aus `tests/doubles.py` — `env` ohne Passwort, `pane_run` mit `setup`,
  `args` mit `--port`; zweiter Versuch nach `opencode_no_server` mit neuem Port; Wiederverwendung mit
  Soll = Ist, Soll ≠ Ist (`reloaded`, `reload_failed`, `no_server`, `model_changed`); `exclude` im
  Waiter; alle Fallbacks aus §5 samt `"appended"` ohne Fallback; Schlüssel `providers` ändert `ok` nicht.
- `workspace`: `env` von `create_workspace` ohne Passwort-Bezug; `llm:`-`refresh` bei
  `[providers].auto` auch ohne `[models].auto`.
- `handlers`: Tastendruck ohne `refresh` und ohne zweiten Versuch; Inject über den Server und Fallback.
- `llm`: `provider` im Request bei vorhandener Zeile; fehlende oder kaputte Datenbank ändert nichts.
- `settings`: `[providers]` mit allen Grenzfällen aus §6.1.
- `cli`: Verb `providers` in `VERBS`, `list|check|apply` mit Doubles; `checkcmd`: fehlender Key und
  `store_version`.
- Kein Test ruft echtes opencode, Herdr oder das Netz.

## 9. Mess-Tasks am Anfang des Plans

1. Produktions-LOC nach dem TP2-Merge neu messen; `dispatch.py` bekommt nur Aufrufe.
2. Importkosten von `store.py` auf `/usr/bin/python3` messen (Commit-Pfad).
3. `llm.py`-Leser: öffnet `/usr/bin/python3` die WAL-Datenbank mit `mode=rw` ohne `c`, wenn weder
   `-wal` noch `-shm` existiert und kein Schreiber offen ist, und während ein Schreiber offen ist?
   Scheitert eine Variante, legt der Plan den Leseweg fest, bevor §13 geprüft wird.
4. `pane_run` mit `export OPENCODE_SERVER_PASSWORD="$(cat …)"` in einem frisch gesplitteten
   zsh-Pane: erreicht das Passwort opencode (`health` 200), und steht es nicht im Scrollback?
5. Weicht die opencode-Version von 1.18.29 ab: `session_new`, `dispose` mit Rückkehr von lean-ctx,
   Hänger bei belegtem Port, Basic-Auth und die Form von `session.model` erneut messen.
6. Registry-Einträge von lean-ctx vor und nach zehn `dispose` zählen (nur beobachten).

## 10. Doku

| Datei | Änderung |
|---|---|
| `README.md` | opencode-Server je Pane (Port, Passwort, Datenbank); Anbieterwahl mit Rangregel, Wechselregel, Soll und Ist, `[providers]`, `lean-herdr providers` |
| `INSTALL.md` | OpenRouter-Key als Voraussetzung für `[providers]`; Ort von `lean-herdr.db`, der erzeugten Configs und Passwort-Dateien |
| `templates/config.toml` | Block `[providers]` auskommentiert; eingecheckte Kopie byte-identisch, Lock-Eintrag |

## 11. Nicht-Ziele

- OpenRouter-Server-Tools, Auto Exacto als Sortierung, Qualitätssignale pro Endpoint
- Claude-Worker über OpenRouter
- neu ranken bei `no_reply`, `agent_error` oder dem Tastendruck; automatischer Neustart von Agents
- Wechsel des Modells (nur der Endpoint wechselt)
- Schreiben in `opencode.db`, in lean-ctx-Speicher oder über `PATCH /config`
- Turso, `orjson`, asyncio
- `session_id` für Sticky Routing
- Aufräumen der lean-ctx-Registry
- Nachladen laufender Panes außerhalb ihrer Wiederverwendung

## 12. Randbedingungen

- Keine Datei unter `lean_herdr/` über 800 Produktions-LOC, Ziel 600; die Logik liegt in den drei
  neuen Modulen.
- `dependencies = []` bleibt; der Commit-Pfad nutzt nur stdlib und wirft nie.
- Geheimnisse stehen nie in `argv`, nie im Scrollback, nie in einem workspaceweiten `env`.
- Code, Kommentare, Tests, README, INSTALL und Commits Englisch; diese Spec Deutsch.
- Eingecheckte Kopien bleiben byte-identisch mit ihren Templates.
- Messwerte und Preise in Tests tragen ihr Datum.

## 13. Abnahme

- Alle Tests grün, `workspace check` ohne neue Fehler.
- In einem Wegwerf-Repo unter `~/Scripts`: opencode-Worker mit `openrouter/`-Modell über `dispatch`;
  `lean-herdr providers list` zeigt die Rangliste; nach `lean-herdr providers apply` mit geänderter
  Spitze führt der nächste Dispatch an denselben Worker zu `session_new` und `dispose` (Grund
  `reloaded`), eine neue `agent_id` erscheint, ein `ctx_tree`-Aufruf des Workers ist `completed`.
- Ein direkter Request mit dem `provider`-Objekt aus `consumer_provider` wird vom ersten Anbieter der
  Liste bedient.
- `llm generate` sendet das `provider`-Objekt seines Modells.

## 14. Offen für später

- Turso ab 1.0, sobald Zugriff aus mehreren Prozessen nicht mehr experimentell ist (Dateiformat
  kompatibel, kein Datenumzug).
- Tool-Call-Qualität pro Endpoint in der Rangregel, sobald OpenRouter sie per API liefert.
- Bedeutung von `status`, sobald dokumentiert.
- Weitere Herdr-Wege über den Server, etwa Status und Abbruch.
