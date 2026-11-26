from time import time
from typing import Any

from fastapi import HTTPException
from sqlalchemy import insert, or_, select
from sqlalchemy.exc import IntegrityError

from src.domain.corrections import CorrectionValidationError, order_fingerprint, parse_order
from src.models.corrections import correction_orders

from .audit import record


def serialize(row: Any) -> dict[str, Any]:
    entry = dict(row)
    stored = entry.get("payload") or {}
    raw = stored.get("raw") if isinstance(stored, dict) else None
    return {
        "id": entry["id"],
        "order_no": entry["order_no"],
        "code": entry["order_no"],
        "number": entry["order_no"],
        "digest": entry["content_hash"],
        "case_id": entry.get("case_id"),
        "signed_on": entry["signed_on"],
        "content_hash": entry["content_hash"],
        "actor": entry["actor"],
        "created_at": entry["created_at"],
        "received_at": entry["created_at"],
        "items": stored.get("items", []) if isinstance(stored, dict) else [],
        "raw": raw,
        "payload": raw if raw is not None else stored,
    }


def get(db, order_no: str) -> dict[str, Any]:
    row = db.execute(
        select(correction_orders).where(correction_orders.c.order_no == order_no)
    ).mappings().first()
    if row is None:
        raise HTTPException(404, "更正单不存在")
    return serialize(row)


def find(db, order_no: str):
    row = db.execute(
        select(correction_orders).where(correction_orders.c.order_no == order_no)
    ).mappings().first()
    return serialize(row) if row else None


def list_orders(db, limit: int = 100):
    rows = db.execute(
        select(correction_orders).order_by(correction_orders.c.id.desc()).limit(limit)
    ).mappings()
    return [serialize(row) for row in rows]


def _locked_existing(db, order_no: str):
    statement = select(correction_orders).where(correction_orders.c.order_no == order_no)
    if getattr(getattr(db, "dialect", None), "name", None) != "sqlite":
        statement = statement.with_for_update()
    return db.execute(statement).mappings().first()


def register(db, data: dict[str, Any], actor: str, case_id: int | None = None):
    if case_id is not None:
        # Lazy import avoids a services-package initialization cycle.
        from .cases import get as get_case

        get_case(db, case_id)

    received_at = int(time())
    try:
        order = parse_order(data, received_at=received_at)
    except CorrectionValidationError as exc:
        raise HTTPException(422, str(exc)) from exc
    digest = order_fingerprint(order)

    existing_row = _locked_existing(db, order["order_no"])
    if existing_row is not None:
        if existing_row["content_hash"] != digest:
            raise HTTPException(409, "同一更正单号已登记，但内容不一致；已退回该版本")
        existing = serialize(existing_row)
        existing.update({"created": False, "deduplicated": True, "duplicate": True})
        return existing

    values = {
        "case_id": case_id,
        "order_no": order["order_no"],
        "signed_on": order["signed_on"],
        "content_hash": digest,
        "payload": {**order, "raw": data},
        "actor": actor,
        "created_at": received_at,
    }
    try:
        # Savepoint makes a losing concurrent insert recoverable in this transaction.
        with db.begin_nested():
            change = db.execute(insert(correction_orders).values(**values))
    except IntegrityError:
        existing_row = _locked_existing(db, order["order_no"])
        if existing_row is None:
            raise HTTPException(409, "更正单登记冲突，请重试")
        if existing_row["content_hash"] != digest:
            raise HTTPException(409, "同一更正单号已登记，但内容不一致；已退回该版本")
        existing = serialize(existing_row)
        existing.update({"created": False, "deduplicated": True, "duplicate": True})
        return existing

    order_id = change.inserted_primary_key[0]
    record(db, "correction", actor, "correction_order", order_id)
    entry = get(db, order["order_no"])
    entry.update({"created": True, "deduplicated": False, "duplicate": False})
    return entry


def _scope(case_id: int | None):
    if case_id is None:
        return None
    return or_(correction_orders.c.case_id.is_(None), correction_orders.c.case_id == case_id)


def payloads(db, case_id: int | None = None):
    statement = select(correction_orders.c.payload)
    scope = _scope(case_id)
    if scope is not None:
        statement = statement.where(scope)
    rows = db.execute(statement.order_by(correction_orders.c.id)).mappings().all()
    result = []
    for row in rows:
        payload = row.get("payload") or {}
        if isinstance(payload, dict):
            result.append(payload)
    return result


def material_snapshot(db, case_id: int) -> dict[str, Any]:
    from .cases import get as get_case

    case = get_case(db, case_id)
    captured_at = int(time())
    return {
        "version": 1,
        "captured_at": captured_at,
        "case_id": case_id,
        "case_code": case.get("code"),
        "payload": case["payload"],
        "correction_orders": payloads(db, case_id),
    }
