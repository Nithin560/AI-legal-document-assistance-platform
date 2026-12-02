import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.api.workspace import get_workspace_id
from app.db.models import ChatSession, Document
from app.db.session import get_db
from app.schemas.chat import ChatResponse
from app.schemas.documents import (
    DocumentChatRequest,
    DocumentChatResponse,
    DocumentListResponse,
    DocumentUploadResponse,
)
from app.services.document_service import chat_with_document, list_documents, upload_and_ingest_document

router = APIRouter(prefix="/documents", tags=["documents"])


@router.post("/upload", response_model=DocumentUploadResponse)
async def upload_document(
    file: UploadFile = File(...),
    session_id: str | None = Form(default=None),
    workspace_id: str = Depends(get_workspace_id),
    db: Session = Depends(get_db),
):
    parsed_session_id: uuid.UUID | None = None
    if session_id:
        try:
            parsed_session_id = uuid.UUID(session_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid session_id.") from exc

        session = db.get(ChatSession, parsed_session_id)
        if (
            session is None
            or session.workspace_id != workspace_id
            or session.mode != "documents"
            or db.query(Document.id).filter(Document.session_id == parsed_session_id).first()
        ):
            raise HTTPException(status_code=404, detail="Document conversation not found.")

    document = await upload_and_ingest_document(
        db,
        file=file,
        workspace_id=workspace_id,
        session_id=parsed_session_id,
    )
    return {
        "document": document,
        "message": f"Document uploaded and indexed in PostgreSQL ({document.chunk_count} chunks).",
    }


@router.get("", response_model=DocumentListResponse)
def get_documents(
    workspace_id: str = Depends(get_workspace_id),
    db: Session = Depends(get_db),
):
    return {"documents": list_documents(db, workspace_id=workspace_id)}

@router.post("/chat", response_model=DocumentChatResponse)
async def document_chat(
    payload: DocumentChatRequest,
    workspace_id: str = Depends(get_workspace_id),
    db: Session = Depends(get_db),
):
    try:
        result: ChatResponse = await chat_with_document(
            db,
            document_id=payload.document_id,
            message=payload.message,
            workspace_id=workspace_id,
            session_id=payload.session_id,
        )
    except HTTPException:
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to process document chat request: {exc}") from exc

    return {
        "session_id": result.session_id,
        "mode": result.mode,
        "answer": result.answer,
        "sources": result.sources,
        "document_id": payload.document_id,
    }
