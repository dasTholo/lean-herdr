@lean-md
consumer: ai
crp: compact

@var test_cmd default="uv run pytest" desc="project test runner command"
@var lint_cmd default="uv run ruff check" desc="project lint gate"
@import .lean-ctx/lean-md/herdr-recipes /

@define bar(paths)
<!-- Pre-commit bar of this plan: format, lint, format check, types, new files known to git, the suite against the baseline -->
1. Run: `uv run ruff format {{ paths }}`
2. Run: `uv run ruff check` — Expected: clean.
3. Run: `uv run ruff format --check` — Expected: clean.
4. Run: `uv run ty check` — Expected: clean.
5. Jede in dieser Task neu angelegte Datei: `git add --intent-to-add <datei>` (`tests/test_language.py` liest `git ls-files`). Keine neue Datei: Schritt entfällt.
6. Run: `uv run pytest -q` — Expected: genau die zwei Baseline-Fehlschläge (beide `config.toml`-Fälle in `tests/test_templates.py`), sonst nichts. Ein weiterer Fehlschlag: nicht committen, `lean-herdr report fail` mit der Ausgabe.
@define-end

@define copies()
<!-- Re-render this worktree's template copies and lock -- no warm-up, no skill refresh -->
Nicht `uv run lean-herdr workspace init --update`: Es findet seine Wurzel über `git rev-parse --git-common-dir` und schriebe aus dem Worktree in den Haupt-Checkout.

1. Die Datei `/tmp/lh-wr1/copies.py` anlegen (eine vorhandene überschreiben), mit dem nativen Write-Werkzeug (`ctx_patch` lehnt Pfade außerhalb des Projekts ab):

       """Re-render this worktree's template copies and lock -- no warm-up, no skill refresh."""

       import json
       from pathlib import Path

       from lean_herdr.workspace import initcmd

       initcmd._warm_opencode = lambda root, **_: False
       initcmd._install_lean_md = lambda root, **_: {"installed": [], "error": None}
       print(json.dumps(initcmd.workspace_init(root=Path.cwd(), update=True)))

2. Run (im Root des Worktrees, über `ctx_shell` mit `raw=true` — die JSON-Zeile muss unverkürzt ankommen): `uv run python /tmp/lh-wr1/copies.py`
3. Expected: eine JSON-Zeile mit `"ok": true` und `"root"` = `git rev-parse --show-toplevel`; `written` wie in der Task angegeben, `removed` leer. Unter `templates` steht genau ein Eintrag nicht auf `current`: `.lean-ctx/lean-herdr/config.toml` (Betreiber-Änderung, Global Constraints) — in Task 2 und Task 3 mit `edited`, ab Task 4 mit `diverged` (Task 4 ändert das Template; `init --update` lässt den Lock-Eintrag einer Datei, die es nicht schreibt, stehen, also Kopie ≠ Lock und Lock ≠ Template). Ab Task 4 tragen die `warnings` deshalb zusätzlich genau die Zeile `.lean-ctx/lean-herdr/config.toml is diverged: edited here AND changed in the package -- compare it with the template by hand`; sie ist erwartet. Jede andere Abweichung: nicht committen, `lean-herdr report fail` mit der Zeile.
4. Run: `uv run pytest -q tests/test_templates.py` — Expected: nur die beiden `config.toml`-Fehlschläge der Baseline.
@define-end

# lean-herdr: Worker-Robustheit (Shell-Allowlist, ctx_shell, Notizen, Worktree, Plan-Panes) — Implementierungsplan

Spec: `docs/specs/2026-10-24-lean-herdr-worker-robustness-design.md` (Abschnitte 0, 0b, A, B, C).
Render je Task: `lean-md render docs/lean-md/plans/workrobust1.lmd.md --phase task-N`.

## Goal

`lean-herdr workspace check` meldet ein Gate-Programm, das lean-ctx' Shell-Allowlist fehlt, und „nicht prüfbar“, wenn
der Schlüssel fehlt; Config-Pfad und Gateway-Prüfung folgen lean-ctx' eigener Auflösung. Jede Claude-Worker-Rolle darf
die lean-ctx-Tools ohne Rückfrage rufen, und jeder Worker-Prompt verlangt den `ctx_shell`-Startcheck und verbietet Bash
als Ausweg. Ein Worker schreibt mit `lean-herdr report note` Fortschrittsnotizen; `dispatch --await` wartet bei einer
frischen Notiz weiter (`[await]`) und nennt das Alter der letzten Notiz. `dispatch --worktree` kopiert je Rolle die
Dateien aus `worktree-files.toml` in den Worktree, ohne zu überschreiben. Der Orchestrator schließt die Panes von
plan-writer und plan-reviewer mit `dispatch close --worktree … --work …`, sobald ihr Schritt endet.

- **Task 1:** Abschnitt 0 — `_check_shell_allowlist` ersetzt `_check_allowlist`, `lean_ctx_config_dir`, `_check_gateway`
- **Task 2:** Abschnitt 0b — `mcp__lean-ctx__*` in den vier Claude-Worker-Dateien, `## Shell` in den vier Worker-Prompts
- **Task 3:** Abschnitt A, Teil 1 — `report note`, Ereignis `note`, Freigaben, Notiz-Pflicht in den Worker-Prompts
- **Task 4:** Abschnitt A, Teil 2 — `[await]`, Verlängerung der Wartefrist, `last_note_age_min`, Orchestrator-Prompt
- **Task 5:** Abschnitt B — `worktree-files.toml`, `role_files`/`provision`, Aufruf in `dispatch`
- **Task 6:** Abschnitt C — `dispatch close --work`, Schritt d der Plan-Schleife im Orchestrator-Prompt

## Architecture

```
lean_herdr/orders/orderlog.py           + lean_ctx_config_dir                                (Task 1)
lean_herdr/workspace/checkcmd.py        + SHELL_REQUIRED, _check_shell_allowlist; − _check_allowlist;
                                        ~ _check_gateway, machine_report                      (Task 1)
                                        ~ _config_errors (await_settings)                      (Task 4)
lean_herdr/templates/claude/{builder,reviewer,plan-writer,plan-reviewer}.json  ~ allow          (Task 2)
lean_herdr/templates/roles/{builder,reviewer,plan-writer,plan-reviewer}.md  + ## Shell (T2), + ## Progress notes (T3)
lean_herdr/orders/orders.py             + NOTE_KIND, last_note_at; ~ _apply                   (Task 3)
lean_herdr/orders/report.py             ~ Docstring, KIND_OF, missing_flags, report           (Task 3)
lean_herdr/templates/settings.json, lean_herdr/templates/opencode.jsonc  + report note       (Task 3)
lean_herdr/settings.py                  + AwaitSettings, await_settings; ~ ROOT_KEYS          (Task 4)
lean_herdr/workers/awaiting.py          ~ await_task (Verlängerung, Glocke, last_note_age_min) (Task 4)
lean_herdr/workers/dispatch.py          ~ main (await_cfg) (T4), ~ dispatch (provision) (T5),
                                        ~ role_or_work, main, close_worktree, --work-Hilfe (T6)
lean_herdr/templates/config.toml        + auskommentierter [await]-Block (Task 4; Kopie von Hand)
lean_herdr/templates/roles/orchestrator.md  ~ Warten/Eskalation (T4), ~ Plan-Schleife (T6)
lean_herdr/templates/worktree-files.toml (neu), lean_herdr/workspace/templating.py ~ LAYOUT  (Task 5)
lean_herdr/adapters/worktree.py         + WORKTREE_FILES, ProvisionError, role_files, provision (Task 5)
Kopien unter .lean-ctx/lean-herdr/, .claude/settings.json, opencode.jsonc, templates.lock.json  über @call copies()
```

**Beim Planen gemessen (2026-10-24, Worktree `plan/workrobust1`):**

- Baseline `uv run pytest -q`: 2 failed, 2204 passed, 13 deselected — beide in `tests/test_templates.py`
  (`config.toml`-Kopie ≠ Template, Lock-Eintrag veraltet). `ruff check`, `ruff format --check`, `ty check`: sauber.
- Produktions-LOC: `checkcmd.py` 679, `dispatch.py` 629, `settings.py` 471, `report.py` 249, `orderlog.py` 211,
  `awaiting.py` 194, `orders.py` 96, `worktree.py` 61.
