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
            const { path, line } = o.leaves.at(-1).view.getState();
            assert.deepEqual([path, line], [`${HOME}/repo/my notes/Plan Öl (1).md`, 3], `${cut}`);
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
        const row = "see ~/repo/docs/spec.md and //host/share/x.md or /~//host/x";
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
          ["~/repo/../repo/docs/spec.md", "repo/../repo/docs/spec.md"],
        ]) {
          const leaf = await click(row);
          assert.deepEqual(leaf.opened, []);
          assert.equal(leaf.view.getDisplayText(), `${HOME}/${path}`, "the tab names the whole path");
        }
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

        put("repo/b.md", "# a\\n\\ntext\\n\\n- x\\n- y\\n");
        const { view: note } = await click("~/repo/b.md:6");
        const places = note.places.map(({ element, first }) => [element.tag, first]);
        assert.deepEqual(places.filter(([, first]) => first === 6), [["li", 6], ["p", 6]]);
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
        put("repo/huge.md", "- a\\n".repeat(size / 4));
        const { view: huge } = await click("~/repo/huge.md");
        assert.equal(huge.contentEl.children[1].children[0].children.length, 2, "numbered text");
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


def test_markdown_becomes_formatted(tmp_path):
    node(
        tmp_path,
        r"""
        const { markdown } = obsidian().logic;
        const short = (node) =>
          typeof node === "string" ? node : `<${node.tag}>${node.children.map(short).join("")}</>`;
        const shown = (source) => markdown(source).map(short).join("");
        for (const [source, wanted] of [
          ["# A *b* #", "<h1>A <em>b</></>"],
          ["A\n===\nB\n---", "<h1>A</><h2>B</>"],
          ["a\nb\n\nc", "<p>a\nb</><p>c</>"],
          ["**a** __b__ ~~c~~ ==d== _e_ `*f*`",
            "<p><strong>a</> <strong>b</> <del>c</> <mark>d</> <em>e</> <code>*f*</></>"],
          ["a_b_c 2 * 3 * 4 \\*x\\* **open", "<p>a_b_c 2 * 3 * 4 *x* **open</>"],
          ["``a`b`` `open", "<p><code>a`b</> `open</>"],
          ["- a\n- b\n\t- c\n\n  d\n1. e",
            "<ul><li><p>a</></><li><p>b</><ul><li><p>c</></></><p>d</></></>" +
            "<ol><li><p>e</></></>"],
          ["- [ ] a\n- [x] b", "<ul><li><p>☐ a</></><li><p>☑ b</></></>"],
          ["> a\n> > b", "<blockquote><p>a</><blockquote><p>b</></></>"],
          ["| a | b |\n|---|:-:|\n| `c` | d\\|e |",
            "<table><tr><th>a</><th>b</></><tr><td><code>c</></><td>d|e</></></>"],
          ["---\na: 1\n---\nb", "<pre>a: 1</><p>b</>"],
          ["a\n\n---\n\n* * *", "<p>a</><hr></><hr></>"],
          ["    code\n\n      more\n\nx", "<pre>code\n\n  more</><p>x</>"],
          ["~~~py\n```\n~~~\na", "<pre>```</><p>a</>"],
          ["```\nnever closed\n# a", "<pre>never closed\n# a</>"],
          ["[a *b*](c.md) [[d|e]] [[f]]", "<p><span>a <em>b</></> <span>e</> <span>f</></>"],
          ["", ""],
        ]) assert.equal(shown(source), wanted);
        const [link] = markdown("[a](https://x.y/z)")[0].children;
        assert.equal(link.title, "https://x.y/z");
        const lines = markdown("---\na: 1\n---\n# b\n\n- c\n- d\n\n```\ne\n```").map((n) => n.line);
        assert.deepEqual(lines, [2, 4, 6, 10]);
        """,
    )


def test_markdown_runs_nothing_and_loads_nothing(tmp_path):
    node(
        tmp_path,
        SETUP
        + r"""
        const evil = [
          "```dataviewjs", "app.vault.delete()", "```", "~~~mermaid", "graph", "~~~",
          "`$= dv.current()` ![a](https://x.y/a.png) ![[Todo.md]] $x$ %%c%%",
          "<img src=https://x.y/b.png onerror=alert(1)> <script>alert(1)</script>",
          "<iframe src='https://x.y'></iframe>", "", "> [!note] ![c](file:///etc/passwd)",
          "- <video src=x>", "", "|<b>a</b>|![d](d.png)|", "|-|-|", "", "[e](javascript:alert(1))",
        ];
        put("repo/evil.md", evil.join("\n"));
        const { view: tab } = await click("~/repo/evil.md");
        const { TAGS } = o.logic;
        const elements = tab.contentEl.children[1].all().filter(({ tag }) => tag !== "#text");
        for (const element of elements) {
          assert.ok(element.tag === "div" || TAGS.has(element.tag), element.tag);
          assert.deepEqual([element.attributes, element.handlers], [{}, {}]);
        }
        for (const tag of ["a", "img", "script", "iframe", "video", "input", "style", "svg"]) {
          assert.ok(!TAGS.has(tag), tag);
        }
        const text = tab.contentEl.textContent;
        for (const kept of ["app.vault.delete()", "graph", "![a](https://x.y/a.png)", "<script>",
          "![[Todo.md]]", "$= dv.current()", "<iframe", "![c](file:///etc/passwd)", "<video"]) {
          assert.ok(text.includes(kept), kept);
        }
        """,
    )


#: Signs a reader of Markdown can choke on. A test each: node() gives one run 60 s.
HOSTILE = ["*", "**a ", "`", "[", "[a](", "> ", "- ", "#", "|", "-|", " ", "\t", "\\", "_a "]
HOSTILE += ["a\n", "- a\n", ">\n", "|a|\n|-|\n", "![[", "`` ` "]


@pytest.mark.parametrize("piece", HOSTILE)
def test_a_hostile_file_does_not_hold_obsidian_up(tmp_path, piece):
    node(
        tmp_path,
        f"""
        const {{ markdown }} = obsidian().logic;
        const size = 2 * 1024 * 1024;
        const piece = {json.dumps(piece)};
        const full = piece.repeat(size / piece.length);
        const begun = Date.now();
        markdown(full);
        markdown(`${{full.slice(0, 3999)}}\\n\\n`.repeat(100));
        const ms = Date.now() - begun;
        assert.ok(ms < 20000, `${{JSON.stringify(piece)}}: ${{ms}} ms`);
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
