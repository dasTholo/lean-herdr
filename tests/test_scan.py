"""`lean-herdr scan` against real git: every commit counts, and no answer repeats what it found.

No example below stands in one piece: the scan reads this file too.
"""

import io
import json
import os
import subprocess

import pytest

from lean_herdr import cli
from lean_herdr.safety import scan as module
from lean_herdr.safety.scan import KEY_RULES, MARKER, main
from lean_herdr.settings import SettingsError, vault_dir
from tests.doubles import write_vault

BODY = "a1B2c3D4e5" * 4
KEY = "sk-ant-" + BODY
ZERO = "0" * 40
EXAMPLES = {
    "private_key": "-----BEGIN OPENSSH " + "PRIVATE KEY-----",
    "anthropic_key": KEY,
    "openrouter_key": "sk-or-" + "v1-" + BODY,
    "openai_key": "sk-" + "proj-" + BODY,
    "github_token": "ghp_" + BODY,
    "gitlab_token": "glpat-" + BODY,
    "aws_key": "AKIA" + "ABCDEFGH12345678",
    "google_key": "AIza" + BODY[:35],
    "slack_token": "xoxb-" + BODY,
    "jwt": ".".join(("eyJ" + BODY, "eyJ" + BODY, BODY)),
    "url_password": "https://user:" + "hunter2" + "@example.invalid/x",
    "assigned_secret": "client_" + 'secret: str = "' + BODY + '"',
}


