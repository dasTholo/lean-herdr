"use strict";

// What the plugin meets in Obsidian, as far as it uses it: the module `obsidian`, a window, a
// few elements, herdr-obs with its terminal, and xterm's rules for keys, pasting and links.

const fs = require("node:fs");
const path = require("node:path");

const MAIN = path.join(__dirname, "..", "lean_herdr", "obsidian", "main.js");
const WIDE = /\p{Extended_Pictographic}|[\u3000-\u9fff\uac00-\ud7af]/u;

class Element {
  constructor(tag, cls = "") {
    Object.assign(this, { tag, cls, children: [], parent: null, style: {}, text: "" });
    Object.assign(this, { title: "", scrollTop: 0, handlers: {}, attributes: {} });
    this.box = { top: 0, height: 0 };
  }
  get textContent() {
    return this.text + this.children.map((c) => c.textContent).join("");
  }
  set textContent(value) {
    this.children = [];
    this.text = value;
  }
  append(...nodes) {
    for (const node of nodes) {
      const child = typeof node === "string" ? new Element("#text") : node;
      if (typeof node === "string") child.text = node;
      child.parent = this;
      child.ownerDocument = this.ownerDocument;
      this.children.push(child);
    }
  }
  replaceChildren(...nodes) {
    this.children = [];
    this.text = "";
    this.append(...nodes);
  }
  setAttribute(name, value) {
    this.attributes[name] = value;
  }
  addEventListener(type, handler) {
    this.handlers[type] = handler;
  }
  getBoundingClientRect() {
    return this.box;
  }
  all() {
    return this.children.flatMap((child) => [child, ...child.all()]);
  }
  contains(other) {
    return other === this || this.all().includes(other);
  }
  closest(selector) {
    if (`.${this.cls}` === selector) return this;
    return this.parent ? this.parent.closest(selector) : null;
  }
  querySelector(selector) {
    return this.all().find((child) => `.${child.cls}` === selector) ?? null;
  }
}

class Window {
  constructor() {
    this.listeners = [];
    this.document = { defaultView: this, createElement: (tag) => this.element(tag) };
  }
  element(tag, cls) {
    const element = new Element(tag, cls);
    element.ownerDocument = this.document;
    return element;
  }
  addEventListener(type, handler, capture) {
    this.listeners.push({ type, handler, capture });
  }
  removeEventListener(type, handler, capture) {
    this.listeners = this.listeners.filter(
      (one) => one.type !== type || one.handler !== handler || one.capture !== capture,
    );
  }
  // The capture phase at the window. False: the event goes no further.
  capture(type, event) {
    event.stopped = event.prevented = false;
    event.stopPropagation = event.stopImmediatePropagation = () => (event.stopped = true);
    event.preventDefault = () => (event.prevented = true);
    for (const one of [...this.listeners]) {
      if (one.type === type && one.capture === true) one.handler(event);
    }
    return !event.stopped;
  }
}

// One cell for each character, two for a wide one; a combining mark joins the cell before it.
function cells(text) {
  const row = [];
  for (const char of text) {
    if (/\p{M}/u.test(char) && row.length) row[row.length - 1].chars += char;
    else if (WIDE.test(char)) row.push({ chars: char, width: 2 }, { chars: "", width: 0 });
    else row.push({ chars: char, width: 1 });
  }
  return row;
}

