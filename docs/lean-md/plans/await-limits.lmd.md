@lean-md
consumer: ai
crp: compact

@var test_cmd default="uv run pytest" desc="project test runner command"
@var lint_cmd default="uv run ruff check" desc="project lint gate"
@import .lean-ctx/lean-md/herdr-recipes /

# The wait ends in the script — lean-herdr plan

Spec: `docs/specs/2026-12-30-warten-im-skript-design.md`

## Goal

Under Claude Code every order costs exactly one wait call. `lean-herdr dispatch --await` decides on its
own when the waiting ends: after `note_max_age_min` minutes without a new event in the order, or after
`max_wait_min` minutes in all. The orchestrator starts the call, is woken and reads the answer. The
90-second pieces of opencode stay as they are.

## Architecture

- `lean_herdr/settings.py`: `AwaitSettings` gets `max_wait_min`, `await_settings` its upper bound (task 1).
- `lean_herdr/workers/awaiting.py`: `_wait_end` (new) computes the end of the wait, the loop in
  `await_task` notices new events (task 1).
- `lean_herdr/workers/dispatch.py`: hands `--timeout-ms` on as given; `DEFAULT_TIMEOUT_MS` goes, and with
  it the text of the flag's help (task 1).
- `lean_herdr/templates/roles/orchestrator.md`: one complete waiting section per runtime (task 2).
- `lean_herdr/templates/config.toml`, its copy and `README.md` describe both limits (task 2).

After task 1 alone nothing changes for a running orchestrator: today's prompt passes `--timeout-ms` on
every wait call.

The code of both tasks ran in a throwaway clone of `c37bf4a`: `pytest`, `ruff` and `ty` were clean after
each task. The numbers of failing tests below come from there.

The phase `acceptance` belongs to the human, after the merge. No worker gets it.

@phase "constraints"
## Global Constraints

- With `--timeout-ms` everything stays as today: no check for silence, no `reason`.
- The bell, the dialog check, `agent_gone` and the pre-review do not change.
- Silence counts from the start of the call, on the monotonic clock; every new event starts it anew.
- `agent_error` still beats `no_reply` at both limits.
- `max_wait_min` takes whole numbers from 1 to 55, everything else is `config_error`.
- Not part of this: Bash for the orchestrator, a new way of waiting for opencode, changes to lean-ctx.
- Template, repository copy and lock entry of the role prompt change in one commit.
- Nobody runs `lean-herdr workspace up` or `lean-herdr mirror sync` by hand, nobody pushes, nobody uses
  `--force`.
- Nobody runs `lean-herdr workspace init` either: from a worktree it writes into the main checkout.
- No `lean_herdr/` file goes above 800 production LOC.
@phase-end

@phase "lanes"
## Lanes

@call lane(core, "")
@phase-end

@phase "task-1"
@call route(implement, core, "lean_herdr/settings.py lean_herdr/workers/awaiting.py lean_herdr/workers/dispatch.py tests/test_settings.py tests/test_dispatch.py tests/test_dispatch_await.py")
## Task 1: Two limits end the wait

**Files:** Modify the files of the route line.

**Interfaces — Produces:**
- `AwaitSettings(note_max_age_min: int = 12, max_wait_min: int = 55)` and `MAX_WAIT_LIMIT_MIN = 55`
- `AwaitRequest.timeout_ms: int | None = None`; None means the two limits of `[await]` hold
- `_wait_end(started: float, quiet_since: float, timeout_ms: int | None, cfg: AwaitSettings) -> tuple[float, dict[str, str]]`
- `no_reply` without `--timeout-ms` carries `reason`: `silent` or `max_wait`

Do not run `lean-herdr workspace up`, `lean-herdr workspace init` or `lean-herdr mirror sync`, do not
push, do not use `--force`.

Blocks marked "diff" show `-` lines to replace, `+` lines to write and unmarked lines as context.
A `~~` line only says where the next change sits; neither it nor the first column goes into the file.
Edit with `ctx_read mode=anchored` and `ctx_patch`.

### Step 1 — failing tests

`tests/test_settings.py`, diff:

    ~~ line 1014 before this task

     def test_await_defaults_without_the_table():
    -    assert await_settings({}) == AwaitSettings(note_max_age_min=10)
    +    assert await_settings({}) == AwaitSettings(note_max_age_min=12, max_wait_min=55)


    -def test_await_reads_its_key():
    -    data = {"await": {"note_max_age_min": 5}}
    -    assert await_settings(data) == AwaitSettings(note_max_age_min=5)
    +def test_await_reads_its_keys():
    +    data = {"await": {"note_max_age_min": 5, "max_wait_min": 30}}
    +    assert await_settings(data) == AwaitSettings(note_max_age_min=5, max_wait_min=30)
    +
    +
    +@pytest.mark.parametrize("minutes", [1, 55])
    +def test_max_wait_min_takes_both_ends_of_its_range(minutes):
    +    assert await_settings({"await": {"max_wait_min": minutes}}).max_wait_min == minutes


    ~~ line 1039 before this task
             (
                 {"cycles": 3},
    -            "await: unknown keys ['cycles']; allowed: ['note_max_age_min']",
    +            "await: unknown keys ['cycles']; allowed: ['max_wait_min', 'note_max_age_min']",
             ),
    +        ({"max_wait_min": 0}, "await.max_wait_min: 0 is not a whole number >= 1"),
    +        ({"max_wait_min": 56}, "await.max_wait_min: 56 is above 55"),
    +        ({"max_wait_min": "55"}, "await.max_wait_min: '55' is not a whole number >= 1"),
    +        ({"max_wait_min": 5.5}, "await.max_wait_min: 5.5 is not a whole number >= 1"),
         ],
     )

