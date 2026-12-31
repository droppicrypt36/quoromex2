"""Shared API dependencies: authentication and database sessions."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..db.session import get_db

SettingsDep = Annotated[Settings, Depends(get_settings)]
SessionDep = Annotated[Session, Depends(get_db)]


def require_api_key(
    settings: SettingsDep,
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
) -> str:
    """Shared-secret authentication.

    With ``QUOROMEX_API_KEY`` unset the dependency allows the request and
    identifies the caller as ``anonymous``: the deployment is open, and the
    application states that at startup and at ``/api/v1/health`` rather than
    implying a protection it does not have.
    """
    if not settings.auth_enabled:
        return "anonymous"
    if not x_api_key or x_api_key != settings.api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="missing or invalid X-API-Key header",
            headers={"WWW-Authenticate": "API-Key"},
        )
    return "api-key"


ActorDep = Annotated[str, Depends(require_api_key)]


__all__ = ["SettingsDep", "SessionDep", "ActorDep", "require_api_key"]
