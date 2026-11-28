from pathlib import Path

from app.config import get_settings
from app.core.embeddings import get_embedding_model


def _get_chroma_class():
    try:
        from langchain_chroma import Chroma  # type: ignore

        return Chroma
    except Exception:
        from langchain_community.vectorstores import Chroma  # type: ignore

        return Chroma


def get_vectorstore(collection_name: str | None = None):
    """Create or load a persistent Chroma vector store."""
    settings = get_settings()
    persist_dir: Path = settings.chroma_dir_path
    persist_dir.mkdir(parents=True, exist_ok=True)
    collection = collection_name or settings.chroma_collection_name
    embeddings = get_embedding_model()
    Chroma = _get_chroma_class()

    # langchain-chroma and community Chroma accept slightly different kwargs across versions.
    try:
        return Chroma(
            collection_name=collection,
            embedding_function=embeddings,
            persist_directory=str(persist_dir),
        )
    except TypeError:
        return Chroma(
            collection_name=collection,
            embedding=embeddings,
            persist_directory=str(persist_dir),
        )