- `lean-ctx allow --list` druckt `  Config: /home/…/.config/lean-ctx/config.toml`, die Basisliste nur als Anzahl
  („80 command(s) permitted“) und `Extra (additive, via `lean-ctx allow`): …`. Die Schlüssel der Config stehen auf
  oberster Ebene: `shell_allowlist`, `shell_allowlist_extra`; `shell_allowlist = []` schaltet die Prüfung ab
  (lean-ctx' eigener Hinweis).
- Die Tests lesen die Kopien dieses Repos, `test_templates.py` verlangt Kopie = gerendertes Template und Lock = Kopie.
  Template-Änderung und `@call copies()` laufen deshalb im selben Commit.
- `tests/test_templates.py::test_no_template_without_a_pair_and_no_pair_without_a_template`: jede Datei unter
  `lean_herdr/templates/` braucht einen `LAYOUT`-Eintrag — darum wird `worktree-files.toml` in Task 5 eine Kopie
  unter `.lean-ctx/lean-herdr/`, die `dispatch` aus dem Haupt-Checkout liest.
- `tests/test_worker_permissions.py` verlangt jede `report`-Freigabe in `.claude/settings.json` (Menge =
  `report.SUBCOMMANDS`) und in den vier opencode-Worker-Blöcken.
- Die acht gitignorten Skill-Verzeichnisse im Haupt-Checkout (`/home/tholo/Scripts/lean-herdr/.claude/skills/`):
  `herdr`, `lmd-brainstorm` (mit `scripts/`), `lmd-dispatching-parallel-agents`, `lmd-executing-plans`,
  `lmd-finishing-a-development-branch`, `lmd-subagent-driven-development`, `lmd-test-driven-development`,
  `lmd-writing-skills`. Getrackt sind nur `lmd-rendering-skills` und `lmd-writing-plans`.
- Shell-Allowlist: kein `cat`, `sed`, `head`, `ls`, kein `python -c`. Hilfsskripte unter `/tmp/lh-wr1/` entstehen mit
  dem nativen Write-Werkzeug.

@phase "constraints"
## Global Constraints

- Nur die Abschnitte 0, 0b, A, B, C der Spec. `INSTALL.md` bleibt unverändert (Spec 0). Keine Task berührt
  `.lean-ctx/lean-md/` oder `.lean-ctx/lean-herdr/briefs/` (`plan check`: `branch_touches_tooling`).
- **Baseline (vor diesem Plan rot, nicht Sache dieses Plans):**
  `tests/test_templates.py::test_the_rendered_template_and_the_checked_in_copy_are_byte_identical[config.toml-.lean-ctx/lean-herdr/config.toml]`,
  `tests/test_templates.py::test_every_lock_entry_is_the_checked_in_copy[config.toml-.lean-ctx/lean-herdr/config.toml]`.
  Ursache: die Betreiber-Config dieses Repos (`[roles.orchestrator]`, `[routing]`, `[roles.lite]` aktiv). Keine Task
  überschreibt `.lean-ctx/lean-herdr/config.toml` oder repariert diese Tests; Task 4 fügt dort nur denselben
  auskommentierten `[await]`-Block ein wie im Template.
- Spec 0: Die Pflichtliste ist `herdr`, `wt`, `lean-herdr`, `uv`, `ruff`, `ty`, `pytest`, `git`, dazu das erste Wort
  der Test- und Lint-Befehle des Projekts (Lock-Werte). Fehlt `shell_allowlist`, heißt die Zeile „not checkable“,
  nie „lacks“. Die alte Warnung „lean-ctx allow lean-herdr“ verschwindet mit `_check_allowlist`.
- Spec 0b, Lesart von „sperren `ctx_patch`, `ctx_edit`, `ctx_refactor`“ mit „spiegelt opencode.jsonc“: alle vier
  Claude-Worker erlauben `mcp__lean-ctx__*`; die Sperre der drei Schreib-Tools steht nur bei `reviewer` und
  `plan-reviewer` (wie dort schon heute und wie in `opencode.jsonc`). `builder` und `plan-writer` schreiben mit
  `ctx_patch` (`lang/python`) und behalten es — `test_the_claude_builder_blocks_push_and_merge_and_nothing_else`
  bleibt unverändert grün.
- Spec 0b, Kompression: `ctx_shell` kürzt seine Ausgabe standardmäßig (im Plan-Review gemessen: `lean-herdr report
  next` kam als bloßes Schema an). Jeder `lean-herdr`-Aufruf und jedes `wt step diff` läuft deshalb über `ctx_shell`
  mit `raw=true` — die belegte Ausnahme von der lmd-Hard-Rule „kein `raw=true`, außer die Kompression ist
  nachweislich falsch“. Der `## Shell`-Abschnitt der Worker-Prompts sagt das, und `tests/test_roles.py` hält den Satz fest.
- Spec A: Die Claude-Freigabe für `report note` steht wie jede `report`-Freigabe in `.claude/settings.json`, das alle
  Claude-Rollen teilen (Template `settings.json`); die Tests verlangen sie dort. Eine Notiz ändert weder den Zustand
  noch die Nachrichten einer Order. Verlängert wird nur am Fristende, gemessen an der Notiz-Uhrzeit gegen die
  Wanduhr; eine Notiz, die zu diesem Zeitpunkt nicht jünger als `note_max_age_min` ist, zählt nicht.
- Spec A, Folge für den Orchestrator: Ein `--await`-Aufruf dauert bis (1 + max_cycles) × N. Task 4 passt die
  Shell-Timeout-Regel in `orchestrator.md` darauf an.
- Spec B: Kopiert wird nur, was im Worktree fehlt; nie überschrieben. Fehlt eine Quelle, baut `dispatch` keinen
  Worker (`worktree_file_missing: …`) und kopiert nichts. Ein Pfad außerhalb des Repos (`..`, absolut) ist ein Fehler.
- Spec C, offener Punkt entschieden: `lean-herdr dispatch close --worktree <branch> --work <work>` schließt nur die
  Panes der Rolle hinter `<work>`. Ohne `--work` bleibt `close` wie heute.
- Keine Datei unter `lean_herdr/` über 800 Produktions-LOC (`checkcmd.py` darf über 600 wachsen).
- Abnahme-Proben, die ein Worker nicht ausführen kann (Betreiber, nach dem Merge): 0b — Haiku-Probe mit
  `.lean-ctx/lean-herdr/claude/reviewer.json` führt `ctx_shell` mit `echo probe-ok` aus; B — `dispatch --worktree`
  für eine Rolle legt alle Dateien der Liste an, keine bestehende Datei ändert sich; C — nach einem `result` steht
  keine Pane mit Rolle plan-writer oder plan-reviewer.
- Reihenfolge: Task 1 und Task 2 unabhängig (Lanes `allowlist`, `roles`). Task 3 → Task 4 (Lane `notes`) nach beiden:
  Task 4 ändert `checkcmd.py` (Task 1), Task 3 die Prompts und den Lock (Task 2). Task 5 (`provision`) nach `notes`
  (`dispatch.py`, Lock), Task 6 (`panes`) nach `provision` (`dispatch.py`, `orchestrator.md`, Lock).
@phase-end

@phase "lanes"
## Lanes

@call lane(allowlist, "")
@call lane(roles, "")
@call lane(notes, "allowlist roles")
@call lane(provision, "notes")
@call lane(panes, "provision")
@phase-end

@phase "task-1"
@call route(implement, allowlist, "lean_herdr/orders/orderlog.py lean_herdr/workspace/checkcmd.py tests/conftest.py tests/test_orderlog.py tests/test_checkcmd.py tests/test_checkcmd_lean_md.py tests/test_initcmd.py")
## Task 1: Shell-Allowlist im Check (Spec Abschnitt 0)

**Files:** Modify `lean_herdr/orders/orderlog.py`, `lean_herdr/workspace/checkcmd.py`, `tests/conftest.py`,
`tests/test_orderlog.py`, `tests/test_checkcmd.py`, `tests/test_checkcmd_lean_md.py`, `tests/test_initcmd.py`.

**Interfaces — Produces:**
- `lean_herdr.orders.orderlog.lean_ctx_config_dir(environ: Mapping[str, str] | None = None) -> Path`
- `lean_herdr.workspace.checkcmd.SHELL_REQUIRED: tuple[str, ...]`
- `lean_herdr.workspace.checkcmd._check_shell_allowlist(root: Path | None, runner: Any, environ: Mapping[str, str]) -> str | None`

**Bestehender Code:** `@read lean_herdr/workspace/checkcmd.py mode=lines:129-215`, `@symbol _check_gateway`,
`@symbol machine_report`, `@symbol lean_ctx_data_dir`, `@symbol _has_data`.

### Step 1 — failing tests

`tests/test_orderlog.py` — Import um `lean_ctx_config_dir` ergänzen, `from pathlib import Path` falls nicht da; am Ende:

    def test_the_config_dir_follows_lean_ctxs_own_order(tmp_path, monkeypatch):
        monkeypatch.setenv("HOME", str(tmp_path / "home"))
        both = {"LEAN_CTX_CONFIG_DIR": "/c", "LEAN_CTX_DATA_DIR": "/d", "XDG_CONFIG_HOME": "/x"}
        assert lean_ctx_config_dir(both) == Path("/c")
        assert lean_ctx_config_dir({"LEAN_CTX_DATA_DIR": "/d", "XDG_CONFIG_HOME": "/x"}) == Path("/d")
        assert lean_ctx_config_dir({"XDG_CONFIG_HOME": "/x"}) == Path("/x/lean-ctx")
        assert lean_ctx_config_dir({}) == tmp_path / "home" / ".config" / "lean-ctx"


    def test_a_legacy_install_with_data_holds_the_config_too(tmp_path, monkeypatch):
        home = tmp_path / "home"
        (home / ".lean-ctx").mkdir(parents=True)
        (home / ".lean-ctx" / "stats.json").write_text("{}", encoding="utf-8")
        monkeypatch.setenv("HOME", str(home))
        assert lean_ctx_config_dir({"XDG_CONFIG_HOME": "/x"}) == home / ".lean-ctx"

`tests/conftest.py` — Import `import json` und `from lean_herdr.workspace.checkcmd import SHELL_REQUIRED`; neue
autouse-Fixture hinter `no_user_lean_ctx_data`:

    @pytest.fixture(autouse=True)
    def no_user_lean_ctx_config(monkeypatch, tmp_path_factory):
        """`workspace check` reads lean-ctx's config: the shell allowlist and the lean-md gateway.

        Never this machine's own in here: every test starts with a config that permits exactly
        SHELL_REQUIRED and names no gateway entry. A test that sets LEAN_CTX_CONFIG_DIR itself
        overrides this one.
        """
        config = tmp_path_factory.mktemp("lean-ctx-config")
        (config / "config.toml").write_text(
            f"shell_allowlist = {json.dumps(list(SHELL_REQUIRED))}\n", encoding="utf-8"
        )
        monkeypatch.setenv("LEAN_CTX_CONFIG_DIR", str(config))

`tests/test_checkcmd.py`:
1. Die Modul-Fixture `no_user_lean_ctx_config` (Zeilen 54–57) löschen — die gleichnamige aus `tests/conftest.py` gilt.
2. Im Import `_check_allowlist` durch `SHELL_REQUIRED` und `_check_shell_allowlist` ersetzen; `from lean_herdr.workspace.templating import …` bleibt.
3. `test_the_allowlist_check_answers_a_line_only_when_the_name_is_missing` ersetzen durch:

        def lean_ctx_config(directory, text):
            """A lean-ctx config.toml in `directory`, and the environment that points at it."""
            directory.mkdir(parents=True, exist_ok=True)
            (directory / "config.toml").write_text(text, encoding="utf-8")
            return {"LEAN_CTX_CONFIG_DIR": str(directory)}


        def test_the_shell_check_names_a_gate_program_the_allowlist_lacks(monkeypatch, tmp_path):
            monkeypatch.setattr("shutil.which", which_stub(False))
            names = [name for name in SHELL_REQUIRED if name != "ty"]
            env = lean_ctx_config(tmp_path, f"shell_allowlist = {json.dumps(names)}\n")
            line = _check_shell_allowlist(None, FakeProc(), env)
            assert line is not None
            assert "lacks ty" in line and "lean-ctx allow ty" in line


        def test_the_additive_list_counts_too(monkeypatch, tmp_path):
            monkeypatch.setattr("shutil.which", which_stub(False))
            base = [name for name in SHELL_REQUIRED if name not in ("lean-herdr", "ty")]
            env = lean_ctx_config(
                tmp_path,
                f"shell_allowlist = {json.dumps(base)}\n"
                'shell_allowlist_extra = ["lean-herdr", "ty"]\n',
            )
            assert _check_shell_allowlist(None, FakeProc(), env) is None


        def test_without_the_key_the_allowlist_is_not_checkable(monkeypatch, tmp_path):
            monkeypatch.setattr("shutil.which", which_stub(False))
            env = lean_ctx_config(tmp_path, 'shell_security = "restricted"\n')
            line = _check_shell_allowlist(None, FakeProc(), env)
            assert line is not None
            assert "not checkable" in line and "lacks" not in line


        def test_an_empty_allowlist_gates_nothing(monkeypatch, tmp_path):
            monkeypatch.setattr("shutil.which", which_stub(False))
            env = lean_ctx_config(tmp_path, "shell_allowlist = []\n")
            assert _check_shell_allowlist(None, FakeProc(), env) is None


        def test_the_config_line_of_allow_list_wins_over_the_environment(monkeypatch, tmp_path):
            """`lean-ctx allow --list` names the file it enforces -- that one is read."""
            monkeypatch.setattr("shutil.which", which_stub(True))
            lean_ctx_config(tmp_path / "named", "shell_allowlist = []\n")
            env = lean_ctx_config(tmp_path / "env", 'shell_allowlist = ["git"]\n')
            listing = (
                "Shell allowlist (enforced by the MCP tools):\n"
                f"  Config: {tmp_path / 'named' / 'config.toml'}\n"
                "  Mode: restricted — 80 command(s) permitted\n"
            )
            proc = FakeProc(replies={("allow", "--list"): listing})
            assert _check_shell_allowlist(None, proc, env) is None


        def test_the_projects_own_gate_command_is_checked_too(monkeypatch, repo, tmp_path):
            monkeypatch.setattr("shutil.which", which_stub(False))
            assert workspace_init(root=repo, test="cargo test", lint="cargo clippy")["ok"] is True
            env = lean_ctx_config(tmp_path / "cfg", f"shell_allowlist = {json.dumps(list(SHELL_REQUIRED))}\n")
            line = _check_shell_allowlist(repo, FakeProc(), env)
            assert line is not None and "lacks cargo" in line


        def test_an_unreadable_config_is_not_checkable_either(monkeypatch, tmp_path):
            monkeypatch.setattr("shutil.which", which_stub(False))
            env = lean_ctx_config(tmp_path, "shell_allowlist = [\n")
            line = _check_shell_allowlist(None, FakeProc(), env)
            assert line is not None
            assert line.startswith(f"{tmp_path / 'config.toml'} cannot be read: ")
            assert line.endswith("not checkable")

4. Fixture `lean_md_ready`: die geschriebene `config.toml` beginnt zusätzlich mit
   `f"shell_allowlist = {json.dumps(list(SHELL_REQUIRED))}\n"` vor dem `[[gateway.servers]]`-Block (sonst warnt jeder
   „gesunde“ Test „not checkable“).

`tests/test_checkcmd_lean_md.py` — Import `_check_gateway` aus `lean_herdr.workspace.checkcmd`; am Ende:

    def test_the_gateway_entry_is_read_where_lean_ctx_reads_its_config(ready, tmp_path, monkeypatch):
        """`$XDG_CONFIG_HOME` counts, as it does for lean-ctx (spec 0)."""
        monkeypatch.setenv("HOME", str(tmp_path / "home"))
        skills = tmp_path / "skills"
        skills.mkdir()
        (tmp_path / "xdg" / "lean-ctx").mkdir(parents=True)
        (tmp_path / "xdg" / "lean-ctx" / "config.toml").write_text(
            GATEWAY.format(skills=skills), encoding="utf-8"
        )
        assert _check_gateway({"XDG_CONFIG_HOME": str(tmp_path / "xdg")}) is None

`tests/test_initcmd.py`:
- `test_every_missing_precondition_becomes_one_line`: Signatur um `tmp_path_factory` ergänzen; vor `workspace_init`
  die Config ohne Schlüssel setzen —
  `config = tmp_path_factory.mktemp("lean-ctx-no-key"); (config / "config.toml").write_text('shell_security = "restricted"\n', encoding="utf-8"); monkeypatch.setenv("LEAN_CTX_CONFIG_DIR", str(config))` —
  und die Zeile `assert any("lean-ctx allow lean-herdr" in w for w in warnings)` ersetzen durch
  `assert any("not checkable" in w for w in warnings)`.
- `test_a_healthy_machine_warns_about_nothing` bleibt; die conftest-Fixture liefert die Allowlist.

Run: `uv run pytest -q tests/test_orderlog.py tests/test_checkcmd.py tests/test_checkcmd_lean_md.py tests/test_initcmd.py`
— Expected: FAIL (`ImportError` für `lean_ctx_config_dir`, `SHELL_REQUIRED`, `_check_shell_allowlist`).

### Step 2 — `lean_ctx_config_dir` in `lean_herdr/orders/orderlog.py`

Import `from collections.abc import Callable, Mapping`. Direkt hinter `lean_ctx_data_dir()`:

    def lean_ctx_config_dir(environ: Mapping[str, str] | None = None) -> Path:
        """Where lean-ctx reads its config.toml -- its own resolution, rebuilt (spec 0).

        `$LEAN_CTX_CONFIG_DIR` first. Then the single-directory mode, where config and data
        share one directory: `$LEAN_CTX_DATA_DIR`, or a legacy `~/.lean-ctx` that carries
        data (the same marker rule as `lean_ctx_data_dir`). Then `$XDG_CONFIG_HOME/lean-ctx`,
        by default `~/.config/lean-ctx`. `workspace check` uses it where `lean-ctx allow
        --list` names no file.
        """
        env = os.environ if environ is None else environ
        for key in ("LEAN_CTX_CONFIG_DIR", "LEAN_CTX_DATA_DIR"):
            value = (env.get(key) or "").strip()
            if value:
                return Path(value)
        legacy = Path.home() / ".lean-ctx"
        if _has_data(legacy):
            return legacy
        xdg = (env.get("XDG_CONFIG_HOME") or "").strip()
        return (Path(xdg) if xdg else Path.home() / ".config") / "lean-ctx"

### Step 3 — `lean_herdr/workspace/checkcmd.py`

1. Import: `from lean_herdr.orders.orderlog import lean_ctx_config_dir`.
2. Die Konstante `LEAN_CTX_CONFIG_DIR_ENV` samt Kommentar (Zeilen 129–131) löschen; an ihre Stelle:

        #: What an agent's `ctx_shell` has to be allowed to start (spec 0): the tools INSTALL.md
        #: grants and the gate's programs. `_check_shell_allowlist` adds the first word of the
        #: project's own test and lint commands.
        SHELL_REQUIRED = ("herdr", "wt", "lean-herdr", "uv", "ruff", "ty", "pytest", "git")

        #: `lean-ctx allow --list` names the file it enforces: `  Config: <path>`.
        _CONFIG_LINE = re.compile(r"^\s*Config:\s*(\S.*?)\s*$", re.MULTILINE)

3. `_check_allowlist` (ganze Funktion) ersetzen durch:

        def _lean_ctx_config(runner: Any, environ: Mapping[str, str]) -> Path:
            """The file lean-ctx enforces: the `Config:` line of `allow --list`, else its own resolution."""
            hit = _CONFIG_LINE.search(_read(runner, "lean-ctx", "allow", "--list") or "")
            return Path(hit.group(1)) if hit else lean_ctx_config_dir(environ) / "config.toml"


        def _gate_programs(root: Path | None) -> tuple[str, ...]:
            """SHELL_REQUIRED, then the first word of this project's test and lint commands."""
            words: list[str] = []
            if root is not None:
                try:
                    values = resolve_values(read_lock(root)["values"])
                except LockError:
                    values = {}
                words = [value.split()[0] for value in values.values() if value.split()]
            return tuple(dict.fromkeys((*SHELL_REQUIRED, *words)))


        def _check_shell_allowlist(
            root: Path | None, runner: Any, environ: Mapping[str, str]
        ) -> str | None:
            """A line when lean-ctx's shell allowlist lacks a program a worker's gate starts.

            Read out of the config itself: `lean-ctx allow --list` reduces the base list to a
            count. `shell_allowlist` plus `shell_allowlist_extra` is what an agent's `ctx_shell`
            may start, by first word. An empty `shell_allowlist` switches the gating off, so
            nothing is missing. Without the key -- or without a readable file -- the check
            says it cannot tell, never that a program is missing.
            """
            path = _lean_ctx_config(runner, environ)
            try:
                data: Any = tomllib.loads(path.read_text(encoding="utf-8"))
            except FileNotFoundError:
                data = {}
            except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
                return f"{path} cannot be read: {exc} -- the shell allowlist is not checkable"
            base = data.get("shell_allowlist") if isinstance(data, dict) else None
            if not isinstance(base, list):
                return (
                    f"{path} has no shell_allowlist -- not checkable whether an agent's "
                    f"ctx_shell may start {', '.join(_gate_programs(root))}"
                )
            if not base:
                return None
            extra = data.get("shell_allowlist_extra")
            permitted = {str(name) for name in (*base, *(extra if isinstance(extra, list) else []))}
            missing = [name for name in _gate_programs(root) if name not in permitted]
            if not missing:
                return None
            grants = "; ".join(f"lean-ctx allow {name}" for name in missing)
            return (
                f"the shell allowlist in {path} lacks {', '.join(missing)} -- "
                f"an agent's ctx_shell cannot start them: {grants}"
            )

4. `machine_report`: in `checks` die Zeile `_check_allowlist(runner),` ersetzen durch
   `_check_shell_allowlist(root, runner, os.environ),`.
5. `_check_gateway`: die Zeile `base = environ.get(LEAN_CTX_CONFIG_DIR_ENV) or str(Path.home() / ".config" / "lean-ctx")`
   und `path = Path(base) / "config.toml"` ersetzen durch `path = lean_ctx_config_dir(environ) / "config.toml"`;
   Docstring um den Satz ergänzen: `Found where lean-ctx finds it (lean_ctx_config_dir): XDG_CONFIG_HOME and a legacy install count.`
6. Modul-Docstring Zeile 13 bleibt („nothing here runs `lean-ctx allow`“ gilt weiter).

Run: `uv run pytest -q tests/test_orderlog.py tests/test_checkcmd.py tests/test_checkcmd_lean_md.py tests/test_initcmd.py`
— Expected: PASS.

@call verify("lean_herdr/orders/orderlog.py lean_herdr/workspace/checkcmd.py tests/conftest.py tests/test_checkcmd.py")
@call bar("lean_herdr/orders/orderlog.py lean_herdr/workspace/checkcmd.py tests/conftest.py tests/test_orderlog.py tests/test_checkcmd.py tests/test_checkcmd_lean_md.py tests/test_initcmd.py")
@call commit("lean_herdr/orders/orderlog.py lean_herdr/workspace/checkcmd.py tests/conftest.py tests/test_orderlog.py tests/test_checkcmd.py tests/test_checkcmd_lean_md.py tests/test_initcmd.py", "feat(check): check lean-ctx's shell allowlist for every gate program")
@phase-end

@phase "task-2"
@call route(implement, roles, "lean_herdr/templates/claude/builder.json lean_herdr/templates/claude/reviewer.json lean_herdr/templates/claude/plan-writer.json lean_herdr/templates/claude/plan-reviewer.json lean_herdr/templates/roles/builder.md lean_herdr/templates/roles/reviewer.md lean_herdr/templates/roles/plan-writer.md lean_herdr/templates/roles/plan-reviewer.md .lean-ctx/lean-herdr/claude/builder.json .lean-ctx/lean-herdr/claude/reviewer.json .lean-ctx/lean-herdr/claude/plan-writer.json .lean-ctx/lean-herdr/claude/plan-reviewer.json .lean-ctx/lean-herdr/roles/builder.md .lean-ctx/lean-herdr/roles/reviewer.md .lean-ctx/lean-herdr/roles/plan-writer.md .lean-ctx/lean-herdr/roles/plan-reviewer.md .lean-ctx/lean-herdr/templates.lock.json tests/test_worker_permissions.py tests/test_roles.py")
## Task 2: ctx_shell verpflichtend (Spec Abschnitt 0b)

**Files:** Modify die vier Templates `lean_herdr/templates/claude/{builder,reviewer,plan-writer,plan-reviewer}.json`,
die vier Templates `lean_herdr/templates/roles/{builder,reviewer,plan-writer,plan-reviewer}.md`,
`tests/test_worker_permissions.py`, `tests/test_roles.py`. Über `@call copies()`: die acht Kopien unter
`.lean-ctx/lean-herdr/claude/` und `.lean-ctx/lean-herdr/roles/`, `.lean-ctx/lean-herdr/templates.lock.json`.

**Bestehender Code:** `@read lean_herdr/templates/claude/builder.json`, `@read lean_herdr/templates/claude/reviewer.json`,
`@symbol test_the_claude_builder_carries_the_writing_forms_itself`, `@read tests/test_roles.py mode=lines:117-123`.

### Step 1 — failing tests

`tests/test_worker_permissions.py` — hinter `CLAUDE_WRITERS`:

    #: lean-ctx's tools under Claude Code's names. Every claude worker reaches them without a
    #: prompt nobody answers -- `ctx_shell` above all, which runs every shell step (spec 0b).
    LEAN_CTX_ALL = "mcp__lean-ctx__*"

am Dateiende:

    @pytest.mark.parametrize("role", WORKERS)
    def test_every_claude_worker_may_call_lean_ctx_without_a_prompt(role, gate_root):
        assert LEAN_CTX_ALL in claude_rules(role, "allow", gate_root), f"claude/{role}.json"

`test_the_claude_builder_carries_the_writing_forms_itself`: die Erwartung wird
`assert rules == [*writing_forms(gate_values(gate_root)), LEAN_CTX_ALL]`.

`tests/test_roles.py` — am Dateiende:

    @pytest.mark.parametrize("name", WORKERS)
    def test_every_worker_proves_ctx_shell_before_any_work(name):
        """The start check of spec 0b: `ctx_shell` first, one schema load, then `fail` -- never Bash."""
        text = _text(name)
        for part in (
            "Your first action, before step 1: call `ctx_shell` with `echo ready`.",
            (
                "Every `lean-herdr` call and every `wt step diff` runs through `ctx_shell` with "
                "`raw=true`: their JSON and their diffs must arrive verbatim,"
            ),
            "`ToolSearch` with `select:mcp__lean-ctx__ctx_shell`",
            "with the exact error text, and do no work.",
            "Bash is no fallback:",
            "\"ctx_shell is not loadable, so I use Bash\" is forbidden.",
        ):
            assert part in text, part

Run: `uv run pytest -q tests/test_worker_permissions.py tests/test_roles.py` — Expected: FAIL (allow ohne
`mcp__lean-ctx__*`, Prompts ohne `## Shell`).

### Step 2 — Claude-Rollendateien

- `lean_herdr/templates/claude/builder.json`: in `permissions.allow` als letzter Eintrag `"mcp__lean-ctx__*"`.
- `lean_herdr/templates/claude/plan-writer.json`, `reviewer.json`, `plan-reviewer.json`: in `permissions` vor `"deny"`
  den Schlüssel `"allow": ["mcp__lean-ctx__*"],` (zwei Leerzeichen tiefer als `permissions`, wie `deny`). Die
  `deny`-Listen bleiben unverändert.

### Step 3 — Worker-Prompts

In jedem der vier Templates `lean_herdr/templates/roles/{builder,reviewer,plan-writer,plan-reviewer}.md` direkt vor
der Zeile `## Sequence` diesen Abschnitt einfügen (gefolgt von einer Leerzeile):

    ## Shell

    All shell work runs through `ctx_shell` -- the gate commands, `git`, `wt step diff`,
    `wt step commit` and every `lean-herdr` call alike. Every `lean-herdr` call and every
    `wt step diff` runs through `ctx_shell` with `raw=true`: their JSON and their diffs must
    arrive verbatim, and the default compression would cut them down to a summary. Bash is
    no fallback: a shell command you run through Bash anyway is a deviation from the order,
    and your closing message names it for the orchestrator.

    Your first action, before step 1: call `ctx_shell` with `echo ready`. If that call fails,
    load its schema once -- on Claude Code `ToolSearch` with `select:mcp__lean-ctx__ctx_shell`
    -- and call it again. If it fails a second time, fetch the order and end it with
    `lean-herdr report fail --task o-… --message "<the error>"`, with the exact error text,
    and do no work. Those two report calls are the only ones that may run outside
    `ctx_shell`. "ctx_shell is not loadable, so I use Bash" is forbidden.

Run: `uv run pytest -q tests/test_worker_permissions.py tests/test_roles.py` — Expected: PASS.

@call copies()

Für diese Task: `written` = die acht Kopien `.lean-ctx/lean-herdr/claude/{builder,reviewer,plan-writer,plan-reviewer}.json`
und `.lean-ctx/lean-herdr/roles/{builder,reviewer,plan-writer,plan-reviewer}.md`, nichts sonst.

@call verify("lean_herdr/templates/claude lean_herdr/templates/roles .lean-ctx/lean-herdr/templates.lock.json")
@call bar("tests/test_worker_permissions.py tests/test_roles.py")
@call commit("lean_herdr/templates/claude/builder.json lean_herdr/templates/claude/reviewer.json lean_herdr/templates/claude/plan-writer.json lean_herdr/templates/claude/plan-reviewer.json lean_herdr/templates/roles/builder.md lean_herdr/templates/roles/reviewer.md lean_herdr/templates/roles/plan-writer.md lean_herdr/templates/roles/plan-reviewer.md .lean-ctx/lean-herdr/claude/builder.json .lean-ctx/lean-herdr/claude/reviewer.json .lean-ctx/lean-herdr/claude/plan-writer.json .lean-ctx/lean-herdr/claude/plan-reviewer.json .lean-ctx/lean-herdr/roles/builder.md .lean-ctx/lean-herdr/roles/reviewer.md .lean-ctx/lean-herdr/roles/plan-writer.md .lean-ctx/lean-herdr/roles/plan-reviewer.md .lean-ctx/lean-herdr/templates.lock.json tests/test_worker_permissions.py tests/test_roles.py", "feat(roles): workers prove ctx_shell first and shell only through it")
@phase-end

@phase "task-3"
@call route(implement, notes, "lean_herdr/orders/orders.py lean_herdr/orders/report.py lean_herdr/templates/settings.json lean_herdr/templates/opencode.jsonc lean_herdr/templates/roles/builder.md lean_herdr/templates/roles/reviewer.md lean_herdr/templates/roles/plan-writer.md lean_herdr/templates/roles/plan-reviewer.md .claude/settings.json opencode.jsonc .lean-ctx/lean-herdr/roles/builder.md .lean-ctx/lean-herdr/roles/reviewer.md .lean-ctx/lean-herdr/roles/plan-writer.md .lean-ctx/lean-herdr/roles/plan-reviewer.md .lean-ctx/lean-herdr/templates.lock.json tests/test_orders.py tests/test_report.py tests/test_roles.py")
## Task 3: `lean-herdr report note` (Spec Abschnitt A, Teil 1)

**Files:** Modify `lean_herdr/orders/orders.py`, `lean_herdr/orders/report.py`, `lean_herdr/templates/settings.json`,
`lean_herdr/templates/opencode.jsonc`, die vier Worker-Prompt-Templates, `tests/test_orders.py`, `tests/test_report.py`,
`tests/test_roles.py`. Über `@call copies()`: `.claude/settings.json`, `opencode.jsonc`, die vier Kopien unter
`.lean-ctx/lean-herdr/roles/`, `.lean-ctx/lean-herdr/templates.lock.json`.

**Interfaces — Produces:**
- `lean_herdr.orders.orders.NOTE_KIND: str` = `"note"`
- `lean_herdr.orders.orders.last_note_at(events: Iterable[Event]) -> str | None`
- `lean-herdr report note --task <id> --message <text>` → `{"ok": true, "agent": …, "task_id": …, "state": <Zustand der Order, unverändert>}`

**Bestehender Code:** `@symbol _apply`, `@symbol report`, `@symbol missing_flags`, `@read lean_herdr/orders/report.py mode=lines:1-12`,
`@read lean_herdr/orders/report.py mode=lines:59-81`.

### Step 1 — failing tests

`tests/test_orders.py` — Import um `NOTE_KIND`, `last_note_at` ergänzen, `from dataclasses import FrozenInstanceError, replace`; am Ende:

    def test_a_note_changes_neither_the_state_nor_the_messages():
        order = fold([created(), event("working", seq=2), event(NOTE_KIND, seq=3, message="halfway")])
        assert order.state == "working"
        assert message_from(order, WORKER) is None


    def test_the_newest_note_is_found_by_its_time():
        first = event(NOTE_KIND, seq=2, message="a")
        later = replace(event(NOTE_KIND, seq=3, message="b"), at="2026-09-03T07:22:04Z")
        assert last_note_at([created(), first, later]) == "2026-09-03T07:22:04Z"
        assert last_note_at([created(), event("working", seq=2)]) is None

`tests/test_report.py` — Import um `build_parser`, `missing_flags` ergänzen; hinter `test_each_command_appends_its_own_kind`:

    def test_a_note_appends_an_event_and_leaves_the_state_alone(tmp_path):
        order(tmp_path, "o-a-1")
        report(ME, "start", "o-a-1", "", orders_dir=tmp_path)
        result = report(ME, "note", "o-a-1", "tests written, now the parser", orders_dir=tmp_path)
        assert result == {"ok": True, "agent": ME, "task_id": "o-a-1", "state": "working"}
        events = read_events("o-a-1", orders=tmp_path)
        assert [e.kind for e in events] == ["created", "working", "note"]
        assert events[-1].message == "tests written, now the parser"
        assert fold(events).state == "working"


    def test_a_note_needs_a_message_and_a_finished_order_takes_none(tmp_path):
        assert missing_flags(build_parser().parse_args(["note", "--task", "o-a-1"])) == (
            "note needs --message"
        )
        order(tmp_path, "o-a-1")
        append("o-a-1", "completed", ME, {"message": "done"}, orders=tmp_path)
        assert "already completed" in report(ME, "note", "o-a-1", "late", orders_dir=tmp_path)["error"]

`tests/test_roles.py` — am Ende:

    @pytest.mark.parametrize("name", WORKERS)
    def test_every_worker_writes_progress_notes(name):
        text = _text(name)
        assert "write a note at least every 10 minutes" in text
        assert 'lean-herdr report note --task o-… --message "<what you are on right now>"' in text

Die Permission-Tests in `tests/test_worker_permissions.py` (`report.SUBCOMMANDS`) decken `note` von selbst ab.

Run: `uv run pytest -q tests/test_orders.py tests/test_report.py tests/test_roles.py tests/test_worker_permissions.py`
— Expected: FAIL (`ImportError` für `NOTE_KIND`; danach `invalid choice: 'note'`).

### Step 2 — `lean_herdr/orders/orders.py`

Hinter `_STATE_OF`:

    #: A worker's progress note (`lean-herdr report note`, spec A). It changes neither the
    #: state nor the messages of its order: `fold` passes over it, `last_note_at` reads it,
    #: and the wait mode ages it to decide whether to wait on.
    NOTE_KIND = "note"

`_apply`: als erste Anweisung des Rumpfs

    if event.kind == NOTE_KIND:
        return order

Hinter `message_from`:

    def last_note_at(events: Iterable[Event]) -> str | None:
        """`at` of the newest note among the events -- None when there is none."""
        notes = [event.at for event in events if event.kind == NOTE_KIND]
        return notes[-1] if notes else None

### Step 3 — `lean_herdr/orders/report.py`

1. Modul-Docstring, erster Absatz (Zeilen 3–7) ersetzen durch:

        Seven subcommands: next, show, start, done, fail, ask, note. `note` is a
        progress note: an event that changes nothing about the order and tells the
        orchestrator's wait that the worker is still at it (spec A). Deliberately no
        `recall`: knowledge is INJECTED, not fetched. A `ctx_read` brings the
        relevant entries along unasked, capped by `recall_facts_limit` and filtered
        by a relevance threshold, so a read step would cost a tool call for
        something already in the context.

2. Import: `from lean_herdr.orders.orders import NOTE_KIND, Order, fold, is_terminal, message_from, newest_open`.
3. `KIND_OF`: Eintrag `"note": NOTE_KIND,` hinter `"ask"`. Kommentar über `SUBCOMMANDS`: „The six words“ → „The words“.
4. `missing_flags`: `if args.command in ("done", "fail", "ask", "note") and not args.message:`.
5. `build_parser`: `--message`-Hilfe `"required for done, fail, ask and note"`.
6. `report()`: die letzten zwei Zeilen ersetzen durch

        event = append(task_id, KIND_OF[command], agent, payload, orders=orders_dir)
        # A note leaves the order where it stands; the answer says where that is.
        state = order.state if command == "note" else event.kind
        return {"ok": True, "agent": agent, "task_id": task_id, "state": state}

### Step 4 — Freigaben

- `lean_herdr/templates/settings.json`: hinter `"Bash(lean-herdr report ask:*)",` die Zeile
  `"Bash(lean-herdr report note:*)",`.
- `lean_herdr/templates/opencode.jsonc`: in den Blöcken `builder`, `reviewer`, `plan-writer`, `plan-reviewer` je hinter
  `{"action": "shell", "resource": "lean-herdr report ask *", "effect": "allow"},` die Zeile
  `{"action": "shell", "resource": "lean-herdr report note *", "effect": "allow"},` (gleiche Einrückung).

### Step 5 — Worker-Prompts

In jedem der vier Templates `lean_herdr/templates/roles/{builder,reviewer,plan-writer,plan-reviewer}.md` direkt vor
der Zeile `## Language`:

    ## Progress notes

    During long work, write a note at least every 10 minutes:

        lean-herdr report note --task o-… --message "<what you are on right now>"

    A note changes nothing about the order. It tells the orchestrator's wait that you are
    still at it -- without one, a long turn comes back as `no_reply`.

(Der Befehl steht im Prompt mit 4 Leerzeichen eingerückt, wie die anderen Befehle dort.)

Run: `uv run pytest -q tests/test_orders.py tests/test_report.py tests/test_roles.py tests/test_worker_permissions.py`
— Expected: PASS bis auf die Tests, die `ROOT`-Kopien lesen (`.claude/settings.json`, `opencode.jsonc`) — die folgen
nach `@call copies()`.

@call copies()

Für diese Task: `written` = `.claude/settings.json`, `opencode.jsonc` und die vier Kopien
`.lean-ctx/lean-herdr/roles/{builder,reviewer,plan-writer,plan-reviewer}.md`, nichts sonst.

@call verify("lean_herdr/orders/orders.py lean_herdr/orders/report.py lean_herdr/templates/settings.json lean_herdr/templates/opencode.jsonc lean_herdr/templates/roles")
@call bar("lean_herdr/orders/orders.py lean_herdr/orders/report.py tests/test_orders.py tests/test_report.py tests/test_roles.py")
@call commit("lean_herdr/orders/orders.py lean_herdr/orders/report.py lean_herdr/templates/settings.json lean_herdr/templates/opencode.jsonc lean_herdr/templates/roles/builder.md lean_herdr/templates/roles/reviewer.md lean_herdr/templates/roles/plan-writer.md lean_herdr/templates/roles/plan-reviewer.md .claude/settings.json opencode.jsonc .lean-ctx/lean-herdr/roles/builder.md .lean-ctx/lean-herdr/roles/reviewer.md .lean-ctx/lean-herdr/roles/plan-writer.md .lean-ctx/lean-herdr/roles/plan-reviewer.md .lean-ctx/lean-herdr/templates.lock.json tests/test_orders.py tests/test_report.py tests/test_roles.py", "feat(report): add report note, a progress note that changes no state")
@phase-end

@phase "task-4"
@call route(implement, notes, "lean_herdr/settings.py lean_herdr/workers/awaiting.py lean_herdr/workers/dispatch.py lean_herdr/workspace/checkcmd.py lean_herdr/templates/config.toml lean_herdr/templates/roles/orchestrator.md .lean-ctx/lean-herdr/config.toml .lean-ctx/lean-herdr/roles/orchestrator.md .lean-ctx/lean-herdr/templates.lock.json tests/test_settings.py tests/test_dispatch_await.py tests/test_dispatch.py tests/test_roles.py")
## Task 4: Wartelogik mit Notizen (Spec Abschnitt A, Teil 2)

**Files:** Modify `lean_herdr/settings.py`, `lean_herdr/workers/awaiting.py`, `lean_herdr/workers/dispatch.py`,
`lean_herdr/workspace/checkcmd.py`, `lean_herdr/templates/config.toml`, `.lean-ctx/lean-herdr/config.toml` (von Hand,
derselbe Block), `lean_herdr/templates/roles/orchestrator.md`, `tests/test_settings.py`, `tests/test_dispatch_await.py`,
`tests/test_dispatch.py`, `tests/test_roles.py`. Über `@call copies()`: `.lean-ctx/lean-herdr/roles/orchestrator.md`,
`.lean-ctx/lean-herdr/templates.lock.json`.

**Consumes:** `NOTE_KIND`, `last_note_at` aus Task 3.

**Interfaces — Produces:**
- `lean_herdr.settings.AwaitSettings(note_max_age_min: int = 10, max_cycles: int = 3)` (frozen dataclass)
- `lean_herdr.settings.await_settings(data: dict[str, Any] | None = None) -> AwaitSettings`
- `await_task(..., await_cfg: AwaitSettings | None = None, wall: Callable[[], float] = time.time)`
- Ergebnis `no_reply` und `agent_error: …` tragen `last_note_age_min: int | None` (ganze Minuten, abgerundet).

**Bestehender Code:** `@symbol workspace_settings`, `@read lean_herdr/settings.py mode=lines:133-134`, `@symbol await_task`,
`@read lean_herdr/workers/dispatch.py mode=lines:947-964`, `@symbol _config_errors`,
`@read lean_herdr/templates/roles/orchestrator.md mode=lines:47-62`, `@read lean_herdr/templates/roles/orchestrator.md mode=lines:309-315`.

### Step 1 — failing tests

`tests/test_settings.py` — Import um `AwaitSettings`, `await_settings` ergänzen; am Ende:

    def test_await_defaults_without_the_table():
        assert await_settings({}) == AwaitSettings(note_max_age_min=10, max_cycles=3)


    def test_await_reads_both_keys():
        data = {"await": {"note_max_age_min": 5, "max_cycles": 1}}
        assert await_settings(data) == AwaitSettings(note_max_age_min=5, max_cycles=1)


    def test_await_is_a_known_root_key():
        assert "await" in ROOT_KEYS


    @pytest.mark.parametrize(
        ("block", "error"),
        [
            ({"max_cycles": 0}, "await.max_cycles: 0 is not a whole number >= 1"),
            ({"note_max_age_min": True}, "await.note_max_age_min: True is not a whole number >= 1"),
            ({"note_max_age_min": 2.5}, "await.note_max_age_min: 2.5 is not a whole number >= 1"),
            ({"cycles": 3}, "await: unknown keys ['cycles']; allowed: ['max_cycles', 'note_max_age_min']"),
        ],
    )
    def test_a_wrong_await_table_is_a_settings_error(block, error):
        with pytest.raises(SettingsError) as exc:
            await_settings({"await": block})
        assert str(exc.value) == error


    def test_an_await_value_that_is_no_table_is_a_settings_error():
        with pytest.raises(SettingsError, match="await: section is not a table, but int"):
            await_settings({"await": 3})

`tests/test_dispatch_await.py` — Imports ergänzen: `from datetime import UTC, datetime`,
`from lean_herdr.settings import AwaitSettings`, `Clock` aus `tests.doubles`. Am Dateiende:

    # -- progress notes (spec A) ------------------------------------------------------------

    #: Wall-clock seconds at the start of a note test; the monotonic clock starts at 0.
    BASE = 1_790_000_000.0


    def stamp(seconds: float) -> str:
        """`at` of an event written `seconds` after BASE, in the log's own format."""
        return datetime.fromtimestamp(BASE + seconds, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


    def noted_wait(herdr, tmp_path, *, notes=(), complete_at=None, timeout_ms=600_000, **rest):
        """A started order, waited for on clocks the test moves itself.

        One round per minute. `notes` are seconds after the start: each note is written
        once the clock reaches it, the worker's `completed` once `complete_at` is reached.
        """
        kind, actor, payload = created()
        append(TASK_ID, kind, actor, payload, orders=tmp_path, at=stamp(0))
        append(TASK_ID, "working", WORKER, {}, orders=tmp_path, at=stamp(0))
        clock = Clock()
        pending = sorted(notes)
        finished = False

        def sleep(seconds):
            nonlocal finished
            clock.sleep(seconds)
            while pending and pending[0] <= clock.t:
                at = stamp(pending.pop(0))
                append(TASK_ID, "note", WORKER, {"message": "still at it"}, orders=tmp_path, at=at)
            if complete_at is not None and not finished and clock.t >= complete_at:
                append(TASK_ID, "completed", WORKER, {"message": "done"}, orders=tmp_path, at=stamp(clock.t))
                finished = True

        h, _ = herdr
        result = await_task(
            AwaitRequest(role="builder", kind="claude", task_id=TASK_ID, timeout_ms=timeout_ms),
            herdr=h,
            root=ROOT,
            orders_dir=tmp_path,
            interval_s=60.0,
            sleep=sleep,
            now=clock.now,
            wall=lambda: BASE + clock.t,
            **rest,
        )
        return result, clock


    def test_without_a_note_the_wait_ends_at_the_deadline_as_before(herdr, tmp_path):
        result, clock = noted_wait(herdr, tmp_path)
        assert result["error"] == "no_reply"
        assert clock.t == 600
        assert result["last_note_age_min"] is None


    def test_a_note_five_minutes_before_the_deadline_prevents_the_escalation_ten_minutes_on(
        herdr, tmp_path
    ):
        """Spec A: a note at T-5 keeps the call waiting past T; its first `no_reply` comes at T+10.

        Without it that `no_reply` came at T, and the second -- the escalation -- at T+10.
        """
        result, clock = noted_wait(herdr, tmp_path, notes=(300,))
        assert result["error"] == "no_reply"
        assert clock.t == 1200
        assert result["last_note_age_min"] == 15


    def test_a_note_lets_the_worker_finish_inside_the_extra_wait(herdr, tmp_path):
        result, clock = noted_wait(herdr, tmp_path, notes=(300,), complete_at=900)
        assert result["ok"] is True and result["state"] == "completed"
        assert clock.t == 900


    def test_a_note_as_old_as_the_limit_buys_nothing(herdr, tmp_path):
        """Younger than `note_max_age_min`, judged at the deadline: never retroactively."""
        result, clock = noted_wait(herdr, tmp_path, notes=(0,))
        assert result["error"] == "no_reply"
        assert clock.t == 600
        assert result["last_note_age_min"] == 10


    @pytest.mark.parametrize(("cfg", "ends_at"), [(None, 2400), (AwaitSettings(max_cycles=1), 1200)])
    def test_notes_extend_the_wait_at_most_max_cycles_times(herdr, tmp_path, cfg, ends_at):
        notes = tuple(range(300, 4000, 300))
        result, clock = noted_wait(herdr, tmp_path, notes=notes, await_cfg=cfg)
        assert result["error"] == "no_reply"
        assert clock.t == ends_at


    def test_a_note_is_no_reason_to_ring_again(herdr, tmp_path):
        """The newest event is a note: the worker runs the order, a typed bell would queue a turn."""
        _, proc = herdr
        clock = iter([0.0, 0.0, 99.0])
        result = wait(
            herdr,
            tmp_path,
            created(),
            ("working", WORKER, {}),
            ("note", WORKER, {"message": "halfway"}),
            timeout_ms=1_000,
            now=lambda: next(clock),
            wall=lambda: time.time() + 3600,
        )
        assert result["error"] == "no_reply"
        assert not proc.called_with("agent", "prompt"), proc.flat()

`tests/test_dispatch.py` — Import `AwaitSettings` aus `lean_herdr.settings`; hinter `test_main_routes_close_into_close_worktree`:

    def test_main_hands_the_await_table_to_the_wait(monkeypatch, tmp_path, capsys):
        root = tmp_path / "repo"
        (root / SETTINGS_PATH).parent.mkdir(parents=True)
        (root / SETTINGS_PATH).write_text("[await]\nnote_max_age_min = 5\n", encoding="utf-8")
        seen: list[AwaitSettings] = []

        def spy(_req, **kwargs):
            seen.append(kwargs["await_cfg"])
            return {"ok": True}

        monkeypatch.setattr("lean_herdr.workers.awaiting.await_task", spy)
        argv = ["builder", "--kind", "claude", "--await", "--task-id", "o-1"]
        assert _line(argv, root, monkeypatch, capsys) == {"ok": True}
        assert seen == [AwaitSettings(note_max_age_min=5, max_cycles=3)]


    def test_a_broken_await_table_is_a_config_error(monkeypatch, tmp_path, capsys):
        root = tmp_path / "repo"
        (root / SETTINGS_PATH).parent.mkdir(parents=True)
        (root / SETTINGS_PATH).write_text("[await]\nmax_cycles = 0\n", encoding="utf-8")
        argv = ["builder", "--kind", "claude", "--await", "--task-id", "o-1"]
        assert _line(argv, root, monkeypatch, capsys) == {
            "ok": False,
            "error": "config_error: await.max_cycles: 0 is not a whole number >= 1",
        }

`tests/test_roles.py` — `test_orchestrator_gives_every_wait_a_shell_timeout`: die Teile ersetzen durch

        "passes the shell tool a `timeout` of (1 + C) × N + 60000 milliseconds",
        "Without it the shell tool stops the wait after 120 s.",
        "If your shell tool caps its timeout (Claude Code's Bash tool: 600000),",
        "keep (1 + C) × N at most the cap minus 60000 and repeat the wait with the same task id until it ends.",

(die beiden letzten Teile über die wiederholte Wartezeit bleiben). Am Dateiende:

    def test_orchestrator_names_the_age_of_the_last_note():
        text = _text("orchestrator")
        assert "`last_note_age_min`" in text
        assert "Last note: <last_note_age_min> min ago | no note" in text

Run: `uv run pytest -q tests/test_settings.py tests/test_dispatch_await.py tests/test_dispatch.py tests/test_roles.py`
— Expected: FAIL (`ImportError` für `AwaitSettings`).

### Step 2 — `lean_herdr/settings.py`

1. `ROOT_KEYS`: `"await"` anhängen; Kommentar darüber: `#: The only eight keys the top level of the file may carry.`
2. Hinter `workspace_settings`:

        @dataclass(frozen=True)
        class AwaitSettings:
            """`[await]` -- how long a worker's progress note keeps `dispatch --await` waiting (spec A).

            When the wait runs out, a note younger than `note_max_age_min` minutes buys one more
            wait of the same length, at most `max_cycles` times per call.
            """

            note_max_age_min: int = 10
            max_cycles: int = 3


        AWAIT_ALLOWED = frozenset(f.name for f in fields(AwaitSettings))


        def await_settings(data: dict[str, Any] | None = None) -> AwaitSettings:
            """`[await]` out of the settings file. No section: every default.

            Same strictness as workspace_settings(): an unknown key, a value that is no whole
            number of at least 1 -- a bool included -- is a SettingsError.
            """
            table = _check_root({} if data is None else data)
            block = table.get("await")
            if block is None:
                return AwaitSettings()
            if not isinstance(block, dict):
                raise SettingsError(f"await: section is not a table, but {type(block).__name__}")
            unknown = sorted(set(block) - AWAIT_ALLOWED)
            if unknown:
                raise SettingsError(f"await: unknown keys {unknown}; allowed: {sorted(AWAIT_ALLOWED)}")
            for key, value in block.items():
                if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                    raise SettingsError(f"await.{key}: {value!r} is not a whole number >= 1")
            return AwaitSettings(**block)

### Step 3 — `lean_herdr/workers/awaiting.py`

1. Imports: `from lean_herdr.orders.orderlog import Event, OrderLogError, read_events, state_dir`;
   `from lean_herdr.orders.orders import NOTE_KIND, Order, fold, last_note_at, message_from`;
   `from lean_herdr.settings import AwaitSettings, LlmSettings, RoleSettings`.
2. Hinter `_result_for_state`:

        def _note_age_min(events: list[Event], wall_now: float) -> int | None:
            """Whole minutes since the order's newest note -- None without one (spec A)."""
            stamp = parse_time(last_note_at(events))
            return None if stamp is None else int((wall_now - stamp.timestamp()) // 60)

3. `await_task`-Signatur hinter `llm_cfg`:

        #: `[await]` out of the SAME file main() read for `settings`; None: the built-in values.
        await_cfg: AwaitSettings | None = None,
        #: Wall-clock seconds a note's `at` is aged against; `now` above stays monotonic.
        wall: Callable[[], float] = time.time,

   Docstring, neuer letzter Absatz:

        A run-out wait looks at the worker's newest progress note: younger than
        `note_max_age_min`, it buys one more `timeout_ms`, at most `max_cycles` times. The
        age is judged at the deadline, so a note never extends retroactively. `no_reply`
        and `agent_error` carry `last_note_age_min`, None when the worker wrote none.

4. Vor der Schleife: `cfg = await_cfg or AwaitSettings()` und `cycles = 0` (neben `deadline`).
5. Glocke: `if events[-1].kind != "working":` ersetzen durch

        # A note is the worker's own word that it runs: it is not the newest event here.
        newest = next((e.kind for e in reversed(events) if e.kind != NOTE_KIND), "")
        if newest != "working":

   (der eingerückte Block darunter bleibt unverändert).
6. Fristende: `if now() >= deadline:` / `break` ersetzen durch

        if now() >= deadline:
            age = _note_age_min(events, wall())
            if age is None or age >= cfg.note_max_age_min or cycles >= cfg.max_cycles:
                break
            # A fresh note buys one more wait of the same length (spec A).
            cycles += 1
            deadline = now() + req.timeout_ms / 1000.0

7. Nach der Schleife, vor `listing, worker = …`: `note = {"last_note_age_min": _note_age_min(events, wall())}`;
   beide `order_result(...)`-Aufrufe danach (`agent_error: …` und `no_reply`) bekommen `**note`.

### Step 4 — `lean_herdr/workers/dispatch.py` und `lean_herdr/workspace/checkcmd.py`

- `dispatch.py`: Import `await_settings` aus `lean_herdr.settings`; im `await_task(...)`-Aufruf von `main` hinter
  `llm_cfg=llm_cfg,` die Zeile `await_cfg=await_settings(raw),`.
- `checkcmd.py`: Import `await_settings`; in `_config_errors` hinter `workspace_settings(data)` die Zeile
  `await_settings(data)`.

### Step 5 — Config-Template und Kopie

In `lean_herdr/templates/config.toml` **und** von Hand identisch in `.lean-ctx/lean-herdr/config.toml`, jeweils direkt
hinter der Zeile `# label = "{repo}"     # herdr workspace label; {repo} = directory name, optional` und deren
folgender Leerzeile:

    # [await] decides how long `lean-herdr dispatch --await` keeps waiting for a
    # worker that writes progress notes (`lean-herdr report note`). When the wait
    # runs out, a note younger than note_max_age_min buys one more wait of the same
    # length, at most max_cycles times; without one the answer is `no_reply`.

    # [await]
    # note_max_age_min = 10        # minutes; an older note buys nothing
    # max_cycles = 3               # extra waits per `--await` call

(gefolgt von einer Leerzeile vor `# [models] lets …`).

### Step 6 — `lean_herdr/templates/roles/orchestrator.md`

1. Unter `### 3. Let it wait` den Absatz ab `Every \`lean-herdr dispatch --await … --timeout-ms N\` call passes the shell`
   bis `cap minus 60000 and repeat the wait with the same task id until it ends.` ersetzen durch:

        A worker writes a progress note at least every 10 minutes of long work. When N runs
        out and its newest note is younger than 10 minutes, the same call waits another N,
        at most C = 3 times (`[await]` in the config: `note_max_age_min`, `max_cycles`), so
        one call can last (1 + C) × N. Every `lean-herdr dispatch --await … --timeout-ms N`
        call passes the shell tool a `timeout` of (1 + C) × N + 60000 milliseconds (the
        default N is 300000, so 1260000). Without it the shell tool stops the wait after
        120 s. If your shell tool caps its timeout (Claude Code's Bash tool: 600000), keep
        (1 + C) × N at most the cap minus 60000 and repeat the wait with the same task id
        until it ends.

        A `no_reply` carries `last_note_age_min`: the age of the worker's newest note in
        minutes, `null` when it wrote none. Your escalation names it.

2. Im Eskalationsblock hinter `  Last state: <no_reply | agent_error | agent_blocked | agent_gone | reject×2>` die Zeile

          Last note: <last_note_age_min> min ago | no note

   (gleiche Einrückung wie `Last state:`).

Run: `uv run pytest -q tests/test_settings.py tests/test_dispatch_await.py tests/test_dispatch.py tests/test_roles.py`
— Expected: PASS.

@call copies()

Für diese Task: `written` = `.lean-ctx/lean-herdr/roles/orchestrator.md`, nichts sonst. `config.toml` steht ab hier auf
`diverged` (nicht mehr `edited`), und die `warnings` tragen die `config.toml is diverged`-Zeile aus dem `copies()`-Schritt 3
— beides erwartet.

@call verify("lean_herdr/settings.py lean_herdr/workers/awaiting.py lean_herdr/workers/dispatch.py lean_herdr/workspace/checkcmd.py lean_herdr/templates/config.toml .lean-ctx/lean-herdr/config.toml lean_herdr/templates/roles/orchestrator.md")
@call bar("lean_herdr/settings.py lean_herdr/workers/awaiting.py lean_herdr/workers/dispatch.py lean_herdr/workspace/checkcmd.py tests/test_settings.py tests/test_dispatch_await.py tests/test_dispatch.py tests/test_roles.py")
@call commit("lean_herdr/settings.py lean_herdr/workers/awaiting.py lean_herdr/workers/dispatch.py lean_herdr/workspace/checkcmd.py lean_herdr/templates/config.toml lean_herdr/templates/roles/orchestrator.md .lean-ctx/lean-herdr/config.toml .lean-ctx/lean-herdr/roles/orchestrator.md .lean-ctx/lean-herdr/templates.lock.json tests/test_settings.py tests/test_dispatch_await.py tests/test_dispatch.py tests/test_roles.py", "feat(await): a fresh progress note extends the wait")
@phase-end

@phase "task-5"
@call route(implement, provision, "lean_herdr/templates/worktree-files.toml lean_herdr/workspace/templating.py lean_herdr/adapters/worktree.py lean_herdr/workers/dispatch.py .lean-ctx/lean-herdr/worktree-files.toml .lean-ctx/lean-herdr/templates.lock.json tests/test_worktree.py tests/test_dispatch.py")
## Task 5: Worktree-Provisionierung (Spec Abschnitt B)

**Files:** Create `lean_herdr/templates/worktree-files.toml`. Modify `lean_herdr/workspace/templating.py`,
`lean_herdr/adapters/worktree.py`, `lean_herdr/workers/dispatch.py`, `tests/test_worktree.py`, `tests/test_dispatch.py`.
Über `@call copies()`: Create `.lean-ctx/lean-herdr/worktree-files.toml`, Modify `.lean-ctx/lean-herdr/templates.lock.json`.

**Interfaces — Produces:**
- `lean_herdr.adapters.worktree.WORKTREE_FILES: Path` = `Path(".lean-ctx") / "lean-herdr" / "worktree-files.toml"`
- `class ProvisionError(RuntimeError)`; Texte beginnen mit `worktree_files_unreadable:`, `worktree_file_missing:` oder `worktree_file_outside:`
- `role_files(root: Path, role: str) -> list[str]`
- `provision(root: Path, worktree: Path, files: list[str]) -> list[str]` (die kopierten Pfade)
- `dispatch(...)` mit `--worktree`: bei `ProvisionError` → `{"ok": false, "pane": null, "agent_id": null, "error": "<Text>"}`, kein Pane.

**Bestehender Code:** `@read lean_herdr/adapters/worktree.py mode=lines:1-22`, `@read lean_herdr/workers/dispatch.py mode=lines:273-282`,
`@read lean_herdr/workspace/templating.py mode=lines:48-71`, `@read tests/test_dispatch.py mode=lines:73-125`.

### Step 1 — failing tests

`tests/test_worktree.py` — Import um `WORKTREE_FILES`, `ProvisionError`, `provision`, `role_files` ergänzen; am Ende:

    REPO = Path(__file__).resolve().parents[1]


    def write_list(root: Path, text: str) -> None:
        (root / WORKTREE_FILES).parent.mkdir(parents=True, exist_ok=True)
        (root / WORKTREE_FILES).write_text(text, encoding="utf-8")


    def test_role_files_reads_the_roles_table(tmp_path):
        write_list(tmp_path, '[builder]\nfiles = ["a/x.md", "b.toml"]\n')
        assert role_files(tmp_path, "builder") == ["a/x.md", "b.toml"]
        assert role_files(tmp_path, "reviewer") == []


    def test_without_the_list_nothing_is_named(tmp_path):
        assert role_files(tmp_path, "builder") == []


    @pytest.mark.parametrize(
        "text", ["[builder\n", '[builder]\nfiles = "a.md"\n', "builder = 1\n", "[builder]\nfiles = [1]\n"]
    )
    def test_a_broken_list_is_an_error_never_an_empty_one(tmp_path, text):
        write_list(tmp_path, text)
        with pytest.raises(ProvisionError, match="worktree_files_unreadable"):
            role_files(tmp_path, "builder")


    def test_provision_copies_only_what_the_worktree_lacks(tmp_path):
        root, tree = tmp_path / "repo", tmp_path / "repo.feat-x"
        for rel, text in (("skills/a/SKILL.md", "a\n"), ("cfg.toml", "main\n")):
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text(text, encoding="utf-8")
        tree.mkdir()
        (tree / "cfg.toml").write_text("worktree\n", encoding="utf-8")
        assert provision(root, tree, ["skills/a/SKILL.md", "cfg.toml"]) == ["skills/a/SKILL.md"]
        assert (tree / "skills/a/SKILL.md").read_text(encoding="utf-8") == "a\n"
        assert (tree / "cfg.toml").read_text(encoding="utf-8") == "worktree\n", "never overwritten"


    def test_a_missing_source_copies_nothing_and_names_it(tmp_path):
        root, tree = tmp_path / "repo", tmp_path / "repo.feat-x"
        root.mkdir()
        tree.mkdir()
        (root / "a.md").write_text("a\n", encoding="utf-8")
        with pytest.raises(ProvisionError, match="worktree_file_missing: gone.md"):
            provision(root, tree, ["a.md", "gone.md"])
        assert not (tree / "a.md").exists()


    @pytest.mark.parametrize("rel", ["../escape.md", "/etc/hostname"])
    def test_a_path_out_of_the_repository_is_refused(tmp_path, rel):
        with pytest.raises(ProvisionError, match="worktree_file_outside"):
            provision(tmp_path / "repo", tmp_path / "tree", [rel])


    def test_the_shipped_list_hands_every_worker_the_same_files():
        lists = {role: role_files(REPO, role) for role in ("builder", "reviewer", "plan-writer", "plan-reviewer")}
        assert len({tuple(files) for files in lists.values()}) == 1, lists
        assert ".lean-ctx/lean-herdr/config.toml" in lists["builder"]
        assert ".claude/skills/herdr/SKILL.md" in lists["builder"]

`tests/test_dispatch.py` — Import `from lean_herdr.adapters.worktree import WORKTREE_FILES`; hinter
`test_a_missing_worktrunk_reports_worktrunk_missing`:

    def provisioned_world(monkeypatch, tmp_path, *, with_source: bool):
        """A root whose list names one skill for the builder, and the worktree dispatch lands in."""
        root, tree = tmp_path / "repo", tmp_path / "repo.feat-auth"
        (root / WORKTREE_FILES).parent.mkdir(parents=True)
        (root / WORKTREE_FILES).write_text(
            '[builder]\nfiles = [".claude/skills/herdr/SKILL.md"]\n', encoding="utf-8"
        )
        if with_source:
            skill = root / ".claude" / "skills" / "herdr" / "SKILL.md"
            skill.parent.mkdir(parents=True)
            skill.write_text("skill\n", encoding="utf-8")
        tree.mkdir()
        monkeypatch.setattr("lean_herdr.workers.dispatch.ensure_worktree", lambda *_a, **_kw: tree)
        monkeypatch.setattr("lean_herdr.adapters.herdr.shutil.which", which_stub(True))
        proc = FakeProc(replies={**STARTED}, layout=run_layout(str(root)))
        registry_file = tmp_path / "registry.json"
        registry_file.write_text(json.dumps(registry()), encoding="utf-8")
        result = dispatch(
            req(worktree="feat/auth"),
            herdr=Herdr(runner=proc),
            root=root,
            registry_path=registry_file,
            waiter=lambda *_a, **_kw: AGENT_ID,
        )
        return result, proc, tree


    def test_a_worktree_dispatch_copies_the_roles_files_into_the_worktree(monkeypatch, tmp_path):
        result, _, tree = provisioned_world(monkeypatch, tmp_path, with_source=True)
        assert result["ok"] is True, result
        assert (tree / ".claude/skills/herdr/SKILL.md").read_text(encoding="utf-8") == "skill\n"


    def test_a_missing_source_builds_no_worker(monkeypatch, tmp_path):
        result, proc, _ = provisioned_world(monkeypatch, tmp_path, with_source=False)
        assert result == {
            "ok": False,
            "pane": None,
            "agent_id": None,
            "error": "worktree_file_missing: .claude/skills/herdr/SKILL.md",
        }
        assert not proc.called_with("pane", "split")

Run: `uv run pytest -q tests/test_worktree.py tests/test_dispatch.py` — Expected: FAIL (`ImportError` für `WORKTREE_FILES`).

### Step 2 — Liste und Layout

`lean_herdr/templates/worktree-files.toml` (neu):

    # Files a worker needs that git does not carry into its worktree (spec B): the
    # skill directories under .claude/skills/ are ignored, the config may carry
    # uncommitted changes. `lean-herdr dispatch --worktree` copies every file of the
    # role's list from the main checkout into the worktree -- only where the worktree
    # lacks it, never over an existing file -- and builds no worker when one is
    # missing at the source. Paths are relative to the repository root; a role
    # without a table gets nothing copied.

    [builder]
    files = [
      ".claude/skills/herdr/SKILL.md",
      ".claude/skills/lmd-brainstorm/SKILL.md",
      ".claude/skills/lmd-brainstorm/scripts/frame-template.html",
      ".claude/skills/lmd-brainstorm/scripts/helper.js",
      ".claude/skills/lmd-brainstorm/scripts/server.cjs",
      ".claude/skills/lmd-brainstorm/scripts/start-server.sh",
      ".claude/skills/lmd-brainstorm/scripts/stop-server.sh",
      ".claude/skills/lmd-dispatching-parallel-agents/SKILL.md",
      ".claude/skills/lmd-executing-plans/SKILL.md",
      ".claude/skills/lmd-finishing-a-development-branch/SKILL.md",
      ".claude/skills/lmd-subagent-driven-development/SKILL.md",
      ".claude/skills/lmd-test-driven-development/SKILL.md",
      ".claude/skills/lmd-writing-skills/SKILL.md",
      ".claude/skills/lmd-writing-skills/render-graphs.js",
      ".lean-ctx/lean-herdr/config.toml",
    ]

Danach drei weitere Tabellen `[reviewer]`, `[plan-writer]`, `[plan-reviewer]`, jede mit genau derselben `files`-Liste
(je eine Leerzeile zwischen den Tabellen).

`lean_herdr/workspace/templating.py`, `LAYOUT`: hinter dem Eintrag `"claude/plan-reviewer.json": …` die Zeile
`"worktree-files.toml": ".lean-ctx/lean-herdr/worktree-files.toml",`.

### Step 3 — `lean_herdr/adapters/worktree.py`

Imports `import tomllib`. Hinter `WT_TIMEOUT_S`:

    #: Per role, the files a worker needs from the main checkout that git does not carry into a
    #: worktree (spec B). `workspace init` writes it from templates/worktree-files.toml.
    WORKTREE_FILES = Path(".lean-ctx") / "lean-herdr" / "worktree-files.toml"

Hinter `class WorktrunkMissing`:

    class ProvisionError(RuntimeError):
        """The role's list is broken, or names a file the main checkout lacks or that lies outside it."""

Am Dateiende:

    def role_files(root: Path, role: str) -> list[str]:
        """The paths `worktree-files.toml` lists for `role` -- none without the file or the table.

        A file that is there but broken is an error, never an empty list: a worker would
        otherwise start without the skills the list exists for.
        """
        path = root / WORKTREE_FILES
        try:
            data = tomllib.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
            raise ProvisionError(f"worktree_files_unreadable: {path}: {exc}") from exc
        table = data.get(role)
        if table is None:
            return []
        files = table.get("files", []) if isinstance(table, dict) else None
        if not isinstance(files, list) or not all(isinstance(rel, str) for rel in files):
            raise ProvisionError(f"worktree_files_unreadable: {path}: [{role}].files is no list of paths")
        return files


    def provision(root: Path, worktree: Path, files: list[str]) -> list[str]:
        """Copy every listed file the worktree lacks out of the main checkout. Never overwrites.

        Every path is checked before anything is copied: one outside the repository, or one
        the main checkout lacks, raises and leaves the worktree untouched -- a worker never
        starts without its skill. Returns the paths it copied.
        """
        outside = [rel for rel in files if Path(rel).is_absolute() or ".." in Path(rel).parts]
        if outside:
            raise ProvisionError(f"worktree_file_outside: {', '.join(outside)}")
        missing = [rel for rel in files if not (root / rel).is_file()]
        if missing:
            raise ProvisionError(f"worktree_file_missing: {', '.join(missing)}")
        copied: list[str] = []
        for rel in files:
            target = worktree / rel
            if target.exists():
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(root / rel, target)
            copied.append(rel)
        return copied

### Step 4 — `lean_herdr/workers/dispatch.py`

Import: `from lean_herdr.adapters.worktree import ProvisionError, WorktrunkMissing, ensure_worktree, provision, role_files`.
In `dispatch()` den `try`-Block unter `if req.worktree:` ersetzen durch

        # Only a directory now: the pane lands in the run's workspace (spec A 1). What git does
        # not carry into it -- ignored skills, an uncommitted config -- comes from the main
        # checkout, before any pane exists (spec B).
        try:
            target_cwd = ensure_worktree(req.worktree, herdr=herdr, cwd=root)
            provision(root, target_cwd, role_files(root, req.role))
        except WorktrunkMissing:
            return _result(False, None, None, error="worktrunk_missing")
        except ProvisionError as exc:
            return _result(False, None, None, error=str(exc))

(der bisherige Kommentar `# Only a directory now: …` entfällt in dieser Form).

Run: `uv run pytest -q tests/test_worktree.py tests/test_dispatch.py` — Expected: PASS bis auf
`test_the_shipped_list_hands_every_worker_the_same_files` (liest die Kopie) — die folgt nach `@call copies()`.

@call copies()

Für diese Task: `written` = `.lean-ctx/lean-herdr/worktree-files.toml`, nichts sonst. Die neue Kopie ist eine neue Datei:
`git add --intent-to-add .lean-ctx/lean-herdr/worktree-files.toml lean_herdr/templates/worktree-files.toml` vor `@call bar`.

@call verify("lean_herdr/templates/worktree-files.toml lean_herdr/workspace/templating.py lean_herdr/adapters/worktree.py lean_herdr/workers/dispatch.py")
@call bar("lean_herdr/workspace/templating.py lean_herdr/adapters/worktree.py lean_herdr/workers/dispatch.py tests/test_worktree.py tests/test_dispatch.py")
@call commit("lean_herdr/templates/worktree-files.toml lean_herdr/workspace/templating.py lean_herdr/adapters/worktree.py lean_herdr/workers/dispatch.py .lean-ctx/lean-herdr/worktree-files.toml .lean-ctx/lean-herdr/templates.lock.json tests/test_worktree.py tests/test_dispatch.py", "feat(dispatch): copy each role's untracked files into its worktree")
@phase-end

@phase "task-6"
@call route(implement, panes, "lean_herdr/workers/dispatch.py lean_herdr/templates/roles/orchestrator.md .lean-ctx/lean-herdr/roles/orchestrator.md .lean-ctx/lean-herdr/templates.lock.json tests/test_dispatch.py tests/test_roles.py")
## Task 6: Plan-Panes schließen (Spec Abschnitt C)

**Files:** Modify `lean_herdr/workers/dispatch.py`, `lean_herdr/templates/roles/orchestrator.md`, `tests/test_dispatch.py`,
`tests/test_roles.py`. Über `@call copies()`: `.lean-ctx/lean-herdr/roles/orchestrator.md`,
`.lean-ctx/lean-herdr/templates.lock.json`.

**Interfaces — Produces:**
- `close_worktree(branch, *, herdr, root, raw, orders_dir=None, work: str | None = None)`; mit `work` nur die Rolle
  `role_for_work(work, raw)`; unbekannte Work → `SettingsError` → `config_error: no role for work '<work>'`.
- CLI: `lean-herdr dispatch close --worktree <branch> [--work <work>]`. `--work` bleibt für `order`, `answer`, `cancel`,
  `remember` ein Fehler.

**Bestehender Code:** `@symbol role_or_work`, `@symbol close_worktree`, `@read lean_herdr/workers/dispatch.py mode=lines:869-878`,
`@read lean_herdr/workers/dispatch.py mode=lines:945-946`, `@read lean_herdr/templates/roles/orchestrator.md mode=lines:212-245`,
`@symbol closing`.

### Step 1 — failing tests

`tests/test_dispatch.py` — hinter `test_close_takes_exact_names_never_a_suffix`:

    def test_close_with_a_work_closes_only_that_roles_pane(monkeypatch, tmp_path):
        """A plan step's pane goes, the branch's other workers stay (spec C)."""
        fake = run_layout(str(ROOT))
        writer = str(fake.split("w1:p2", "down", 0.5, "/repo.plan-shop", {}))
        builder = str(fake.split("w1:p3", "down", 0.5, "/repo.plan-shop", {}))
        herdr, _ = closing(
            monkeypatch, fake, {"plan-writer-plan-shop": writer, "builder-plan-shop": builder}
        )
        answer = close_worktree(
            "plan/shop", herdr=herdr, root=ROOT, raw={}, orders_dir=tmp_path, work="plan"
        )
        assert answer == {"ok": True, "closed": [{"agent": "plan-writer-plan-shop", "pane": writer}]}
        assert writer not in fake.panes and builder in fake.panes

hinter `test_main_routes_close_into_close_worktree`:

    def test_main_hands_close_its_work(monkeypatch, tmp_path, capsys):
        root = tmp_path / "repo"
        root.mkdir()
        seen: list[str | None] = []

        def spy(_branch, **kwargs):
            seen.append(kwargs.get("work"))
            return {"ok": True, "closed": []}

        monkeypatch.setattr("lean_herdr.workers.dispatch.close_worktree", spy)
        argv = ["close", "--worktree", "plan/shop", "--work", "plan-review"]
        assert _line(argv, root, monkeypatch, capsys) == {"ok": True, "closed": []}
        assert _line(["close", "--worktree", "plan/shop"], root, monkeypatch, capsys)["ok"] is True
        assert seen == ["plan-review", None]


    def test_close_with_an_unknown_work_is_a_config_error(monkeypatch, tmp_path, capsys):
        root = tmp_path / "repo"
        root.mkdir()
        argv = ["close", "--worktree", "plan/shop", "--work", "nope"]
        assert _line(argv, root, monkeypatch, capsys) == {
            "ok": False,
            "error": "config_error: no role for work 'nope'",
        }

`test_close_with_an_unknown_work_is_a_config_error` läuft gegen `Herdr()` ohne Stub: `close_worktree` wirft, bevor es
herdr fragt (Rollen zuerst). Wirft es dort nicht, ist die Reihenfolge in Step 2 falsch.

`tests/test_roles.py` — `test_orchestrator_knows_plan_mode`: die Tupel-Liste um
`"lean-herdr dispatch close --worktree plan/<slug> --work <work>"` ergänzen; am Dateiende:

    def test_orchestrator_closes_a_plan_steps_panes_once_the_step_ends():
        text = _text("orchestrator")
        for part in (
            "only for `work` `plan` or `plan-review`, once step c ends the step:",
            "Not after `error: input_required`, not after `prereview: reject`, not after a first `no_reply`",
            "The next plan step builds its worker anew (step a).",
            "`open_orders` from step d is no failure:",
        ):
            assert part in text, part

Run: `uv run pytest -q tests/test_dispatch.py tests/test_roles.py` — Expected: FAIL (`close_worktree` kennt `work` nicht;
`` `close` does not take --work``).

### Step 2 — `lean_herdr/workers/dispatch.py`

1. `role_or_work`: die erste `if`-Zeile samt `return` ersetzen durch

        if args.command in LOG_COMMANDS:
            # `close` alone reads --work: it narrows the panes to the role behind it (spec C).
            if args.work is None or args.command == "close":
                return None
            return f"`{args.command}` does not take --work"

   Docstring-Satz ergänzen: `` `close --work` names the role whose panes close. ``
2. `main`: `if args.work is not None:` (vor `args.command = role_for_work(...)`) ersetzen durch
   `if args.work is not None and args.command is None:`; den `close`-Zweig ersetzen durch

        result = close_worktree(
            args.worktree, herdr=Herdr(), root=root, raw=raw, work=args.work
        )

3. `close_worktree`: Parameter `work: str | None = None` hinter `orders_dir`; die Zeile `roles = …` ersetzen durch

        # With a work, the one role behind it -- a plan step's pane closes while the branch's
        # other workers keep running (spec C). Resolved before herdr is asked.
        roles = (
            {role_for_work(work, raw)}
            if work is not None
            else set(work_roles(raw).values()) | set(raw.get("roles") or {})
        )

   Docstring: `Raises only the SettingsError of a broken role table, which` → `Raises only the SettingsError of a broken
   role table or an unknown work, which`.
4. `build_parser`, `--work`-Hilfe: `"a kind of work; [routing] names its role -- with `close`, only that role's panes close"`.

### Step 3 — `lean_herdr/templates/roles/orchestrator.md`, Plan mode

1. In der Schleife hinter dem Block von Schritt `c` (Zeilen `c  lean-herdr dispatch --work <work> --await …` und
   `[--prereview]`), vor `    3  back to 1`:

               d  only for `work` `plan` or `plan-review`, once step c ends the step:
                    lean-herdr dispatch close --worktree plan/<slug> --work <work>

   (`d` in derselben Spalte wie `a`, `b`, `c`; die Befehlszeile in derselben Spalte wie deren Fortsetzungszeilen.)
2. In der Aufzählung darunter, hinter dem Punkt über `--prereview`, neuer Punkt:

        - Step d ends a plan step: `ok: true` without `prereview: reject`, or an answer you
          escalate on. Not after `error: input_required`, not after `prereview: reject`, not
          after a first `no_reply` — the same worker carries on. The next plan step builds its
          worker anew (step a). `open_orders` from step d is no failure: the panes stay for the
          human — name them in the escalation. Any other failed step d you escalate like a
          failed `lean-herdr dispatch close`.

Run: `uv run pytest -q tests/test_dispatch.py tests/test_roles.py` — Expected: PASS.

@call copies()

Für diese Task: `written` = `.lean-ctx/lean-herdr/roles/orchestrator.md`, nichts sonst.

@call verify("lean_herdr/workers/dispatch.py lean_herdr/templates/roles/orchestrator.md")
@call bar("lean_herdr/workers/dispatch.py tests/test_dispatch.py tests/test_roles.py")
@call commit("lean_herdr/workers/dispatch.py lean_herdr/templates/roles/orchestrator.md .lean-ctx/lean-herdr/roles/orchestrator.md .lean-ctx/lean-herdr/templates.lock.json tests/test_dispatch.py tests/test_roles.py", "feat(dispatch): close a plan step's panes by work once it ends")
@phase-end
