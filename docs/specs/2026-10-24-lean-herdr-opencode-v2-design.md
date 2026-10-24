# lean-herdr: opencode 2.1 — natives v2-Format, Default-Deny, Plugin-Port — Design v1.0

**Datum:** 2026-10-24 · **Status:** abgestimmt, nicht gebaut
**Zweck:** lean-herdr auf den Stand von opencode 2.1.3 bringen. Der Server je Pane läuft seit Plan AB
(opencode 2.0.6). Was seither bricht oder nur noch über die Übersetzungsschicht von v2 läuft:
- Das Policy-Plugin `.opencode/plugins/lean-ctx-policy.js` nutzt die v1-Plugin-API. Laut
  Migrationsanleitung laufen v1-Plugins in v2 nicht. Ohne sein `permission.ask → deny` bleibt ein Worker
  bei jedem `ask` im Dialog hängen. Die globale `~/.config/opencode/opencode.jsonc` des Operators setzt
  `read`, `grep`, `glob` und `shell` auf `ask`.
- `templates/opencode.jsonc` und die Provider-Datei (`rank.write_config`) stehen im v1-Format. v2
  übersetzt beide heute noch selbst (gemessen mit `opencode debug config`).
- `OPENCODE_CONFIG`, der Weg der Provider-Reihenfolge in den Pane, erscheint in `opencode debug config`
  nicht als Quelle.
- In v2 ist `external_directory` standardmäßig erlaubt. Unter v1 kam eine Nachfrage, und das Plugin
  lehnte sie ab.
- herdrs Integration für opencode ist veraltet (v10 < v13), die für claude ebenso (v8 < v11).
- Der Orchestrator läuft künftig auf `openrouter/xiaomi/mimo-v2.6-flash`, der Task-Reviewer auf Opus über
  Claude Code (Operator, 2026-10-24).

**Refs:**
- https://opencode.ai/v2/docs/migrate-v1/, …/build/plugins/migrate-v1, …/permissions, …/build/plugins
- `2026-09-15-lean-herdr-anbieterwahl-design.md` und Plan `2026-09-18-…-anbieterwahl-ab-server` (Server je
  Pane, opencode 2.0.6)
- `2026-09-24-lean-herdr-lauf-befunde-b-design.md` (B10: mimo-Modelle)
- `2026-09-24-lean-herdr-lauf-befunde-c-design.md` (§2: Done-Bar des Reviewers in `opencode.jsonc`)
- `2026-09-27-lean-herdr-lauf-befunde-a-design.md` (§3.4: Rechte von `orch`; §10: Praxis im nächsten Lauf)
- `2026-09-27-lean-herdr-ty-pylsp-design.md` (Y7: `templating.RETIRED`)
- `2026-09-15-lean-herdr-abnahme-haerten-design.md` (Rezept der Ein-Task-Probe)

**Berührt:**
- `templates/opencode.jsonc`, `templates/lean-ctx-policy.js` → `templates/lean-ctx-policy/index.js`,
  `templates/config.toml`
- `workspace/templating.py` (`LAYOUT`, `RETIRED`), `workspace/checkcmd.py`, `settings.py`
  (`missing_agent_config`)
- `providers/rank.py` (`write_config`), `adapters/opencode.py` (nur nach M6)
- Kopien dieses Repos: `opencode.jsonc`, `.opencode/plugins/…`, `.lean-ctx/lean-herdr/templates.lock.json`
- `README.md`, `INSTALL.md`
- Tests: `test_worker_permissions.py`, `test_config_files.py`, `test_role_prohibitions.py`,
  `test_policy_adapter.py`, `test_initcmd.py`, `test_settings.py`, `test_checkcmd.py`,
  `providers/test_refresh.py`, dazu, was M6 berührt

---

## 0. Einordnung

- C, B, A0, ty-pylsp und A sind gemergt (`76a2152`). Von Task 8 des A-Plans steht nur Schritt 7 aus
  (alten Workspace schließen, `workspace up`). Den macht der Operator, er hängt nicht an dieser Spec.
- Diese Spec kommt vor dem zweiten großen Lauf, der A bis C in der Praxis zeigen soll: Ohne sie scheitert
  er an einem Dialog im Worker-Pane oder an einer stillschweigend unwirksamen Anbieterwahl.
- Unterstützt wird nur opencode ≥ 2.1.3. opencode 1.x läuft seit Plan AB ohnehin nicht mehr.

## 1. Entscheidungen

