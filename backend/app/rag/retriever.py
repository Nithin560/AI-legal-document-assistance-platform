from typing import Any

from langchain_core.documents import Document

from app.core.vectorstore import get_vectorstore


def retrieve_documents(
    query: str,
    *,
    k: int = 4,
    document_id: str | None = None,
    document_ids: list[str] | None = None,
    collection_name: str | None = None,
) -> list[tuple[Document, float | None]]:
    """Retrieve relevant chunks from ChromaDB with optional document filtering."""
    vectorstore = get_vectorstore(collection_name=collection_name)
    search_filter: dict[str, Any] | None = None
    if document_id:
        search_filter = {"document_id": document_id}
    elif document_ids:
        normalized_ids = list(dict.fromkeys(document_ids))
        search_filter = (
            {"document_id": normalized_ids[0]}
            if len(normalized_ids) == 1
            else {"document_id": {"$in": normalized_ids}}
        )

    # Prefer similarity_search_with_score when available.
    try:
        if search_filter is not None:
            return vectorstore.similarity_search_with_score(query, k=k, filter=search_filter)
        return vectorstore.similarity_search_with_score(query, k=k)
    except TypeError:
        # Older interfaces may not accept filter or score variants consistently.
        if hasattr(vectorstore, "similarity_search"):
            docs = vectorstore.similarity_search(query, k=k, filter=search_filter) if search_filter else vectorstore.similarity_search(query, k=k)
            return [(doc, None) for doc in docs]
        raise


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
