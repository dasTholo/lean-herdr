import json
import sqlite3

from lean_herdr.adapters.export import (
    claude_session_path,
    find_entry_error,
    find_error,
    opencode_messages,
    read_jsonl,
    session_error,
    session_id_from_agent_list,
)

FAILED_EXPORT = {
    "messages": [
        {"role": "user", "content": "do something"},
        {
            "role": "assistant",
            "error": {
                "name": "APIError",
                "data": {
                    "message": "User not found.",
                    "statusCode": 401,
                    "url": "https://openrouter.ai/api/v1/chat",
                },
            },
        },
    ]
}


def test_find_error_reads_the_nested_apierror():
    assert find_error(FAILED_EXPORT) == "APIError: User not found. (401)"


def test_find_error_is_none_for_a_clean_export():
    assert find_error({"messages": [{"role": "assistant", "content": "done"}]}) is None


def test_find_error_ignores_empty_error_fields():
    assert find_error({"error": None, "messages": [{"error": {}}]}) is None


def test_find_error_also_accepts_a_string():
    assert find_error({"session": {"last_error": "rate limited"}}) == "rate limited"


TOOL_PART_FAILURE = {
    "type": "assistant",
    "content": [
        {
            "type": "tool",
            "state": {
                "status": "error",
                "error": {"type": "tool.execution", "message": "exit code 1"},
            },
        }
    ],
}


def test_find_entry_error_ignores_a_tool_part_error_inside_content():
    """A failed TOOL CALL nested in `content` is an everyday failure, not the agent's own (M14)."""
    assert find_entry_error([TOOL_PART_FAILURE]) is None


def test_find_entry_error_still_reports_a_top_level_error():
    top_level = {
        "type": "assistant",
        "finish": "error",
        "error": {"type": "provider.invalid-request", "message": "No allowed providers."},
    }
    assert find_entry_error([top_level]) == "provider.invalid-request: No allowed providers."


def test_session_id_from_agent_list():
    agents = [
        {"name": "orch", "agent_session": {"value": "2cd57baf"}},
        {"name": "builder", "agent_session": {"value": "1b7c63c4"}},
    ]
    assert session_id_from_agent_list(agents, "builder") == "1b7c63c4"
    assert session_id_from_agent_list(agents, "gone") is None


def test_claude_path_is_the_slug_of_the_project_root_path(tmp_path):
    path = claude_session_path("abc123", tmp_path)
    expected = str(tmp_path.resolve()).replace("/", "-")
    assert path.parent.name == expected
    assert path.name == "abc123.jsonl"


def test_read_jsonl_skips_broken_lines(tmp_path):
    file = tmp_path / "s.jsonl"
    file.write_text('{"a": 1}\nnot json\n\n{"b": 2}\n', encoding="utf-8")
    assert read_jsonl(file) == [{"a": 1}, {"b": 2}]


def test_read_jsonl_is_empty_when_the_file_is_missing(tmp_path):
    assert read_jsonl(tmp_path / "does-not-exist.jsonl") == []


def _opencode_db(tmp_path, session_id, messages):
    """opencode 2.0's store, minimal: session_message(session_id, type, seq, data).

    `type` is a column of its own; `data` holds the rest of the entry.
    """
    path = tmp_path / "opencode.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE session_message (session_id TEXT, type TEXT, seq INTEGER, data TEXT)")
    for seq, message in enumerate(messages):
        data = {key: value for key, value in message.items() if key != "type"}
        con.execute(
            "INSERT INTO session_message VALUES (?, ?, ?, ?)",
            (session_id, message["type"], seq, json.dumps(data)),
        )
    con.commit()
    con.close()
    return path


def test_opencode_messages_reads_only_its_own_session_newest_first(tmp_path):
    """Newest first, the order of the server's `GET /api/session/{S}/message` (M14)."""
    entries = [{"type": "user", "text": "go"}, {"type": "assistant", "finish": "stop"}]
    path = _opencode_db(tmp_path, "s1", entries)
    con = sqlite3.connect(path)
    insert = "INSERT INTO session_message VALUES (?, ?, ?, ?)"
    con.execute(insert, ("s2", "user", 0, json.dumps({"text": "foreign"})))
    con.execute(insert, ("s1", "synthetic", -1, json.dumps({"text": "first"})))
    con.commit()
    con.close()
    expected = [*reversed(entries), {"type": "synthetic", "text": "first"}]
    assert opencode_messages("s1", path) == expected


