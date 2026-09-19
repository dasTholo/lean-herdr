@lean-md
consumer: ai
crp: compact

# lean-herdr Anbieterwahl — Index der Pläne

Spec: `docs/specs/2026-09-15-lean-herdr-anbieterwahl-design.md` v1.7 (§1–§15).

Die Anbieterwahl ist in drei Pläne geteilt, die nacheinander laufen. Jeder rendert eine Task je Aufruf:
`lean-md render <plan> --phase task-N`.

| # | Plan | Spec-Teil | Tasks | Ergebnis |
|---|---|---|---|---|
| AB | `docs/lean-md/plans/2026-09-18-lean-herdr-anbieterwahl-ab-server.lmd.md` | A, B | siehe Plan | `lean_herdr/opencode.py` für opencode ≥ 2.0: je Pane ein `opencode serve` (Passwort je Pane, Port je Server), erste Session über die API mit Agent und Modell, Oberfläche mit `--server`/`--session`, ein Startweg (`opencode.start`); danach `/clear`, Klingel und Inject getippt wie heute, Session-ID eines Auftrags über `/api/session/active`, `session_error` über die Session-API und `opencode.db`; `herdr.free_pane` mit `ctrl+c` |
| C | `docs/lean-md/plans/2026-09-18-lean-herdr-anbieterwahl-c-rangliste.lmd.md` | C | siehe Plan | `[providers]`, Unterpaket `lean_herdr/providers/` (`store`, `pricing`, `observe` neutral, `rank`, `hooks`, `cli`), Soll-Rangfolge je (Rolle, Modell), `<role>.json`, `load_log`, Nachladen über `location/reload` bei Wiederverwendung, `provider` in `llm.py`, `lean-herdr providers` |
| D | `docs/lean-md/plans/2026-09-18-lean-herdr-anbieterwahl-d-rueckkopplung.lmd.md` | D | siehe Plan | `price_log`, `session_bind`, `request_obs`, `activity_day`, `observe.collect`, echte `observe.measures`, Warnungen, `hooks.bind` am Ende von `await_task` mit `<agent>.session`, Aufzeichnung in `llm.py`, Kennzahlen in `providers list|check` |

Task 1 und die letzte Task jedes Plans (Messungen, Abnahme) führt der Controller selbst aus, nicht ein
Implementer-Subagent: sie brauchen eine laufende Herdr-Sitzung, echte Keys und den Betreiber.

Stand der Pläne (2026-09-18, Spec v1.3, opencode 2.0.6): AB neu geschrieben, C und D angepasst. Jeder
Plan ist unabhängig reviewt (lmd-writing-plans, `plan-reviewer`), die Befunde sind eingearbeitet, und
die Pläne sind nacheinander Task für Task nach Wortlaut auf einer Kopie eingespielt worden — AB ab
`b12dc40`, C auf AB, D auf C; jeder bedingte Schritt einmal angewendet und zurückgenommen. Danach waren
ruff, ty und die ganze Suite grün (zuletzt 1833 Tests), und `dispatch.py` stand bei 671 (AB), 688 (C)
und 693 (D) Produktions-LOC. Der Code-Stand liegt auf den Branches `dryrun/ab-v13b`, `dryrun/abc-v13b`
und `dryrun/abcd-v13b` (nur zum Nachsehen, nie mergen).

