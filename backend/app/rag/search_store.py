import re

from langchain_core.documents import Document
from sqlalchemy import case, delete, desc, func, or_, select

from app.db.models import SearchChunk
from app.db.session import SessionLocal


def _query_terms(query: str) -> list[str]:
    terms = (term.lower() for term in re.findall(r"[A-Za-z0-9_]+", query) if len(term) > 1)
    return list(dict.fromkeys(terms))


def index_documents(
    documents: list[Document],
    *,
    ids: list[str],
    collection_name: str,
) -> None:
    if len(documents) != len(ids):
        raise ValueError("Each indexed document must have exactly one ID.")
    if not documents:
        return

    document_id = str((documents[0].metadata or {}).get("document_id") or "")
    if not document_id:
        raise ValueError("Indexed documents must include a document_id in their metadata.")
    content_hash = (documents[0].metadata or {}).get("content_hash")

    with SessionLocal() as db:
        existing = list(
            db.scalars(
                select(SearchChunk).where(
                    SearchChunk.collection_name == collection_name,
                    SearchChunk.document_id == document_id,
                )
            ).all()
        )
        if content_hash and existing and all(chunk.content_hash == content_hash for chunk in existing):
            return

        db.execute(
            delete(SearchChunk).where(
                SearchChunk.collection_name == collection_name,
                SearchChunk.document_id == document_id,
            )
        )
        db.add_all(
            [
                SearchChunk(
                    id=chunk_id,
                    collection_name=collection_name,
                    document_id=document_id,
                    content=doc.page_content,
                    document_metadata=dict(doc.metadata or {}),
                    content_hash=content_hash,
                )
                for doc, chunk_id in zip(documents, ids)
            ]
        )
        db.commit()


def search_documents(
    query: str,
    *,
    k: int,
    document_ids: list[str] | None,
    collection_name: str,
) -> list[tuple[Document, float]]:
    terms = _query_terms(query)
    if not terms:
        return []

    with SessionLocal() as db:
        filters = [SearchChunk.collection_name == collection_name]
        if document_ids:
            filters.append(SearchChunk.document_id.in_(document_ids))

        if db.bind and db.bind.dialect.name == "postgresql":
            search_vector = func.to_tsvector("simple", SearchChunk.content)
            search_query = func.to_tsquery("simple", " | ".join(terms))
            score = func.ts_rank_cd(search_vector, search_query)
            statement = (
                select(SearchChunk, score.label("score"))
                .where(*filters, search_vector.op("@@")(search_query))
                .order_by(desc("score"))
                .limit(max(1, k))
            )
            rows = db.execute(statement).all()
            return [
                (
                    Document(page_content=chunk.content, metadata=chunk.document_metadata or {}),
                    float(rank),
                )
                for chunk, rank in rows
            ]

        match_conditions = [
            func.lower(SearchChunk.content).like(f"%{term}%")
            for term in terms
        ]
        score = sum(
            (
                case((condition, 1), else_=0)
                for condition in match_conditions
            ),
            start=0,
        )
        statement = (
            select(SearchChunk, score.label("score"))
            .where(*filters, or_(*match_conditions))
            .order_by(desc("score"))
            .limit(max(1, k))
        )
        rows = db.execute(statement).all()
        return [
            (
                Document(page_content=chunk.content, metadata=chunk.document_metadata or {}),
                float(rank),
            )
            for chunk, rank in rows
        ]
