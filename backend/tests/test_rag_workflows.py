import uuid
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from fastapi import HTTPException
from langchain_core.documents import Document

from app.rag.precedent import (
    format_ranked_precedent_context,
    ranked_precedents_to_sources,
    retrieve_ranked_precedents,
)
from app.rag.ingestion import ingest_pdf
from app.services.kanoon_service import KanoonAPIError, _extract_judgment_text, search_precedents
from app.services.memory_service import build_contextual_retrieval_query, get_or_create_session
from app.api.workspace import get_workspace_id
from app.api.routes_chat import get_local_workspace


class PrecedentRagTests(unittest.TestCase):
    @patch("app.rag.precedent.get_settings")
    @patch("app.rag.precedent.ingest_text_document")
    @patch("app.rag.precedent.retrieve_documents")
    def test_ranks_distinct_cases_by_best_retrieved_passage(
        self,
        retrieve_documents_mock,
        ingest_text_mock,
        get_settings_mock,
    ):
        get_settings_mock.return_value = SimpleNamespace(chroma_collection_name="test")
        passage_by_id = {
            "ikanoon-101": (Document(page_content="passage A", metadata={}), 0.6),
            "ikanoon-202": (Document(page_content="passage B", metadata={}), 0.2),
        }
        retrieve_documents_mock.side_effect = (
            lambda query, **kwargs: [passage_by_id[kwargs["document_id"]]]
        )
        candidates = [
            {"tid": "101", "title": "Case A", "judgment_text": "text A"},
            {"tid": "202", "title": "Case B", "judgment_text": "text B"},
            {"tid": "101", "title": "Duplicate Case A", "judgment_text": "duplicate"},
        ]

        ranked = retrieve_ranked_precedents("query", candidates, top_k=5)

        self.assertEqual([case["tid"] for case in ranked], ["202", "101"])
        self.assertEqual(ranked[0]["passage"], "passage B")
        self.assertEqual(ingest_text_mock.call_count, 2)

    def test_context_labels_snippet_only_results_and_preserves_citations(self):
        context = format_ranked_precedent_context(
            [
                {
                    "tid": "44",
                    "title": "Sample v State",
                    "url": "https://indiankanoon.org/doc/44/",
                    "passage": "A retrieved passage.",
                    "retrieval_level": "search_snippet_only",
                }
            ]
        )
        sources = ranked_precedents_to_sources(
            [{"tid": "44", "passage": "A retrieved passage.", "retrieval_level": "search_snippet_only"}]
        )

        self.assertIn("Search-result snippet only", context)
        self.assertIn("https://indiankanoon.org/doc/44/", context)
        self.assertEqual(sources[0]["metadata"]["retrieval_level"], "search_snippet_only")

    @patch("app.rag.precedent.get_settings")
    @patch("app.rag.precedent.ingest_text_document")
    @patch("app.rag.precedent.retrieve_documents", return_value=[])
    def test_returns_fewer_cases_when_no_passage_is_retrieved(
        self,
        retrieve_documents_mock,
        ingest_text_mock,
        get_settings_mock,
    ):
        get_settings_mock.return_value = SimpleNamespace(chroma_collection_name="test")
        ranked = retrieve_ranked_precedents(
            "unrelated query",
            [{"tid": "101", "headline": "A short search result"}],
        )
        self.assertEqual(ranked, [])
        retrieve_documents_mock.assert_called_once()

    def test_extracts_judgment_text_without_script_content(self):
        text = _extract_judgment_text(
            "<html><body><p>First paragraph.</p><script>do not index</script><p>Second paragraph.</p></body></html>"
        )
        self.assertEqual(text, "First paragraph.\nSecond paragraph.")

    def test_contextualizes_follow_up_but_leaves_new_queries_alone(self):
        history = [
            {"role": "user", "content": "Find medical negligence precedents."},
            {"role": "assistant", "content": "Case X was decided by the Supreme Court."},
        ]

        follow_up = build_contextual_retrieval_query("Which of these were Supreme Court cases?", history)
        new_query = build_contextual_retrieval_query("Find contract cases.", history)

        self.assertIn("Case X", follow_up)
        self.assertIn("Follow-up question:", follow_up)
        self.assertEqual(new_query, "Find contract cases.")

    def test_workspace_header_requires_valid_uuid(self):
        expected = str(uuid.uuid4())
        self.assertEqual(get_workspace_id(expected), expected)
        with self.assertRaises(HTTPException):
            get_workspace_id(None)
        with self.assertRaises(HTTPException):
            get_workspace_id("not-a-workspace")

    @patch("app.rag.ingestion.get_vectorstore")
    @patch("app.rag.ingestion.PyPDFLoader")
    def test_pdf_page_metadata_is_one_based(self, loader_mock, get_vectorstore_mock):
        page_documents = [
            Document(page_content="Page one", metadata={"page": 0}),
            Document(page_content="Page two", metadata={"page": 1}),
        ]
        loader_mock.return_value.load.return_value = page_documents
        vectorstore = get_vectorstore_mock.return_value

        count = ingest_pdf(
            "sample.pdf",
            document_id=uuid.uuid4(),
            filename="sample.pdf",
        )

        stored_documents = vectorstore.add_documents.call_args.args[0]
        self.assertEqual(count, 2)
        self.assertEqual([document.metadata["page"] for document in stored_documents], [1, 2])
        self.assertEqual([document.metadata["page_index"] for document in stored_documents], [0, 1])

    def test_existing_session_cannot_be_reused_from_another_workspace(self):
        session_id = uuid.uuid4()
        db = SimpleNamespace(get=lambda *_: SimpleNamespace(workspace_id=str(uuid.uuid4()), mode="research"))
        with self.assertRaises(HTTPException):
            get_or_create_session(
                db,
                session_id=session_id,
                mode="research",
                workspace_id=str(uuid.uuid4()),
            )

    def test_local_workspace_reuses_persisted_id_and_consolidates_records(self):
        workspace_id = str(uuid.uuid4())
        db = SimpleNamespace(
            scalar=lambda *_: SimpleNamespace(workspace_id=workspace_id),
            execute=Mock(),
            commit=Mock(),
        )

        result = get_local_workspace(db)

        self.assertEqual(result, {"workspace_id": workspace_id})
        self.assertEqual(db.execute.call_count, 2)
        db.commit.assert_called_once()


class KanoonApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_search_fetches_and_normalizes_full_judgment_text(self):
        class FakeResponse:
            status_code = 200
            text = ""

            def __init__(self, payload):
                self.payload = payload

            def json(self):
                return self.payload

        class FakeClient:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def post(self, *args, **kwargs):
                return FakeResponse(
                    {
                        "found": 1,
                        "docs": [
                            {
                                "tid": 88,
                                "title": "Example v State",
                                "headline": "Search excerpt",
                            }
                        ],
                    }
                )

            async def get(self, *args, **kwargs):
                return FakeResponse(
                    {"title": "Example v State", "doc": "<p>Judgment text.</p>"}
                )

        settings = SimpleNamespace(
            ikanoon_api_token="test-token",
            ikanoon_base_url="https://api.indiankanoon.org",
            ikanoon_timeout_seconds=1,
            ikanoon_max_results=5,
            ikanoon_max_document_chars=10000,
        )
        with patch("app.services.kanoon_service.get_settings", return_value=settings), patch(
            "app.services.kanoon_service.httpx.AsyncClient", return_value=FakeClient()
        ):
            result = await search_precedents("test query", max_results=5)

        self.assertEqual(result["results"][0]["judgment_text"], "Judgment text.")
        self.assertEqual(result["results"][0]["retrieval_status"], "full_judgment")

    async def test_search_failure_surfaces_as_api_error(self):
        class FakeResponse:
            status_code = 429
            text = "rate limited"

        class FakeClient:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def post(self, *args, **kwargs):
                return FakeResponse()

        settings = SimpleNamespace(
            ikanoon_api_token="test-token",
            ikanoon_base_url="https://api.indiankanoon.org",
            ikanoon_timeout_seconds=1,
            ikanoon_max_results=5,
            ikanoon_max_document_chars=10000,
        )
        with patch("app.services.kanoon_service.get_settings", return_value=settings), patch(
            "app.services.kanoon_service.httpx.AsyncClient", return_value=FakeClient()
        ):
            with self.assertRaisesRegex(KanoonAPIError, "rate limit"):
                await search_precedents("test query")


if __name__ == "__main__":
    unittest.main()
