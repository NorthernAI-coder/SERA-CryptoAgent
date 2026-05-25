"""ChatSession — per-conversation state for SERA.

Per-conversation identity (chat_id, ULID), interaction log, and a tiny
filesystem-backed store so follow-up queries survive across CLI invocations.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import List

from ulid import ULID


class Interaction:
    """One user→assistant turn."""

    def __init__(self, user_prompt: str, assistant_response: str):
        self.user_prompt = user_prompt
        self.assistant_response = assistant_response

    def to_dict(self) -> dict:
        return {"user": self.user_prompt, "assistant": self.assistant_response}

    @classmethod
    def from_dict(cls, d: dict) -> "Interaction":
        return cls(d["user"], d["assistant"])


class ChatSession:
    """A single conversation, keyed by chat_id (ULID)."""

    def __init__(self, chat_id: str | None = None):
        self.chat_id: str = chat_id or str(ULID())
        self.interactions: List[Interaction] = []

    def add_interaction(self, user_prompt: str, assistant_response: str) -> None:
        self.interactions.append(Interaction(user_prompt, assistant_response))

    def get_recent(self, n: int) -> List[Interaction]:
        return self.interactions[-n:]

    def is_empty(self) -> bool:
        return len(self.interactions) == 0


class SessionStore:
    """Filesystem-backed session store. One JSON file per chat_id."""

    def __init__(self, storage_dir: str):
        self.dir = Path(storage_dir)
        self.dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _validate_chat_id(chat_id: str) -> None:
        try:
            ULID.from_str(chat_id)
        except (ValueError, TypeError) as e:
            raise ValueError(f"invalid chat_id: {chat_id!r}") from e

    def _path(self, chat_id: str) -> Path:
        return self.dir / f"{chat_id}.json"

    def load(self, chat_id: str) -> ChatSession:
        self._validate_chat_id(chat_id)
        path = self._path(chat_id)
        if not path.exists():
            return ChatSession(chat_id)
        data = json.loads(path.read_text())
        s = ChatSession(chat_id)
        s.interactions = [Interaction.from_dict(d) for d in data.get("interactions", [])]
        return s

    def save(self, session: ChatSession) -> None:
        self._validate_chat_id(session.chat_id)
        path = self._path(session.chat_id)
        path.write_text(
            json.dumps(
                {
                    "chat_id": session.chat_id,
                    "interactions": [i.to_dict() for i in session.interactions],
                },
                indent=2,
            )
        )