class Terminal {
  constructor(cols = 80) {
    Object.assign(this, { cols, rows: [], wrapped: new Set(), providers: [], sent: [] });
    const getLine = (y) => this.line(y);
    this.buffer = { active: { getLine } };
  }
  line(y) {
    if (this.rows[y] === undefined) return undefined;
    const row = cells(this.rows[y]);
    const getCell = (x) => {
      if (x < 0 || x >= this.cols) return undefined;
      const { chars, width } = row[x] ?? { chars: "", width: 1 };
      return { getChars: () => chars, getWidth: () => width };
    };
    return { length: this.cols, isWrapped: this.wrapped.has(y), getCell };
  }
  // Every paste goes through here, bracketed: the program in the terminal asked for it.
  paste(text) {
    this.sent.push(`\x1b[200~${text.replace(/\r?\n/g, "\r")}\x1b[201~`);
  }
  registerLinkProvider(provider) {
    this.providers.push(provider);
    return { dispose: () => this.providers.splice(this.providers.indexOf(provider), 1) };
  }
  // The links of a row, 1-based, from one provider.
  links(y, provider = this.providers.at(-1)) {
    return new Promise((done) => provider.provideLinks(y, (links) => done(links ?? [])));
  }
  // The link at a cell as xterm picks it: the provider registered first wins.
  async linkAt(x, y) {
    for (const provider of this.providers) {
      const hit = (await this.links(y, provider)).find(
        ({ range }) => range.start.y === y && range.start.x <= x && x <= range.end.x,
      );
      if (hit) return hit;
    }
    return undefined;
  }
  // The text of the cells a link covers.
  under({ range }) {
    const row = cells(this.rows[range.start.y - 1]);
    return row.slice(range.start.x - 1, range.end.x).map((cell) => cell.chars).join("");
  }
}

class Events {
  constructor() {
    this.handlers = [];
  }
  on(name, handler) {
    const ref = { name, handler, off: () => this.handlers.splice(this.handlers.indexOf(ref), 1) };
    this.handlers.push(ref);
    return ref;
  }
  fire(name, ...args) {
    for (const ref of [...this.handlers]) if (ref.name === name) ref.handler(...args);
  }
}

class Leaf {
  constructor(app) {
    this.app = app;
    this.view = null;
    this.opened = [];
  }
  async openFile(file, state) {
    this.opened.push({ path: file.path, state });
  }
  async setViewState({ type, state }) {
    if (this.view?.getViewType() !== type) this.view = this.app.viewRegistry.viewByType[type](this);
    await this.view.setState(state, {});
  }
  getViewState() {
    return { type: this.view?.getViewType(), state: this.view?.getState?.() };
  }
}

