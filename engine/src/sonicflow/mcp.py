"""A Model Context Protocol server over stdio that reads the dictations the app saved to disk.

It serves nothing unless **Save history** is on, never writes, and never touches the network
(ADR 0010)."""

import json
import sys
from datetime import UTC, datetime, timedelta
from typing import Any, TextIO

from sonicflow.config import config_path

PROTOCOL_VERSION = "2025-06-18"
MAX_RESULTS = 100
# Swift's JSONEncoder writes dates as seconds since 2001-01-01 UTC.
_SWIFT_EPOCH = datetime(2001, 1, 1, tzinfo=UTC)
_LIMIT = {"type": "integer", "minimum": 1, "maximum": MAX_RESULTS, "default": 20}
TOOLS = [
    {
        "name": "search_history",
        "description": "Dictations containing every word of the query, newest first. Matches "
        "the pasted text, what was heard before cleanup, and the app's name.",
        "inputSchema": {
            "type": "object",
            "properties": {"query": {"type": "string"}, "limit": _LIMIT},
            "required": ["query"],
        },
    },
    {
        "name": "recent_dictations",
        "description": "The newest dictations, newest first.",
        "inputSchema": {"type": "object", "properties": {"limit": _LIMIT}},
    },
]


def load_history() -> list[dict] | None:
    """Saved dictations, newest first; None when the app is not saving history."""
    try:
        saved = json.loads((config_path().parent / "history.json").read_text())
    except (OSError, ValueError):
        return None
    entries = saved.get("entries") if isinstance(saved, dict) else None
    return [
        {
            "date": (_SWIFT_EPOCH + timedelta(seconds=entry["date"]))
            .astimezone()
            .isoformat(timespec="seconds"),
            "app": entry.get("appName"),
            "text": entry["text"],
            "heard": entry.get("raw"),
        }
        for entry in entries or []
        if isinstance(entry, dict)
        and isinstance(entry.get("text"), str)
        and isinstance(entry.get("date"), int | float)
    ]


def search(entries: list[dict], query: str) -> list[dict]:
    words = query.lower().split()
    return [
        entry
        for entry in entries
        if all(
            any(word in (entry[field] or "").lower() for field in ("text", "heard", "app"))
            for word in words
        )
    ]


def call_tool(name: str, arguments: dict[str, Any]) -> str:
    entries = load_history()
    if entries is None:
        return "SonicFlow is not saving history. Turn on Save history in its Settings."
    limit = arguments.get("limit", 20)
    if not isinstance(limit, int) or isinstance(limit, bool):
        raise ValueError("limit must be an integer")
    if name == "search_history":
        if not isinstance(query := arguments.get("query"), str):
            raise ValueError("query must be a string")
        entries = search(entries, query)
    elif name != "recent_dictations":
        raise ValueError(f"unknown tool {name!r}")
    return json.dumps(entries[: max(1, min(limit, MAX_RESULTS))], ensure_ascii=False, indent=1)


def handle(request: dict[str, Any]) -> dict[str, Any] | None:
    """The response to one JSON-RPC message; None for notifications."""
    if "id" not in request:
        return None
    params = request.get("params") or {}
    match request.get("method"):
        case "initialize":
            result: dict[str, Any] = {
                "protocolVersion": params.get("protocolVersion", PROTOCOL_VERSION),
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "sonicflow", "version": "0.0.1"},
            }
        case "ping":
            result = {}
        case "tools/list":
            result = {"tools": TOOLS}
        case "tools/call":
            try:
                text = call_tool(params.get("name", ""), params.get("arguments") or {})
                result = {"content": [{"type": "text", "text": text}], "isError": False}
            except ValueError as error:
                result = {"content": [{"type": "text", "text": str(error)}], "isError": True}
        case method:
            error = {"code": -32601, "message": f"method not found: {method}"}
            return {"jsonrpc": "2.0", "id": request["id"], "error": error}
    return {"jsonrpc": "2.0", "id": request["id"], "result": result}


def serve(lines: TextIO, out: TextIO) -> None:
    for line in lines:
        if not line.strip():
            continue
        try:
            request = json.loads(line)
        except ValueError:
            error = {"code": -32700, "message": "parse error"}
            response: dict | None = {"jsonrpc": "2.0", "id": None, "error": error}
        else:
            try:
                response = handle(request) if isinstance(request, dict) else None
            # One malformed request or history entry must not end the session.
            except Exception:
                error = {"code": -32603, "message": "internal error"}
                response = {"jsonrpc": "2.0", "id": request.get("id"), "error": error}
        if response is not None:
            out.write(json.dumps(response, ensure_ascii=False) + "\n")
            out.flush()


def main() -> None:
    serve(sys.stdin, sys.stdout)
