"""OpenAI-format chat history builder.

Walks the prior interactions in a ChatSession and emits the standard
[{"role": "user", ...}, {"role": "assistant", ...}, ...] list that
chat-completions endpoints expect.
"""

from __future__ import annotations

from typing import List

from sera.session import ChatSession


def build_openai_history(session: ChatSession, max_interactions: int) -> List[dict]:
    """Return the last `max_interactions` turns as OpenAI chat messages."""
    history: List[dict] = []
    for interaction in session.get_recent(max_interactions):
        history.append({"role": "user", "content": interaction.user_prompt})
        history.append({"role": "assistant", "content": interaction.assistant_response})
    return history
