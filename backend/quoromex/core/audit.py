"""Audit logging."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from ..logging_conf import get_logger

logger = get_logger("audit")


def record_event(
    session: Session,
    action: str,
    actor: str | None = None,
    entity_type: str | None = None,
    entity_id: str | None = None,
    detail: dict[str, Any] | None = None,
) -> None:
    """Append an audit event.

    Audit failures are logged but never raised: losing an audit row must not
    discard the scientific work that produced it. The log line is the fallback
    record.
    """
    from ..db.models import AuditEvent

    try:
        session.add(
            AuditEvent(
                action=action,
                actor=actor,
                entity_type=entity_type,
                entity_id=entity_id,
                detail=detail,
            )
        )
        session.flush()
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning(
            "audit write failed for action=%s entity=%s/%s: %s",
            action,
            entity_type,
            entity_id,
            exc,
        )
    logger.info(
        "audit action=%s actor=%s entity=%s/%s", action, actor, entity_type, entity_id
    )


__all__ = ["record_event"]
