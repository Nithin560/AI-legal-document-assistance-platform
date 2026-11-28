import hashlib
import uuid
from pathlib import Path

from langchain_community.document_loaders import PyPDFLoader
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.core.vectorstore import get_vectorstore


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
    """Load a PDF, split it into chunks, and store embeddings in ChromaDB."""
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

    vectorstore = get_vectorstore(collection_name=collection_name)
    ids = [f"{document_id}:{i}" for i in range(len(enriched))]
    vectorstore.add_documents(enriched, ids=ids)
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
    """Chunk and index text using the same vector store and splitter as uploaded PDFs."""
    normalized_text = text.strip()
    if not normalized_text:
        return 0

    content_hash = hashlib.sha256(normalized_text.encode("utf-8")).hexdigest()
    vectorstore = get_vectorstore(collection_name=collection_name)
    existing = vectorstore.get(where={"document_id": document_id})
    existing_ids = existing.get("ids") or []
    existing_metadata = existing.get("metadatas") or []
    if existing_ids and len(existing_metadata) == len(existing_ids) and all(
        item and item.get("content_hash") == content_hash for item in existing_metadata
    ):
        return len(existing_ids)
    if existing_ids:
        vectorstore.delete(ids=existing_ids)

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

    vectorstore.add_documents(
        chunks,
        ids=[f"{document_id}:{index}" for index in range(len(chunks))],
    )
    return len(chunks)
