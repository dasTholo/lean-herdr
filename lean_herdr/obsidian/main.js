"use strict";

// The Obsidian plugin of lean-herdr: plain JavaScript, loaded as it stands.
//
// The functions of the first sections know nothing of Obsidian; tests/test_obsidian_*.py run
// them with node. The parts below them, one class each, connect them to Obsidian. The plugin
// class at the end only starts the parts, so a further one is a class and a line there.

const os = require("os");

const { Notice, Plugin } = require("obsidian");

// -- the terminal of herdr-obs, checked with 0.3.2 ---------------------------------------

const TERMINAL_PLUGIN = "herdr-obs";
const TERMINAL_VIEW = "herdr-terminal-view";
const TERMINAL_HOST = ".herdr-terminal-host";
// A view that opens has no terminal for a moment. What is missing after this time is gone.
const SETTLE_MS = 5000;

// -- pasting -----------------------------------------------------------------------------

// Control characters but tab and line break, and the characters that turn the direction of
// writing around. ESC and U+009B could end a bracketed paste, and the rest would run as input.
const UNSAFE = /[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/g;

function isPasteKey(event) {
  const plain = event.ctrlKey && event.shiftKey && !event.altKey && !event.metaKey;
  return Boolean(plain) && String(event.key).toLowerCase() === "v";
}

function cleanPaste(text) {
  const clean = text.replace(UNSAFE, "");
  return { text: clean, removed: text.length - clean.length };
}

// -- the text of a terminal ----------------------------------------------------------------

// Herdr draws its panes side by side into one terminal, with these lines between them.
const BORDERS = "│┃║┆┇┊┋╎╏";
// Stands in a text where a row ends and the next one goes on: for nothing or for a space.
const JOIN = "\n";
// So many rows above and below the one with the mouse may belong to a path.
const ROWS = 8;
// A program may leave so many columns free at the right edge and break a word all the same.
const SLACK = 8;

// A row cut at the border lines: pieces with the columns from..to, without blanks at the end.
function pieces(line, cols) {
  const found = [];
  let [from, cells] = [0, []];
  for (let x = 0; x <= cols; x += 1) {
    const cell = x < cols ? line.getCell(x) : undefined;
    const text = cell?.getChars() || " ";
    if (x === cols || BORDERS.includes(text)) {
      while (cells.at(-1)?.text === " ") cells.pop();
      found.push({ from, to: x, cells, wrapped: line.isWrapped && from === 0 && x === cols });
      [from, cells] = [x + 1, []];
    } else if (cell?.getWidth() !== 0) {
      cells.push({ text: text.normalize("NFC"), x, end: x + (cell?.getWidth() ?? 1) });
    }
  }
  return found;
}

function freeColumns(piece) {
  return piece.to - (piece.cells.at(-1)?.end ?? piece.from);
}

// Whether the text of `upper` may go on in `lower`: the next word had no room left there.
function runsOn(upper, lower) {
  if (!upper.cells.length || !lower.cells.length) return false;
  if (lower.wrapped) return true;
  const word = lower.cells.slice(lower.cells.findIndex((cell) => cell.text !== " "));
  const gap = word.findIndex((cell) => cell.text === " ");
  const width = word.at(gap === -1 ? -1 : gap - 1).end - word[0].x;
  return freeColumns(upper) <= Math.max(SLACK, width);
}

// The rows a path through `piece` in row `y` may run over, all within the same pane.
function rowsAround(rowAt, y, piece) {
  const inPane = (n) => rowAt(n)?.find((one) => one.from === piece.from && one.to === piece.to);
  const rows = [{ y, piece }];
  for (let n = y - 1, above; n >= y - ROWS && (above = inPane(n)); n -= 1) {
    if (!runsOn(above, rows[0].piece)) break;
    rows.unshift({ y: n, piece: above });
  }
  for (let n = y + 1, below; n <= y + ROWS && (below = inPane(n)); n += 1) {
    if (!runsOn(rows.at(-1).piece, below)) break;
    rows.push({ y: n, piece: below });
  }
  return rows;
}

// Those rows as one text. `at` tells for each of its characters the cell it stands in, `full`
// holds the places of a JOIN behind a row that is used up to its last column.
function passageOf(rows) {
  const passage = { text: "", at: [], full: new Set() };
  rows.forEach(({ y, piece }, i) => {
    if (i) {
      if (freeColumns(rows[i - 1].piece) <= 0) passage.full.add(passage.text.length);
      passage.text += JOIN;
      passage.at.push(null);
    }
    const first = piece.cells.findIndex((cell) => cell.text !== " ");
    for (const { text, x, end } of piece.cells.slice(Math.max(first, 0))) {
      passage.text += text;
      for (let unit = 0; unit < text.length; unit += 1) passage.at.push({ x, end, y });
    }
  });
  return passage;
}

// The cells of a match in row `y`, as xterm counts them: from 1, the last one included. Each
// row gets a link of its own: one over several rows would cover the panes beside it, too.
function rangeIn({ at }, { start, end }, y) {
  const cells = at.slice(start, end).filter((cell) => cell?.y === y);
  if (!cells.length) return null;
  return { start: { x: cells[0].x + 1, y: y + 1 }, end: { x: cells.at(-1).end, y: y + 1 } };
}

// -- where a path begins and ends ----------------------------------------------------------

const WORD = /[\p{L}\p{M}\p{N}_]/u;
// In front of a path these make it a part of a longer one: `docs/x`, `./x`, `…/x`.
const LONGER = /[\p{L}\p{M}\p{N}_\-.~…*}/\\]/u;
// A removed line of a diff and an option may stand right in front of a path: `-/x`, `-I/x`.
const BEFORE_PATH = /(?:^|[^\p{L}\p{M}\p{N}_\-.~…*}/\\])(?:-{1,2}[A-Za-z]?)?$/u;

