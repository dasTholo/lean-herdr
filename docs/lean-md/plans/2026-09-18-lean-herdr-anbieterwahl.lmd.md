@lean-md
consumer: ai
crp: compact

# lean-herdr Anbieterwahl — Index der Pläne

Spec: `docs/specs/2026-09-15-lean-herdr-anbieterwahl-design.md` v1.2 (§1–§15).

Die Anbieterwahl ist in drei Pläne geteilt, die nacheinander laufen. Jeder rendert eine Task je Aufruf:
`lean-md render <plan> --phase task-N`.

| # | Plan | Spec-Teil | Tasks | Ergebnis |
|---|---|---|---|---|
| AB | `docs/lean-md/plans/2026-09-18-lean-herdr-anbieterwahl-ab-server.lmd.md` | A, B | 8 | `lean_herdr/opencode.py`: Passwort je Pane, Port je Start, ein Startweg (`opencode.start`), Client `Server`; `/clear`, Klingel, `session_error` und Inject über den Server, Herdr-Weg und `opencode.db` als Fallback |
| C | `docs/lean-md/plans/2026-09-18-lean-herdr-anbieterwahl-c-rangliste.lmd.md` | C | 14 | `[providers]`, Unterpaket `lean_herdr/providers/` (`store`, `pricing`, `observe` neutral, `rank`, `hooks`, `cli`), Soll-Rangfolge je (Rolle, Modell), `<role>.json`, `load_log`, Nachladen bei Wiederverwendung, `provider` in `llm.py`, `lean-herdr providers` |
| D | `docs/lean-md/plans/2026-09-18-lean-herdr-anbieterwahl-d-rueckkopplung.lmd.md` | D | 10 | `price_log`, `session_bind`, `request_obs`, `activity_day`, `observe.collect`, echte `observe.measures`, Warnungen, `hooks.bind`, Aufzeichnung in `llm.py`, Kennzahlen in `providers list|check` |

Task 1 und die letzte Task jedes Plans (Messungen, Abnahme) führt der Controller selbst aus, nicht ein
Implementer-Subagent: sie brauchen eine laufende Herdr-Sitzung, echte Keys und den Betreiber.

Stand der Pläne (2026-09-18): jeder Plan ist unabhängig reviewt und auf einer Kopie des Repositorys
Task für Task nach Wortlaut eingespielt worden, auf dem Stand seines Vorgängers. Danach waren ruff, ty
und die ganze Suite grün, und `dispatch.py` stand bei 666 (AB), 685 (C) und 693 (D) Produktions-LOC.

## Voraussetzungen

- `main` trägt TP2 und die Abnahme-Härtung (`90945ab` oder später) und diese Spec.
- Jeder Plan beginnt auf einem `main`, auf dem sein Vorgänger gemergt ist. Die Anker eines Plans auf
  bestehenden Code lösen erst dann richtig auf.
- Plan C und D brauchen für ihre Messungen einen OpenRouter-Key; `$OPENROUTER_MANAGEMENT_KEY` ist
  optional (Plan D, Mess-Task 11 und Abnahme).

## Mess-Tasks (§10) je Plan

Jeder Plan beginnt mit den Messungen, die er braucht; der Controller führt sie selbst aus (laufende
Herdr-Sitzung, echte Keys), kein Implementer-Subagent.

| Mess-Task | Plan | Warum dort |
|---|---|---|
| 1 Produktions-LOC | AB (Ausgangsstand), C, D (je vorn und nach jeder Task an `dispatch.py`) | Budget je Plan, siehe unten |
| 2 Importzeit `lean_herdr.report` | AB (Ausgangsstand), C (nach `providers/store.py`, samt dessen Importkosten) | `opencode` kommt in AB auf Modulebene von `dispatch`, `providers` in C |
| 3 WAL-Öffnen mit `mode=rw` ohne `c` | C | `store.read_provider` für `llm.py` entsteht in C |
| 4 Passwort über `pane_run` | AB | |
| 5 opencode-Version | AB | |
| 6 Registry-Einträge nach zehn `dispose` | C | `dispose` entsteht in C (`hooks.reuse`) |
| 7 `discount` in `overrides`, `max_price` | C | `pricing` entsteht in C |
| 8 `usage.cost` ohne `usage.include` | D | Aufzeichnung in `llm.py` |
| 9 `agent_session` nach `session_new` | AB | Teil B stellt `/clear` um; Plan D bindet darüber |
| 10 tok/s-Näherung gegen OpenRouter-p50 | D | |
| 11 Anbieter-Namen, `model` in `/activity` | D | |
| 12 `free_pane` gegen den Hänger am belegten Port | AB | zweiter Versuch in `opencode.start` |