def test_opencode_messages_is_empty_without_a_database(tmp_path):
    assert opencode_messages("s1", tmp_path / "gone.db") == []


def test_opencode_messages_opens_a_store_whose_path_is_no_plain_uri(tmp_path):
    """`#` and `?` in a directory name end a bare `file:` URI early; `as_uri` escapes them."""
    odd = tmp_path / "we#ird?dir"
    odd.mkdir()
    path = _opencode_db(odd, "s1", [{"type": "user", "text": "go"}])
    assert opencode_messages("s1", path) == [{"type": "user", "text": "go"}]


def test_session_error_finds_the_error_in_the_opencode_store(tmp_path):
    failed = {
        "type": "assistant",
        "finish": "error",
        "error": {"type": "provider.invalid-request", "message": "No allowed providers."},
    }
    path = _opencode_db(tmp_path, "s1", [{"type": "user", "text": "go"}, failed])
    error = session_error("opencode", "s1", tmp_path, db_path=path)
    assert error == "provider.invalid-request: No allowed providers."


def test_session_error_ignores_a_tool_part_error_inside_content(tmp_path):
    """A failed TOOL CALL nested in `content` is an everyday failure, not the agent's own (M14)."""
    path = _opencode_db(tmp_path, "s1", [{"type": "user", "text": "go"}, TOOL_PART_FAILURE])
    assert session_error("opencode", "s1", tmp_path, db_path=path) is None


def test_session_error_still_finds_a_top_level_error_beside_a_tool_part(tmp_path):
    top_level = {
        "type": "assistant",
        "finish": "error",
        "error": {"type": "provider.invalid-request", "message": "No allowed providers."},
    }
    path = _opencode_db(tmp_path, "s1", [TOOL_PART_FAILURE, top_level])
    error = session_error("opencode", "s1", tmp_path, db_path=path)
    assert error == "provider.invalid-request: No allowed providers."


def test_of_two_errors_in_the_opencode_store_the_newest_wins(tmp_path):
    """The same error the server's list names first, whichever path `last_error` takes."""
    older = {"type": "assistant", "finish": "error", "error": {"type": "a", "message": "old"}}
    newer = {"type": "assistant", "finish": "error", "error": {"type": "b", "message": "new"}}
    path = _opencode_db(tmp_path, "s1", [older, {"type": "user", "text": "again"}, newer])
    assert session_error("opencode", "s1", tmp_path, db_path=path) == "b: new"


def test_session_error_is_none_without_a_session_id(tmp_path):
    assert session_error("opencode", None, tmp_path) is None
    assert session_error("claude", "", tmp_path) is None


def test_session_error_knows_only_the_two_stores(tmp_path):
    assert session_error("codex", "s1", tmp_path) is None


def test_the_opencode_store_is_read_with_what_still_sits_in_the_wal(tmp_path):
    """A session that failed a moment ago lives in the WAL until opencode checkpoints.

    `immutable=1` reads the main file only and misses it (reproduced on a WAL database,
    2026-09-18).
    """
    path = tmp_path / "opencode.db"
    writer = sqlite3.connect(path)
    writer.execute("PRAGMA journal_mode=WAL")
    writer.execute("PRAGMA wal_autocheckpoint=0")
    writer.execute(
        "CREATE TABLE session_message (session_id TEXT, type TEXT, seq INTEGER, data TEXT)"
    )
    failed = json.dumps({"error": {"type": "provider.invalid-request", "message": "gone"}})
    writer.execute("INSERT INTO session_message VALUES ('s1', 'assistant', 1, ?)", (failed,))
    writer.commit()
    try:
        error = session_error("opencode", "s1", tmp_path, db_path=path)
        assert error == "provider.invalid-request: gone"
    finally:
        writer.close()