| # | Entscheidung |
|---|---|
| V1 | Templates und Provider-Datei im nativen v2-Format, kein Verlass auf die Übersetzungsschicht (Operator). |
| V2 | **Default-Deny je Rolle:** Die `permissions` jeder opencode-Rolle beginnen mit `{"action": "*", "resource": "*", "effect": "deny"}`, die Freigaben folgen dahinter. Die letzte passende Regel gewinnt, und Agenten-Regeln stehen hinter den globalen. Kein `ask` erreicht damit einen Worker, auch nicht das globale `read: ask` des Operators. |
| V3 | Das Plugin wird nach v2 portiert und bleibt die einzige Quelle der lean-ctx-Policy (dieselben Python-Hooks wie bei Claude Code). `permission.hook("evaluate")` setzt `ask → deny` als zweites Netz hinter V2 (Ansatz A, Operator). |
| V4 | `external_directory` ist für jede opencode-Rolle `deny`, wie unter v1 mit dem Plugin (Operator). |
| V5 | Die Provider-Reihenfolge erreicht den Pane weiter über `OPENCODE_CONFIG` → `opencode serve`. Trägt M4 nicht, stoppt der Plan und legt dem Operator die gemessenen Alternativen vor. |
| V6 | `adapters/opencode.py` ändert sich nur, wo M6 eine Abweichung misst. Der Aufbau mit eigenem Server je Pane bleibt, auch wenn es jetzt `--standalone` gibt. |
| V7 | `workspace check` warnt vor einem opencode unter 2.1.3, vor veralteten herdr-Integrationen und vor einem `opencode.jsonc` im v1-Format. |
| V8 | Das Template `config.toml` schlägt für den Orchestrator `openrouter/xiaomi/mimo-v2.6-flash` vor und für den Task-Reviewer `kind = "claude"`, `model = "opus"`. Der plan-reviewer bleibt bei opencode mit `openrouter/xiaomi/mimo-v2.6-pro` (Operator, 2026-10-24). |
| V9 | Neun Annahmen werden gemessen, bevor Code entsteht (§7). Abnahme: Tests plus eine Ein-Task-Probe (§10, Operator). |

## 2. `opencode.jsonc` im v2-Format (V1, V2, V4)

**Heute** (`templates/opencode.jsonc`): `agent.<rolle>` mit `prompt`, `permission` als Objekt je Werkzeug
(`edit`, `write`, `bash` mit Muster-Tabelle, `lean-ctx_ctx_patch` …), `mcp.lean-ctx.enabled`.

**Neu:**
- `agents.<rolle>`: `description`, `mode: "primary"`, `system: "{file:./.lean-ctx/lean-herdr/roles/<rolle>.md}"`,
  `steps` wie heute, `permissions` als geordnetes Array.
- `mcp.servers.lean-ctx`: `type: "local"`, `command: ["lean-ctx"]`. Kein `disabled`-Schlüssel: Ein Server ist
  ohne ihn aktiv (M1 prüft das mit).
- Reihenfolge der Regeln in jeder Rolle:
  1. `{"action": "*", "resource": "*", "effect": "deny"}`
  2. die lean-ctx-MCP-Werkzeuge: `{"action": "lean-ctx_*", "resource": "*", "effect": "allow"}` (Name nach
     M1); bei `orchestrator`, `reviewer` und `plan-reviewer` danach `deny` für `ctx_patch`, `ctx_edit` und
     `ctx_refactor`
  3. `read`, `glob` und `grep` `allow` für jede Rolle außer `orchestrator` (der liest keine Projektdatei).
     Ob ein einzelner Aufruf durchgeht, entscheidet wie bei Claude der Python-Hook
     `read-search-discipline.py` im Plugin (§3): Die Config hebt nur das globale `ask` auf, die Policy
     bleibt an einer Stelle (V3). Fällt das Plugin aus, laufen native Lesezugriffe ohne Policy durch, aber
     ohne Dialog. Das `read: ask` der v2-Basis für `*.env` und `*.env.*` hebt `read * allow` mit auf. Das
     ist gewollt: Über `ctx_read` war `.env` schon unter v1 lesbar, und eine eigene Regel hätte nur eine
     Nachfrage erzeugt, die niemand beantwortet.
     `edit` `allow` nur für `builder` und `plan-writer`; für die übrigen bleibt es beim `deny` aus Punkt 1.
  4. eingebaute Aktionen, die M3 als nötig misst
  5. die Shell-Freigaben von heute, je eine Regel `{"action": "shell", "resource": "<muster>", "effect": "allow"}`.
     `{{lean-herdr:test}}` und `{{lean-herdr:lint}}` setzt `workspace init` wie bisher ein.
  6. `{"action": "external_directory", "resource": "*", "effect": "deny"}`