class Repo:
    """`main` with one commit that `origin/main` has too; no remote, so nothing can be pushed."""

    def __init__(self, root):
        self.root = root
        root.mkdir()
        self.git("init", "-q", "-b", "main")
        self.base = self.commit("README.md", "hello\n")
        self.git("update-ref", "refs/remotes/origin/main", self.base)

    def git(self, *args, mail="known@example.invalid"):
        who = ("-c", "user.name=t", "-c", f"user.email={mail}")
        cmd = ["git", *who, *args]
        done = subprocess.run(cmd, cwd=self.root, check=True, capture_output=True, text=True)
        return done.stdout.strip()

    def commit(self, name, text, message="change", mail="known@example.invalid"):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text if isinstance(text, bytes) else text.encode())
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message, mail=mail)
        return self.git("rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path, monkeypatch):
    for name in [name for name in os.environ if name.startswith(("GIT_", "LEAN_HERDR_"))]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    machine = tmp_path / "machine.toml"
    monkeypatch.setattr(module, "machine_settings_path", lambda: machine)
    made = Repo(tmp_path / "repo")
    monkeypatch.chdir(made.root)
    return made


@pytest.fixture
def scan(capsys):
    def run(*argv):
        code = main(list(argv))
        out = capsys.readouterr().out
        assert code == (0 if json.loads(out)["ok"] else 1)
        return json.loads(out), out

    return run


def rules(answer):
    return [finding["rule"] for finding in answer["findings"]]


def test_a_clean_range_is_ok(repo, scan):
    repo.commit("a.txt", "nothing here\n")
    answer, _ = scan()
    assert answer == {"ok": True, "commits": 1, "findings": [], "exemptions": []}


@pytest.mark.parametrize("rule", KEY_RULES)
def test_every_rule_finds_its_example_and_never_repeats_it(repo, scan, rule):
    sha = repo.commit("a b.txt", f"first\nx {EXAMPLES[rule]} y\n")
    answer, out = scan()
    assert {"commit": sha, "file": "a b.txt", "line": 2, "rule": rule} in answer["findings"]
    assert BODY[:12] not in out and "hunter2" not in out


@pytest.mark.parametrize(
    "line",
    [
        "token = secrets.token_urlsafe(SECRET_BYTES_24)",
        "max_tokens = 1234567890123456789",
        "secret = short1",
        "the task-implementation-of-2026-09-18-anbieterwahl",
        "https://example.invalid:8080/a@b",
        "https://user:$PASSWORD@example.invalid",
    ],
)
def test_ordinary_lines_are_no_finding(repo, scan, line):
    repo.commit("a.py", f"{line}\n")
    assert scan()[0]["findings"] == []


def test_a_key_a_later_commit_removes_still_counts(repo, scan):
    sha = repo.commit("a.txt", f"{KEY}\n")
    repo.commit("a.txt", "gone\n")
    findings = scan()[0]["findings"]
    assert findings == [{"commit": sha, "file": "a.txt", "line": 1, "rule": "anthropic_key"}]


def test_a_key_in_a_commit_message_counts_and_the_marker_does_not_help_there(repo, scan):
    repo.commit("a.txt", "x\n", message=f"subject\n\n{KEY} {MARKER}")
    finding = scan()[0]["findings"][0]
    assert (finding["file"], finding["line"]) == ("(commit message)", 3)


def test_content_that_looks_like_a_patch_header_hides_nothing(repo, scan):
    repo.commit("a.txt", f"++ b/other.txt\n@@ -0,0 +1 @@\n{KEY}")
    finding = scan()[0]["findings"][0]
    assert (finding["file"], finding["line"]) == ("a.txt", 3)


def test_a_utf_16_file_and_an_unusual_name_are_read(repo, scan):
    repo.commit("größe.bin", f"{KEY}\n".encode("utf-16-le"))
    assert scan()[0]["findings"][0]["file"] == "größe.bin"


def test_a_name_git_writes_in_quotes_is_read_as_it_is(repo, scan, tmp_path):
    repo.commit('say "a\\tb"\x01.txt', f"{KEY}\n")
    (tmp_path / "machine.toml").write_text('[scan]\nprivate = ["zebra"]\n')
    repo.commit("a\tZebra.txt", f"{KEY}\n")
    answer, out = scan()
    files = [f["file"] for f in answer["findings"] if f["line"]]
    assert files == ['say "a\\tb"\x01.txt', "(name withheld)"]
    assert "zebra" not in out.lower()


def test_git_attributes_and_diff_settings_hide_nothing(repo, scan):
    repo.git("config", "diff.noprefix", "true")
    repo.git("config", "diff.x.textconv", "true")
    repo.commit(".gitattributes", "*.key binary\n*.txt diff=x\n")
    repo.commit("a.key", f"{KEY}\n")
    repo.commit("a.txt", f"{KEY}\n")
    assert [f["file"] for f in scan()[0]["findings"]] == ["a.key", "a.txt"]


def test_a_merge_answers_only_for_what_none_of_its_parents_has(repo, scan):
    repo.git("switch", "-q", "-c", "side")
    side = repo.commit("side.txt", f"{KEY}\n")
    repo.git("switch", "-q", "main")
    repo.commit("main.txt", "x\n")
    repo.git("merge", "-q", "--no-ff", "--no-commit", "side")
    merge = repo.commit("evil.txt", f"{KEY}\n")
    found = [(f["commit"], f["file"]) for f in scan()[0]["findings"]]
    assert sorted(found) == sorted([(side, "side.txt"), (merge, "evil.txt")])


def test_private_words_come_from_the_machine_file_and_stay_unnamed(repo, scan, tmp_path):
    (tmp_path / "machine.toml").write_text('[scan]\nprivate = ["Zebra", "Bad Ort"]\n')
    repo.commit("a.txt", f"x\nmy_zebra bad ort {MARKER}\nZebras\n")
    answer, out = scan()
    assert [(f["line"], f["rule"]) for f in answer["findings"]] == [
        (2, "private:1"),
        (2, "private:2"),
    ], "whole words, whatever their case; the marker exempts keys alone"
    assert "zebra" not in out.lower() and answer["exemptions"] == []


@pytest.mark.parametrize("rule", [rule for rule in EXAMPLES if rule != "private_key"])
def test_masked_takes_out_what_a_rule_finds_and_leaves_the_rest(repo, tmp_path, rule):
    (tmp_path / "machine.toml").write_text('[scan]\nprivate = ["Zebra"]\n')
    text = module.masked(f"3 failed\nin my_zebra.py: {EXAMPLES[rule]} and\nZebras")
    assert not module._hits(text, KEY_RULES) and EXAMPLES[rule] not in text
    assert text.startswith("3 failed\nin my_(withheld).py: ") and text.endswith(" and\nZebras")


def test_masked_takes_out_a_private_key_to_its_last_line(repo):
    start, end = EXAMPLES["private_key"], "-----END OPENSSH " + "PRIVATE KEY-----"
    assert module.masked(f"a\n{start}\n{BODY}\n{end}\nb") == "a\n(withheld)\nb"
    assert module.masked(f"a\n{start}\n{BODY}") == "a\n(withheld)", "cut off"


def test_without_a_readable_word_list_masked_shows_nothing(repo, tmp_path):
    (tmp_path / "machine.toml").write_text("[scan]\nprivate = 1\n")
    text = module.masked("Zebra")
    assert text.startswith("(withheld): ") and "Zebra" not in text


@pytest.mark.parametrize("text", ["private = 'x'", "private = ['']", "privat = ['x']"])
def test_a_broken_word_list_is_a_failed_scan(repo, scan, tmp_path, text):
    (tmp_path / "machine.toml").write_text(f"[scan]\n{text}\n")
    answer, _ = scan()
    assert answer["ok"] is False and answer["error"].startswith("scan_failed: ")


def test_the_marker_exempts_its_own_line_and_is_reported(repo, scan):
    sha = repo.commit("a.py", f'A = "{KEY}"  # {MARKER}\nB = "{KEY}"\n# {MARKER}\n')
    answer, _ = scan()
    assert [f["line"] for f in answer["findings"]] == [2]
    assert answer["exemptions"] == [
        {"commit": sha, "file": "a.py", "line": 1, "rule": "anthropic_key"}
    ]


def test_an_address_origin_does_not_know_is_a_finding(repo, scan):
    repo.commit("a.txt", "x\n", mail="Known@Example.invalid")
    sha = repo.commit("b.txt", "x\n", mail="new@example.invalid")
    answer, out = scan()
    assert answer["findings"] == [
        {"commit": sha, "file": None, "line": None, "rule": "author_email"}
    ]
    assert "new@" not in out


def test_a_range_names_what_is_searched(repo, scan):
    first = repo.commit("a.txt", f"{KEY}\n")
    repo.commit("b.txt", "x\n")
    assert scan(f"{first}..HEAD")[0]["ok"] is True
    assert rules(scan(f"{repo.base}..{first}")[0]) == ["anthropic_key"]


@pytest.mark.parametrize("name", ["HEAD", "..HEAD", "a...b", "nope..HEAD", "--all..HEAD"])
def test_a_range_that_is_none_fails(repo, scan, name):
    answer, _ = scan("--", name)
    assert answer["ok"] is False and answer["error"].startswith("scan_failed: ")


def test_without_origin_main_the_default_range_fails(repo, scan):
    repo.git("update-ref", "-d", "refs/remotes/origin/main")
    assert scan()[0]["ok"] is False


def test_a_git_that_breaks_off_is_a_failure(repo, scan, monkeypatch):
    repo.commit("a.txt", "x\n")
    monkeypatch.setattr(module, "GIT_TIMEOUT_S", 0.0)
    assert "TimeoutExpired" in scan()[0]["error"]


def test_a_patch_cut_short_is_no_clean_patch():
    with pytest.raises(module.ScanError):
        list(module._added(b"+++ b/a\n@@ -0,0 +1,2 @@\n+one\n"))


def test_the_name_of_a_new_file_is_searched_and_never_repeated(repo, scan):
    sha = repo.commit(f"docs/{KEY}.txt", f"{KEY}\n")
    answer, out = scan()
    assert answer["findings"] == [
        {"commit": sha, "file": "(file name)", "line": None, "rule": "anthropic_key"},
        {"commit": sha, "file": "(name withheld)", "line": 1, "rule": "anthropic_key"},
    ]
    assert BODY[:12] not in out


def test_a_private_word_in_a_name_counts_once_it_is_new(repo, scan, tmp_path):
    repo.commit("a.txt", "x\n")
    repo.commit("Zebra/old.txt", "x\n")
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    (tmp_path / "machine.toml").write_text('[scan]\nprivate = ["zebra"]\n')
    repo.commit("Zebra/old.txt", "y\n")
    assert scan()[0]["ok"] is True, "origin knows the name"
    repo.git("mv", "a.txt", "my_zebra.txt")
    repo.git("commit", "-q", "-m", "rename")
    moved = repo.git("rev-parse", "HEAD")
    key = repo.commit("Zebra/old.txt", f"{KEY}\n")
    repo.git("rm", "-q", "my_zebra.txt")
    repo.git("commit", "-q", "-m", "gone")
    answer, out = scan()
    assert [(f["commit"], f["file"], f["rule"]) for f in answer["findings"]] == [
        (moved, "(file name)", "private:1"),
        (key, "(name withheld)", "anthropic_key"),
    ]
    assert "zebra" not in out.lower()


def test_a_merge_answers_only_for_names_none_of_its_parents_has(repo, scan):
    repo.git("switch", "-q", "-c", "side")
    side = repo.commit(f"{KEY}-side", "x\n")
    repo.git("switch", "-q", "main")
    repo.commit("main.txt", "x\n")
    repo.git("merge", "-q", "--no-ff", "--no-commit", "side")
    merge = repo.commit(f"{KEY}-evil", "x\n")
    found = [(f["commit"], f["file"]) for f in scan()[0]["findings"]]
    assert sorted(found) == sorted([(side, "(file name)"), (merge, "(file name)")])


# -- --push


@pytest.fixture
def push(repo, scan, monkeypatch):
    def run(line, *argv):
        monkeypatch.setattr("sys.stdin", io.StringIO(line))
        return scan("--push", *argv)[0]

    return run


def test_push_scans_what_origin_does_not_have(repo, push):
    clean = repo.commit("a.txt", "x\n")
    line = f"refs/heads/main {clean} refs/heads/main {repo.base}\n"
    assert push(line, "origin", "/tmp/x.git") == {
        "ok": True,
        "commits": 1,
        "findings": [],
        "exemptions": [],
    }
    dirty = repo.commit("a.txt", f"{KEY}\n")
    assert rules(push(f"{dirty} {dirty} refs/heads/main {clean}\n")) == ["anthropic_key"]


def test_a_new_branch_is_scanned_from_what_origin_has_anywhere(repo, push):
    dirty = repo.commit("a.txt", f"{KEY}\n")
    line = f"refs/heads/feat/x {dirty} refs/heads/feat/x {ZERO}\n"
    answer = push(line)
    assert answer["commits"] == 1 and rules(answer) == ["anthropic_key"]
    repo.git("update-ref", "refs/remotes/origin/dev", dirty)
    assert push(line) == {"ok": True, "commits": 0, "findings": [], "exemptions": []}


def test_an_agent_pushes_every_branch_but_main(repo, push, monkeypatch):
    new = repo.commit("a.txt", "x\n")
    main, dev = (f"{new} {new} refs/heads/{name} {repo.base}\n" for name in ("main", "dev"))
    assert push(main)["ok"] is True
    for name in ("LEAN_HERDR_AGENT", "LEAN_HERDR_ROLE"):
        with monkeypatch.context() as patch:
            patch.setenv(name, "x")
            assert "no agent pushes main" in push(main)["error"]
            assert push(dev)["ok"] is True


def test_no_agent_pushes_the_main_branch_the_vault_names(repo, push, monkeypatch, tmp_path):
    write_vault(monkeypatch, tmp_path, "[land.repo]\nwork = 'dev'\nmain = 'trunk'\n")
    new = repo.commit("a.txt", "x\n")
    lines = {to: f"{new} {new} refs/heads/{to} {repo.base}\n" for to in ("main", "trunk", "dev")}
    assert push(lines["trunk"])["ok"] is True, "the human may"
    monkeypatch.setenv("LEAN_HERDR_ROLE", "x")
    for name in ("main", "trunk"):
        assert f"no agent pushes {name}" in push(lines[name])["error"]
    assert push(lines["dev"])["ok"] is True


def test_a_broken_table_holds_the_push_of_an_agent(repo, push, monkeypatch, tmp_path):
    """Nobody can tell which branch is the human's."""
    write_vault(monkeypatch, tmp_path, "[land.repo]\npush = true\n")
    new = repo.commit("a.txt", "x\n")
    monkeypatch.setenv("LEAN_HERDR_ROLE", "x")
    answer = push(f"{new} {new} refs/heads/dev {repo.base}\n")
    assert answer["ok"] is False and answer["error"].startswith("scan_failed: ")
    assert "push = true needs merge = true" in answer["error"]


def test_push_to_an_empty_remote_scans_every_commit(repo, push):
    repo.git("update-ref", "-d", "refs/remotes/origin/main")
    answer = push(f"refs/heads/main {repo.base} refs/heads/main {ZERO}\n")
    assert answer["commits"] == 1 and rules(answer) == ["author_email"]


@pytest.mark.parametrize(
    ("line", "says"),
    [
        ("refs/heads/plan/x {new} refs/heads/plan/x {zero}", "own branch"),
        ("refs/tags/v1 {new} refs/tags/v1 {zero}", "only branches"),
        ("(delete) {zero} refs/heads/main {new}", "deletes"),
        ("refs/heads/main {base} refs/heads/main {new}", "overwrites"),
        ("refs/heads/main {new} refs/heads/main {unknown}", "overwrites"),
        ("nonsense", "not the lines"),
    ],
)
def test_push_refuses_every_other_push(repo, push, line, says):
    new = repo.commit("a.txt", "x\n")
    names = {"new": new, "base": repo.base, "zero": ZERO, "unknown": "ab" * 20}
    assert says in push(line.format(**names) + "\n")["error"]


def test_push_refuses_another_remote(repo, push):
    assert "only to origin" in push("", "backup", "/tmp/x.git")["error"]


# -- around it


def test_the_machine_file_takes_the_scan_table_beside_the_vault(tmp_path, monkeypatch):
    path = tmp_path / "config.toml"
    monkeypatch.setattr("lean_herdr.settings.machine_settings_path", lambda: path)
    path.write_text(f'vault = "{tmp_path}"\n[scan]\nprivate = ["x"]\n')
    assert vault_dir() == tmp_path
    path.write_text("[scam]\n")
    with pytest.raises(SettingsError, match="scan"):
        vault_dir()


def test_an_import_crash_of_the_scan_is_no_clean_scan(monkeypatch, capsys):
    monkeypatch.setitem(cli.VERBS, "scan", "lean_herdr.nope")
    assert cli.main(["scan"]) == 1
    assert "cannot run" in capsys.readouterr().err
