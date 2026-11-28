from typing import Any

from app.config import get_settings
from app.rag.ingestion import ingest_text_document
from app.rag.retriever import retrieve_documents


def retrieve_ranked_precedents(
    query: str,
    candidates: list[dict[str, Any]],
    *,
    top_k: int = 5,
) -> list[dict[str, Any]]:
    """Index candidate judgment text and rank distinct cases by their best passage."""
    settings = get_settings()
    ranked: list[dict[str, Any]] = []
    seen_case_ids: set[str] = set()

    for candidate_index, candidate in enumerate(candidates):
        case_id = str(candidate.get("tid") or "").strip()
        if not case_id or case_id in seen_case_ids:
            continue
        seen_case_ids.add(case_id)

        full_text = str(candidate.get("judgment_text") or "").strip()
        snippet = str(candidate.get("headline") or "").strip()
        evidence = full_text or snippet
        if not evidence:
            continue

        document_id = f"ikanoon-{case_id}"
        metadata = {
            "source": "indiankanoon",
            "case_id": case_id,
            "title": str(candidate.get("title") or "Title unavailable"),
            "court": str(candidate.get("docsource") or ""),
            "date": str(candidate.get("publishdate") or ""),
            "citation": str(candidate.get("citation") or ""),
            "url": str(candidate.get("url") or ""),
            "retrieval_level": "full_judgment" if full_text else "search_snippet_only",
        }
        ingest_text_document(
            evidence,
            document_id=document_id,
            metadata=metadata,
            collection_name=settings.chroma_collection_name,
        )

        passages = retrieve_documents(
            query,
            k=1,
            document_id=document_id,
            collection_name=settings.chroma_collection_name,
        )
        if not passages:
            continue

        passage, score = passages[0]
        ranked.append(
            {
                **candidate,
                "document_id": document_id,
                "passage": passage.page_content,
                "score": score,
                "candidate_index": candidate_index,
                "retrieval_level": metadata["retrieval_level"],
            }
        )

    ranked.sort(
        key=lambda item: (
            item["score"] is None,
            item["score"] if item["score"] is not None else item["candidate_index"],
            item["candidate_index"],
        )
    )
    return ranked[: max(0, top_k)]


def format_ranked_precedent_context(cases: list[dict[str, Any]]) -> str:
    if not cases:
        return "No relevant judgment passages could be retrieved from the available search results."

    sections = []
    for index, case in enumerate(cases, start=1):
        source_kind = (
            "Full judgment text retrieved and indexed"
            if case.get("retrieval_level") == "full_judgment"
            else "Search-result snippet only; full judgment text was unavailable"
        )
        lines = [
            f"Case {index}",
            f"Title: {case.get('title') or 'Unavailable'}",
            f"Court/Source: {case.get('docsource') or 'Unavailable'}",
            f"Date: {case.get('publishdate') or 'Unavailable'}",
            f"Citation: {case.get('citation') or 'Unavailable'}",
            f"Doc ID: {case.get('tid') or 'Unavailable'}",
            f"URL: {case.get('url') or 'Unavailable'}",
            f"Evidence available: {source_kind}",
            f"Supporting retrieved passage:\n{case.get('passage') or ''}",
        ]
        if case.get("retrieval_note"):
            lines.append(f"Retrieval note: {case['retrieval_note']}")
        sections.append("\n".join(lines))
    return "\n\n".join(sections)


def ranked_precedents_to_sources(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    sources = []
    for case in cases:
        sources.append(
            {
                "content": case["passage"],
                "metadata": {
                    "source": "indiankanoon",
                    "provider": "Indian Kanoon API",
                    "tid": case.get("tid"),
                    "doc_id": case.get("tid"),
                    "title": case.get("title"),
                    "docsource": case.get("docsource"),
                    "publishdate": case.get("publishdate"),
                    "citation": case.get("citation"),
                    "url": case.get("url"),
                    "retrieval_level": case.get("retrieval_level"),
                },
                "score": case.get("score"),
            }
        )
    return sources
