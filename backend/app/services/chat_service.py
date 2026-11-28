import json
import uuid

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.graph.workflow import run_chat_workflow
from app.schemas.chat import ChatResponse, SourceChunk
from app.services.memory_service import add_message, get_managed_chat_history, get_or_create_session


async def handle_chat(
    db: Session,
    *,
    message: str,
    mode: str = "research",
    workspace_id: str,
    session_id: uuid.UUID | None = None,
    document_id: uuid.UUID | None = None,
    session_title: str | None = None,
) -> ChatResponse:
    """Handle a chat turn with persistent conversation memory and context management.

    - Persists user/assistant messages in PostgreSQL (conversation memory).
    - Loads a bounded recent history window for the LLM (context management).
    - Routes retrieval/orchestration through LangGraph asynchronously:
      - research: Indian Kanoon API precedent search (async HTTP I/O)
      - documents: RAG over uploaded document chunks in ChromaDB (retrieval offloaded to thread)
    """
    normalized_mode = (mode or "research").strip().lower()
    session = get_or_create_session(
        db,
        session_id=session_id,
        mode=normalized_mode,
        workspace_id=workspace_id,
        title=session_title,
    )

    add_message(db, session_id=session.id, role="user", content=message, mode=normalized_mode)

    # Exclude the just-persisted user message from history; the current query is passed separately.
    history_for_graph = get_managed_chat_history(db, session.id, exclude_last=True)

    result = await run_chat_workflow(
        question=message,
        mode=normalized_mode,
        session_id=str(session.id),
        document_id=str(document_id) if document_id else None,
        chat_history=history_for_graph,
    )

    answer = result.get("answer") or "No answer was generated."
    raw_sources = result.get("sources") or []
    sources = [SourceChunk(**item) for item in raw_sources if isinstance(item, dict)]

    context_payload = {
        "sources": [s.model_dump() for s in sources],
        "history_messages_used": len(history_for_graph),
    }
    if document_id:
        context_payload["document_id"] = str(document_id)
    if result.get("error"):
        context_payload["retrieval_notice"] = result.get("error")

    add_message(
        db,
        session_id=session.id,
        role="assistant",
        content=answer,
        mode=normalized_mode,
        context_json=json.dumps(context_payload, ensure_ascii=False),
    )

    if not session.title:
        session.title = (message[:80] + "…") if len(message) > 80 else message

    session.updated_at = func.now()
    db.commit()
    db.refresh(session)

    return ChatResponse(session_id=session.id, mode=normalized_mode, answer=answer, sources=sources)
