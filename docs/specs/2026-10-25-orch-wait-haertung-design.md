# Design: Härtung des Orchestrator-Wait-Pfads

Status: Entwurf, zur Prüfung durch den Nutzer
Datum: 2026-10-25

## 1. Ziel

Der Orchestrator soll den Abschluss eines Worker-Auftrags zuverlässig erfahren,
ohne Pings des Nutzers und ohne Polling. Der Spec wird gleichzeitig als Testauftrag
über den Orch-Ablauf gefahren (Plan Writer, Plan Reviewer, Run). Der Ablauf selbst
gilt damit als Teil der Prüfung.

## 2. Befund

Beobachtet und im Code belegt (Ursachen teils nur vermutet, siehe Einzelpunkte):

- **B1 — Abtrennung bei ~110 s (Ursache vermutet, nicht reproduziert).** `ctx_shell` trennt einen Lauf in der Vordergrund-
  Grenze von etwa 110 s in einen `shell_*`-Job ab. Die Abschluss-Meldung dieses Jobs
  kommt im Orchestrator nicht an (drei Vorfälle, zuletzt Plan Writer und Plan Reviewer).
- **B2 — Wait-Länge durch Verlängerung.** Commit `5aba136` (11:29) lässt einen Wait
  mit frischer Progress-Notiz verlängern. Die Rolle `roles/orchestrator.md:52-60`
  verlangt für den Shell-Aufruf das Timeout `(1 + C) × N + 60000` ms. Mit den
  Standardwerten N = 300000 ms und C = 3 sind das 1260000 ms.
- **B3 — Cap-Konflikt.** Laut Rolle liegt der Bash-Cap bei 600000 ms. Die Formel mit
  den Standardwerten ist damit nicht einhaltbar. Der Orchestrator muss den Wait
  wiederholen, und jede Wiederholung ist eine neue Abtrennungsgefahr.
- **B4 — Archiv nicht lesbar.** `ctx_shell` (`background_action: status`) liefert nur
  eine `archiveId`, nicht den Text. `cat` und `grep` stehen nicht auf der Allowlist.
  Der Orchestrator hat deshalb den Umweg über einen erneuten `dispatch --await`
  genommen, der einen Schritt kostet.
- **B5 — Worker verliert `ctx_shell`.** In einer Worker-Session (Reviewer, Order
  `o-mvny758n-1b10f113`) war `ctx_shell` nach einem `/mcp`-Reconnect nicht mehr
  ladbar. `ToolSearch("select:mcp__lean-ctx__ctx_shell")` lieferte keinen Treffer. Die
  übrigen `ctx_*`-Tools kamen zurück. Der Auftrag ist auf `failed` gelaufen, ohne dass
  ein Review stattfand. Ursache ungeklärt.
- **Ausgeschlossen:** `uv run` taucht im Orchestrator-Pfad nicht auf (nur in den
  `wt`-Hooks `test`/`lint`, `.config/wt.toml`). Die Worker-Panes setzen ihre
  Umgebung explizit (`lean_herdr/workers/dispatch.py:337`).
- **B6 — Orchestrator-Shell abgelehnt.** Im Test hat der Orchestrator das native
  `shell` aufgerufen und `Permission denied: shell (permission.rejected)` erhalten.
  Vermutete Ursache (nicht bestätigt): Die Rolle nennt nur „the shell tool“ und „Claude Code's Bash tool“
  (`orchestrator.md:56-58`), nicht den MCP-Namen `lean-ctx_ctx_shell`. Die
  Berechtigungen (`opencode.jsonc:54-72`) erlauben das native `shell` nur für einzelne
  Muster, `lean-ctx_*` ist dagegen erlaubt.
- **B7 — Idle-Wake funktioniert.** `herdr agent prompt orch` hat den untätigen
  Orchestrator geweckt, er hat mit „OK“ geantwortet. Der Busy-Fall ist nicht geprüft
  (siehe Testplan 8).

## 3. Anforderungen

- **R1:** Der Abschluss eines Worker-Laufs muss den Orchestrator ohne Ping erreichen.
  Abnahme: Die Abschluss-Meldung ist im Orchestrator sichtbar, bevor der Nutzer eingreift.
  Der Orchestrator verlässt sich dabei nicht auf eine Hintergrund-Meldung.