Stand 2026-09-19 (Spec v1.4, opencode 2.0.8): Plan AB ist gelaufen und gemergt (`main` `741ae0a`,
Abnahme bestanden; nach dem Final-Review liest `last_error` über `export.find_entry_error`). opencode
2.0 schreibt Sessions in `session_v2` und `session_message` von `opencode.db`, nicht mehr in `session`,
`message` und `part` (Spec §2.6). C und D lesen `opencode.db` jetzt in dieser Form: ein Request ist ein
fertiger `assistant`-Eintrag, tok/s zählt ab dem ersten `reasoning`-Teil (Spec §7.2, Änderung v1.4).
Beide sind danach erneut unabhängig reviewt, ihre Anker auf bestehenden Code gegen `741ae0a` geprüft,
und ihre geänderten Code- und Testblöcke liefen auf Kopien grün; einen neuen Trockenlauf Task für Task
gibt es nicht. Die Branches `dryrun/*-v13b` zeigen C und D deshalb noch in der Form von 1.x. Plan D
erweitert die Fixture `tests/providers/opencode_db.py` nicht mehr, und `dispatch.py` steht nach D bei
693 Produktions-LOC. Die Messungen von Task 1 in C und D stehen aus.

Stand 2026-09-19, nach Plan C (Spec v1.5): Plan C ist gelaufen und gemergt (`main` `570209f`, Abnahme
bestanden). Aus seiner Task 1: `location/reload` startet lean-ctx neu (die `agent_id` wechselt, Task 8
und 9 liefen mit `exclude`), und die Preise in `overrides` sind schon rabattiert. Final-Review und
Abnahme brachten Spec v1.5: `hooks.model_slug` streicht eine Variante (`#…`); `refresh` schreibt das
`provider`-Objekt neu, sobald es sich ändert, auch bei gleicher Spitze (`written_at` bleibt); bei
gleichem Preis entscheidet `status` vor `tag`; `default_prompt_tokens = 0` ergibt `no_candidate` statt
eines Fehlers; OpenRouter listet einen Tag manchmal doppelt (zwei Deployments eines Anbieters), und
`rank.parse_endpoints` fasst sie zu einem Endpoint mit den schwächeren Leistungswerten zusammen.
`tests/conftest.py` reicht `data_dir`, `no_auth` und `no_opencode_db` aus `tests/providers/conftest.py`
weiter (pytest 9.1 findet sie sonst bei gemischter Dateireihenfolge nicht). Die Code- und Testblöcke
von Plan D, Tasks 2–9 samt den bedingten Regeln M8, M10 und M11, sind auf diesem Stand auf einer Kopie
nachgespielt worden; jedes Expected hielt. `dispatch.py` steht bei 688 Produktions-LOC. Die Messungen
von Task 1 in D stehen aus.

Stand 2026-09-19, nach Plan D (Spec v1.7): Plan D ist gelaufen und gemergt (`main` `5a042d5`, Abnahme
bestanden); damit sind alle drei Pläne umgesetzt. Aus seiner Task 1: `usage.cost` kommt ohne
`usage.include` (M8); die tok/s-Näherung liegt beim 1,1-Fachen des OpenRouter-p50 und zählt (M10);
`/activity` nennt in `model` die Modell-ID, in `provider_name` aber den Tag des Endpoints, nicht den
Anbieternamen (M11). Spec v1.6: für `fallback_share` zählt eine `/activity`-Zeile als die Spitze, wenn
ihr `provider_name` gleich dem Tag oder normalisiert gleich dem Anbieternamen ist. Final-Review und Fix
brachten Spec v1.7: `hooks.bind` wartet `WRITER_BUSY_MS`, und `measures` fragt vor dem Lesen aller
Beobachtungen, ob ein Tag je Spitze war. Die Abnahme lief mit allen Rollen auf deepseek-v4.1-flash.
Danach auf `main` (`d1c8a3f`): `generate` schickt eine System-Nachricht vor dem Prompt, und
`DEFAULT_MODEL` ist `z-ai/glm-5.3`.

## Voraussetzungen

- `main` trägt TP2 und die Abnahme-Härtung (`90945ab` oder später) und diese Spec in v1.5; für C und D
  ist Plan AB gemergt (`741ae0a`), für D auch Plan C (`570209f`).
- opencode ≥ 2.0.6, herdr 0.9.1 oder später (Spec §2.6).
- Jeder Plan beginnt auf einem `main`, auf dem sein Vorgänger gemergt ist. Die Anker eines Plans auf
  bestehenden Code lösen erst dann richtig auf.
