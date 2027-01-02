"""The Obsidian plugin: files outside the vault, and the tab that shows them."""

import json

import pytest

from tests.obsidian_node import node

#: A vault and some files beside it, in a home of the test's own.
SETUP = """
process.env.HOME = `${tmp}/home`;
const HOME = process.env.HOME;
const put = (name, text = "x") => {
  fs.mkdirSync(`${HOME}/${name}`.replace(/[/][^/]*$/, ""), { recursive: true });
  fs.writeFileSync(`${HOME}/${name}`, text);
};
put("vault/Todo.md");
put("vault/tool.py", "print()");
put("vault/.lean-ctx/config.toml", "[a]");
put("repo/docs/spec.md", "# Spec");
put("repo/my notes/Plan Öl (1).md", "# Plan");
put("repo/Makefile", "all:");
const o = obsidian({ files: ["Todo.md", "tool.py"], root: `${HOME}/vault` });
const { view } = o.terminalTab({ cols: 400 });
o.enable();
const term = view.terminal;
const links = (...rows) => {
  term.rows = rows;
  return term.links(1);
};
const texts = async (...rows) => (await links(...rows)).map((link) => link.text);
const click = async (row) => {
  const [link] = await links(row);
  await link.activate({ button: 0 });
  return o.leaves.at(-1);
};
"""


@pytest.mark.parametrize(
    ("row", "texts"),
    [
        ("Write(~/repo/docs/spec.md)", ["~/repo/docs/spec.md"]),
        ("the file HOME/repo/docs/spec.md, and more", ["HOME/repo/docs/spec.md"]),
        ("error: 'HOME/repo/Makefile':12: gone", ["HOME/repo/Makefile"]),
        ("-HOME/repo/Makefile -IHOME/repo/Makefile", ["HOME/repo/Makefile"] * 2),
        (
            "x=~/repo/Makefile;HOME/repo/docs/spec.md.",
            ["~/repo/Makefile", "HOME/repo/docs/spec.md"],
        ),
        ("in ~/repo/my notes/Plan Öl (1).md (new)", ["~/repo/my notes/Plan Öl (1).md"]),
        ("HOME/vault/.lean-ctx/config.toml", ["HOME/vault/.lean-ctx/config.toml"]),
        # No such file, a folder, a part of a longer path, another name.
        ("~/repo/docs/none.md HOME/repo ~/repo/docs/ ~/repo/docs", []),
        ("docsHOME/repo/Makefile ./~/repo/Makefile", []),
        ("~/repo/Makefile.am ~/repo/Makefiles ~/repo/Makefile~", []),
        # Another machine, perhaps.
        ("/HOME/repo/Makefile file:///HOME/repo/Makefile", []),
    ],
)
def test_every_path_of_a_real_file_becomes_a_link(tmp_path, row, texts):
    node(
        tmp_path,
        SETUP
        + f"""
        const home = (text) => text.replaceAll("HOME", HOME);
        const wanted = {json.dumps(texts)}.map(home);
        const got = await texts(home({json.dumps(row)}));
        assert.deepEqual(got.map((text) => text.replace(/:12$/, "")), wanted);
        """,
    )


def test_the_longest_file_counts_over_rows_and_in_both_spellings(tmp_path):
    node(
        tmp_path,
        SETUP
        + r"""
        put("repo/a b");
        put("repo/a b c/d");
        assert.deepEqual(await texts("~/repo/a b c/d e"), ["~/repo/a b c/d"]);
        assert.deepEqual(await texts("~/repo/a b c/e"), ["~/repo/a b"]);
        const row = "see ~/repo/my notes/Plan Öl (1).md:3 now";
        for (const form of ["NFC", "NFD"]) assert.equal((await links(row.normalize(form))).length, 1);
        put(`repo/${"Öl.md".normalize("NFD")}`);
        assert.deepEqual(await texts("~/repo/Öl.md"), ["~/repo/Öl.md"]);
        for (const cut of [8, 15, 16, 24, 29, 35]) {
          term.cols = Math.max(cut, row.length - cut);
          term.rows = [row.slice(0, cut).trimEnd().padStart(term.cols), row.slice(cut).trimStart()];
          for (const y of [1, 2]) {
            const [link] = await term.links(y);
            await link.activate({});
            const [{ path, state }] = o.leaves.at(-1).opened;
            const wanted = [`file:${HOME}/repo/my notes/Plan Öl (1).md`, 2];
            assert.deepEqual([path, state.eState.line], wanted, `${cut}`);
          }
        }
        """,
    )


