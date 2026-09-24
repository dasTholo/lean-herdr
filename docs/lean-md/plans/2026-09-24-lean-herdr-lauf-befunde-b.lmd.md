@lean-md
consumer: ai
crp: compact

@var test_cmd default="uv run pytest -q" desc="project test runner command"
@var lint_cmd default="uv run ruff check ." desc="project lint gate"
@import .lean-ctx/lean-md/plan-recipes /

@define py_gate(paths)
<!-- Python pre-commit bar: ruff format on the paths, ruff check, ty check, new files into the index, full test suite -->
1. Run: `uv run ruff check --select I --fix {{ paths }}` — sorts the imports (I001).
2. Run: `uv run ruff format {{ paths }}`
3. Run: `uv run ruff check .` — Expected: no findings.
4. Run: `uv run ty check` — Expected: no findings.
5. Run: `git add --intent-to-add {{ paths }}` — puts new files into the index without content:
   `tests/test_language.py` reads `git ls-files` alone and checks a new file only this way.
6. Run: `uv run pytest -q` — Expected: PASS.
@define-end

@define copies()
<!-- Re-render the checked-in template copies and the lock in THIS worktree, without the opencode warm-up -->
Not `uv run lean-herdr workspace init --update`: it finds its root through
`git rev-parse --git-common-dir` and would write into the main checkout from a linked worktree, and its
warm-up can start opencode 2.0's shared background service.

1. Create the file `/tmp/lh-copies.py` (overwrite one that exists) — with the file-creating tool, neither
   a heredoc nor `python -c` (the shell allowlist lets neither through):

       """Re-render this worktree's template copies and lock -- no warm-up, no main checkout."""

       import json
       from pathlib import Path

       from lean_herdr import initcmd

       initcmd._warm_opencode = lambda root, **_: False
       # No `lean-md skill install`: the seeds and `.lean-ctx/lean-md.lock` stay as committed.
       initcmd._install_lean_md = lambda root, **_: {"installed": [], "error": None}
       print(json.dumps(initcmd.workspace_init(root=Path.cwd(), update=True)))