- **R2:** Kein einzelner Wait-Aufruf darf die Vordergrundgrenze von `ctx_shell` (~110 s)
  überschreiten. Ein Wait wird in Aufrufe geteilt, die jeweils unter dieser Grenze
  bleiben, und alle verwenden dieselbe Task-ID.
- **R3:** Archiv-Ergebnisse werden über `ctx_expand` gelesen (mit `id`, `search` oder
  `head`). Keine `cat`/`grep`-Aufrufe und keine Allowlist-Änderung.
- **R4:** Ein Worker, dessen `ctx_shell` nicht ladbar ist, meldet das ohne Review-Schritt
  als eigenen Fehlergrund und nicht als Review-Ergebnis.
- **R5:** Die Worker-Shell-Regel aus `2f95547` (alles über `ctx_shell`) darf den Wait
  nicht blockieren. Ein langer Worker-Lauf, der selbst abgetrennt wird, ist separat zu
  prüfen.
- **R6:** Die Einrichtung der Maschine (`wt config approvals add` und
  `herdr plugin link`) wird nicht automatisch ausgeführt. `workspace init --update`
  bekommt dafür explizite Flags. Sie sind opt-in, weil eine maschinenweite Freigabe
  laut `lean_herdr/workspace/initcmd.py:12-17` dem Menschen an der Tastatur vorbehalten
  ist.
- **R7:** Der Orchestrator führt jeden Shell-Aufruf über `lean-ctx_ctx_shell` aus. Das
  native `shell` ist für ihn gesperrt (`opencode.jsonc:54-72`, Grundregel „deny“,
  erlaubt sind nur einzelne Muster). Die Rolle muss den Tool-Namen nennen, damit das
  Modell ihn nicht erraten muss.

## 4. Design (Ansatz B: kurze, wiederholte Waits)

Der Wait bleibt im Orchestrator über `ctx_shell`, aber jeder Aufruf bleibt unter der
Vordergrundgrenze. Der Orchestrator wartet aktiv, in Schritten, und hängt sich nicht an
einen Hintergrundjob. Dadurch entfällt die Abhängigkeit von der Benachrichtigung, die
B1 nicht zuverlässig liefert.

- **D1:** `dispatch --await` bekommt eine Obergrenze pro Aufruf, die unter der
  Vordergrundgrenze liegt (Vorschlag: 90 s). Der Aufruf meldet nach dieser Zeit
  „noch nicht fertig“ und endet, ohne die Order abzubrechen.
- **D2:** Der Orchestrator wiederholt `dispatch --await` mit derselben Task-ID, bis der
  Lauf endet. `roles/orchestrator.md` schreibt das vor. Die Formel
  `(1 + C) × N + 60000` entfällt als Timeout des Shell-Aufrufs.
- **D3:** `[await]` (`note_max_age_min`, `max_cycles`) bleibt in seiner Bedeutung. Die
  Progress-Notiz verlängert den Wait nicht mehr als einen Aufruf, sondern bestimmt, ob
  der Orchestrator weiter wiederholt. Die genaue Semantik folgt aus dem Plan.
- **D4:** Archiv-Ergebnisse werden über `ctx_expand` gelesen (siehe R3).
- **D5:** Worker melden einen nicht ladbaren `ctx_shell` über `lean-herdr report fail`
  mit einem eigenen Grund (siehe R4).
- **D6:** `workspace init --update` bekommt zwei explizite Flags, nach dem Muster von
  `--trust-claude` (siehe R6):
  - `--link-plugin`: führt `herdr plugin unlink lean.herdr` und dann
    `herdr plugin link <checkout>/lean_herdr/plugin` aus. Der Link zeigt damit auf den
    Checkout und nicht auf das alte Paket. Vorher prüft der Befehl, ob der Link bereits
    stimmt, und lässt ihn dann unverändert.
  - `--approve-hooks`: führt `wt config approvals add` aus. Vorher werden die Befehle
    angezeigt, und die Freigabe erfolgt wie bei `wt` nur nach Bestätigung im Terminal.
    Ohne das Flag bleibt `init` bei der Warnung.
  Ohne beide Flags verhält sich `init` wie heute. Die Flags ändern nur Dinge, die der
  Nutzer ausdrücklich angefordert hat.
