from time import time

from fastapi import HTTPException
from sqlalchemy import insert, select

from src.constants.job_state import JobState
from src.domain import scenario
from src.domain.corrections import parse_orders
from src.domain.scenario import CONFIG
from src.models.cases import cases
from src.models.runs import runs
from src.services.corrections import material_snapshot, payloads as correction_payloads
from . import audit, cases as case_service


def query():
    return select(runs, cases.c.title.label("case_title")).join(cases, cases.c.id == runs.c.case_id)


def get(db, run_id):
    run = db.execute(query().where(runs.c.id == run_id)).mappings().first()
    if run is None:
        raise HTTPException(404, "执行批次不存在")
    return dict(run)


def list_entries(db):
    return [dict(row) for row in db.execute(query().order_by(runs.c.id.desc()).limit(100)).mappings()]


def enqueue(db, case_id, parameter, actor):
    if parameter > CONFIG["max_parameter"]:
        raise HTTPException(422, f"参数不能超过 {CONFIG['max_parameter']}")
    case_service.get(db, case_id)
    # Whole-material snapshot: corrections committed after this point belong to
    # a later batch/recheck and cannot mutate an already opened batch.
    snapshot = material_snapshot(db, case_id)
    change = db.execute(insert(runs).values(
        case_id=case_id, status=JobState.QUEUED, parameter=parameter, actor=actor,
        created_at=int(time()), snapshot=snapshot,
    ))
    run_id = change.inserted_primary_key[0]
    audit.record(db, "enqueue", actor, "run", run_id)
    return get(db, run_id)


def inspect_case(db, case_id, parameter=None):
    """Synchronous current-material point query; useful before worker completion."""
    case = case_service.get(db, case_id)
    parameter = parameter or CONFIG["default_parameter"]
    orders = correction_payloads(db, case_id)
    payload = {
        **case["payload"],
        "correction_orders": orders,
        "current_correction_orders": orders,
    }
    return scenario.run(payload, parameter, db)


def recheck(db, run_id):
    """Freeze the batch's opening materials, then evaluate against current orders."""
    run = get(db, run_id)
    snapshot = run.get("snapshot")
    current_orders = correction_payloads(db, run["case_id"])
    if snapshot and snapshot.get("payload") is not None:
        embedded_orders = parse_orders(
            snapshot["payload"].get("correction_orders", snapshot["payload"].get("corrections", []))
        )
        snapshot_orders = [*embedded_orders, *(snapshot.get("correction_orders") or [])]
        result = scenario.recheck(
            snapshot["payload"], run["parameter"],
            snapshot_orders, current_orders,
        )
        has_snapshot = True
    else:
        case = case_service.get(db, run["case_id"])
        result = scenario.run(
            {**case["payload"], "correction_orders": current_orders},
            run["parameter"], db,
        )
        has_snapshot = False
    return {
        "run_id": run_id,
        "checked_at": int(time()),
        "has_opening_snapshot": has_snapshot,
        "handover": run.get("result"),
        "recheck": result,
        # Convenience aliases for clients that expect the result directly.
        "result": result,
        "rows": result.get("rows", []),
    }
