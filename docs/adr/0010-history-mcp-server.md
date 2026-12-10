# 0010 — Read-only MCP server over saved history

**Status:** accepted · 2026-12-10

## Context

Dictations are the user's own notes, and an assistant that can search them answers "what did I tell the team on Tuesday?" without the user digging through History. Dictated content is also the most private data SonicFlow holds: it stays in memory unless the user turns on **Save history**.

## Decision

- `sonicflow-mcp` is a Model Context Protocol server over stdio with two tools, `search_history` and `recent_dictations`.
- It reads `history.json`, the file the app writes only while **Save history** is on, and nothing else. With saving off there is no file and the tools say so.
- It never writes, logs, caches, or opens a socket. The protocol is hand-written JSON-RPC, so it adds no dependency.
- Nothing starts it: the user adds it to an MCP client's configuration themselves.

## Consequences

Whatever the client is, it receives dictated text, including what was heard before cleanup, and may send it to a cloud model; that is the user's choice when they add the server. Retention is the app's: an entry pruned from History is gone from the server too, but only once the app has pruned the file.
