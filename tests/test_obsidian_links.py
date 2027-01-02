"""The Obsidian plugin: which texts of the terminal become links to files of the vault."""

import json
from pathlib import Path

import pytest

from tests.obsidian_node import node

VAULT = str(Path.home() / "My Vault")
FILES = [
    "Lean-Herdr Todo.md",
    "Todo.md",
    "Specs/2027-01-02 Terminal plugin.md",
    "Specs/Größe.md",
    "a/README.md",
    "b/README.md",
    "img/plan.png",
]

#: `found(rows)` is what becomes a link in the first row, or in row `y`: the text and the cells.
SETUP = f"""
const VAULT = {json.dumps(VAULT)};
const files = {json.dumps(FILES)};
const o = obsidian({{ files, root: VAULT }});
const {{ view }} = o.terminalTab();
o.enable();
const term = view.terminal;
const show = (rows, cols = 80) => {{
  term.rows = [rows].flat();
  term.cols = cols;
}};
const found = async (rows, {{ y = 1, cols = 80 }} = {{}}) => {{
  show(rows, cols);
  return (await term.links(y)).map((link) => link.text);
}};
const opened = () => o.leaves.at(-1).opened.at(-1);
"""


@pytest.mark.parametrize(
    ("row", "texts"),
    [
        ("see Lean-Herdr Todo.md.", ["Lean-Herdr Todo.md"]),
        ("My Todo.md, then plan.png)", ["Todo.md", "plan.png"]),
        ("(Specs/2027-01-02 Terminal plugin.md)", ["Specs/2027-01-02 Terminal plugin.md"]),
        (f"Read({VAULT}/Todo.md)", [f"{VAULT}/Todo.md"]),
        ("at ~/My Vault/a/README.md: gone", ["~/My Vault/a/README.md"]),
        ("-I~/My Vault/a/README.md", ["~/My Vault/a/README.md"]),
        ("a/README.md and README.md", ["a/README.md"]),
        ("[[Lean-Herdr Todo.md]]", ["Lean-Herdr Todo.md"]),
        # Another file, or none: a longer name, another folder, another ending.
        ("x-Todo.md xTodo.md Todo.mdx Todo.md.bak docs/Todo.md Todo Todo.md/x", []),
        (f"x{VAULT}/Todo.md /srv{VAULT}/Todo.md", []),
        ("todo.md Todo.txt", []),
    ],
)
def test_only_known_files_become_links_and_the_longest_counts(tmp_path, row, texts):
    node(
        tmp_path,
        f"{SETUP} assert.deepEqual(await found({json.dumps(row)}), {json.dumps(texts)});",
    )


def test_both_spellings_of_an_umlaut_are_the_same_name(tmp_path):
    node(
        tmp_path,
        SETUP
        + r"""
        const spelled = "Specs/Gr\u00f6\u00dfe.md";
        for (const form of ["NFC", "NFD"]) {
          assert.equal((await found(`see ${spelled.normalize(form)}`)).length, 1, form);
          o.vault.files = [spelled.normalize(form)];
          o.vault.fire("rename");
          for (const other of ["NFC", "NFD"]) {
            show(`see ${spelled.normalize(other)} now`);
            const [link] = await term.links(1);
            assert.equal(term.under(link), spelled.normalize(other));
            await link.activate({ button: 0 });
            assert.equal(opened().path, spelled.normalize(form));
          }
        }
        """,
    )


def test_a_click_opens_a_new_tab_at_the_line(tmp_path):
    node(
        tmp_path,
        SETUP
        + """
        const click = async (row, button = 0) => {
          show(row);
          const [link] = await term.links(1);
          await link.activate({ button });
          return link.text;
        };
        assert.equal(await click("Lean-Herdr Todo.md:120, x"), "Lean-Herdr Todo.md:120");
        assert.deepEqual(opened(), { path: files[0], state: { eState: { line: 119 } } });
        assert.equal(await click("a/README.md:7:3: error"), "a/README.md:7:3");
        assert.deepEqual(opened(), { path: "a/README.md", state: { eState: { line: 6 } } });
        assert.equal(await click("Todo.md: 12"), "Todo.md");
        assert.deepEqual(opened(), { path: "Todo.md", state: undefined });
        assert.equal(await click("plan.png:3"), "plan.png:3");
        assert.deepEqual(opened(), { path: "img/plan.png", state: undefined });
        const tabs = o.leaves.length;
        await click("Todo.md", 2);
        assert.equal(o.leaves.length, tabs, "the left button alone");
        """,
    )


def test_a_path_runs_over_rows_at_a_space_and_within_a_word(tmp_path):
    node(
        tmp_path,
        SETUP
        + """
        const cases = [
          ["⏺ Read(Specs/2027-01-02", "     Terminal plugin.md:12)"],
          ["⏺ Read(Specs/2027-01-02 Ter", "  minal plugin.md:12)"],
          ["Read(Specs/2027", "-01-02 Terminal", "plugin.md:12)"],
          ["⏺ Read(Specs/2027-01-02 Terminal plugin.md", "  :12)"],
        ];
        for (const rows of cases) {
          const cols = Math.max(...rows.map((row) => row.length)) + 1;
          for (let y = 1; y <= rows.length; y += 1) {
            show(rows, cols);
            const [link] = await term.links(y);
            assert.equal(link.text.replaceAll(" ", ""), "Specs/2027-01-02Terminalplugin.md:12");
            assert.deepEqual([link.range.start.y, link.range.end.y], [y, y], "one link per row");
            const own = rows[y - 1].replace(/^.*Read\\(/, "").replace(")", "").trim();
            assert.equal(term.under(link), own);
            await link.activate({});
            assert.equal(opened().path, files[2]);
            assert.equal(opened().state.eState.line, 11);
          }
        }
        // A number runs on only behind a row that is used up to its end.
        assert.deepEqual(await found(["see Todo.md:1", "20 x"], { cols: 13 }), ["Todo.md:120"]);
        assert.deepEqual(await found(["see Todo.md:1", "20 x"], { cols: 14 }), ["Todo.md:1"]);
        // There was room for the next word: two texts, not one.
        assert.deepEqual(await found(["a Lean-Herdr", "Todo.md"], { y: 2 }), ["Todo.md"]);
        // xterm wrapped the row itself.
        term.wrapped.add(1);
        assert.deepEqual(await found(["a Lean-Herdr", "Todo.md"], { y: 2 }), ["Lean-HerdrTodo.md"]);
        """,
    )