// Obsidian with one window. `files` are the paths of the vault, `root` is its folder.
function obsidian({ files = [], root = "/vault", installed = true } = {}) {
  const win = new Window();
  const notices = [];
  const timers = [];
  const leaves = [];
  const vault = new Events();
  const workspace = new Events();
  const app = { vault, workspace, viewRegistry: { viewByType: {} }, plugins: { plugins: {} } };
  const shown = ["md", "canvas", "png", "pdf"];
  app.viewRegistry.getTypeByExtension = (ext) => (shown.includes(ext) ? ext : undefined);
  if (installed) {
    app.plugins.plugins["herdr-obs"] = {};
    app.viewRegistry.viewByType["herdr-terminal-view"] = () => null;
  }
  const file = (name) => ({
    path: name,
    name: name.split("/").at(-1),
    extension: name.includes(".") ? name.split(".").at(-1).toLowerCase() : "",
  });
  Object.assign(vault, {
    files,
    asked: 0,
    adapter: { getBasePath: () => root },
    getFiles: () => {
      vault.asked += 1;
      return vault.files.map(file);
    },
    // Since 1.14.4 a file outside the vault, too. Obsidian looks at the disk without following a link.
    external: true,
    getFileByPath: (name) => {
      if (vault.files.includes(name)) return file(name);
      const real = vault.external && name.startsWith("file:") ? name.slice(5) : null;
      return real && fs.lstatSync(real, { throwIfNoEntry: false })?.isFile() ? file(name) : null;
    },
  });
  Object.assign(workspace, {
    revealed: [],
    onLayoutReady: (handler) => handler(),
    getLeavesOfType: (type) =>
      leaves.filter((leaf) => (leaf.type ?? leaf.view?.getViewType?.()) === type),
    getLeaf: () => {
      const leaf = new Leaf(app);
      leaves.push(leaf);
      return leaf;
    },
    revealLeaf: async (leaf) => workspace.revealed.push(leaf),
  });

  class Component {
    constructor() {
      this.undo = [];
    }
    register(callback) {
      this.undo.push(callback);
    }
    registerEvent(ref) {
      this.undo.push(ref.off);
    }
  }
  class Plugin extends Component {
    constructor() {
      super();
      this.app = app;
    }
    registerView(type, creator) {
      app.viewRegistry.viewByType[type] = creator;
      this.undo.push(() => delete app.viewRegistry.viewByType[type]);
    }
    disable() {
      this.onunload?.();
      for (const callback of this.undo.splice(0).reverse()) callback();
    }
  }
  class ItemView extends Component {
    constructor(leaf) {
      super();
      this.leaf = leaf;
      this.app = app;
      this.containerEl = win.element("div");
      this.contentEl = win.element("div");
      this.containerEl.append(this.contentEl);
    }
    getState() {
      return {};
    }
    async setState() {}
  }
  class Notice {
    constructor(text) {
      notices.push(text);
    }
  }

  const revealed = [];
  const electron = { shell: { showItemInFolder: (name) => revealed.push(name) } };
  const modules = { obsidian: { ItemView, Notice, Plugin }, electron };
  const module = { exports: {} };
  const source = fs.readFileSync(MAIN, "utf8");
  const load = new Function("require", "module", "exports", "window", source);
  const timing = {
    setTimeout: (handler) => timers.push(handler),
    clearTimeout: (id) => (timers[id - 1] = null),
  };
  load((name) => modules[name] ?? require(name), module, module.exports, timing);

  return {
    app, electron, leaves, logic: module.exports.logic, notices, revealed, vault, win, workspace,
    // The time of every timer is over.
    wait: () => timers.splice(0).forEach((handler) => handler?.()),
    enable() {
      const plugin = new module.exports();
      plugin.onload();
      return plugin;
    },
    // A tab of herdr-obs 0.3.2 as far as it matters here.
    terminalTab({ cols = 80, window: own = win, host = "herdr-terminal-host" } = {}) {
      const view = {
        getViewType: () => "herdr-terminal-view",
        containerEl: own.element("div"),
        contentEl: own.element("div"),
        mount() {
          view.terminal = new Terminal(cols);
          view.contentEl.replaceChildren(own.element("div", host));
          view.input = own.element("textarea", "xterm-helper-textarea");
          view.contentEl.children[0].append(view.input);
        },
      };
      view.containerEl.append(view.contentEl);
      view.mount();
      const leaf = new Leaf(app);
      leaf.view = view;
      leaves.push(leaf);
      return { leaf, view };
    },
    // A key in the terminal of a tab, and everything that follows from it in Obsidian.
    press(view, key, clipboard = "", target = view.input) {
      const event = { type: "keydown", target, ctrlKey: true, shiftKey: true, altKey: false };
      Object.assign(event, { metaKey: false, key: "V" }, key);
      const own = target.ownerDocument.defaultView;
      const pastes = event.ctrlKey && event.shiftKey && event.key.toLowerCase() === "v";
      if (own.capture("keydown", event) && target === view.input) {
        view.seen = [...(view.seen ?? []), event.key];
        if (pastes) view.terminal.sent.push(clipboard);
      }
      if (pastes && !event.prevented) this.paste(view, clipboard, target);
      return event;
    },
    // The paste event of the browser; xterm reads the text out of it.
    paste(view, clipboard, target = view.input) {
      const clipboardData = { getData: (type) => (type === "text/plain" ? clipboard : "") };
      const event = { type: "paste", target, clipboardData };
      const own = target.ownerDocument.defaultView;
      if (own.capture("paste", event) && target === view.input) view.terminal.paste(clipboard);
      return event;
    },
  };
}

module.exports = { Element, Terminal, Window, obsidian };
