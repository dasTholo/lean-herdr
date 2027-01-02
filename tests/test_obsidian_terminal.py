"""The Obsidian plugin: how it finds the terminal of herdr-obs, and pasting into it."""

import json
import re

from tests.obsidian_node import PLUGIN, node

SCRIPT = (PLUGIN / "main.js").read_text(encoding="utf-8")


def test_the_manifest_names_a_desktop_plugin():
    manifest = json.loads((PLUGIN / "manifest.json").read_text(encoding="utf-8"))
    assert (manifest["id"], manifest["name"]) == ("lean-herdr", "lean-herdr")
    assert manifest["isDesktopOnly"] is True
    assert re.fullmatch(r"\d+\.\d+\.\d+", manifest["version"])
    assert sorted(p.name for p in PLUGIN.iterdir()) == ["main.js", "manifest.json"]


def test_the_script_needs_no_package_stores_nothing_and_reaches_no_network():
    assert set(re.findall(r'require\("([^"]+)"\)', SCRIPT)) <= {
        "obsidian",
        "electron",
        "fs",
        "os",
        "path",
    }
    for word in ("saveData", "loadData", "localStorage", "fetch(", "requestUrl", "XMLHttp"):
        assert word not in SCRIPT, word
    for word in ("writeFile", "appendFile", "unlink", "rename(", "mkdir", "child_process"):
        assert word not in SCRIPT, word
    for word in ("openExternal", "openPath", "openWithDefaultApp", "innerHTML", "eval("):
        assert word not in SCRIPT, word


def test_the_key_pastes_once_and_protected(tmp_path):
    node(
        tmp_path,
        r"""
        const o = obsidian();
        const { view } = o.terminalTab();
        o.press(view, {}, "one\ntwo");
        assert.equal(view.terminal.sent.length, 2, "without the plugin: raw, then the browser's");
        view.terminal.sent = [];
        o.enable();
        const event = o.press(view, {}, "one\ntwo");
        assert.deepEqual(view.terminal.sent, ["\x1b[200~one\rtwo\x1b[201~"]);
        assert.equal(event.prevented, false, "the paste stays the browser's");
        o.press(view, { key: "v" }, "caps lock");
        assert.equal(view.terminal.sent.length, 2);
        assert.deepEqual(o.notices, []);
        """,
    )


def test_every_other_key_and_every_other_place_stays_as_it_is(tmp_path):
    node(
        tmp_path,
        """
        const o = obsidian();
        const { view } = o.terminalTab();
        o.enable();
        const keys = [
          { key: "v", shiftKey: false }, { key: "C" }, { key: "F" }, { key: "V", altKey: true },
          { key: "V", ctrlKey: false }, { key: "V", metaKey: true }, { key: "Enter" },
        ];
        for (const key of keys) assert.equal(o.press(view, key).stopped, false, key.key);
        assert.equal(view.seen.length, keys.length);
        const note = o.win.element("div", "cm-content");
        const event = o.press(view, {}, "\\u001bx", note);
        assert.deepEqual([event.stopped, event.prevented], [false, false]);
        assert.deepEqual(o.notices, []);
        """,
    )


def test_control_characters_are_taken_out_and_counted(tmp_path):
    node(
        tmp_path,
        r"""
        const o = obsidian();
        const { view } = o.terminalTab();
        o.enable();
        o.press(view, {}, "a\x1b[201~rm x\n\tb\u202ec\u0007");
        assert.deepEqual(view.terminal.sent, ["\x1b[200~a[201~rm x\r\tbc\x1b[201~"]);
        assert.match(o.notices[0], /took 3 control characters/);
        o.press(view, {}, "\x1b");
        assert.equal(view.terminal.sent.length, 1, "nothing is left to paste");
        assert.match(o.notices[1], /took 1 control character /);

        const { cleanPaste } = o.logic;
        for (const text of ["Grüße 👩‍💻 ❤️ u\u0308\r\n\tx", "שלום", ""]) {
          assert.deepEqual(cleanPaste(text), { text, removed: 0 });
        }
        const bad = "\0\b\v\f\x7f\x85\x9b\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069";
        assert.deepEqual(cleanPaste(bad), { text: "", removed: bad.length });
        """,
    )


def test_terminals_that_open_later_or_are_made_anew_count(tmp_path):
    node(
        tmp_path,
        """
        const o = obsidian();
        o.enable();
        const other = new Window();
        const { view } = o.terminalTab({ window: other });
        o.workspace.fire("layout-change");
        o.press(view, {}, "x");
        view.mount();
        o.press(view, {}, "y");
        assert.deepEqual(view.terminal.sent, ["\\u001b[200~y\\u001b[201~"]);
        o.wait();
        assert.deepEqual(o.notices, []);
        o.workspace.fire("window-close", {}, other);
        assert.deepEqual(other.listeners, []);
        """,
    )


def test_an_unknown_herdr_obs_is_left_alone_and_named_once(tmp_path):
    node(
        tmp_path,
        """
        const breaks = [
          (o) => o.terminalTab({ host: "renamed" }),
          (o) => { const tab = o.terminalTab(); delete tab.view.terminal; return tab; },
          (o) => { const tab = o.terminalTab(); tab.view.terminal.buffer = {}; return tab; },
          (o) => { delete o.app.viewRegistry.viewByType["herdr-terminal-view"]; },
        ];
        for (const change of breaks) {
          const o = obsidian();
          const tab = change(o);
          o.enable();
          o.workspace.fire("layout-change");
          assert.deepEqual(o.notices, [], "a view that is just opening is not broken");
          o.wait();
          o.workspace.fire("layout-change");
          o.wait();
          assert.equal(o.notices.length, 1);
          assert.match(o.notices[0], /Herdr Mission Control is not known/);
          if (tab?.view.terminal) assert.equal(o.press(tab.view, {}).stopped, false);
        }
        """,
    )


def test_what_is_no_fault_of_herdr_obs_is_not_reported(tmp_path):
    node(
        tmp_path,
        """
        const without = obsidian({ installed: false });
        without.terminalTab({ host: "the placeholder Obsidian shows" });
        const later = obsidian();
        later.terminalTab().leaf.isDeferred = true;
        later.leaves[0].type = "herdr-terminal-view";
        later.leaves[0].view = { getViewType: () => "herdr-terminal-view" };
        const opening = obsidian();
        const { view } = opening.terminalTab();
        const terminal = view.terminal;
        view.terminal = null;
        for (const o of [without, later, opening]) {
          o.enable();
          o.workspace.fire("layout-change");
          view.terminal = terminal;
          o.wait();
          assert.deepEqual(o.notices, []);
        }
        """,
    )


def test_switching_it_off_takes_everything_back(tmp_path):
    node(
        tmp_path,
        """
        const o = obsidian();
        const types = Object.keys(o.app.viewRegistry.viewByType);
        const { view } = o.terminalTab();
        o.terminalTab({ host: "renamed" });
        const plugin = o.enable();
        assert.ok(o.win.listeners.length);
        plugin.disable();
        o.wait();
        assert.deepEqual(o.notices, [], "the timer is gone, too");
        assert.deepEqual(o.win.listeners, []);
        assert.deepEqual(o.workspace.handlers, []);
        assert.deepEqual(o.vault.handlers, []);
        assert.deepEqual(view.terminal.providers, []);
        assert.deepEqual(Object.keys(o.app.viewRegistry.viewByType), types);
        """,
    )
