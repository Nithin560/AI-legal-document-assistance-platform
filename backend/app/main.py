import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes_chat import router as chat_router
from app.api.routes_documents import router as documents_router
from app.api.routes_health import router as health_router
from app.config import get_settings
from app.core.embeddings import get_embedding_model
from app.db.init_db import init_db

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    settings.chroma_dir_path.mkdir(parents=True, exist_ok=True)
    settings.upload_dir_path.mkdir(parents=True, exist_ok=True)

    try:
        init_db()
        logger.info("Database tables initialized.")
    except Exception as exc:
        # Allow the app to start even if PostgreSQL is unavailable so health/docs remain accessible.
        logger.warning("Database initialization failed: %s", exc)

    try:
        await asyncio.to_thread(get_embedding_model)
        logger.info("Document embedding model initialized.")
    except Exception:
        logger.exception("Embedding model warm-up failed; document upload will retry initialization.")

    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        debug=settings.debug,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list or ["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(health_router, prefix=settings.api_prefix)
    app.include_router(chat_router, prefix=settings.api_prefix)
    app.include_router(documents_router, prefix=settings.api_prefix)

    @app.get("/")
    def root():
        return {
            "message": "LexFab backend is running.",
            "docs": "/docs",
            "health": f"{settings.api_prefix}/health",
        }

    return app


app = create_app()
