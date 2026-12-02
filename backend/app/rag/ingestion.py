import hashlib
import uuid
from pathlib import Path

from langchain_community.document_loaders import PyPDFLoader
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.config import get_settings
from app.rag.search_store import index_documents


def _split_documents(
    documents: list[Document],
    *,
    chunk_size: int,
    chunk_overlap: int,
) -> list[Document]:
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=["\n\n", "\n", ". ", " ", ""],
    )
    return splitter.split_documents(documents)


def ingest_pdf(
    file_path: str | Path,
    *,
    document_id: uuid.UUID | str,
    filename: str,
    collection_name: str | None = None,
    chunk_size: int = 1000,
    chunk_overlap: int = 150,
) -> int:
    """Load a PDF, split it into chunks, and store them for PostgreSQL search."""
    path = Path(file_path)
    loader = PyPDFLoader(str(path))
    pages = loader.load()
    chunks = _split_documents(pages, chunk_size=chunk_size, chunk_overlap=chunk_overlap)

    enriched: list[Document] = []
    for index, chunk in enumerate(chunks):
        metadata = dict(chunk.metadata or {})
        page_index = metadata.get("page")
        try:
            page_number = int(page_index) + 1 if page_index is not None else metadata.get("page_number")
        except (TypeError, ValueError):
            page_number = metadata.get("page_number")
        metadata.update(
            {
                "document_id": str(document_id),
                "filename": filename,
                "source": str(path),
                "chunk_index": index,
                "page_index": page_index,
                "page": page_number,
            }
        )
        enriched.append(Document(page_content=chunk.page_content, metadata=metadata))

    if not enriched:
        return 0

    ids = [f"{document_id}:{i}" for i in range(len(enriched))]
    index_documents(
        enriched,
        ids=ids,
        collection_name=collection_name or get_settings().document_index_name,
    )
    return len(enriched)


def ingest_text_document(
    text: str,
    *,
    document_id: str,
    metadata: dict[str, str],
    collection_name: str | None = None,
    chunk_size: int = 1000,
    chunk_overlap: int = 150,
) -> int:
    """Chunk and index text using the same PostgreSQL search index as uploaded PDFs."""
    normalized_text = text.strip()
    if not normalized_text:
        return 0

    content_hash = hashlib.sha256(normalized_text.encode("utf-8")).hexdigest()
    source_metadata = {
        key: str(value)
        for key, value in metadata.items()
        if value is not None
    }
    source_metadata.update({"document_id": document_id, "content_hash": content_hash})
    chunks = _split_documents(
        [Document(page_content=normalized_text, metadata=source_metadata)],
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
    )
    if not chunks:
        return 0

    for index, chunk in enumerate(chunks):
        chunk.metadata.update({"document_id": document_id, "chunk_index": index})

    index_documents(
        chunks,
        ids=[f"{document_id}:{index}" for index in range(len(chunks))],
        collection_name=collection_name or get_settings().document_index_name,
    )
    return len(chunks)