- Ein v2-Muster mit ` *` am Ende trifft auch den nackten Befehl (Permissions-Doku). Wo heute zwei Regeln
  stehen (`"wt step diff"` und `"wt step diff *"`), bleibt eine. Die Muster ohne ` *`, die bewusst nur den
  nackten Befehl erlauben (`{{lean-herdr:lint}}` beim Reviewer, C-Spec §2), bleiben ohne. Muster ohne
  Leerzeichen vor dem `*` (`git status*`, `uv run ty check*`) bleiben wörtlich, wie sie sind: Sie sind in
  v2 gültig, und ein Umbau würde ihre Bedeutung ändern.
- Die Kommentare der heutigen Datei ziehen mit, wo sie noch stimmen. „measured against opencode 1.18.29“
  wird durch die Messung aus M1 ersetzt.
- `settings.missing_agent_config` liest `agents.<agent>` statt `agent.<agent>`; der Text sagt
  `defines no agents.<agent>`. Trägt die Datei noch `agent` auf oberster Ebene, sagt er stattdessen
  `opencode.jsonc is still in the v1 format -- run: lean-herdr workspace init --update`. So bekommt auch
  `dispatch` den Text, der weiterhilft.

## 3. Das Plugin unter v2 (V3)

- Das Template liegt künftig unter `lean_herdr/templates/lean-ctx-policy/index.js`. `templating.LAYOUT`
  bildet es auf `.opencode/plugins/lean-ctx-policy/index.js` ab, denn v2 lädt lokale Plugins nur als
  Verzeichnis.
- `.opencode/plugins/lean-ctx-policy.js` kommt nach `templating.RETIRED`. `init --update` löscht eine
  unveränderte alte Kopie, eine geänderte meldet es (Mechanismus aus ty-pylsp Y7). Sonst liefen beide
  Fassungen nebeneinander.
- Form: ein Default-Export ohne Import, `export default { id: "lean-herdr.lean-ctx-policy", async setup(ctx) { … } }`.
  `Plugin.define` aus `@opencode/plugin` liefert hier nur Typen, und ein Bare-Import bräche die Tests, die
  das Plugin direkt mit `node` laden (`test_policy_adapter.py`). Trägt M7 die importfreie Form nicht,
  stoppt der Plan.
- `ctx.tool.hook("execute.before", event => …)`:
  - Dieselbe Tabelle `SCRIPTS`. Ihre Schlüssel sind die Werkzeugnamen, die M7 in `event.tool` misst, nicht
    die Namen der Permission-Aktionen: Lesen und Suchen → `read-search-discipline.py`; die Shell →
    `bash-enforce-ctx-shell.py`, `lean-ctx-policy-guard.py`; jedes schreibende Werkzeug (trägt `event.tool`
    weiter `write` und `patch`, bekommen beide einen Schlüssel) → `edit-tool-discipline.py`,
    `lean-ctx-policy-guard.py`. `list` und `ls` fallen weg, wenn M7 sie nicht misst.
  - Das Payload bleibt das von Claude Code (`tool_name`, `tool_input`, `cwd`, `session_id`). `tool_name`
    ist der Name, den die Python-Hooks heute bekommen (`bash`, `edit` …). Eine kleine Übersetzung von der
    v2-Aktion auf diesen Namen steht im Plugin, damit kein Python-Hook sich ändert.
  - `deny` → `throw new Error(reason)`.
  - `updatedInput` ersetzt `event.input`, wenn M7 das trägt. Sonst wird es ignoriert, und eine Zeile auf
    stderr nennt das.
  - `root` ist `ctx.location.project.directory`, `cwd` ist `ctx.location.directory`.
- `ctx.tool.hook("execute.after", event => …)` füttert `lean-ctx hook observe`: `tool_response` ist
  `event.result` bei `status === "completed"`, sonst `{ error: event.error.message }`.
- `ctx.permission.hook("evaluate", event => …)`: `effect === "ask"` → `effect = "deny"`,
  `message = "[lean-ctx-policy] no human sits at a worker pane"`. Ein konfiguriertes `deny` erreicht den
  Hook gar nicht.
- Wie bisher scheitert das Plugin offen und laut: fehlendes Skript, Timeout nach 5 s, kein `python3`
  oder unbrauchbare Ausgabe heißt eine Zeile `[lean-ctx-policy] …` auf stderr, und das Werkzeug läuft
  weiter. Ein `EPIPE` auf stdin wird geschluckt. Das Plugin beendet nie eine Session. Fällt es ganz aus,
  verhindert V2 trotzdem jeden Dialog.

## 4. Provider-Datei und Server (V5, V6)