- Plan AB braucht für Mess-Task 9, 14 und 16 einen OpenRouter-Zugang in opencode (Kosten: zwei kurze
  Prompts, zwei scheiternde Prompts zu 0 $) und für Mess-Task 17 ein frisches Wegwerf-Repo. Plan C und
  D brauchen für ihre Messungen einen OpenRouter-Key; `$OPENROUTER_MANAGEMENT_KEY` ist optional
  (Plan D, Mess-Task 11 und Abnahme).

## Mess-Tasks (§10) je Plan

Jeder Plan beginnt mit den Messungen, die er braucht; der Controller führt sie selbst aus (laufende
Herdr-Sitzung, echte Keys), kein Implementer-Subagent.

| Mess-Task | Plan | Warum dort |
|---|---|---|
| 1 Produktions-LOC | AB (Ausgangsstand), C, D (je vorn und nach jeder Task an `dispatch.py`) | Budget je Plan, siehe unten |
| 2 Importzeit `lean_herdr.report` | AB (Ausgangsstand), C (nach `providers/store.py`, samt dessen Importkosten) | `opencode` kommt in AB auf Modulebene von `dispatch`, `providers` in C |
| 3 WAL-Öffnen mit `mode=rw` ohne `c` | C | `store.read_provider` für `llm.py` entsteht in C |
| 4 Passwort, Server und Oberfläche über `pane_run` | AB | |
| 5 opencode-Version (≥ 2.0.6) | AB | |
| 6 Registry-Einträge nach zehn `location/reload` | C | das Nachladen entsteht in C (`hooks.reuse`) |
| 7 `discount` in `overrides`, `max_price` | C | `pricing` entsteht in C |
| 8 `usage.cost` ohne `usage.include` | D | Aufzeichnung in `llm.py` |
| 9 erste Session über die API, `/api/session/active` vor und nach `/clear` | AB | Teil B erfasst die Session darüber; Plan D bindet sie |
| 10 tok/s-Näherung gegen OpenRouter-p50 | D | |
| 11 Anbieter-Namen, `model` in `/activity` | D | |
| 12 `serve` auf belegtem Port, `kill %%` | AB | zweiter Versuch in `opencode.start` |
| 13 Dauern von Server, erster Session und Oberfläche | AB | Budget des Tastendrucks, `SESSION_TIMEOUT_S` |
| 14 Fehlerform in der Session-API und in `opencode.db` | AB | `last_error` |
| 15 lean-ctx unter `serve`, `agent_id`, PID und `agent_id` nach `/clear`, Pane schließen | AB | Waiter; Lebensdauer eines Arbeiters |
| 16 `OPENCODE_CONFIG` im Server, `location/reload` liest sie neu, `agent_id` danach | AB | Grundlage von Plan C; früh, weil C sonst neu geplant werden muss |
| 17 Erststart-Hänger mit Projekt-Plugin unter 2.0 | AB | wo der zweite Versuch in `opencode.start` hingehört |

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
INTERRUPT_KEY = "ctrl+c"   # herdr 0.9.1 lehnt "ctrl-c" ab (Spec §2.6)
def free_pane(herdr: Herdr, pane: str, *, sleep: Callable[[float], None], now: Callable[[], float]) -> None
    # bisher _free_pane; sendet INTERRUPT_KEY; start_agent ruft free_pane

# lean_herdr/dispatch.py
def agent_args(kind: str, model: str, role_file: Path, role: str, *, root: Path) -> list[str]
    # opencode: [] -- Agent und Modell traegt die erste Session (Spec D29); claude unveraendert
# await_task: Klingel getippt wie heute, rang_at = time.time() beim Klingeln; danach je Runde (nach der
# Blockade-Pruefung) opencode.capture_session(herdr, name), bis es eine Session liefert -- nur kind "opencode";
# nach der Frist opencode.last_error(..., role=req.role, rang_at=rang_at).

