import re
import uuid

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import ChatMessage, ChatSession


_FOLLOW_UP_MARKERS = {
    "above",
    "earlier",
    "first",
    "former",
    "it",
    "last",
    "latter",
    "more",
    "previous",
    "same",
    "second",
    "third",
    "these",
    "they",
    "this",
    "those",
    "them",
    "their",
    "there",
    "that",
    "which",
}


def get_or_create_session(
    db: Session,
    *,
    session_id: uuid.UUID | None,
    mode: str,
    workspace_id: str,
    title: str | None = None,
) -> ChatSession:
    if session_id is not None:
        session = db.get(ChatSession, session_id)
        if session is not None:
            if session.workspace_id != workspace_id or session.mode != mode:
                raise HTTPException(status_code=404, detail="Session not found.")
            if title and not session.title:
                session.title = title
            return session

    session = ChatSession(
        id=session_id or uuid.uuid4(),
        workspace_id=workspace_id,
        mode=mode,
        title=title,
    )
    db.add(session)
    db.flush()
    return session


def add_message(
    db: Session,
    *,
    session_id: uuid.UUID,
    role: str,
    content: str,
    mode: str,
    context_json: str | None = None,
) -> ChatMessage:
    message = ChatMessage(
        session_id=session_id,
        role=role,
        content=content,
        mode=mode,
        context_json=context_json,
    )
    db.add(message)
    db.flush()
    return message


def get_session_history(db: Session, session_id: uuid.UUID, limit: int = 20) -> list[dict[str, str]]:
    stmt = (
        select(ChatMessage)
        .where(ChatMessage.session_id == session_id)
        .order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc())
        .limit(limit)
    )
    messages = list(reversed(db.scalars(stmt).all()))
    return [{"role": msg.role, "content": msg.content} for msg in messages]


def get_managed_chat_history(
    db: Session,
    session_id: uuid.UUID,
    *,
    max_messages: int | None = None,
    max_chars: int | None = None,
    exclude_last: bool = False,
) -> list[dict[str, str]]:
    """Return recent conversation history with basic context-window management.

    Keeps the most recent messages within configured count/character budgets so
    prompts remain bounded while preserving conversational continuity.
    """
    settings = get_settings()
    msg_limit = max(1, int(max_messages or settings.chat_history_max_messages))
    char_limit = max(500, int(max_chars or settings.chat_history_max_chars))

    history = get_session_history(db, session_id, limit=msg_limit + (1 if exclude_last else 0))
    if exclude_last and history:
        history = history[:-1]

    # Trim from the oldest messages until within character budget (preserve newest context).
    total_chars = sum(len(item.get("content") or "") for item in history)
    while history and total_chars > char_limit and len(history) > 1:
        removed = history.pop(0)
        total_chars -= len(removed.get("content") or "")

    # If a single remaining message is extremely large, truncate its content for prompt safety.
    if history and len(history) == 1 and len(history[0].get("content") or "") > char_limit:
        history[0] = {
            **history[0],
            "content": (history[0].get("content") or "")[:char_limit] + "\n...[truncated for context]",
        }

    return history


def build_contextual_retrieval_query(
    question: str,
    chat_history: list[dict[str, str]],
    *,
    max_context_chars: int = 1800,
) -> str:
    """Include the immediately relevant exchange when a question refers back to it."""
    words = set(re.findall(r"\b[\w'-]+\b", (question or "").lower()))
    if not chat_history or not words.intersection(_FOLLOW_UP_MARKERS):
        return question

    previous_user = next(
        (item.get("content", "") for item in reversed(chat_history) if item.get("role") == "user"),
        "",
    )
    previous_assistant = next(
        (item.get("content", "") for item in reversed(chat_history) if item.get("role") == "assistant"),
        "",
    )
    context = "\n".join(
        part
        for part in (
            f"Previous question: {previous_user}" if previous_user else "",
            f"Previous answer: {previous_assistant}" if previous_assistant else "",
        )
        if part
    )
    if len(context) > max_context_chars:
        context = context[:max_context_chars]
    return f"{context}\nFollow-up question: {question}" if context else question


def get_session_messages(db: Session, session_id: uuid.UUID) -> list[ChatMessage]:
    stmt = (
        select(ChatMessage)
        .where(ChatMessage.session_id == session_id)
        .order_by(ChatMessage.created_at.asc(), ChatMessage.id.asc())
    )
    return list(db.scalars(stmt).all())
