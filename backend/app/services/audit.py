import logging

from sqlalchemy.orm import Session

from ..models import AuditEvent

log = logging.getLogger("audit")


def audit(db: Session, actor_id: int | None, action: str, entity: str, entity_id: int | None,
          detail: str = "", metadata: dict | None = None):
    """Adds an audit row (committed by the caller). Logs ids only - no personal data."""
    meta = dict(metadata or {})
    if detail:
        meta["detail"] = detail
    db.add(AuditEvent(actor_id=actor_id, event_type=action, resource_type=entity, resource_id=entity_id,
                      meta=meta or None))
    log.info(action, extra={"extra_fields": {"actor": actor_id, "entity": entity, "entity_id": entity_id}})
