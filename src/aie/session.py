"""Persistent multi-turn conversation sessions with sliding-window context management.

Stores transcripts as JSON under ~/.cache/aie/sessions/<session_id>.json.
Maintains strict sliding-window truncation to preserve the token context
budget of local small language models (e.g. Qwen 0.8B).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import os
from pathlib import Path
import re
import time
from typing import Any, Sequence

# Allowed session ID pattern: alphanumeric characters, hyphens, and underscores only.
_SESSION_ID_PATTERN = re.compile(r"^[a-zA-Z0-9_-]+$")
DEFAULT_MAX_MESSAGES = 6


def default_sessions_dir() -> Path:
    """Return the base directory for stored conversation sessions."""
    xdg = os.getenv("XDG_CACHE_HOME")
    cache_base = Path(xdg) if xdg else Path.home() / ".cache"
    return cache_base / "aie" / "sessions"


@dataclass
class ChatMessage:
    """A single dialogue turn within a multi-turn conversation."""

    role: str
    content: str
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {
            "role": self.role,
            "content": self.content,
            "timestamp": self.timestamp,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ChatMessage:
        return cls(
            role=str(data.get("role", "user")),
            content=str(data.get("content", "")),
            timestamp=float(data.get("timestamp", time.time())),
        )


@dataclass
class Session:
    """A persistent conversation session with history serialization and pruning."""

    session_id: str
    file_path: Path
    messages: list[ChatMessage] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    def add_user_message(self, content: str) -> None:
        """Append a user message to the session."""
        self.messages.append(ChatMessage(role="user", content=content))
        self.updated_at = time.time()

    def add_assistant_message(self, content: str) -> None:
        """Append an assistant message to the session."""
        self.messages.append(ChatMessage(role="assistant", content=content))
        self.updated_at = time.time()

    def get_history(self, max_messages: int = DEFAULT_MAX_MESSAGES) -> list[dict[str, Any]]:
        """Return the most recent messages up to max_messages (sliding window)."""
        recent = self.messages[-max_messages:] if max_messages > 0 else self.messages
        return [msg.to_dict() for msg in recent]

    def format_history_context(self, max_messages: int = DEFAULT_MAX_MESSAGES) -> str:
        """Format the sliding window dialogue into a context block for LLM prompts."""
        recent = self.get_history(max_messages)
        if not recent:
            return ""
        lines: list[str] = []
        for msg in recent:
            prefix = "User" if msg["role"] == "user" else "Assistant"
            lines.append(f"{prefix}: {msg['content']}")
        return "\n".join(lines)

    def clear(self) -> None:
        """Clear all messages from the session."""
        self.messages.clear()
        self.updated_at = time.time()
        self.save()

    def save(self) -> None:
        """Atomically persist the session to disk."""
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "session_id": self.session_id,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "messages": [msg.to_dict() for msg in self.messages],
        }
        temp_path = self.file_path.with_suffix(".tmp")
        temp_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        temp_path.replace(self.file_path)

    @classmethod
    def load(cls, file_path: Path) -> Session:
        """Load an existing session from disk."""
        data = json.loads(file_path.read_text(encoding="utf-8"))
        messages = [ChatMessage.from_dict(m) for m in data.get("messages", [])]
        return cls(
            session_id=str(data.get("session_id", file_path.stem)),
            file_path=file_path,
            messages=messages,
            created_at=float(data.get("created_at", time.time())),
            updated_at=float(data.get("updated_at", time.time())),
        )


class SessionManager:
    """Manages persistent conversation sessions on disk."""

    def __init__(self, sessions_dir: Path | None = None) -> None:
        self.sessions_dir = (sessions_dir or default_sessions_dir()).resolve()

    def validate_session_id(self, session_id: str) -> str:
        """Ensure session ID is safe against path traversal and special characters."""
        clean = session_id.strip()
        if not clean or not _SESSION_ID_PATTERN.match(clean) or ".." in clean:
            raise ValueError(
                f"Invalid session ID {session_id!r}. Use only letters, numbers, hyphens, and underscores."
            )
        return clean

    def get_or_create(self, session_id: str) -> Session:
        """Load an existing session or initialize a new one with the given identifier."""
        valid_id = self.validate_session_id(session_id)
        session_file = self.sessions_dir / f"{valid_id}.json"
        if session_file.is_file():
            try:
                return Session.load(session_file)
            except Exception:
                # If corrupted, start a fresh session
                pass
        return Session(session_id=valid_id, file_path=session_file)

    def list_sessions(self) -> list[dict[str, Any]]:
        """List metadata for all active conversation sessions."""
        if not self.sessions_dir.is_dir():
            return []
        records: list[dict[str, Any]] = []
        for file in sorted(self.sessions_dir.glob("*.json")):
            try:
                session = Session.load(file)
                preview = ""
                if session.messages:
                    preview = session.messages[0].content
                    if len(preview) > 60:
                        preview = preview[:57] + "..."
                records.append({
                    "session_id": session.session_id,
                    "updated_at": session.updated_at,
                    "created_at": session.created_at,
                    "message_count": len(session.messages),
                    "preview": preview,
                })
            except Exception:
                continue
        return sorted(records, key=lambda r: r["updated_at"], reverse=True)

    def delete_session(self, session_id: str) -> bool:
        """Delete a conversation session file if it exists."""
        valid_id = self.validate_session_id(session_id)
        session_file = self.sessions_dir / f"{valid_id}.json"
        if session_file.is_file():
            session_file.unlink()
            return True
        return False