- `rank.write_config` schreibt
  `{"providers": {"openrouter": {"models": {"<model>": {"settings": {"provider": {"order": […], "allow_fallbacks": true}}}}}}}`.
  Ob der Block unter `settings` oder unter `body` stehen muss, damit er den Request an OpenRouter
  erreicht, entscheidet M5.
- Weg in den Pane: unverändert `OPENCODE_CONFIG=<lean-ctx data dir>/lean-herdr/opencode/<role>.json` in der
  Umgebung von `opencode serve` (`adapters/opencode.serve_line`).
- **Migration einer liegenden Datei:** `rank.refresh` schreibt heute nur bei `switched` und `reordered`
  (`rank.py:579`, `:593`). Eine liegende `<role>.json` im v1-Format bliebe also, bis sich die Reihenfolge
  ändert. Deshalb ruft `refresh` `write_config` auch bei `unchanged` und `repriced` auf, wenn die Datei
  des Consumers fehlt oder kein `providers` auf oberster Ebene trägt. Der Grund in der Antwort bleibt
  `unchanged` bzw. `repriced`, und es gibt keine neue Ladezeile. Für `llm:`-Consumer gilt das nicht, sie
  schreiben keine Datei.
- **M4 trägt nicht:** Der Plan stoppt nach Task 1 und legt dem Operator die gemessenen Alternativen vor.
  Kandidaten, je nachdem, was 2.1.3 bietet: ein Config-Schalter von `opencode serve`, eine
  Config-Datei im Verzeichnis des Servers oder das Modell samt Variante je Session über
  `POST /api/session`. Eine Wahl ohne Messung trifft diese Spec nicht.
- `adapters/opencode.py`: Jede Abweichung, die M6 misst, wird eine Anpassung mit eigenem Test gegen den
  `StubServer`. Keine Abweichung, keine Änderung.

## 5. `workspace check` (V7)

Vier neue Warnungen, jede nach dem Muster der bestehenden (Hinweis statt Urteil, wo die Quelle schweigt):

| Bedingung | Warnung |
|---|---|
| `opencode --version` < 2.1.3 | `opencode X is older than 2.1.3, the version lean-herdr is measured against` |
| `herdr integration status` meldet `opencode` oder `claude` als `outdated` | `herdr's <name> integration is outdated (vA < vB) -- run: herdr integration install <name>` |
| `herdr integration status` meldet die Integration einer Laufzeit, die eine Rolle des Projekts nutzt, als `not installed` | `herdr's <name> integration is not installed -- run: herdr integration install <name>` |
| `opencode.jsonc` des Projekts hat `agent` auf oberster Ebene | `opencode.jsonc is still in the v1 format -- run: lean-herdr workspace init --update` |

- Antwortet `opencode` oder `herdr` nicht, entfällt die jeweilige Zeile. Kein Fehler.
- **Nebenbei korrigiert:** `_check_generator` (`checkcmd.py:326`) liest `commit.generation.command` nur auf
  oberster Ebene der User- und System-Config. Ein Wert unter `[projects."<identifier>"]` der User-Config,
  der nur für dieses Repo gilt, ergibt deshalb fälschlich „worktrunk has no commit.generation.command“.
  Neu: Zuerst zählt `user.config.projects[<project.identifier>]` aus `wt config show --format json`,
  danach die oberste Ebene von User und System wie heute. Ein Schlüssel mit `*` wird nicht ausgewertet,
  das bleibt beim heutigen Hinweis. Der Text der Warnung nennt beide Orte. Test in `test_checkcmd.py`.
- Eine liegengebliebene `.opencode/plugins/lean-ctx-policy.js` meldet schon der bestehende Bericht über
  stillgelegte Dateien (`checkcmd._retired_line`).

## 6. Fehlerfälle

| Fall | Verhalten |
|---|---|
| Das Plugin lädt nicht | Kein Dialog (V2). Es fehlen die Feinsteuerung der Policy und die Beobachtung; opencode meldet das Plugin in `opencode plugin list` nicht. |
| Ein Hook-Skript fehlt oder hängt | Eine Zeile auf stderr, das Werkzeug läuft durch (wie heute). |
| Eine Rolle braucht ein Werkzeug, das keine Regel freigibt | Das Werkzeug wird abgelehnt und erscheint als Fehler in der Session, nicht als Hänger. M3 soll das vorab ausschließen. |
| `OPENCODE_CONFIG` wird nicht gelesen | Stopp nach Task 1 (§4). |
| Eine lokal geänderte Kopie von `opencode.jsonc` oder dem alten Plugin | `init --update` meldet sie und überschreibt nichts; `check` warnt vor dem v1-Format. |

## 7. Messungen vor dem Code (V9)