# lean_herdr/opencode.py -- importiert stdlib, herdr, export, orderlog; nie providers
CONFIG_ENV = "OPENCODE_CONFIG"
PASSWORD_ENV = "OPENCODE_SERVER_PASSWORD"
USER = "opencode"
HOST = "127.0.0.1"
CALL_TIMEOUT_S = 5.0
SESSION_TIMEOUT_S = ...   # Frist von create_session; Wert aus Mess-Task 13 (kaltes Projekt)
NO_SERVER_ERROR = "opencode_no_server"
NO_SESSION_ERROR = "opencode_no_session"
KILL_JOB_LINE = "kill %% 2>/dev/null"
# dazu die Stellschrauben VERIFY_INTERVAL_S, VERIFY_CALL_TIMEOUT_S, SECRET_BYTES

def files_dir() -> Path          # orderlog.lean_ctx_data_dir() / "lean-herdr" / "opencode"; legt nichts an
def ensure_files_dir() -> Path   # files_dir(), angelegt mit Modus 0700 (auch fuer rank.write_config in C)
def config_path(role: str) -> Path    # files_dir() / f"{role}.json"
def secret_path(agent: str) -> Path   # files_dir() / f"{agent}.secret"
def session_path(agent: str) -> Path  # files_dir() / f"{agent}.session" -- Session des laufenden/letzten Auftrags, 0600
def free_port() -> int                # bind(("127.0.0.1", 0))
def serve_line(port: int) -> str      # "opencode serve --hostname 127.0.0.1 --port <port> > /dev/null 2>&1 &"
def model_ref(model: str) -> dict[str, str] | None
    # "openrouter/z-ai/glm-5.3" -> {"providerID": "openrouter", "id": "z-ai/glm-5.3"}; "#v" am Ende -> "variant";
    # "" oder ohne "/" -> None (Standardmodell des Servers)

@dataclass(frozen=True)
class Launch:
    env: dict[str, str]   # {CONFIG_ENV: str(config)} -- nur fuer pane_split, nie fuer create_workspace
    setup: str            # 'export OPENCODE_SERVER_PASSWORD="$(cat <shlex-quotierter secret_path>)"'; "" ohne Passwort
    port: int             # 0 ohne Passwort
    secret: str           # "" ohne Passwort

NO_SERVER = Launch(env={}, setup="", port=0, secret="")   # Vorbelegung fuer claude
def prepare(agent: str, config: Path) -> Launch
    # schreibt <agent>.secret (0600) ueber secrets.token_urlsafe(24), freier Port ueber free_port().
    # Wirft nie: scheitert das Schreiben (OSError), kommt Launch(env={CONFIG_ENV: ...}, setup="", port=0,
    # secret="") -- start meldet fuer opencode dann opencode_no_server.
def verify(port: int, secret: str, timeout_s: float, *, sleep=time.sleep, now=time.monotonic) -> bool
    # GET /api/info mit Basic-Auth bis HTTP 200; mindestens ein Versuch, auch bei timeout_s <= 0

class Server:
    def __init__(self, port: int, secret: str, *, session: str | None = None,
                 timeout_s: float = CALL_TIMEOUT_S) -> None      # Attribute port, secret, session
    url: str   # Property: f"http://{HOST}:{port}"
    def info(self) -> dict[str, Any] | None                     # GET /api/info
    def health(self) -> bool                                    # info() is not None
    def create_session(self, *, agent: str, model: Mapping[str, str] | None, directory: str | Path,
                       timeout_s: float = SESSION_TIMEOUT_S) -> str | None   # POST /api/session -> data.id
    def active(self) -> list[str] | None                        # GET /api/session/active -> Session-IDs (Form: Mess-Task 9)
    def messages(self) -> list[dict[str, Any]] | None           # GET /api/session/{session}/message -> data; ohne session None
    def reload(self) -> bool                                    # POST /api/location/reload (Nachfolger von dispose)