function isGap(char) {
  return char === undefined || char === " " || char === JOIN;
}

// A row break is a gap, but behind a slash the path goes on: `docs/` and `x.md` in the next row.
function nameStartsAt(text, i) {
  return text.slice(i - 2, i) !== `/${JOIN}` && (isGap(text[i - 1]) || !LONGER.test(text[i - 1]));
}

function pathStartsAt(text, i) {
  return BEFORE_PATH.test(text.slice(Math.max(0, i - 4), i));
}

// Whether a file name may end in front of `text[i]`: no letter goes on, and no extension.
function endsAt(text, i) {
  const [last, next] = [text[i - 1], text[i]];
  if (isGap(last)) return false;
  if (isGap(next)) return true;
  if ("/~".includes(next) || /[\p{M}\udc00-\udfff]/u.test(next)) return false;
  if (WORD.test(last) && WORD.test(next)) return false;
  return !(".-".includes(next) && WORD.test(text[i + 1] ?? ""));
}

// Where `name` begins when it ends in front of `text[end]`, or -1.
function startOf(text, end, name) {
  let [i, left] = [end, name.length];
  while (left > 0) {
    if (i === 0) return -1;
    i -= 1;
    if (text[i] === name[left - 1]) left -= 1;
    else if (text[i] !== JOIN) return -1;
    else if (name[left - 1] === " ") left -= 1;
  }
  return i;
}

// The line number behind a path, `:120` or `:120:7`, and where the link ends with it.
function lineAfter({ text, full }, end) {
  let i = end + (text[end] === JOIN ? 1 : 0);
  if (text[i] !== ":") return { end, line: 0 };
  i += text[i + 1] === JOIN ? 2 : 1;
  let digits = "";
  for (; digits.length < 7; i += 1) {
    if (/\d/.test(text[i] ?? "")) digits += text[i];
    else if (!digits || !full.has(i) || !/\d/.test(text[i + 1] ?? "")) break;
  }
  if (!digits || WORD.test(text[i] ?? "")) return { end, line: 0 };
  const column = /^:\d{1,7}/.exec(text.slice(i, i + 8))?.[0] ?? "";
  return { end: i + column.length, line: Number(digits) };
}

