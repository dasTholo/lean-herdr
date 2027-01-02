@lean-md
consumer: ai
crp: compact

@var test_cmd default="uv run pytest" desc="project test runner command"
@var lint_cmd default="uv run ruff check" desc="project lint gate"
@import .lean-ctx/lean-md/herdr-recipes /

# The Obsidian plugin `lean-herdr`: paste once, paths as links, files to read — lean-herdr plan

Spec: `docs/specs/2027-01-02-terminal-plugin-design.md`

## Goal

An Obsidian plugin of our own, `lean-herdr`, works in the terminal of the plugin Herdr Mission Control
(`herdr-obs`): Ctrl+Shift+V pastes a text exactly once and protected, and a click on the path of a file shows
that file in Obsidian, inside the vault and outside of it. `lean-herdr obsidian install` copies the plugin into
the vault. Cards: `a-4` and `a-8`.

## Architecture

- `lean_herdr/obsidian/` holds the plugin, `manifest.json` and `main.js`: plain JavaScript, no build, no packages.
  Functions that know nothing of Obsidian come first in `main.js`, then one class per part.
- Task 1 (spec 2, 3): `TerminalPart` finds the terminals of `herdr-obs` and looks after pasting. With it come the
  tests' own small Obsidian, `tests/obsidian_harness.js`, and `tests/obsidian_node.py`, which runs it with `node`.
- Task 2 (spec 4.1 to 4.5, 4.7, 4.8): the text of a terminal by panes and rows, `VaultNames` for the known
  files, `PathLinks` as xterm's link provider, `PathPart` to open a file.
- Task 3 (spec 4.6, 4.9, 5): `fileFrom` and `Disk` for paths outside the vault, a Markdown reader of our own,
  `FileTab` and `FilePart` for the tab to read only.
- Task 4 (spec 6.1 to 6.5, 6.7): `lean_herdr/workspace/obsidian.py` with `lean-herdr obsidian install` and the line
  of `workspace check`; README and INSTALL.
- Task 5 (spec 6.6): the guard and the role files keep every agent off that command.

The terminal and the file view are parts of their own, started by one line in the plugin class. A file tree for
repositories comes later (card `b-15`). Nothing of it is built here.

The code below was built and tested as a whole on the commit this branch starts from, each task on the state the
task before left. All of it stands here as diffs, new files too. The reading of rows, wide characters and wraps
was also run once against the buffer of the real xterm 6.0.0, the version `herdr-obs` 0.3.2 uses.

**Protected files.** Task 5 alone changes some. `plan land` asks for the human's approval before it lands them:

- `lean_herdr/safety/guard.py`: refuses `lean-herdr obsidian` for every role.
- `lean_herdr/templates/claude/` `builder.json`, `orchestrator.json`, `plan-reviewer.json`, `plan-writer.json`,
  `reviewer.json`: one `deny` line each.
- `.lean-ctx/lean-herdr/claude/`: the same line in the five copies and in `lite.json`.
- `.lean-ctx/lean-herdr/templates.lock.json`: the digests of those five.

**What only the human can check in Obsidian**, after the planning session has installed the plugin there. No task
does any of it:

1. Ctrl+Shift+V inserts two lines of text exactly once, in a shell and in Claude Code.
2. A click on `Lean-Herdr Todo.md` opens the note.
3. A click on a path that runs over the end of a row opens the right file.
4. A click on an absolute path or one with `~/` outside the vault shows the file in a tab of Obsidian: once in
   `Write(~/Scripts/…)`, once in the middle of a sentence, once in the output of a shell.

The tests cannot see these either, so a look at them belongs to point 4: how the tab looks in the theme, that the
jump to a line lands on it, and that the button opens the file manager.

**For later.** `main.js` has 797 production lines, and the limit is 800. The file tree of `b-15` does not fit in any
more; its spec has to say how the plugin is split without a build step.

@phase "constraints"
## Global Constraints

For the whole run, for every builder and every reviewer. From the order:

- The target branch is `dev`, never `main`. Nobody pushes, nobody merges, nobody uses `--force`.
- The id and the name of the Obsidian plugin are `lean-herdr`. Terminal and file view are separate parts, because a
  file tree for repositories follows later (card `b-15`). Build none of that file tree now.
- **Nobody installs or activates the plugin in the real vault of the human during this run**, neither by command nor
  by hand, and nobody writes below its `.obsidian/`. Tests use a vault of their own. The planning session installs the
  plugin after the merge; that is no step of any task.
- Take no code from other Obsidian plugins. This project is under the MIT license.
- The repository is public. Write Noo-Kugel / noo-kugel for the project whose name `lean-herdr scan` calls private,
  in files and in commit messages.
- `uv run pytest` runs on 16 processes through pytest-xdist: no test depends on another test or shares a fixed port
  or folder.
- Nobody sets `LEAN_HERDR_AGENT` or `LEAN_HERDR_ROLE` by hand. Tests set and delete them through `monkeypatch` alone.
- Every report names each change to a protected file with its path, the test counts, and every minor with file and
  line.

Safety:

- Nobody skips a git hook: no `--no-verify`, no `--no-hooks`, no `SKIP=`, no other `core.hooksPath`.
- Nobody runs `lean-herdr workspace up` by hand.
- Do not run `lean-herdr obsidian …`, `lean-herdr board …` or `lean-herdr dispatch …` to try something out, neither the
  installed one nor through `uv run`: they work on the real vault, the real board and the real order log. Every trial
  is a test.
- The installed lean-herdr runs this run. Do not reinstall it to try the change: the tests call the code of your
  worktree through `uv run`.
- Tests use only a vault in a temporary directory. They start neither Obsidian nor Herdr nor `claude` and use no
  network.
- A test gate of the project Noo-Kugel can block test runs on this machine for up to an hour. Waiting for it is fine,
  bypassing it is not. While you wait, write a progress note that names the gate and repeat it every 10 minutes.
- Anything odd or broken in the workflow itself is reported in the order at once, with `lean-herdr report note` or
  `ask`, and not worked around silently.

From the spec:

- The plugin runs on the desktop only, keeps no settings, uses no network, needs no package and changes no file. It
  reads the content of a file only after a click, and only for its own view.
- No file is ever executed or handed to another program to open.
- `herdr-obs` itself stays as it is.
- Every point of the sections 2.4, 2.5, 3, 4, 5 and 6 has a test.
- No file under `lean_herdr/` goes above 800 production lines (blank and comment lines do not count). Measured with
  the code below: `main.js` 797, `workspace/obsidian.py` below 150. Whoever adds a line to `main.js` takes one out.
- Everything outside `docs/` is English, the texts of the plugin and the test names too.

How to work:

- lean-ctx may black out or shorten a text when it shows it. So the plan file itself counts, never what the brief
  shows: take every block of code from `docs/lean-md/plans/obs-plugin.lmd.md` in your worktree.
- Take the code over exactly, all of it; do not retype it. This script applies the diffs of one step out of this file.
  Save it as `take_over.py` in a directory outside the repository and call it in the root of your worktree:
  `python3 <dir>/take_over.py docs/lean-md/plans/obs-plugin.lmd.md <task> <step>`.

      import re, subprocess, sys
      from pathlib import Path

      plan, task, step = sys.argv[1:]
      text = Path(plan).read_text(encoding="utf-8")
      body = text.split(f'\n@phase "task-{task}"\n')[1].split("\n@phase-end")[0]
      body = re.split(r"(?m)^### Step \d.*\n", body)[int(step)]
      for block in re.findall(r"(?m)^    diff --git .*\n(?:    .*\n)+", body):
          diff = "".join(line[4:] for line in block.splitlines(keepends=True))
          subprocess.run(["git", "apply", "-"], input=diff, text=True, check=True)
          print("changed", diff.split()[3][2:])

- By hand: every diff stands here indented by four spaces, take these four off every line. The lines around a change
  are the anchor, the line numbers are only a hint.
- Apply step 1, run the tests it names and see them fail. Then apply step 2.
- The tests of the plugin skip themselves where `node` is missing. In this run a skip is no pass: `uv run pytest -q -rs
  tests/test_obsidian_terminal.py` has to show none. If it does, `lean-herdr report ask`.
- If a block does not fit or a test contradicts it, do not work around it: fix an obvious slip and name it in your
  report, otherwise `lean-herdr report ask`.
- ruff knows no JavaScript: `main.js` and `obsidian_harness.js` are in no gate line. Keep their lines within 100
  characters.
- Do not touch `.lean-ctx/lean-md/`, `.lean-ctx/lean-herdr/briefs/` or `lean_herdr/templates/briefs/`: `plan check`
  refuses a branch that changes what it is checked with.
- `uv run ty check` and `uv run ruff format --check` belong to the gate of every task, beside the commands its last
  lines name.
@phase-end

@phase "lanes"
## Lanes

@call lane(core, "")
@phase-end

@phase "task-1"
@call route(implement, core, "lean_herdr/obsidian/main.js lean_herdr/obsidian/manifest.json tests/obsidian_harness.js tests/obsidian_node.py tests/test_obsidian_terminal.py")
## Task 1: find the terminal and paste once (spec sections 2 and 3)

**Interfaces — Produces:**

- `lean_herdr/obsidian/main.js`: the class `TerminalPart` with `views()`, `terminalOf(view)`, `terminalAt(target)`,
  `scan()`, `watch(win)` and `unload()`; the plugin class starts the parts. `module.exports.logic` is for the tests.
- `tests/obsidian_node.py`: `node(tmp_path, body)` runs JavaScript with `obsidian()` of `tests/obsidian_harness.js`.

How it works, checked in the source of `herdr-obs` 0.3.2 and xterm 6.0.0: `herdr-obs` writes the clipboard into the
terminal on Ctrl+Shift+V and does not stop the browser, which pastes the same text again. The plugin listens on the
window in the capture phase, so before both, and hides that one key from `herdr-obs`. The browser's paste stays. It
goes through xterm, which protects it.

Decisions:

- The filter of 3.3 applies to every paste that reaches the terminal, by key, by menu or by the middle button: the
  danger is the text, not the key.
- The characters that turn the direction of writing are U+202A to U+202E and U+2066 to U+2069.
- A view that opens has no terminal for a moment. So the plugin waits five seconds before it reports an unknown
  `herdr-obs`, once per start.
- Windows of their own (a tab moved out of the main window) count too.

### Step 1 — tests

After this step `uv run pytest -q tests/test_obsidian_terminal.py` fails: the plugin is not there.

`tests/obsidian_harness.js`:

    diff --git a/tests/obsidian_harness.js b/tests/obsidian_harness.js
    new file mode 100644
    index 0000000..62de0cb
    --- /dev/null
    +++ b/tests/obsidian_harness.js
    @@ -0,0 +1,333 @@
    +"use strict";
    +
    +// What the plugin meets in Obsidian, as far as it uses it: the module `obsidian`, a window, a
    +// few elements, herdr-obs with its terminal, and xterm's rules for keys, pasting and links.
    +
    +const fs = require("node:fs");
    +const path = require("node:path");
    +
    +const MAIN = path.join(__dirname, "..", "lean_herdr", "obsidian", "main.js");
    +const WIDE = /\p{Extended_Pictographic}|[\u3000-\u9fff\uac00-\ud7af]/u;
    +
    +class Element {
    +  constructor(tag, cls = "") {
    +    Object.assign(this, { tag, cls, children: [], parent: null, style: {}, text: "" });
    +    Object.assign(this, { title: "", scrollTop: 0, handlers: {}, attributes: {} });
    +    this.box = { top: 0, height: 0 };
    +  }
    +  get textContent() {
    +    return this.text + this.children.map((c) => c.textContent).join("");
    +  }
    +  set textContent(value) {
    +    this.children = [];
    +    this.text = value;
    +  }
    +  append(...nodes) {
    +    for (const node of nodes) {
    +      const child = typeof node === "string" ? new Element("#text") : node;
    +      if (typeof node === "string") child.text = node;
    +      child.parent = this;
    +      child.ownerDocument = this.ownerDocument;
    +      this.children.push(child);
    +    }
    +  }
    +  replaceChildren(...nodes) {
    +    this.children = [];
    +    this.text = "";
    +    this.append(...nodes);
    +  }
    +  setAttribute(name, value) {
    +    this.attributes[name] = value;
    +  }
    +  addEventListener(type, handler) {
    +    this.handlers[type] = handler;
    +  }
    +  getBoundingClientRect() {
    +    return this.box;
    +  }
    +  all() {
    +    return this.children.flatMap((child) => [child, ...child.all()]);
    +  }
    +  contains(other) {
    +    return other === this || this.all().includes(other);
    +  }
    +  closest(selector) {
    +    if (`.${this.cls}` === selector) return this;
    +    return this.parent ? this.parent.closest(selector) : null;
    +  }
    +  querySelector(selector) {
    +    return this.all().find((child) => `.${child.cls}` === selector) ?? null;
    +  }
    +}
    +
    +class Window {
    +  constructor() {
    +    this.listeners = [];
    +    this.document = { defaultView: this, createElement: (tag) => this.element(tag) };
    +  }
    +  element(tag, cls) {
    +    const element = new Element(tag, cls);
    +    element.ownerDocument = this.document;
    +    return element;
    +  }
    +  addEventListener(type, handler, capture) {
    +    this.listeners.push({ type, handler, capture });
    +  }
    +  removeEventListener(type, handler, capture) {
    +    this.listeners = this.listeners.filter(
    +      (one) => one.type !== type || one.handler !== handler || one.capture !== capture,
    +    );
    +  }
    +  // The capture phase at the window. False: the event goes no further.
    +  capture(type, event) {
    +    event.stopped = event.prevented = false;
    +    event.stopPropagation = event.stopImmediatePropagation = () => (event.stopped = true);
    +    event.preventDefault = () => (event.prevented = true);
    +    for (const one of [...this.listeners]) {
    +      if (one.type === type && one.capture === true) one.handler(event);
    +    }
    +    return !event.stopped;
    +  }
    +}
    +
    +// One cell for each character, two for a wide one; a combining mark joins the cell before it.
    +function cells(text) {
    +  const row = [];
    +  for (const char of text) {
    +    if (/\p{M}/u.test(char) && row.length) row[row.length - 1].chars += char;
    +    else if (WIDE.test(char)) row.push({ chars: char, width: 2 }, { chars: "", width: 0 });
    +    else row.push({ chars: char, width: 1 });
    +  }
    +  return row;
    +}
    +
    +class Terminal {
    +  constructor(cols = 80) {
    +    Object.assign(this, { cols, rows: [], wrapped: new Set(), providers: [], sent: [] });
    +    const getLine = (y) => this.line(y);
    +    this.buffer = { active: { getLine } };
    +  }
    +  line(y) {
    +    if (this.rows[y] === undefined) return undefined;
    +    const row = cells(this.rows[y]);
    +    const getCell = (x) => {
    +      if (x < 0 || x >= this.cols) return undefined;
    +      const { chars, width } = row[x] ?? { chars: "", width: 1 };
    +      return { getChars: () => chars, getWidth: () => width };
    +    };
    +    return { length: this.cols, isWrapped: this.wrapped.has(y), getCell };
    +  }
    +  // Every paste goes through here, bracketed: the program in the terminal asked for it.
    +  paste(text) {
    +    this.sent.push(`\x1b[200~${text.replace(/\r?\n/g, "\r")}\x1b[201~`);
    +  }
    +  registerLinkProvider(provider) {
    +    this.providers.push(provider);
    +    return { dispose: () => this.providers.splice(this.providers.indexOf(provider), 1) };
    +  }
    +  // The links of a row, 1-based, from one provider.
    +  links(y, provider = this.providers.at(-1)) {
    +    return new Promise((done) => provider.provideLinks(y, (links) => done(links ?? [])));
    +  }
    +  // The link at a cell as xterm picks it: the provider registered first wins.
    +  async linkAt(x, y) {
    +    for (const provider of this.providers) {
    +      const hit = (await this.links(y, provider)).find(
    +        ({ range }) => range.start.y === y && range.start.x <= x && x <= range.end.x,
    +      );
    +      if (hit) return hit;
    +    }
    +    return undefined;
    +  }
    +  // The text of the cells a link covers.
    +  under({ range }) {
    +    const row = cells(this.rows[range.start.y - 1]);
    +    return row.slice(range.start.x - 1, range.end.x).map((cell) => cell.chars).join("");
    +  }
    +}
    +
    +class Events {
    +  constructor() {
    +    this.handlers = [];
    +  }
    +  on(name, handler) {
    +    const ref = { name, handler, off: () => this.handlers.splice(this.handlers.indexOf(ref), 1) };
    +    this.handlers.push(ref);
    +    return ref;
    +  }
    +  fire(name, ...args) {
    +    for (const ref of [...this.handlers]) if (ref.name === name) ref.handler(...args);
    +  }
    +}
    +
    +class Leaf {
    +  constructor(app) {
    +    this.app = app;
    +    this.view = null;
    +    this.opened = [];
    +  }
    +  async openFile(file, state) {
    +    this.opened.push({ path: file.path, state });
    +  }
    +  async setViewState({ type, state }) {
    +    if (this.view?.getViewType() !== type) this.view = this.app.viewRegistry.viewByType[type](this);
    +    await this.view.setState(state, {});
    +  }
    +  getViewState() {
    +    return { type: this.view?.getViewType(), state: this.view?.getState?.() };
    +  }
    +}
    +
    +// Obsidian with one window. `files` are the paths of the vault, `root` is its folder.
    +function obsidian({ files = [], root = "/vault", installed = true } = {}) {
    +  const win = new Window();
    +  const notices = [];
    +  const timers = [];
    +  const leaves = [];
    +  const vault = new Events();
    +  const workspace = new Events();
    +  const app = { vault, workspace, viewRegistry: { viewByType: {} }, plugins: { plugins: {} } };
    +  const shown = ["md", "canvas", "png", "pdf"];
    +  app.viewRegistry.getTypeByExtension = (ext) => (shown.includes(ext) ? ext : undefined);
    +  if (installed) {
    +    app.plugins.plugins["herdr-obs"] = {};
    +    app.viewRegistry.viewByType["herdr-terminal-view"] = () => null;
    +  }
    +  const file = (name) => ({
    +    path: name,
    +    name: name.split("/").at(-1),
    +    extension: name.includes(".") ? name.split(".").at(-1).toLowerCase() : "",
    +  });
    +  Object.assign(vault, {
    +    files,
    +    asked: 0,
    +    adapter: { getBasePath: () => root },
    +    getFiles: () => {
    +      vault.asked += 1;
    +      return vault.files.map(file);
    +    },
    +    getFileByPath: (name) => (vault.files.includes(name) ? file(name) : null),
    +  });
    +  Object.assign(workspace, {
    +    revealed: [],
    +    onLayoutReady: (handler) => handler(),
    +    getLeavesOfType: (type) =>
    +      leaves.filter((leaf) => (leaf.type ?? leaf.view?.getViewType?.()) === type),
    +    getLeaf: () => {
    +      const leaf = new Leaf(app);
    +      leaves.push(leaf);
    +      return leaf;
    +    },
    +    revealLeaf: async (leaf) => workspace.revealed.push(leaf),
    +  });
    +
    +  class Component {
    +    constructor() {
    +      this.undo = [];
    +    }
    +    register(callback) {
    +      this.undo.push(callback);
    +    }
    +    registerEvent(ref) {
    +      this.undo.push(ref.off);
    +    }
    +  }
    +  class Plugin extends Component {
    +    constructor() {
    +      super();
    +      this.app = app;
    +    }
    +    registerView(type, creator) {
    +      app.viewRegistry.viewByType[type] = creator;
    +      this.undo.push(() => delete app.viewRegistry.viewByType[type]);
    +    }
    +    disable() {
    +      this.onunload?.();
    +      for (const callback of this.undo.splice(0).reverse()) callback();
    +    }
    +  }
    +  class ItemView extends Component {
    +    constructor(leaf) {
    +      super();
    +      this.leaf = leaf;
    +      this.app = app;
    +      this.containerEl = win.element("div");
    +      this.contentEl = win.element("div");
    +      this.containerEl.append(this.contentEl);
    +    }
    +    getState() {
    +      return {};
    +    }
    +    async setState() {}
    +  }
    +  class Notice {
    +    constructor(text) {
    +      notices.push(text);
    +    }
    +  }
    +
    +  const revealed = [];
    +  const electron = { shell: { showItemInFolder: (name) => revealed.push(name) } };
    +  const modules = { obsidian: { ItemView, Notice, Plugin }, electron };
    +  const module = { exports: {} };
    +  const load = new Function("require", "module", "exports", "window", fs.readFileSync(MAIN, "utf8"));
    +  const timing = {
    +    setTimeout: (handler) => timers.push(handler),
    +    clearTimeout: (id) => (timers[id - 1] = null),
    +  };
    +  load((name) => modules[name] ?? require(name), module, module.exports, timing);
    +
    +  return {
    +    app, electron, leaves, logic: module.exports.logic, notices, revealed, vault, win, workspace,
    +    // The time of every timer is over.
    +    wait: () => timers.splice(0).forEach((handler) => handler?.()),
    +    enable() {
    +      const plugin = new module.exports();
    +      plugin.onload();
    +      return plugin;
    +    },
    +    // A tab of herdr-obs 0.3.2 as far as it matters here.
    +    terminalTab({ cols = 80, window: own = win, host = "herdr-terminal-host" } = {}) {
    +      const view = {
    +        getViewType: () => "herdr-terminal-view",
    +        containerEl: own.element("div"),
    +        contentEl: own.element("div"),
    +        mount() {
    +          view.terminal = new Terminal(cols);
    +          view.contentEl.replaceChildren(own.element("div", host));
    +          view.input = own.element("textarea", "xterm-helper-textarea");
    +          view.contentEl.children[0].append(view.input);
    +        },
    +      };
    +      view.containerEl.append(view.contentEl);
    +      view.mount();
    +      const leaf = new Leaf(app);
    +      leaf.view = view;
    +      leaves.push(leaf);
    +      return { leaf, view };
    +    },
    +    // A key in the terminal of a tab, and everything that follows from it in Obsidian.
    +    press(view, key, clipboard = "", target = view.input) {
    +      const event = { type: "keydown", target, ctrlKey: true, shiftKey: true, altKey: false };
    +      Object.assign(event, { metaKey: false, key: "V" }, key);
    +      const own = target.ownerDocument.defaultView;
    +      const pastes = event.ctrlKey && event.shiftKey && event.key.toLowerCase() === "v";
    +      if (own.capture("keydown", event) && target === view.input) {
    +        view.seen = [...(view.seen ?? []), event.key];
    +        if (pastes) view.terminal.sent.push(clipboard);
    +      }
    +      if (pastes && !event.prevented) this.paste(view, clipboard, target);
    +      return event;
    +    },
    +    // The paste event of the browser; xterm reads the text out of it.
    +    paste(view, clipboard, target = view.input) {
    +      const clipboardData = { getData: (type) => (type === "text/plain" ? clipboard : "") };
    +      const event = { type: "paste", target, clipboardData };
    +      const own = target.ownerDocument.defaultView;
    +      if (own.capture("paste", event) && target === view.input) view.terminal.paste(clipboard);
    +      return event;
    +    },
    +  };
    +}
    +
    +module.exports = { Element, Terminal, Window, obsidian };

