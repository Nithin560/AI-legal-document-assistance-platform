from langchain_core.documents import Document

from app.config import get_settings
from app.rag.search_store import search_documents


def retrieve_documents(
    query: str,
    *,
    k: int = 4,
    document_id: str | None = None,
    document_ids: list[str] | None = None,
    collection_name: str | None = None,
) -> list[tuple[Document, float | None]]:
    """Retrieve matching chunks from PostgreSQL full-text search."""
    normalized_ids = list(dict.fromkeys(document_ids or []))
    if document_id:
        normalized_ids = [document_id]
    return search_documents(
        query,
        k=k,
        document_ids=normalized_ids or None,
        collection_name=collection_name or get_settings().document_index_name,
    )


def format_retrieved_context(results: list[tuple[Document, float | None]]) -> str:
    if not results:
        return ""
    parts: list[str] = []
    for i, (doc, score) in enumerate(results, start=1):
        meta = doc.metadata or {}
        label_bits = []
        if meta.get("filename"):
            label_bits.append(f"file={meta['filename']}")
        if meta.get("page") is not None:
            label_bits.append(f"page={meta['page']}")
        if meta.get("document_id"):
            label_bits.append(f"document_id={meta['document_id']}")
        if score is not None:
            label_bits.append(f"score={score:.4f}")
        header = f"[Source {i}{' | ' + ', '.join(label_bits) if label_bits else ''}]"
        parts.append(f"{header}\n{doc.page_content}")
    return "\n\n".join(parts)
