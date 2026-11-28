from functools import lru_cache

from app.config import get_settings


@lru_cache
def get_embedding_model():
    """Return a cached sentence-transformer embedding model for LangChain."""
    settings = get_settings()
    try:
        from langchain_huggingface import HuggingFaceEmbeddings  # type: ignore

        return HuggingFaceEmbeddings(model_name=settings.embedding_model_name)
    except Exception:
        from langchain_community.embeddings import HuggingFaceEmbeddings

        return HuggingFaceEmbeddings(
            model_name=settings.embedding_model_name,
            model_kwargs={"device": "cpu"},
            encode_kwargs={"normalize_embeddings": True},
        )