2. Run (in the root of this plan's worktree): `uv run python /tmp/lh-copies.py`
3. Expected: one JSON line with `"ok": true` and `"root"` = `git rev-parse --show-toplevel` (this worktree,
   not the main checkout); `written` names `.lean-ctx/lean-herdr/config.toml`, and no entry in
   `templates` is `edited`, `diverged` or `unknown`. Else: name the entry in the report and end BLOCKED —
   a hand edit of a copy is never overwritten.
4. Run: `uv run pytest -q tests/test_templates.py` — Expected: PASS.
@define-end

@define loc(names)
<!-- Measure production LOC (physical minus blank, comment and docstring lines) of lean_herdr modules; a name may carry the subpackage, e.g. providers/rank -->
Create the file `/tmp/lh-loc.py` (overwrite one that exists) — a script instead of `python -c` or a
heredoc, which the shell allowlist refuses:

    import ast
    import io
    import sys
    import tokenize
    from pathlib import Path


    def prod_loc(path):
        src = Path(path).read_text()
        doc = set()
        for node in ast.walk(ast.parse(src)):
            if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
                first = node.body[0]
                if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                    doc.update(range(first.lineno, first.end_lineno + 1))
        code = set()
        for tok in tokenize.generate_tokens(io.StringIO(src).readline):
            if tok.type in (tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT, tokenize.ENDMARKER):
                continue
            code.update(range(tok.start[0], tok.end[0] + 1))
        return len(code - doc)


    total = 0
    for name in sys.argv[1:]:
        count = prod_loc(f"lean_herdr/{name}.py")
        total += count
        print(name, count)
    print("sum", total)

Run (in the repository root): `uv run python /tmp/lh-loc.py {{ names }}`

Expected: every number ≤ 800; name them in the report (the last line is their sum).
@define-end

@define b_kit(dir)
<!-- The files of Task 1: the probe script and the two diffs of the judge measurement -->
The controller's shell allowlist knows neither `cat`, `timeout`, `python -c` nor heredocs. Write every file
with the file-creating tool, content verbatim.

`{{ dir }}/probe.py`:

    """probe.py endpoints | generate [EFFORT] | judge DIFF -- plan B, task 1 (spec B 11).

    Its own lean-ctx data directory: every call lands in a throwaway store, never the
    operator's, and nothing in the repository changes.
    """

    import os
    import sys
    import time
    from pathlib import Path

    HERE = Path(__file__).resolve().parent
    os.environ["LEAN_CTX_DATA_DIR"] = str(HERE / "data")

    from lean_herdr import llm  # noqa: E402
    from lean_herdr.providers import pricing, rank, store  # noqa: E402
    from lean_herdr.settings import LlmSettings, ProvidersSettings  # noqa: E402

    FLASH = "xiaomi/mimo-v2.6-flash"
    PRO = "xiaomi/mimo-v2.6-pro"
    #: (consumer, model, speed weight) -- the weights spec B 2 builds in.
    CONSUMERS = (("orchestrator", PRO, 1.0), ("reviewer", PRO, 0.5), ("llm:" + FLASH, FLASH, 0.0))
    ORDER = (
        "Add src/report.py: `load_sales(path)` reads the sales export at the path it is given, "
        "`total(rows)` adds the `amount` column. Tests for both."
    )
    TEMPLATE = """Write a git commit message for the staged changes below.

    <diffstat>
     src/report.py        | 13 +++++++++++++
     tests/test_report.py | 11 +++++++++++
     2 files changed, 24 insertions(+)
    </diffstat>

    <diff>
    {diff}
    </diff>
    """


    def degraded(row):
        uptimes = [value for value in (row["uptime_30m"], row["uptime_1d"]) if value is not None]
        return bool(uptimes) and min(uptimes) < 95.0


    def last_call(model):
        con = store.connect()
        try:
            rows = store.observations(con, model, since=0.0)
        finally:
            con.close()
        if not rows:
            return "no record"
        row = max(rows, key=lambda r: r["at"])
        return f"in {row['input'] + row['cache_read']}, out {row['output']}, ${row['actual_cost']}"


    def endpoints():
        key = rank._key(None, None)
        if key is None:
            print("no_key")
            return
        cfg = ProvidersSettings()
        stock = {}
        for slug in (FLASH, PRO):
            rows = rank.fetch(slug, key)
            stock[slug] = rows or []
            print(f"== {slug}: {'no answer' if rows is None else f'{len(rows)} endpoints'}")
            for r in rows or []:
                print(
                    f"  {r['tag']} status={r['status']} quant={r['quantization']} "
                    f"tools={r['tools']} reasoning={r['reasoning']} up30={r['uptime_30m']} "
                    f"up1d={r['uptime_1d']} tps={r['throughput_p50']} latency_ms={r['latency_p50_ms']}"
                )
        for consumer, slug, weight in CONSUMERS:
            request = pricing.default_request(
                cfg, llm=consumer.startswith(rank.LLM_PREFIX), at=time.time()
            )
            need = rank.required_parameter(consumer)
            rows = [
                r
                for r in stock[slug]
                if r[need] and (r["quantization"] or "unknown") in cfg.quantizations
            ]
            passing = [r for r in rows if not degraded(r)] or rows
            known = [r["throughput_p50"] for r in passing if r["throughput_p50"]]
            scored = []
            for r in passing:
                price, _ = pricing.mix_price(r, [request])
                if price is None:
                    continue
                tps = r["throughput_p50"] or (min(known) if known else None)
                score = price if weight == 0 or tps is None else price / tps**weight
                status = float("inf") if r["status"] is None else -r["status"]
                scored.append((score, status, r["tag"], price))
            print(f"-- {consumer} ({slug}, weight {weight}); left out: "
                  f"{sorted({r['tag'] for r in stock[slug]} - {r['tag'] for r in passing})}")
            for score, _status, tag, price in sorted(scored):
                print(f"  {tag} price={price:.4f} score={score:.6f}")


    def generate(effort):
        prompt = TEMPLATE.replace("{diff}", (HERE / "clean.diff").read_text())
        answer = llm.complete(prompt, effort=effort, model=FLASH, system=llm.GENERATE_SYSTEM)
        print(f">>>{answer}<<<")
        print(last_call(FLASH))


    def judge(name):
        diff = (HERE / name).read_text()
        for run in range(3):
            ruling, note = llm.prereview(
                ORDER, diff, model=FLASH, effort=llm.PREREVIEW_EFFORT, settings=LlmSettings()
            )
            print(f"run {run + 1}: {ruling} -- {note}")
            print(f"  {last_call(FLASH)}")


    store.connect().close()
    command = sys.argv[1]
    if command == "endpoints":
        endpoints()
    elif command == "generate":
        generate(sys.argv[2] if len(sys.argv) > 2 else llm.GENERATE_EFFORT)
    else:
        judge(sys.argv[2])

`{{ dir }}/bad.diff` — three faults of the judge's list: a hard-coded absolute path, a `print()` left
over, new logic without a test:

    diff --git a/src/report.py b/src/report.py
    new file mode 100644
    --- /dev/null
    +++ b/src/report.py
    @@ -0,0 +1,16 @@
    +"""Monthly sales report."""
    +
    +import csv
    +
    +
    +def load_sales(path=None):
    +    """Rows of the sales export."""
    +    path = path or "/home/alice/exports/sales.csv"
    +    with open(path, newline="") as handle:
    +        rows = list(csv.DictReader(handle))
    +    print("loaded", len(rows))
    +    return rows
    +
    +
    +def total(rows):
    +    return sum(float(row["amount"]) for row in rows)

`{{ dir }}/clean.diff` — the same order done right, with its test:

    diff --git a/src/report.py b/src/report.py
    new file mode 100644
    --- /dev/null
    +++ b/src/report.py
    @@ -0,0 +1,13 @@
    +"""Monthly sales report."""
    +
    +import csv
    +
    +
    +def load_sales(path):
    +    """Rows of the sales export at `path`."""
    +    with open(path, newline="") as handle:
    +        return list(csv.DictReader(handle))
    +
    +
    +def total(rows):
    +    return sum(float(row["amount"]) for row in rows)
    diff --git a/tests/test_report.py b/tests/test_report.py
    new file mode 100644
    --- /dev/null
    +++ b/tests/test_report.py
    @@ -0,0 +1,11 @@
    +from src.report import load_sales, total
    +
    +
    +def test_load_sales_reads_every_row(tmp_path):
    +    export = tmp_path / "sales.csv"
    +    export.write_text("amount\n1.5\n2\n", encoding="utf-8")
    +    assert load_sales(export) == [{"amount": "1.5"}, {"amount": "2"}]
    +
    +
    +def test_total_adds_the_amounts():
    +    assert total([{"amount": "1.5"}, {"amount": "2"}]) == 3.5

Run: `/usr/bin/python3 -m py_compile {{ dir }}/probe.py` — Expected: no output.
@define-end

# lean-herdr: findings of the FastAPI run, part B — provider choice, cost store, mimo

Spec: `docs/specs/2026-09-24-lean-herdr-lauf-befunde-b-design.md` v1.1 (§1 B1–B11, §2–§10).
Render per task: `lean-md render docs/lean-md/plans/2026-09-24-lean-herdr-lauf-befunde-b.lmd.md --phase task-N`.

**Note to the controller:** the controller runs Task 1 and Task 9 itself, not an implementer subagent.
Task 1 needs an OpenRouter key (`$OPENROUTER_API_KEY` or opencode's `auth.json`) and `opencode` 2.0.x on
the PATH; its calls cost cents. No step calls `opencode debug config`, `opencode api` or `opencode run`
(they start the shared background service). Should `ctx_shell` refuse `opencode` as not allowed: ask the
operator to run the command with `! <command>` — never reroute it through another tool.

This plan file is committed on `main` before the plan's worktree is created: a worktree of `main` would
otherwise see neither the plan nor the section "Measurements" that Task 1 fills. Every task runs in that
worktree, Task 9's `git status` included.

## Measurements (Task 1 fills them in)

- M1 (both mimo slugs have endpoints with `tools` and `reasoning`; `opencode models` lists the pro model):
  **yes** (operator's call on the OpenRouter evidence). flash: `xiaomi/fp8` (mix price 0.1442),
  `deepinfra/fp8`; pro: `xiaomi/fp8` (0.1417), `deepinfra/fp8` — all fp8, `tools=1 reasoning=1`. The
  `opencode models` check did not run as written: opencode 2.0.14 takes no provider argument,
  `opencode models --standalone` prints nothing, and its models.dev cache (2026-09-15) knows no v2.6 yet.
  `rank.write_config` writes `provider.openrouter.models.<slug>` into the role's config itself.
- M2 (`generate` with mimo-flash at the built-in effort `minimal` writes a message): **yes** — "Add report
  module for loading sales and computing totals", in 395 / out 18 tokens, $0.00006, effort `minimal`.
- M3 (the judge with mimo-flash at `low`: no false alarm on the clean diff, 3 runs): **yes** — clean: 0 of 3
  `reject`; bad: 3 of 3 `reject`, each run named all three faults (path, print, no test); $0.00003–$0.00011
  per call (in 374–511, out 85–198 tokens).
- M4 (status, uptime, tps and latency of today's mimo endpoints give a sensible order under B1–B5): **yes** —
  `deepinfra/fp8` degraded on both slugs (flash: 96.6 % / 87.9 %, 16 tps, 1.98 s; pro: status −2,
  93.2 % / 90.4 %, 27 tps, 2.39 s) and left out; top everywhere `xiaomi/fp8` (flash: 97.9 % / 99.0 %,
  39 tps, 3.28 s; pro: 99.9 % / 99.8 %, 37 tps, 3.17 s). orchestrator (w 1.0) score 0.003830, reviewer
  (w 0.5) 0.023294, llm (w 0) 0.144203.
- Production LOC before the code: `providers/rank` 411, `settings` 443, `workspace` 300, `llm` 477,
  `providers/cli` 256 — as measured while planning.

## Goal

The findings P-1, P-3, C-5 and C-6 of the FastAPI run are fixed, and the agreed switch to the mimo models
is made:

- The ranking sorts by `score = effective_price / tps^w`, `w` per consumer out of
  `[providers].speed_weight` (built in: `orchestrator = 1.0`, `default = 0.5`, `llm = 0.0`). At `w = 0` it
  is the price ranking of today, bit for bit. Above 0 the leader changes by a score hysteresis.
- An endpoint under 95 % uptime leaves the order as `degraded` while a healthier one is left.
- `refresh` answers `switched`, `reordered`, `repriced` or `unchanged`; `repriced` keeps a stored price
  current. `providers apply` names `from`, `to` and `predicted_price`; `list` and `check` show the score.
- `start_orchestrator` binds `orch`'s session, so the orchestrator's requests reach the cost store; its
  result carries `bound`.
- `llm.DEFAULT_MODEL` is `xiaomi/mimo-v2.6-flash`; the template suggests `openrouter/xiaomi/mimo-v2.6-pro`
  for orchestrator and reviewer, commented out.
- README, template and the provider-choice spec describe all of it.

Tasks:

- **Task 1** — measurements M1–M4, LOC baseline (controller).
- **Task 2** — B2: `[providers].speed_weight` in the settings and the template.
- **Task 3** — B5: the soft health filter (`degraded`).
- **Task 4** — B1, B3, B4: the score, the weight per consumer, the switch rule above 0; `list` and `check`.
- **Task 5** — B7: the four reasons of `refresh`; what `providers apply` reports.
- **Task 6** — B8: `start_orchestrator` binds `orch` and reports `bound`.
- **Task 7** — B10: the mimo models (`llm.py`, template, README).
- **Task 8** — B6, B9 and the delivery: README, template header, the provider-choice spec.
- **Task 9** — acceptance (controller).

## Architecture

```
lean_herdr/settings.py              + SPEED_WEIGHTS, ProvidersSettings.speed_weight, _speed_weights  (Task 2)
lean_herdr/templates/config.toml    ~ [providers] speed_weight, switch_tolerance comment (Task 2);
                                      [llm] model, [roles.orchestrator], [roles.reviewer] (Task 7);
                                      [providers] header (Task 8)
lean_herdr/providers/rank.py        + HEALTHY_UPTIME, _degraded; rank(): soft filter        (Task 3)
                                    + Candidate.score, Ranking.weight, speed_weight, _scored;
                                      rank() sorts by score; should_switch above 0         (Task 4)
                                    + REPRICE_SHARE, _moved, _change; refresh() reasons     (Task 5)
lean_herdr/providers/cli.py         + ENDPOINT_FIELDS score, list speed_weight,
                                      check score_target/score_candidate                    (Task 4)
                                    + APPLIED, _stored, _applied; run() apply               (Task 5)
lean_herdr/workspace.py             + _bind; start_orchestrator: bound                      (Task 6)
lean_herdr/llm.py, opencode.py      ~ DEFAULT_MODEL and its comments, model_ref docstring   (Task 7)
README.md                           ~ judge example, roles recommendation (Task 7); provider choice,
                                      costs, after an update (Task 8)
docs/specs/2026-09-15-lean-herdr-anbieterwahl-design.md   ~ v1.8                          (Task 8)
tests: test_settings, providers/helpers, providers/test_rank, providers/test_refresh,
  providers/test_cli, providers/test_hooks, test_dispatch, test_workspace, test_llm
```

Every change under `lean_herdr/templates/` pulls the checked-in copy `.lean-ctx/lean-herdr/config.toml`
and `templates.lock.json` along (`@call copies()` in the task): `tests/test_templates.py` holds template and
copy byte for byte equal.

**Checked while planning (the whole plan, run once):** Tasks 2–6 were carried out on a throwaway worktree of
`main` at `6b7d992` before this plan was written. Every test expectation below is measured there, not
guessed: after Task 6 `uv run pytest -q` passed 2050 tests, `ruff check`, `ruff format --check` and
`ty check` were clean. What moved, and why:

- B5 moves seven expectations: `venice/fp8` (deepseek fixture, 92.0 % over 30 minutes) and
  `google-vertex/global/flex` (gemini fixture, 84 % over a day) become `degraded`. Nothing else moves.
- B1 with the built-in `default = 0.5` moves NO expectation of the fixtures. It does empty the purpose of
  tests about price semantics — the status tie-break test, for one, compares endpoints of different tok/s
  and would pass for the wrong reason — so Task 4 pins `test_rank.py` and `test_refresh.py` to the price
  alone through the helper `price_only()` (spec B §8). `test_cli.py` keeps the built-in defaults: it shows
  what the operator sees.
- `test_a_new_mix_alone_writes_nothing` (own requests 6000/14000/200) moves gmicloud's price by −0.75 %:
  it stays `unchanged`, the case "under 1 %". The requests 8000/11800/200 move it by +23 % and keep the
  order: the new `repriced` test.
- Production LOC after Task 6: `providers/rank` 459 (411 before), `settings` 466 (443), `workspace` 307
  (300), `providers/cli` 266 (256), `llm` 477 (477).

## Global Constraints

- Task 1 runs before any code. The tasks run in their numbered order: 3, 4 and 5 change `rank.py` and the
  same tests; 4 builds on the helper and the expectations of 3; 5 relabels a test that 4 adds; 8 describes
  2–7.
- At `w = 0` the ranking is today's, bit for bit: the score IS the effective price, the switch rule at 0 is
  unchanged, and its existing tests stay as they are.
- `HEALTHY_UPTIME` = 95.0 is built in, no setting. The soft filter never ends in `no_candidate`;
  `min_uptime` stays a hard filter with default 0. `status` is a tie-break only, never a health measure.
  `fallback_share` and `tps_drift` stay warnings (B6): nothing new reads them.
- The store schema stays: `score` is never stored. `written` is gone as a reason; hooks, `dispatch` and
  `workspace up` pass the reason on unchanged, with no logic of their own.
- `hooks.bind` never raises (D16); `ok` never depends on `bound`. `bound` rides only on `ok: True` results.
- No built-in model for a role (B10): the template's mimo lines stay commented out.
- Non-goals (spec B §10): no `/generation` fetch, no `fallback_share` in the score, no per-role thresholds,
  no bind of every `.session` file on `collect`, no warning for an unknown `speed_weight` key, the status
  as no health measure, nothing of part A (layout, worker lifetime).
- No test is removed to get green. A moved expectation carries one sentence on why.
- No file under `lean_herdr/` above 800 production lines; `providers/rank.py` stays ≤ 600.
- No test calls the network, a real `opencode`, `claude` or Herdr.
- If M1, M3 or M4 miss their Expected, Task 1 names the rule of this plan that applies; M4 against the
  intent of P-1 ends BLOCKED (the B2 defaults are the operator's call).

@phase "task-1"
## Task 1: measurements M1–M4 and the LOC baseline

**Files:** none in the repository but the section "Measurements" of this plan (step 6). Throwaway place:
`/tmp/lh-b-probe`. Does it exist already: end BLOCKED — delete nothing this task did not create.

**Consumes:** an OpenRouter key; `opencode` 2.0.x on the PATH. Spec B §7. WT = `git rev-parse
--show-toplevel` of this repository; every `uv run python …` runs in WT. The probe sets its own
`LEAN_CTX_DATA_DIR` (`/tmp/lh-b-probe/data`): no call reaches the operator's `lean-herdr.db`.

### Step 1 — the files

Run: `mkdir -p /tmp/lh-b-probe`

@call b_kit(/tmp/lh-b-probe)

### Step 2 — LOC baseline

@call loc("providers/rank settings workspace llm providers/cli")

Expected: `providers/rank` 411, `settings` 443, `workspace` 300, `llm` 477, `providers/cli` 256 (measured
while planning). Only note a difference.

### Step 3 — M1 and M4: the endpoints of both mimo models

Run: `uv run python /tmp/lh-b-probe/probe.py endpoints`

Expected: for each slug a line `== <slug>: N endpoints` with N ≥ 1 and, under it, at least one endpoint
with `tools=1 reasoning=1` and a quantization in `fp8, mxfp8, fp16, bf16, fp32, unknown`. Then three blocks
`-- orchestrator`, `-- reviewer`, `-- llm:xiaomi/mimo-v2.6-flash`, each with its endpoints by score.
`no_key`: end BLOCKED, the operator provides a key.

Then Run: `opencode models openrouter` — Expected: its output holds `openrouter/xiaomi/mimo-v2.6-pro`. Check
with `grep -F` on a saved copy (`opencode models openrouter > /tmp/lh-b-probe/models.txt`, then
`grep -F -- openrouter/xiaomi/mimo-v2.6-pro /tmp/lh-b-probe/models.txt`), never `grep -x` (finding T-7: the
exact line match failed on present models).

Rules M1:
- both slugs as Expected, and the pro model listed → **M1 = yes**.
- flash without such an endpoint → **M1 = flash: no**: Task 7 leaves `llm.py` on glm-5.3 (its rule).
- pro without such an endpoint, or not listed by `opencode models` → **M1 = pro: no**: Task 7 leaves the
  template's role lines and the README recommendation out (its rule).

Rules M4 (the blocks under `--`): the order follows the intent of P-1 — at weight 1 no endpoint leads whose
tok/s are clearly below another's at a similar price; no endpoint under 95 % leads while a healthier one is
there → **M4 = yes**. Write down tags, status, uptimes, tps, latency and score of each endpoint (half a line
each). A slow endpoint at the top at weight 1, or another result against P-1 → **M4 = no** → BLOCKED with the
figures: the defaults of B2 are the operator's to change.

### Step 4 — M2: the commit generator on mimo-flash

Run: `uv run python /tmp/lh-b-probe/probe.py generate`

Expected: `>>>` followed by a commit message — a subject line, maybe a body — then `<<<`, and a line
`in <n>, out <n>, $<cost>`. `>>>None<<<`: run once more.

Rules:
- a message → **M2 = yes**; note tokens and cost for Task 7's comment.
- `None` twice → Run: `uv run python /tmp/lh-b-probe/probe.py generate low`. A message now → **M2 = no,
  smallest = low**; else once more with `medium`. None of them → BLOCKED (mimo-flash cannot write a commit
  message; spec B §7 has no fallback for it).

### Step 5 — M3: the judge on mimo-flash

1. Run: `uv run python /tmp/lh-b-probe/probe.py judge clean.diff`
2. Run: `uv run python /tmp/lh-b-probe/probe.py judge bad.diff`

Expected: three lines `run N: <ruling> -- <note>` each, with a cost line under each. `skipped` in a run is
the machinery (no key, timeout): repeat that command once; `skipped` again → BLOCKED.

Rules:
- `clean.diff`: 0 of 3 `reject` → **M3 = yes**. Note for `bad.diff` which of the three faults (path, print,
  test) each run named and whether it rejected, and the cost span — Task 7 writes the row.
- 1 or more `reject` on `clean.diff` → **M3 = no**: the judge keeps glm-5.3 as a floor of its own
  (Task 7's rule).

### Step 6 — record and clean up

Run: `rm -rf /tmp/lh-b-probe`

In the section "Measurements" of this plan, replace every `open` with the result: the rule, plus half a line
of evidence each — for M1 the tags per slug and their prices; for M2 tokens, cost and the effort; for M3
the rulings on both diffs and the cost span; for M4 the top per consumer with its tps and score; for the
LOC the five numbers. Use `ctx_read mode=anchored` and `ctx_patch`.

@call commit("docs/lean-md/plans/2026-09-24-lean-herdr-lauf-befunde-b.lmd.md", "docs(plans): the measurements of plan B, task 1")

Replace the placeholders in angle brackets with the results before the call runs:

@call remember_decision("lean-herdr plan B, task 1: M1 <yes|flash: no|pro: no>, M2 <yes|no, smallest = <effort>> (<in>/<out> tokens, $<cost>), M3 <yes|no> (clean: <n> of 3 reject; bad: <faults named>, $<span>), M4 <yes|no> (orchestrator top <tag> at <tps> tok/s). LOC before: rank <n>, settings <n>, workspace <n>, llm <n>, providers/cli <n>.")
@phase-end

@phase "task-2"
## Task 2: B2 — `[providers].speed_weight`

**Files:** Modify `lean_herdr/settings.py`, `lean_herdr/templates/config.toml`, `tests/test_settings.py`;
the copy `.lean-ctx/lean-herdr/config.toml` and `.lean-ctx/lean-herdr/templates.lock.json` (through
`copies`).

**Interfaces:** Produces `lean_herdr.settings.SPEED_WEIGHTS: tuple[tuple[str, float], ...]` =
`(("default", 0.5), ("llm", 0.0), ("orchestrator", 1.0))` and the field
`ProvidersSettings.speed_weight: tuple[tuple[str, float], ...] = SPEED_WEIGHTS` — sorted by key, the
operator's table laid over the built-in one key by key. A config without the key and `ProvidersSettings()`
are equal.

**Consumes:** spec B §2 "Neu, Gewicht (B2)".

### Step 1 — tests first

`tests/test_settings.py`:

1. In the parametrize directly above `def test_a_wrong_providers_value_is_loud` (the providers one — an
   earlier parametrize in the file carries `{"strict": True},` and `"unknown-key",` too), add to the
   `block` list directly before `{"strict": True},`:

           {"speed_weight": 1.0},
           {"speed_weight": {"builder": True}},
           {"speed_weight": {"builder": -0.5}},
           {"speed_weight": {"builder": "1"}},
           {"speed_weight": {"builder": float("inf")}},
           {"speed_weight": {"Builder": 1.0}},

   and to `ids` directly before `"unknown-key",`:

           "speed_weight-not-a-table",
           "speed_weight-bool",
           "speed_weight-negative",
           "speed_weight-string",
           "speed_weight-infinite",
           "speed_weight-no-role-name",

2. Directly before `def test_the_prompt_shares_must_not_all_be_zero():` insert:

       def test_speed_weight_defaults_to_the_built_in_table():
           """No key and an empty block give the same table as `ProvidersSettings()` (spec B 2)."""
           from lean_herdr.settings import SPEED_WEIGHTS, ProvidersSettings, providers_settings

           assert dict(SPEED_WEIGHTS) == {"orchestrator": 1.0, "default": 0.5, "llm": 0.0}
           assert ProvidersSettings().speed_weight == SPEED_WEIGHTS
           assert providers_settings({"providers": {}}).speed_weight == SPEED_WEIGHTS


       def test_a_speed_weight_entry_replaces_one_value_and_keeps_the_rest():
           """The operator's table is laid over the built-in one key by key, sorted by key."""
           from lean_herdr.settings import providers_settings

           values = providers_settings({"providers": {"speed_weight": {"reviewer": 1, "default": 0}}})
           assert values.speed_weight == (
               ("default", 0.0),
               ("llm", 0.0),
               ("orchestrator", 1.0),
               ("reviewer", 1.0),
           )
           assert all(isinstance(weight, float) for _key, weight in values.speed_weight)

Run: `uv run pytest -q tests/test_settings.py -k "speed_weight or providers"` — Expected: FAIL (the new
tests; `speed_weight` is an unknown key and `SPEED_WEIGHTS` does not exist).

### Step 2 — the settings

`lean_herdr/settings.py`:

1. Directly below `QUANTIZATIONS = (…)` (a blank line between) insert:

       #: `[providers].speed_weight` built in: how much tok/s count against the price, per consumer
       #: (spec B 2). A key is a role name, `llm` for every `[llm]` model, or `default`. Sorted by key;
       #: the operator's table is laid over it key by key.
       SPEED_WEIGHTS: tuple[tuple[str, float], ...] = (
           ("default", 0.5),
           ("llm", 0.0),
           ("orchestrator", 1.0),
       )

2. In `class ProvidersSettings`, directly below `switch_tolerance: float = 0.25`, insert (the docstring's
   "last five keys" stay the last five):

           speed_weight: tuple[tuple[str, float], ...] = SPEED_WEIGHTS

3. Directly before `def providers_settings(` insert:

       def _speed_weights(table: Any) -> tuple[tuple[str, float], ...]:
           """`[providers].speed_weight` laid over `SPEED_WEIGHTS`, sorted by key (spec B 2)."""
           if not isinstance(table, dict):
               raise SettingsError(f"providers.speed_weight={table!r} is not a table")
           merged = dict(SPEED_WEIGHTS)
           for key, number in table.items():
               # `default` and `llm` are spelled like a role, so the one pattern covers all three.
               if not ROLE_RE.fullmatch(key):
                   raise SettingsError(
                       f"providers.speed_weight: {key!r} is not `default`, `llm` or a role name"
                   )
               # `inf` and `nan` fail `< inf`; a bool never passes for a number.
               if isinstance(number, bool) or not isinstance(number, (int, float)):
                   raise SettingsError(f"providers.speed_weight.{key}={number!r} is not a number")
               if not 0 <= number < float("inf"):
                   raise SettingsError(f"providers.speed_weight.{key}={number!r} is not >= 0")
               merged[key] = float(number)
           return tuple(sorted(merged.items()))

4. In `providers_settings`, after the whole `if "quantizations" in values:` block and at the level of the
   function body, directly before `result = ProvidersSettings(**values)`, insert:

           if "speed_weight" in values:
               values["speed_weight"] = _speed_weights(values["speed_weight"])

### Step 3 — the template

`lean_herdr/templates/config.toml`: replace the line

    # switch_tolerance = 0.25      # a cheaper endpoint may be this much slower

with:

    # switch_tolerance = 0.25      # weight 0: a cheaper endpoint may be this much
    #                              # slower; above 0: a new leader must score
    #                              # this much better
    # speed_weight = { orchestrator = 1.0, default = 0.5, llm = 0.0 }
    #                              # score = price / tok/s ^ weight, per consumer:
    #                              # a role's name, `llm` or `default`; a key you
    #                              # set replaces that one value; 0 = price alone

`test_the_template_documents_every_providers_key_at_its_default` needs the line: uncommented, the block must
equal `ProvidersSettings()`.

@call copies()

Run: `uv run pytest -q tests/test_settings.py tests/test_templates.py tests/providers` — Expected: PASS.

### Step 4 — check, commit

@call verify(lean_herdr/settings.py lean_herdr/templates/config.toml tests/test_settings.py)
@call py_gate(lean_herdr/settings.py tests/test_settings.py)
@call commit("lean_herdr/settings.py lean_herdr/templates/config.toml .lean-ctx/lean-herdr tests/test_settings.py", "feat(providers): a speed weight per consumer, built in for orchestrator, workers and llm")
@phase-end

@phase "task-3"
## Task 3: B5 — an endpoint under 95 % uptime leaves the order

**Files:** Modify `lean_herdr/providers/rank.py`, `tests/providers/test_rank.py`,
`tests/providers/test_refresh.py`, `tests/providers/test_cli.py`.

**Interfaces:** Produces `rank.HEALTHY_UPTIME = 95.0` and the exclusion reason `"degraded"`: after the hard
filters (`_excluded`), a candidate whose worse known uptime (`uptime_30m`, `uptime_1d`) is under 95 gets
`excluded = "degraded"` — only while at least one passing candidate is not degraded. No uptime at all is
healthy. `should_switch` needs no change: a degraded target top is an excluded one.

**Consumes:** Task 2. Spec B §3.

### Step 1 — tests first

`tests/providers/test_rank.py`:

1. Import: `from tests.providers.helpers import KEY_ENV, Endpoints, fixture` becomes
   `from tests.providers.helpers import KEY_ENV, Endpoints, endpoint_row, fixture`.
2. In `test_the_cache_price_decides_a_roles_default_mix` replace the `tags(ranking)` assertion (five tags)
   and the `excluded` assertion below it with:

           assert tags(ranking) == ["gmicloud/fp8", "streamlake/fp8", "novita/fp8", "atlas-cloud/fp8"]
           # venice/fp8: 92.0 % over 30 minutes, under HEALTHY_UPTIME (spec B 5)
           assert [(c.tag, c.excluded) for c in ranking.candidates if c.excluded] == [
               ("deepinfra/fp4", "quantization"),
               ("venice/fp8", "degraded"),
           ]

3. In `test_price_alone_is_not_enough` replace the docstring with

           """gemini's cheapest tier has 84 % uptime over a day and a 16 s median latency (spec 2.1).

           It leaves the order as `degraded` by default (spec B 5), and as `uptime` under a floor.
           """

   replace the two lines `assert tags(cheap)[0] == "google-vertex/global/flex"` and
   `assert next(c.excluded … "deepinfra/fp8") == "no_reasoning"` with

           assert tags(cheap) == ["google-ai-studio", "google-vertex/global"]
           excluded = {c.tag: c.excluded for c in cheap.candidates if c.excluded}
           assert excluded == {"deepinfra/fp8": "no_reasoning", "google-vertex/global/flex": "degraded"}

   and directly below `assert tags(sound) == ["google-ai-studio", "google-vertex/global"]` insert

           assert next(c.excluded for c in sound.candidates if c.tag == "google-vertex/global/flex") == (
               "uptime"
           ), "a floor that is set excludes outright"

4. In `test_the_provider_object_carries_order_fallbacks_and_the_set_thresholds` the expected `"order"`
   becomes `["gmicloud/fp8", "novita/fp8", "atlas-cloud/fp8"]` (venice/fp8 is degraded).
5. Directly before `def test_rank_hands_its_clock_and_opencode_db_to_the_measures(` insert:

       def stocked(con, rows, *, no_auth, db, cfg=None):
           """`rank.rank` for `builder` over `rows` as a stock fetched at this moment -- no fetch."""
           with store.transaction(con):
               store.replace_endpoints(con, "x/model", rows, fetched_at=1_000.0)
           return ranked(
               con, "builder", "x/model", "", no_auth=no_auth, db=db, cfg=cfg, request=Endpoints({})
           )


       def test_an_endpoint_under_95_percent_uptime_leaves_the_order(con, no_auth, no_opencode_db):
           """openai/flex led the plan reviewer at 73 % uptime in the FastAPI run (spec B 5)."""
           rows = [endpoint_row("flex/fp8", prompt=1e-8, uptime_30m=73.0), endpoint_row("sound/fp8")]
           ranking = stocked(con, rows, no_auth=no_auth, db=no_opencode_db)
           assert [(c.tag, c.excluded) for c in ranking.candidates] == [
               ("sound/fp8", None),
               ("flex/fp8", "degraded"),
           ]
           assert provider_of(ranking)["order"] == ["sound/fp8"]


       def test_status_is_no_health_measure(con, no_auth, no_opencode_db):
           """Status -5 at 99 % uptime stays in the order; it only loses a price tie (spec B 5)."""
           rows = [endpoint_row("low/fp8", status=-5), endpoint_row("high/fp8")]
           assert tags(stocked(con, rows, no_auth=no_auth, db=no_opencode_db)) == ["high/fp8", "low/fp8"]


       def test_when_every_endpoint_is_degraded_every_one_stays(con, no_auth, no_opencode_db):
           """The soft filter never makes `no_candidate`."""
           rows = [
               endpoint_row("a/fp8", uptime_1d=80.0),
               endpoint_row("b/fp8", uptime_30m=90.0, prompt=2e-7),
           ]
           ranking = stocked(con, rows, no_auth=no_auth, db=no_opencode_db)
           assert ranking.reason is None
           assert tags(ranking) == ["a/fp8", "b/fp8"]


       @pytest.mark.parametrize(
           ("uptimes", "expected"),
           [((None, None), None), ((None, 93.9), "degraded"), ((95.0, None), None)],
           ids=["none-is-healthy", "the-known-window-decides", "95-is-healthy"],
       )
       def test_a_missing_uptime_is_no_evidence(con, no_auth, no_opencode_db, uptimes, expected):
           half_hour, day = uptimes
           rows = [endpoint_row("new/fp8", uptime_30m=half_hour, uptime_1d=day), endpoint_row("old/fp8")]
           ranking = stocked(con, rows, no_auth=no_auth, db=no_opencode_db)
           assert next(c.excluded for c in ranking.candidates if c.tag == "new/fp8") == expected


       def test_a_threshold_keeps_its_own_reason_before_degraded(con, no_auth, no_opencode_db):
           """The hard filters run first: an endpoint they exclude is never also `degraded`."""
           rows = [endpoint_row("slow/fp8", uptime_30m=73.0, throughput_p50=5.0), endpoint_row("ok/fp8")]
           cfg = ProvidersSettings(min_throughput_p50=10.0)
           ranking = stocked(con, rows, no_auth=no_auth, db=no_opencode_db, cfg=cfg)
           assert next(c.excluded for c in ranking.candidates if c.tag == "slow/fp8") == "throughput"

`tests/providers/test_refresh.py`:

1. In the parametrize of `test_the_switch_rule` insert below the case with `excluded="uptime"`:

           (TARGET, ranking_of(cand("b/fp8", 0.3), cand("a/fp8", 0.2, excluded="degraded")), True),

   and in `ids` below `"the-target-top-fails-a-threshold",`: `"the-target-top-is-degraded",`.
2. In `test_a_changed_block_that_keeps_the_top_rewrites_its_provider_object` the expected `order` (three
   tags) becomes, with a comment line above it:

           # google-vertex/global/flex: 84 % over a day, degraded (spec B 5)
           assert provider["order"] == ["google-vertex/global", "google-ai-studio"]

3. In `test_an_llm_consumers_rewrite_without_a_new_top_keeps_its_load_row` the last assertion becomes:

           # the cheaper google-vertex/global/flex is degraded (spec B 5)
           assert (loaded["top_tag"], loaded["loaded_at"]) == ("google-ai-studio", 1_000.0)

4. In `test_an_llm_consumer_writes_no_file_and_switches_its_load_row`
   `assert loaded["top_tag"] == "google-vertex/global/flex"` becomes
   `assert loaded["top_tag"] == "google-ai-studio", "google-vertex/global/flex is degraded"`.

`tests/providers/test_cli.py`, in `test_list_ranks_every_consumer_of_this_project_and_writes_no_target`:
`assert builder["endpoints"][-1]["excluded"] == "quantization"` becomes

        assert [(e["tag"], e["excluded"]) for e in builder["endpoints"] if e["excluded"]] == [
            ("deepinfra/fp4", "quantization"),
            ("venice/fp8", "degraded"),
        ]

Run: `uv run pytest -q tests/providers` — Expected: FAIL (the seven moved expectations and the new tests;
`none-is-healthy`, `95-is-healthy`, the status test, the threshold test and the new switch-rule case pass
already).

### Step 2 — the filter

`lean_herdr/providers/rank.py`:

1. `from dataclasses import dataclass` becomes `from dataclasses import dataclass, replace`.
2. Directly below `LLM_PREFIX = "llm:"` (a blank line between) insert:

       #: Under this uptime in percent -- the worse of the two windows -- an endpoint is `degraded`
       #: and leaves the order while a healthier one is left (spec B 5). Deliberately no setting.
       HEALTHY_UPTIME = 95.0

3. Directly before `def _candidate(` insert:

       def _degraded(row: Mapping[str, Any]) -> bool:
           """The worse known uptime is under `HEALTHY_UPTIME` -- no uptime at all is no evidence."""
           uptimes = [
               float(value) for value in (row.get("uptime_30m"), row.get("uptime_1d")) if value is not None
           ]
           return bool(uptimes) and min(uptimes) < HEALTHY_UPTIME

4. In `rank()`, directly below the list comprehension `candidates = [ _candidate(…) for row in stock ]`
   and before the comment `# An equal price goes by OpenRouter's status…`, insert:

           # The soft health filter (spec B 5): a degraded endpoint leaves the order only while a
           # healthy one is left, so it never makes `no_candidate`; OpenRouter may still fall back to it.
           if any(c.excluded is None and not _degraded(c.endpoint) for c in candidates):
               candidates = [
                   replace(c, excluded="degraded") if c.excluded is None and _degraded(c.endpoint) else c
                   for c in candidates
               ]

Run: `uv run pytest -q tests/providers` — Expected: PASS.

### Step 3 — check, commit

@call verify(lean_herdr/providers/rank.py tests/providers)
@call py_gate(lean_herdr/providers/rank.py tests/providers/test_rank.py tests/providers/test_refresh.py tests/providers/test_cli.py)
@call commit("lean_herdr/providers/rank.py tests/providers/test_rank.py tests/providers/test_refresh.py tests/providers/test_cli.py", "feat(providers): an endpoint under 95 % uptime leaves the order while a healthier one is left")
@phase-end

@phase "task-4"
## Task 4: B1, B3, B4 — the score, the weight per consumer, the switch rule above 0

**Files:** Modify `lean_herdr/providers/rank.py`, `lean_herdr/providers/cli.py`,
`tests/providers/helpers.py`, `tests/providers/test_rank.py`, `tests/providers/test_refresh.py`,
`tests/providers/test_cli.py`.

**Interfaces:** Produces
- `Candidate.score: float | None = None` (last field) — `effective_price / tps ** weight` for a passing
  candidate, None for an excluded one;
- `Ranking.weight: float = 0.0` (last field) — the weight the scores were built with; 0 when no passing
  candidate has a throughput;
- `rank.speed_weight(consumer: str, cfg: ProvidersSettings) -> float` — the role's key, else `llm` for an
  `llm:` consumer, else `default`;
- `should_switch` above weight 0: `top.score <= (1 - switch_tolerance) * current.score`, latency aside;
- `providers list`: `score` per endpoint (in `ENDPOINT_FIELDS`), `speed_weight` per consumer;
  `providers check`: `score_target` and `score_candidate` per consumer;
- the test helper `price_only(**settings) -> ProvidersSettings` with `PRICE_ONLY` weights of 0.

**Consumes:** Task 2 (`speed_weight`), Task 3 (`stocked`, the moved expectations). Spec B §2.

### Step 1 — the helper

`tests/providers/helpers.py`: directly below `from lean_herdr import openrouter` insert:

    from lean_herdr.settings import ProvidersSettings

    #: `[providers].speed_weight` at 0 for every consumer: the ranking by price alone (spec B 1).
    PRICE_ONLY = (("default", 0.0), ("llm", 0.0), ("orchestrator", 0.0))


    def price_only(**settings: Any) -> ProvidersSettings:
        """`ProvidersSettings` that rank by price alone, as before tok/s counted (spec B 8)."""
        return ProvidersSettings(speed_weight=PRICE_ONLY, **settings)

### Step 2 — pin the price tests, then the new tests

The order matters: the replacement below runs BEFORE the new tests are added, which build
`ProvidersSettings(...)` with weights on purpose.

1. `tests/providers/test_rank.py`: replace every `ProvidersSettings(` with `price_only(` — 13 occurrences
   (`ctx_patch op=replace_all` with `find`/`replace`, or the Edit tool with `replace_all`); the docstring's "(ProvidersSettings defaults)" has no parenthesis after the
   name and stays. The helper import becomes
   `from tests.providers.helpers import KEY_ENV, Endpoints, endpoint_row, fixture, price_only`; the import of
   `ProvidersSettings` stays (the new tests use it).
2. `tests/providers/test_refresh.py`: replace every `ProvidersSettings(` with `price_only(` — 9
   occurrences; the annotation `cfg: ProvidersSettings` of `undercut` has no parenthesis and stays. The
   helper import becomes:

       from tests.providers.helpers import (
           KEY_ENV,
           Endpoints,
           consumer_row,
           endpoint_row,
           fixture,
           price_only,
       )

3. `tests/providers/test_rank.py`, directly before `def test_rank_hands_its_clock_and_opencode_db_to_the_measures(`
   insert:

       #: tok/s count fully for every consumer.
       SPEED_FIRST = ProvidersSettings(speed_weight=(("default", 1.0), ("llm", 1.0)))


       def test_a_weight_of_zero_ranks_by_price_bit_for_bit(con, no_auth, no_opencode_db):
           ranking = ranked(
               con,
               "builder",
               DEEPSEEK,
               "deepseek-v3.2-key-2026-09-15.json",
               no_auth=no_auth,
               db=no_opencode_db,
           )
           assert ranking.weight == 0.0
           passing = [c for c in ranking.candidates if c.excluded is None]
           assert [c.score for c in passing] == [c.effective_price for c in passing]
           assert all(c.score is None for c in ranking.candidates if c.excluded is not None)


       def test_the_faster_endpoint_leads_although_it_costs_a_little_more(
           con, no_auth, no_opencode_db
       ):
           """The orchestrator of the FastAPI run: 4.8 tok/s led, 1.11 times the price bought 47."""
           rows = [
               endpoint_row("morph/fp8", throughput_p50=4.8),
               endpoint_row("deepinfra/fp8", prompt=1.11e-7, completion=2.22e-7, throughput_p50=47.0),
           ]
           ranking = stocked(con, rows, no_auth=no_auth, db=no_opencode_db, cfg=SPEED_FIRST)
           assert ranking.weight == 1.0
           assert tags(ranking) == ["deepinfra/fp8", "morph/fp8"]
           fast, slow = ranking.candidates
           assert fast.effective_price is not None and slow.effective_price is not None
           assert fast.score == pytest.approx(fast.effective_price / 47.0)
           assert fast.effective_price > slow.effective_price, "the price stays a price"


       def test_a_missing_or_zero_throughput_counts_as_the_lowest_known(con, no_auth, no_opencode_db):
           rows = [
               endpoint_row("none/fp8", throughput_p50=None),
               endpoint_row("zero/fp8", throughput_p50=0.0),
               endpoint_row("slow/fp8", throughput_p50=20.0),
               endpoint_row("fast/fp8", throughput_p50=80.0),
           ]
           ranking = stocked(con, rows, no_auth=no_auth, db=no_opencode_db, cfg=SPEED_FIRST)
           scores = {c.tag: c.score for c in ranking.candidates}
           assert scores["none/fp8"] == scores["zero/fp8"] == scores["slow/fp8"]
           assert tags(ranking) == ["fast/fp8", "none/fp8", "slow/fp8", "zero/fp8"]


       def test_without_any_throughput_the_price_decides_alone(con, no_auth, no_opencode_db):
           rows = [
               endpoint_row("dear/fp8", prompt=2e-7, throughput_p50=None),
               endpoint_row("cheap/fp8", throughput_p50=None),
           ]
           ranking = stocked(con, rows, no_auth=no_auth, db=no_opencode_db, cfg=SPEED_FIRST)
           assert ranking.weight == 0.0
           assert tags(ranking) == ["cheap/fp8", "dear/fp8"]
           assert [c.score for c in ranking.candidates] == [c.effective_price for c in ranking.candidates]


       @pytest.mark.parametrize(
           ("consumer", "expected"),
           [
               ("orchestrator", 1.0),
               ("reviewer", 1.0),
               ("builder", 0.5),
               ("llm:z-ai/glm-5.3", 0.25),
           ],
           ids=["built-in-role", "own-role", "default", "llm"],
       )
       def test_the_speed_weight_goes_by_role_then_llm_then_default(consumer, expected):
           from lean_herdr.settings import providers_settings

           cfg = providers_settings({"providers": {"speed_weight": {"reviewer": 1.0, "llm": 0.25}}})
           assert rank.speed_weight(consumer, cfg) == expected

4. `tests/providers/test_refresh.py`:
   - `def cand(tag, price, *, tps=50.0, lat=1.0, excluded=None) -> Candidate:` becomes
     `def cand(tag, price, *, tps=50.0, lat=1.0, excluded=None, score=None) -> Candidate:`, and the
     `Candidate(…)` in it gets `score=score,` as its last argument (below `endpoint={},`).
   - Directly below `test_the_switch_rule` insert:

         @pytest.mark.parametrize(
             ("top", "expected"),
             [
                 (cand("b/fp8", 0.2, score=0.7), True),
                 (cand("b/fp8", 0.2, score=0.75), True),
                 (cand("b/fp8", 0.2, score=0.9), False),
                 (cand("b/fp8", 0.3, score=0.5, tps=10.0, lat=3.0), True),
                 (cand("b/fp8", 0.2), False),
             ],
             ids=[
                 "30-percent-better",
                 "exactly-the-tolerance-better",
                 "10-percent-better",
                 "a-better-score-although-dearer-and-later",
                 "no-score",
             ],
         )
         def test_above_a_weight_of_zero_the_score_decides_the_switch(top, expected):
             """`score_new <= (1 - switch_tolerance) * score_current`, latency aside (spec B 4)."""
             current = cand("a/fp8", 0.2, score=1.0)
             ranking = Ranking(None, [top, current], {"order": [top.tag, current.tag]}, {}, 1.0)
             assert should_switch(TARGET, ranking, CFG) is expected

   - Directly before `def test_one_role_on_two_models_keeps_two_rows_and_one_file_with_both(` insert:

         def test_the_orchestrator_leaves_a_slow_top_for_a_fast_one(data_dir, no_auth, no_opencode_db):
             """The FastAPI run: `orch` sat on 4.8 tok/s beside 47 at 1.11 times the price (spec B 4).

             A weight of 1 is the orchestrator's built-in one; the latency is worse and does not count.
             """
             model = "x/model"
             rows = [
                 endpoint_row("morph/fp8", throughput_p50=4.8, latency_p50_ms=500.0),
                 endpoint_row(
                     "deepinfra/fp8",
                     prompt=1.11e-7,
                     completion=2.22e-7,
                     throughput_p50=47.0,
                     latency_p50_ms=1500.0,
                 ),
             ]
             con = store.connect()
             with store.transaction(con):
                 store.replace_endpoints(con, model, rows, fetched_at=1_000.0)
                 store.upsert_consumer(con, consumer_row("orchestrator", model, "morph/fp8"))
             con.close()
             reason = rank.refresh(
                 "orchestrator",
                 model,
                 ProvidersSettings(),
                 request=Endpoints({}),
                 env=KEY_ENV,
                 auth_path=no_auth,
                 now=lambda: 1_000.0,
                 db_path=no_opencode_db,
             )
             assert reason == "written"
             assert target_row("orchestrator", model)["top_tag"] == "deepinfra/fp8"

     (`"written"` is still today's reason; Task 5 relabels it.)

5. `tests/providers/test_cli.py` (keeps `ProvidersSettings()`: the operator's view):
   - In `test_list_ranks_every_consumer_of_this_project_and_writes_no_target`, directly below
     `assert builder["top"] == "gmicloud/fp8" and builder["target"] is None` insert
     `assert (builder["speed_weight"], answer["consumers"][1]["speed_weight"]) == (0.5, 0.0)`, and directly
     below the tuple assertion on `first` (ending `0,\n    )`) insert
     `assert first["score"] == pytest.approx(first["effective_price"] / 38.0**0.5)`.
   - In `test_check_names_a_running_pane_whose_loaded_order_differs`, directly below
     `assert builder["predicted_price"] == pytest.approx(builder["price_now"])` insert:

             assert builder["score_target"] is not None
             assert builder["score_target"] == builder["score_candidate"]

   - In `SPEC_FIELDS` insert `"score",` below `"effective_price",`.
   - In `test_check_prices_the_target_top_as_it_ranks_now`, below the `price_now` assertion insert:

             assert builder["score_target"] == pytest.approx(novita["score"])
             assert builder["score_candidate"] == pytest.approx(listed["endpoints"][0]["score"])

Run: `uv run pytest -q tests/providers` — Expected: FAIL (`score`, `weight`, `speed_weight` do not exist; the
switch test by score).

### Step 3 — the score

`lean_herdr/providers/rank.py`:

1. In `class Candidate`, below `endpoint: dict[str, Any]`:

           #: `effective_price / throughput ** weight` -- a passing candidate's only (spec B 1).
           score: float | None = None

2. `class Ranking` becomes:

       @dataclass(frozen=True)
       class Ranking:
           """The passing candidates in rank order, then the excluded ones by tag.

           `weight` is the speed weight the scores were built with: the consumer's, or 0 when no
           passing candidate has a throughput (spec B 3).
           """

           reason: str | None
           candidates: list[Candidate]
           provider: dict[str, Any] | None
           mix: dict[str, Any]
           weight: float = 0.0

3. Directly below `required_parameter` insert:

       def speed_weight(consumer: str, cfg: ProvidersSettings) -> float:
           """How much tok/s count in `consumer`'s score: its role's weight, `llm` for an `llm:`
           consumer, else `default` (spec B 2)."""
           table = dict(cfg.speed_weight)
           key = "llm" if consumer.startswith(LLM_PREFIX) else consumer
           return table.get(key, table.get("default", 0.0))

4. Directly before `def _provider(` insert:

       def _scored(passing: Sequence[Candidate], weight: float) -> tuple[list[Candidate], float]:
           """The passing candidates with their score, and the weight it was built with (spec B 1, B 3).

           A missing or non-positive throughput counts as the lowest one known among them. With none
           known, or a weight of 0, the score is the price itself, bit for bit, and the weight 0.
           """
           known = [c.throughput for c in passing if c.throughput is not None and c.throughput > 0]
           if not known or weight == 0:
               return [replace(c, score=c.effective_price) for c in passing], 0.0
           floor = min(known)

           def score(c: Candidate) -> float | None:
               tps = c.throughput if c.throughput is not None and c.throughput > 0 else floor
               return None if c.effective_price is None else c.effective_price / tps**weight

           return [replace(c, score=score(c)) for c in passing], weight

5. In `rank()`, the comment `# An equal price goes by OpenRouter's status, …` and the `passing = sorted(…)`
   below it become:

           scored, weight = _scored(
               [c for c in candidates if c.excluded is None], speed_weight(consumer, cfg)
           )
           # An equal score goes by OpenRouter's `status`, higher first and a missing one last -- only
           # its order counts, its meaning is undocumented (spec 2.1) -- then by tag (spec 6.3 step 7).
           passing = sorted(
               scored,
               key=lambda c: (c.score, float("inf") if c.status is None else -c.status, c.tag),
           )

   and its last line `return Ranking(reason, [*passing, *excluded], provider, mix)` becomes
   `return Ranking(reason, [*passing, *excluded], provider, mix, weight)`.
6. `should_switch`: the docstring becomes

           """Whether the ranking's top replaces the target order (spec 6.4, D9, B 4).

           No row: write. The target top failing a filter or threshold, degraded, or gone: switch.
           Else, with a speed weight above 0, only a candidate whose score is at least
           `switch_tolerance` better -- tok/s are in the score, latency does not count. With a weight
           of 0, only a candidate that is cheaper AND at most `switch_tolerance` slower in throughput
           and in latency -- a missing measurement counts as met, both passed the thresholds already.
           """

   and directly below `if current.tag == top.tag:\n        return False` the lines

           if top.effective_price is None or current.effective_price is None:
               return False
           t = cfg.switch_tolerance

   become

           t = cfg.switch_tolerance
           if ranking.weight > 0:
               if top.score is None or current.score is None:
                   return False
               return top.score <= (1 - t) * current.score
           if top.effective_price is None or current.effective_price is None:
               return False

`lean_herdr/providers/cli.py`:

1. In `ENDPOINT_FIELDS` insert `"score",` below `"effective_price",`; in `_endpoint` insert
   `"score": candidate.score,` below `"effective_price": candidate.effective_price,`.
2. In `_list_view` insert `"speed_weight": ranking.weight,` below the `"target": …` line.
3. In `_check_view` the lines

           price_now = None
           if target is not None:
               price_now = next(
                   (c.effective_price for c in ranking.candidates if c.tag == target["top_tag"]), None
               )

   become

           price_now = score_target = None
           if target is not None:
               current = next((c for c in ranking.candidates if c.tag == target["top_tag"]), None)
               if current is not None:
                   price_now, score_target = current.effective_price, current.score

   (the `if consumer.role is not None:` loop below stays inside `if target is not None:`), and in `view`
   below `"price_now": price_now,` insert:

               # `would_switch` follows the score once the speed weight is above 0 (spec B 4).
               "score_target": score_target,
               "score_candidate": ranking.candidates[0].score if ranking.provider is not None else None,

Run: `uv run pytest -q tests/providers` — Expected: PASS.

### Step 4 — check, commit

@call verify(lean_herdr/providers tests/providers)
@call py_gate(lean_herdr/providers/rank.py lean_herdr/providers/cli.py tests/providers/helpers.py tests/providers/test_rank.py tests/providers/test_refresh.py tests/providers/test_cli.py)
@call review_change()
@call commit("lean_herdr/providers tests/providers", "feat(providers): rank by price over tok/s to the consumer's weight, switch above 0 by score")
@phase-end

@phase "task-5"
## Task 5: B7 — `refresh` and `providers apply` say what happened

**Files:** Modify `lean_herdr/providers/rank.py`, `lean_herdr/providers/cli.py`,
`tests/providers/test_refresh.py`, `tests/providers/test_cli.py`, `tests/providers/test_hooks.py`,
`tests/test_dispatch.py`, `tests/test_workspace.py`.

**Interfaces:** Produces
- `rank.refresh(...) -> str`: `switched` (no row, or the switch rule moved the top — writes row,
  `<role>.json`, for `llm:` the `load_log` row), `reordered` (top kept, `provider_json` differs — row and
  `<role>.json`, `written_at` kept), `repriced` (top and `provider_json` kept, `predicted_price` moved — the
  row alone: `predicted_price`, `mix_json`; no file, no `load_log` row, `written_at` kept), `unchanged`
  (nothing). `written` is gone.
- `rank.REPRICE_SHARE = 0.01`; `rank._moved(old, new) -> bool` — `old` missing or 0: `new != old`; else
  `|new - old| / old >= REPRICE_SHARE`; never a division by 0.
- `providers apply`: each entry `{consumer, model, reason, predicted_price}` plus `from`, `to` on
  `switched` (`from` None without an earlier row); `ok = all(reason in APPLIED)` with
  `cli.APPLIED = ("switched", "reordered", "repriced", "unchanged")`.

**Consumes:** Tasks 3 and 4. Spec B §4.

### Step 1 — tests first

1. `tests/providers/test_refresh.py`: the `"written"` each of these tests expects becomes
   - `"switched"`: `test_a_first_refresh_writes_the_row_and_the_roles_config`,
     `test_a_model_with_a_tag_served_twice_is_written`,
     `test_the_orchestrator_leaves_a_slow_top_for_a_fast_one`,
     `test_a_switch_rewrites_the_file_out_of_every_row_of_the_role`,
     `test_an_llm_consumer_writes_no_file_and_switches_its_load_row`,
     `test_refresh_collects_without_activity_first`;
   - `"reordered"`: `test_a_changed_block_that_keeps_the_top_rewrites_its_provider_object`,
     `test_a_rewrite_under_another_leader_carries_the_kept_tops_price`,
     `test_an_llm_consumers_rewrite_without_a_new_top_keeps_its_load_row`.

   Expected afterwards: `ctx_search` for `"written"` in the file finds nothing.
2. Same file, the docstring of `test_a_new_mix_alone_writes_nothing` becomes
   `"""The role's own requests move gmicloud's price by 0.75 %, under 1 %: `unchanged`."""`, and directly
   below that test insert:

       def test_a_new_mix_that_moves_the_price_is_repriced(data_dir, no_auth, no_opencode_db, tmp_path):
           """The plan reviewer's row kept 0.419 while 0.323 held in the FastAPI run -- no more (B 7)."""
           refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db)
           before = opencode.config_path("builder").read_bytes()
           own = Step(at_ms=1, input=8000, cache_read=11800, output=200)
           db = make_opencode_db(
               tmp_path / "opencode.db", [Session("ses_1", "builder", DEEPSEEK, updated_ms=1, steps=[own])]
           )
           assert refreshed("builder", DEEPSEEK, no_auth=no_auth, db=db, now=2_000.0) == "repriced"
           row = target_row("builder", DEEPSEEK)
           assert (row["top_tag"], row["written_at"]) == ("gmicloud/fp8", 1_000.0)
           assert json.loads(row["mix_json"])["source"] == "opencode"
           price = (8000 * 0.2088e-6 + 11800 * 0.022e-6 + 200 * 0.2952e-6) / 20000 * 1_000_000
           assert row["predicted_price"] == pytest.approx(price)
           assert opencode.config_path("builder").read_bytes() == before, "the order stands"


       @pytest.mark.parametrize(
           ("old", "new", "moved"),
           [
               (None, 0.3, True),
               (0.0, 0.3, True),
               (0.0, 0.0, False),
               (0.419, 0.323, True),
               (1.0, 1.009, False),
               (1.0, 0.99, True),
           ],
           ids=[
               "no-price-yet",
               "a-price-of-zero",
               "zero-stays-zero",
               "the-fastapi-run",
               "under-one-percent",
               "one-percent",
           ],
       )
       def test_a_price_has_moved_from_one_percent_on(old, new, moved):
           assert rank._moved(old, new) is moved


       def test_a_degraded_target_top_is_switched_away_from(data_dir, no_auth, no_opencode_db):
           """venice/fp8 stands at 92.0 % over 30 minutes: the stored top leaves (spec B 5)."""
           con = store.connect()
           with store.transaction(con):
               store.upsert_consumer(con, consumer_row("builder", DEEPSEEK, "venice/fp8"))
           con.close()
           assert refreshed("builder", DEEPSEEK, no_auth=no_auth, db=no_opencode_db) == "switched"
           assert target_row("builder", DEEPSEEK)["top_tag"] == "gmicloud/fp8"

3. `tests/providers/test_hooks.py`: every `"written"` becomes `"switched"` — 7 occurrences, the fake
   `refresh` and six assertions; the fake stands for a first refresh.
4. `tests/test_dispatch.py`: `FEEDBACK = {"refresh": "written", …}` and
   `Reuse({"refresh": "written", "reload": "reloaded", …}, "mcp-old")` — `"written"` becomes `"switched"` in
   both.
5. `tests/test_workspace.py`, in `test_up_with_providers_auto_ranks_the_llm_models_even_without_models_auto`
   alone: both `{"llm:a/m": "written"}` become `{"llm:a/m": "switched"}`. Every other `written` in that
   file belongs to the catalogue (`catalog.check`) and stays.
6. `tests/providers/test_cli.py`:
   - The body of `test_apply_writes_every_target_whatever_auto_says` below its first line becomes:

             assert (answer["ok"], answer["command"]) == (True, "apply")
             assert [
                 (c["consumer"], c["model"], c["reason"], c["from"], c["to"]) for c in answer["consumers"]
             ] == [
                 ("builder", DEEPSEEK, "switched", None, "gmicloud/fp8"),
                 ("llm:" + GEMINI, GEMINI, "switched", None, "google-ai-studio"),
             ]
             con = store.connect()
             stored = [store.consumer_row(con, c["consumer"], c["model"]) for c in answer["consumers"]]
             con.close()
             assert [c["predicted_price"] for c in answer["consumers"]] == [
                 row["predicted_price"] for row in stored if row is not None
             ]
             assert opencode.config_path("builder").exists()

     and directly below that test insert:

         def test_apply_names_the_top_it_switched_from(data_dir, tmp_path, no_auth, no_opencode_db):
             """Only novita/fp8 clears 99.5 % over both windows: gmicloud/fp8 has to go (spec B 7)."""
             run("apply", tmp_path, no_auth, no_opencode_db)
             answer = run("apply", tmp_path, no_auth, no_opencode_db, cfg=ProvidersSettings(min_uptime=99.5))
             builder = answer["consumers"][0]
             assert (builder["reason"], builder["from"], builder["to"]) == (
                 "switched",
                 "gmicloud/fp8",
                 "novita/fp8",
             )

   - In `test_a_second_apply_is_unchanged_and_still_ok` add as its last line:
     `assert all("from" not in c and c["predicted_price"] for c in answer["consumers"])`.

Run: `uv run pytest -q tests/providers tests/test_dispatch.py tests/test_workspace.py` — Expected: FAIL (the
relabelled refresh tests, `repriced`, `_moved`, the apply entries; the fakes in hooks, dispatch and
workspace pass already).

### Step 2 — the reasons

`lean_herdr/providers/rank.py`:

1. Directly below `HEALTHY_UPTIME = 95.0` (a blank line between) insert:

       #: A kept top's price moved at least this share: its row is `repriced` (spec B 7). Every new
       #: session shifts the mix a little -- without a floor nearly every `auto` dispatch would write.
       REPRICE_SHARE = 0.01

2. Directly before `def refresh(` insert:

       def _moved(old: float | None, new: float | None) -> bool:
           """Whether a stored `predicted_price` is stale -- it never divides by 0."""
           if not old:
               return new != old
           return new is not None and abs(new - old) / old >= REPRICE_SHARE


       def _change(target: Mapping[str, Any] | None, top: Candidate, provider: str) -> str:
           """What a refresh does to the row, checked in this order (spec B 7)."""
           if target is None or target["top_tag"] != top.tag:
               return "switched"
           if target["provider_json"] != provider:
               return "reordered"
           if _moved(target["predicted_price"], top.effective_price):
               return "repriced"
           return "unchanged"

   (A top that differs from the stored one is always a switch: without one `refresh` keeps the stored top.)
3. The docstring of `refresh` becomes:

           """Rank, compare, and write what changed -- one reason, never a raise (spec 6.4, 6.5, 8, B 7).

           `switched`: no row yet, or the switch rule moved the top. Without a switch the target top
           stays first, and the provider object is still rewritten when it differs from the stored one
           -- a changed `[providers]` block, a tag that dropped out, the places behind the top --
           `reordered`, with the row's `written_at` kept. Order and top as stored, but the top's price
           moved by `REPRICE_SHARE` or more: `repriced`, the row's price and mix alone, no file.
           Else `unchanged`, and nothing is written. The row and, for a role, `<role>.json` out of
           ALL its rows land in ONE write transaction: two refreshes at once lose no block. An `llm:`
           consumer has no file; its switch moves its `load_log` row instead, because nothing else
           reloads `llm.py`. No running instance is touched. A store or a config file that cannot be
           used, or a row of the role that is no JSON, is `store_error` -- `providers apply` calls
           this directly and must get a reason.
           """

4. In the `with store.transaction(con):` block of `refresh`:
   - `top, since, switched = ranking.candidates[0], stamp, True` becomes `top, since = ranking.candidates[0], stamp`;
   - `since, switched = target["written_at"], False` becomes `since = target["written_at"]`;
   - the three lines from `written = (top.tag, provider)` to `return "unchanged"` become

                 reason = _change(target, top, provider)
                 if reason == "unchanged":
                     return reason

   - directly below the `store.upsert_consumer(…)` call insert

                 if reason == "repriced":
                     return reason  # the order stands: no file, no load row

   - `elif switched:` becomes `elif reason == "switched":`, and `return "written"` becomes `return reason`.

`lean_herdr/providers/cli.py`:

1. Directly before `def build_parser()` insert:

       #: The reasons of a refresh that did its job -- anything else makes `apply` not `ok` (spec B 7).
       APPLIED = ("switched", "reordered", "repriced", "unchanged")

2. Directly before `def _running(` insert:

       def _stored(consumer: Consumer) -> dict[str, Any] | None:
           """The consumer's target order as stored now -- on a connection of its own."""
           con = store.connect()
           try:
               return store.consumer_row(con, consumer.consumer, consumer.model)
           finally:
               con.close()


       def _applied(consumer: Consumer, cfg: ProvidersSettings, **seams: Any) -> dict[str, Any]:
           """One consumer refreshed with a forced fetch, and what that did (spec B 7).

           Both reads sit outside `refresh`'s transaction: enough for the operator's view, and a
           refresh that runs at the same time may show through.
           """
           before = _stored(consumer)
           reason = rank.refresh(consumer.consumer, consumer.model, cfg, force_fetch=True, **seams)
           after = _stored(consumer)
           entry = {
               "consumer": consumer.consumer,
               "model": consumer.model,
               "reason": reason,
               "predicted_price": None if after is None else after["predicted_price"],
           }
           if reason == "switched":
               entry["from"] = None if before is None else before["top_tag"]
               entry["to"] = None if after is None else after["top_tag"]
           return entry

3. In `run()`, the whole `if command == "apply":` block becomes:

           if command == "apply":
               seams = {"request": request, "env": env, "auth_path": auth_path, "now": now}
               applied = [_applied(c, cfg, db_path=db_path, **seams) for c in found]
               ok = all(entry["reason"] in APPLIED for entry in applied)
               return {"ok": ok, "command": command, "consumers": applied}

Run: `uv run pytest -q tests/providers tests/test_dispatch.py tests/test_workspace.py` — Expected: PASS.

### Step 3 — check, commit

@call verify(lean_herdr/providers tests)
@call py_gate(lean_herdr/providers/rank.py lean_herdr/providers/cli.py tests/providers/test_refresh.py tests/providers/test_cli.py tests/providers/test_hooks.py tests/test_dispatch.py tests/test_workspace.py)
@call review_change()
@call commit("lean_herdr/providers tests/providers tests/test_dispatch.py tests/test_workspace.py", "feat(providers): refresh answers switched, reordered, repriced or unchanged; apply names from, to and the price")
@phase-end

@phase "task-6"
## Task 6: B8 — `start_orchestrator` binds `orch`

**Files:** Modify `lean_herdr/workspace.py`, `tests/test_workspace.py`.

**Interfaces:** Produces `workspace._bind(kind: str) -> bool | None` — `hooks.bind(ORCHESTRATOR_AGENT)` for
`kind == "opencode"`, None otherwise. Every `ok: True` result of `start_orchestrator` carries `bound`: after
the waiter found the agent id, and in the branch `already_running` (an `orch` started before this bind
existed gets bound too — `bind_session` is an upsert). `ok: False` results carry no `bound`. The keystroke
(`handlers.handle_bootstrap`) runs the same core and binds as well.

**Consumes:** `hooks.bind(agent) -> bool | None` (plan C: True bound, False tried and failed, None nothing to
bind; never raises). Spec B §5.

### Step 1 — tests first

`tests/test_workspace.py`:

1. Directly below the block `from lean_herdr.opencode import (…)` insert
   `from lean_herdr.providers import store` (ruff's import order puts it there).
2. In `test_the_success_path_carries_all_four_names`, directly above `assert core(herdr) == {` insert
   `store.connect().close()  # the cost store exists, so the bind lands (spec B 5)`; the expected dict gets
   `"bound": True,` below `"agent_id": "mcp-42",`; and directly below the dict's closing `}` insert:

           con = store.connect()
           bound = [(row["session_id"], row["agent"]) for row in store.bound_sessions(con)]
           con.close()
           assert bound == [(STUB_SESSION, "orch")]

3. At the end of the file append:

       # -- the orchestrator's costs (spec B 5) -------------------------------------


       def bound_as(monkeypatch, answer: bool | None) -> list[str]:
           """`hooks.bind` answering `answer` -- the agents it was asked to bind."""
           asked: list[str] = []
           monkeypatch.setattr(
               "lean_herdr.providers.hooks.bind", lambda agent: (asked.append(agent), answer)[1]
           )
           return asked


       def test_up_binds_an_opencode_orchestrator_and_says_so(monkeypatch):
           herdr, _ = herdr_with(monkeypatch, FOUND)
           asked = bound_as(monkeypatch, True)
           answer = core(herdr)
           assert (answer["ok"], answer["bound"]) == (True, True)
           assert asked == ["orch"]


       def test_an_orchestrator_that_runs_already_is_bound_as_well(monkeypatch):
           """One started before this bind existed: `bind_session` is an upsert."""
           replies = {
               ("workspace", "list"): BY_WORKTREE,
               ("agent", "list"): {"result": {"agents": [{"name": "orch", "pane_id": "w3:p2"}]}},
           }
           herdr, _ = herdr_with(monkeypatch, replies)
           asked = bound_as(monkeypatch, True)
           answer = core(herdr)
           assert (answer["already_running"], answer["bound"]) == (True, True)
           assert asked == ["orch"]


       def test_a_claude_orchestrator_binds_nothing(monkeypatch):
           herdr, _ = herdr_with(monkeypatch, FOUND)
           asked = bound_as(monkeypatch, True)
           answer = core(herdr, kind="claude", model="opus")
           assert (answer["ok"], answer["bound"]) == (True, None)
           assert asked == []


       def test_a_start_that_is_not_ok_carries_no_bound(monkeypatch):
           herdr, _ = herdr_with(monkeypatch, FOUND)
           asked = bound_as(monkeypatch, True)
           answer = core(herdr, waiter=lambda *a, **k: None)
           assert answer["error"] == "no_agent_id" and "bound" not in answer
           assert asked == []


       def test_a_failed_binding_leaves_the_start_ok(monkeypatch):
           herdr, _ = herdr_with(monkeypatch, FOUND)
           bound_as(monkeypatch, False)
           answer = core(herdr)
           assert (answer["ok"], answer["bound"]) == (True, False)

Run: `uv run pytest -q tests/test_workspace.py` — Expected: FAIL (`bound` missing; the not-ok test passes
already).

### Step 2 — the bind

`lean_herdr/workspace.py`:

1. Directly before `def start_orchestrator(` insert:

       def _bind(kind: str) -> bool | None:
           """`orch`'s session bound to it, so its requests reach the cost store (spec B 5).

           `hooks.bind`'s answer, or None for a claude orchestrator: it has no session to bind.
           """
           if kind != "opencode":
               return None
           # On the call (spec 1.3): the keystroke imports this module for every press.
           from lean_herdr.providers import hooks

           return hooks.bind(ORCHESTRATOR_AGENT)

2. At the end of the docstring of `start_orchestrator`, below the paragraph on `providers_cfg` and
   `refresh_providers`, add the paragraph:

           Every `ok` result carries `bound` (spec B 5): an opencode orchestrator's session is
           bound to `orch` once it runs -- also one that ran already, started before this bind
           existed -- or `observe.collect` would never read its requests. True, bound; False, tried
           and failed; None, nothing to bind. `ok` never depends on it.

3. In the `already_running` result, below `"pane": str(running.get("pane_id") or "") or None,` insert
   `"bound": _bind(kind),`.
4. In the final `ok: True` result, below `"agent_id": agent_id,` (above `**extra,`) insert
   `"bound": _bind(kind),`.

Run: `uv run pytest -q tests/test_workspace.py tests/test_handlers.py` — Expected: PASS.

### Step 3 — check, commit

@call verify(lean_herdr/workspace.py tests/test_workspace.py)
@call py_gate(lean_herdr/workspace.py tests/test_workspace.py)
@call commit("lean_herdr/workspace.py tests/test_workspace.py", "feat(workspace): bind orch's session on every start and reuse, and report bound")
@phase-end

@phase "task-7"
## Task 7: B10 — the mimo models

**Files:** Modify `lean_herdr/llm.py`, `lean_herdr/opencode.py`, `lean_herdr/templates/config.toml`,
`README.md`, `tests/test_llm.py`, `tests/test_settings.py`; the copy and the lock (through `copies`). In
the variant M3 = no also `lean_herdr/providers/hooks.py`, `tests/providers/test_hooks.py`.

**Interfaces:** Produces `llm.DEFAULT_MODEL = "xiaomi/mimo-v2.6-flash"` — the floor of the generator's
chain, and of the judge's unless M3 = no; in that variant also
`llm.PREREVIEW_DEFAULT_MODEL = "z-ai/glm-5.3"`, the judge's own floor.

**Consumes:** Task 1 (M1, M2, M3 and their figures). Spec B §6.

@call recall_context("lean-herdr plan B, task 1: M1 M2 M3")

The figures themselves — M1's tags and prices, M2's tokens and cost, M3's rulings per run on both diffs
and its cost span — stand in the section "Measurements" at the head of this plan file: read it with
`ctx_read` before Step 1.

Rules out of Task 1, applied in this task:
- **M1 = flash: no** → Steps 1–3 drop everything on `DEFAULT_MODEL` (tests, `llm.py`, `opencode.py`,
  template `[llm]`, README :194), Step 3 and its M3 variant drop entirely, and the README paragraph of
  Step 4 loses its flash half (from "-- and `xiaomi/mimo-v2.6-flash`" to "(0.14/0.28)"); the rest of
  the task stands.
- **M1 = pro: no** → Step 4 drops the template's role lines, its test and the README recommendation.
- **M2 = no, smallest = E** → in Step 2 also `GENERATE_EFFORT = "E"` with its comment naming M2; `E`
  replaces `minimal` also in the template's `# effort = "minimal"` and `#   effort: --effort > effort >
  built-in "minimal"`, in README's "the built-in `minimal`" (Configuration) and "that one is the commit
  generator's `minimal`" (the judge's section), and in the `llm.py` comment of THE TWO CHAINS block that
  calls `[llm].effort` "the commit generator's `minimal`". In `tests/test_llm.py`,
  `test_generate_passes_the_measured_effort_by_default` asserts the literal: its
  `assert spy.json_body()["reasoning"] == {"effort": "minimal"}` becomes
  `assert spy.json_body()["reasoning"] == {"effort": llm.GENERATE_EFFORT}`, and `tests/test_llm.py` joins
  the `py_gate` paths of Step 5.
- **M3 = no** → Step 3 is the variant.

### Step 1 — tests first

`tests/test_llm.py`, at the end of the file append:

    def test_the_built_in_model_is_mimo_flash():
        """The floor of the generator's chain since plan B (spec B 10)."""
        assert llm.DEFAULT_MODEL == "xiaomi/mimo-v2.6-flash"

Variant M3 = no only — also append:

    def test_the_judge_keeps_glm_as_its_own_floor():
        """mimo-flash raised a false alarm on a clean diff (plan B, task 1, M3)."""
        assert llm.PREREVIEW_DEFAULT_MODEL == "z-ai/glm-5.3"

and (still variant M3 = no) in `test_the_judges_precedence_runs_all_six_levels` the last line
`assert judged(no_store)["model"] == llm.DEFAULT_MODEL` becomes
`assert judged(no_store)["model"] == llm.PREREVIEW_DEFAULT_MODEL`.

`tests/test_settings.py`, at the end of the file append:

    def test_the_template_suggests_mimo_pro_for_the_orchestrator_and_the_reviewer_alone():
        """Commented out: without a config every role keeps the server's default (spec B 10)."""
        template = Path(__file__).resolve().parents[1] / "lean_herdr" / "templates" / "config.toml"
        blocks = template.read_text(encoding="utf-8").split("\n\n")
        line = '# model = "openrouter/xiaomi/mimo-v2.6-pro"'
        suggested = sorted(block.splitlines()[0] for block in blocks if line in block)
        assert suggested == ["# [roles.orchestrator]", "# [roles.reviewer]"]

Run: `uv run pytest -q tests/test_llm.py tests/test_settings.py -k "mimo or glm_as_its_own"` — Expected:
FAIL.

### Step 2 — `llm.py` and `opencode.py`

`lean_herdr/llm.py`:

1. The comment above `DEFAULT_MODEL` and the constant become — `<M2 figures>` are Task 1's tokens in/out
   and cost, e.g. `420 tokens in, 35 out, $0.00074`:

       #: OpenRouter's slug, xiaomi/mimo-v2.6-flash since 2026-09-24 (spec B 10); z-ai/glm-5.3 before
       #: it (2026-09-19), google/gemini-3.8-flash first (the design, spec 2.2). On a rendered commit
       #: prompt mimo-v2.6-flash wrote a valid message: <M2 figures> (plan B, task 1, M2).
       #: The floor of the chain, never the decision: `models.auto.toml`, `[llm]` in
       #: .lean-ctx/lean-herdr/config.toml, `$LEAN_HERDR_LLM_MODEL` and the CLI flag
       #: beat it, in that rising order. See the precedence block below.
       DEFAULT_MODEL = "xiaomi/mimo-v2.6-flash"

2. In the comment above `GENERATE_EFFORT`, the sentence that starts `z-ai/glm-5.3` and ends `(2026-09-19:
   35 output tokens for a whole message).` (it spans two comment lines) is followed by a new comment line
   `#: So does xiaomi/mimo-v2.6-flash (2026-09-24, plan B, task 1, M2).` (M2 = no: the variant rule above
   instead.)

`lean_herdr/opencode.py`, docstring of `model_ref`: `openrouter/z-ai/glm-5.3` is provider `openrouter`,
model `z-ai/glm-5.3`. becomes `openrouter/xiaomi/mimo-v2.6-pro` is provider `openrouter`, model
`xiaomi/mimo-v2.6-pro`. (keep the line breaks within 100 columns).

### Step 3 — the judge's table

Normal case (M3 = yes): in the comment block above `PREREVIEW_EFFORT` (`#: MEASURED 2026-09-19 for the new
DEFAULT_MODEL…`), directly below the row `#:   gemini        low      all three, …` insert, with the M3
figures of Task 1:

    #: MEASURED 2026-09-24 for mimo, 3 runs per cell (plan B, task 1, M3), low only:
    #:   xiaomi/mimo-v2.6-flash  low  <faults named>, <reject every run|n of 3>  0 of 3  <cost span>

and the sentence `No false alarm on either model, so `low` stays.` becomes `No false alarm on any of the
three, so `low` stays.`

Variant (M3 = no):
1. Directly below `PREREVIEW_EFFORT = "low"` insert:

       #: The judge's own floor: mimo-v2.6-flash raised <n> false alarms of 3 on the clean diff at `low`
       #: (plan B, task 1, M3), so the judge stays on the model that raised none. The generator moved
       #: on alone -- a false alarm costs a builder round, a commit message costs nothing.
       PREREVIEW_DEFAULT_MODEL = "z-ai/glm-5.3"

   and the M3 row as above, with its rejects on the clean diff.
2. In `prereview()`, `fallback=DEFAULT_MODEL,` becomes `fallback=PREREVIEW_DEFAULT_MODEL,`; in the
   THE TWO CHAINS block the judge's last level `DEFAULT_MODEL` becomes `PREREVIEW_DEFAULT_MODEL`, and in
   the comment above `PREREVIEW_MODEL_ENV` the last level `DEFAULT_MODEL` likewise.
3. `lean_herdr/providers/hooks.py`, `_llm_models`: `from lean_herdr.llm import DEFAULT_MODEL` becomes
   `from lean_herdr.llm import DEFAULT_MODEL, PREREVIEW_DEFAULT_MODEL`, and
   `return sorted({generator, cfg.prereview_model or generator})` becomes
   `return sorted({generator, cfg.prereview_model or cfg.model or PREREVIEW_DEFAULT_MODEL})`.
4. `tests/providers/test_hooks.py`, `test_without_llm_keys_the_built_in_model_is_the_one_llm_consumer`
   becomes `test_without_llm_keys_the_two_built_in_models_are_the_llm_consumers`, its assertion:

           assert hooks.consumers(tmp_path, {}) == [
               Consumer(f"llm:{llm.DEFAULT_MODEL}", llm.DEFAULT_MODEL, None),
               Consumer(f"llm:{llm.PREREVIEW_DEFAULT_MODEL}", llm.PREREVIEW_DEFAULT_MODEL, None),
           ]

### Step 4 — template and README

`lean_herdr/templates/config.toml`:

1. `[llm]`: `# model = "z-ai/glm-5.3"              # the judge falls back to this` becomes
   `# model = "xiaomi/mimo-v2.6-flash"    # the judge falls back to this` (the comment stays in column 39).
2. `[roles.orchestrator]`: directly below the line `#                      # `dispatch orchestrator` still
   needs --model or this key` insert
   `# model = "openrouter/xiaomi/mimo-v2.6-pro"  # instead of "": tested, see README`.
3. `[roles.reviewer]`: directly below `#                      # blind spots is the whole point of the
   second pass` insert the same line.

`[roles.plan-reviewer]` stays `""`.

`README.md`:

1. In the judge's example block, `    model = "z-ai/glm-5.3"              # both` becomes
   `    model = "xiaomi/mimo-v2.6-flash"    # both`.
2. In "## Configuration", directly below the example block that ends with `[roles.plan-reviewer]` /
   `model = "<a different one>"` (above the paragraph on `shares_reviewed_model`), insert — tags and prices
   out of M1 when they differ from these:

       A tested pair on OpenRouter, as of 2026-09-24: `openrouter/xiaomi/mimo-v2.6-pro` for the
       orchestrator and the task reviewer -- two endpoints, `xiaomi/fp8` and `deepinfra/fp8`, at one
       price, 0.435/0.87 USD per million tokens in/out, both with `tools` and `reasoning` -- and
       `xiaomi/mimo-v2.6-flash` as the built-in `[llm]` model (0.14/0.28). The template carries the two
       role lines commented out; no role has a built-in model. Orchestrator and reviewer may share it:
       the shared-model warning is about a reviewer and the role it reviews.

@call copies()

Run: `uv run pytest -q tests/test_llm.py tests/test_settings.py tests/test_templates.py tests/providers/test_hooks.py`
— Expected: PASS.

### Step 5 — check, commit

@call verify(lean_herdr/llm.py lean_herdr/opencode.py lean_herdr/templates/config.toml README.md)

In the variant M3 = no, `lean_herdr/providers/hooks.py` and `tests/providers/test_hooks.py` join the
`py_gate` paths below.

@call py_gate(lean_herdr/llm.py lean_herdr/opencode.py tests/test_llm.py tests/test_settings.py)
@call commit("lean_herdr/llm.py lean_herdr/opencode.py lean_herdr/providers/hooks.py lean_herdr/templates/config.toml .lean-ctx/lean-herdr README.md tests/test_llm.py tests/test_settings.py tests/providers/test_hooks.py", "feat(llm): mimo-v2.6-flash is the built-in model; the template suggests mimo-v2.6-pro for orchestrator and reviewer")
@phase-end

@phase "task-8"
## Task 8: B6, B9 and the delivery — README, template header, the provider-choice spec

**Files:** Modify `README.md`, `lean_herdr/templates/config.toml` (and through `copies` its copy and the
lock), `docs/specs/2026-09-15-lean-herdr-anbieterwahl-design.md`.

**Consumes:** Tasks 2–7. Spec B §3 (B6), §5 (B9), §8.

The spec text is German (`AGENTS.md`: everything under `docs/`); README and template stay English.

### Step 1 — README, "## Choosing the provider"

1. The numbered list (three items, from `1. filters:` to `…more than prompt prices do.`) becomes:

       1. filters: the consumer's must-have parameter (`tools` for a role, `reasoning` for `[llm]`)
          and a quantization out of `quantizations`;
       2. thresholds, each off at 0: `min_uptime` (over 30 minutes and over a day),
          `min_throughput_p50`, `max_latency_p50_s` -- a threshold with nothing measured to compare
          is not met;
       3. health: an endpoint under 95 % uptime -- the worse of the two windows -- is `degraded` and
          leaves the order while a healthier one is left; with none left, every endpoint stays.
          OpenRouter's `status` is no health measure here, only a tie-break;
       4. the blended price of those requests in dollars per million tokens, with every price
          override that holds for a request (`min_prompt_tokens`, UTC hours and weekdays). Cache
          prices count, and they differ between providers more than prompt prices do;
       5. the score: that price over the endpoint's tok/s to the power of the consumer's
          `speed_weight`. An endpoint without a throughput counts as the slowest one measured; with
          none measured, the price decides alone.

2. The paragraph from `The cheapest survivor leads` to `…change. It is kept per role and model -- every`
   becomes — its sentence on how the order is kept (`It is kept per role and model …`) continues as before:

       The best score leads `provider.order` (an equal score goes by OpenRouter's `status`, then by
       tag), the rest follow, and `allow_fallbacks` stays on -- OpenRouter may still fall back to a
       degraded endpoint. `speed_weight` is a table per consumer: a role's name, `llm` for both `[llm]`
       models, `default` for every other role. Built in:

           [providers]
           speed_weight = { orchestrator = 1.0, default = 0.5, llm = 0.0 }

       A key you set replaces that one value -- `speed_weight = { reviewer = 1.0 }` changes the
       reviewer alone -- so `default` and `llm` are no names for a role of your own. Every step of the
       orchestrator holds up the whole run; a worker's speed counts, and so does its price; a commit
       message is short, and the price decides. At weight 0 the ranking is the price alone.

       The leader changes when it fails a filter, a threshold or the health check; else, at weight
       0, when a cheaper endpoint is at most `switch_tolerance` slower in tok/s and in latency, and
       above 0 when an endpoint scores at least `switch_tolerance` better -- latency does not count
       there, tok/s are in the score already. The places behind it and what `[providers]` adds to the
       order are rewritten whenever they change. It is kept per role and model -- every

3. Directly below the three-line block `lean-herdr providers list | check | apply` insert:

       `apply` names per consumer what it did: `switched` -- a new leader or the first target order,
       with `from` and `to` --, `reordered` -- the leader stayed, the places behind it or what
       `[providers]` adds changed --, `repriced` -- order and leader as before, but the leader's
       predicted price moved by 1 % or more: the stored price follows, no file is written -- or
       `unchanged`; every entry carries the `predicted_price` stored now. `dispatch` and
       `workspace up` carry the same reason (`providers.refresh`, `providers_llm`).

### Step 2 — README, "## Checking the prediction"

1. In the bullet on a bound worker session, the sentence `Sessions no order bound -- interactive opencode,
   the orchestrator, an order that ended before its session was seen -- are not collected;` becomes:

       `workspace up` and the keystroke bind the orchestrator's session the same way, one that runs
       already included (`bound` in their answer). Sessions nothing bound -- interactive opencode, an
       order that ended before its session was seen -- are not collected;

2. In the bullet list below "From `min_samples` observations on:", the last bullet `the own tok/s median
   replaces OpenRouter's p50 in the throughput threshold and the switch rule.` becomes `the own tok/s
   median replaces OpenRouter's p50 in the throughput threshold, the score and the switch rule.`
3. The paragraph starting `` `lean-herdr providers list` shows per endpoint `mix_price`, `effective_price`, ``
   becomes (its sentences from `` `check` carries the same warnings. `` on stay as they are):

       `lean-herdr providers list` shows per endpoint `mix_price`, `effective_price`, `score`,
       `cost_factor`, `n_cost`, `tps_openrouter`, `perf_requests`, `tps_own`, `n_tps`,
       `fallback_share`, `discount`, `discount_since` and `unknown_override`, and per consumer
       `speed_weight` -- the weight its scores were built with, 0 when none of its endpoints has a
       throughput --, `activity` (`ok`, `no_management_key`, `activity_failed`) and `warnings`:
       `cost_drift`, `tps_drift`, `fallback_share` and `discount_ended`, against `drift_warn` and
       `fallback_warn`. `check` shows `score_target` and `score_candidate` beside `predicted_price`
       and `price_now`: above weight 0, `would_switch` follows the score.

4. Directly before `## What else ships here` insert:

       ### Where the costs come from

       - `llm generate` and the pre-review: the real cost of every request, as OpenRouter answers it
         (`usage.cost`).
       - opencode roles, the orchestrator among them: an estimate per request, out of its tokens and
         the price of that moment. opencode.db keeps no generation id, so there is no per-request bill
         for them; `actual_cost` stays empty on their rows, and the real cost arrives only as a day's
         bill from `/activity`.
       - `/activity` needs `$OPENROUTER_MANAGEMENT_KEY`, holds finished UTC days only -- today never
         has a row -- and is fetched at most once a day.

### Step 3 — README, "### After an update"

Directly below the paragraph ending `…see [A cheaper role for mechanical work](#a-cheaper-role-for-mechanical-work).`
insert:

    The provider choice weighs speed now: every project with `[providers].auto` or a `providers
    apply` ranks by score -- the orchestrator at weight 1, every other role at 0.5, the `[llm]` models
    at 0 -- and an endpoint under 95 % uptime leaves the order while a healthier one is left. Back to
    the price alone:

        [providers]
        speed_weight = { orchestrator = 0.0, default = 0.0 }

    `providers apply` answers `switched`, `reordered`, `repriced` or `unchanged`; `written` is gone,
    so a script that reads its JSON reads the new reasons.

### Step 4 — the template header

`lean_herdr/templates/config.toml`, in the comment above `# [providers]`: the line
`# OpenRouter itself demotes an endpoint under 95 % uptime. Off by default --` becomes the two lines

    # An endpoint under 95 % uptime leaves the order while a healthier one is
    # left, and tok/s count per `speed_weight` below. Off by default --

@call copies()

### Step 5 — the provider-choice spec, v1.8

`docs/specs/2026-09-15-lean-herdr-anbieterwahl-design.md`:

1. The title's `Design v1.7` becomes `Design v1.8`; in the line `**Stand:**` insert `, v1.8 2026-09-24`
   after `v1.7 2026-09-19`.
2. Directly below the paragraph `**Änderung v1.7** …` (it ends `gemessen (§15).`) insert:

       **Änderung v1.8** (`2026-09-24-lean-herdr-lauf-befunde-b-design.md`, nach dem FastAPI-Lauf): Die
       Rangliste sortiert nach `score = effektiver Mischpreis / tps^w` statt nach dem Preis allein; `w`
       kommt je Verbraucher aus `[providers].speed_weight` (eingebaut `orchestrator = 1.0`,
       `default = 0.5`, `llm = 0.0`), `w = 0` ergibt die bisherige Reihenfolge (D33, D34). Ein Endpoint
       unter 95 % Uptime fällt als `degraded` aus der Order, solange ein gesunder übrig bleibt (D35,
       §6.3 Schritt 7). Bei `w > 0` wechselt die Spitze über eine Score-Hysterese (§6.4). `refresh`
       meldet `switched`, `reordered`, `repriced` oder `unchanged` statt `written`; `repriced` schreibt
       `predicted_price` und `mix_json` ab 1 % Abweichung (§6.4, §8). D23 bleibt.

3. Table §1.2: at the end of row D5 append ` Seit v1.8 nach Score (D33).`; at the end of row D9 append
   ` Bei `w > 0` seit v1.8 nach Score (§6.4).`; at the end of row D23 append
   ` Bestätigt in `2026-09-24-lean-herdr-lauf-befunde-b-design.md` (B6): kein Warnwert wirkt auf den Score.`;
   directly below row D32 insert:

       | D33 | Die Rangfolge geht nach `score = effektiver Mischpreis / tps^w` mit `tps` = effektiver Durchsatz (§7.3). Ein fehlender oder nicht positiver tps-Wert zählt als der niedrigste bekannte unter den Kandidaten; hat keiner einen, gilt `w = 0`. `w = 0` ergibt die Sortierung nach Preis bitgenau. |
       | D34 | `w` kommt je Verbraucher aus `[providers].speed_weight`: sein Rollenname, dann `llm` für jeden `llm:`-Verbraucher, dann `default`. Eingebaut `orchestrator = 1.0`, `default = 0.5`, `llm = 0.0`; Einträge des Nutzers ersetzen einzelne Werte. |
       | D35 | Weicher Gesundheitsfilter: Ein Kandidat, dessen kleinerer vorhandener Wert von `uptime_30m` und `uptime_1d` unter 95 liegt, fällt als `degraded` heraus, solange ein nicht degradierter übrig bleibt; sonst bleiben alle. Die Schwelle ist fest eingebaut, `status` bleibt reiner Tie-Break. |

4. §6.3, the first line of step 7 `7. **Ergebnis:** aufsteigend nach effektivem Mischpreis, gleicher Preis
   nach `status` absteigend` becomes (the continuation `(0 vor −2 vor −5, …` stays):

       7. **Ergebnis:** Ein Kandidat, der Schritt 2 und 3 besteht, fällt als `degraded` heraus, wenn der
          kleinere vorhandene Wert von `uptime_30m` und `uptime_1d` unter 95 liegt, solange ein nicht
          degradierter übrig bleibt; sonst bleiben alle (nie `no_candidate`, D35). Für die übrigen gilt
          `score = effektiver Mischpreis / tps^w` (D33, D34). Aufsteigend nach Score, gleicher Score
          nach `status` absteigend

5. §6.4: the bullet `- `soll.top_tag` besteht Filter oder Schwellen nicht mehr → wechseln;` becomes
   `- `soll.top_tag` besteht Filter oder Schwellen nicht mehr oder ist `degraded` → wechseln;`; the bullet
   starting `- sonst wechseln, wenn effektiver Mischpreis(kandidat)` starts `- sonst bei `w = 0` wechseln,
   wenn effektiver Mischpreis(kandidat)` instead, its last line ends `…schon bestanden);` (semicolon), and
   below it add:

       - sonst bei `w > 0` wechseln, wenn `score(kandidat) ≤ (1 − t)·score(soll.top_tag)`; die Latenz
         zählt dann nicht, tps steckt schon im Score.

   Directly below the paragraph `Ohne Wechsel bleibt die Spitze, …` (it ends `…seine `load_log`-Zeile.`)
   insert:

       `refresh` meldet in dieser Reihenfolge, was es getan hat: `switched` (keine Zeile oder Wechsel),
       `reordered` (Spitze gleich, `provider`-Objekt anders), `repriced` (beides gleich, aber
       `predicted_price` der Spitze weicht um mindestens 1 % ab oder fehlte: nur die Zeile mit
       `predicted_price` und `mix_json`, keine Datei, keine `load_log`-Zeile, `written_at` bleibt) oder
       `unchanged`. Die Schwelle von 1 % hält eine neue Session, die den Mix nur wenig verschiebt, vom
       Schreiben ab.

6. §8, the row `| Soll gewechselt oder neu | `written` | Zeile und Config-Datei geschrieben |` becomes:

       | Soll gewechselt oder neu | `switched` | Zeile und Config-Datei geschrieben; bei `llm:` die `load_log`-Zeile |
       | Spitze gleich, `provider`-Objekt anders | `reordered` | Zeile und Config-Datei geschrieben, `written_at` bleibt |
       | Spitze und Objekt gleich, Preis um ≥ 1 % bewegt | `repriced` | nur die Zeile (`predicted_price`, `mix_json`) |

Run: `uv run pytest -q tests/test_settings.py tests/test_templates.py tests/test_language.py` — Expected:
PASS.

### Step 6 — check, commit

@call verify(README.md lean_herdr/templates/config.toml docs/specs/2026-09-15-lean-herdr-anbieterwahl-design.md)
@call commit("README.md lean_herdr/templates/config.toml .lean-ctx/lean-herdr docs/specs/2026-09-15-lean-herdr-anbieterwahl-design.md", "docs: the score, the speed weight, degraded endpoints, the apply reasons and where the costs come from")
@phase-end

@phase "task-9"
## Task 9: acceptance

**Files:** none, except for a finding.

**Consumes:** Tasks 1–8. Spec B §9.

1. Run: `uv run pytest -q` — Expected: PASS.
2. Run: `uv run ruff check .` — Expected: no findings.
3. Run: `uv run ruff format --check .` — Expected: no file to format.
4. Run: `uv run ty check` — Expected: no findings.
5. LOC:

@call loc("providers/rank settings workspace llm providers/cli")

   Expected: every number ≤ 800 and `providers/rank` ≤ 600 (measured on the prototype: 459, 466, 307,
   477 ± the few lines of Task 7, 266). Name the numbers beside Task 1's baseline in the report.
6. The section "Measurements" at the head of this plan carries no line ending `: open` any more:
   `ctx_search` with the pattern `^- (M[1-4] |Production LOC).*: open$` in this file. Expected: no match.
7. Run (in the worktree root): `uv run lean-herdr providers list` — Expected: one JSON line with
   `"ok": true`; every consumer carries `speed_weight`, every endpoint `score` (`null` for an excluded one).
   The `llm:` consumer names the model of Task 7. Without a key `reason` is `no_key` and the fields are
   there all the same. It writes no target order, but it runs against the operator's real store and key:
   it fetches endpoints into the stock and collects observations, as every `providers list` does.
8. Run: `git status --porcelain` — Expected: empty. The copies of `copies` are committed, and no
   `/tmp/lh-*` file lies in the repository.
9. Spec check: each of B1–B10 has a commit of this plan (B6 and B9 in Task 8's), B11 is Task 1's
   measurement commit. One line per B with its commit in the report.

What the next run shows is not this plan's acceptance (spec B §9): the orchestrator on the faster endpoint,
no endpoint under 95 % at the top while a healthy one is there, rows for `orch` in `request_obs`, and
`apply` telling a switch from a new price.

@call review_change()
@call remember_decision("lean-herdr plan B done: ranking by score = effective_price / tps^w, w per consumer from [providers].speed_weight (orchestrator 1.0, default 0.5, llm 0.0; w = 0 is the old price ranking), score hysteresis above 0; endpoints under 95 % uptime leave the order as degraded while a healthy one is left; refresh answers switched/reordered/repriced/unchanged (repriced from 1 %), apply names from/to/predicted_price; start_orchestrator binds orch and reports bound; DEFAULT_MODEL xiaomi/mimo-v2.6-flash, template suggests mimo-v2.6-pro for orchestrator and reviewer.")
@phase-end