## Budget `dispatch.py` (§10 Mess-Task 1, §13)

Ausgangsstand 662 Produktions-LOC (§2.5), Obergrenze 700. `dispatch.py` bekommt nur Aufrufe.

| nach Plan | höchstens |
|---|---|
| AB | 672 |
| C | 692 |
| D | 700 |

Jeder Plan misst nach jeder Task, die `dispatch.py` berührt (`@call loc(...)`). Reißt eine Task ihr
Budget, zieht sie Logik nach `opencode.py` bzw. `providers/hooks.py`, bevor sie committet.

## Übergabe AB → C

Diese Namen und Signaturen stehen nach Plan AB auf `main`; Plan C baut darauf und ändert sie nicht.

```python
# lean_herdr/herdr.py
def free_pane(herdr: Herdr, pane: str, *, sleep: Callable[[float], None], now: Callable[[], float]) -> None
    # bisher _free_pane; start_agent ruft free_pane

# lean_herdr/opencode.py -- importiert stdlib, herdr, export, orderlog; nie providers
SESSION_NEW = "session_new"
CONFIG_ENV = "OPENCODE_CONFIG"
PASSWORD_ENV = "OPENCODE_SERVER_PASSWORD"
USER = "opencode"
CALL_TIMEOUT_S = 5.0
HOST = "127.0.0.1"
NO_SERVER_ERROR = "opencode_no_server"
# dazu die Stellschrauben VERIFY_INTERVAL_S, VERIFY_CALL_TIMEOUT_S, SECRET_BYTES

def files_dir() -> Path          # orderlog.lean_ctx_data_dir() / "lean-herdr" / "opencode"; legt nichts an
def ensure_files_dir() -> Path   # files_dir(), angelegt mit Modus 0700 (auch fuer rank.write_config in C)
def config_path(role: str) -> Path   # files_dir() / f"{role}.json"
def secret_path(agent: str) -> Path  # files_dir() / f"{agent}.secret"

@dataclass(frozen=True)
class Launch:
    env: dict[str, str]   # {CONFIG_ENV: str(config)} -- nur fuer pane_split, nie fuer create_workspace
    setup: str            # 'export OPENCODE_SERVER_PASSWORD="$(cat <shlex-quotierter secret_path>)"'; "" ohne Passwort
    args: list[str]       # ["--port", str(port)]; [] ohne Passwort
    port: int             # 0 ohne Passwort
    secret: str           # "" ohne Passwort

NO_SERVER = Launch(env={}, setup="", args=[], port=0, secret="")
    # Vorbelegung fuer jeden Start, der keinen Server bekommt (claude, gescheitertes prepare)
def prepare(agent: str, config: Path) -> Launch
    # schreibt <agent>.secret (0600) ueber secrets.token_urlsafe(24), freier Port ueber bind(("127.0.0.1", 0)).
    # Wirft nie: scheitert das Schreiben (OSError), kommt Launch(env={CONFIG_ENV: ...}, setup="", args=[],
    # port=0, secret="") -- der Pane startet ohne Server, Teil B nimmt den Fallback.
def verify(port: int, secret: str, timeout_s: float, *, sleep=time.sleep, now=time.monotonic) -> bool
    # GET /global/health bis HTTP 200; mindestens ein Versuch, auch bei timeout_s <= 0
def start(herdr: Herdr, name: str, launch: Launch, *, retry: bool, verify_timeout_s: float, **start_kwargs: Any) -> dict[str, Any]
    # start_agent(herdr, name, **start_kwargs) mit agent_args + launch.args; dann verify.
    # Frist von verify: verify_timeout_s ab dem Beginn des jeweiligen start_agent-Aufrufs.
    # launch.port == 0: kein verify, Antwort von start_agent unveraendert.
    # verify scheitert, retry=True: blocked(pane) -> agent_blocked samt dialog; sonst herdr.free_pane,
    #   zweiter start_agent im selben Pane mit neuem freiem Port, verify; scheitert auch das:
    #   {"ok": False, "error": "opencode_no_server"}.
    # verify scheitert, retry=False: {"ok": False, "error": "opencode_no_server"}, kein free_pane.
    # Fehler von start_agent (agent_blocked, agent_start_failed, opencode_stuck) gehen unveraendert zurueck.

class Server:
    def __init__(self, port: int, secret: str, *, timeout_s: float = CALL_TIMEOUT_S) -> None
    def health(self) -> bool
    def execute(self, command: str) -> bool
    def prompt(self, text: str) -> str | None          # "sent" | "appended" | None
    def messages(self, session_id: str) -> list[dict[str, Any]] | None
    def dispose(self) -> bool

def server_for(herdr: Herdr, agent: str, entry: Mapping[str, Any] | None = None) -> Server | None
    # Pane aus entry oder eigenem agent_list, --port aus .result.process_info.foreground_processes[].argv
    # von pane_process_info, Passwort aus secret_path(agent); fehlt eins: None
def clear(herdr: Herdr, kind: str, name: str, entry: Mapping[str, Any] | None) -> None
def prompt_or_type(herdr: Herdr, kind: str | None, name: str, text: str) -> None
def last_error(herdr: Herdr, kind: str, name: str, listing: list[dict[str, Any]], root: Path) -> str | None
```