def start(herdr: Herdr, name: str, launch: Launch, *, pane: str, agent_args: Sequence[str], role: str,
          model: str, cwd: str | Path, retry: bool, verify_timeout_s: float, **start_kwargs: Any) -> dict[str, Any]
    # start_kwargs = die uebrigen Argumente von herdr.start_agent (kind, Fristen, blocked).
    # kind "claude": start_agent(herdr, name, pane=pane, agent_args=agent_args, **start_kwargs), Antwort unveraendert.
    # kind "opencode": port == 0 -> {"ok": False, "error": NO_SERVER_ERROR} ohne pane_run.
    #   pane_run(serve_line(port)) (scheitert: pane_run_failed); verify bis verify_timeout_s nach dem Tippen;
    #   create_session(agent=role, model=model_ref(model), directory=cwd) -- hier laedt der Server das Projekt
    #   samt Plugin (Erststart-Haenger, Spec D32, Mess-Task 17).
    #   verify oder create_session scheitert, retry=True: pane_run(KILL_JOB_LINE), neuer free_port(), das Ganze
    #   noch einmal; scheitert auch das (oder retry=False): NO_SERVER_ERROR bzw. NO_SESSION_ERROR. Kein free_pane.
    #   session_path(name) schreiben, dann start_agent mit agent_args + ["--server", url, "--session", S];
    #   Fehler von start_agent (agent_blocked samt dialog, agent_start_failed, opencode_stuck) unveraendert,
    #   bei Erfolg zusaetzlich "session": S.

def server_for(herdr: Herdr, agent: str, entry: Mapping[str, Any] | None = None) -> Server | None
    # Pane aus entry oder eigenem agent_list; Port aus "--server" "http://127.0.0.1:<port>" in
    # .result.process_info.foreground_processes[].argv von pane_process_info; Passwort aus secret_path(agent);
    # Session aus session_path(agent), falls vorhanden (nie aus --session im argv: nach /clear veraltet).
    # Fehlt Port oder Passwort: None
def capture_session(herdr: Herdr, name: str, entry: Mapping[str, Any] | None = None) -> str | None
    # server_for -> active(); genau eine Session -> nach session_path(name) schreiben und zurueckgeben; sonst None
def find_session(role: str, directory: str | Path, since: float, *, db_path: Path | None = None) -> str | None
    # juengste Session in session_v2 von opencode.db (mode=ro ohne immutable) mit agent = role, directory,
    # time_created >= since (Epoch-s);
    # None bei fehlender/gesperrter/fremd geformter Datenbank. Nur Fallback fuer last_error, nie fuer eine Bindung.
def clear(herdr: Herdr, kind: str, name: str) -> None
    # opencode: session_path(name) loeschen; dann (beide Arten) agent_prompt(name, "/clear", wait=False) (H4)
def last_error(herdr: Herdr, kind: str, name: str, listing: list[dict[str, Any]], root: Path, *,
               role: str, rang_at: float) -> str | None
    # claude: export.session_error mit der Session aus dem Listing (wie heute).
    # opencode: S = Inhalt von session_path(name) oder find_session(role, root, rang_at);
    #   server_for -> export.find_entry_error(messages() fuer S) -- nur Fehler auf oberster Ebene eines
    #   Eintrags, ein gescheiterter Tool-Aufruf (content[].state.error) zaehlt nicht; bei None-Server oder
    #   messages() None:
    #   export.session_error("opencode", S, root)
