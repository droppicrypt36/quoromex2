"""System endpoints: health, capabilities and the audit trail."""

from __future__ import annotations

from fastapi import APIRouter, Query
from sqlalchemy import text

from ... import __version__
from ...biosim.engine import environment_fingerprint
from ...core.registry import registry
from ...db.models import AuditEvent
from ...db.session import get_engine
from ...molecular.descriptors import backend_status
from ...molecular.interactions import interaction_registry
from ..deps import ActorDep, SessionDep, SettingsDep

router = APIRouter(tags=["system"])


@router.get("/health")
def health(settings: SettingsDep) -> dict:
    """Liveness plus an honest statement of what is and is not available."""
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
        database_ok = True
        database_error = None
    except Exception as exc:  # pragma: no cover - depends on deployment
        database_ok = False
        database_error = str(exc)

    descriptors = backend_status()
    return {
        "status": "ok" if database_ok else "degraded",
        "version": __version__,
        "environment": settings.environment,
        "database": {
            "reachable": database_ok,
            "dialect": "postgresql" if settings.is_postgres else "sqlite",
            "error": database_error,
        },
        "authentication": {
            "enabled": settings.auth_enabled,
            "scheme": "X-API-Key shared secret" if settings.auth_enabled else None,
            "warning": (
                None
                if settings.auth_enabled
                else "QUOROMEX_API_KEY is not set: this deployment is unauthenticated."
            ),
        },
        "engines": {
            "biosim": {
                "available": True,
                "registered_models": len(registry.list_models()),
            },
            "molecular": {
                "descriptor_backend": descriptors.to_dict(),
                "interaction_engines": interaction_registry.status(),
            },
        },
        "numerical_environment": environment_fingerprint(),
    }


@router.get("/audit")
def audit_trail(
    session: SessionDep, _: ActorDep, limit: int = Query(default=100, ge=1, le=1000)
) -> dict:
    """Recent audit events, most recent first."""
    rows = (
        session.query(AuditEvent).order_by(AuditEvent.created_at.desc()).limit(limit).all()
    )
    return {
        "count": len(rows),
        "events": [
            {
                "id": str(row.id),
                "created_at": row.created_at.isoformat(),
                "actor": row.actor,
                "action": row.action,
                "entity_type": row.entity_type,
                "entity_id": row.entity_id,
                "detail": row.detail,
            }
            for row in rows
        ],
    }


__all__ = ["router"]