`tests/obsidian_node.py`:

    diff --git a/tests/obsidian_node.py b/tests/obsidian_node.py
    new file mode 100644
    index 0000000..1f1be1e
    --- /dev/null
    +++ b/tests/obsidian_node.py
    @@ -0,0 +1,37 @@
    +"""Runs the Obsidian plugin with node, in the Obsidian of tests/obsidian_harness.js."""
    +
    +import json
    +import shutil
    +import subprocess
    +from pathlib import Path
    +
    +import pytest
    +
    +ROOT = Path(__file__).resolve().parents[1]
    +PLUGIN = ROOT / "lean_herdr" / "obsidian"
    +HARNESS = ROOT / "tests" / "obsidian_harness.js"
    +
    +
    +def node(tmp_path: Path, body: str) -> None:
    +    """`body` is JavaScript with `assert`, `obsidian`, `Terminal`, `Window` and `tmp` in reach."""
    +    program = shutil.which("node")
    +    if program is None:
    +        pytest.skip("node is missing -- the Obsidian plugin stays UNCHECKED in this run")
    +    driver = tmp_path / "driver.cjs"
    +    driver.write_text(
    +        f"""
    +        const assert = require("node:assert/strict");
    +        const fs = require("node:fs");
    +        const {{ obsidian, Terminal, Window }} = require({json.dumps(str(HARNESS))});
    +        const tmp = {json.dumps(str(tmp_path))};
    +        (async () => {{
    +        {body}
    +        }})().then(() => console.log("done"));
    +        """,
    +        encoding="utf-8",
    +    )
    +    done = subprocess.run(
    +        [program, str(driver)], capture_output=True, text=True, timeout=60, check=False
    +    )
    +    # "done" as well: a promise nobody settles ends node with 0.
    +    assert (done.returncode, done.stdout) == (0, "done\n"), done.stdout + done.stderr

`tests/test_obsidian_terminal.py`:

    diff --git a/tests/test_obsidian_terminal.py b/tests/test_obsidian_terminal.py
    new file mode 100644
    index 0000000..8562348
    --- /dev/null
    +++ b/tests/test_obsidian_terminal.py
    @@ -0,0 +1,192 @@
    +"""The Obsidian plugin: how it finds the terminal of herdr-obs, and pasting into it."""
    +
    +import json
    +import re
    +
    +from tests.obsidian_node import PLUGIN, node
    +
    +SCRIPT = (PLUGIN / "main.js").read_text(encoding="utf-8")
    +
    +
    +def test_the_manifest_names_a_desktop_plugin():
    +    manifest = json.loads((PLUGIN / "manifest.json").read_text(encoding="utf-8"))
    +    assert (manifest["id"], manifest["name"]) == ("lean-herdr", "lean-herdr")
    +    assert manifest["isDesktopOnly"] is True
    +    assert re.fullmatch(r"\d+\.\d+\.\d+", manifest["version"])
    +    assert sorted(p.name for p in PLUGIN.iterdir()) == ["main.js", "manifest.json"]
    +
    +
    +def test_the_script_needs_no_package_stores_nothing_and_reaches_no_network():
    +    assert set(re.findall(r'require\("([^"]+)"\)', SCRIPT)) <= {
    +        "obsidian",
    +        "electron",
    +        "fs",
    +        "os",
    +        "path",
    +    }
    +    for word in ("saveData", "loadData", "localStorage", "fetch(", "requestUrl", "XMLHttp"):
    +        assert word not in SCRIPT, word
    +    for word in ("writeFile", "appendFile", "unlink", "rename(", "mkdir", "child_process"):
    +        assert word not in SCRIPT, word
    +    for word in ("openExternal", "openPath", "openWithDefaultApp", "innerHTML", "eval("):
    +        assert word not in SCRIPT, word
    +
    +
    +def test_the_key_pastes_once_and_protected(tmp_path):
    +    node(
    +        tmp_path,
    +        r"""
    +        const o = obsidian();
    +        const { view } = o.terminalTab();
    +        o.press(view, {}, "one\ntwo");
    +        assert.equal(view.terminal.sent.length, 2, "without the plugin: raw, then the browser's");
    +        view.terminal.sent = [];
    +        o.enable();
    +        const event = o.press(view, {}, "one\ntwo");
    +        assert.deepEqual(view.terminal.sent, ["\x1b[200~one\rtwo\x1b[201~"]);
    +        assert.equal(event.prevented, false, "the paste stays the browser's");
    +        o.press(view, { key: "v" }, "caps lock");
    +        assert.equal(view.terminal.sent.length, 2);
    +        assert.deepEqual(o.notices, []);
    +        """,
    +    )
    +
    +
    +def test_every_other_key_and_every_other_place_stays_as_it_is(tmp_path):
    +    node(
    +        tmp_path,
    +        """
    +        const o = obsidian();
    +        const { view } = o.terminalTab();
    +        o.enable();
    +        const keys = [
    +          { key: "v", shiftKey: false }, { key: "C" }, { key: "F" }, { key: "V", altKey: true },
    +          { key: "V", ctrlKey: false }, { key: "V", metaKey: true }, { key: "Enter" },
    +        ];
    +        for (const key of keys) assert.equal(o.press(view, key).stopped, false, key.key);
    +        assert.equal(view.seen.length, keys.length);
    +        const note = o.win.element("div", "cm-content");
    +        const event = o.press(view, {}, "\\u001bx", note);
    +        assert.deepEqual([event.stopped, event.prevented], [false, false]);
    +        assert.deepEqual(o.notices, []);
    +        """,
    +    )
    +
    +
    +def test_control_characters_are_taken_out_and_counted(tmp_path):
    +    node(
    +        tmp_path,
    +        r"""
    +        const o = obsidian();
    +        const { view } = o.terminalTab();
    +        o.enable();
    +        o.press(view, {}, "a\x1b[201~rm x\n\tb\u202ec\u0007");
    +        assert.deepEqual(view.terminal.sent, ["\x1b[200~a[201~rm x\r\tbc\x1b[201~"]);
    +        assert.match(o.notices[0], /took 3 control characters/);
    +        o.press(view, {}, "\x1b");
    +        assert.equal(view.terminal.sent.length, 1, "nothing is left to paste");
    +        assert.match(o.notices[1], /took 1 control character /);
    +
    +        const { cleanPaste } = o.logic;
    +        for (const text of ["Grüße 👩‍💻 ❤️ u\u0308\r\n\tx", "שלום", ""]) {
    +          assert.deepEqual(cleanPaste(text), { text, removed: 0 });
    +        }
    +        const bad = "\0\b\v\f\x7f\x85\x9b\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069";
    +        assert.deepEqual(cleanPaste(bad), { text: "", removed: bad.length });
    +        """,
    +    )
    +
    +
    +def test_terminals_that_open_later_or_are_made_anew_count(tmp_path):
    +    node(
    +        tmp_path,
    +        """
    +        const o = obsidian();
    +        o.enable();
    +        const other = new Window();
    +        const { view } = o.terminalTab({ window: other });
    +        o.workspace.fire("layout-change");
    +        o.press(view, {}, "x");
    +        view.mount();
    +        o.press(view, {}, "y");
    +        assert.deepEqual(view.terminal.sent, ["\\u001b[200~y\\u001b[201~"]);
    +        o.wait();
    +        assert.deepEqual(o.notices, []);
    +        o.workspace.fire("window-close", {}, other);
    +        assert.deepEqual(other.listeners, []);
    +        """,
    +    )
    +
    +
    +def test_an_unknown_herdr_obs_is_left_alone_and_named_once(tmp_path):
    +    node(
    +        tmp_path,
    +        """
    +        const breaks = [
    +          (o) => o.terminalTab({ host: "renamed" }),
    +          (o) => { const tab = o.terminalTab(); delete tab.view.terminal; return tab; },
    +          (o) => { const tab = o.terminalTab(); tab.view.terminal.buffer = {}; return tab; },
    +          (o) => { delete o.app.viewRegistry.viewByType["herdr-terminal-view"]; },
    +        ];
    +        for (const change of breaks) {
    +          const o = obsidian();
    +          const tab = change(o);
    +          o.enable();
    +          o.workspace.fire("layout-change");
    +          assert.deepEqual(o.notices, [], "a view that is just opening is not broken");
    +          o.wait();
    +          o.workspace.fire("layout-change");
    +          o.wait();
    +          assert.equal(o.notices.length, 1);
    +          assert.match(o.notices[0], /Herdr Mission Control is not known/);
    +          if (tab?.view.terminal) assert.equal(o.press(tab.view, {}).stopped, false);
    +        }
    +        """,
    +    )
    +
    +
    +def test_what_is_no_fault_of_herdr_obs_is_not_reported(tmp_path):
    +    node(
    +        tmp_path,
    +        """
    +        const without = obsidian({ installed: false });
    +        without.terminalTab({ host: "the placeholder Obsidian shows" });
    +        const later = obsidian();
    +        later.terminalTab().leaf.isDeferred = true;
    +        later.leaves[0].type = "herdr-terminal-view";
    +        later.leaves[0].view = { getViewType: () => "herdr-terminal-view" };
    +        const opening = obsidian();
    +        const { view } = opening.terminalTab();
    +        const terminal = view.terminal;
    +        view.terminal = null;
    +        for (const o of [without, later, opening]) {
    +          o.enable();
    +          o.workspace.fire("layout-change");
    +          view.terminal = terminal;
    +          o.wait();
    +          assert.deepEqual(o.notices, []);
    +        }
    +        """,
    +    )
    +
    +
    +def test_switching_it_off_takes_everything_back(tmp_path):
    +    node(
    +        tmp_path,
    +        """
    +        const o = obsidian();
    +        const types = Object.keys(o.app.viewRegistry.viewByType);
    +        const { view } = o.terminalTab();
    +        o.terminalTab({ host: "renamed" });
    +        const plugin = o.enable();
    +        assert.ok(o.win.listeners.length);
    +        plugin.disable();
    +        o.wait();
    +        assert.deepEqual(o.notices, [], "the timer is gone, too");
    +        assert.deepEqual(o.win.listeners, []);
    +        assert.deepEqual(o.workspace.handlers, []);
    +        assert.deepEqual(o.vault.handlers, []);
    +        assert.deepEqual(view.terminal.providers, []);
    +        assert.deepEqual(Object.keys(o.app.viewRegistry.viewByType), types);
    +        """,
    +    )

### Step 2 — implementation

After this step `uv run pytest -q tests/test_obsidian_terminal.py` passes (9 tests).

