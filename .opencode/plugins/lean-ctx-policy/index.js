/**
 * Runs the existing lean-ctx policy hooks under opencode 2.
 *
 * The adapter only translates the protocol -- it decides nothing. A rule
 * exists exactly once, in the Python scripts Claude Code already runs.
 *
 * A default export without opencode's own import: `Plugin.define` from
 * `@opencode/plugin` carries types only, and a bare import would keep `node`
 * from loading this file in tests/test_policy_adapter.py. opencode 2 loads a
 * local plugin only as a directory, hence `lean-ctx-policy/index.js`.
 * Measured against opencode 2.1.3 (plan opencode-v2, M7).
 */
import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";

const TIMEOUT_MS = 5000;

/**
 * Where a hook script may live, most specific first.
 *
 * LEAN_HERDR_HOOKS_DIR is authoritative when set -- an explicit override
 * means "look there and nowhere else". Otherwise the project's own
 * `.claude/hooks` wins over the home directory, so a checkout can carry its
 * policy with it instead of depending on one shared home.
 */
function hookDirs(root) {
  const override = process.env.LEAN_HERDR_HOOKS_DIR;
  if (override) return [override];
  const dirs = [];
  if (root) dirs.push(join(root, ".claude", "hooks"));
  dirs.push(join(homedir(), ".claude", "hooks"));
  return dirs;
}

/** First directory that actually holds `script`, or null. */
function findHook(script, root) {
  for (const dir of hookDirs(root)) {
    const path = join(dir, script);
    if (existsSync(path)) return path;
  }
  return null;
}

/** `event.tool` (lower-cased) -> the scripts in charge, in this order. */
const SCRIPTS = {
  read: ["read-search-discipline.py"],
  grep: ["read-search-discipline.py"],
  glob: ["read-search-discipline.py"],
  shell: ["bash-enforce-ctx-shell.py", "lean-ctx-policy-guard.py"],
  edit: ["edit-tool-discipline.py", "lean-ctx-policy-guard.py"],
  write: ["edit-tool-discipline.py", "lean-ctx-policy-guard.py"],
};

/**
 * `event.tool` -> the `tool_name` the Python hooks know from Claude Code's
 * payload, so no hook changes. A name not listed passes through as it is.
 */
const HOOK_NAMES = { shell: "bash" };

/** Whether `execute.before` may replace `event.input` (M7). */
const INPUT_REPLACEABLE = true;

function note(text) {
  process.stderr.write(`[lean-ctx-policy] ${text}\n`);
}

/** Run one hook. Returns its decision or null. */
function runHook(script, payload, root) {
  return new Promise((resolve) => {
    const path = findHook(script, root);
    if (path === null) {
      note(`${script} is missing -- the tool runs through`);
      return resolve(null);
    }
    let child;
    try {
      child = spawn("python3", [path], { stdio: ["pipe", "pipe", "pipe"] });
    } catch (err) {
      note(`python3 not startable (${err.message}) -- the tool runs through`);
      return resolve(null);
    }
    let out = "";
    let err = "";
    const timer = setTimeout(() => {
      child.kill("SIGKILL");
      note(`${script} did not answer within ${TIMEOUT_MS} ms -- the tool runs through`);
      resolve(null);
    }, TIMEOUT_MS);

    child.stdout.on("data", (b) => (out += b));
    child.stderr.on("data", (b) => (err += b));
    child.on("error", (e) => {
      clearTimeout(timer);
      note(`${script}: ${e.message} -- the tool runs through`);
      resolve(null);
    });
    // A hook that exits before draining stdin gives us EPIPE. Unhandled,
    // that is a fatal 'error' event -- it would take the whole session down,
    // which is the one thing this adapter must never do.
    child.stdin.on("error", () => {});
    child.on("close", (code) => {
      clearTimeout(timer);
      let decision = null;
      let parsed = false;
      try {
        decision = JSON.parse(out)?.hookSpecificOutput ?? null;
        parsed = true;
      } catch {
        parsed = false;
      }
      // Failing open is the design; failing open in silence is not. A
      // non-zero exit or unusable output means the tool just ran unguarded.
      if (code !== 0 || (out.trim() && !parsed)) {
        const first = err.trim().split("\n")[0];
        note(
          `${script} exit ${code}${first ? `: ${first}` : ", no usable answer"}` +
            " -- the tool runs through",
        );
      }
      resolve(decision);
    });
    child.stdin.write(JSON.stringify(payload));
    child.stdin.end();
  });
}

