from typing import Any, TypedDict

from langchain_core.documents import Document


class GraphState(TypedDict, total=False):
    question: str
    mode: str
    session_id: str | None
    document_id: str | None
    chat_history: list[dict[str, str]]
    retrieved_docs: list[tuple[Document, float | None]]
    kanoon_result: dict[str, Any]
    context: str
    answer: str
    sources: list[dict[str, Any]]
    error: str | None
