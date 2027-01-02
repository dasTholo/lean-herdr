"use strict";

// The Obsidian plugin of lean-herdr: plain JavaScript, loaded as it stands.
//
// The functions of the first sections know nothing of Obsidian; tests/test_obsidian_*.py run
// them with node. The parts below them, one class each, connect them to Obsidian. The plugin
// class at the end only starts the parts, so a further one is a class and a line there.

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

// -- the part that looks after the terminals ---------------------------------------------

class TerminalPart {
  constructor(plugin) {
    this.plugin = plugin;
    this.app = plugin.app;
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

  // In the capture phase of the window, so before herdr-obs and xterm see the event.
  watch(win) {
    if (this.windows.has(win)) return;
    const handlers = {
      keydown: (event) => this.onKey(event),
      paste: (event) => this.onPaste(event),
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
    this.terminals = new TerminalPart(this);
    this.terminals.load();
  }
}

module.exports = LeanHerdrPlugin;
// For the tests: what runs without Obsidian.
module.exports.logic = { cleanPaste };