Task 1, gegen opencode 2.1.3 und herdr 0.9.5, in einem Wegwerf-Repo, ohne Änderung an diesem Repo:

| # | Annahme | Fällt sie anders aus |
|---|---|---|
| M1 | Ein MCP-Werkzeug von `lean-ctx` heißt als Aktion `lean-ctx_<tool>`, der Bindestrich bleibt; `lean-ctx_*` trifft alle. | Die Templates nehmen den gemessenen Namen (z. B. `lean_ctx_…`). |
| M2 | `* * deny` vorn plus Freigaben dahinter überstimmt das globale `read: ask`; ein `opencode run` mit einem Agenten nach §2 fragt nie nach, und `opencode debug agents` zeigt die erwartete Liste. | Der Plan stoppt und fragt den Operator. |
| M3 | Welche eingebauten Aktionen außer `read`, `glob`, `grep`, `edit` und `shell` (`question`, `skill`, `todowrite`, `subagent` …) eine Sitzung einer Rolle anfragt, wenn sie ihren Ablauf (`report next` … `report done`) durchläuft. | Die nötigen kommen in §2 Punkt 4. |
| M4 | `opencode serve` liest `OPENCODE_CONFIG`: Ein Modell-Eintrag aus der Datei erscheint in `GET /api/info` bzw. in der Konfiguration des Servers. | Stopp nach Task 1 (§4). |
| M5 | `settings.provider` im Modell-Eintrag erreicht den Request an OpenRouter (Generation-Abruf oder Request-Log zeigt den gewählten Anbieter). | `body.provider`; trägt keins, Stopp. |
| M6 | `/api/info`, `POST /api/session`, `GET /api/session/active`, `GET /api/session/<id>/message`, `POST /api/location/reload` und die Tabelle `session_v2` in `opencode.db` haben unter 2.1.3 dieselbe Form wie unter 2.0.6 (Plan AB). | Je Abweichung eine Anpassung in `adapters/opencode.py` (§4). |
| M7 | Ein lokales Plugin `.opencode/plugins/<name>/index.js` als importfreier Default-Export `{ id, setup }` lädt ohne `package.json`; `execute.before` sieht `event.tool` (welche Namen: `read`, `grep`, `glob`, `shell`/`bash`, `edit`/`write`/`patch` …), kann per `throw` ablehnen und `event.input` ersetzen; `evaluate` kann `ask` auf `deny` setzen. | Ohne Ersetzen entfällt `updatedInput` (§3). Lädt es gar nicht, stoppt der Plan. |
| M8 | Nach `herdr integration install opencode` (v13) meldet `herdr agent list` für einen opencode-Pane `working`, `idle` und `blocked`. | Der Plan stoppt: `--await` und `agent_blocked` bauen darauf. |
| M9 | `openrouter/xiaomi/mimo-v2.6-flash` hat Endpunkte mit `tools`; `lean-herdr providers list` rankt sie für den Consumer `orchestrator`. | Der Operator entscheidet über das Modell des Orchestrators. |

### Messergebnisse (opencode 2.1.3, herdr 0.9.5, Plan opencode-v2 Task 1, 2026-10-24)

Messaufbau: Wegwerf-Repo `/tmp/lh-ocv2/probe`, Agent `probe` nach §2. Zwei Stolpersteine der Messung selbst: Ein Kind-Prozess erbt `PWD` des Aufrufers, und opencode nimmt dieses `PWD` als Projektverzeichnis -- ohne `PWD=<Probe-Repo>` lief jede Messung gegen das Repo des Aufrufers. `opencode run` ohne `--standalone` hängt sich an den gemeinsamen Hintergrunddienst, der den Projekt-Agenten nicht kennt (`Agent not found: "probe"`, auch nach `opencode reload`); alle Läufe unten nutzen `--standalone`.

- **M1:** Präfix der lean-ctx-Aktionen: `lean-ctx_` (Aktion `lean-ctx_ctx_tree`, `lean-ctx_ctx_read`; Auswertung mit `resources: ["*"]`); `lean-ctx_*` trifft alle: ja (`ctx_read` und `ctx_tree` liefen allein über die Freigabe `lean-ctx_*`; `lean-ctx_ctx_patch deny` dahinter blendet `ctx_patch` aus: `Unknown tool 'lean-ctx.ctx_patch'`). `$schema` der v2-Config: `https://opencode.ai/config.json`.
  **Zusätzlich gemessen, wirkt auf §2:** MCP-Werkzeuge sind dem Modell nur über das eingebaute Werkzeug `execute` zugänglich (`tools["lean-ctx"].ctx_tree({...})`); jede Rolle braucht `{"action": "execute", "resource": "*", "effect": "allow"}`, sonst sieht sie kein lean-ctx-Werkzeug. Verbotene Werkzeuge werden dem Modell nicht angezeigt (nicht: bei Aufruf abgelehnt). Der erste `execute`-Aufruf nach dem Kaltstart kann `Unknown tool 'lean-ctx.…'` melden (Katalog noch nicht geladen); der Wiederholungsaufruf gelingt.
