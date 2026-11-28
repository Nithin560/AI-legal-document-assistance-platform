from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "LexFab Backend"
    app_env: str = "development"
    debug: bool = False
    api_prefix: str = "/api"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # PostgreSQL persistent memory
    database_url: str = Field(
        default="postgresql+psycopg://postgres:postgres@localhost:5432/lexfab",
        description="SQLAlchemy database URL for PostgreSQL persistent memory.",
    )

    # Gemini LLM
    google_api_key: str = Field(default="", description="Google Gemini API key.")
    gemini_model: str = "gemini-3.8-flash"
    gemini_fallback_model: str = "gemini-3.5-flash-lite"
    gemini_temperature: float = 0.2

    # Indian Kanoon API (precedent legal search mode)
    ikanoon_api_token: str = Field(default="", description="Indian Kanoon API token.")
    ikanoon_base_url: str = "https://api.indiankanoon.org"
    ikanoon_timeout_seconds: int = 12
    ikanoon_max_results: int = 5
    ikanoon_candidate_limit: int = 15
    ikanoon_max_document_chars: int = 250000

    # Embeddings and vector store (document mode)
    embedding_model_name: str = "sentence-transformers/all-MiniLM-L6-v2"
    chroma_persist_directory: str = "./data/chroma"
    chroma_collection_name: str = "lexfab_documents"
    document_retrieval_k: int = 4

    # Conversation/context management
    chat_history_max_messages: int = 12
    chat_history_max_chars: int = 6000

    # Uploads
    upload_directory: str = "./uploads"
    max_upload_size_mb: int = 20

    @field_validator("cors_origins", mode="before")
    @classmethod
    def normalize_cors_origins(cls, value: object) -> str:
        if isinstance(value, list):
            return ",".join(str(item) for item in value)
        return str(value) if value is not None else ""

    @field_validator("database_url", mode="before")
    @classmethod
    def normalize_database_url(cls, value: object) -> str:
        """Ensure PostgreSQL URLs use the psycopg v3 driver expected by this project."""
        url = str(value).strip() if value is not None else ""
        if url.startswith("postgresql://"):
            return "postgresql+psycopg://" + url[len("postgresql://") :]
        if url.startswith("postgres://"):
            return "postgresql+psycopg://" + url[len("postgres://") :]
        return url

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    def _resolve_path(self, value: str) -> Path:
        path = Path(value)
        if not path.is_absolute():
            path = (BACKEND_DIR / path).resolve()
        return path

    @property
    def chroma_dir_path(self) -> Path:
        return self._resolve_path(self.chroma_persist_directory)

    @property
    def upload_dir_path(self) -> Path:
        return self._resolve_path(self.upload_directory)


@lru_cache
def get_settings() -> Settings:
    return Settings()