// Of matches over each other the longest one, in the order of the text.
function longest(matches) {
  const chosen = [];
  const size = (match) => match.end - match.start;
  for (const match of [...matches].sort((a, b) => size(b) - size(a))) {
    if (chosen.every((one) => match.end <= one.start || one.end <= match.start)) chosen.push(match);
  }
  return chosen.sort((a, b) => a.start - b.start);
}

// -- the files of the vault ----------------------------------------------------------------

// Finds the known paths in a text. A name is looked up by its last word, so a vault with
// thousands of notes costs no more than a small one, and nobody guesses where a name begins.
class VaultNames {
  constructor(paths, root, home) {
    const base = root.normalize("NFC").replace(/\/$/, "");
    const above = home.normalize("NFC").replace(/\/$/, "");
    this.roots = [`${base}/`];
    if (above && base.startsWith(`${above}/`)) this.roots.push(`~${base.slice(above.length)}/`);
    this.words = new Map();
    this.count = new Map();
    for (const path of paths) {
      const known = path.normalize("NFC");
      const name = known.slice(known.lastIndexOf("/") + 1);
      const word = name.slice(name.lastIndexOf(" ") + 1);
      if (!this.words.has(word)) this.words.set(word, []);
      this.words.get(word).push({ path, known, name });
      this.count.set(name, (this.count.get(name) ?? 0) + 1);
    }
  }

  find(text) {
    const matches = [];
    for (let end = 1; end <= text.length; end += 1) {
      if (!endsAt(text, end)) continue;
      const before = /[^ /]*$/.exec(text.slice(Math.max(0, end - 300), end))[0];
      // The word may run over the end of a row or begin behind it.
      const words = new Set([before.replaceAll(JOIN, "")]);
      for (let i = before.indexOf(JOIN); i !== -1; i = before.indexOf(JOIN, i + 1)) {
        words.add(before.slice(i + 1).replaceAll(JOIN, ""));
      }
      for (const word of words) {
        for (const entry of this.words.get(word) ?? []) {
          const start = this.start(text, end, entry);
          if (start !== -1) matches.push({ start, end, path: entry.path });
        }
      }
    }
    return longest(matches);
  }

  // Where this file is named in front of `end`: by its absolute path, its path or its name.
  start(text, end, { known, name }) {
    const at = startOf(text, end, known);
    if (at !== -1) {
      for (const root of this.roots) {
        const start = startOf(text, at, root);
        if (start !== -1 && pathStartsAt(text, start)) return start;
      }
      if (known !== name && nameStartsAt(text, at)) return at;
    }
    if (this.count.get(name) !== 1) return -1;
    const start = startOf(text, end, name);
    return start !== -1 && nameStartsAt(text, start) ? start : -1;
  }
}

// -- the links of one terminal -------------------------------------------------------------

// xterm asks for the links of a row when the mouse enters it. It asks its providers in their
// order, and the ones of herdr-obs were there first: where they have a link, theirs counts.
class PathLinks {
  constructor(terminal, paths) {
    this.terminal = terminal;
    this.paths = paths;
    this.question = null;
  }

  // Only the newest question gets an answer: xterm would take a late one for the new row's.
  provideLinks(row, callback) {
    const question = {};
    this.question = question;
    const asked = () => this.question === question;
    this.links(row - 1, asked).then(
      (links) => asked() && callback(links.length ? links : undefined),
      (error) => {
        console.warn("[lean-herdr] no links in this row:", error);
        if (asked()) callback(undefined);
      },
    );
  }

