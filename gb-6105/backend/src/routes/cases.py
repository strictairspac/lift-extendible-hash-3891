from fastapi import APIRouter, Depends, Query

from src.config.resources import engine
from src.controllers.access import identity, operator
from src.controllers.workbench import inspect_case as inspect_case_now, new_case, new_run
from src.schemas.cases import CaseEntry, CaseInput
from src.schemas.runs import RunEntry, RunInput
from src.services import cases

router = APIRouter(prefix="/cases", tags=["Cases"])


@router.get("", response_model=list[CaseEntry], dependencies=[Depends(identity)])
def list_cases():
    with engine.connect() as db:
        return cases.list_entries(db)


@router.get("/{case_id}", response_model=CaseEntry, dependencies=[Depends(identity)])
def case_detail(case_id: int):
    with engine.connect() as db:
        return cases.get(db, case_id)


@router.api_route("/{case_id}/inspect", methods=["GET", "POST"], dependencies=[Depends(identity)])
@router.api_route("/{case_id}/recheck", methods=["GET", "POST"], dependencies=[Depends(identity)])
def case_inspect(case_id: int, parameter: int | None = Query(default=None, ge=1, le=16), payload: dict | None = None):
    body_parameter = (payload or {}).get("parameter") if isinstance(payload, dict) else None
    return inspect_case_now(case_id, parameter or body_parameter)


@router.post("", response_model=CaseEntry, status_code=201)
def register(form: CaseInput, user=Depends(operator)):
    return new_case(form, user)


@router.post("/{case_id}/runs", response_model=RunEntry, status_code=202)
def schedule(case_id: int, form: RunInput, user=Depends(operator)):
    return new_run(case_id, form, user)