`tests/test_dispatch.py`, diff:

    ~~ line 2348 before this task


    -def test_a_broken_await_table_is_a_config_error(monkeypatch, tmp_path, capsys):
    +@pytest.mark.parametrize(
    +    ("line", "error"),
    +    [
    +        ("note_max_age_min = 0", "await.note_max_age_min: 0 is not a whole number >= 1"),
    +        ("max_wait_min = 56", "await.max_wait_min: 56 is above 55"),
    +    ],
    +)
    +def test_a_broken_await_table_is_a_config_error(line, error, monkeypatch, tmp_path, capsys):
         root = tmp_path / "repo"
         (root / SETTINGS_PATH).parent.mkdir(parents=True)
    -    (root / SETTINGS_PATH).write_text("[await]\nnote_max_age_min = 0\n", encoding="utf-8")
    +    (root / SETTINGS_PATH).write_text(f"[await]\n{line}\n", encoding="utf-8")
         argv = ["builder", "--kind", "claude", "--await", "--task-id", "o-1"]
         assert _line(argv, root, monkeypatch, capsys) == {
             "ok": False,
    -        "error": "config_error: await.note_max_age_min: 0 is not a whole number >= 1",
    +        "error": f"config_error: {error}",
         }


`tests/test_dispatch_await.py`, diff (the last block goes to the end of the file):

    ~~ line 15 before this task
     from lean_herdr.orders.orders import fold, message_from
     from lean_herdr.providers import store
    +from lean_herdr.settings import AwaitSettings
     from lean_herdr.workers.awaiting import AwaitRequest, await_task, verdict
     from lean_herdr.workers.dispatch import (
    -    DEFAULT_TIMEOUT_MS,
         ORCHESTRATOR_AGENT,
         OrderRequest,
    ~~ line 684 before this task


    -def test_await_without_timeout_ms_still_gets_the_default(monkeypatch, capsys):
    -    """`--timeout-ms` defaults to None in the parser so that a build-mode use
    -    can be told from an omission -- main() must fill the real value back in,
    -    or every wait would run with `timeout_ms=None`.
    -    """
    +@pytest.mark.parametrize(("flags", "expected"), [((), None), (("--timeout-ms", "90000"), 90_000)])
    +def test_main_hands_timeout_ms_on_only_when_it_is_given(flags, expected, monkeypatch, capsys):
    +    """None is a value of its own: it leaves the end of the wait to the limits of `[await]`."""
         seen: list[AwaitRequest] = []

    ~~ line 698 before this task
         monkeypatch.setattr("lean_herdr.workers.awaiting.await_task", spy)

    -    main(["builder", "--kind", "claude", "--await", "--task-id", TASK_ID])
    +    main(["builder", "--kind", "claude", "--await", "--task-id", TASK_ID, *flags])
         capsys.readouterr()

    -    assert seen[0].timeout_ms == DEFAULT_TIMEOUT_MS
    +    assert seen[0].timeout_ms == expected


    ~~ line 1446 before this task


    -def noted_wait(herdr, tmp_path, *, notes=(), complete_at=None, timeout_ms=600_000, **rest):
    +def noted_wait(
    +    herdr, tmp_path, *, notes=(), complete_at=None, timeout_ms=600_000, old_note=None, **rest
    +):
         """A started order, waited for on clocks the test moves itself.

         One round per minute. `notes` are seconds after the start: each note is written
         once the clock reaches it, the worker's `completed` once `complete_at` is reached.
    +    `old_note` is a note already in the log when the call starts, that many seconds old.
         """
    +    begun = 0 if old_note is None else -old_note
         kind, actor, payload = created()
    -    append(TASK_ID, kind, actor, payload, orders=tmp_path, at=stamp(0))
    -    append(TASK_ID, "working", WORKER, {}, orders=tmp_path, at=stamp(0))
    +    append(TASK_ID, kind, actor, payload, orders=tmp_path, at=stamp(begun))
    +    append(TASK_ID, "working", WORKER, {}, orders=tmp_path, at=stamp(begun))
    +    if old_note is not None:
    +        append(TASK_ID, "note", WORKER, {"message": "old"}, orders=tmp_path, at=stamp(begun))
         clock = Clock()
         pending = sorted(notes)
    ~~ line 1522 before this task
         assert result["error"] == "no_reply"
         assert not proc.called_with("agent", "prompt"), proc.flat()
    +
    +
    +# -- the two limits of `[await]`, without `--timeout-ms` ----------------------------------
    +
    +
    +def test_silence_ends_the_wait_after_note_max_age_min(herdr, tmp_path):
    +    result, clock = noted_wait(herdr, tmp_path, timeout_ms=None)
    +    assert clock.t == 12 * 60
    +    assert (result["ok"], result["error"]) == (False, "no_reply")
    +    assert result["reason"] == "silent"
    +    assert result["last_note_age_min"] is None
    +
    +
    +def test_a_note_just_before_the_limit_starts_the_silence_anew(herdr, tmp_path):
    +    result, clock = noted_wait(herdr, tmp_path, notes=(11 * 60,), timeout_ms=None)
    +    assert clock.t == (11 + 12) * 60
    +    assert result["reason"] == "silent"
    +    assert result["last_note_age_min"] == 12
    +
    +
    +def test_any_new_event_starts_the_silence_anew(herdr, tmp_path):
    +    """Not only a note: an order its worker takes up late is no silent order."""
    +    log(tmp_path, created())
    +    clock = Clock()
    +
    +    def sleep(seconds):
    +        clock.sleep(seconds)
    +        if clock.t == 11 * 60:
    +            log(tmp_path, ("working", WORKER, {}))
    +
    +    result = await_task(
    +        AwaitRequest(role="builder", kind="claude", task_id=TASK_ID),
    +        herdr=herdr[0],
    +        root=ROOT,
    +        orders_dir=tmp_path,
    +        interval_s=60.0,
    +        sleep=sleep,
    +        now=clock.now,
    +    )
    +    assert clock.t == (11 + 12) * 60
    +    assert (result["state"], result["reason"]) == ("working", "silent")
    +
    +
    +def test_regular_notes_end_at_max_wait_min(herdr, tmp_path):
    +    notes = range(600, 3600, 600)
    +    result, clock = noted_wait(herdr, tmp_path, notes=notes, timeout_ms=None)
    +    assert clock.t == 55 * 60
    +    assert result["error"] == "no_reply"
    +    assert result["reason"] == "max_wait"
    +    assert result["last_note_age_min"] == 5
    +
    +
    +def test_a_note_from_before_the_call_does_not_end_it_at_once(herdr, tmp_path):
    +    """The silence counts from the start of the call, so a repeated call waits in full."""
    +    result, clock = noted_wait(herdr, tmp_path, old_note=3600, timeout_ms=None)
    +    assert clock.t == 12 * 60
    +    assert result["reason"] == "silent"
    +    assert result["last_note_age_min"] == 72
    +
    +
    +def test_the_limits_come_from_the_await_table(herdr, tmp_path):
    +    cfg = AwaitSettings(note_max_age_min=30, max_wait_min=20)
    +    result, clock = noted_wait(herdr, tmp_path, timeout_ms=None, await_cfg=cfg)
    +    assert clock.t == 20 * 60
    +    assert result["reason"] == "max_wait"
    +
    +
    +@pytest.mark.parametrize("old_note", [None, 3600])
    +def test_with_timeout_ms_silence_does_not_end_the_wait(old_note, herdr, tmp_path):
    +    result, clock = noted_wait(herdr, tmp_path, old_note=old_note, timeout_ms=1_200_000)
    +    assert clock.t == 20 * 60
    +    assert result["error"] == "no_reply"
    +    assert "reason" not in result
    +
    +
    +@pytest.mark.parametrize(("notes", "ends_at"), [((), 12 * 60), (range(600, 3600, 600), 55 * 60)])
    +def test_a_session_error_beats_no_reply_at_both_limits(
    +    notes, ends_at, herdr, tmp_path, monkeypatch
    +):
    +    monkeypatch.setattr(opencode_module, "last_error", lambda *_a, **_kw: "APIError: 401")
    +    result, clock = noted_wait(herdr, tmp_path, notes=notes, timeout_ms=None)
    +    assert clock.t == ends_at
    +    assert result["error"] == "agent_error: APIError: 401"
    +    assert "last_note_age_min" in result
    +    assert "reason" not in result

Run: `uv run pytest -q tests/test_settings.py tests/test_dispatch.py tests/test_dispatch_await.py` —
Expected: FAIL, 19 failed. The ones in `test_dispatch_await.py` that wait end in `TypeError`: `timeout_ms`
is None. `test_with_timeout_ms_silence_does_not_end_the_wait` passes already and must keep passing.

### Step 2 — the setting

`lean_herdr/settings.py`, diff:

    ~~ line 794 before this task
     @dataclass(frozen=True)
     class AwaitSettings:
    -    """`[await]` -- how long a worker's progress note keeps `dispatch --await` waiting (spec A).
    +    """`[await]` -- when `dispatch --await` without `--timeout-ms` stops waiting.

    -    `note_max_age_min`: minutes after which a progress note counts as old.
    +    `note_max_age_min`: minutes without a new event in the order, a progress note included.
    +    Above the 10 minutes a worker may take between two notes, so a late one does not escalate.
    +    `max_wait_min`: minutes one call waits at most, however fresh the notes are.
         """

    -    note_max_age_min: int = 10
    +    note_max_age_min: int = 12
    +    max_wait_min: int = 55


     AWAIT_ALLOWED = frozenset(f.name for f in fields(AwaitSettings))

    +#: `ctx_shell` ends a background command after 60 minutes, and a pre-review may still run
    +#: once the wait is over.
    +MAX_WAIT_LIMIT_MIN = 55
    +

     def await_settings(data: dict[str, Any] | None = None) -> AwaitSettings:
    ~~ line 809 before this task

         Same strictness as workspace_settings(): an unknown key, a value that is no whole
    -    number of at least 1 -- a bool included -- is a SettingsError.
    +    number of at least 1 -- a bool included -- or a `max_wait_min` above
    +    MAX_WAIT_LIMIT_MIN is a SettingsError.
         """
         table = _check_root({} if data is None else data)
    ~~ line 823 before this task
             if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                 raise SettingsError(f"await.{key}: {value!r} is not a whole number >= 1")
    +        if key == "max_wait_min" and value > MAX_WAIT_LIMIT_MIN:
    +            raise SettingsError(f"await.{key}: {value!r} is above {MAX_WAIT_LIMIT_MIN}")
         return AwaitSettings(**block)


### Step 3 — the flag

`lean_herdr/workers/dispatch.py`, diff:

    ~~ line 108 before this task
     ROLE_ENV = "LEAN_HERDR_ROLE"

    -#: How long `--await` waits without the flag. One value for the parser AND
    -#: for AwaitRequest -- two copies would drift apart unnoticed.
    -DEFAULT_TIMEOUT_MS = 300_000
    -
     #: Words the positional slot takes INSTEAD of a role: no worker, no kind, no model. The
     #: first four write into the log; `close` closes the panes of a branch (spec A 3.3).
    ~~ line 576 before this task
         )
         p.add_argument("--profile", default=None, help="overrides the role's default profile")
    -    # `default=None`, not the number: only that tells a `--timeout-ms` given
    -    # in build mode from one left out. main() fills the value in.
    +    # `default=None`: only that tells a `--timeout-ms` given in build mode from one
    +    # left out, and under `--await` a fixed length from the two limits of `[await]`.
         p.add_argument(
             "--timeout-ms",
             type=int,
             default=None,
    -        help=f"only with --await (default {DEFAULT_TIMEOUT_MS})",
    +        help=(
    +            "only with --await: wait at most this long; without it the wait ends after "
    +            "[await].note_max_age_min minutes without a new event in the order, or after "
    +            "[await].max_wait_min minutes in all"
    +        ),
         )
         p.add_argument("--to", default=None, help="required with `order`: the worker's agent name")
    ~~ line 991 before this task
                             task_id=args.task_id,
                             worktree=args.worktree,
    -                        timeout_ms=args.timeout_ms or DEFAULT_TIMEOUT_MS,
    +                        timeout_ms=args.timeout_ms,
                             prereview=args.prereview,
                         ),