```

Ein Startweg für alle Laufzeiten: nach Plan AB importieren `dispatch.py` und `workspace.py` `start_agent`
nicht mehr, auch claude startet über `opencode.start` mit `opencode.NO_SERVER`. Tests, die einen Start
simulieren, patchen `lean_herdr.opencode.start_agent`. `tests/conftest.py` setzt `LEAN_CTX_DATA_DIR` für
die ganze Suite auf ein Temp-Verzeichnis je Test; `tests/doubles.py` trägt `StubServer` (ein
`http.server` im Thread mit den Wegen aus `Server`) und `serve`. `/clear`, Klingel und Inject bleiben
der getippte Weg von `main` (Spec D12, D29).

Aufrufstellen nach Plan AB, die Plan C umstellt (beide mit der Vorbelegung `launch = opencode.NO_SERVER`
davor):

- `dispatch.dispatch()`, neuer Pane: `if req.kind == "opencode": launch = opencode.prepare(name,
  opencode.config_path(req.role))`; C ersetzt genau diesen Aufruf durch `hooks.launch(...)`.
- `dispatch.dispatch()`, vorhandener Agent: nach der Blockade-Prüfung `opencode.clear(herdr, req.kind,
  name)`; C setzt für `kind = "opencode"` `hooks.reuse(...)` davor (Nachladen vor `/clear`).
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
    # liest session_v2/session_message (2.0): je fertigem assistant-Eintrag ein Request (Spec §6.3 Schritt 4)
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
def should_switch(target: Mapping[str, Any] | None, ranking: Ranking, cfg: ProvidersSettings) -> bool
    # target = Soll-Zeile (consumer, model); "soll"/"ist" sind als Bezeichner verboten (tests/test_language.py)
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
    exclude: str | None                # vorherige agent_id, nur bei reloaded und nur, wenn Mess-Task 16 eine
                                       # neue agent_id nach location/reload zeigt
def reuse(herdr: Herdr, entry: Mapping[str, Any], role: str, model: str,
          providers_cfg: ProvidersSettings | None, *, registry_path: str | Path) -> Reuse
    # Spec §6.5: refresh bei auto; Nachladen, wenn target existiert und target.top_tag != loaded.top_tag
    #   (loaded = offene load_log-Zeile des Agents): server_for None -> "no_server"; loaded.model != model -> "model_changed";
    #   sonst agent_id aufloesen, Server.reload(): True -> load_log-Wechsel, "reloaded", exclude; False -> "reload_failed".
    # dispatch ruft danach opencode.clear (Nachladen vor /clear). Keine Bindung hier (D bindet in await_task).
def refresh_llm(root: Path, providers_cfg: ProvidersSettings) -> dict[str, str]   # {"llm:<slug>": <Grund>}
    # D haengt observe.collect(..., with_activity=True) an
# D fuegt hinzu:
def bind(agent: str) -> None
    # liest opencode.session_path(agent); vorhanden und nicht leer -> store.bind_session(..., at=time.time()), Upsert,
    # ueber eine Verbindung mit mode=rw ohne c und LLM_BUSY_MS (wie llm.py): ohne Datenbank bindet es nichts und legt
    # sie nicht an; wirft nie. dispatch.await_task ruft es im finally (nur kind "opencode").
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
  unerwarteter Fehler). Das Feld `reload` kennt zusätzlich `store_busy` und `store_error`:
  `location/reload` ist gelungen, der `load_log`-Wechsel danach nicht; `exclude` ist dann trotzdem
  gesetzt (falls es gilt), und der nächste Dispatch lädt erneut, weil Soll ≠ Ist bleibt. Der Schlüssel
  `providers` fehlt in der Antwort für claude und für opencode ohne `openrouter/`-Modell (nie `null`).
  `workspace up` trägt die Gründe von `refresh_llm` unter `providers_llm`.
- `providers list` gibt je Endpoint schon in C alle Felder aus §7.4 aus (`ENDPOINT_FIELDS`: `mix_price`,
  `effective_price`, `cost_factor`, `n_cost`, `tps_openrouter`, `perf_requests`, `tps_own`, `n_tps`,
  `fallback_share`, `discount`, `discount_since`, `unknown_override`), mit den neutralen Werten aus
  `Measures()`; je Verbraucher `"warnings": []` und `"activity": null`. D füllt die Werte, das Format
  bleibt.
- Test-Helfer aus C für D: `tests/providers/conftest.py` (`data_dir`, `no_auth`, `no_opencode_db`; baut
  auf dem suite-weiten `LEAN_CTX_DATA_DIR` aus AB auf), `tests/providers/helpers.py` (`endpoint_row`,
  `consumer_row`, `KEY_ENV`, `fixture`, `Endpoints`), `tests/providers/opencode_db.py` (`SCHEMA` mit
  `session_v2` und `session_message`; `Step` mit `reasoning_ms`, `tool_at_ms`, `streamed_ms`,
  `completed_ms`, `finished`; `Session`; `make_opencode_db`; Ids `<session>-msg-<seq>`, seq 0 ist der
  `user`-Eintrag, der erste Schritt also `…-msg-1`; D erweitert die Fixture nicht); Fixtures unter
  `tests/providers/fixtures/` (`deepseek-v3.2-key-2026-09-15.json`, `deepseek-v3.2-nokey-2026-09-15.json`,
  `glm-4.6-2026-09-15.json`, `gemini-3.8-flash-2026-09-15.json`, `kimi-k2-workload-2026-09-15.json`,
  `qwen3-coder-2026-09-15.json`).
- Andockstellen im Code, als Kommentar markiert: `# part D: collect here` (`rank.refresh`, direkt nach
  `store.connect`), `# part D: collect with /activity here` (`hooks.refresh_llm` und Anfang von
  `providers/cli.run`), `# part D: warnings and activity here` (`_list_view`, `_check_view` in
  `providers/cli.py`). Plan D ersetzt jede Markierung durch den Aufruf. Die Bindung setzt Plan D selbst
  in `dispatch.await_task`: `hooks.bind(name)` in einem `finally` um die Warteschleife, nur für
  `kind = "opencode"`; `hooks.bind` liest `opencode.session_path(name)` (Spec §7.2).