- **M2:** trägt -- `opencode run --agent probe "Read README.md …"` endet von selbst (Exit 0) und nennt `probe readme`, obwohl die globale Config `read: ask` setzt (`debug agents` zeigt für `build`, `title` usw. die `ask`-Regeln, für `probe` nur die Regeln aus §2); `opencode debug agents` und `debug config` führen `probe` mit der Regel-Liste aus §2.
- **M3:** zusätzliche eingebaute Aktionen: `execute` (Pflicht, siehe M1; das Werkzeug selbst wird nicht ausgewertet, nur ausgeblendet, wenn nicht erlaubt), `subagent` (Ressource: Agent-Name), `skill` (Ressource: Skill-Id), `websearch`, `question`, außerdem das Werkzeug `webfetch` und `opencode_*`-Werkzeuge (`opencode_models`, `opencode_session_rename` …, nur über `execute`). `write` und `edit` werten beide die Aktion `edit` aus. `todowrite` gibt es unter 2.1.3 nicht. Der Ablauf einer Rolle braucht davon nur `execute` (für `report`/lean-ctx) zusätzlich zu `read`, `glob`, `grep`, `edit`, `shell`.
- **M4:** trägt -- `opencode serve` liest `OPENCODE_CONFIG` (Datei) und `OPENCODE_CONFIG_CONTENT`: ein darüber definierter Agent `zzprobe` lief gegen den Server (`opencode run --server … --agent zzprobe`, Exit 0); ohne die Variable `Agent not found: "zzprobe"`. `opencode debug config`/`debug agents` lesen `OPENCODE_CONFIG` nicht, und `GET /api/info` enthält keine Modelle (nur `version`, `pid`, `urls`, `paths`, `capabilities`); der Modell-Eintrag wird deshalb über seine Wirkung belegt (M5).
- **M5:** Schlüssel: `settings` (`body` trägt ebenso) -- ein Modell-Eintrag `{"settings": {"provider": {"order": ["nonexistent-provider"], "allow_fallbacks": false}}}` lässt OpenRouter mit `404 No endpoints found for xiaomi/mimo-v2.6-pro. … Filter by Fallback removed deepinfra/fp8, novita/fp8, gmicloud/bf16, xiaomi/fp8` antworten, mit `"body"` statt `"settings"` derselbe Fehler; mit `order: ["novita/fp8"]` läuft die Anfrage. Ein `provider_name` der Generation ließ sich nicht abrufen: weder `opencode.db` noch `opencode session export` tragen die Generation-ID, und `baseURL`-Schlüssel für einen Mitschnitt-Proxy kennt die v2-Config unter keinem probierten Namen. Der Ablehnungstest belegt, dass der Block den Request erreicht.
- **M6:** keine Abweichung -- `/api/info`, `POST /api/session` (liefert `data.id`), `GET /api/session/active` (`[]` im Leerlauf), `GET /api/session/<id>/message` (Einträge `idle`, `assistant`, `user`, `agent-switched`; der `idle`-Eintrag trägt `outcome` und bei Fehlern `error {type, message, status, response}`) und `POST /api/location/reload` verhalten sich wie vom Adapter erwartet; `export.find_entry_error`, `export.session_error` und `opencode.find_session` liefern gegen echte Sitzungen (gut und mit Routing-Fehler) das erwartete Ergebnis (`provider.invalid-request: No endpoints found …`). `session_v2` hat zusätzlich zu den gelesenen Spalten (`id`, `directory`, `agent`, `model` als JSON `{"id", "providerID"}`, `time_created`, `time_updated`) weitere (`project_id`, `slug`, `title`, `cost`, `tokens_*`, `time_idle`, `idle_outcome` …) -- rein additiv; `session_message` hat dieselben Spalten wie die Test-Fixture plus Indizes.
- **M7:** lädt: ja (`opencode plugin list` zeigt `lean-herdr.probe`; `setup` läuft je Prozess zweimal). `event.tool`-Namen: `read`, `grep`, `glob`, `shell`, `edit`, `write`, `subagent`, `skill`, `websearch`, `question`, `execute`, `opencode_models` und `lean-ctx_<tool>` (ein Aufruf über `execute` löst eigene `before`/`after`-Ereignisse mit dem MCP-Namen aus, eingeschlossen in die von `execute`). `input`-Felder: `read {path}`, `grep {pattern}`, `glob {path, pattern, hidden, limit}`, `shell {command, workdir}`, `edit {path, oldString, newString}`, `write {path, content}`, `execute {code}`. Felder von `execute.before`: `tool, sessionID, agent, messageID, id, input`, von `execute.after`: zusätzlich `status` und `result` (bzw. `error`). `event.input` ersetzbar: ja (`read` auf `NOPE.md` mit ersetztem `path` las `README.md`; die Taste heißt `path`, nicht `filePath`). `throw` lehnt ab: ja (die Fehlermeldung erreicht das Modell, `Error: probe denies grep`; `evaluate` kommt danach nicht mehr). `evaluate` setzt `ask` → `deny`: ja (`edit` mit Regel `ask`: `Error: probe: ask -> deny`, Datei unverändert); `evaluate`-Ereignis: `sessionID, agent, action, resources, metadata, source {type, messageID, id}, effect`. `setup(ctx)`-Felder: `app, location, options, agent, aisdk, command, credential, event, experimental, generate, model, provider, integration, mcp, permission, plugin, reference, rpc, skill, storage, tool, vcs, websearch, worktree, session, shell`; `location.directory`, `location.project.{id, directory, canonical}`, `tool.hook`, `permission.hook`: vorhanden. Nebenbefund: Das vorhandene `.opencode/plugins/lean-ctx-policy.js` dieses Repos lädt unter 2.1.3 nicht (`Plugin must export a default definition with an id and an effect or setup function`), ebenso das globale `worktrunk.ts`.
- **M8:** `working`: ja, `idle`: ja, `blocked`: ja -- im Pane `opencode` (TUI, Standard-Agent `build`, globales Plugin `herdr.opencode`, Projekt-Plugin aus): `idle` nach dem Start, `working` nach `herdr agent prompt`, `blocked` bei der Berechtigungsanfrage für `shell` (`git status`); der TUI nimmt kein `--agent`.
- **M9:** Endpunkte mit `tools`: alle zehn (`deepinfra/fp8`, `io-net/fp8`, `darkbloom/fp4`, `gmicloud/bf16`, `makora/fp8`, `relace/mxfp4`, `cohere`, `novita/fp8`, `xiaomi/fp8`, `venice/fp8`); `providers list` rankt für `orchestrator`: ja (Spitze `cohere`, dann `makora/fp8`, `io-net/fp8`; `darkbloom`, `relace` wegen Quantisierung, `deepinfra`, `venice` als `degraded` ausgeschlossen). Keine Abweichung.

