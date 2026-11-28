import asyncio
import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import Document
from app.rag.ingestion import ingest_pdf
from app.schemas.chat import ChatResponse
from app.services.chat_service import handle_chat


def _safe_filename(filename: str) -> str:
    name = Path(filename or "document.pdf").name
    return "".join(ch if ch.isalnum() or ch in {"-", "_", "."} else "_" for ch in name) or "document.pdf"


def save_upload(file: UploadFile, destination_dir: Path) -> tuple[Path, int]:
    destination_dir.mkdir(parents=True, exist_ok=True)
    safe_name = _safe_filename(file.filename or "document.pdf")
    unique_name = f"{uuid.uuid4()}_{safe_name}"
    path = destination_dir / unique_name

    max_bytes = get_settings().max_upload_size_mb * 1024 * 1024
    size = 0
    with path.open("wb") as buffer:
        while True:
            chunk = file.file.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > max_bytes:
                buffer.close()
                path.unlink(missing_ok=True)
                raise HTTPException(status_code=413, detail="Uploaded file exceeds the configured size limit.")
            buffer.write(chunk)
    return path, size


async def upload_and_ingest_document(
    db: Session,
    *,
    file: UploadFile,
    workspace_id: str,
    session_id: uuid.UUID | None = None,
) -> Document:
    settings = get_settings()
    filename = file.filename or "document.pdf"
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")

    # File save and PDF ingestion (embedding + Chroma upsert) are blocking; offload to threads.
    stored_path, file_size = await asyncio.to_thread(save_upload, file, settings.upload_dir_path)
    document_id = uuid.uuid4()

    try:
        chunk_count = await asyncio.to_thread(
            ingest_pdf,
            stored_path,
            document_id=document_id,
            filename=filename,
            collection_name=settings.chroma_collection_name,
        )
    except Exception as exc:
        stored_path.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail=f"Failed to ingest document: {exc}") from exc

    document = Document(
        id=document_id,
        workspace_id=workspace_id,
        session_id=session_id,
        filename=filename,
        stored_path=str(stored_path),
        content_type=file.content_type or "application/pdf",
        file_size=file_size,
        chunk_count=chunk_count,
        collection_name=settings.chroma_collection_name,
    )
    db.add(document)
    db.commit()
    db.refresh(document)
    return document


def list_documents(db: Session, *, workspace_id: str) -> list[Document]:
    stmt = (
        select(Document)
        .where(Document.workspace_id == workspace_id)
        .order_by(Document.created_at.desc())
    )
    return list(db.scalars(stmt).all())


def get_document_or_404(db: Session, document_id: uuid.UUID, *, workspace_id: str) -> Document:
    document = db.get(Document, document_id)
    if document is None or document.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Document not found.")
    return document


async def chat_with_document(
    db: Session,
    *,
    document_id: uuid.UUID,
    message: str,
    workspace_id: str,
    session_id: uuid.UUID | None = None,
) -> ChatResponse:
    document = get_document_or_404(db, document_id, workspace_id=workspace_id)
    if session_id is not None and session_id != document.session_id:
        raise HTTPException(status_code=404, detail="Document conversation not found.")
    effective_session_id = document.session_id

    response = await handle_chat(
        db,
        message=message,
        mode="documents",
        workspace_id=workspace_id,
        session_id=effective_session_id,
        document_id=document.id,
        session_title=f"Document: {document.filename}",
    )

    # Persist the chat session on the document for conversation continuity when none was linked yet.
    if document.session_id is None:
        document.session_id = response.session_id
        db.add(document)
        db.commit()

    return response
