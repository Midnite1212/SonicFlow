import io
import json

import pytest

from sonicflow.mcp import handle, serve

# 2026-12-10 06:00:00 UTC in Swift's reference-date seconds.
NEWER = 818575200.0
ENTRIES = [
    {"id": "1", "text": "Move the standup to Thursday.", "date": NEWER, "appName": "Slack"},
    {
        "id": "2",
        "text": "Ship the parser fix.",
        "date": NEWER - 3600,
        "appName": "Mail",
        "raw": "ship the, um, lexer, no, parser fix",
    },
    {"id": "3", "date": NEWER},
]


@pytest.fixture
def saved_history(tmp_path, monkeypatch):
    monkeypatch.setenv("SONICFLOW_CONFIG", str(tmp_path / "config.json"))
    (tmp_path / "history.json").write_text(json.dumps({"capacity": 500, "entries": ENTRIES}))


def call(name: str, **arguments) -> dict:
    request = {"id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}}
    return handle(request)["result"]


def texts(result: dict) -> list[str]:
    return [entry["text"] for entry in json.loads(result["content"][0]["text"])]


def test_recent_dictations_are_newest_first_and_skip_broken_entries(saved_history):
    result = call("recent_dictations")
    assert texts(result) == ["Move the standup to Thursday.", "Ship the parser fix."]
    first = json.loads(result["content"][0]["text"])[0]
    assert first["app"] == "Slack" and first["date"].startswith("2026-12-")


def test_search_matches_every_word_across_text_heard_and_app(saved_history):
    assert texts(call("search_history", query="THURSDAY slack")) == [
        "Move the standup to Thursday."
    ]
    assert texts(call("search_history", query="lexer")) == ["Ship the parser fix."]
    assert texts(call("search_history", query="parser slack")) == []


def test_limit_caps_the_results(saved_history):
    assert len(texts(call("recent_dictations", limit=1))) == 1


def test_bad_arguments_are_tool_errors(saved_history):
    assert call("search_history")["isError"]
    assert call("recent_dictations", limit="many")["isError"]
    assert call("delete_history")["isError"]


def test_nothing_is_served_while_history_is_not_saved(tmp_path, monkeypatch):
    monkeypatch.setenv("SONICFLOW_CONFIG", str(tmp_path / "config.json"))
    result = call("recent_dictations")
    assert "not saving history" in result["content"][0]["text"]


def test_serve_speaks_json_rpc_over_lines():
    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "x"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "resources/list"},
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": [1]},
    ]
    out = io.StringIO()
    serve(io.StringIO("\n".join(json.dumps(r) for r in requests) + "\nnot json\n"), out)
    replies = [json.loads(line) for line in out.getvalue().splitlines()]
    assert [reply["id"] for reply in replies] == [1, 2, 3, 4, None]
    assert replies[0]["result"]["protocolVersion"] == "x"
    assert {tool["name"] for tool in replies[1]["result"]["tools"]} == {
        "search_history",
        "recent_dictations",
    }
    assert replies[2]["error"]["code"] == -32601
    assert replies[3]["error"]["code"] == -32603
    assert replies[4]["error"]["code"] == -32700