Ein Startweg für alle Laufzeiten: nach Plan AB importieren `dispatch.py` und `workspace.py` `start_agent`
nicht mehr, auch claude startet über `opencode.start` mit `opencode.NO_SERVER` (kein `verify`). Tests,
die einen Start simulieren, patchen `lean_herdr.opencode.start_agent`. `tests/conftest.py` setzt
`LEAN_CTX_DATA_DIR` für die ganze Suite auf ein Temp-Verzeichnis je Test; `tests/doubles.py` trägt
`StubServer` und `serve`.

Aufrufstellen nach Plan AB, die Plan C umstellt (beide mit der Vorbelegung `launch = opencode.NO_SERVER`
davor):

- `dispatch.dispatch()`, neuer Pane: `if req.kind == "opencode": launch = opencode.prepare(name,
  opencode.config_path(req.role))`; C ersetzt genau diesen Aufruf durch `hooks.launch(...)`.
- `dispatch.dispatch()`, vorhandener Agent: nach der Blockade-Prüfung `opencode.clear(herdr, req.kind,
  name, existing)`; C setzt für `kind = "opencode"` `hooks.reuse(...)` davor.
- `workspace.start_orchestrator()`: `if kind == "opencode": launch = opencode.prepare(ORCHESTRATOR_AGENT,
  opencode.config_path("orchestrator"))`; C ersetzt ihn durch `hooks.launch(...)`.

## Übergabe C → D

Diese Namen und Signaturen stehen nach Plan C auf `main`; Plan D füllt sie, ohne sie umzubenennen.
Alle Funktionen unter `providers/` werfen nie über `hooks` hinaus (D16); innerhalb des Pakets werfen
`store`-Funktionen `StoreError`, `hooks` und `rank.refresh` fangen sie.