def test_before_the_click_nothing_is_read(tmp_path):
    node(
        tmp_path,
        SETUP
        + """
        const asked = [];
        const { stat, open } = fs.promises;
        fs.promises.stat = (path) => { asked.push(path); return stat(path); };
        fs.promises.open = (...rest) => { asked.push("open"); return open(...rest); };
        for (const name of ["readFile", "readdir"]) fs.promises[name] = () => assert.fail(name);
        const row = "see ~/repo/Makefile and //host/share/x.md or /~//host/x";
        assert.equal((await links(row)).length, 1);
        assert.ok(asked.length > 0 && !asked.includes("open"));
        assert.deepEqual(asked.filter((path) => path.startsWith("//")), []);
        const before = asked.length;
        await links(row);
        assert.equal(asked.length, before, "the answers of the disk are kept for a moment");
        await click(row);
        assert.ok(asked.includes("open"));
        """,
    )


def test_what_obsidian_knows_opens_there_and_the_rest_in_the_own_tab(tmp_path):
    node(
        tmp_path,
        SETUP
        + """
        for (const row of ["Todo.md", "~/vault/Todo.md", `${HOME}/vault/Todo.md`]) {
          assert.equal((await click(row)).opened.at(-1).path, "Todo.md", row);
        }
        for (const [row, path] of [
          ["tool.py", "vault/tool.py"],
          ["~/vault/.lean-ctx/config.toml", "vault/.lean-ctx/config.toml"],
          // Not made shorter: behind a symbolic link `..` leads somewhere else.
          ["~/repo/../repo/Makefile", "repo/../repo/Makefile"],
        ]) {
          const leaf = await click(row);
          assert.deepEqual(leaf.opened, []);
          assert.equal(leaf.view.getDisplayText(), `${HOME}/${path}`, "the tab names the whole path");
        }
        """,
    )


def test_obsidian_opens_a_note_outside_the_vault_itself_and_to_read_first(tmp_path):
    node(
        tmp_path,
        SETUP
        + """
        put("repo/plan.canvas", "{}");
        fs.symlinkSync(`${HOME}/repo/docs`, `${HOME}/linked`);
        fs.symlinkSync(`${HOME}/repo/docs/spec.md`, `${HOME}/spec.md`);
        const spec = `file:${HOME}/repo/docs/spec.md`;
        const preview = { mode: "preview" };
        for (const [row, path, state] of [
          ["~/repo/docs/spec.md", spec, { state: preview }],
          ["~/repo/docs/spec.md:7", spec, { eState: { line: 6 }, state: preview }],
          ["~/linked/spec.md", spec, { state: preview }],
          ["~/spec.md", spec, { state: preview }],
          ["~/repo/plan.canvas:2", `file:${HOME}/repo/plan.canvas`, {}],
          ["Todo.md:3", "Todo.md", { eState: { line: 2 } }],
        ]) assert.deepEqual((await click(row)).opened, [{ path, state }], row);

        // What another plugin shows goes there, but for a line: its view cannot jump to one.
        const { getTypeByExtension } = o.app.viewRegistry;
        o.app.viewRegistry.getTypeByExtension = (ext) => ext === "toml" || getTypeByExtension(ext);
        put("repo/a.toml", "[a]");
        const toml = { path: `file:${HOME}/repo/a.toml`, state: {} };
        assert.deepEqual((await click("~/repo/a.toml")).opened, [toml]);
        const { view: text } = await click("~/repo/a.toml:1");
        assert.match(text.contentEl.children[1].textContent, /\\[a\\]/);

        // An Obsidian before 1.14.4 knows no such file.
        o.vault.external = false;
        const { opened, view: tab } = await click("~/repo/docs/spec.md");
        assert.deepEqual(opened, []);
        assert.match(tab.contentEl.children[1].textContent, /# Spec/);
        """,
    )


