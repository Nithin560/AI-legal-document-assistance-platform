import asyncio
import html
import logging
import re
from html.parser import HTMLParser
from typing import Any

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)


class KanoonAPIError(Exception):
    """Raised when the Indian Kanoon API request fails or is misconfigured."""


class _JudgmentTextParser(HTMLParser):
    _BLOCK_TAGS = {"br", "div", "p", "li", "tr", "h1", "h2", "h3"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._ignored_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style"}:
            self._ignored_depth += 1
        elif not self._ignored_depth and tag in self._BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style"} and self._ignored_depth:
            self._ignored_depth -= 1
        elif not self._ignored_depth and tag in self._BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._ignored_depth:
            self.parts.append(data)


def _extract_judgment_text(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        return ""
    parser = _JudgmentTextParser()
    parser.feed(value)
    text = html.unescape("".join(parser.parts))
    paragraphs = [re.sub(r"\s+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in paragraphs if line)


def _clean_snippet(value: Any) -> str:
    if value is None:
        return ""
    text = str(value)
    # Kanoon search headlines often contain HTML emphasis tags.
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


async def search_precedents(query: str, *, pagenum: int = 0, max_results: int | None = None) -> dict[str, Any]:
    """Search Indian Kanoon for precedents asynchronously and return normalized results.

    Returns a dict with keys: query, pagenum, found, results, error (optional).
    Each result contains: tid, title, headline, docsource, url, and raw metadata.
    """
    settings = get_settings()
    token = (settings.ikanoon_api_token or "").strip()
    if not token:
        raise KanoonAPIError(
            "IKANOON_API_TOKEN is not configured. Set it in backend/.env to enable precedent legal search."
        )

    base_url = (settings.ikanoon_base_url or "https://api.indiankanoon.org").rstrip("/")
    limit = max_results or settings.ikanoon_max_results
    url = f"{base_url}/search/"
    headers = {
        "Authorization": f"Token {token}",
        "Accept": "application/json",
    }
    params = {
        "formInput": query,
        "pagenum": max(0, int(pagenum)),
    }

    try:
        async with httpx.AsyncClient(timeout=settings.ikanoon_timeout_seconds, follow_redirects=True) as client:
            response = await client.post(url, params=params, headers=headers)
            if response.status_code in {401, 403}:
                raise KanoonAPIError(
                    "Indian Kanoon API authentication failed. Verify IKANOON_API_TOKEN and API access."
                )
            if response.status_code == 429:
                raise KanoonAPIError("Indian Kanoon API rate limit exceeded. Please try again later.")
            if response.status_code >= 400:
                detail = response.text[:300].strip()
                raise KanoonAPIError(
                    f"Indian Kanoon API error (status {response.status_code}){': ' + detail if detail else ''}"
                )

            try:
                payload = response.json()
            except ValueError as exc:
                raise KanoonAPIError("Indian Kanoon API returned a non-JSON response.") from exc

            docs = payload.get("docs") or []
            normalized_results: list[dict[str, Any]] = []
            seen_ids: set[str] = set()
            for doc in docs[: max(1, int(limit))]:
                if not isinstance(doc, dict):
                    continue
                tid = doc.get("tid") or doc.get("docid") or doc.get("id")
                if tid is not None and str(tid) in seen_ids:
                    continue
                if tid is not None:
                    seen_ids.add(str(tid))
                title = _clean_snippet(doc.get("title") or doc.get("doc_title") or "Untitled")
                headline = _clean_snippet(doc.get("headline") or doc.get("snippet") or "")
                docsource = _clean_snippet(doc.get("docsource") or doc.get("source") or "")
                publishdate = _clean_snippet(doc.get("publishdate") or doc.get("date") or "")
                citation = _clean_snippet(doc.get("citation") or "")
                doc_url = f"https://indiankanoon.org/doc/{tid}/" if tid is not None else None

                normalized_results.append(
                    {
                        "tid": tid,
                        "title": title or "Untitled",
                        "headline": headline,
                        "docsource": docsource,
                        "publishdate": publishdate,
                        "citation": citation,
                        "url": doc_url,
                        "raw": doc,
                        "judgment_text": "",
                        "retrieval_status": "search_snippet_only",
                    }
                )

            semaphore = asyncio.Semaphore(3)

            async def fetch_judgment(item: dict[str, Any]) -> None:
                if item["tid"] is None:
                    logger.warning("Indian Kanoon search result has no document ID; full text cannot be fetched.")
                    return

                async with semaphore:
                    try:
                        document_response = await client.post(
                            f"{base_url}/doc/{item['tid']}/",
                            headers=headers,
                        )
                    except httpx.RequestError as exc:
                        item["retrieval_note"] = f"Full judgment request failed: {exc.__class__.__name__}."
                        logger.warning("Could not retrieve Indian Kanoon document %s: %s", item["tid"], exc)
                        return

                if document_response.status_code >= 400:
                    if document_response.status_code == 405:
                        item["retrieval_note"] = (
                            "The provider rejected full-document retrieval; using search snippets only."
                        )
                    elif document_response.status_code in {401, 403}:
                        item["retrieval_note"] = (
                            "Full-document access was not authorized; using search snippets only."
                        )
                    else:
                        item["retrieval_note"] = (
                            "The provider could not supply the full judgment; using search snippets only."
                        )
                    logger.warning(
                        "Indian Kanoon full-text request for document %s returned HTTP %s.",
                        item["tid"],
                        document_response.status_code,
                    )
                    return

                try:
                    document_payload = document_response.json()
                    document_html = (
                        document_payload.get("doc")
                        or document_payload.get("document")
                        or document_payload.get("text")
                        or ""
                    )
                    if not item["citation"]:
                        item["citation"] = _clean_snippet(document_payload.get("citation") or "")
                    if item["title"] == "Untitled":
                        item["title"] = _clean_snippet(document_payload.get("title") or "Untitled")
                except ValueError:
                    document_html = document_response.text

                judgment_text = _extract_judgment_text(document_html)
                if not judgment_text:
                    item["retrieval_note"] = "The API returned no extractable judgment text; using search snippet only."
                    logger.warning("Indian Kanoon document %s contained no extractable judgment text.", item["tid"])
                    return

                max_chars = max(1000, int(settings.ikanoon_max_document_chars))
                if len(judgment_text) > max_chars:
                    judgment_text = judgment_text[:max_chars]
                    item["retrieval_note"] = (
                        f"Full judgment text was truncated at {max_chars} characters before indexing."
                    )
                item["judgment_text"] = judgment_text
                item["retrieval_status"] = "full_judgment"

            await asyncio.gather(*(fetch_judgment(item) for item in normalized_results))
    except httpx.RequestError as exc:
        raise KanoonAPIError(f"Failed to reach Indian Kanoon API: {exc}") from exc

    return {
        "query": query,
        "pagenum": pagenum,
        "found": payload.get("found"),
        "results": normalized_results,
        "categories": payload.get("categories") or [],
    }


def format_kanoon_context(search_result: dict[str, Any]) -> str:
    """Format normalized Kanoon search results as LLM context."""
    results = search_result.get("results") or []
    if not results:
        found = search_result.get("found")
        if found == 0 or found == "0":
            return "No matching precedents were found for this query. Please try a more specific legal query."
        return "No precedent results were retrieved. Please try again."

    parts: list[str] = []
    for index, item in enumerate(results, start=1):
        raw = item.get("raw") if isinstance(item.get("raw"), dict) else {}
        author = _clean_snippet(raw.get("author") or raw.get("authorid") or "")
        bench = _clean_snippet(raw.get("bench") or "")
        doctype = _clean_snippet(raw.get("doctype") or raw.get("doc_type") or "")

        lines = [f"Case {index}"]
        if item.get("title"):
            lines.append(f"Title: {item['title']}")
        if item.get("citation"):
            lines.append(f"Citation: {item['citation']}")
        if item.get("docsource"):
            lines.append(f"Court/Source: {item['docsource']}")
        if item.get("publishdate"):
            lines.append(f"Date: {item['publishdate']}")
        if author:
            lines.append(f"Author: {author}")
        if bench:
            lines.append(f"Bench: {bench}")
        if doctype:
            lines.append(f"Document Type: {doctype}")
        if item.get("tid") is not None:
            lines.append(f"Doc ID: {item['tid']}")
        if item.get("url"):
            lines.append(f"URL: {item['url']}")
        if item.get("headline"):
            lines.append(f"Snippet: {item['headline']}")
        parts.append("\n".join(lines))

    return "\n\n".join(parts)


def kanoon_results_to_sources(search_result: dict[str, Any]) -> list[dict[str, Any]]:
    """Convert normalized Kanoon results to API source chunks."""
    sources: list[dict[str, Any]] = []
    for item in search_result.get("results") or []:
        content_parts = []
        if item.get("title"):
            content_parts.append(str(item["title"]))
        if item.get("headline"):
            content_parts.append(str(item["headline"]))
        content = "\n".join(content_parts).strip() or "Indian Kanoon precedent"
        metadata = {
            "source": "indiankanoon",
            "provider": "Indian Kanoon API",
            "tid": item.get("tid"),
            "doc_id": item.get("tid"),
            "title": item.get("title"),
            "docsource": item.get("docsource"),
            "publishdate": item.get("publishdate"),
            "citation": item.get("citation"),
            "url": item.get("url"),
        }
        sources.append({"content": content, "metadata": metadata, "score": None})
    return sources