```python
# lean_herdr/settings.py
@dataclass(frozen=True)
class ProvidersSettings:          # alle Schluessel aus Spec §6.1, auch die von Teil D
    auto: bool = False
    max_age_min: float = 10.0
    min_uptime: float = 0.0
    min_throughput_p50: float = 0.0
    max_latency_p50_s: float = 0.0
    quantizations: tuple[str, ...] = ("fp8", "mxfp8", "fp16", "bf16", "fp32", "unknown")
    switch_tolerance: float = 0.25
    mix_sessions: int = 20
    mix_input: float = 0.30
    mix_cache_read: float = 0.69
    mix_cache_write: float = 0.0
    mix_output: float = 0.01
    llm_mix_input: float = 0.97
    llm_mix_output: float = 0.03
    default_prompt_tokens: int = 20000
    max_price_factor: float = 0.0
    history_days: int = 30
    min_samples: int = 20
    cost_factor_cap: float = 2.0
    drift_warn: float = 0.2
    fallback_warn: float = 0.1
def providers_settings(data: dict[str, Any] | None = None) -> ProvidersSettings

# lean_herdr/providers/pricing.py -- stdlib only
@dataclass(frozen=True)
class Request:
    at: float          # Epoch-Sekunden UTC
    input: int
    cache_read: int
    cache_write: int
    output: int        # Ausgabe plus Reasoning
def prices_at(endpoint: Mapping[str, Any], req: Request) -> tuple[dict[str, float | None], bool]
    # endpoint = Zeile der Tabelle endpoint (Preise in $ je Token, overrides_json wie geliefert);
    # Schluessel prompt, completion, cache_read, cache_write; bool = ein Override mit unbekannter Bedingung
def request_cost(prices: Mapping[str, float | None], req: Request) -> float | None   # $; None ohne prompt/completion
def mix_price(endpoint: Mapping[str, Any], requests: Sequence[Request]) -> tuple[float | None, bool]  # $/M, unknown_override
def default_request(cfg: ProvidersSettings, *, llm: bool, at: float) -> Request

# lean_herdr/providers/store.py -- stdlib, orderlog
SCHEMA_VERSION = 1
class StoreError(Exception): ...
class StoreBusy(StoreError): ...
class StoreVersion(StoreError): ...
def path() -> Path                 # orderlog.lean_ctx_data_dir() / "lean-herdr" / "lean-herdr.db"
def connect(*, busy_ms: int = 2000) -> sqlite3.Connection
    # legt Verzeichnis (0700), Datei (0600) und das GANZE Schema an (§3 und §7.1, user_version 1), WAL;
    # user_version > SCHEMA_VERSION -> StoreVersion; belegt -> StoreBusy
@contextmanager
def transaction(con: sqlite3.Connection) -> Iterator[sqlite3.Connection]   # BEGIN IMMEDIATE ... COMMIT / ROLLBACK
def replace_endpoints(con, model: str, rows: Sequence[Mapping[str, Any]], *, fetched_at: float) -> None
def endpoints(con, model: str) -> list[dict[str, Any]]
def last_fetch(con, model: str) -> float | None
def consumer_row(con, consumer: str, model: str) -> dict[str, Any] | None
def consumer_rows(con, consumer: str) -> list[dict[str, Any]]
def upsert_consumer(con, row: Mapping[str, Any]) -> None
def open_load(con, loader: str, role: str | None, model: str, top_tag: str | None, *, at: float) -> None
    # schliesst die offene Zeile des Laders (ended_at = at) und oeffnet eine neue
def current_load(con, loader: str) -> dict[str, Any] | None
def read_provider(consumer: str, model: str) -> dict[str, Any] | None
    # nur fuer llm.py: eigene Verbindung mit mode=rw ohne c, busy_timeout 200 ms, wirft nie

# lean_herdr/providers/observe.py
@dataclass(frozen=True)
class Measures:                   # in C immer Measures() -- neutral
    tps_own: float | None = None
    n_tps: int = 0
    cost_factor: float | None = None
    n_cost: int = 0
    fallback_share: float | None = None
    discount_since: float | None = None
def opencode_requests(role: str, model: str, *, sessions: int, db_path: Path | None = None) -> list[Request] | None
    # None = no_sessions (opencode.db fehlt, gesperrt, ohne erwartete Tabellen/Spalten)
def llm_requests(con, consumer: str, model: str, cfg: ProvidersSettings) -> list[Request]   # C: []; D: request_obs
def measures(con, model: str, tag: str, cfg: ProvidersSettings) -> Measures                # C: Measures(); D: §7.3
def effective_throughput(m: Measures, endpoint: Mapping[str, Any], cfg: ProvidersSettings) -> float | None
    # tps_own ab n_tps >= min_samples, sonst endpoint["throughput_p50"]
def cost_factor(m: Measures, cfg: ProvidersSettings) -> float
    # clamp(cost_factor, 1/cap, cap) ab n_cost >= min_samples, sonst 1.0

# lean_herdr/providers/rank.py
@dataclass(frozen=True)
class Candidate:
    tag: str
    provider_name: str | None
    status: int | None
    quantization: str | None
    mix_price: float | None        # $/M
    effective_price: float | None  # $/M
    throughput: float | None       # effektiv, tok/s
    latency_s: float | None
    excluded: str | None           # None = besteht; sonst Grund des Ausschlusses
    unknown_override: bool
    measures: Measures
    endpoint: dict[str, Any]       # die Zeile aus endpoint
@dataclass(frozen=True)
class Ranking:
    reason: str | None             # None = Rangliste steht; sonst no_key | no_endpoints | no_candidate
                                   # (rank wirft StoreError; store_busy/store_version/store_error bildet nur refresh ab)
    candidates: list[Candidate]    # bestehende zuerst in Rangfolge, dann ausgeschlossene
    provider: dict[str, Any] | None
    mix: dict[str, Any]            # Inhalt von mix_json
def rank(con, consumer: str, model: str, cfg: ProvidersSettings, *, force_fetch: bool = False,
         request=openrouter.request, env=None, auth_path=None, now=time.time, db_path: Path | None = None) -> Ranking
def should_switch(soll: Mapping[str, Any] | None, ranking: Ranking, cfg: ProvidersSettings) -> bool
def refresh(consumer: str, model: str, cfg: ProvidersSettings, *, force_fetch: bool = False,
            request=openrouter.request, env=None, auth_path=None, now=time.time, db_path: Path | None = None) -> str
    # written | unchanged | no_key | no_endpoints | no_candidate | store_busy | store_version | store_error; wirft nie
    # store_error: Datenbank weder belegt noch fremde Version, oder <role>.json nicht schreibbar
    # D setzt observe.collect(..., with_activity=False) an den Anfang
def write_config(role: str, rows: Sequence[Mapping[str, Any]]) -> None

# lean_herdr/providers/hooks.py -- keine Funktion wirft
@dataclass(frozen=True)
class Consumer:
    consumer: str      # Rollenname oder "llm:<slug>"
    model: str         # Slug ohne "openrouter/"
    role: str | None   # None bei llm:
def consumers(root: Path, data: Mapping[str, Any]) -> list[Consumer]
def launch(root: Path, agent: str, role: str, model: str, providers_cfg: ProvidersSettings | None, *,
           refresh: bool = True) -> tuple[Launch, dict[str, Any] | None]
    # (opencode.Launch, {"refresh": <Grund>, "reload": None, "top": <tag|None>}) -- None ohne openrouter/-Modell
@dataclass(frozen=True)
class Reuse:
    providers: dict[str, Any] | None   # {"refresh": ..., "reload": <Grund|None>, "top": ...}
    exclude: str | None                # vorherige agent_id, nur bei reloaded
    cleared: bool                      # True: execute(SESSION_NEW) lief im Nachladen -- dispatch ruft opencode.clear nicht
def reuse(herdr: Herdr, entry: Mapping[str, Any], role: str, model: str,
          providers_cfg: ProvidersSettings | None, *, registry_path: str | Path) -> Reuse
    # D setzt store.bind_session aus entry an den Anfang (vor jedem session_new)
def refresh_llm(root: Path, providers_cfg: ProvidersSettings) -> dict[str, str]   # {"llm:<slug>": <Grund>}
    # D haengt observe.collect(..., with_activity=True) an
def check(root: Path, data: Mapping[str, Any]) -> list[str]
```

