from functools import lru_cache

from app.config import get_settings


@lru_cache
def get_chat_model():
    """Return a configured Gemini chat model for LangChain/LangGraph."""
    settings = get_settings()
    return _build_chat_model(settings.gemini_model)


@lru_cache
def get_fallback_chat_model():
    """Return the configured backup Gemini model."""
    settings = get_settings()
    return _build_chat_model(settings.gemini_fallback_model)


def _build_chat_model(model_name: str):
    settings = get_settings()
    if not settings.google_api_key:
        raise ValueError(
            "GOOGLE_API_KEY is not configured. Set it in backend/.env to enable Gemini responses."
        )

    from langchain_google_genai import ChatGoogleGenerativeAI

    return ChatGoogleGenerativeAI(
        model=model_name,
        google_api_key=settings.google_api_key,
        temperature=settings.gemini_temperature,
        max_tokens=1600,
        request_timeout=15,
        retries=2,
        convert_system_message_to_human=True,
    )
