import asyncio
import logging
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.config import get_settings
from app.core.llm import get_chat_model, get_fallback_chat_model
from app.graph.state import GraphState
from app.rag.precedent import format_ranked_precedent_context, ranked_precedents_to_sources, retrieve_ranked_precedents
from app.rag.retriever import format_retrieved_context, retrieve_documents
from app.services.kanoon_service import (
    KanoonAPIError,
    search_precedents,
)
from app.services.memory_service import build_contextual_retrieval_query

logger = logging.getLogger(__name__)


def _is_gemini_transient_error(error: Exception) -> bool:
    return getattr(error, "code", None) in {503, 504} or str(getattr(error, "status", "")).upper() in {
        "UNAVAILABLE",
        "DEADLINE_EXCEEDED",
    }


async def _invoke_with_fallback(llm, messages):
    try:
        return await llm.ainvoke(messages)
    except Exception as exc:
        settings = get_settings()
        fallback_model = settings.gemini_fallback_model.strip()
        if (
            not _is_gemini_transient_error(exc)
            or not fallback_model
            or fallback_model == settings.gemini_model
        ):
            raise

        logger.warning(
            "Gemini model %s is overloaded; retrying with fallback model %s.",
            settings.gemini_model,
            fallback_model,
        )
        return await get_fallback_chat_model().ainvoke(messages)


async def retrieve_node(state: GraphState) -> dict[str, Any]:
    """Retrieve context for the current question asynchronously.

    - research mode: fetch precedents from the Indian Kanoon API (async HTTP I/O).
    - documents mode: retrieve relevant chunks from PostgreSQL full-text search.
    """
    question = (state.get("question") or "").strip()
    retrieval_query = build_contextual_retrieval_query(question, state.get("chat_history", []))
    document_id = state.get("document_id")
    mode = (state.get("mode") or "research").strip().lower()
    settings = get_settings()

    if not question:
        return {"retrieved_docs": [], "context": "", "sources": [], "error": "empty_question"}

    try:
        if mode == "documents":
            k = max(1, int(settings.document_retrieval_k))
            # Database retrieval is synchronous; run it off the event loop.
            results = await asyncio.to_thread(
                retrieve_documents,
                retrieval_query,
                k=k,
                document_id=document_id,
            )
            sources = []
            for doc, score in results:
                meta = dict(doc.metadata or {})
                meta.setdefault("source", "uploaded_document")
                sources.append({"content": doc.page_content, "metadata": meta, "score": score})
            context = format_retrieved_context(results)
            if document_id and not context:
                context = "No relevant passages were retrieved from the selected document for this question."
            return {"retrieved_docs": results, "context": context, "sources": sources}

        # Precedent legal search mode: communicate with Indian Kanoon API asynchronously.
        kanoon_result = await search_precedents(
            retrieval_query,
            max_results=settings.ikanoon_candidate_limit,
        )
        ranked_cases = await asyncio.to_thread(
            retrieve_ranked_precedents,
            retrieval_query,
            kanoon_result.get("results") or [],
            top_k=max(1, int(settings.ikanoon_max_results)),
        )
        return {
            "retrieved_docs": ranked_cases,
            "kanoon_result": kanoon_result,
            "context": format_ranked_precedent_context(ranked_cases),
            "sources": ranked_precedents_to_sources(ranked_cases),
        }
    except KanoonAPIError as exc:
        return {
            "retrieved_docs": [],
            "context": "",
            "sources": [],
            "error": str(exc),
        }
    except Exception as exc:
        return {
            "retrieved_docs": [],
            "context": "",
            "sources": [],
            "error": f"retrieval_error: {exc}",
        }


def _history_to_messages(chat_history: list[dict[str, str]]) -> list:
    settings = get_settings()
    messages = []
    # History is expected to be pre-trimmed by the service layer (context management).
    for item in chat_history[-max(1, int(settings.chat_history_max_messages)) :]:
        role = (item.get("role") or "").lower()
        content = item.get("content") or ""
        if not content:
            continue
        if role == "user":
            messages.append(HumanMessage(content=content))
        elif role == "assistant":
            messages.append(AIMessage(content=content))
    return messages


