from fastapi import APIRouter
from sqlalchemy import text

from app.config import get_settings
from app.db.session import engine

router = APIRouter(tags=["health"])


@router.get("/health")
def health_check():
    settings = get_settings()
    db_status = "unknown"
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        db_status = "connected"
    except Exception as exc:
        db_status = f"unavailable: {exc.__class__.__name__}"

    return {
        "status": "ok",
        "app": settings.app_name,
        "environment": settings.app_env,
        "database": db_status,
        "llm_configured": bool(settings.google_api_key),
        "kanoon_configured": bool(settings.ikanoon_api_token),
        "modes": {
            "precedent_search": "Indian Kanoon API retrieval + Gemini generation (LangGraph orchestration)",
            "document_qa": "PDF upload + PostgreSQL full-text retrieval + Gemini generation with conversation memory/context management",
        },
        "document_search": {
            "provider": "postgresql_full_text",
            "collection": settings.document_index_name,
        },
    }