def test_the_tab_shows_the_path_a_button_and_the_numbered_lines(tmp_path):
    node(
        tmp_path,
        SETUP
        + """
        put("repo/a.py", "one\\n<b>two</b>\\n\\tthree");
        const { view: tab } = await click("~/repo/a.py");
        const [bar, body] = tab.contentEl.children;
        assert.equal(bar.children[0].textContent, `${HOME}/repo/a.py`);
        bar.children[1].handlers.click();
        assert.deepEqual(o.revealed, [`${HOME}/repo/a.py`]);
        const [numbers, code] = body.children[0].children;
        assert.equal(numbers.textContent, "1\\n2\\n3");
        assert.equal(code.textContent, "one\\n<b>two</b>\\n\\tthree");
        """,
    )


def test_a_second_click_reads_the_file_anew_in_the_same_tab_and_jumps(tmp_path):
    node(
        tmp_path,
        SETUP
        + """
        put("repo/a.py", "1\\n2\\n3\\n4");
        const leaf = await click("~/repo/a.py");
        const tabs = o.leaves.length;
        put("repo/a.py", "new\\n2\\n3\\n4");
        o.win.document.createElement = (tag) => {
          const element = o.win.element(tag);
          element.box = { top: 100, height: 80 };
          return element;
        };
        assert.equal(await click("~/repo/a.py:3"), leaf);
        assert.equal(o.leaves.length, tabs);
        assert.equal(o.workspace.revealed.at(-1), leaf);
        const body = leaf.view.contentEl.children[1];
        const [, code, mark] = body.children[0].children;
        assert.match(code.textContent, /^new/);
        assert.equal(body.scrollTop, 40, "two of four lines down");
        assert.deepEqual([mark.style.top, mark.style.height], ["50%", "25%"]);
        await click("~/repo/a.py:99");
        assert.equal(leaf.view.contentEl.children[1].scrollTop, 60, "the last line there is");
        """,
    )


def test_what_is_no_text_or_too_large_is_only_named(tmp_path):
    node(
        tmp_path,
        SETUP
        + """
        const size = 2 * 1024 * 1024;
        put("repo/zero.bin", "a\\0b");
        put("repo/latin.txt", Buffer.from([0x47, 0x72, 0xfc]));
        put("repo/large.txt", "x".repeat(size + 1));
        put("repo/fits.txt", "x".repeat(size));
        put("repo/empty.txt", "");
        for (const [name, hint] of [
          ["zero.bin", /not text/], ["latin.txt", /not text/], ["large.txt", /larger than 2 MB/],
        ]) {
          const { view: tab } = await click(`~/repo/${name}:5`);
          const [bar, body] = tab.contentEl.children;
          assert.match(body.textContent, hint);
          assert.ok(body.textContent.length < 50);
          assert.equal(bar.children[1].tag, "button");
        }
        for (const [name, length] of [["fits.txt", size], ["empty.txt", 0]]) {
          const { view: tab } = await click(`~/repo/${name}`);
          assert.equal(tab.contentEl.children[1].children[0].children[1].textContent.length, length);
        }
        put("repo/gone.txt");
        const [link] = await links("~/repo/gone.txt");
        fs.rmSync(`${HOME}/repo/gone.txt`);
        await link.activate({});
        assert.match(o.leaves.at(-1).view.contentEl.textContent, /cannot be read: ENOENT/);
        """,
    )


def test_a_restored_tab_takes_no_path_it_would_not_link(tmp_path):
    node(
        tmp_path,
        SETUP
        + """
        fs.promises.stat = () => assert.fail("looked at the disk");
        for (const state of [{}, undefined, { path: "//host/x" }, { path: "x" }, { path: 5 }]) {
          const leaf = o.workspace.getLeaf("tab");
          await leaf.setViewState({ type: "lean-herdr-file", state });
          assert.equal(leaf.view.getState().path, "");
        }
        """,
    )


def test_a_name_without_an_extension_is_no_link_by_itself(tmp_path):
    node(
        tmp_path,
        """
        const files = ["Makefile", "sub/LICENSE", "sub/notes", "sub/tool.py"];
        const o = obsidian({ files, root: "/v" });
        const { view } = o.terminalTab({ cols: 200 });
        o.enable();
        const texts = async (row) => {
          view.terminal.rows = [row];
          return (await view.terminal.links(1)).map((link) => link.text);
        };
        assert.deepEqual(await texts("Makefile, the LICENSE and my notes"), []);
        assert.deepEqual(await texts("tool.py sub/notes /v/Makefile /v/sub/LICENSE"), [
          "tool.py", "sub/notes", "/v/Makefile", "/v/sub/LICENSE",
        ]);
        """,
    )
