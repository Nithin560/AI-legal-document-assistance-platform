import uuid

from fastapi import Header, HTTPException


def get_workspace_id(x_workspace_id: str | None = Header(default=None)) -> str:
    if not x_workspace_id:
        raise HTTPException(status_code=401, detail="A workspace identity is required.")
    try:
        return str(uuid.UUID(x_workspace_id))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid workspace identity.") from exc