### Step 4 — the wait

`lean_herdr/workers/awaiting.py`, diff:

    ~~ line 26 before this task
     from lean_herdr.orders.orders import NOTE_KIND, Order, fold, last_note_at, message_from
     from lean_herdr.settings import AwaitSettings, LlmSettings, RoleSettings
    -from lean_herdr.workers.dispatch import DEFAULT_TIMEOUT_MS, agent_name, raw_agent_list
    +from lean_herdr.workers.dispatch import agent_name, raw_agent_list

     #: The wait mode asks the file, not the CLI: no process start per round.
    ~~ line 61 before this task
         task_id: str
         worktree: str | None = None
    -    timeout_ms: int = DEFAULT_TIMEOUT_MS
    +    #: A fixed length for this call. None: the two limits of `[await]` end it.
    +    timeout_ms: int | None = None
         #: Run the cheap pre-review over the branch diff once the order is
         #: `completed`. Never a gate: only `reject` changes anything, and
    ~~ line 158 before this task


    +def _wait_end(
    +    started: float, quiet_since: float, timeout_ms: int | None, cfg: AwaitSettings
    +) -> tuple[float, dict[str, str]]:
    +    """When this wait ends on the monotonic clock, and what `no_reply` says about it.
    +
    +    With `timeout_ms` the length is fixed and no `reason` is given. Without it the earlier of
    +    two limits counts: silence in the order, or the longest wait of one call.
    +    """
    +    if timeout_ms is not None:
    +        return started + timeout_ms / 1000.0, {}
    +    silent = quiet_since + cfg.note_max_age_min * 60.0
    +    longest = started + cfg.max_wait_min * 60.0
    +    if silent <= longest:
    +        return silent, {"reason": "silent"}
    +    return longest, {"reason": "max_wait"}
    +
    +
     def await_task(
         req: AwaitRequest,
    ~~ line 201 before this task
         `agent_gone` -- `detail` carries its session's error when there is one.

    -    A run-out wait ends at once with `no_reply`, a fresh progress note or not. `no_reply`
    -    and `agent_error` carry `last_note_age_min`, None when the worker wrote none.
    +    With `req.timeout_ms` a run-out wait ends at once with `no_reply`, a fresh progress note
    +    or not. Without it the wait ends after `note_max_age_min` without a new event in the
    +    order, or after `max_wait_min` in all, and `no_reply` names which one as `reason`. The
    +    silence counts from the start of this call, on the monotonic clock: neither a suspended
    +    machine nor a note from before the call ends it early. `no_reply` and `agent_error`
    +    carry `last_note_age_min`, None when the worker wrote none.
         """
         derived = agent_name(req.role, req.worktree, settings=settings)
    ~~ line 216 before this task
             except OrderLogError as exc:
                 return (result := order_result(False, req.task_id, error=str(exc)))
    -        deadline = now() + req.timeout_ms / 1000.0
    +        limits = await_cfg if await_cfg is not None else AwaitSettings()
    +        started = quiet_since = now()
    +        #: Events seen so far; None before the first round, whose events all predate the call.
    +        known: int | None = None
             has_rung, captured, rang_at, missing = False, False, 0.0, 0
             #: The worker's entry from the last answered round that listed it: the listing
    ~~ line 328 before this task
                     # The order's session, from the pane's server, once it runs -- only reads.
                     captured = opencode.capture_session(herdr, name) is not None
    -            if now() >= deadline:
    +            moment = now()
    +            if known is not None and len(events) != known:
    +                quiet_since = moment
    +            known = len(events)
    +            ends_at, reason = _wait_end(started, quiet_since, req.timeout_ms, limits)
    +            if moment >= ends_at:
                     break
                 sleep(interval_s)
    ~~ line 346 before this task
                     )
                 )
    -        return (result := order_result(False, req.task_id, state=state, error="no_reply", **note))
    +        return (
    +            result := order_result(
    +                False, req.task_id, state=state, error="no_reply", **note, **reason
    +            )
    +        )
         finally:
             # Every exit, opencode's only: the order's session -- from the start, or captured in a

Call `now()` once before the loop and once per round, not more often: several tests hand in a clock with
exactly that many values.

Run: `uv run pytest -q tests/test_settings.py tests/test_dispatch.py tests/test_dispatch_await.py` —
Expected: PASS.

@call verify(lean_herdr/settings.py lean_herdr/workers/awaiting.py lean_herdr/workers/dispatch.py tests/test_settings.py tests/test_dispatch.py tests/test_dispatch_await.py)
@call gate(lean_herdr/settings.py lean_herdr/workers/awaiting.py lean_herdr/workers/dispatch.py tests/test_settings.py tests/test_dispatch.py tests/test_dispatch_await.py)
4. Run: `uv run ruff format --check` — Expected: clean.
5. Run: `uv run ty check` — Expected: `All checks passed!`
@call commit("lean_herdr/settings.py lean_herdr/workers/awaiting.py lean_herdr/workers/dispatch.py tests/test_settings.py tests/test_dispatch.py tests/test_dispatch_await.py", "feat(await): end the wait on silence or max_wait_min")
@phase-end

@phase "task-2"
@call route(implement, core, "lean_herdr/templates/roles/orchestrator.md .lean-ctx/lean-herdr/roles/orchestrator.md .lean-ctx/lean-herdr/templates.lock.json lean_herdr/templates/config.toml .lean-ctx/lean-herdr/config.toml README.md tests/test_orchestrator_role.py tests/test_roles.py tests/test_settings.py")
## Task 2: One waiting section per runtime, and the docs

**Files:** Modify the files of the route line. The copy of the role prompt and the lock follow by command.

**Consumes:** `AwaitSettings`, `AWAIT_ALLOWED` and `await_settings` from `lean_herdr/settings.py`; the
`reason` of `no_reply` from task 1.

Do not run `lean-herdr workspace up`, `lean-herdr workspace init` or `lean-herdr mirror sync`, do not
push, do not use `--force`. `workspace init` would write into the main checkout, although a comment in
`tests/test_templates.py` recommends it.

Blocks marked "diff" show `-` lines to replace, `+` lines to write and unmarked lines as context.
A `~~` line only says where the next change sits; neither it nor the first column goes into the file.
Edit with `ctx_read mode=anchored` and `ctx_patch`.

### Step 1 — failing tests

`tests/test_orchestrator_role.py`, diff:

    ~~ line 38 before this task


    +CLAUDE, OPENCODE = "#### Waiting under Claude Code", "#### Waiting under opencode"
    +
    +
    +def _waiting(path: Path) -> tuple[str, str]:
    +    """The Claude Code section and the opencode section of step 3, whitespace collapsed."""
    +    step = path.read_text(encoding="utf-8").split("\n## Model and runtime", 1)[0]
    +    claude, opencode = step.split(CLAUDE, 1)[1].split(OPENCODE, 1)
    +    return " ".join(claude.split()), " ".join(opencode.split())
    +
    +
     def test_roles_limit_the_waits_themselves():
         for path in ROLES:
    ~~ line 64 before this task
                 "last `dispatch answer` to it: the next note may take 10 minutes."
             ) in text
    -        assert "Then step 3 again, and its 7 wait calls count anew." in text
    +        assert "under opencode its 7 wait calls count anew." in text
             assert "it is `null` and" not in text, "a stale note must not end the wait either"
             assert "After the 40th, escalate with `no_reply`." in text
    -        assert "a `no_reply` that ends the waiting" in text
    +        assert "Only a `no_reply` that ends the waiting by this rule counts" in text
             assert "Each wait call costs you one model step." in text
             for old in ("second `no_reply`", "first `no_reply`", "however long the work takes"):
    ~~ line 81 before this task


    -def test_roles_wait_in_the_background_under_claude_code_alone():
    +def test_roles_wait_once_per_order_under_claude_code():
    +    for path in ROLES:
    +        claude, _ = _waiting(path)
    +        for part in (
    +            "One wait call per order, without `--timeout-ms`.",
    +            "`run_in_background=true` and `raw=true` on `ctx_shell`, then end your turn.",
    +            "`ctx_expand` with that `id` gives you the answer.",
    +            "Every `no_reply` is the end of the waiting: escalate with its `reason` and",
    +            "`note_max_age_min` minutes (`[await]` in the config, 12 unless set)",
    +            "`max_wait_min` minutes (55 unless set)",
    +            "After your `dispatch answer` to a question, start one new wait call the same way.",
    +        ):
    +            assert part in claude, part
    +        for foreign in ("90000", "600000", "fewer than", "at most", "Count your calls"):
    +            assert foreign not in claude, foreign
    +
    +
    +def test_roles_wait_in_pieces_under_opencode():
    +    for path in ROLES:
    +        _, opencode = _waiting(path)
    +        for part in (
    +            "pass every wait call `--timeout-ms 90000`",
    +            "`note_max_age_min` (`[await]` in the config, 12 unless set)",
    +            "fewer than 7 wait calls",
    +            "at most 40 wait calls per order",
    +        ):
    +            assert part in opencode, part
    +        for foreign in ("run_in_background", "max_wait", "silent", "Claude Code"):
    +            assert foreign not in opencode, foreign
    +
    +
    +def test_roles_carry_no_substitute_counts():
         for path in ROLES:
             text = " ".join(path.read_text(encoding="utf-8").split())
    -        assert "Under Claude Code pass every wait call `--timeout-ms 600000`" in text
    -        assert "`run_in_background=true` on `ctx_shell`, then end your turn" in text
    -        assert "fewer than 2 wait calls instead of 7, at most 6 instead of 40" in text
    -        assert "pass every wait call `--timeout-ms 90000`" in text, "opencode keeps its pieces"
    +        assert "--timeout-ms 600000" not in text
    +        assert "instead of 7" not in text
    +
    +
    +def test_roles_escalate_with_the_reason_of_a_no_reply():
    +    for path in ROLES:
    +        text = path.read_text(encoding="utf-8")
    +        assert "Reason of a no_reply: <silent | max_wait>" in text



`tests/test_roles.py`, diff:

    ~~ line 147 before this task


    -def test_orchestrator_gives_every_wait_a_shell_timeout():
    -    """Every wait stays under the foreground limit of the shell tool (spec C 4)."""
    +def test_orchestrator_waits_through_ctx_shell():
    +    """An opencode piece stays under the foreground limit of the shell tool (spec C 4)."""
         text = " ".join(_text("orchestrator").split())
         for part in (
    -        "through `ctx_shell`, and pass every wait call `--timeout-ms 90000`",
    +        "Run every shell command, this wait included, through `ctx_shell`.",
    +        "pass every wait call `--timeout-ms 90000`",
             (
                 "A repeated wait rings nobody once the worker has started the order, "
    -            "unless the newest event is your answer to its question,"
    -        ),
    -        (
    -            "only a `no_reply` that ends the waiting by the rule above "
    -            "counts for the escalation below."
    +            "unless the newest event is your answer to its question."
             ),
    +        ("Only a `no_reply` that ends the waiting by this rule counts for the escalation below."),
         ):
             assert part in text, part

`tests/test_settings.py`, diff:

    ~~ line 1 before this task
     import re
     import subprocess
    +import tomllib
     from pathlib import Path

    ~~ line 6 before this task

     from lean_herdr.settings import (
    +    AWAIT_ALLOWED,
         KINDS,
         ROOT_KEYS,
    ~~ line 25 before this task
         workspace_settings,
     )
    +from lean_herdr.workspace.templating import TEMPLATES


    ~~ line 1027 before this task


    +def test_the_template_shows_the_await_defaults():
    +    text = (TEMPLATES / "config.toml").read_text(encoding="utf-8")
    +    block = text.split("# [await]\n", 1)[1].split("\n\n", 1)[0]
    +    shown = tomllib.loads("[await]\n" + "\n".join(x.removeprefix("# ") for x in block.splitlines()))
    +    assert await_settings(shown) == AwaitSettings()
    +    assert set(shown["await"]) == AWAIT_ALLOWED
    +
    +
     def test_await_rejects_max_cycles():
         with pytest.raises(SettingsError, match="unknown keys"):

Run: `uv run pytest -q tests/test_orchestrator_role.py tests/test_roles.py tests/test_settings.py` —
Expected: FAIL, 7 failed.

### Step 2 — the role prompt

`lean_herdr/templates/roles/orchestrator.md`: replace everything from the heading `### 3. Let it wait` up
to, not including, the heading `## Model and runtime — not your choice` by:

    ### 3. Let it wait

        lean-herdr dispatch --work <work> --await --task-id o-… [--worktree <branch>]

    The same `--work` as in step 1: that is how this call finds the worker it
    rings. It rings the worker and then waits inside the script, not inside you.
    A repeated wait rings nobody once the worker has started the order, unless
    the newest event is your answer to its question.
    Each wait call costs you one model step.

    A worker writes a progress note at least every 10 minutes of long work. A
    `no_reply` carries `last_note_age_min`: the age of the worker's newest note in
    minutes, `null` when it wrote none. Your escalation names it.

    Run every shell command, this wait included, through `ctx_shell`.

    Pass `raw=true` to `ctx_shell` on every `lean-herdr` call. Without it the tool may cut the JSON
    line down to field names without values, and `ok` and `state` are lost. If an answer still
    arrives cut, look for it in the archive first; do not repeat a `--prereview` call only to read
    its answer: that runs the pre-review again.

    Read archived results with `ctx_call` and `name=ctx_expand` (with `id`, `search`
    or `head`). `ctx_expand` is not a direct tool; never read archives with `cat` or `grep`.

    How you wait depends on your runtime. Follow the section of your own and ignore the other.

    #### Waiting under Claude Code

    One wait call per order, without `--timeout-ms`. The script decides when the waiting ends, you do not.

    1. Start the call with `run_in_background=true` and `raw=true` on `ctx_shell`, then end your turn.
       Do not ask for the job's status in between. Every other call stays in the foreground.
    2. A notification with an `archiveId` wakes you when the call ends. `ctx_expand` with that `id`
       gives you the answer.
    3. Every `no_reply` is the end of the waiting: escalate with its `reason` and `last_note_age_min`.
       `silent`: no new event came into the order for `note_max_age_min` minutes (`[await]` in the
       config, 12 unless set). `max_wait`: the call reached `max_wait_min` minutes (55 unless set).

    After your `dispatch answer` to a question, start one new wait call the same way.

    #### Waiting under opencode

    Wait in pieces: pass every wait call `--timeout-ms 90000`. That stays under the foreground limit of
    the tool. One call lasts at most that long; it never extends itself, and each piece that runs out
    answers `no_reply`.

    While the answer is `no_reply`, repeat `dispatch --await` with the same task id as long as
    one of these holds:

    - `last_note_age_min` is below `note_max_age_min` (`[await]` in the config, 12 unless set);
    - you have made fewer than 7 wait calls since you created the order, or since your last
      `dispatch answer` to it: the next note may take 10 minutes.

    Otherwise the waiting has ended: escalate. Count your calls: at most 40 wait calls per
    order, however fresh the notes are. After the 40th, escalate with `no_reply`. Only a `no_reply`
    that ends the waiting by this rule counts for the escalation below.


In the same file, under `### When the worker asks back`, replace the paragraph that starts with
"Then step 3 again" by:

    Then step 3 again, as your runtime's section says; under opencode its 7 wait
    calls count anew. That is the only place where the loop comes back to you —
    with a concrete cause, so it is not polling.

Under `## Plan mode`, replace the whole bullet that starts with "Step d ends a plan step" by:

    - Step d ends a plan step: `ok: true` without `prereview: reject`, or an answer you
      escalate on. Not after `error: input_required`, not after `prereview: reject`, not
      after a `no_reply` you wait again on (opencode only) — the same worker carries on. The
      next plan step builds its worker anew (step a). `open_orders` from step d is no failure: the
      panes stay for the human — name them in the escalation. Any other failed step d you escalate
      like a failed `lean-herdr dispatch close`.

Under `## Escalation`, in the block that starts with `ESCALATION <task_id>`, insert between the lines
`Last state:` and `Last note:`, indented like them:

    Reason of a no_reply: <silent | max_wait>, only when the answer carries one

### Step 3 — copy and lock of the role prompt

Create `.lean-ctx/lean-herdr/.tmp-refresh.py` with exactly this content (git ignores it; overwrite one
that exists):

    import sys
    from pathlib import Path

    from lean_herdr.workspace.templating import (
        LAYOUT,
        digest,
        read_lock,
        render,
        resolve_values,
        write_lock,
    )

    root, name = Path.cwd(), sys.argv[1]
    lock = read_lock(root)
    body = render(name, resolve_values(lock["values"]))
    (root / LAYOUT[name]).write_bytes(body)
    lock["files"][LAYOUT[name]] = digest(body)
    write_lock(root, values=lock["values"], files=lock["files"])
    print("refreshed", LAYOUT[name])

Run in this worktree's root: `uv run python .lean-ctx/lean-herdr/.tmp-refresh.py roles/orchestrator.md` —
Expected: `refreshed .lean-ctx/lean-herdr/roles/orchestrator.md`. In `templates.lock.json` only the line
of this file changes.

### Step 4 — config template and its copy

`lean_herdr/templates/config.toml`, diff:

    ~~ line 103 before this task
     # label = "{repo}"     # herdr workspace label; {repo} = directory name, optional

    -# [await] decides how long `lean-herdr dispatch --await` keeps waiting for a
    -# worker that writes progress notes (`lean-herdr report note`). When the wait
    -# runs out, the answer is `no_reply`; note_max_age_min only sets when a note
    -# counts as old.
    +# [await] decides when `lean-herdr dispatch --await` without `--timeout-ms`
    +# stops waiting; the limit reached first ends it. The answer is then `no_reply`
    +# with `reason`: `silent` or `max_wait`. Every new event in the order starts the
    +# silence anew, a progress note (`lean-herdr report note`) included. With
    +# `--timeout-ms` the call lasts at most that long and neither limit applies; an
    +# orchestrator under opencode waits that way and compares note_max_age_min itself.

     # [await]
    -# note_max_age_min = 10        # minutes; an older note buys nothing
    +# note_max_age_min = 12        # minutes without a new event; workers write a note every 10
    +# max_wait_min = 55            # minutes one call waits at most; 1 to 55

     # [models] lets `lean-herdr workspace up` keep [llm].model current from

Make the same change by hand in `.lean-ctx/lean-herdr/config.toml`, whose `[await]` block has the same
text at line 76. Do not run the script for `config.toml`: the operator edits that copy, and the script
would overwrite the edits. Its lock entry stays as it is; it was older than the template before.

### Step 5 — README

`README.md`, diff:

    ~~ line 233 before this task
     was nothing to bind -- a claude worker, or no session file. A second wait on an order its worker
     already started rings nobody, unless the newest event is the orchestrator's `dispatch answer`: the
    -bell would queue a second turn behind the running one. Split a long wait into pieces this way when
    -the shell tool caps its timeout.
    +bell would queue a second turn behind the running one.
    +
    +A wait call ends itself. Without `--timeout-ms` two limits hold, and the one reached first answers
    +`no_reply` with a `reason`:
    +
    +| `reason` | Limit | `[await]` in `config.toml` | Default |
    +|---|---|---|---|
    +| `silent` | minutes without a new event in the order, counted from the start of the call | `note_max_age_min` | 12 |
    +| `max_wait` | minutes the call lasts at most, 1 to 55 | `max_wait_min` | 55 |
    +
    +Every new event starts the silence anew, a progress note (`lean-herdr report note`) included. One such
    +call in the background covers an order under Claude Code. With `--timeout-ms` the call lasts at most
    +that long, neither limit applies and the answer carries no `reason`: split a long wait into pieces
    +this way when the shell tool caps its timeout, as the orchestrator does under opencode.

     A task's commit message reaches the commit through `.lean-ctx/lean-herdr/.tmp-commit-hint`: the
    ~~ line 260 before this task
     `lean-herdr llm prereview --base <sha>`, and `--plan` for the plan prompt.

    -`--timeout-ms` does not cover the pre-review. The judgement runs only where
    -the wait ended in `completed` -- a run that hits the timeout never reaches it
    --- and it then carries timeouts of its own: 30 seconds for `wt step diff`, 60
    -for the judgement. So a `completed` answer can take up to 90 seconds longer
    -than `--timeout-ms` alone suggests, and a timed-out one exactly as long as
    -before.
    +Neither `--timeout-ms` nor `max_wait_min` covers the pre-review. The judgement
    +runs only where the wait ended in `completed` -- a run that hits its limit never
    +reaches it -- and it then carries timeouts of its own: 30 seconds for
    +`wt step diff`, 60 for the judgement. So a `completed` answer can take up to 90
    +seconds longer than the limit alone suggests, and a timed-out one exactly as
    +long as before. That is why `max_wait_min` stops at 55: `ctx_shell` ends a
    +background command after 60 minutes.

     The judge may run on a model of its own. The two jobs are not the same one:

Run: `uv run pytest -q tests/test_orchestrator_role.py tests/test_roles.py tests/test_settings.py tests/test_templates.py tests/test_role_prohibitions.py` —
Expected: PASS.

@call verify(lean_herdr/templates/roles/orchestrator.md .lean-ctx/lean-herdr/roles/orchestrator.md .lean-ctx/lean-herdr/templates.lock.json lean_herdr/templates/config.toml .lean-ctx/lean-herdr/config.toml README.md tests/test_orchestrator_role.py tests/test_roles.py tests/test_settings.py)
@call gate(tests/test_orchestrator_role.py tests/test_roles.py tests/test_settings.py)
4. Run: `uv run ruff format --check` — Expected: clean.
5. Run: `uv run ty check` — Expected: `All checks passed!`
@call commit("lean_herdr/templates/roles/orchestrator.md .lean-ctx/lean-herdr/roles/orchestrator.md .lean-ctx/lean-herdr/templates.lock.json lean_herdr/templates/config.toml .lean-ctx/lean-herdr/config.toml README.md tests/test_orchestrator_role.py tests/test_roles.py tests/test_settings.py", "docs(roles): one wait call per order under Claude Code")
@phase-end

@phase "acceptance"
## Acceptance (human, after the merge)

An order of more than 10 minutes gets by with one wait call under Claude Code, and its answer arrives
complete. A running orchestrator keeps its old prompt until it is started again.
@phase-end