## 8. Tests

- **Auswertung statt Wortlaut:** Eine kleine Funktion in den Tests wertet ein `permissions`-Array nach „letzte
  passende Regel gewinnt“ aus (Wildcards `*` und `?`, ` *` am Ende trifft den nackten Befehl).
  `test_worker_permissions.py`, `test_config_files.py` und `test_role_prohibitions.py` fragen damit, ob eine
  Rolle einen Befehl darf, statt Regeln wörtlich zu suchen. Die bestehenden Erwartungen (erlaubt/verboten
  je Rolle) bleiben inhaltlich gleich.
- Neu: Jede Rolle beginnt mit `* * deny` und endet mit `external_directory` `deny`; lesende Rollen
  dürfen `edit` und die schreibenden lean-ctx-Werkzeuge nicht; `orchestrator` darf `read`, `glob` und
  `grep` nicht, jede andere Rolle darf sie; kein Schlüssel `agent`, `permission`,
  `prompt` oder `bash` steht mehr im Template.
- `test_policy_adapter.py` lädt das neue Plugin mit einem Test-`ctx`, der `tool.hook` und
  `permission.hook` aufzeichnet, und prüft wie heute: echter Hook lehnt natives `grep` ab, `observe` bekommt
  jeden Aufruf mit Argumenten, fehlendes oder abstürzendes Skript lässt durch und schreibt auf stderr,
  `evaluate` macht aus `ask` ein `deny`.
- `test_initcmd.py`: Die Pfade folgen dem neuen Verzeichnis; eine unveränderte alte Plugin-Datei wird
  stillgelegt, eine geänderte gemeldet.
- `test_settings.py`: `missing_agent_config` mit `agents`, und der v1-Text bei `agent` auf oberster Ebene.
- Bestehende Tests, die das v1-Format schreiben oder erwarten, ziehen mit: `tests/test_dispatch.py:967`
  (`{"agent": {…}}`), `tests/test_checkcmd.py:889` (`defines no agent.refactorer`).