## Abnahme (§14) je Plan

| Punkt aus §14 | Plan |
|---|---|
| Alle Tests grün, `workspace check` ohne neue Fehler | AB, C, D |
| Wegwerf-Repo: `workspace up` und ein opencode-Worker mit `openrouter/`-Modell über `dispatch`, je mit eigenem Server (Passwort nicht in `argv` und Scrollback), erste Session mit Rolle und Modell; nächster Dispatch tippt `/clear`, PID und `agent_id` bleiben, `<agent>.session` nennt die neue Session | AB |
| `providers list` zeigt die Rangliste; nach `apply` mit geänderter Spitze `location/reload` (`reloaded`), `ctx_tree` des Workers `completed` | C |
| Direkter Request mit dem `provider`-Objekt aus `consumer_provider` beim ersten Anbieter | C |
| `llm generate` sendet das `provider`-Objekt seines Modells | C |
| Plan-Lauf (TP2) mit opencode-Worker bis `done`; nach `apply` lädt der Worker bei der nächsten Task nach, `opencode/<role>.json` trägt den Block | C |
| Nach zwei Dispatches an denselben Worker stehen seine Requests mit `tag` und `predicted_cost` in `request_obs`; `providers list` zeigt `n_tps > 0` (das Worker-Modell schreibt `reasoning`, Spec §14) | D |
| Nach `llm generate` eine `request_obs`-Zeile mit `provider_name` und `actual_cost`; `n_cost ≥ 1` für die `llm:`-Spitze | D |
| Zwei Abrufe ohne Preisänderung ergeben eine `price_log`-Zeile mit fortgeschriebenem `last_seen` | D |
| Mit `$OPENROUTER_MANAGEMENT_KEY` füllt `providers check` `activity_day`; ohne meldet es `no_management_key` | D |
