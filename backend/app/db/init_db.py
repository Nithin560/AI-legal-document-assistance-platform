from app.db.base import Base
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from app.db.models import WorkspaceBootstrap
from app.db.session import engine
# Import models so they are registered on Base.metadata before create_all.
from app.db import models  # noqa: F401


def init_db() -> None:
    """Create database tables if they do not exist.

    Intended for development/startup convenience. Use migrations for production.
    """
    Base.metadata.create_all(bind=engine)
    inspector = inspect(engine)
    for table_name in ("chat_sessions", "documents"):
        columns = {column["name"] for column in inspector.get_columns(table_name)}
        with engine.begin() as connection:
            if "workspace_id" not in columns:
                connection.execute(
                    text(
                        f"ALTER TABLE {table_name} "
                        "ADD COLUMN workspace_id VARCHAR(36) NOT NULL DEFAULT 'legacy'"
                    )
                )
            connection.execute(
                text(
                    f"CREATE INDEX IF NOT EXISTS ix_{table_name}_workspace_id "
                    f"ON {table_name} (workspace_id)"
                )
            )
    with Session(engine) as db:
        if db.get(WorkspaceBootstrap, 1) is None:
            db.add(WorkspaceBootstrap(id=1))
            db.commit()
