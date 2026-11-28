import uuid

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.db.models import ChatSession, Document, WorkspaceBootstrap
from app.db.session import get_db
from app.api.workspace import get_workspace_id
from app.schemas.chat import ChatRequest, ChatResponse, SessionListResponse, SessionMessagesResponse
from app.services.chat_service import handle_chat
from app.services.memory_service import get_session_messages

router = APIRouter(tags=["chat"])


@router.get("/workspaces/local")
def get_local_workspace(db: Session = Depends(get_db)) -> dict[str, str]:
    """Return one persistent workspace shared by browsers using this local instance."""
    claim = db.scalar(
        select(WorkspaceBootstrap)
        .where(WorkspaceBootstrap.id == 1)
        .with_for_update()
    )
    if claim is None:
        claim = WorkspaceBootstrap(id=1)
        db.add(claim)
        db.flush()

    if claim.workspace_id is None:
        claim.workspace_id = str(uuid.uuid4())

    workspace_id = claim.workspace_id
    db.execute(
        update(ChatSession)
        .where(ChatSession.workspace_id != workspace_id)
        .values(workspace_id=workspace_id)
    )
    db.execute(
        update(Document)
        .where(Document.workspace_id != workspace_id)
        .values(workspace_id=workspace_id)
    )
    db.commit()
    return {"workspace_id": workspace_id}


@router.post("/workspaces/claim-legacy")
def claim_legacy_workspace(
    workspace_id: str = Depends(get_workspace_id),
    db: Session = Depends(get_db),
):
    claim = db.scalar(
        select(WorkspaceBootstrap)
        .where(WorkspaceBootstrap.id == 1)
        .with_for_update()
    )
    if claim is None:
        claim = WorkspaceBootstrap(id=1)
        db.add(claim)
        db.flush()

    if claim.workspace_id is None:
        db.execute(
            update(ChatSession)
            .where(ChatSession.workspace_id == "legacy")
            .values(workspace_id=workspace_id)
        )
        db.execute(
            update(Document)
            .where(Document.workspace_id == "legacy")
            .values(workspace_id=workspace_id)
        )
        claim.workspace_id = workspace_id
        db.commit()
        return {"claimed": True}

    return {"claimed": claim.workspace_id == workspace_id}


@router.get("/sessions", response_model=SessionListResponse)
def list_sessions(
    workspace_id: str = Depends(get_workspace_id),
    db: Session = Depends(get_db),
):
    sessions = list(
        db.scalars(
            select(ChatSession)
            .where(ChatSession.workspace_id == workspace_id)
            .order_by(ChatSession.updated_at.desc())
            .limit(50)
        ).all()
    )
    if not sessions:
        return {"sessions": []}

    documents = db.scalars(
        select(Document)
        .where(
            Document.workspace_id == workspace_id,
            Document.session_id.in_([session.id for session in sessions]),
        )
        .order_by(Document.created_at.desc())
    ).all()
    documents_by_session = {}
    for document in documents:
        if document.session_id is not None:
            documents_by_session.setdefault(document.session_id, document)

    session_summaries = []
    for session in sessions:
        document = documents_by_session.get(session.id)
        session_summaries.append(
            {
                "id": session.id,
                "title": session.title,
                "mode": session.mode,
                "updated_at": session.updated_at,
                "document_id": document.id if document else None,
                "document_filename": document.filename if document else None,
                "document_file_size": document.file_size if document else None,
            }
        )
    return {"sessions": session_summaries}


@router.post("/research/chat", response_model=ChatResponse)
async def research_chat(
    payload: ChatRequest,
    workspace_id: str = Depends(get_workspace_id),
    db: Session = Depends(get_db),
):
    """Precedent legal search mode.

    Asynchronously retrieves precedents from the Indian Kanoon API for the user query and sends the
    query plus retrieved data to Gemini via the LangGraph workflow to generate a response.
    Conversation history is persisted in PostgreSQL for session continuity.
    """
    try:
        return await handle_chat(
            db,
            message=payload.message,
            mode="research",
            workspace_id=workspace_id,
            session_id=payload.session_id,
        )
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to process precedent search request: {exc}") from exc


@router.get("/sessions/{session_id}/messages", response_model=SessionMessagesResponse)
def list_session_messages(
    session_id: str,
    workspace_id: str = Depends(get_workspace_id),
    db: Session = Depends(get_db),
):
    try:
        import uuid as _uuid

        parsed_id = _uuid.UUID(session_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid session_id.") from exc

    session = db.get(ChatSession, parsed_id)
    if session is None or session.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Session not found.")

    messages = get_session_messages(db, parsed_id)
    return {"session_id": parsed_id, "messages": messages}


@router.delete("/sessions/{session_id}", status_code=204)
def delete_session(
    session_id: str,
    workspace_id: str = Depends(get_workspace_id),
    db: Session = Depends(get_db),
):
    try:
        import uuid as _uuid

        parsed_id = _uuid.UUID(session_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid session_id.") from exc

    session = db.get(ChatSession, parsed_id)
    if session is None or session.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Session not found.")

    db.delete(session)
    db.commit()
    return Response(status_code=204)