/** Feed `lean-ctx hook observe`. Result-free and always without consequence. */
function observe(payload) {
  return new Promise((resolve) => {
    let child;
    try {
      child = spawn("lean-ctx", ["hook", "observe"], {
        stdio: ["pipe", "ignore", "ignore"],
      });
    } catch (err) {
      note(`lean-ctx not startable (${err.message}) -- not observed`);
      return resolve();
    }
    const timer = setTimeout(() => {
      child.kill("SIGKILL");
      resolve();
    }, TIMEOUT_MS);
    child.on("error", () => {
      clearTimeout(timer);
      resolve();
    });
    child.on("close", () => {
      clearTimeout(timer);
      resolve();
    });
    child.stdin.on("error", () => {});
    child.stdin.write(JSON.stringify(payload));
    child.stdin.end();
  });
}

/** The `event.tool` (lower-cased) and the name a Python hook gets for it. */
function hookName(event) {
  const tool = String(event?.tool || "").toLowerCase();
  return [tool, HOOK_NAMES[tool] ?? tool];
}

export default {
  id: "lean-herdr.lean-ctx-policy",
  async setup(ctx) {
    // The repository root, not the working directory: a repo-local hook set
    // belongs to the checkout, not to whatever subdirectory a tool runs in.
    const root = ctx?.location?.project?.directory ?? ctx?.location?.directory ?? process.cwd();
    const cwd = ctx?.location?.directory ?? root;

    ctx.tool.hook("execute.before", async (event) => {
      const [tool, name] = hookName(event);
      for (const script of SCRIPTS[tool] ?? []) {
        const decision = await runHook(
          script,
          {
            tool_name: name,
            tool_input: event.input ?? {},
            cwd,
            session_id: event.sessionID ?? null,
          },
          root,
        );
        if (decision?.permissionDecision === "deny") {
          // Throwing blocks the tool call; opencode shows the reason as a tool
          // error. The turn continues -- never a session abort.
          throw new Error(
            decision.permissionDecisionReason || `[lean-ctx-policy] ${name} is blocked`,
          );
        }
        if (decision?.updatedInput) {
          if (INPUT_REPLACEABLE) {
            event.input = { ...(event.input ?? {}), ...decision.updatedInput };
          } else {
            note(`${script} rewrote ${name}'s input -- opencode cannot take it, ignored`);
          }
        }
      }
    });

    ctx.tool.hook("execute.after", async (event) => {
      // `lean-ctx hook observe` feeds cache and ledger with what the tool
      // actually did -- the same payload shape as PostToolUse on Claude. It
      // decides nothing, prints nothing and exits 0.
      const [, name] = hookName(event);
      await observe({
        tool_name: name,
        tool_input: event.input ?? {},
        tool_response:
          event.status === "completed"
            ? (event.result ?? {})
            : { error: event.error?.message ?? String(event.error ?? "") },
        cwd,
        session_id: event.sessionID ?? null,
      });
    });

    ctx.permission.hook("evaluate", async (event) => {
      // The second net behind default-deny (V2): no human sits at a worker
      // pane, and asking means hanging. A configured `deny` never gets here.
      if (event.effect === "ask") {
        event.effect = "deny";
        event.message = "[lean-ctx-policy] no human sits at a worker pane";
      }
    });
  },
};