  async links(y, asked) {
    const { terminal } = this;
    const rows = new Map();
    const rowAt = (n) => {
      if (!rows.has(n)) {
        const line = n < 0 ? undefined : terminal.buffer.active.getLine(n);
        rows.set(n, line && pieces(line, terminal.cols));
      }
      return rows.get(n);
    };
    const links = [];
    for (const piece of rowAt(y) ?? []) {
      if (!piece.cells.length) continue;
      const passage = passageOf(rowsAround(rowAt, y, piece));
      for (const found of await this.paths.find(passage, y, asked)) {
        const { end, line } = lineAfter(passage, found.end);
        const range = rangeIn(passage, { start: found.start, end }, y);
        if (!range) continue;
        const text = passage.text.slice(found.start, end).replaceAll(JOIN, "");
        // The left button alone.
        const activate = (event) => event?.button || this.paths.open(found, line);
        links.push({ text, range, activate });
      }
    }
    return links;
  }
}

// -- the part that knows the files ---------------------------------------------------------

// What Obsidian shows itself, for a version that does not tell.
const SHOWN =
  "md canvas base pdf avif bmp gif jpeg jpg png svg webp flac m4a mp3 ogg wav 3gp mkv mov mp4 webm";

class PathPart {
  constructor(plugin) {
    this.plugin = plugin;
    this.app = plugin.app;
    this.names = null;
  }

  load() {
    const { plugin, app } = this;
    for (const name of ["create", "delete", "rename"]) {
      plugin.registerEvent(app.vault.on(name, () => (this.names = null)));
    }
  }

  isShown({ extension }) {
    const view = this.app.viewRegistry?.getTypeByExtension?.(extension);
    return Boolean(view) || SHOWN.split(" ").includes(extension);
  }

  async find(passage) {
    this.names ??= new VaultNames(
      this.app.vault.getFiles().filter((file) => this.isShown(file)).map((file) => file.path),
      this.app.vault.adapter.getBasePath(),
      os.homedir(),
    );
    return this.names.find(passage.text);
  }

  async open({ path }, line) {
    const file = this.app.vault.getFileByPath(path);
    if (!file) {
      new Notice(`lean-herdr: ${path} is not there any more.`);
      return;
    }
    const state = line && file.extension === "md" ? { eState: { line: line - 1 } } : undefined;
    await this.app.workspace.getLeaf("tab").openFile(file, state);
  }
}

// -- the part that looks after the terminals ---------------------------------------------

class TerminalPart {
  constructor(plugin, paths) {
    this.plugin = plugin;
    this.app = plugin.app;
    this.paths = paths;
    this.links = new Map();
    this.windows = new Map();
    this.timer = null;
    this.reported = false;
    this.off = false;
  }

  load() {
    const { plugin, app } = this;
    plugin.register(() => this.unload());
    for (const name of ["layout-change", "active-leaf-change"]) {
      plugin.registerEvent(app.workspace.on(name, () => this.scan()));
    }
    plugin.registerEvent(app.workspace.on("window-close", (_, win) => this.unwatch(win)));
    app.workspace.onLayoutReady(() => this.scan());
  }

  unload() {
    this.off = true;
    for (const terminal of [...this.links.keys()]) this.detach(terminal);
    for (const win of [...this.windows.keys()]) this.unwatch(win);
    window.clearTimeout(this.timer);
  }

  // The views of herdr-obs that are really there: a tab in the background is loaded later.
  views() {
    const leaves = this.app.workspace.getLeavesOfType(TERMINAL_VIEW);
    return leaves.filter((leaf) => !leaf.isDeferred).map((leaf) => leaf.view);
  }

  // Obsidian names its plugins only here. Without that list nobody can tell: null.
  installed() {
    const plugins = this.app.plugins?.plugins;
    return plugins ? Boolean(plugins[TERMINAL_PLUGIN]) : null;
  }

  // The terminal of a view, or null when herdr-obs is not built as this plugin knows it.
  terminalOf(view) {
    const terminal = view?.terminal;
    const known =
      view?.contentEl?.querySelector?.(TERMINAL_HOST) &&
      typeof terminal?.paste === "function" &&
      typeof terminal.registerLinkProvider === "function" &&
      typeof terminal.buffer?.active?.getLine === "function";
    return known ? terminal : null;
  }