def test_a_path_stays_in_its_pane(tmp_path):
    node(
        tmp_path,
        SETUP
        + """
        const rows = [
          "see Specs/2027-01-02│Todo.md and then   ",
          "Terminal plugin.md  │README.md          ",
        ];
        assert.deepEqual(await found(rows, { cols: 40 }), [
          "Specs/2027-01-02Terminal plugin.md", "Todo.md",
        ]);
        assert.deepEqual(await found(rows, { cols: 40, y: 2 }), [
          "Specs/2027-01-02Terminal plugin.md",
        ]);
        const [link] = await term.links(1);
        assert.deepEqual([link.range.start.x, link.range.end.x], [5, 20]);
        // Other borders in the next row: another pane, or a box that ends.
        rows[1] = "Terminal plugin.md │ README.md          ";
        assert.deepEqual(await found(rows, { cols: 40 }), ["Todo.md"]);
        """,
    )


def test_a_path_broken_behind_a_slash_is_no_bare_name(tmp_path):
    node(
        tmp_path,
        SETUP
        + """
        // As on one row, `docs/Todo.md` is another file.
        assert.deepEqual(await found(["see docs/", "Todo.md"], { y: 2, cols: 12 }), []);
        // A known path goes on behind its slash.
        const rows = ["see a/", "README.md"];
        assert.deepEqual(await found(rows, { y: 2, cols: 12 }), ["a/README.md"]);
        """,
    )


def test_a_link_lies_on_its_text_behind_wide_characters(tmp_path):
    node(
        tmp_path,
        SETUP
        + r"""
        for (const before of ["", "✅ 🎉 ", "漢字 ", "e\u0301 ", "│🎉"]) {
          show(`${before}Lean-Herdr Todo.md:5 x`);
          const link = (await term.links(1))[0];
          assert.equal(term.under(link), "Lean-Herdr Todo.md:5", before);
        }
        show("🎉🎉 Todo.md");
        assert.deepEqual((await term.links(1))[0].range, {
          start: { x: 6, y: 1 }, end: { x: 12, y: 1 },
        });
        """,
    )


def test_a_link_of_herdr_obs_stays_the_only_one(tmp_path):
    node(
        tmp_path,
        SETUP
        + """
        const theirs = { text: "theirs", range: { start: { x: 5, y: 1 }, end: { x: 11, y: 1 } } };
        const fresh = o.terminalTab().view;
        fresh.terminal.registerLinkProvider({ provideLinks: (y, done) => done([theirs]) });
        fresh.terminal.rows = ["see Todo.md, plan.png"];
        o.workspace.fire("layout-change");
        o.workspace.fire("active-leaf-change");
        assert.equal(fresh.terminal.providers.length, 2, "one of ours, behind theirs");
        assert.equal((await fresh.terminal.linkAt(6, 1)).text, "theirs");
        assert.equal((await fresh.terminal.linkAt(15, 1)).text, "plan.png");
        """,
    )


def test_a_terminal_made_anew_gets_its_links_when_the_mouse_comes(tmp_path):
    node(
        tmp_path,
        SETUP
        + """
        view.mount();
        assert.equal(view.terminal.providers.length, 0);
        o.win.capture("mouseover", { target: view.input });
        o.win.capture("mouseover", { target: view.input });
        assert.equal(view.terminal.providers.length, 1);
        o.workspace.fire("layout-change");
        assert.equal(term.providers.length, 0, "the old terminal is let go");
        """,
    )


def test_only_the_newest_question_is_answered(tmp_path):
    node(
        tmp_path,
        SETUP
        + """
        show(["Todo.md", "plan.png"]);
        const answers = [];
        const [provider] = term.providers;
        provider.provideLinks(1, (links) => answers.push(links[0].text));
        provider.provideLinks(2, (links) => answers.push(links[0].text));
        await new Promise((done) => setTimeout(done, 50));
        assert.deepEqual(answers, ["plan.png"]);
        """,
    )


def test_thousands_of_files_are_read_once_and_searched_by_name(tmp_path):
    node(
        tmp_path,
        """
        const files = Array.from({ length: 20000 }, (_, i) => `folder ${i % 50}/note ${i}.md`);
        const o = obsidian({ files });
        const { view } = o.terminalTab({ cols: 200 });
        o.enable();
        const row = "see folder 7/note 57.md and note 99.md or nothing at all, ".repeat(4);
        view.terminal.rows = Array.from({ length: 40 }, () => row.slice(0, 200));
        const begun = Date.now();
        for (let y = 1; y <= 40; y += 1) assert.ok((await view.terminal.links(y)).length >= 6);
        assert.equal(o.vault.asked, 1, "the list of files is read once");
        // A look at every file for every word would take minutes.
        assert.ok(Date.now() - begun < 10000, `${Date.now() - begun} ms`);
        files.push("new one.md");
        o.vault.fire("create");
        view.terminal.rows = ["new one.md"];
        assert.equal((await view.terminal.links(1)).length, 1);
        assert.equal(o.vault.asked, 2);
        """,
    )