Ergänzungen aus Plan C, zusätzlich zum Vertrag oben:

- `store`-Schreibfunktionen öffnen keine eigene Transaktion; der Aufrufer klammert mit
  `store.transaction(con)`. `price_log` gehört deshalb in `store.replace_endpoints`, in die Transaktion
  des Aufrufers.
- Weitere Namen: `store.open_loads`, `store.stored_version` (liest die Version aus dem Dateikopf, ohne zu
  schreiben), `store.WRITER_BUSY_MS`, `store.LLM_BUSY_MS`, `pricing.as_price`, `pricing.ceiling`,
  `rank.fetch`, `rank.parse_endpoints`, `rank.required_parameter`, `hooks.model_slug`,
  `settings.QUANTIZATIONS`.
- `Ranking.reason == "no_key"` trägt die Rangliste aus dem Bestand trotzdem (für `list`); ein
  gescheiterter Abruf mit vorhandenem Bestand ergibt `reason is None` (§8: der Bestand gilt).
- Das Feld `refresh` der Rückmeldung kennt zusätzlich `skipped` (Tastendruck) und `error` (abgefangener
  unerwarteter Fehler). Das Feld `reload` kennt zusätzlich `store_busy` und `store_error`: `dispose` ist
  gelungen, der `load_log`-Wechsel danach nicht; `exclude` ist dann trotzdem gesetzt, und der nächste
  Dispatch lädt erneut, weil Soll ≠ Ist bleibt. Der Schlüssel `providers` fehlt in der Antwort für claude und für opencode ohne
  `openrouter/`-Modell (nie `null`). `workspace up` trägt die Gründe von `refresh_llm` unter
  `providers_llm`.