- **D7:** `.lean-ctx/lean-herdr/roles/orchestrator.md` (und Template-Kopie) nennt den
  MCP-Tool-Namen `lean-ctx_ctx_shell` für jeden Shell-Aufruf. Das native `shell` wird
  nicht erwähnt, und Bash-Verweise aus Claude Code werden entfernt (siehe R7).

Betroffene Dateien: `.lean-ctx/lean-herdr/roles/orchestrator.md`,
`lean_herdr/templates/roles/orchestrator.md`, `lean_herdr/settings.py` (Semantik von
`[await]`), `lean_herdr/workers/awaiting.py` (Obergrenze pro Aufruf),
`lean_herdr/workspace/checkcmd.py`, die Lock-Datei `templates.lock.json`, und die
Worker-Rollen aus `2f95547`.

## 5. Nicht im Umfang

- Ein Ersatz von `ctx_shell` oder eine Änderung an lean-ctx selbst.
- Eine Monitor-basierte Wait-Variante (Ansatz C). Sie ist kein lean-ctx-Tool und deshalb ausgeschlossen.
- Jeder native Bash-Aufruf, auch mit `run_in_background` (Vorgabe des Nutzers).
- Eine Freigabe weiterer Allowlist-Einträge (`cat`, `grep`, `ls`, `head`, `env`).

## 6. Offene Punkte

- **O1:** Ursache von B5. Ob der Reconnect oder ein Server-Stand die Ursache ist, ist
  nicht geklärt. Prüfung: `/mcp` in einer frischen Session mit gesetzter Allowlist
  wiederholen und das Ergebnis von `ToolSearch` festhalten.
- **O2:** Ob Worker-Läufe mit langen Tests (R5) ebenfalls abgetrennt werden. Das prüft
  der Testlauf, nicht dieser Spec.
- **O3:** Kosten. Bei 90 s pro Aufruf kostet ein 20-Minuten-Lauf etwa 13 Orchestrator-
  Schritte statt einem. Ob das akzeptabel ist, ist eine Abwägung für den Nutzer. Die
  Obergrenze von 90 s ist ein Vorschlag und lässt sich anpassen.

## 7. Testplan

1. Den Spec über den Orch-Ablauf an Plan Writer geben, danach Plan Reviewer.
2. Prüfen, ob die Abschluss-Meldung ohne Ping ankommt (R1). Abnahme: Der Orchestrator
   meldet den Abschluss, bevor der Nutzer eingreift.
3. Prüfen, dass kein Wait-Aufruf die 110-s-Grenze überschreitet (R2). Abnahme: In den
   Aufrufen steht kein Wait über 90 s, und ein Lauf wird über wiederholte Aufrufe mit
   derselben Task-ID beendet.
4. Archiv-Ergebnis über `ctx_expand` lesen (R3).
5. Den Fehlerfall B5 bewusst nicht provozieren. Er wird nur über R4 abgedeckt.
6. `lean-herdr workspace init --update` ohne neue Flags meldet die Warnungen wie bisher
   und ändert nichts an `wt`-Freigaben oder am Herdr-Plugin-Link (R6). Mit den neuen
   Flags setzt es beides, und `workspace check` meldet danach keine Warnung mehr dazu.
7. Orchestrator-Shell: Der Orchestrator führt `echo ok` über `lean-ctx_ctx_shell` aus
   (R7). Abnahme: Der Befehl läuft ohne Permission-Fehler, und das native `shell` wird
   nicht verwendet.
8. Busy-Test: Während ein Orch-Aufruf über `lean-ctx_ctx_shell` länger als 40 s läuft,
   schickt `herdr agent prompt orch` eine Nachricht. Abnahme: Die Nachricht geht nicht
   verloren und wird nach dem Ende des Laufs verarbeitet. Ergebnis und Zeitpunkt
   protokollieren.
9. Idle-Wake: `herdr agent prompt orch` mit einer Nachricht an einen untätigen
   Orchestrator. Abnahme: Der Orchestrator antwortet, ohne dass der Nutzer eingreift.
   (Bereits einmal bestanden, am 2026-10-25: Antwort „OK“.)