  // The terminal an event happened in. Asked anew each time: a view may replace its terminal.
  terminalAt(target) {
    const host = target?.closest?.(TERMINAL_HOST);
    const view = host && this.views().find((one) => one?.contentEl?.contains?.(host));
    return view ? this.terminalOf(view) : null;
  }

  scan() {
    if (this.off || this.installed() === false) return;
    const terminals = this.views().map((view) => this.terminalOf(view));
    for (const terminal of [...this.links.keys()]) {
      if (!terminals.includes(terminal)) this.detach(terminal);
    }
    for (const terminal of terminals) if (terminal) this.attach(terminal);
    for (const view of this.views()) {
      const win = view?.containerEl?.ownerDocument?.defaultView;
      if (win) this.watch(win);
    }
    if (this.changed()) this.settle();
  }

  // Whether herdr-obs is there and lacks something this plugin needs.
  changed() {
    const installed = this.installed();
    if (installed === false) return false;
    const types = this.app.viewRegistry?.viewByType;
    if (installed && types && !types[TERMINAL_VIEW]) return true;
    return this.views().some((view) => !this.terminalOf(view));
  }

  settle() {
    if (this.timer !== null || this.reported) return;
    this.timer = window.setTimeout(() => {
      this.timer = null;
      if (!this.changed()) return;
      this.reported = true;
      new Notice(
        "lean-herdr: this version of Herdr Mission Control is not known. " +
          "Its terminal stays as it is: pasting and file paths are not improved.",
      );
    }, SETTLE_MS);
  }

  attach(terminal) {
    if (this.links.has(terminal)) return;
    const links = new PathLinks(terminal, this.paths);
    this.links.set(terminal, { links, registered: terminal.registerLinkProvider(links) });
  }

  detach(terminal) {
    const { links, registered } = this.links.get(terminal);
    links.question = null;
    registered.dispose();
    this.links.delete(terminal);
  }

  // In the capture phase of the window, so before herdr-obs and xterm see the event.
  watch(win) {
    if (this.windows.has(win)) return;
    const handlers = {
      keydown: (event) => this.onKey(event),
      paste: (event) => this.onPaste(event),
      mouseover: (event) => this.onMouse(event),
    };
    for (const [type, handler] of Object.entries(handlers)) {
      win.addEventListener(type, handler, true);
    }
    this.windows.set(win, handlers);
  }

  unwatch(win) {
    for (const [type, handler] of Object.entries(this.windows.get(win) ?? {})) {
      win.removeEventListener(type, handler, true);
    }
    this.windows.delete(win);
  }

  // A view that made its terminal anew tells nobody. The mouse is there before any link is.
  onMouse(event) {
    const terminal = this.terminalAt(event.target);
    if (terminal) this.attach(terminal);
  }

  // herdr-obs would write the clipboard into the terminal and let the browser paste as well.
  // Hidden from it, the key does the one thing the browser does with it: the paste below.
  onKey(event) {
    if (isPasteKey(event) && this.terminalAt(event.target)) event.stopPropagation();
  }

  onPaste(event) {
    const terminal = this.terminalAt(event.target);
    const { text, removed } = cleanPaste(event.clipboardData?.getData("text/plain") ?? "");
    if (!terminal || !removed) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    if (text) terminal.paste(text);
    const what = removed === 1 ? "1 control character" : `${removed} control characters`;
    new Notice(`lean-herdr: took ${what} out of the pasted text.`);
  }
}

// -- the plugin --------------------------------------------------------------------------

class LeanHerdrPlugin extends Plugin {
  onload() {
    const paths = new PathPart(this);
    for (const part of [paths, new TerminalPart(this, paths)]) part.load();
  }
}

module.exports = LeanHerdrPlugin;
// For the tests: what runs without Obsidian.
module.exports.logic = { cleanPaste };
