from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.chat import ChatResponse


class DocumentOut(BaseModel):
    id: UUID
    filename: str
    content_type: str | None = None
    file_size: int | None = None
    chunk_count: int
    session_id: UUID | None = None
    created_at: datetime

    class Config:
        from_attributes = True


class DocumentUploadResponse(BaseModel):
    document: DocumentOut
    message: str


class DocumentListResponse(BaseModel):
    documents: list[DocumentOut]


class DocumentChatRequest(BaseModel):
    document_id: UUID
    message: str = Field(..., min_length=1)
    session_id: UUID | None = None


class DocumentChatResponse(ChatResponse):
    document_id: UUID
