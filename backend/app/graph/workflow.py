from functools import lru_cache

from langgraph.graph import END, START, StateGraph

from app.graph.nodes import generate_node, retrieve_node
from app.graph.state import GraphState


def build_chat_graph():
    """Build and compile the LangGraph workflow for RAG/chat orchestration."""
    graph = StateGraph(GraphState)
    graph.add_node("retrieve", retrieve_node)
    graph.add_node("generate", generate_node)
    graph.add_edge(START, "retrieve")
    graph.add_edge("retrieve", "generate")
    graph.add_edge("generate", END)
    return graph.compile()


@lru_cache
def get_chat_graph():
    return build_chat_graph()


async def run_chat_workflow(
    *,
    question: str,
    mode: str = "research",
    session_id: str | None = None,
    document_id: str | None = None,
    chat_history: list[dict[str, str]] | None = None,
) -> GraphState:
    """Run the chat workflow asynchronously (async Kanoon/LLM, offloaded Chroma retrieval)."""
    graph = get_chat_graph()
    initial_state: GraphState = {
        "question": question,
        "mode": mode,
        "session_id": session_id,
        "document_id": document_id,
        "chat_history": chat_history or [],
    }
    result = await graph.ainvoke(initial_state)
    return result