async def generate_node(state: GraphState) -> dict[str, Any]:
    """Generate an answer with Gemini asynchronously using retrieved context and conversation memory."""
    question = state.get("question", "")
    mode = (state.get("mode") or "research").strip().lower()
    context = state.get("context", "")
    chat_history = state.get("chat_history", [])
    document_id = state.get("document_id")
    error = state.get("error")

    if mode == "research" and error:
        return {
            "answer": (
                "I couldn't retrieve precedents from the Indian Kanoon API. "
                f"{error} Please try again shortly or refine your query."
            )
        }

    if mode == "documents":
        system_prompt = (
            "You are LexFab, a legal document question-answering assistant. "
            "Use relevant conversation history to understand follow-up questions, references, and the user's intent. "
            "Use the excerpts retrieved from the currently selected document as the primary evidence for factual claims; "
            "conversation history provides continuity, not independent evidence. "
            "If a follow-up refers to information not present in the current document excerpts, explain that limitation. "
            "Respond in a formal, professional tone. "
            "When the answer covers multiple points, present them clearly one by one in numbered format. "
            "Cite page numbers/source details when available, and state explicitly when the document does not contain enough information. "
            "Do not invent facts, clauses, or citations."
        )
        context_label = "Document excerpts (retrieved via RAG from the uploaded document)"
    else:
        system_prompt = (
            "You are LexFab, a legal research assistant for Indian precedent search. "
            "Use only the retrieved judgment passages as evidence for case-specific factual and legal claims. "
            "Do not infer a judgment's holding, legal applicability, or binding status when the passages do not establish it. "
            "Distinguish source-supported findings from your relevance analysis, and label relevance as an assessment. "
            "Never repeat HTTP status codes or transport error numbers in the answer. Describe provider limitations plainly, such as unavailable full judgments or snippet-only evidence. "
            "Respond in a formal, professional legal tone. "
            "Present the analysis in a clear structured format. "
            "Use 'Precedent List' and 'Conclusion' as plain-text section headings without Markdown hash symbols. "
            "Label each precedent as Case 1, Case 2, and so on, without square brackets. "
            "For each relevant distinct precedent, provide: case title; court and date; citation or case ID; "
            "source-supported relevant facts and issue/holding when available; why it may relate to the query; "
            "a supporting retrieved passage; and the source URL. State when metadata or full judgment text is unavailable. "
            "Do not present search snippets as if they were full judgments. "
            "After the precedent list, provide a detailed, well-grounded formal Conclusion that is directly tied to the user's exact query. "
            "Briefly identify the legal issue, synthesize the strongest relevant support across the precedents, distinguish supporting findings from relevance assessments, "
            "and explain which limits or gaps prevent a more definitive conclusion. Do not merely repeat the case summaries or describe cases as tangential unless you explain why. "
            "Make the Conclusion a complete, focused paragraph of about 120-180 words. Keep case summaries concise when necessary so the Conclusion is not omitted or cut off, and finish with a complete sentence. "
            "Return fewer than five cases if fewer sufficiently relevant judgment passages were retrieved. "
            "If retrieved results are limited, unavailable, or conflict, explain the limitation formally. "
            "Do not fabricate case law, facts, or citations."
        )
        context_label = "Precedents retrieved from Indian Kanoon API"

    context_block = context.strip() if isinstance(context, str) and context.strip() else "No retrieved context available."
    if error and mode == "research":
        context_block = f"Retrieval notice: {error}\n\n{context_block}"
    if document_id:
        context_block = f"Target document_id: {document_id}\n\n{context_block}"

    user_prompt = (
        f"{context_label}:\n{context_block}\n\n"
        f"User query/question:\n{question}\n\n"
        "Provide a formal, grounded answer. Present precedents or key points one by one in numbered format. "
        "When using retrieved sources, mention relevant identifiers, page numbers, or links."
    )

    try:
        llm = get_chat_model()
    except Exception as exc:
        fallback = (
            "The backend workflow is configured, but the Gemini LLM is not available. "
            f"Details: {exc}"
        )
        if context and "No retrieved context available" not in context_block:
            fallback += "\n\nRetrieved context is available below:\n\n" + context_block
        elif mode == "research" and error:
            fallback += f"\n\nPrecedent retrieval issue: {error}"
        return {"answer": fallback}

    messages = [
        SystemMessage(content=system_prompt),
        *_history_to_messages(chat_history),
        HumanMessage(content=user_prompt),
    ]

    try:
        response = await _invoke_with_fallback(llm, messages)
        content = response.content if hasattr(response, "content") else str(response)
        if isinstance(content, list):
            text_parts = []
            for part in content:
                if isinstance(part, str):
                    text_parts.append(part)
                elif isinstance(part, dict) and "text" in part:
                    text_parts.append(str(part["text"]))
                else:
                    text_parts.append(str(part))
            content = "\n".join(text_parts).strip()
        return {"answer": str(content).strip() or "No answer was generated."}
    except Exception as exc:
        logger.exception("Gemini answer generation failed")
        if _is_gemini_transient_error(exc):
            return {
                "answer": (
                    "Gemini is temporarily unavailable or taking longer than expected. "
                    "Please wait a moment and try your question again."
                )
            }
        if mode == "research" and context and "No retrieved context available" not in context_block:
            return {
                "answer": context_block
            }
        return {
            "answer": (
                "The request reached the LangGraph workflow, but generation failed. "
                f"Details: {exc}"
            )
        }