- `providers/test_refresh.py`: Die geschriebene Datei hat `providers…settings.provider` (bzw. `body` nach
  M5). Eine liegende Datei im v1-Format wird bei `unchanged` und bei `repriced` neu geschrieben, der Grund
  bleibt, und es entsteht keine Ladezeile; eine Datei im v2-Format bleibt bei `unchanged` unberührt.
- `test_checkcmd.py`: die vier Warnungen aus §5 und ihr Wegfall, wenn die Quelle nicht antwortet; ein
  `commit.generation.command` unter `projects.<identifier>` gilt, einer unter einem anderen Projekt nicht.

## 9. Doku, Templates, Auslieferung

- `README.md`:
  - „A server in each opencode pane“ nennt 2.1.3;
  - ein kurzer Abschnitt zu den Rechten unter opencode: Default-Deny, `external_directory`, das Plugin
    als zweites Netz;
  - der Upgrade-Hinweis: `uv tool install --reinstall …`, `lean-herdr workspace init --update`,
    `herdr integration install opencode`, `herdr integration install claude`,
    `wt config plugins opencode install`.
- `INSTALL.md`: Voraussetzung opencode ≥ 2.1.3; herdr-Integrationen aktuell halten.
- `templates/config.toml` (V8): `[roles.orchestrator]` schlägt `openrouter/xiaomi/mimo-v2.6-flash` vor,
  `[roles.reviewer]` `kind = "claude"` und `model = "opus"` (anderes Modell als der Builder auf `sonnet`),
  `[roles.plan-reviewer]` `openrouter/xiaomi/mimo-v2.6-pro`. Der README-Satz „tested“ zur Modellwahl folgt
  der Probe. Die Rechte des claude-Reviewers (`templates/claude/reviewer.json`, C-Spec §2) bleiben, wie sie
  sind.
- Die Kopien dieses Repos kommen über `workspace init --update` auf den neuen Stand und werden committet.
- Umfang: `checkcmd.py` (heute 621 Produktionszeilen) gewinnt vier Prüfungen und landet über dem Zielwert
  600, aber unter der Grenze 800. Wird es eng, ziehen die neuen Prüfungen in ein eigenes Modul
  `workspace/opencodecheck.py`. `rank.py` ändert `write_config` und `refresh`, das Plugin bleibt etwa so
  groß wie heute. Gemessen wird vor dem Merge.

## 10. Abnahme

- `uv run pytest -q`, `uv run ruff check`, `uv run ruff format --check` und `uv run ty check` sind grün.
- `uv run pytest -q -m integration tests/test_layout.py` ist grün gegen herdr 0.9.5.
- M1 bis M9 sind gemessen, ihr Ergebnis steht in §7 und im Plan.
- Keine Datei unter `lean_herdr/` liegt über 800 Produktionszeilen.
- **Ein-Task-Probe** in einem Wegwerf-Repo unter `~/Scripts` nach dem Rezept aus abnahme-haerten
  (`uv init --package` …), nach `herdr integration install opencode` und `… claude` durch den Operator:
  - `orch` auf opencode mit `openrouter/xiaomi/mimo-v2.6-flash`, `plan-reviewer` auf opencode mit
    `openrouter/xiaomi/mimo-v2.6-pro`, `plan-writer` (`opus`), `builder` (`sonnet`) und `reviewer`
    (`opus`) auf claude, `[providers].auto = true`;
  - als Plan mit einem Task („Plan spec … as <slug> and run it“), damit mit dem plan-reviewer ein
    opencode-Worker läuft: von der Anweisung bis zum Merge in `main`, ohne Eingriff außer den vorab
    freigegebenen wt-Hooks;
  - in keinem Pane erscheint ein Dialog, auch nicht in dem von `orch`;
  - die Antwort des plan-reviewer-Wartens trägt `bound: true`;
  - `lean-herdr providers check` meldet keinen Pane mit alter Reihenfolge;
  - der Workspace der Probe hat das Gerüst aus Teil A (drei Spalten).

## 11. Nicht-Ziele

- `opencode --standalone` statt eigenem Server je Pane.
- Unterstützung für opencode 1.x oder 2.0.x.
- Änderungen an den Plugins von herdr und worktrunk; der Operator installiert deren Updates. lean-herdr
  hängt nicht von den `wt`-Markern ab, die worktrunks opencode-Plugin setzt. Deshalb misst diese Spec das
  worktrunk-Plugin nicht.
- Policy-Regeln doppelt in JSON statt in den Python-Hooks (Ansatz C, verworfen).
- Teil D, der zweite große Lauf und der lean-herdr-Skill aus `scratch.md`.