- `providers list` gibt je Endpoint schon in C alle Felder aus §7.4 aus (`ENDPOINT_FIELDS`: `mix_price`,
  `effective_price`, `cost_factor`, `n_cost`, `tps_openrouter`, `perf_requests`, `tps_own`, `n_tps`,
  `fallback_share`, `discount`, `discount_since`, `unknown_override`), mit den neutralen Werten aus
  `Measures()`; je Verbraucher `"warnings": []` und `"activity": null`. D füllt die Werte, das Format
  bleibt.
- Test-Helfer aus C für D: `tests/providers/conftest.py` (`data_dir`, `no_auth`, `no_opencode_db`; baut
  auf dem suite-weiten `LEAN_CTX_DATA_DIR` aus AB auf), `tests/providers/helpers.py` (`endpoint_row`,
  `consumer_row`, `KEY_ENV`, `fixture`, `Endpoints`), `tests/providers/opencode_db.py` (`Step` mit
  `text_ms`, `reasoning_ms`, `tool_at_ms`; `Session`; `make_opencode_db`); Fixtures unter
  `tests/providers/fixtures/` (`deepseek-v3.2-key-2026-09-15.json`, `deepseek-v3.2-nokey-2026-09-15.json`,
  `glm-4.6-2026-09-15.json`, `gemini-3.8-flash-2026-09-15.json`, `kimi-k2-workload-2026-09-15.json`,
  `qwen3-coder-2026-09-15.json`).
- Andockstellen im Code, als Kommentar markiert: `# part D: collect here` (`rank.refresh`, direkt nach
  `store.connect`), `# part D: bind here` (Anfang von `hooks.reuse`, vor jedem `session_new`),
  `# part D: collect with /activity here` (`hooks.refresh_llm` und Anfang von `providers/cli.run`),
  `# part D: warnings and activity here` (`_list_view`, `_check_view` in `providers/cli.py`). Plan D
  ersetzt jede Markierung durch den Aufruf.

## Abnahme (§14) je Plan

| Punkt aus §14 | Plan |
|---|---|
| Alle Tests grün, `workspace check` ohne neue Fehler | AB, C, D |
| Wegwerf-Repo: opencode-Worker mit `openrouter/`-Modell über `dispatch` (Server, Passwort nicht in `argv` und Scrollback, `session_new` über den Server) | AB |
| `providers list` zeigt die Rangliste; nach `apply` mit geänderter Spitze `session_new` und `dispose` (`reloaded`), neue `agent_id`, `ctx_tree` des Workers `completed` | C |
| Direkter Request mit dem `provider`-Objekt aus `consumer_provider` beim ersten Anbieter | C |
| `llm generate` sendet das `provider`-Objekt seines Modells | C |
| Plan-Lauf (TP2) mit opencode-Worker bis `done`; nach `apply` lädt der Worker bei der nächsten Task nach, `opencode/<role>.json` trägt den Block | C |
| Nach zwei Dispatches an denselben Worker stehen seine Requests mit `tag` und `predicted_cost` in `request_obs`; `providers list` zeigt `n_tps > 0` | D |
| Nach `llm generate` eine `request_obs`-Zeile mit `provider_name` und `actual_cost`; `n_cost ≥ 1` für die `llm:`-Spitze | D |
| Zwei Abrufe ohne Preisänderung ergeben eine `price_log`-Zeile mit fortgeschriebenem `last_seen` | D |
| Mit `$OPENROUTER_MANAGEMENT_KEY` füllt `providers check` `activity_day`; ohne meldet es `no_management_key` | D |