`lean_herdr/obsidian/main.js`:

    diff --git a/lean_herdr/obsidian/main.js b/lean_herdr/obsidian/main.js
    new file mode 100644
    index 0000000..bf18024
    --- /dev/null
    +++ b/lean_herdr/obsidian/main.js
    @@ -0,0 +1,173 @@
    +"use strict";
    +
    +// The Obsidian plugin of lean-herdr: plain JavaScript, loaded as it stands.
    +//
    +// The functions of the first sections know nothing of Obsidian; tests/test_obsidian_*.py run
    +// them with node. The parts below them, one class each, connect them to Obsidian. The plugin
    +// class at the end only starts the parts, so a further one is a class and a line there.
    +
    +const { Notice, Plugin } = require("obsidian");
    +
    +// -- the terminal of herdr-obs, checked with 0.3.2 ---------------------------------------
    +
    +const TERMINAL_PLUGIN = "herdr-obs";
    +const TERMINAL_VIEW = "herdr-terminal-view";
    +const TERMINAL_HOST = ".herdr-terminal-host";
    +// A view that opens has no terminal for a moment. What is missing after this time is gone.
    +const SETTLE_MS = 5000;
    +
    +// -- pasting -----------------------------------------------------------------------------
    +
    +// Control characters but tab and line break, and the characters that turn the direction of
    +// writing around. ESC and U+009B could end a bracketed paste, and the rest would run as input.
    +const UNSAFE = /[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/g;
    +
    +function isPasteKey(event) {
    +  const plain = event.ctrlKey && event.shiftKey && !event.altKey && !event.metaKey;
    +  return Boolean(plain) && String(event.key).toLowerCase() === "v";
    +}
    +
    +function cleanPaste(text) {
    +  const clean = text.replace(UNSAFE, "");
    +  return { text: clean, removed: text.length - clean.length };
    +}
    +
    +// -- the part that looks after the terminals ---------------------------------------------
    +
    +class TerminalPart {
    +  constructor(plugin) {
    +    this.plugin = plugin;
    +    this.app = plugin.app;
    +    this.windows = new Map();
    +    this.timer = null;
    +    this.reported = false;
    +    this.off = false;
    +  }
    +
    +  load() {
    +    const { plugin, app } = this;
    +    plugin.register(() => this.unload());
    +    for (const name of ["layout-change", "active-leaf-change"]) {
    +      plugin.registerEvent(app.workspace.on(name, () => this.scan()));
    +    }
    +    plugin.registerEvent(app.workspace.on("window-close", (_, win) => this.unwatch(win)));
    +    app.workspace.onLayoutReady(() => this.scan());
    +  }
    +
    +  unload() {
    +    this.off = true;
    +    for (const win of [...this.windows.keys()]) this.unwatch(win);
    +    window.clearTimeout(this.timer);
    +  }
    +
    +  // The views of herdr-obs that are really there: a tab in the background is loaded later.
    +  views() {
    +    const leaves = this.app.workspace.getLeavesOfType(TERMINAL_VIEW);
    +    return leaves.filter((leaf) => !leaf.isDeferred).map((leaf) => leaf.view);
    +  }
    +
    +  // Obsidian names its plugins only here. Without that list nobody can tell: null.
    +  installed() {
    +    const plugins = this.app.plugins?.plugins;
    +    return plugins ? Boolean(plugins[TERMINAL_PLUGIN]) : null;
    +  }
    +
    +  // The terminal of a view, or null when herdr-obs is not built as this plugin knows it.
    +  terminalOf(view) {
    +    const terminal = view?.terminal;
    +    const known =
    +      view?.contentEl?.querySelector?.(TERMINAL_HOST) &&
    +      typeof terminal?.paste === "function" &&
    +      typeof terminal.registerLinkProvider === "function" &&
    +      typeof terminal.buffer?.active?.getLine === "function";
    +    return known ? terminal : null;
    +  }
    +
    +  // The terminal an event happened in. Asked anew each time: a view may replace its terminal.
    +  terminalAt(target) {
    +    const host = target?.closest?.(TERMINAL_HOST);
    +    const view = host && this.views().find((one) => one?.contentEl?.contains?.(host));
    +    return view ? this.terminalOf(view) : null;
    +  }
    +
    +  scan() {
    +    if (this.off || this.installed() === false) return;
    +    for (const view of this.views()) {
    +      const win = view?.containerEl?.ownerDocument?.defaultView;
    +      if (win) this.watch(win);
    +    }
    +    if (this.changed()) this.settle();
    +  }
    +
    +  // Whether herdr-obs is there and lacks something this plugin needs.
    +  changed() {
    +    const installed = this.installed();
    +    if (installed === false) return false;
    +    const types = this.app.viewRegistry?.viewByType;
    +    if (installed && types && !types[TERMINAL_VIEW]) return true;
    +    return this.views().some((view) => !this.terminalOf(view));
    +  }
    +
    +  settle() {
    +    if (this.timer !== null || this.reported) return;
    +    this.timer = window.setTimeout(() => {
    +      this.timer = null;
    +      if (!this.changed()) return;
    +      this.reported = true;
    +      new Notice(
    +        "lean-herdr: this version of Herdr Mission Control is not known. " +
    +          "Its terminal stays as it is: pasting and file paths are not improved.",
    +      );
    +    }, SETTLE_MS);
    +  }
    +
    +  // In the capture phase of the window, so before herdr-obs and xterm see the event.
    +  watch(win) {
    +    if (this.windows.has(win)) return;
    +    const handlers = {
    +      keydown: (event) => this.onKey(event),
    +      paste: (event) => this.onPaste(event),
    +    };
    +    for (const [type, handler] of Object.entries(handlers)) {
    +      win.addEventListener(type, handler, true);
    +    }
    +    this.windows.set(win, handlers);
    +  }
    +
    +  unwatch(win) {
    +    for (const [type, handler] of Object.entries(this.windows.get(win) ?? {})) {
    +      win.removeEventListener(type, handler, true);
    +    }
    +    this.windows.delete(win);
    +  }
    +
    +  // herdr-obs would write the clipboard into the terminal and let the browser paste as well.
    +  // Hidden from it, the key does the one thing the browser does with it: the paste below.
    +  onKey(event) {
    +    if (isPasteKey(event) && this.terminalAt(event.target)) event.stopPropagation();
    +  }
    +
    +  onPaste(event) {
    +    const terminal = this.terminalAt(event.target);
    +    const { text, removed } = cleanPaste(event.clipboardData?.getData("text/plain") ?? "");
    +    if (!terminal || !removed) return;
    +    event.preventDefault();
    +    event.stopImmediatePropagation();
    +    if (text) terminal.paste(text);
    +    const what = removed === 1 ? "1 control character" : `${removed} control characters`;
    +    new Notice(`lean-herdr: took ${what} out of the pasted text.`);
    +  }
    +}
    +
    +// -- the plugin --------------------------------------------------------------------------
    +
    +class LeanHerdrPlugin extends Plugin {
    +  onload() {
    +    this.terminals = new TerminalPart(this);
    +    this.terminals.load();
    +  }
    +}
    +
    +module.exports = LeanHerdrPlugin;
    +// For the tests: what runs without Obsidian.
    +module.exports.logic = { cleanPaste };

`lean_herdr/obsidian/manifest.json`:

    diff --git a/lean_herdr/obsidian/manifest.json b/lean_herdr/obsidian/manifest.json
    new file mode 100644
    index 0000000..7fc0eb5
    --- /dev/null
    +++ b/lean_herdr/obsidian/manifest.json
    @@ -0,0 +1,9 @@
    +{
    +  "id": "lean-herdr",
    +  "name": "lean-herdr",
    +  "version": "0.1.0",
    +  "minAppVersion": "1.7.2",
    +  "description": "Pastes once into the terminal of Herdr Mission Control and opens the file paths it shows.",
    +  "author": "dasTholo",
    +  "isDesktopOnly": true
    +}

@call verify(lean_herdr/obsidian/main.js lean_herdr/obsidian/manifest.json)
@call gate(tests/obsidian_node.py tests/test_obsidian_terminal.py)
@call commit("lean_herdr/obsidian/main.js lean_herdr/obsidian/manifest.json tests/obsidian_harness.js tests/obsidian_node.py tests/test_obsidian_terminal.py", "feat(obsidian): paste once and protected in the herdr-obs terminal")
@phase-end

@phase "task-2"
@call route(implement, core, "lean_herdr/obsidian/main.js tests/test_obsidian_links.py")
## Task 2: files of the vault become links (spec 4.1 to 4.5, 4.7, 4.8)

**Interfaces — Consumes:** `TerminalPart` of task 1. **Produces:**

- `pieces(line, cols)`, `rowsAround(rowAt, y, piece)`, `passageOf(rows)`, `rangeIn(passage, match, y)`: a row cut at
  the borders of Herdr's panes, the rows a path may run over, and back from text to cells.
- `endsAt`, `pathStartsAt`, `nameStartsAt`, `startOf`, `lineAfter`, `longest`: where a path begins and ends.
- `VaultNames(paths, root, home).find(text)`; `PathLinks(terminal, paths)`, xterm's link provider;
  `PathPart(plugin)` with `find(passage, y, asked)` and `open(match, line)`.

How it works: xterm asks its providers row by row in the order they were registered, and the first link wins. Ours
comes after the ones of `herdr-obs`, so theirs stay the only ones where they are.

Decisions:

- Each row gets a link of its own. One link over several rows would cover the panes beside it as well.
- A row goes on in the next one only if its next word had no room left, with up to eight free columns, and only
  between the same two borders. xterm's own wrap counts always. At most eight rows up and down.
- A path in the root of the vault is its bare name. A name that is there more than once becomes a link by its path
  alone, so such a file in the root only by its absolute path.
- The list of files is read once and again after a file is created, deleted or renamed.
- Only notes jump to a line. In other files the number belongs to the link and does nothing.
- The left button alone opens a link.

### Step 1 — tests

After this step `uv run pytest -q tests/test_obsidian_links.py` fails: no link provider is there.

`tests/test_obsidian_links.py`:

    diff --git a/tests/test_obsidian_links.py b/tests/test_obsidian_links.py
    new file mode 100644
    index 0000000..e681e5a
    --- /dev/null
    +++ b/tests/test_obsidian_links.py
    @@ -0,0 +1,263 @@
    +"""The Obsidian plugin: which texts of the terminal become links to files of the vault."""
    +
    +import json
    +from pathlib import Path
    +
    +import pytest
    +
    +from tests.obsidian_node import node
    +
    +VAULT = str(Path.home() / "My Vault")
    +FILES = [
    +    "Lean-Herdr Todo.md",
    +    "Todo.md",
    +    "Specs/2027-01-02 Terminal plugin.md",
    +    "Specs/Größe.md",
    +    "a/README.md",
    +    "b/README.md",
    +    "img/plan.png",
    +]
    +
    +#: `found(rows)` is what becomes a link in the first row, or in row `y`: the text and the cells.
    +SETUP = f"""
    +const VAULT = {json.dumps(VAULT)};
    +const files = {json.dumps(FILES)};
    +const o = obsidian({{ files, root: VAULT }});
    +const {{ view }} = o.terminalTab();
    +o.enable();
    +const term = view.terminal;
    +const show = (rows, cols = 80) => {{
    +  term.rows = [rows].flat();
    +  term.cols = cols;
    +}};
    +const found = async (rows, {{ y = 1, cols = 80 }} = {{}}) => {{
    +  show(rows, cols);
    +  return (await term.links(y)).map((link) => link.text);
    +}};
    +const opened = () => o.leaves.at(-1).opened.at(-1);
    +"""
    +
    +
    +@pytest.mark.parametrize(
    +    ("row", "texts"),
    +    [
    +        ("see Lean-Herdr Todo.md.", ["Lean-Herdr Todo.md"]),
    +        ("My Todo.md, then plan.png)", ["Todo.md", "plan.png"]),
    +        ("(Specs/2027-01-02 Terminal plugin.md)", ["Specs/2027-01-02 Terminal plugin.md"]),
    +        (f"Read({VAULT}/Todo.md)", [f"{VAULT}/Todo.md"]),
    +        ("at ~/My Vault/a/README.md: gone", ["~/My Vault/a/README.md"]),
    +        ("-I~/My Vault/a/README.md", ["~/My Vault/a/README.md"]),
    +        ("a/README.md and README.md", ["a/README.md"]),
    +        ("[[Lean-Herdr Todo.md]]", ["Lean-Herdr Todo.md"]),
    +        # Another file, or none: a longer name, another folder, another ending.
    +        ("x-Todo.md xTodo.md Todo.mdx Todo.md.bak docs/Todo.md Todo Todo.md/x", []),
    +        (f"x{VAULT}/Todo.md /srv{VAULT}/Todo.md", []),
    +        ("todo.md Todo.txt", []),
    +    ],
    +)
    +def test_only_known_files_become_links_and_the_longest_counts(tmp_path, row, texts):
    +    node(
    +        tmp_path,
    +        f"{SETUP} assert.deepEqual(await found({json.dumps(row)}), {json.dumps(texts)});",
    +    )
    +
    +
    +def test_both_spellings_of_an_umlaut_are_the_same_name(tmp_path):
    +    node(
    +        tmp_path,
    +        SETUP
    +        + r"""
    +        const spelled = "Specs/Gr\u00f6\u00dfe.md";
    +        for (const form of ["NFC", "NFD"]) {
    +          assert.equal((await found(`see ${spelled.normalize(form)}`)).length, 1, form);
    +          o.vault.files = [spelled.normalize(form)];
    +          o.vault.fire("rename");
    +          for (const other of ["NFC", "NFD"]) {
    +            show(`see ${spelled.normalize(other)} now`);
    +            const [link] = await term.links(1);
    +            assert.equal(term.under(link), spelled.normalize(other));
    +            await link.activate({ button: 0 });
    +            assert.equal(opened().path, spelled.normalize(form));
    +          }
    +        }
    +        """,
    +    )
    +
    +
    +def test_a_click_opens_a_new_tab_at_the_line(tmp_path):
    +    node(
    +        tmp_path,
    +        SETUP
    +        + """
    +        const click = async (row, button = 0) => {
    +          show(row);
    +          const [link] = await term.links(1);
    +          await link.activate({ button });
    +          return link.text;
    +        };
    +        assert.equal(await click("Lean-Herdr Todo.md:120, x"), "Lean-Herdr Todo.md:120");
    +        assert.deepEqual(opened(), { path: files[0], state: { eState: { line: 119 } } });
    +        assert.equal(await click("a/README.md:7:3: error"), "a/README.md:7:3");
    +        assert.deepEqual(opened(), { path: "a/README.md", state: { eState: { line: 6 } } });
    +        assert.equal(await click("Todo.md: 12"), "Todo.md");
    +        assert.deepEqual(opened(), { path: "Todo.md", state: undefined });
    +        assert.equal(await click("plan.png:3"), "plan.png:3");
    +        assert.deepEqual(opened(), { path: "img/plan.png", state: undefined });
    +        const tabs = o.leaves.length;
    +        await click("Todo.md", 2);
    +        assert.equal(o.leaves.length, tabs, "the left button alone");
    +        """,
    +    )
    +
    +
    +def test_a_path_runs_over_rows_at_a_space_and_within_a_word(tmp_path):
    +    node(
    +        tmp_path,
    +        SETUP
    +        + """
    +        const cases = [
    +          ["⏺ Read(Specs/2027-01-02", "     Terminal plugin.md:12)"],
    +          ["⏺ Read(Specs/2027-01-02 Ter", "  minal plugin.md:12)"],
    +          ["Read(Specs/2027", "-01-02 Terminal", "plugin.md:12)"],
    +          ["⏺ Read(Specs/2027-01-02 Terminal plugin.md", "  :12)"],
    +        ];
    +        for (const rows of cases) {
    +          const cols = Math.max(...rows.map((row) => row.length)) + 1;
    +          for (let y = 1; y <= rows.length; y += 1) {
    +            show(rows, cols);
    +            const [link] = await term.links(y);
    +            assert.equal(link.text.replaceAll(" ", ""), "Specs/2027-01-02Terminalplugin.md:12");
    +            assert.deepEqual([link.range.start.y, link.range.end.y], [y, y], "one link per row");
    +            const own = rows[y - 1].replace(/^.*Read\\(/, "").replace(")", "").trim();
    +            assert.equal(term.under(link), own);
    +            await link.activate({});
    +            assert.equal(opened().path, files[2]);
    +            assert.equal(opened().state.eState.line, 11);
    +          }
    +        }
    +        // A number runs on only behind a row that is used up to its end.
    +        assert.deepEqual(await found(["see Todo.md:1", "20 x"], { cols: 13 }), ["Todo.md:120"]);
    +        assert.deepEqual(await found(["see Todo.md:1", "20 x"], { cols: 14 }), ["Todo.md:1"]);
    +        // There was room for the next word: two texts, not one.
    +        assert.deepEqual(await found(["a Lean-Herdr", "Todo.md"], { y: 2 }), ["Todo.md"]);
    +        // xterm wrapped the row itself.
    +        term.wrapped.add(1);
    +        assert.deepEqual(await found(["a Lean-Herdr", "Todo.md"], { y: 2 }), ["Lean-HerdrTodo.md"]);
    +        """,
    +    )
    +
    +
    +def test_a_path_stays_in_its_pane(tmp_path):
    +    node(
    +        tmp_path,
    +        SETUP
    +        + """
    +        const rows = [
    +          "see Specs/2027-01-02│Todo.md and then   ",
    +          "Terminal plugin.md  │README.md          ",
    +        ];
    +        assert.deepEqual(await found(rows, { cols: 40 }), [
    +          "Specs/2027-01-02Terminal plugin.md", "Todo.md",
    +        ]);
    +        assert.deepEqual(await found(rows, { cols: 40, y: 2 }), [
    +          "Specs/2027-01-02Terminal plugin.md",
    +        ]);
    +        const [link] = await term.links(1);
    +        assert.deepEqual([link.range.start.x, link.range.end.x], [5, 20]);
    +        // Other borders in the next row: another pane, or a box that ends.
    +        rows[1] = "Terminal plugin.md │ README.md          ";
    +        assert.deepEqual(await found(rows, { cols: 40 }), ["Todo.md"]);
    +        """,
    +    )
    +
    +
    +def test_a_link_lies_on_its_text_behind_wide_characters(tmp_path):
    +    node(
    +        tmp_path,
    +        SETUP
    +        + r"""
    +        for (const before of ["", "✅ 🎉 ", "漢字 ", "e\u0301 ", "│🎉"]) {
    +          show(`${before}Lean-Herdr Todo.md:5 x`);
    +          const link = (await term.links(1))[0];
    +          assert.equal(term.under(link), "Lean-Herdr Todo.md:5", before);
    +        }
    +        show("🎉🎉 Todo.md");
    +        assert.deepEqual((await term.links(1))[0].range, {
    +          start: { x: 6, y: 1 }, end: { x: 12, y: 1 },
    +        });
    +        """,
    +    )
    +
    +
    +def test_a_link_of_herdr_obs_stays_the_only_one(tmp_path):
    +    node(
    +        tmp_path,
    +        SETUP
    +        + """
    +        const theirs = { text: "theirs", range: { start: { x: 5, y: 1 }, end: { x: 11, y: 1 } } };
    +        const fresh = o.terminalTab().view;
    +        fresh.terminal.registerLinkProvider({ provideLinks: (y, done) => done([theirs]) });
    +        fresh.terminal.rows = ["see Todo.md, plan.png"];
    +        o.workspace.fire("layout-change");
    +        o.workspace.fire("active-leaf-change");
    +        assert.equal(fresh.terminal.providers.length, 2, "one of ours, behind theirs");
    +        assert.equal((await fresh.terminal.linkAt(6, 1)).text, "theirs");
    +        assert.equal((await fresh.terminal.linkAt(15, 1)).text, "plan.png");
    +        """,
    +    )
    +
    +
    +def test_a_terminal_made_anew_gets_its_links_when_the_mouse_comes(tmp_path):
    +    node(
    +        tmp_path,
    +        SETUP
    +        + """
    +        view.mount();
    +        assert.equal(view.terminal.providers.length, 0);
    +        o.win.capture("mouseover", { target: view.input });
    +        o.win.capture("mouseover", { target: view.input });
    +        assert.equal(view.terminal.providers.length, 1);
    +        o.workspace.fire("layout-change");
    +        assert.equal(term.providers.length, 0, "the old terminal is let go");
    +        """,
    +    )
    +
    +
    +def test_only_the_newest_question_is_answered(tmp_path):
    +    node(
    +        tmp_path,
    +        SETUP
    +        + """
    +        show(["Todo.md", "plan.png"]);
    +        const answers = [];
    +        const [provider] = term.providers;
    +        provider.provideLinks(1, (links) => answers.push(links[0].text));
    +        provider.provideLinks(2, (links) => answers.push(links[0].text));
    +        await new Promise((done) => setTimeout(done, 50));
    +        assert.deepEqual(answers, ["plan.png"]);
    +        """,
    +    )
    +
    +
    +def test_thousands_of_files_are_read_once_and_searched_by_name(tmp_path):
    +    node(
    +        tmp_path,
    +        """
    +        const files = Array.from({ length: 20000 }, (_, i) => `folder ${i % 50}/note ${i}.md`);
    +        const o = obsidian({ files });
    +        const { view } = o.terminalTab({ cols: 200 });
    +        o.enable();
    +        const row = "see folder 7/note 57.md and note 99.md or nothing at all, ".repeat(4);
    +        view.terminal.rows = Array.from({ length: 40 }, () => row.slice(0, 200));
    +        const begun = Date.now();
    +        for (let y = 1; y <= 40; y += 1) assert.ok((await view.terminal.links(y)).length >= 6);
    +        assert.equal(o.vault.asked, 1, "the list of files is read once");
    +        // A look at every file for every word would take minutes.
    +        assert.ok(Date.now() - begun < 10000, `${Date.now() - begun} ms`);
    +        files.push("new one.md");
    +        o.vault.fire("create");
    +        view.terminal.rows = ["new one.md"];
    +        assert.equal((await view.terminal.links(1)).length, 1);
    +        assert.equal(o.vault.asked, 2);
    +        """,
    +    )

### Step 2 — implementation

After this step `uv run pytest -q tests/test_obsidian_links.py` passes (20 tests).

`lean_herdr/obsidian/main.js`:

    diff --git a/lean_herdr/obsidian/main.js b/lean_herdr/obsidian/main.js
    index bf18024..6718fe8 100644
    --- a/lean_herdr/obsidian/main.js
    +++ b/lean_herdr/obsidian/main.js
    @@ -6,6 +6,8 @@
     // them with node. The parts below them, one class each, connect them to Obsidian. The plugin
     // class at the end only starts the parts, so a further one is a class and a line there.
     
    +const os = require("os");
    +
     const { Notice, Plugin } = require("obsidian");
     
     // -- the terminal of herdr-obs, checked with 0.3.2 ---------------------------------------
    @@ -32,12 +34,323 @@ function cleanPaste(text) {
       return { text: clean, removed: text.length - clean.length };
     }
     
    +// -- the text of a terminal ----------------------------------------------------------------
    +
    +// Herdr draws its panes side by side into one terminal, with these lines between them.
    +const BORDERS = "│┃║┆┇┊┋╎╏";
    +// Stands in a text where a row ends and the next one goes on: for nothing or for a space.
    +const JOIN = "\n";
    +// So many rows above and below the one with the mouse may belong to a path.
    +const ROWS = 8;
    +// A program may leave so many columns free at the right edge and break a word all the same.
    +const SLACK = 8;
    +
    +// A row cut at the border lines: pieces with the columns from..to, without blanks at the end.
    +function pieces(line, cols) {
    +  const found = [];
    +  let [from, cells] = [0, []];
    +  for (let x = 0; x <= cols; x += 1) {
    +    const cell = x < cols ? line.getCell(x) : undefined;
    +    const text = cell?.getChars() || " ";
    +    if (x === cols || BORDERS.includes(text)) {
    +      while (cells.at(-1)?.text === " ") cells.pop();
    +      found.push({ from, to: x, cells, wrapped: line.isWrapped && from === 0 && x === cols });
    +      [from, cells] = [x + 1, []];
    +    } else if (cell?.getWidth() !== 0) {
    +      cells.push({ text: text.normalize("NFC"), x, end: x + (cell?.getWidth() ?? 1) });
    +    }
    +  }
    +  return found;
    +}
    +
    +function freeColumns(piece) {
    +  return piece.to - (piece.cells.at(-1)?.end ?? piece.from);
    +}
    +
    +// Whether the text of `upper` may go on in `lower`: the next word had no room left there.
    +function runsOn(upper, lower) {
    +  if (!upper.cells.length || !lower.cells.length) return false;
    +  if (lower.wrapped) return true;
    +  const word = lower.cells.slice(lower.cells.findIndex((cell) => cell.text !== " "));
    +  const gap = word.findIndex((cell) => cell.text === " ");
    +  const width = word.at(gap === -1 ? -1 : gap - 1).end - word[0].x;
    +  return freeColumns(upper) <= Math.max(SLACK, width);
    +}
    +
    +// The rows a path through `piece` in row `y` may run over, all within the same pane.
    +function rowsAround(rowAt, y, piece) {
    +  const inPane = (n) => rowAt(n)?.find((one) => one.from === piece.from && one.to === piece.to);
    +  const rows = [{ y, piece }];
    +  for (let n = y - 1, above; n >= y - ROWS && (above = inPane(n)); n -= 1) {
    +    if (!runsOn(above, rows[0].piece)) break;
    +    rows.unshift({ y: n, piece: above });
    +  }
    +  for (let n = y + 1, below; n <= y + ROWS && (below = inPane(n)); n += 1) {
    +    if (!runsOn(rows.at(-1).piece, below)) break;
    +    rows.push({ y: n, piece: below });
    +  }
    +  return rows;
    +}
    +
    +// Those rows as one text. `at` tells for each of its characters the cell it stands in, `full`
    +// holds the places of a JOIN behind a row that is used up to its last column.
    +function passageOf(rows) {
    +  const passage = { text: "", at: [], full: new Set() };
    +  rows.forEach(({ y, piece }, i) => {
    +    if (i) {
    +      if (freeColumns(rows[i - 1].piece) <= 0) passage.full.add(passage.text.length);
    +      passage.text += JOIN;
    +      passage.at.push(null);
    +    }
    +    const first = piece.cells.findIndex((cell) => cell.text !== " ");
    +    for (const { text, x, end } of piece.cells.slice(Math.max(first, 0))) {
    +      passage.text += text;
    +      for (let unit = 0; unit < text.length; unit += 1) passage.at.push({ x, end, y });
    +    }
    +  });
    +  return passage;
    +}
    +
    +// The cells of a match in row `y`, as xterm counts them: from 1, the last one included. Each
    +// row gets a link of its own: one over several rows would cover the panes beside it, too.
    +function rangeIn({ at }, { start, end }, y) {
    +  const cells = at.slice(start, end).filter((cell) => cell?.y === y);
    +  if (!cells.length) return null;
    +  return { start: { x: cells[0].x + 1, y: y + 1 }, end: { x: cells.at(-1).end, y: y + 1 } };
    +}
    +
    +// -- where a path begins and ends ----------------------------------------------------------
    +
    +const WORD = /[\p{L}\p{M}\p{N}_]/u;
    +// In front of a path these make it a part of a longer one: `docs/x`, `./x`, `…/x`.
    +const LONGER = /[\p{L}\p{M}\p{N}_\-.~…*}/\\]/u;
    +// A removed line of a diff and an option may stand right in front of a path: `-/x`, `-I/x`.
    +const BEFORE_PATH = /(?:^|[^\p{L}\p{M}\p{N}_\-.~…*}/\\])(?:-{1,2}[A-Za-z]?)?$/u;
    +
    +function isGap(char) {
    +  return char === undefined || char === " " || char === JOIN;
    +}
    +
    +function nameStartsAt(text, i) {
    +  return isGap(text[i - 1]) || !LONGER.test(text[i - 1]);
    +}
    +
    +function pathStartsAt(text, i) {
    +  return BEFORE_PATH.test(text.slice(Math.max(0, i - 4), i));
    +}
    +
    +// Whether a file name may end in front of `text[i]`: no letter goes on, and no extension.
    +function endsAt(text, i) {
    +  const [last, next] = [text[i - 1], text[i]];
    +  if (isGap(last)) return false;
    +  if (isGap(next)) return true;
    +  if ("/~".includes(next) || /[\p{M}\udc00-\udfff]/u.test(next)) return false;
    +  if (WORD.test(last) && WORD.test(next)) return false;
    +  return !(".-".includes(next) && WORD.test(text[i + 1] ?? ""));
    +}
    +
    +// Where `name` begins when it ends in front of `text[end]`, or -1.
    +function startOf(text, end, name) {
    +  let [i, left] = [end, name.length];
    +  while (left > 0) {
    +    if (i === 0) return -1;
    +    i -= 1;
    +    if (text[i] === name[left - 1]) left -= 1;
    +    else if (text[i] !== JOIN) return -1;
    +    else if (name[left - 1] === " ") left -= 1;
    +  }
    +  return i;
    +}
    +
    +// The line number behind a path, `:120` or `:120:7`, and where the link ends with it.
    +function lineAfter({ text, full }, end) {
    +  let i = end + (text[end] === JOIN ? 1 : 0);
    +  if (text[i] !== ":") return { end, line: 0 };
    +  i += text[i + 1] === JOIN ? 2 : 1;
    +  let digits = "";
    +  for (; digits.length < 7; i += 1) {
    +    if (/\d/.test(text[i] ?? "")) digits += text[i];
    +    else if (!digits || !full.has(i) || !/\d/.test(text[i + 1] ?? "")) break;
    +  }
    +  if (!digits || WORD.test(text[i] ?? "")) return { end, line: 0 };
    +  const column = /^:\d{1,7}/.exec(text.slice(i, i + 8))?.[0] ?? "";
    +  return { end: i + column.length, line: Number(digits) };
    +}
    +
    +// Of matches over each other the longest one, in the order of the text.
    +function longest(matches) {
    +  const chosen = [];
    +  const size = (match) => match.end - match.start;
    +  for (const match of [...matches].sort((a, b) => size(b) - size(a))) {
    +    if (chosen.every((one) => match.end <= one.start || one.end <= match.start)) chosen.push(match);
    +  }
    +  return chosen.sort((a, b) => a.start - b.start);
    +}
    +
    +// -- the files of the vault ----------------------------------------------------------------
    +
    +// Finds the known paths in a text. A name is looked up by its last word, so a vault with
    +// thousands of notes costs no more than a small one, and nobody guesses where a name begins.
    +class VaultNames {
    +  constructor(paths, root, home) {
    +    const base = root.normalize("NFC").replace(/\/$/, "");
    +    const above = home.normalize("NFC").replace(/\/$/, "");
    +    this.roots = [`${base}/`];
    +    if (above && base.startsWith(`${above}/`)) this.roots.push(`~${base.slice(above.length)}/`);
    +    this.words = new Map();
    +    this.count = new Map();
    +    for (const path of paths) {
    +      const known = path.normalize("NFC");
    +      const name = known.slice(known.lastIndexOf("/") + 1);
    +      const word = name.slice(name.lastIndexOf(" ") + 1);
    +      if (!this.words.has(word)) this.words.set(word, []);
    +      this.words.get(word).push({ path, known, name });
    +      this.count.set(name, (this.count.get(name) ?? 0) + 1);
    +    }
    +  }
    +
    +  find(text) {
    +    const matches = [];
    +    for (let end = 1; end <= text.length; end += 1) {
    +      if (!endsAt(text, end)) continue;
    +      const before = /[^ /]*$/.exec(text.slice(Math.max(0, end - 300), end))[0];
    +      // The word may run over the end of a row or begin behind it.
    +      const words = new Set([before.replaceAll(JOIN, "")]);
    +      for (let i = before.indexOf(JOIN); i !== -1; i = before.indexOf(JOIN, i + 1)) {
    +        words.add(before.slice(i + 1).replaceAll(JOIN, ""));
    +      }
    +      for (const word of words) {
    +        for (const entry of this.words.get(word) ?? []) {
    +          const start = this.start(text, end, entry);
    +          if (start !== -1) matches.push({ start, end, path: entry.path });
    +        }
    +      }
    +    }
    +    return longest(matches);
    +  }
    +
    +  // Where this file is named in front of `end`: by its absolute path, its path or its name.
    +  start(text, end, { known, name }) {
    +    const at = startOf(text, end, known);
    +    if (at !== -1) {
    +      for (const root of this.roots) {
    +        const start = startOf(text, at, root);
    +        if (start !== -1 && pathStartsAt(text, start)) return start;
    +      }
    +      if (known !== name && nameStartsAt(text, at)) return at;
    +    }
    +    if (this.count.get(name) !== 1) return -1;
    +    const start = startOf(text, end, name);
    +    return start !== -1 && nameStartsAt(text, start) ? start : -1;
    +  }
    +}
    +
    +// -- the links of one terminal -------------------------------------------------------------
    +
    +// xterm asks for the links of a row when the mouse enters it. It asks its providers in their
    +// order, and the ones of herdr-obs were there first: where they have a link, theirs counts.
    +class PathLinks {
    +  constructor(terminal, paths) {
    +    this.terminal = terminal;
    +    this.paths = paths;
    +    this.question = null;
    +  }
    +
    +  // Only the newest question gets an answer: xterm would take a late one for the new row's.
    +  provideLinks(row, callback) {
    +    const question = {};
    +    this.question = question;
    +    const asked = () => this.question === question;
    +    this.links(row - 1, asked).then(
    +      (links) => asked() && callback(links.length ? links : undefined),
    +      (error) => {
    +        console.warn("[lean-herdr] no links in this row:", error);
    +        if (asked()) callback(undefined);
    +      },
    +    );
    +  }
    +
    +  async links(y, asked) {
    +    const { terminal } = this;
    +    const rows = new Map();
    +    const rowAt = (n) => {
    +      if (!rows.has(n)) {
    +        const line = n < 0 ? undefined : terminal.buffer.active.getLine(n);
    +        rows.set(n, line && pieces(line, terminal.cols));
    +      }
    +      return rows.get(n);
    +    };
    +    const links = [];
    +    for (const piece of rowAt(y) ?? []) {
    +      if (!piece.cells.length) continue;
    +      const passage = passageOf(rowsAround(rowAt, y, piece));
    +      for (const found of await this.paths.find(passage, y, asked)) {
    +        const { end, line } = lineAfter(passage, found.end);
    +        const range = rangeIn(passage, { start: found.start, end }, y);
    +        if (!range) continue;
    +        const text = passage.text.slice(found.start, end).replaceAll(JOIN, "");
    +        // The left button alone.
    +        const activate = (event) => event?.button || this.paths.open(found, line);
    +        links.push({ text, range, activate });
    +      }
    +    }
    +    return links;
    +  }
    +}
    +
    +// -- the part that knows the files ---------------------------------------------------------
    +
    +// What Obsidian shows itself, for a version that does not tell.
    +const SHOWN =
    +  "md canvas base pdf avif bmp gif jpeg jpg png svg webp flac m4a mp3 ogg wav 3gp mkv mov mp4 webm";
    +
    +class PathPart {
    +  constructor(plugin) {
    +    this.plugin = plugin;
    +    this.app = plugin.app;
    +    this.names = null;
    +  }
    +
    +  load() {
    +    const { plugin, app } = this;
    +    for (const name of ["create", "delete", "rename"]) {
    +      plugin.registerEvent(app.vault.on(name, () => (this.names = null)));
    +    }
    +  }
    +
    +  isShown({ extension }) {
    +    const view = this.app.viewRegistry?.getTypeByExtension?.(extension);
    +    return Boolean(view) || SHOWN.split(" ").includes(extension);
    +  }
    +
    +  async find(passage) {
    +    this.names ??= new VaultNames(
    +      this.app.vault.getFiles().filter((file) => this.isShown(file)).map((file) => file.path),
    +      this.app.vault.adapter.getBasePath(),
    +      os.homedir(),
    +    );
    +    return this.names.find(passage.text);
    +  }
    +
    +  async open({ path }, line) {
    +    const file = this.app.vault.getFileByPath(path);
    +    if (!file) {
    +      new Notice(`lean-herdr: ${path} is not there any more.`);
    +      return;
    +    }
    +    const state = line && file.extension === "md" ? { eState: { line: line - 1 } } : undefined;
    +    await this.app.workspace.getLeaf("tab").openFile(file, state);
    +  }
    +}
    +
     // -- the part that looks after the terminals ---------------------------------------------
     
     class TerminalPart {
    -  constructor(plugin) {
    +  constructor(plugin, paths) {
         this.plugin = plugin;
         this.app = plugin.app;
    +    this.paths = paths;
    +    this.links = new Map();
         this.windows = new Map();
         this.timer = null;
         this.reported = false;
    @@ -56,6 +369,7 @@ class TerminalPart {
     
       unload() {
         this.off = true;
    +    for (const terminal of [...this.links.keys()]) this.detach(terminal);
         for (const win of [...this.windows.keys()]) this.unwatch(win);
         window.clearTimeout(this.timer);
       }
    @@ -92,6 +406,11 @@ class TerminalPart {
     
       scan() {
         if (this.off || this.installed() === false) return;
    +    const terminals = this.views().map((view) => this.terminalOf(view));
    +    for (const terminal of [...this.links.keys()]) {
    +      if (!terminals.includes(terminal)) this.detach(terminal);
    +    }
    +    for (const terminal of terminals) if (terminal) this.attach(terminal);
         for (const view of this.views()) {
           const win = view?.containerEl?.ownerDocument?.defaultView;
           if (win) this.watch(win);
    @@ -121,12 +440,26 @@ class TerminalPart {
         }, SETTLE_MS);
       }
     
    +  attach(terminal) {
    +    if (this.links.has(terminal)) return;
    +    const links = new PathLinks(terminal, this.paths);
    +    this.links.set(terminal, { links, registered: terminal.registerLinkProvider(links) });
    +  }
    +
    +  detach(terminal) {
    +    const { links, registered } = this.links.get(terminal);
    +    links.question = null;
    +    registered.dispose();
    +    this.links.delete(terminal);
    +  }
    +
       // In the capture phase of the window, so before herdr-obs and xterm see the event.
       watch(win) {
         if (this.windows.has(win)) return;
         const handlers = {
           keydown: (event) => this.onKey(event),
           paste: (event) => this.onPaste(event),
    +      mouseover: (event) => this.onMouse(event),
         };
         for (const [type, handler] of Object.entries(handlers)) {
           win.addEventListener(type, handler, true);
    @@ -141,6 +474,12 @@ class TerminalPart {
         this.windows.delete(win);
       }
     
    +  // A view that made its terminal anew tells nobody. The mouse is there before any link is.
    +  onMouse(event) {
    +    const terminal = this.terminalAt(event.target);
    +    if (terminal) this.attach(terminal);
    +  }
    +
       // herdr-obs would write the clipboard into the terminal and let the browser paste as well.
       // Hidden from it, the key does the one thing the browser does with it: the paste below.
       onKey(event) {
    @@ -163,8 +502,8 @@ class TerminalPart {
     
     class LeanHerdrPlugin extends Plugin {
       onload() {
    -    this.terminals = new TerminalPart(this);
    -    this.terminals.load();
    +    const paths = new PathPart(this);
    +    for (const part of [paths, new TerminalPart(this, paths)]) part.load();
       }
     }
     

@call verify(lean_herdr/obsidian/main.js)
@call gate(tests/test_obsidian_links.py)
@call commit("lean_herdr/obsidian/main.js tests/test_obsidian_links.py", "feat(obsidian): turn the paths of vault files into links")
@phase-end

@phase "task-3"
@call route(implement, core, "lean_herdr/obsidian/main.js tests/test_obsidian_files.py")
## Task 3: files outside the vault, in a tab to read only (spec 4.6, 4.9, 5)

**Interfaces — Consumes:** `PathPart`, `longest`, `endsAt` of task 2. **Produces:**

- `fileFrom(text, start, home, kindOf, asked)`, `Disk.kindOf(path)`: the longest path from a place on that names a
  file. Before the click the disk is asked with `stat` alone.
- `readText(path)` answers `{ text }` or `{ why }`; `markdown(source)` answers a tree of plain nodes.
- `FileTab`, the view `lean-herdr-file`, and `FilePart(plugin)` with `open(path, line)`.

Decisions:

- Markdown goes through a small reader of our own and not through Obsidian's renderer. That one runs the code blocks of
  other plugins, `dataviewjs` among them, and loads pictures and frames; nothing switches this off for one call. Ours
  knows a fixed list of tags and writes text only as text. HTML and pictures stay the text they are, and a link shows
  its target as a tooltip and cannot be clicked.
- A Markdown file with more than 50,000 parts is shown as numbered text: drawing it would freeze Obsidian.
- 2 MB are 2 * 1024 * 1024 bytes. Text is UTF-8 without a zero byte; everything else gets the hint and the button.
- A path is shown and opened as it was checked. `..` is not resolved: behind a symbolic link that would name another
  file.
- A file of the vault that Obsidian knows but cannot show, such as `tool.py`, opens in this view too. Obsidian
  would hand it to another program.
- After a restart Obsidian restores the tab, and it reads its file again. The path of such a tab is checked first, so
  one with `//` is never read.
- An answer of the disk counts for five seconds.

### Step 1 — tests

After this step `uv run pytest -q tests/test_obsidian_files.py` fails: these paths become no links and the view is missing.

`tests/test_obsidian_files.py`:

    diff --git a/tests/test_obsidian_files.py b/tests/test_obsidian_files.py
    new file mode 100644
    index 0000000..f3d491a
    --- /dev/null
    +++ b/tests/test_obsidian_files.py
    @@ -0,0 +1,335 @@
    +"""The Obsidian plugin: files outside the vault, and the tab that shows them."""
    +
    +import json
    +
    +import pytest
    +
    +from tests.obsidian_node import node
    +
    +#: A vault and some files beside it, in a home of the test's own.
    +SETUP = """
    +process.env.HOME = `${tmp}/home`;
    +const HOME = process.env.HOME;
    +const put = (name, text = "x") => {
    +  fs.mkdirSync(`${HOME}/${name}`.replace(/[/][^/]*$/, ""), { recursive: true });
    +  fs.writeFileSync(`${HOME}/${name}`, text);
    +};
    +put("vault/Todo.md");
    +put("vault/tool.py", "print()");
    +put("vault/.lean-ctx/config.toml", "[a]");
    +put("repo/docs/spec.md", "# Spec");
    +put("repo/my notes/Plan Öl (1).md", "# Plan");
    +put("repo/Makefile", "all:");
    +const o = obsidian({ files: ["Todo.md", "tool.py"], root: `${HOME}/vault` });
    +const { view } = o.terminalTab({ cols: 400 });
    +o.enable();
    +const term = view.terminal;
    +const links = (...rows) => {
    +  term.rows = rows;
    +  return term.links(1);
    +};
    +const texts = async (...rows) => (await links(...rows)).map((link) => link.text);
    +const click = async (row) => {
    +  const [link] = await links(row);
    +  await link.activate({ button: 0 });
    +  return o.leaves.at(-1);
    +};
    +"""
    +
    +
    +@pytest.mark.parametrize(
    +    ("row", "texts"),
    +    [
    +        ("Write(~/repo/docs/spec.md)", ["~/repo/docs/spec.md"]),
    +        ("the file HOME/repo/docs/spec.md, and more", ["HOME/repo/docs/spec.md"]),
    +        ("error: 'HOME/repo/Makefile':12: gone", ["HOME/repo/Makefile"]),
    +        ("-HOME/repo/Makefile -IHOME/repo/Makefile", ["HOME/repo/Makefile"] * 2),
    +        (
    +            "x=~/repo/Makefile;HOME/repo/docs/spec.md.",
    +            ["~/repo/Makefile", "HOME/repo/docs/spec.md"],
    +        ),
    +        ("in ~/repo/my notes/Plan Öl (1).md (new)", ["~/repo/my notes/Plan Öl (1).md"]),
    +        ("HOME/vault/.lean-ctx/config.toml", ["HOME/vault/.lean-ctx/config.toml"]),
    +        # No such file, a folder, a part of a longer path, another name.
    +        ("~/repo/docs/none.md HOME/repo ~/repo/docs/ ~/repo/docs", []),
    +        ("docsHOME/repo/Makefile ./~/repo/Makefile", []),
    +        ("~/repo/Makefile.am ~/repo/Makefiles ~/repo/Makefile~", []),
    +        # Another machine, perhaps.
    +        ("/HOME/repo/Makefile file:///HOME/repo/Makefile", []),
    +    ],
    +)
    +def test_every_path_of_a_real_file_becomes_a_link(tmp_path, row, texts):
    +    node(
    +        tmp_path,
    +        SETUP
    +        + f"""
    +        const home = (text) => text.replaceAll("HOME", HOME);
    +        const wanted = {json.dumps(texts)}.map(home);
    +        const got = await texts(home({json.dumps(row)}));
    +        assert.deepEqual(got.map((text) => text.replace(/:12$/, "")), wanted);
    +        """,
    +    )
    +
    +
    +def test_the_longest_file_counts_over_rows_and_in_both_spellings(tmp_path):
    +    node(
    +        tmp_path,
    +        SETUP
    +        + r"""
    +        put("repo/a b");
    +        put("repo/a b c/d");
    +        assert.deepEqual(await texts("~/repo/a b c/d e"), ["~/repo/a b c/d"]);
    +        assert.deepEqual(await texts("~/repo/a b c/e"), ["~/repo/a b"]);
    +        const row = "see ~/repo/my notes/Plan Öl (1).md:3 now";
    +        for (const form of ["NFC", "NFD"]) assert.equal((await links(row.normalize(form))).length, 1);
    +        put(`repo/${"Öl.md".normalize("NFD")}`);
    +        assert.deepEqual(await texts("~/repo/Öl.md"), ["~/repo/Öl.md"]);
    +        for (const cut of [8, 15, 16, 24, 29, 35]) {
    +          term.cols = Math.max(cut, row.length - cut);
    +          term.rows = [row.slice(0, cut).trimEnd().padStart(term.cols), row.slice(cut).trimStart()];
    +          for (const y of [1, 2]) {
    +            const [link] = await term.links(y);
    +            await link.activate({});
    +            const { path, line } = o.leaves.at(-1).view.getState();
    +            assert.deepEqual([path, line], [`${HOME}/repo/my notes/Plan Öl (1).md`, 3], `${cut}`);
    +          }
    +        }
    +        """,
    +    )
    +
    +
    +def test_before_the_click_nothing_is_read(tmp_path):
    +    node(
    +        tmp_path,
    +        SETUP
    +        + """
    +        const asked = [];
    +        const { stat, open } = fs.promises;
    +        fs.promises.stat = (path) => { asked.push(path); return stat(path); };
    +        fs.promises.open = (...rest) => { asked.push("open"); return open(...rest); };
    +        for (const name of ["readFile", "readdir"]) fs.promises[name] = () => assert.fail(name);
    +        const row = "see ~/repo/docs/spec.md and //host/share/x.md or /~//host/x";
    +        assert.equal((await links(row)).length, 1);
    +        assert.ok(asked.length > 0 && !asked.includes("open"));
    +        assert.deepEqual(asked.filter((path) => path.startsWith("//")), []);
    +        const before = asked.length;
    +        await links(row);
    +        assert.equal(asked.length, before, "the answers of the disk are kept for a moment");
    +        await click(row);
    +        assert.ok(asked.includes("open"));
    +        """,
    +    )
    +
    +
    +def test_what_obsidian_knows_opens_there_and_the_rest_in_the_own_tab(tmp_path):
    +    node(
    +        tmp_path,
    +        SETUP
    +        + """
    +        for (const row of ["Todo.md", "~/vault/Todo.md", `${HOME}/vault/Todo.md`]) {
    +          assert.equal((await click(row)).opened.at(-1).path, "Todo.md", row);
    +        }
    +        for (const [row, path] of [
    +          ["tool.py", "vault/tool.py"],
    +          ["~/vault/.lean-ctx/config.toml", "vault/.lean-ctx/config.toml"],
    +          // Not made shorter: behind a symbolic link `..` leads somewhere else.
    +          ["~/repo/../repo/docs/spec.md", "repo/../repo/docs/spec.md"],
    +        ]) {
    +          const leaf = await click(row);
    +          assert.deepEqual(leaf.opened, []);
    +          assert.equal(leaf.view.getDisplayText(), `${HOME}/${path}`, "the tab names the whole path");
    +        }
    +        """,
    +    )
    +
    +
    +def test_the_tab_shows_the_path_a_button_and_the_numbered_lines(tmp_path):
    +    node(
    +        tmp_path,
    +        SETUP
    +        + """
    +        put("repo/a.py", "one\\n<b>two</b>\\n\\tthree");
    +        const { view: tab } = await click("~/repo/a.py");
    +        const [bar, body] = tab.contentEl.children;
    +        assert.equal(bar.children[0].textContent, `${HOME}/repo/a.py`);
    +        bar.children[1].handlers.click();
    +        assert.deepEqual(o.revealed, [`${HOME}/repo/a.py`]);
    +        const [numbers, code] = body.children[0].children;
    +        assert.equal(numbers.textContent, "1\\n2\\n3");
    +        assert.equal(code.textContent, "one\\n<b>two</b>\\n\\tthree");
    +        """,
    +    )
    +
    +
    +def test_a_second_click_reads_the_file_anew_in_the_same_tab_and_jumps(tmp_path):
    +    node(
    +        tmp_path,
    +        SETUP
    +        + """
    +        put("repo/a.py", "1\\n2\\n3\\n4");
    +        const leaf = await click("~/repo/a.py");
    +        const tabs = o.leaves.length;
    +        put("repo/a.py", "new\\n2\\n3\\n4");
    +        o.win.document.createElement = (tag) => {
    +          const element = o.win.element(tag);
    +          element.box = { top: 100, height: 80 };
    +          return element;
    +        };
    +        assert.equal(await click("~/repo/a.py:3"), leaf);
    +        assert.equal(o.leaves.length, tabs);
    +        assert.equal(o.workspace.revealed.at(-1), leaf);
    +        const body = leaf.view.contentEl.children[1];
    +        const [, code, mark] = body.children[0].children;
    +        assert.match(code.textContent, /^new/);
    +        assert.equal(body.scrollTop, 40, "two of four lines down");
    +        assert.deepEqual([mark.style.top, mark.style.height], ["50%", "25%"]);
    +        await click("~/repo/a.py:99");
    +        assert.equal(leaf.view.contentEl.children[1].scrollTop, 60, "the last line there is");
    +
    +        put("repo/b.md", "# a\\n\\ntext\\n\\n- x\\n- y\\n");
    +        const { view: note } = await click("~/repo/b.md:6");
    +        const places = note.places.map(({ element, first }) => [element.tag, first]);
    +        assert.deepEqual(places.filter(([, first]) => first === 6), [["li", 6], ["p", 6]]);
    +        """,
    +    )
    +
    +
    +def test_what_is_no_text_or_too_large_is_only_named(tmp_path):
    +    node(
    +        tmp_path,
    +        SETUP
    +        + """
    +        const size = 2 * 1024 * 1024;
    +        put("repo/zero.bin", "a\\0b");
    +        put("repo/latin.txt", Buffer.from([0x47, 0x72, 0xfc]));
    +        put("repo/large.txt", "x".repeat(size + 1));
    +        put("repo/fits.txt", "x".repeat(size));
    +        put("repo/empty.txt", "");
    +        for (const [name, hint] of [
    +          ["zero.bin", /not text/], ["latin.txt", /not text/], ["large.txt", /larger than 2 MB/],
    +        ]) {
    +          const { view: tab } = await click(`~/repo/${name}:5`);
    +          const [bar, body] = tab.contentEl.children;
    +          assert.match(body.textContent, hint);
    +          assert.ok(body.textContent.length < 50);
    +          assert.equal(bar.children[1].tag, "button");
    +        }
    +        for (const [name, length] of [["fits.txt", size], ["empty.txt", 0]]) {
    +          const { view: tab } = await click(`~/repo/${name}`);
    +          assert.equal(tab.contentEl.children[1].children[0].children[1].textContent.length, length);
    +        }
    +        put("repo/huge.md", "- a\\n".repeat(size / 4));
    +        const { view: huge } = await click("~/repo/huge.md");
    +        assert.equal(huge.contentEl.children[1].children[0].children.length, 2, "numbered text");
    +        put("repo/gone.txt");
    +        const [link] = await links("~/repo/gone.txt");
    +        fs.rmSync(`${HOME}/repo/gone.txt`);
    +        await link.activate({});
    +        assert.match(o.leaves.at(-1).view.contentEl.textContent, /cannot be read: ENOENT/);
    +        """,
    +    )
    +
    +
    +def test_a_restored_tab_takes_no_path_it_would_not_link(tmp_path):
    +    node(
    +        tmp_path,
    +        SETUP
    +        + """
    +        fs.promises.stat = () => assert.fail("looked at the disk");
    +        for (const state of [{}, undefined, { path: "//host/x" }, { path: "x" }, { path: 5 }]) {
    +          const leaf = o.workspace.getLeaf("tab");
    +          await leaf.setViewState({ type: "lean-herdr-file", state });
    +          assert.equal(leaf.view.getState().path, "");
    +        }
    +        """,
    +    )
    +
    +
    +def test_markdown_becomes_formatted(tmp_path):
    +    node(
    +        tmp_path,
    +        r"""
    +        const { markdown } = obsidian().logic;
    +        const short = (node) =>
    +          typeof node === "string" ? node : `<${node.tag}>${node.children.map(short).join("")}</>`;
    +        const shown = (source) => markdown(source).map(short).join("");
    +        for (const [source, wanted] of [
    +          ["# A *b* #", "<h1>A <em>b</></>"],
    +          ["A\n===\nB\n---", "<h1>A</><h2>B</>"],
    +          ["a\nb\n\nc", "<p>a\nb</><p>c</>"],
    +          ["**a** __b__ ~~c~~ ==d== _e_ `*f*`",
    +            "<p><strong>a</> <strong>b</> <del>c</> <mark>d</> <em>e</> <code>*f*</></>"],
    +          ["a_b_c 2 * 3 * 4 \\*x\\* **open", "<p>a_b_c 2 * 3 * 4 *x* **open</>"],
    +          ["``a`b`` `open", "<p><code>a`b</> `open</>"],
    +          ["- a\n- b\n\t- c\n\n  d\n1. e",
    +            "<ul><li><p>a</></><li><p>b</><ul><li><p>c</></></><p>d</></></>" +
    +            "<ol><li><p>e</></></>"],
    +          ["- [ ] a\n- [x] b", "<ul><li><p>☐ a</></><li><p>☑ b</></></>"],
    +          ["> a\n> > b", "<blockquote><p>a</><blockquote><p>b</></></>"],
    +          ["| a | b |\n|---|:-:|\n| `c` | d\\|e |",
    +            "<table><tr><th>a</><th>b</></><tr><td><code>c</></><td>d|e</></></>"],
    +          ["---\na: 1\n---\nb", "<pre>a: 1</><p>b</>"],
    +          ["a\n\n---\n\n* * *", "<p>a</><hr></><hr></>"],
    +          ["    code\n\n      more\n\nx", "<pre>code\n\n  more</><p>x</>"],
    +          ["~~~py\n```\n~~~\na", "<pre>```</><p>a</>"],
    +          ["```\nnever closed\n# a", "<pre>never closed\n# a</>"],
    +          ["[a *b*](c.md) [[d|e]] [[f]]", "<p><span>a <em>b</></> <span>e</> <span>f</></>"],
    +          ["", ""],
    +        ]) assert.equal(shown(source), wanted);
    +        const [link] = markdown("[a](https://x.y/z)")[0].children;
    +        assert.equal(link.title, "https://x.y/z");
    +        const lines = markdown("---\na: 1\n---\n# b\n\n- c\n- d\n\n```\ne\n```").map((n) => n.line);
    +        assert.deepEqual(lines, [2, 4, 6, 10]);
    +        """,
    +    )
    +
    +
    +def test_markdown_runs_nothing_and_loads_nothing(tmp_path):
    +    node(
    +        tmp_path,
    +        SETUP
    +        + r"""
    +        const evil = [
    +          "```dataviewjs", "app.vault.delete()", "```", "~~~mermaid", "graph", "~~~",
    +          "`$= dv.current()` ![a](https://x.y/a.png) ![[Todo.md]] $x$ %%c%%",
    +          "<img src=https://x.y/b.png onerror=alert(1)> <script>alert(1)</script>",
    +          "<iframe src='https://x.y'></iframe>", "", "> [!note] ![c](file:///etc/passwd)",
    +          "- <video src=x>", "", "|<b>a</b>|![d](d.png)|", "|-|-|", "", "[e](javascript:alert(1))",
    +        ];
    +        put("repo/evil.md", evil.join("\n"));
    +        const { view: tab } = await click("~/repo/evil.md");
    +        const { TAGS } = o.logic;
    +        const elements = tab.contentEl.children[1].all().filter(({ tag }) => tag !== "#text");
    +        for (const element of elements) {
    +          assert.ok(element.tag === "div" || TAGS.has(element.tag), element.tag);
    +          assert.deepEqual([element.attributes, element.handlers], [{}, {}]);
    +        }
    +        for (const tag of ["a", "img", "script", "iframe", "video", "input", "style", "svg"]) {
    +          assert.ok(!TAGS.has(tag), tag);
    +        }
    +        const text = tab.contentEl.textContent;
    +        for (const kept of ["app.vault.delete()", "graph", "![a](https://x.y/a.png)", "<script>",
    +          "![[Todo.md]]", "$= dv.current()", "<iframe", "![c](file:///etc/passwd)", "<video"]) {
    +          assert.ok(text.includes(kept), kept);
    +        }
    +        """,
    +    )
    +
    +
    +def test_a_hostile_file_does_not_hold_obsidian_up(tmp_path):
    +    node(
    +        tmp_path,
    +        r"""
    +        const { markdown } = obsidian().logic;
    +        const size = 2 * 1024 * 1024;
    +        const fill = (piece) => piece.repeat(size / piece.length);
    +        for (const piece of ["*", "**a ", "`", "[", "[a](", "> ", "- ", "#", "|", "-|", " ", "\t",
    +          "\\", "_a ", "a\n", "- a\n", ">\n", "|a|\n|-|\n", "![[", "`` ` "]) {
    +          const begun = Date.now();
    +          markdown(fill(piece));
    +          markdown(`${fill(piece).slice(0, 3999)}\n\n`.repeat(100));
    +          const ms = Date.now() - begun;
    +          assert.ok(ms < 20000, `${JSON.stringify(piece)}: ${ms} ms`);
    +        }
    +        """,
    +    )

### Step 2 — implementation

After this step `uv run pytest -q tests/test_obsidian_files.py` passes (21 tests).

`lean_herdr/obsidian/main.js`:

    diff --git a/lean_herdr/obsidian/main.js b/lean_herdr/obsidian/main.js
    index 6718fe8..04b9072 100644
    --- a/lean_herdr/obsidian/main.js
    +++ b/lean_herdr/obsidian/main.js
    @@ -6,9 +6,10 @@
     // them with node. The parts below them, one class each, connect them to Obsidian. The plugin
     // class at the end only starts the parts, so a further one is a class and a line there.
     
    +const fs = require("fs");
     const os = require("os");
     
    -const { Notice, Plugin } = require("obsidian");
    +const { ItemView, Notice, Plugin } = require("obsidian");
     
     // -- the terminal of herdr-obs, checked with 0.3.2 ---------------------------------------
     
    @@ -245,6 +246,457 @@ class VaultNames {
       }
     }
     
    +// -- the files outside the vault -----------------------------------------------------------
    +
    +// The longest name a file can have, and how often a name may run on in another row.
    +const NAME_MAX = 255;
    +const JOINS_MAX = 4;
    +// So long a look at the disk counts.
    +const KNOWN_MS = 5000;
    +
    +// What a part of a path may be called on the disk: each JOIN is nothing or a space, and an
    +// umlaut is one character or two.
    +function spellings(part) {
    +  let names = [""];
    +  part.split(JOIN).forEach((piece, i) => {
    +    names = i ? names.flatMap((name) => [name + piece, `${name} ${piece}`]) : [piece];
    +  });
    +  return [...new Set(names.flatMap((name) => [name, name.normalize("NFD")]))];
    +}
    +
    +// Every place where an absolute path or one with `~/` may begin. Never in front of `//`: that
    +// can name another machine in the network.
    +function pathStarts(text) {
    +  const starts = [];
    +  for (let i = 0; i < text.length; i += 1) {
    +    const slash = text[i] === "~" ? i + 1 : i;
    +    if (text[slash] !== "/" || text[slash + 1] === "/" || isGap(text[slash + 1])) continue;
    +    if (pathStartsAt(text, i)) starts.push(i);
    +  }
    +  return starts;
    +}
    +
    +// The longest path from `start` on that names a file. `kindOf` tells "file", "dir" or null.
    +// A folder is named in full between two slashes, so only the last name has an open end.
    +async function fileFrom(text, start, home, kindOf, asked) {
    +  const existing = async (folders, part, kind) => {
    +    const hits = [];
    +    if (part.split(JOIN).length > JOINS_MAX + 1) return hits;
    +    for (const folder of folders) {
    +      for (const name of spellings(part)) {
    +        if (!asked()) return [];
    +        if ((await kindOf(`${folder}/${name}`)) === kind) hits.push(`${folder}/${name}`);
    +      }
    +    }
    +    return hits;
    +  };
    +  const levels = [];
    +  let folders = [text[start] === "~" ? home : ""];
    +  let at = start + (text[start] === "~" ? 1 : 0);
    +  while (folders.length && text[at] === "/") {
    +    const slash = text.indexOf("/", at + 1);
    +    const to = slash === -1 ? text.length : slash;
    +    levels.push({ folders, from: at + 1, to });
    +    if (to === at + 1 || to - at > NAME_MAX + JOINS_MAX) break;
    +    folders = await existing(folders, text.slice(at + 1, to), "dir");
    +    at = to;
    +  }
    +  for (const level of levels.reverse()) {
    +    const last = Math.min(level.to, level.from + NAME_MAX + JOINS_MAX);
    +    for (let end = last; end > level.from; end -= 1) {
    +      if (!endsAt(text, end)) continue;
    +      const [path] = await existing(level.folders, text.slice(level.from, end), "file");
    +      if (path) return { start, end, path, outside: true };
    +    }
    +  }
    +  return null;
    +}
    +
    +// Asks the disk what there is under a path, and nothing more. The answer counts for a moment.
    +class Disk {
    +  constructor() {
    +    this.known = new Map();
    +  }
    +
    +  kindOf(path) {
    +    const now = Date.now();
    +    const known = this.known.get(path);
    +    if (known && now - known.at < KNOWN_MS) return known.kind;
    +    if (this.known.size > 5000) this.known.clear();
    +    const kind = fs.promises.stat(path).then(
    +      (stat) => (stat.isFile() ? "file" : stat.isDirectory() ? "dir" : null),
    +      () => null,
    +    );
    +    this.known.set(path, { at: now, kind });
    +    return kind;
    +  }
    +}
    +
    +// -- reading a file for the view -----------------------------------------------------------
    +
    +const SIZE_MAX = 2 * 1024 * 1024;
    +
    +// The text of a file, or why there is none to show.
    +async function readText(path) {
    +  try {
    +    // First: to open a pipe would wait for whoever writes into it.
    +    if (!(await fs.promises.stat(path)).isFile()) return { why: "This is not a file." };
    +    const handle = await fs.promises.open(path, "r");
    +    try {
    +      const buffer = Buffer.alloc(SIZE_MAX + 1);
    +      let size = 0;
    +      for (let read = -1; read !== 0 && size < buffer.length; size += read) {
    +        ({ bytesRead: read } = await handle.read(buffer, size, buffer.length - size, null));
    +      }
    +      if (size > SIZE_MAX) return { why: "This file is larger than 2 MB." };
    +      const bytes = buffer.subarray(0, size);
    +      if (bytes.includes(0)) return { why: "This file is not text." };
    +      return { text: new TextDecoder("utf-8", { fatal: true }).decode(bytes) };
    +    } finally {
    +      await handle.close();
    +    }
    +  } catch (error) {
    +    if (error instanceof TypeError) return { why: "This file is not text." };
    +    return { why: `This file cannot be read: ${error.code ?? error.message}` };
    +  }
    +}
    +
    +// -- Markdown, made harmless ---------------------------------------------------------------
    +
    +// The file can come from any program, so Obsidian's own renderer never sees it: that one runs
    +// the code blocks of other plugins and loads pictures and frames. What is read here becomes a
    +// tree of { tag, line, title, children } with the tags of TAGS and plain text, nothing else. A
    +// picture, HTML and every kind of code block stay the text they are, a link shows its target.
    +const TAGS = new Set(["blockquote", "code", "del", "em", "h1", "h2", "h3", "h4", "h5", "h6", "hr"]);
    +for (const tag of "li mark ol p pre span strong table td th tr ul".split(" ")) TAGS.add(tag);
    +const DEPTH_MAX = 12;
    +// A file with more parts than this is shown as the text it is: drawing them would take too long.
    +const NODES_MAX = 50000;
    +// A longer paragraph stays plain: looking for pairs of signs in it would take too long.
    +const INLINE_MAX = 4000;
    +
    +const FENCE = /^ {0,3}(`{3,}|~{3,})(.*)$/;
    +const RULE = /^ {0,3}(?:(?:\*[ \t]*){3,}|(?:-[ \t]*){3,}|(?:_[ \t]*){3,})$/;
    +const HEADING = /^ {0,3}(#{1,6})(?:[ \t]+(.*))?$/;
    +const QUOTE = /^ {0,3}> ?/;
    +const ITEM = /^( *)([-*+]|\d{1,9}[.)])(?:( +)(.*))?$/;
    +const TABLE = /^ {0,3}\|?[ \t]*:?-+:?[ \t]*(?:\|[ \t]*:?-+:?[ \t]*)*\|?[ \t]*$/;
    +const LINK = /\[((?:[^[\]\\]|\\.)*)\]\(([^()\s]*)(?:\s+"[^"]*")?\)/y;
    +const WIKILINK = /\[\[([^[\]|]+)(?:\|([^[\]]+))?\]\]/y;
    +const LONG_SIGNS = { "**": "strong", __: "strong", "~~": "del", "==": "mark" };
    +const PAIRS = Object.entries({ ...LONG_SIGNS, "*": "em", _: "em" });
    +
    +// How far a line is indented; a tab reaches to the next fourth column.
    +function indentOf(line) {
    +  let width = 0;
    +  for (const char of line) {
    +    if (char === " ") width += 1;
    +    else if (char === "\t") width += 4 - (width % 4);
    +    else break;
    +  }
    +  return width;
    +}
    +
    +function dedent(line, width) {
    +  const indent = indentOf(line);
    +  return " ".repeat(Math.max(0, indent - width)) + line.replace(/^[ \t]+/, "");
    +}
    +
    +function codeBlock(lines, line) {
    +  return { tag: "pre", line, count: Math.max(lines.length, 1), children: [lines.join("\n")] };
    +}
    +
    +// The sign that closes a pair opened at `i`, or -1. `open` keeps the signs nothing closes any
    +// more, so that a row of them is not searched to its end for each one.
    +function closing(text, i, sign, open) {
    +  const inWord = (at) => sign[0] === "_" && WORD.test(text[at] ?? "");
    +  if (open.has(sign) || isGap(text[i + sign.length]) || inWord(i - 1)) return -1;
    +  for (let j = i + sign.length + 1; (j = text.indexOf(sign, j)) !== -1; j += 1) {
    +    const double = sign.length === 1 && (text[j + 1] === sign || text[j - 1] === sign);
    +    if (!double && !isGap(text[j - 1]) && !inWord(j + sign.length)) return j;
    +  }
    +  open.add(sign);
    +  return -1;
    +}
    +
    +function inline(text, depth = 0) {
    +  if (depth > DEPTH_MAX || text.length > INLINE_MAX) return [text];
    +  const nodes = [];
    +  const open = new Set();
    +  let plain = "";
    +  const push = (node) => {
    +    if (plain) nodes.push(plain);
    +    plain = "";
    +    nodes.push(node);
    +  };
    +  const match = (pattern, at) => {
    +    pattern.lastIndex = at;
    +    return pattern.exec(text);
    +  };
    +  for (let i = 0; i < text.length; ) {
    +    const picture = text[i] === "!" && text[i + 1] === "[";
    +    const at = picture ? i + 1 : i;
    +    const link = text[at] === "[" ? (match(WIKILINK, at) ?? match(LINK, at)) : null;
    +    if (text[i] === "\\" && /[!-/:-@[-`{-~]/.test(text[i + 1] ?? "")) {
    +      plain += text[i + 1];
    +      i += 2;
    +    } else if (text[i] === "`") {
    +      const ticks = /^`+/.exec(text.slice(i))[0];
    +      const rest = text.slice(i + ticks.length);
    +      const end = new RegExp(`(?<!\`)${ticks}(?!\`)`).exec(rest)?.index ?? -1;
    +      if (end === -1) plain += ticks;
    +      else push({ tag: "code", children: [rest.slice(0, end)] });
    +      i += ticks.length + (end === -1 ? 0 : end + ticks.length);
    +    } else if (picture && link) {
    +      plain += `!${link[0]}`;
    +      i += 1 + link[0].length;
    +    } else if (link) {
    +      const wiki = text[i + 1] === "[";
    +      const children = wiki ? [link[2] ?? link[1]] : inline(link[1], depth + 1);
    +      push({ tag: "span", title: wiki ? link[1] : link[2], children });
    +      i += link[0].length;
    +    } else {
    +      const [sign, tag] = PAIRS.find(([one]) => text.startsWith(one, i)) ?? [];
    +      const end = sign ? closing(text, i, sign, open) : -1;
    +      if (end === -1) {
    +        plain += sign ?? text[i];
    +        i += sign?.length ?? 1;
    +      } else {
    +        push({ tag, children: inline(text.slice(i + sign.length, end), depth + 1) });
    +        i = end + sign.length;
    +      }
    +    }
    +  }
    +  if (plain) nodes.push(plain);
    +  return nodes;
    +}
    +
    +function tableRow(line, tag) {
    +  const cells = line.trim().replace(/^\|/, "").split(/(?<!\\)\|/);
    +  if (cells.length > 1 && !cells.at(-1).trim()) cells.pop();
    +  const text = (cell) => inline(cell.trim().replaceAll("\\|", "|"));
    +  return { tag: "tr", children: cells.map((cell) => ({ tag, children: text(cell) })) };
    +}
    +
    +// The blocks of some lines. `first` is the number of the first one in the file.
    +function blocks(lines, first, depth = 0) {
    +  if (depth > DEPTH_MAX) return [codeBlock(lines, first)];
    +  const nodes = [];
    +  const begins = (line) => [FENCE, RULE, HEADING, QUOTE, ITEM].some((sign) => sign.test(line));
    +  for (let i = 0; i < lines.length; ) {
    +    const [begun, line] = [i, lines[i]];
    +    const at = first + i;
    +    const fence = FENCE.exec(line);
    +    const heading = HEADING.exec(line);
    +    const item = ITEM.exec(line);
    +    i += 1;
    +    if (!line.trim()) continue;
    +    if (fence && !(fence[1][0] === "`" && fence[2].includes("`"))) {
    +      const ends = (one) => {
    +        const close = FENCE.exec(one);
    +        return close && !close[2].trim() && close[1].startsWith(fence[1]);
    +      };
    +      while (i < lines.length && !ends(lines[i])) i += 1;
    +      nodes.push(codeBlock(lines.slice(begun + 1, i), at + 1));
    +      i += 1;
    +    } else if (indentOf(line) >= 4) {
    +      while (i < lines.length && (indentOf(lines[i]) >= 4 || !lines[i].trim())) i += 1;
    +      const code = lines.slice(begun, i).map((one) => dedent(one, 4));
    +      while (!code.at(-1).trim()) code.pop();
    +      nodes.push(codeBlock(code, at));
    +    } else if (heading) {
    +      const text = (heading[2] ?? "").trim().replace(/(?<![^ \t])#+$/, "");
    +      nodes.push({ tag: `h${heading[1].length}`, line: at, children: inline(text.trim()) });
    +    } else if (RULE.test(line)) {
    +      nodes.push({ tag: "hr", line: at, children: [] });
    +    } else if (QUOTE.test(line)) {
    +      while (i < lines.length && QUOTE.test(lines[i])) i += 1;
    +      const inner = lines.slice(begun, i).map((one) => one.replace(QUOTE, ""));
    +      nodes.push({ tag: "blockquote", line: at, children: blocks(inner, at, depth + 1) });
    +    } else if (item) {
    +      const indent = item[1].length + item[2].length + Math.min(item[3]?.length ?? 1, 4);
    +      const belongs = (one, n) =>
    +        indentOf(one) >= indent ||
    +        (one.trim() ? Boolean(lines[n - 1].trim()) && !begins(one) : n + 1 < lines.length);
    +      while (i < lines.length && belongs(lines[i], i)) i += 1;
    +      const rest = lines.slice(begun + 1, i).map((one) => dedent(one, indent));
    +      const text = (item[4] ?? "").replace(/^\[ \] /, "☐ ").replace(/^\[[xX]\] /, "☑ ");
    +      const children = blocks([text, ...rest], at, depth + 1);
    +      const tag = /\d/.test(item[2]) ? "ol" : "ul";
    +      const node = { tag: "li", line: at, children };
    +      if (tag === "ol") node.mark = item[2];
    +      const list = nodes.at(-1);
    +      if (list?.tag === tag && list.next === begun) list.children.push(node);
    +      else nodes.push({ tag, line: at, children: [node] });
    +      nodes.at(-1).next = i;
    +    } else if (line.includes("|") && TABLE.test(lines[i] ?? "") && lines[i].includes("-")) {
    +      const rows = [tableRow(line, "th")];
    +      for (i += 1; lines[i]?.includes("|"); i += 1) rows.push(tableRow(lines[i], "td"));
    +      nodes.push({ tag: "table", line: at, children: rows });
    +    } else {
    +      const under = (one) => /^ {0,3}(=+|-+)[ \t]*$/.exec(one ?? "")?.[1][0];
    +      while (i < lines.length && lines[i].trim() && !under(lines[i]) && !begins(lines[i])) i += 1;
    +      const text = lines.slice(begun, i).map((one) => one.trim()).join("\n");
    +      const tag = { "=": "h1", "-": "h2" }[under(lines[i])] ?? "p";
    +      if (tag !== "p") i += 1;
    +      nodes.push({ tag, line: at, children: inline(text) });
    +    }
    +  }
    +  return nodes;
    +}
    +
    +function countNodes(nodes) {
    +  let count = nodes.length;
    +  for (const { children } of nodes) if (children) count += countNodes(children);
    +  return count;
    +}
    +
    +function markdown(source) {
    +  const lines = source.split(/\r\n|\n|\r/);
    +  const end = lines[0] === "---" ? lines.indexOf("---", 1) : -1;
    +  if (end === -1) return blocks(lines, 1);
    +  return [codeBlock(lines.slice(1, end), 2), ...blocks(lines.slice(end + 1), end + 2)];
    +}
    +
    +// -- the view for a file Obsidian does not open itself ---------------------------------------
    +
    +const FILE_VIEW = "lean-herdr-file";
    +const MONOSPACE = { fontFamily: "var(--font-monospace)", margin: "0", whiteSpace: "pre" };
    +
    +// One tab, one file, to read only. It knows its file by `path` and never writes to it.
    +class FileTab extends ItemView {
    +  constructor(leaf) {
    +    super(leaf);
    +    this.path = "";
    +    this.line = 0;
    +    this.places = [];
    +    this.reading = null;
    +  }
    +
    +  getViewType() {
    +    return FILE_VIEW;
    +  }
    +
    +  getDisplayText() {
    +    return this.path || "File";
    +  }
    +
    +  getState() {
    +    return { path: this.path, line: this.line };
    +  }
    +
    +  async setState(state, result) {
    +    await super.setState(state, result);
    +    // Obsidian keeps the state of a tab in a file, so it is checked like a text of the terminal.
    +    if (typeof state?.path !== "string" || !/^\/[^/]/.test(state.path)) return;
    +    this.path = state.path;
    +    this.line = Number.isInteger(state.line) ? state.line : 0;
    +    this.leaf.updateHeader?.();
    +    await this.show();
    +  }
    +
    +  // Reads the file anew. Of two clicks in a row the later one counts.
    +  async show() {
    +    const reading = {};
    +    this.reading = reading;
    +    const { text, why } = await readText(this.path);
    +    if (this.reading !== reading) return;
    +    this.places = [];
    +    const body = this.element("div", { flex: "1", overflow: "auto", userSelect: "text" });
    +    const nodes = /\.(?:md|markdown)$/i.test(this.path) && text ? markdown(text) : null;
    +    if (text === undefined) body.append(this.element("p", {}, why));
    +    else if (nodes && countNodes(nodes) <= NODES_MAX) this.draw(body, nodes);
    +    else body.append(this.code(text.split(/\r\n|\n|\r/), 1, true));
    +    Object.assign(this.contentEl.style, { display: "flex", flexDirection: "column" });
    +    this.contentEl.replaceChildren(this.bar(), body);
    +    if (this.line) this.jump(body, this.line);
    +  }
    +
    +  element(tag, style = {}, text = "") {
    +    const element = this.contentEl.ownerDocument.createElement(tag);
    +    Object.assign(element.style, style);
    +    if (text) element.textContent = text;
    +    return element;
    +  }
    +
    +  bar() {
    +    const bar = this.element("div", { display: "flex", gap: "1em", paddingBottom: "0.5em" });
    +    const button = this.element("button", {}, "Show in file manager");
    +    const path = this.path;
    +    button.addEventListener("click", () => require("electron").shell.showItemInFolder(path));
    +    bar.append(this.element("div", { flex: "1", overflowWrap: "anywhere" }, path), button);
    +    return bar;
    +  }
    +
    +  // Two texts side by side and not an element per line: a file of 2 MB has many lines.
    +  code(lines, first, numbered = false) {
    +    const box = this.element("div", { display: "flex", overflowX: "auto", position: "relative" });
    +    if (numbered) {
    +      const numbers = lines.map((_, i) => first + i).join("\n");
    +      const style = { ...MONOSPACE, color: "var(--text-faint)", paddingRight: "1em" };
    +      Object.assign(style, { textAlign: "right", userSelect: "none" });
    +      box.append(this.element("pre", style, numbers));
    +    }
    +    box.append(this.element("pre", MONOSPACE, lines.join("\n")));
    +    this.places.push({ element: box, first, count: lines.length });
    +    return box;
    +  }
    +
    +  draw(parent, nodes) {
    +    for (const node of nodes) {
    +      if (typeof node === "string") {
    +        parent.append(node);
    +      } else if (node.tag === "pre") {
    +        parent.append(this.code(node.children[0].split("\n"), node.line));
    +      } else if (TAGS.has(node.tag)) {
    +        const element = this.element(node.tag, node.tag === "p" ? { whiteSpace: "pre-wrap" } : {});
    +        if (node.title) {
    +          element.title = node.title;
    +          element.style.color = "var(--link-color)";
    +        }
    +        if (node.mark) element.style.listStyleType = `"${node.mark} "`;
    +        if (node.line) this.places.push({ element, first: node.line, count: 1 });
    +        this.draw(element, node.children);
    +        parent.append(element);
    +      }
    +    }
    +  }
    +
    +  // The last place that begins at the line or above it. In a code block the line is marked.
    +  jump(body, line) {
    +    const place = this.places.findLast(({ first }) => first <= line);
    +    if (!place) return;
    +    const { element, first, count } = place;
    +    const above = Math.min(line - first, count - 1) / count;
    +    const box = element.getBoundingClientRect();
    +    body.scrollTop += box.top + above * box.height - body.getBoundingClientRect().top;
    +    if (count === 1) return;
    +    const style = { position: "absolute", left: "0", right: "0", pointerEvents: "none" };
    +    Object.assign(style, { top: `${100 * above}%`, height: `${100 / count}%` });
    +    element.append(this.element("div", { ...style, background: "var(--text-highlight-bg)" }));
    +  }
    +}
    +
    +class FilePart {
    +  constructor(plugin) {
    +    this.plugin = plugin;
    +    this.app = plugin.app;
    +  }
    +
    +  load() {
    +    this.plugin.registerView(FILE_VIEW, (leaf) => new FileTab(leaf));
    +  }
    +
    +  // In the tab that shows this file already, or in a new one.
    +  async open(path, line) {
    +    const { workspace } = this.app;
    +    const shows = (leaf) => leaf.getViewState().state?.path === path;
    +    const leaf = workspace.getLeavesOfType(FILE_VIEW).find(shows) ?? workspace.getLeaf("tab");
    +    await leaf.setViewState({ type: FILE_VIEW, active: true, state: { path, line } });
    +    await workspace.revealLeaf(leaf);
    +  }
    +}
    +
     // -- the links of one terminal -------------------------------------------------------------
     
     // xterm asks for the links of a row when the mouse enters it. It asks its providers in their
    @@ -305,9 +757,11 @@ const SHOWN =
       "md canvas base pdf avif bmp gif jpeg jpg png svg webp flac m4a mp3 ogg wav 3gp mkv mov mp4 webm";
     
     class PathPart {
    -  constructor(plugin) {
    +  constructor(plugin, files) {
         this.plugin = plugin;
         this.app = plugin.app;
    +    this.files = files;
    +    this.disk = new Disk();
         this.names = null;
       }
     
    @@ -323,19 +777,36 @@ class PathPart {
         return Boolean(view) || SHOWN.split(" ").includes(extension);
       }
     
    -  async find(passage) {
    +  // The paths that touch row `y`. What the vault knows comes first: between two matches of the
    +  // same length it counts, and Obsidian opens the file itself.
    +  async find({ text, at }, y, asked) {
    +    const { vault } = this.app;
         this.names ??= new VaultNames(
    -      this.app.vault.getFiles().filter((file) => this.isShown(file)).map((file) => file.path),
    -      this.app.vault.adapter.getBasePath(),
    +      vault.getFiles().map((file) => file.path),
    +      vault.adapter.getBasePath(),
           os.homedir(),
         );
    -    return this.names.find(passage.text);
    +    const matches = this.names.find(text);
    +    const last = at.findLastIndex((cell) => cell?.y === y);
    +    let done = 0;
    +    for (const start of pathStarts(text)) {
    +      if (start > last || !asked()) break;
    +      if (start < done) continue;
    +      const kindOf = (path) => this.disk.kindOf(path);
    +      const match = await fileFrom(text, start, os.homedir(), kindOf, asked);
    +      if (!match) continue;
    +      matches.push(match);
    +      done = match.end;
    +    }
    +    return longest(matches);
       }
     
    -  async open({ path }, line) {
    -    const file = this.app.vault.getFileByPath(path);
    -    if (!file) {
    -      new Notice(`lean-herdr: ${path} is not there any more.`);
    +  async open({ path, outside }, line) {
    +    const { vault } = this.app;
    +    const file = outside ? null : vault.getFileByPath(path);
    +    // Obsidian would hand a file it cannot show to another program.
    +    if (!file || !this.isShown(file)) {
    +      await this.files.open(outside ? path : `${vault.adapter.getBasePath()}/${path}`, line);
           return;
         }
         const state = line && file.extension === "md" ? { eState: { line: line - 1 } } : undefined;
    @@ -502,11 +973,12 @@ class TerminalPart {
     
     class LeanHerdrPlugin extends Plugin {
       onload() {
    -    const paths = new PathPart(this);
    -    for (const part of [paths, new TerminalPart(this, paths)]) part.load();
    +    const files = new FilePart(this);
    +    const paths = new PathPart(this, files);
    +    for (const part of [files, paths, new TerminalPart(this, paths)]) part.load();
       }
     }
     
     module.exports = LeanHerdrPlugin;
     // For the tests: what runs without Obsidian.
    -module.exports.logic = { cleanPaste };
    +module.exports.logic = { TAGS, cleanPaste, markdown };

@call verify(lean_herdr/obsidian/main.js)
@call gate(tests/test_obsidian_files.py)
@call commit("lean_herdr/obsidian/main.js tests/test_obsidian_files.py", "feat(obsidian): show files outside the vault in a tab to read only")
@phase-end

@phase "task-4"
@call route(implement, core, "INSTALL.md README.md lean_herdr/cli.py lean_herdr/workspace/checkcmd.py lean_herdr/workspace/obsidian.py tests/test_config_files.py tests/test_manifest.py tests/test_obsidian_install.py")
## Task 4: `lean-herdr obsidian install` and `workspace check` (spec 6.1 to 6.5, 6.7)

**Interfaces — Produces:**

- `lean_herdr.workspace.obsidian.install(*, force: bool = False) -> dict[str, Any]`, and `main(argv)` for the verb
  `obsidian`, the fourteenth.
- `lean_herdr.workspace.obsidian.plugin_warnings() -> list[str]`, used by `workspace_check`.

**Do not run the command, not even through `uv run`.** It refuses an agent, but it would look at the real vault.

Decisions:

- One edited file stops the whole call: a new `main.js` beside an old `manifest.json` would be half an update. The
  answer is `edited: …` with the names, and nothing is written.
- To tell an edited file from an older version, the command keeps the digests of what it wrote in `installed.json`
  beside the plugin. Obsidian does not read that file. It lies in the vault and not on the machine, because a vault
  can be used from two machines. Without a record a file that differs counts as edited.
- The command refuses an agent itself (`human_only`), as `plan adopt` does. Task 5 adds the locks before it.
- A folder behind a symbolic link is refused, as for every file lean-herdr writes into the vault.
- `check` compares the versions of the manifests. Whoever changes `main.js` later raises `version` in `manifest.json`.

`tests/test_manifest.py` builds a wheel and is marked `integration`. Run it once for this task:
`uv run pytest -q -m integration tests/test_manifest.py -k wheel`. If it cannot reach the package index, say so in the
report.

### Step 1 — tests

After this step `uv run pytest -q tests/test_obsidian_install.py tests/test_config_files.py` fails: there is no module `lean_herdr.workspace.obsidian`, and the two documents say nothing of it.

`tests/test_config_files.py`:

    diff --git a/tests/test_config_files.py b/tests/test_config_files.py
    index eb381e8..a809d54 100644
    --- a/tests/test_config_files.py
    +++ b/tests/test_config_files.py
    @@ -105,7 +105,12 @@ def test_install_names_every_runtime_dependency():
             # Plan runs: lean-md reads the plan's structure, pylsp serves Python workers.
             "`lean-md` >= 0.2.4",
             "pylsp",
    -        "thirteen verbs",
    +        "fourteen verbs",
    +        # The plugin in the vault: install, switch on, take away, and what it needs.
    +        "lean-herdr obsidian install",
    +        "Community plugins",
    +        ".obsidian/plugins/lean-herdr/",
    +        "Herdr Mission Control",
             "`opencode` >= 2.1.3",
             "herdr integration install opencode",
         ):
    @@ -115,6 +120,8 @@ def test_install_names_every_runtime_dependency():
     def test_readme_names_the_rights_under_opencode_and_the_upgrade():
         text = (ROOT / "README.md").read_text(encoding="utf-8")
         for requirement in (
    +        "lean-herdr obsidian install",
    +        "Herdr Mission Control",
             "opencode 2.1.3",
             "external_directory",
             ".opencode/plugins/lean-ctx-policy/index.js",

`tests/test_manifest.py`:

    diff --git a/tests/test_manifest.py b/tests/test_manifest.py
    index 2956f43..c09d609 100644
    --- a/tests/test_manifest.py
    +++ b/tests/test_manifest.py
    @@ -213,6 +213,7 @@ def test_the_wheel_ships_the_templates(tmp_path):
         wanted = {f"lean_herdr/templates/{name}" for name in LAYOUT}
         wanted.add("lean_herdr/plugin/herdr-plugin.toml")
         wanted.add("lean_herdr/templates/notes/de.toml")
    +    wanted |= {"lean_herdr/obsidian/main.js", "lean_herdr/obsidian/manifest.json"}
         assert wanted <= shipped, sorted(wanted - shipped)
         plugin_code = sorted(
             name for name in shipped if name.startswith("lean_herdr/plugin/") and name.endswith(".py")

`tests/test_obsidian_install.py`:

    diff --git a/tests/test_obsidian_install.py b/tests/test_obsidian_install.py
    new file mode 100644
    index 0000000..f557951
    --- /dev/null
    +++ b/tests/test_obsidian_install.py
    @@ -0,0 +1,174 @@
    +"""`lean-herdr obsidian install` and the line of `workspace check` about it. Every vault is a temporary one."""
    +
    +import json
    +
    +import pytest
    +
    +from lean_herdr import cli
    +from lean_herdr.workers.dispatch import AGENT_ENV, ROLE_ENV
    +from lean_herdr.workspace import obsidian
    +from lean_herdr.workspace.checkcmd import workspace_check
    +from tests.doubles import write_vault
    +
    +SHIPPED = {name: (obsidian.SOURCE / name).read_bytes() for name in obsidian.FILES}
    +VERSION = json.loads(SHIPPED["manifest.json"])["version"]
    +
    +
    +@pytest.fixture(autouse=True)
    +def the_human(monkeypatch):
    +    """The suite may run in a worker's pane; the command is the human's."""
    +    monkeypatch.delenv(AGENT_ENV, raising=False)
    +    monkeypatch.delenv(ROLE_ENV, raising=False)
    +
    +
    +@pytest.fixture
    +def vault(monkeypatch, tmp_path):
    +    write_vault(monkeypatch, tmp_path, None)
    +    path = tmp_path / "vault"
    +    (path / ".obsidian").mkdir()
    +    (path / ".obsidian" / "community-plugins.json").write_text('["herdr-obs"]')
    +    return path
    +
    +
    +@pytest.fixture
    +def run(capsys):
    +    def call(*args):
    +        assert cli.main(["obsidian", *args]) == 0
    +        return json.loads(capsys.readouterr().out)
    +
    +    return call
    +
    +
    +def files(vault):
    +    return {
    +        path.relative_to(vault).as_posix(): path.read_bytes()
    +        for path in vault.rglob("*")
    +        if path.is_file()
    +    }
    +
    +
    +def older(vault, run):
    +    """An earlier version, written by an earlier install."""
    +    run("install")
    +    folder = vault / obsidian.FOLDER
    +    old = {"main.js": b"// old\n", "manifest.json": b'{"version": "0.0.9"}\n'}
    +    for name, data in old.items():
    +        (folder / name).write_bytes(data)
    +    record = {name: obsidian._digest(data) for name, data in old.items()}
    +    (folder / obsidian.RECORD).write_text(json.dumps(record))
    +    return folder
    +
    +
    +def test_install_writes_the_plugin_and_says_how_to_switch_it_on(vault, run):
    +    before = files(vault)
    +    answer = run("install")
    +    assert answer == {
    +        "ok": True,
    +        "path": str(vault / ".obsidian/plugins/lean-herdr"),
    +        "version": VERSION,
    +        "previous": None,
    +        "written": ["main.js", "manifest.json", "installed.json"],
    +        "enable": obsidian.ENABLE,
    +    }
    +    after = files(vault)
    +    for name, data in SHIPPED.items():
    +        assert after.pop(f"{obsidian.FOLDER}/{name}") == data
    +    assert after.pop(f"{obsidian.FOLDER}/installed.json")
    +    # The list of active plugins among them: switching it on is the human's.
    +    assert after == before
    +
    +
    +def test_a_second_install_writes_nothing_and_an_older_version_is_replaced(vault, run):
    +    older(vault, run)
    +    answer = run("install")
    +    assert (answer["previous"], answer["version"]) == ("0.0.9", VERSION)
    +    assert answer["written"] == ["main.js", "manifest.json", "installed.json"]
    +    again = run("install")
    +    assert (again["ok"], again["previous"], again["written"]) == (True, VERSION, [])
    +
    +
    +@pytest.mark.parametrize("data", [b"// mine\n", b"\xff\xfe"])
    +def test_an_edited_file_stays_and_is_named_until_force(vault, run, data):
    +    folder = older(vault, run)
    +    (folder / "main.js").write_bytes(data)
    +    before = files(vault)
    +    answer = run("install")
    +    assert (answer["ok"], answer["edited"]) == (False, ["main.js"])
    +    assert answer["error"].startswith("edited: main.js in ")
    +    assert files(vault) == before, "no half update"
    +    assert run("install", "--force")["ok"] is True
    +    assert (folder / "main.js").read_bytes() == SHIPPED["main.js"]
    +
    +
    +def test_a_file_nobody_knows_counts_as_edited(vault, run):
    +    folder = vault / obsidian.FOLDER
    +    folder.mkdir(parents=True)
    +    (folder / "main.js").write_text("// from somewhere")
    +    (folder / "installed.json").write_text("[")
    +    assert run("install")["edited"] == ["main.js"]
    +
    +
    +def test_without_a_vault_or_obsidian_nothing_is_written(vault, run, monkeypatch, tmp_path):
    +    (vault / ".obsidian" / "community-plugins.json").unlink()
    +    (vault / ".obsidian").rmdir()
    +    before = files(tmp_path)
    +    assert run("install")["error"].startswith("no_obsidian: ")
    +    assert files(tmp_path) == before
    +    machine = tmp_path / "machine" / "config.toml"
    +    machine.write_text(f'vault = "{tmp_path}/none"\n')
    +    assert run("install")["error"] == f"no_vault: {tmp_path}/none is missing"
    +    machine.write_text("vault = 5\n")
    +    assert run("install")["error"].startswith("config_error: ")
    +    machine.unlink()
    +    assert run("install")["error"] == "no_vault: the machine's config.toml names no vault"
    +    assert not (tmp_path / "none").exists()
    +
    +
    +def test_a_folder_behind_a_symlink_is_refused(vault, run, tmp_path):
    +    (tmp_path / "elsewhere").mkdir()
    +    (vault / ".obsidian" / "plugins").symlink_to(tmp_path / "elsewhere")
    +    assert run("install")["error"].startswith("outside_vault: ")
    +    assert not list((tmp_path / "elsewhere").iterdir())
    +
    +
    +@pytest.mark.parametrize("name", [AGENT_ENV, ROLE_ENV])
    +def test_an_agent_may_not_install(vault, run, monkeypatch, name):
    +    monkeypatch.setenv(name, "orch")
    +    before = files(vault)
    +    for args in (["install"], ["install", "--force"]):
    +        assert run(*args)["error"].startswith("human_only: ")
    +    assert files(vault) == before
    +
    +
    +def test_a_usage_error_is_an_answer(run):
    +    for args in ([], ["remove"], ["install", "--what"]):
    +        assert run(*args)["error"].startswith("usage_error: ")
    +
    +
    +@pytest.mark.parametrize(
    +    ("there", "named"),
    +    [
    +        (None, False),
    +        ('{"version": "0.0.9"}', True),
    +        ('{"version": "x"}', True),
    +        ("[", True),
    +        (json.dumps({"version": VERSION}), False),
    +        ('{"version": "999.10.0"}', False),
    +    ],
    +)
    +def test_check_names_an_older_plugin_in_the_vault(vault, tmp_path, there, named):
    +    folder = vault / obsidian.FOLDER
    +    if there is not None:
    +        folder.mkdir(parents=True)
    +        (folder / "manifest.json").write_text(there)
    +    lines = workspace_check(root=tmp_path)["warnings"]
    +    assert any("run: lean-herdr obsidian install" in line for line in lines) is named
    +
    +
    +def test_versions_are_compared_as_numbers(vault, monkeypatch, tmp_path):
    +    folder = vault / obsidian.FOLDER
    +    folder.mkdir(parents=True)
    +    (folder / "manifest.json").write_text('{"version": "0.9.0"}')
    +    monkeypatch.setattr(obsidian, "SOURCE", tmp_path)
    +    (tmp_path / "manifest.json").write_text('{"version": "0.10.0"}')
    +    assert obsidian.plugin_warnings()

### Step 2 — implementation

After this step `uv run pytest -q tests/test_obsidian_install.py tests/test_config_files.py` passes (18 tests in `tests/test_obsidian_install.py`).

`INSTALL.md`:

    diff --git a/INSTALL.md b/INSTALL.md
    index 6b99b5b..76c58f3 100644
    --- a/INSTALL.md
    +++ b/INSTALL.md
    @@ -11,7 +11,7 @@ Herdr installs no toolchains — these things must be present:
     
     | What | What for | Installation |
     |---|---|---|
    -| `lean-herdr` (this project) | two entry points: `lean-herdr`, one binary with thirteen verbs (board, dispatch, guard, llm, models, overview, plan, plugin, providers, release, report, scan, workspace), and `pylsp`, lean-ctx's Python language server, which starts `ty server`; `ty` comes as a dependency, no `uv tool install ty` of its own | `uv tool install --reinstall "lean-herdr @ git+file:///home/tholo/Scripts/lean-herdr@dev"` — a snapshot of `dev`, the work branch of this repository, see [Updating](#updating). In a fresh clone run `git switch dev` first, and name the clone's own path. A python-lsp-server installed as a uv tool owns `pylsp` and makes this install refuse: `uv tool uninstall python-lsp-server` first |
    +| `lean-herdr` (this project) | two entry points: `lean-herdr`, one binary with fourteen verbs (board, dispatch, guard, llm, models, obsidian, overview, plan, plugin, providers, release, report, scan, workspace), and `pylsp`, lean-ctx's Python language server, which starts `ty server`; `ty` comes as a dependency, no `uv tool install ty` of its own | `uv tool install --reinstall "lean-herdr @ git+file:///home/tholo/Scripts/lean-herdr@dev"` — a snapshot of `dev`, the work branch of this repository, see [Updating](#updating). In a fresh clone run `git switch dev` first, and name the clone's own path. A python-lsp-server installed as a uv tool owns `pylsp` and makes this install refuse: `uv tool uninstall python-lsp-server` first |
     | `herdr` >= 0.9.1 (measured on 0.9.1 in this tree) | panes, agents, workspaces; 0.9.1 takes the key `ctrl+c` | see the Herdr project |
     | `lean-ctx` >= 3.10.1 | agent bus, project memory, tool profiles | `cargo install lean-ctx` |
     | `lean-md` >= 0.2.4 | a plan's structure (`lean-herdr plan`), the briefs, the skills behind the lean-ctx gateway | by hand: the release asset under `~/.local/share/lean-ctx/addons/bin/lean-md/<version>/`, then `command` and `binary_sha256` of the `lean-md` gateway entry in `~/.config/lean-ctx/config.toml`, and a lean-ctx restart; `lean-md outline - --json` must answer |
    @@ -225,6 +225,31 @@ Then check — Herdr does not reject unknown plugin events, it only warns:
     
         herdr plugin list        # expectation: no line with `warning:`
     
    +## The Obsidian plugin
    +
    +Optional. It repairs pasting in the terminal of the Obsidian plugin Herdr Mission Control
    +(`herdr-obs`, checked with 0.3.2) and turns the paths of files there into links. Install and enable
    +Herdr Mission Control first: without it this plugin does nothing. It runs on the desktop only.
    +
    +The vault is the one `~/.config/lean-herdr/config.toml` names, and Obsidian has to have opened it once:
    +
    +    vault = "/home/you/Vault"
    +
    +Then, by hand -- the command refuses every agent of lean-herdr:
    +
    +    lean-herdr obsidian install
    +
    +It writes `main.js`, `manifest.json` and `installed.json`, the digests of those two, to
    +`.obsidian/plugins/lean-herdr/` in the vault and nothing else. Switch the plugin on in Obsidian:
    +Settings > Community plugins, turn on community plugins, then `lean-herdr`.
    +
    +The same call updates it after an update of lean-herdr; `lean-herdr workspace check` says when the
    +one in the vault is older. Turn `lean-herdr` off and on again afterwards. If you edited one of the
    +files, nothing is written and the answer names it; `--force` overwrites it.
    +
    +To remove it, uninstall `lean-herdr` under Settings > Community plugins, or turn it off there and
    +delete the folder `.obsidian/plugins/lean-herdr/`.
    +
     ## Files outside the repository
     
     lean-herdr keeps its state under lean-ctx's data directory -- `$LEAN_CTX_DATA_DIR`, else

`README.md`:

    diff --git a/README.md b/README.md
    index e59c7d1..08bfbaa 100644
    --- a/README.md
    +++ b/README.md
    @@ -883,6 +883,14 @@ it has requests -- and so are password and session files untouched that long.
       and offers the one-keystroke orchestrator bootstrap. It ships inside the
       package, so code and manifest come out of one snapshot. Linking it is an
       install step: [INSTALL.md](INSTALL.md#the-herdr-plugins).
    +- `lean_herdr/obsidian/` — the Obsidian plugin `lean-herdr`. It needs the plugin
    +  Herdr Mission Control (`herdr-obs`, checked with 0.3.2) and works in the terminal of that one. Ctrl+Shift+V pastes a text once,
    +  protected against running as input and without control characters. The path of a file becomes a
    +  link, over the end of a row and with spaces, too, and opens in Obsidian: a note of the vault in a
    +  new tab, at its line where one is given, every other text file in a tab to read only that runs and
    +  loads nothing. `lean-herdr obsidian install` copies it into your vault, and the same call updates
    +  it. The command is yours: no agent may run it. [INSTALL.md](INSTALL.md#the-obsidian-plugin) says
    +  how to switch it on and how to remove it.
     - `.opencode/plugins/lean-ctx-policy/index.js` — the policy adapter that runs the
       Claude-Code hooks inside opencode, so both agent runtimes obey the same
       tool discipline. It searches the project's own `.claude/hooks` first,
    @@ -1033,6 +1041,8 @@ line to add. It also names every worker role without a `model`, for which `dispa
     nothing, and -- as soon as a role runs on claude -- a root Claude Code does not trust
     (`claude does not trust <root>`), with the `--trust-claude` line that grants it.
     
    +It names the Obsidian plugin in the vault when that is older than the one this lean-herdr ships.
    +
     `init` also spends one aborted opencode bootstrap in the project, up to eight
     seconds. opencode's first bootstrap in a project that carries a project
     plugin hangs -- and one of these files is such a plugin. The aborted

`lean_herdr/cli.py`:

    diff --git a/lean_herdr/cli.py b/lean_herdr/cli.py
    index 17e247f..26d1760 100644
    --- a/lean_herdr/cli.py
    +++ b/lean_herdr/cli.py
    @@ -1,7 +1,7 @@
    -"""One binary, thirteen verbs: `lean-herdr board | dispatch | guard | llm | models | overview | plan | plugin | providers | release | report | scan | workspace`.
    +"""One binary, fourteen verbs: `lean-herdr board | dispatch | guard | llm | models | obsidian | overview | plan | plugin | providers | release | report | scan | workspace`.
     
     A router, nothing more. Every verb hands off to a `main(argv) -> int` that
    -already exists and already keeps its own contract. Nine keep the house
    +already exists and already keeps its own contract. Ten keep the house
     contract: one JSON line on stdout, `ok` as the only truth, exit ALWAYS 0 --
     `plan brief` aside, the one plain-text answer a worker reads. Four
     do not, on purpose, because a hook or a program calls them:
    @@ -44,6 +44,7 @@ VERBS = {
         "guard": "lean_herdr.safety.guard",
         "llm": "lean_herdr.llm.llm",
         "models": "lean_herdr.llm.catalog",
    +    "obsidian": "lean_herdr.workspace.obsidian",
         "overview": "lean_herdr.board.overview",
         "plan": "lean_herdr.plan.plancmd",
         "plugin": "lean_herdr.herdrplugin.main",
    @@ -62,8 +63,8 @@ PLAIN_VERBS = {"guard": 2, "llm": 1, "plugin": 0, "scan": 1}
     
     USAGE = (
         "usage: lean-herdr "
    -    "{board|dispatch|guard|llm|models|overview|plan|plugin|providers|release|report|scan|workspace} ...\n"
    -    "  board, dispatch, models, overview, plan, providers, release, report, workspace: "
    +    "{board|dispatch|guard|llm|models|obsidian|overview|plan|plugin|providers|release|report|scan|workspace} ...\n"
    +    "  board, dispatch, models, obsidian, overview, plan, providers, release, report, workspace: "
         "one JSON line on stdout, exit 0\n"
         "  llm generate: the commit message on stdout, exit 0\n"
         "  llm prereview: the ruling on stdout, exit 1 on reject\n"

`lean_herdr/workspace/checkcmd.py`:

    diff --git a/lean_herdr/workspace/checkcmd.py b/lean_herdr/workspace/checkcmd.py
    index 6036141..72538b2 100644
    --- a/lean_herdr/workspace/checkcmd.py
    +++ b/lean_herdr/workspace/checkcmd.py
    @@ -63,6 +63,7 @@ from lean_herdr.workspace.envcheck import (
         sandbox_warning,
         vault_warnings,
     )
    +from lean_herdr.workspace.obsidian import plugin_warnings
     from lean_herdr.workspace.templating import (
         LAYOUT,
         LOCK_PATH,
    @@ -1052,6 +1053,7 @@ def workspace_check(*, root: Path | None = None, runner: Any = subprocess.run) -
             "warnings": warnings
             + ([] if sandbox is None else [sandbox])
             + vault_warnings(base)
    +        + plugin_warnings()
             + guard_warnings(base, kinds)
             + llm_warnings(data)
             + _role_warnings(base, data)

`lean_herdr/workspace/obsidian.py`:

    diff --git a/lean_herdr/workspace/obsidian.py b/lean_herdr/workspace/obsidian.py
    new file mode 100644
    index 0000000..6f89507
    --- /dev/null
    +++ b/lean_herdr/workspace/obsidian.py
    @@ -0,0 +1,172 @@
    +"""`lean-herdr obsidian install`: the Obsidian plugin out of this package into the human's vault.
    +
    +It copies `lean_herdr/obsidian/` to `.obsidian/plugins/lean-herdr/` of the vault the machine file
    +names, and touches nothing else there: switching the plugin on is the human's, in Obsidian. The
    +command is the human's as well, so it refuses an agent of lean-herdr.
    +
    +`installed.json` beside the plugin keeps the digests of what was written. A file that no longer
    +matches its digest was edited, and nothing is written over it without `--force`: half an update
    +would leave two versions that do not fit together.
    +
    +`workspace check` compares the versions of the manifests. So whoever changes `main.js` raises
    +`version` in `manifest.json`.
    +"""
    +
    +from __future__ import annotations
    +
    +import argparse
    +import hashlib
    +import json
    +import re
    +import sys
    +from pathlib import Path
    +from typing import Any, NoReturn
    +
    +from lean_herdr.board.vaultfs import VaultError, inside, write_note
    +from lean_herdr.plan.adopt import for_an_agent
    +from lean_herdr.settings import SettingsError, vault_dir
    +from lean_herdr.workers.dispatch import UsageError
    +
    +SOURCE = Path(__file__).resolve().parent.parent / "obsidian"
    +FOLDER = ".obsidian/plugins/lean-herdr"
    +MANIFEST = "manifest.json"
    +#: The manifest comes last: it names the version, and a call that broke off must not look done.
    +FILES = ("main.js", MANIFEST)
    +RECORD = "installed.json"
    +
    +ENABLE = (
    +    "Obsidian > Settings > Community plugins: turn on community plugins, then lean-herdr. "
    +    "After an update turn lean-herdr off and on again. It needs the plugin Herdr Mission Control."
    +)
    +
    +
    +def _refused(code: str, why: str, **rest: Any) -> dict[str, Any]:
    +    return {"ok": False, "error": f"{code}: {why}", **rest}
    +
    +
    +def _digest(data: bytes) -> str:
    +    return hashlib.sha256(data).hexdigest()
    +
    +
    +def _bytes(path: Path) -> bytes | None:
    +    try:
    +        return path.read_bytes()
    +    except FileNotFoundError:
    +        return None
    +
    +
    +def _object(data: bytes | None) -> dict[str, Any]:
    +    """The JSON object in `data`, `{}` for anything else."""
    +    try:
    +        found = json.loads(data or b"{}")
    +    except ValueError, RecursionError:
    +        return {}
    +    return found if isinstance(found, dict) else {}
    +
    +
    +def _version(data: bytes | None) -> str | None:
    +    version = _object(data).get("version")
    +    return version if isinstance(version, str) else None
    +
    +
    +def _numbers(version: str) -> tuple[int, ...] | None:
    +    if not re.fullmatch(r"[0-9]+(\.[0-9]+)*", version):
    +        return None
    +    return tuple(map(int, version.split(".")))
    +
    +
    +def install(*, force: bool = False) -> dict[str, Any]:
    +    """Write the plugin into the vault, or say why not. Nothing is written on a refusal.
    +
    +    Refusals: `human_only`, `no_vault`, `no_obsidian`, `edited` with the files, and the codes of
    +    `vaultfs.inside`: a folder behind a symlink is not the vault's.
    +    """
    +    if for_an_agent():
    +        return _refused("human_only", "what lies below .obsidian/ belongs to the human")
    +    vault = vault_dir()
    +    if vault is None or not vault.is_dir():
    +        why = "the machine's config.toml names no vault" if vault is None else f"{vault} is missing"
    +        return _refused("no_vault", why)
    +    if not (vault / ".obsidian").is_dir():
    +        return _refused("no_obsidian", f"{vault} has no .obsidian/ -- open it in Obsidian once")
    +    paths = {name: inside(vault, FOLDER, [name]) for name in (*FILES, RECORD)}
    +    shipped = {name: (SOURCE / name).read_bytes() for name in FILES}
    +    there = {name: _bytes(path) for name, path in paths.items()}
    +    record = _object(there[RECORD])
    +    edited = [
    +        name
    +        for name in FILES
    +        if (old := there[name]) not in (None, shipped[name]) and _digest(old) != record.get(name)
    +    ]
    +    if edited and not force:
    +        where = f"{', '.join(edited)} in {vault / FOLDER}"
    +        why = f"{where} changed since the last install -- --force overwrites"
    +        return _refused("edited", why, edited=edited)
    +    record = {name: _digest(data) for name, data in shipped.items()}
    +    texts = {name: data.decode("utf-8") for name, data in shipped.items()}
    +    texts[RECORD] = json.dumps(record, indent=2) + "\n"
    +    written = []
    +    for name, text in texts.items():
    +        if name in edited:
    +            paths[name].unlink()
    +        if write_note(paths[name], lambda _old, text=text: text):
    +            written.append(name)
    +    return {
    +        "ok": True,
    +        "path": str(vault / FOLDER),
    +        "version": _version(shipped[MANIFEST]),
    +        "previous": _version(there[MANIFEST]),
    +        "written": written,
    +        "enable": ENABLE,
    +    }
    +
    +
    +def plugin_warnings() -> list[str]:
    +    """A line when the plugin in the vault is older than this package's. Not there: no line."""
    +    try:
    +        vault = vault_dir()
    +        there = None if vault is None else _bytes(vault / FOLDER / MANIFEST)
    +    except SettingsError, OSError:
    +        return []
    +    if there is None:
    +        return []
    +    old, new = _version(there) or "", _version(_bytes(SOURCE / MANIFEST)) or ""
    +    numbers = _numbers(old)
    +    if numbers is not None and numbers >= (_numbers(new) or ()):
    +        return []
    +    line = (
    +        f"the Obsidian plugin in {vault} is {old or 'of no readable version'}, this lean-herdr "
    +        f"ships {new} -- run: lean-herdr obsidian install"
    +    )
    +    return [line]
    +
    +
    +class _Parser(argparse.ArgumentParser):
    +    """A usage error is a JSON line and exit 0, as in workspace._Parser."""
    +
    +    def error(self, message: str) -> NoReturn:
    +        raise UsageError(message)
    +
    +
    +def build_parser() -> argparse.ArgumentParser:
    +    p = _Parser(prog="lean-herdr obsidian", description=(__doc__ or "").split("\n\n")[0])
    +    p.add_argument("command", choices=["install"])
    +    p.add_argument("--force", action="store_true", help="overwrite files edited in the vault")
    +    return p
    +
    +
    +def main(argv: list[str] | None = None) -> int:
    +    """Output: one JSON line on stdout. Exit ALWAYS 0."""
    +    result: dict[str, Any]
    +    try:
    +        result = install(force=build_parser().parse_args(argv).force)
    +    except UsageError as exc:
    +        result = _refused("usage_error", str(exc))
    +    except SettingsError as exc:
    +        result = _refused("config_error", str(exc))
    +    except VaultError as exc:
    +        result = {"ok": False, "error": str(exc)}
    +    except Exception as exc:  # noqa: BLE001 -- never abort the caller
    +        result = _refused("obsidian_crashed", str(exc))
    +    sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
    +    return 0

@call verify(INSTALL.md README.md lean_herdr/cli.py lean_herdr/workspace/checkcmd.py lean_herdr/workspace/obsidian.py)
@call gate(lean_herdr/cli.py lean_herdr/workspace/checkcmd.py lean_herdr/workspace/obsidian.py tests/test_config_files.py tests/test_manifest.py tests/test_obsidian_install.py)
@call commit("INSTALL.md README.md lean_herdr/cli.py lean_herdr/workspace/checkcmd.py lean_herdr/workspace/obsidian.py tests/test_config_files.py tests/test_manifest.py tests/test_obsidian_install.py", "feat(obsidian): install the plugin with lean-herdr obsidian install")
@phase-end

@phase "task-5"
@call route(implement, core, ".lean-ctx/lean-herdr/claude/builder.json .lean-ctx/lean-herdr/claude/lite.json .lean-ctx/lean-herdr/claude/orchestrator.json .lean-ctx/lean-herdr/claude/plan-reviewer.json .lean-ctx/lean-herdr/claude/plan-writer.json .lean-ctx/lean-herdr/claude/reviewer.json .lean-ctx/lean-herdr/templates.lock.json README.md lean_herdr/safety/guard.py lean_herdr/templates/claude/builder.json lean_herdr/templates/claude/orchestrator.json lean_herdr/templates/claude/plan-reviewer.json lean_herdr/templates/claude/plan-writer.json lean_herdr/templates/claude/reviewer.json tests/test_guard.py tests/test_worker_permissions.py")
## Task 5: no agent runs it (spec 6.6)

This task changes protected files. Name each of them with its path in the report; the list stands under
"Protected files" at the top of the plan and in the route above.

Decisions:

- The guard refuses the whole verb for every role, whatever stands behind it.
- The claude role files get one `deny` line each, beside the one for `plan adopt`. `lite.json` is this repository's own
  role and has no template.
- opencode's roles deny everything they do not name, so `opencode.jsonc` stays as it is. A test holds that.
- The role prompts stay as they are: the command, the guard and the permissions say no.
- `templates.lock.json` carries the digests of the five templates as `init` would write them. Do not run
  `lean-herdr workspace init` for it. Whoever fixes a template carries the fix to its copy and to the lock entry as
  well; `tests/test_templates.py` tells when they differ.

### Step 1 — tests

After this step `uv run pytest -q tests/test_guard.py tests/test_worker_permissions.py` fails: nothing refuses the command yet.

`tests/test_guard.py`:

    diff --git a/tests/test_guard.py b/tests/test_guard.py
    index ad3c633..76dbc85 100644
    --- a/tests/test_guard.py
    +++ b/tests/test_guard.py
    @@ -80,6 +80,9 @@ FOR_ALL = [
         ("lean-herdr plan adopt shop --spec x", HUMAN),
         ("uv run lean-herdr plan adopt shop", HUMAN),
         ("python3 -m lean_herdr.cli plan adopt shop", HUMAN),
    +    ("lean-herdr obsidian install", HUMAN),
    +    ("cd /x && uv run lean-herdr obsidian install --force", HUMAN),
    +    ("lean-herdr obsidian install 'open", UNREADABLE),
         ("lean-herdr plan land shop --approve abc", HUMAN),
         ("lean-herdr plan land --approve=abc shop", HUMAN),
         ("lean-herdr plan land shop --app abc", HUMAN),

`tests/test_worker_permissions.py`:

    diff --git a/tests/test_worker_permissions.py b/tests/test_worker_permissions.py
    index a21ac46..98063d9 100644
    --- a/tests/test_worker_permissions.py
    +++ b/tests/test_worker_permissions.py
    @@ -69,6 +69,8 @@ PUSH_AND_MERGE = ("Bash(git push:*)", "Bash(wt merge:*)", "Bash(wt step push:*)"
     
     #: Approving a plan is the human's, or their planning session's.
     ADOPT = "Bash(lean-herdr plan adopt:*)"
    +#: What lies below `.obsidian/` in the vault is the human's (spec terminal-plugin 6.6).
    +OBSIDIAN = "Bash(lean-herdr obsidian:*)"
     #: What the orchestrator may run of herdr: find the worktree, set `esc=`.
     ORCHESTRATOR_HERDR = (
         "herdr worktree list *",
    @@ -546,8 +548,16 @@ def test_the_claude_orchestrator_writes_nothing(gate_root):
             assert rule in denied, f"claude/orchestrator.json does not deny {rule}"
     
     
    -def test_the_claude_builder_blocks_push_merge_and_approval_and_nothing_else(gate_root):
    -    assert claude_rules("builder", "deny", gate_root) == [*PUSH_AND_MERGE, ADOPT]
    +def test_the_claude_builder_blocks_push_merge_and_what_is_the_humans_alone(gate_root):
    +    assert claude_rules("builder", "deny", gate_root) == [*PUSH_AND_MERGE, OBSIDIAN, ADOPT]
    +
    +
    +@pytest.mark.parametrize("role", ROLES)
    +def test_no_role_may_install_the_obsidian_plugin(role, gate_root):
    +    assert OBSIDIAN in claude_rules(role, "deny", gate_root), f"claude/{role}.json"
    +    assert not [rule for rule in claude_allow(gate_root) if "obsidian" in rule]
    +    for call in ("install", "install --force"):
    +        assert not may(role, f"lean-herdr obsidian {call}", gate_root), role
     
     
     @pytest.mark.parametrize("role", CLAUDE_ROLES)
    @@ -556,10 +566,11 @@ def test_no_claude_role_may_approve_a_plan(role, gate_root):
         assert ADOPT not in claude_allow(gate_root)
     
     
    -def test_the_lite_role_may_not_approve_a_plan_either():
    +def test_the_lite_role_may_not_do_what_is_the_humans_either():
         """This repository's own cheap role; `init` does not ship it."""
         path = ROOT / ".lean-ctx" / "lean-herdr" / "claude" / "lite.json"
    -    assert ADOPT in json.loads(path.read_text(encoding="utf-8"))["permissions"]["deny"]
    +    denied = json.loads(path.read_text(encoding="utf-8"))["permissions"]["deny"]
    +    assert {ADOPT, OBSIDIAN} <= set(denied)
     
     
     @pytest.mark.parametrize("role", ROLES)

### Step 2 — implementation

After this step `uv run pytest -q tests/test_guard.py tests/test_worker_permissions.py` passes (both files).

`.lean-ctx/lean-herdr/claude/builder.json`:

    diff --git a/.lean-ctx/lean-herdr/claude/builder.json b/.lean-ctx/lean-herdr/claude/builder.json
    index 57c033d..b9b9613 100644
    --- a/.lean-ctx/lean-herdr/claude/builder.json
    +++ b/.lean-ctx/lean-herdr/claude/builder.json
    @@ -24,6 +24,7 @@
           "Bash(git push:*)",
           "Bash(wt merge:*)",
           "Bash(wt step push:*)",
    +      "Bash(lean-herdr obsidian:*)",
           "Bash(lean-herdr plan adopt:*)"
         ]
       }

`.lean-ctx/lean-herdr/claude/lite.json`:

    diff --git a/.lean-ctx/lean-herdr/claude/lite.json b/.lean-ctx/lean-herdr/claude/lite.json
    index 57c033d..b9b9613 100644
    --- a/.lean-ctx/lean-herdr/claude/lite.json
    +++ b/.lean-ctx/lean-herdr/claude/lite.json
    @@ -24,6 +24,7 @@
           "Bash(git push:*)",
           "Bash(wt merge:*)",
           "Bash(wt step push:*)",
    +      "Bash(lean-herdr obsidian:*)",
           "Bash(lean-herdr plan adopt:*)"
         ]
       }

`.lean-ctx/lean-herdr/claude/orchestrator.json`:

    diff --git a/.lean-ctx/lean-herdr/claude/orchestrator.json b/.lean-ctx/lean-herdr/claude/orchestrator.json
    index dc58d8c..3c573c6 100644
    --- a/.lean-ctx/lean-herdr/claude/orchestrator.json
    +++ b/.lean-ctx/lean-herdr/claude/orchestrator.json
    @@ -49,6 +49,7 @@
           "Bash(herdr pane:*)",
           "Bash(git push:*)",
           "Bash(wt step push:*)",
    +      "Bash(lean-herdr obsidian:*)",
           "Bash(lean-herdr plan adopt:*)"
         ]
       }

`.lean-ctx/lean-herdr/claude/plan-reviewer.json`:

    diff --git a/.lean-ctx/lean-herdr/claude/plan-reviewer.json b/.lean-ctx/lean-herdr/claude/plan-reviewer.json
    index 39fd4d0..0c5a377 100644
    --- a/.lean-ctx/lean-herdr/claude/plan-reviewer.json
    +++ b/.lean-ctx/lean-herdr/claude/plan-reviewer.json
    @@ -26,6 +26,7 @@
           "Bash(git push:*)",
           "Bash(wt merge:*)",
           "Bash(wt step push:*)",
    +      "Bash(lean-herdr obsidian:*)",
           "Bash(lean-herdr plan adopt:*)",
           "Bash(uv run ruff check)",
           "Bash(uv run ruff format --check:*)",

`.lean-ctx/lean-herdr/claude/plan-writer.json`:

    diff --git a/.lean-ctx/lean-herdr/claude/plan-writer.json b/.lean-ctx/lean-herdr/claude/plan-writer.json
    index b3761b0..d4812b6 100644
    --- a/.lean-ctx/lean-herdr/claude/plan-writer.json
    +++ b/.lean-ctx/lean-herdr/claude/plan-writer.json
    @@ -20,6 +20,7 @@
           "Bash(git push:*)",
           "Bash(wt merge:*)",
           "Bash(wt step push:*)",
    +      "Bash(lean-herdr obsidian:*)",
           "Bash(lean-herdr plan adopt:*)"
         ]
       }

`.lean-ctx/lean-herdr/claude/reviewer.json`:

    diff --git a/.lean-ctx/lean-herdr/claude/reviewer.json b/.lean-ctx/lean-herdr/claude/reviewer.json
    index 3478307..c0bd648 100644
    --- a/.lean-ctx/lean-herdr/claude/reviewer.json
    +++ b/.lean-ctx/lean-herdr/claude/reviewer.json
    @@ -26,6 +26,7 @@
           "Bash(git push:*)",
           "Bash(wt merge:*)",
           "Bash(wt step push:*)",
    +      "Bash(lean-herdr obsidian:*)",
           "Bash(lean-herdr plan adopt:*)",
           "mcp__lean-ctx__ctx_patch",
           "mcp__lean-ctx__ctx_edit",

`.lean-ctx/lean-herdr/templates.lock.json`:

    diff --git a/.lean-ctx/lean-herdr/templates.lock.json b/.lean-ctx/lean-herdr/templates.lock.json
    index aec9bb6..f130a61 100644
    --- a/.lean-ctx/lean-herdr/templates.lock.json
    +++ b/.lean-ctx/lean-herdr/templates.lock.json
    @@ -6,11 +6,11 @@
         ".lean-ctx/lean-herdr/briefs/plan-review.lmd.md": "c6200b11718f52a52cf3a0da0e66bac92ecaad0ab9c14cc5c3b12c03b7f2587c",
         ".lean-ctx/lean-herdr/briefs/plan.lmd.md": "7b54e3b07a67cd35750b19ec49b2a80e10c3deb7da66cacee617819749c541aa",
         ".lean-ctx/lean-herdr/briefs/review.lmd.md": "7258375e7ad9e5c2ef7cd7953d2b74425a7a0f958c72c0ff4725658f5fc1ca8b",
    -    ".lean-ctx/lean-herdr/claude/builder.json": "2d212196bb56e012ae49ccbf0d76a54e2d36f5adfe335ddb4da49ed182cb9aa7",
    -    ".lean-ctx/lean-herdr/claude/orchestrator.json": "1c585b1a00470939efbd474b125a36ab2eb5e733bbbf4ad912e1e1df3234da6c",
    -    ".lean-ctx/lean-herdr/claude/plan-reviewer.json": "61c07aaef704be0496233d75c8465ce2a7f5d557034669a484c5ed07594d1864",
    -    ".lean-ctx/lean-herdr/claude/plan-writer.json": "ea4879484fc5634241470d3439c55aba9428ba4077d185439fbc3c6e90a1349d",
    -    ".lean-ctx/lean-herdr/claude/reviewer.json": "c472b17749a3a7ec202083238d56e35fec2349c05b692178bc4ea3adda837694",
    +    ".lean-ctx/lean-herdr/claude/builder.json": "e032536720a5db37fc751d1868e55fa75a5bc7f604f29fd0037f1ab0c23ae0b7",
    +    ".lean-ctx/lean-herdr/claude/orchestrator.json": "3018d377f458754f5c81d7a69995c7ba0ea16d154d2de64b2966d21a52171f6e",
    +    ".lean-ctx/lean-herdr/claude/plan-reviewer.json": "cd9f9a7bc8d5e8b398bc1795d91094908678f653e77d674224b41a3aba1043f6",
    +    ".lean-ctx/lean-herdr/claude/plan-writer.json": "112f488add49ad0f7161cfcb50071886e169f4fb7ac39ed777636d04dc457aa3",
    +    ".lean-ctx/lean-herdr/claude/reviewer.json": "01165a3b63fa1d6eaf12a5c3a2a4681ebf99c93a2e613cef9c7da2bac09b4518",
         ".lean-ctx/lean-herdr/config.toml": "a00248aeb4239da213ce7a7fa78d3dc60f1119f59e690b6878d2037d49b9bbc3",
         ".lean-ctx/lean-herdr/roles/builder.md": "3f47e9a15fcf061e4d57bf28e22103c691aed9e0ab710f71bf0487d8c21c51c0",
         ".lean-ctx/lean-herdr/roles/orchestrator.md": "15cf47fbf7d4fda5c0f60b74e3d3f7de33d7bd4c18e8edb32cba3e293e8477bd",

`README.md`:

    diff --git a/README.md b/README.md
    index 08bfbaa..97e03d1 100644
    --- a/README.md
    +++ b/README.md
    @@ -970,10 +970,10 @@ look alone: `--approve` is yours), `lean-herdr overview`,
     
     A deny rule covers Claude Code's own Bash tool. Every role file therefore also runs `lean-herdr guard`
     before Bash, Monitor and the lean-ctx tools that start a shell, `ctx_call` included. It refuses, for
    -every role, `git push`, `wt step push`, `lean-herdr plan adopt`, `lean-herdr plan land --approve`,
    -`lean-herdr release --approve`, `--no-verify`, `git commit -n`, `--no-hooks`, setting `core.hooksPath`
    -and `pre-commit uninstall`; for every role but the orchestrator also `wt merge`, `lean-herdr plan land`
    -and `lean-herdr release`. The orchestrator's `wt merge` has to name its target as a plain branch name,
    +every role, `git push`, `wt step push`, `lean-herdr plan adopt`, `lean-herdr obsidian`,
    +`lean-herdr plan land --approve`, `lean-herdr release --approve`, `--no-verify`,
    +`git commit -n`, `--no-hooks`, setting `core.hooksPath` and `pre-commit uninstall`; for every role but the orchestrator
    +also `wt merge`, `lean-herdr plan land` and `lean-herdr release`. The orchestrator's `wt merge` has to name its target as a plain branch name,
     and it is refused where that target is the main branch beside a `work` branch of its own, or where the
     guard cannot read which branches these are.
     

`lean_herdr/safety/guard.py`:

    diff --git a/lean_herdr/safety/guard.py b/lean_herdr/safety/guard.py
    index f3069aa..9ffd01d 100644
    --- a/lean_herdr/safety/guard.py
    +++ b/lean_herdr/safety/guard.py
    @@ -53,7 +53,10 @@ UNREADABLE = (
         "command per call, and a long text in a file or in a quoted here-document."
     )
     
    -_WORDS = r"push|adopt|merge|--approve|--no-verify|--no-hooks|core\.hookspath|uninstall"
    +_WORDS = (
    +    r"push|adopt|merge|--approve|--no-verify|--no-hooks|core\.hookspath|uninstall"
    +    r"|obsidian\b[^\n]*\binstall"
    +)
     _COMMIT_N = r"|commit\b[^\n]*\s-[a-z]*n"
     
     
    @@ -149,7 +152,7 @@ def _plan_command(args: list[str]) -> str:
     def _lean_herdr(args: list[str], role: str) -> str | None:
         verb = args[0] if args else ""  # the router takes no option before it
         command = _plan_command(args[1:]) if verb == "plan" else ""
    -    if command == "adopt":
    +    if command == "adopt" or verb == "obsidian":
             return HUMAN
         if verb != "release" and command != "land":
             return None

`lean_herdr/templates/claude/builder.json`:

    diff --git a/lean_herdr/templates/claude/builder.json b/lean_herdr/templates/claude/builder.json
    index 307886d..e948eee 100644
    --- a/lean_herdr/templates/claude/builder.json
    +++ b/lean_herdr/templates/claude/builder.json
    @@ -24,6 +24,7 @@
           "Bash(git push:*)",
           "Bash(wt merge:*)",
           "Bash(wt step push:*)",
    +      "Bash(lean-herdr obsidian:*)",
           "Bash(lean-herdr plan adopt:*)"
         ]
       }

`lean_herdr/templates/claude/orchestrator.json`:

    diff --git a/lean_herdr/templates/claude/orchestrator.json b/lean_herdr/templates/claude/orchestrator.json
    index dc58d8c..3c573c6 100644
    --- a/lean_herdr/templates/claude/orchestrator.json
    +++ b/lean_herdr/templates/claude/orchestrator.json
    @@ -49,6 +49,7 @@
           "Bash(herdr pane:*)",
           "Bash(git push:*)",
           "Bash(wt step push:*)",
    +      "Bash(lean-herdr obsidian:*)",
           "Bash(lean-herdr plan adopt:*)"
         ]
       }

`lean_herdr/templates/claude/plan-reviewer.json`:

    diff --git a/lean_herdr/templates/claude/plan-reviewer.json b/lean_herdr/templates/claude/plan-reviewer.json
    index 373409e..3e4b4de 100644
    --- a/lean_herdr/templates/claude/plan-reviewer.json
    +++ b/lean_herdr/templates/claude/plan-reviewer.json
    @@ -26,6 +26,7 @@
           "Bash(git push:*)",
           "Bash(wt merge:*)",
           "Bash(wt step push:*)",
    +      "Bash(lean-herdr obsidian:*)",
           "Bash(lean-herdr plan adopt:*)",
           "Bash({{lean-herdr:lint}})",
           "Bash(uv run ruff format --check:*)",

`lean_herdr/templates/claude/plan-writer.json`:

    diff --git a/lean_herdr/templates/claude/plan-writer.json b/lean_herdr/templates/claude/plan-writer.json
    index b3761b0..d4812b6 100644
    --- a/lean_herdr/templates/claude/plan-writer.json
    +++ b/lean_herdr/templates/claude/plan-writer.json
    @@ -20,6 +20,7 @@
           "Bash(git push:*)",
           "Bash(wt merge:*)",
           "Bash(wt step push:*)",
    +      "Bash(lean-herdr obsidian:*)",
           "Bash(lean-herdr plan adopt:*)"
         ]
       }

`lean_herdr/templates/claude/reviewer.json`:

    diff --git a/lean_herdr/templates/claude/reviewer.json b/lean_herdr/templates/claude/reviewer.json
    index 3478307..c0bd648 100644
    --- a/lean_herdr/templates/claude/reviewer.json
    +++ b/lean_herdr/templates/claude/reviewer.json
    @@ -26,6 +26,7 @@
           "Bash(git push:*)",
           "Bash(wt merge:*)",
           "Bash(wt step push:*)",
    +      "Bash(lean-herdr obsidian:*)",
           "Bash(lean-herdr plan adopt:*)",
           "mcp__lean-ctx__ctx_patch",
           "mcp__lean-ctx__ctx_edit",

@call verify(.lean-ctx/lean-herdr/claude/builder.json .lean-ctx/lean-herdr/claude/lite.json .lean-ctx/lean-herdr/claude/orchestrator.json .lean-ctx/lean-herdr/claude/plan-reviewer.json .lean-ctx/lean-herdr/claude/plan-writer.json .lean-ctx/lean-herdr/claude/reviewer.json .lean-ctx/lean-herdr/templates.lock.json README.md lean_herdr/safety/guard.py lean_herdr/templates/claude/builder.json lean_herdr/templates/claude/orchestrator.json lean_herdr/templates/claude/plan-reviewer.json lean_herdr/templates/claude/plan-writer.json lean_herdr/templates/claude/reviewer.json)
@call gate(lean_herdr/safety/guard.py tests/test_guard.py tests/test_worker_permissions.py)
@call commit(".lean-ctx/lean-herdr/claude/builder.json .lean-ctx/lean-herdr/claude/lite.json .lean-ctx/lean-herdr/claude/orchestrator.json .lean-ctx/lean-herdr/claude/plan-reviewer.json .lean-ctx/lean-herdr/claude/plan-writer.json .lean-ctx/lean-herdr/claude/reviewer.json .lean-ctx/lean-herdr/templates.lock.json README.md lean_herdr/safety/guard.py lean_herdr/templates/claude/builder.json lean_herdr/templates/claude/orchestrator.json lean_herdr/templates/claude/plan-reviewer.json lean_herdr/templates/claude/plan-writer.json lean_herdr/templates/claude/reviewer.json tests/test_guard.py tests/test_worker_permissions.py", "feat(guard): keep every agent off lean-herdr obsidian")
@phase-end
