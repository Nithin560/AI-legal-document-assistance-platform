from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, description="User message or legal research query.")
    session_id: UUID | None = Field(default=None, description="Existing session ID to continue.")
    mode: str = Field(default="research", description="Conversation mode, e.g. research or documents.")


class SourceChunk(BaseModel):
    content: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    score: float | None = None


class ChatResponse(BaseModel):
    session_id: UUID
    mode: str
    answer: str
    sources: list[SourceChunk] = Field(default_factory=list)


class MessageOut(BaseModel):
    id: int
    session_id: UUID
    role: str
    content: str
    mode: str
    created_at: datetime

    class Config:
        from_attributes = True


class SessionMessagesResponse(BaseModel):
    session_id: UUID
    messages: list[MessageOut]


class SessionSummary(BaseModel):
    id: UUID
    title: str | None = None
    mode: str
    updated_at: datetime
    document_id: UUID | None = None
    document_filename: str | None = None
    document_file_size: int | None = None


class SessionListResponse(BaseModel):
    sessions: list[SessionSummary]
