"""SQLite session memory — conversation history persisted locally.

Local-first: your conversations never leave the machine except as API
context. Tool-call turns are stored with their tool_calls JSON so a resumed
history is wire-valid (or sanitized to a clean boundary on load).
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from .providers.base import Message, ToolCall

DEFAULT_SESSION = "default"


class Memory:
    def __init__(self, db_path: Path, session: str = DEFAULT_SESSION):
        self.session = session
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(db_path)
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL DEFAULT '',
                tool_calls TEXT,
                tool_call_id TEXT,
                name TEXT,
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            )
            """
        )
        self._conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session, id)"
        )
        self._conn.commit()

    def append(self, message: Message) -> None:
        self._conn.execute(
            "INSERT INTO messages(session, role, content, tool_calls, tool_call_id, name)"
            " VALUES(?,?,?,?,?,?)",
            (
                self.session,
                message.role,
                message.content,
                json.dumps(
                    [
                        {"id": t.id, "name": t.name, "arguments": t.arguments}
                        for t in message.tool_calls
                    ]
                )
                if message.tool_calls
                else None,
                message.tool_call_id,
                message.name,
            ),
        )
        self._conn.commit()

    def recent(self, limit: int = 16) -> list[Message]:
        """Last `limit` messages, wire-valid (incomplete tool turns dropped)."""
        rows = self._conn.execute(
            "SELECT role, content, tool_calls, tool_call_id, name FROM messages"
            " WHERE session=? ORDER BY id DESC LIMIT ?",
            (self.session, limit),
        ).fetchall()
        messages = [
            Message(
                role=r[0],
                content=r[1] or "",
                tool_calls=[
                    ToolCall(id=t["id"], name=t["name"], arguments=t["arguments"])
                    for t in json.loads(r[2])
                ]
                if r[2]
                else None,
                tool_call_id=r[3],
                name=r[4],
            )
            for r in reversed(rows)
        ]
        return _sanitize(messages)

    def clear(self) -> None:
        self._conn.execute("DELETE FROM messages WHERE session=?", (self.session,))
        self._conn.commit()

    def pop_last(self) -> None:
        """Remove the most recent message (used to replace an unverified answer)."""
        self._conn.execute(
            "DELETE FROM messages WHERE id = ("
            "SELECT id FROM messages WHERE session=? ORDER BY id DESC LIMIT 1)",
            (self.session,),
        )
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()


def _sanitize(messages: list[Message]) -> list[Message]:
    """Make history API-valid after a windowed load or a crash mid-loop.

    - leading tool-role messages whose assistant parent is outside the window
    - trailing assistant-with-tool_calls that were never answered
    - tool results that don't cover all of the parent's tool_calls
    """
    while messages and messages[0].role == "tool":
        messages.pop(0)

    changed = True
    while changed and messages:
        changed = False
        last = messages[-1]
        if last.role == "assistant" and last.tool_calls:
            messages.pop()
            changed = True
        elif last.role == "tool":
            i = len(messages) - 1
            while i >= 0 and messages[i].role == "tool":
                i -= 1
            parent = messages[i] if i >= 0 else None
            complete = (
                parent is not None
                and parent.role == "assistant"
                and parent.tool_calls
                and (len(messages) - i - 1) == len(parent.tool_calls)
            )
            if not complete:
                messages.pop()
                changed = True
    return messages
